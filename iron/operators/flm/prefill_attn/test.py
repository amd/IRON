# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

import functools

import aie.utils as aie_utils
import numpy as np
import pytest
from aie.utils.benchmark import run_iters
from aie.utils.hostruntime.hostruntime import HostRuntimeError
from ml_dtypes import bfloat16

import iron
from iron import Scratchpad
from iron.common.testing import time_call
from iron.operators.flm.prefill_attn.op import (
    PrefillAttention,
    PrefillSlidingAttention,
)
from iron.operators.flm.prefill_attn.per_call import (
    PrefillAttentionPerCall,
    PrefillSlidingAttentionPerCall,
)

pytestmark = pytest.mark.supported_devices("npu2")

NUM_HEADS = 8
# The operator cannot produce this value from the inputs below. The rows past
# L_end - L_begin must keep it.
SENTINEL = 7.0

# The outputs are of order 1. The gate therefore bounds the absolute error. A
# stale token range gives a mean error of 0.03 or more.
MAX_ERROR = 0.25
MEAN_ERROR = 0.02

# Per operator: its class, the arguments of the build under test, and token
# ranges (L_begin, L_end, max_l).
OPERATORS = {
    "attn": (
        PrefillAttention,
        dict(max_context=1024),
        [
            (0, 128, 1024),
            (0, 512, 1024),
            (128, 384, 1024),
            (256, 1024, 1024),
            # max_l below max_context.
            (0, 256, 512),
        ],
    ),
    "swa": (
        PrefillSlidingAttention,
        dict(max_context=2048, window=512),
        [
            (0, 128, 2048),
            # Queries past token 512 lose their oldest keys to the window.
            (0, 1024, 2048),
            # The window moves the k/v reads past token 0.
            (512, 1024, 2048),
            (1024, 2048, 2048),
            (0, 512, 1024),
        ],
    ),
    # Head dim 128 (Qwen3, the Llama-shaped models): causal on the sliding
    # design with the window at the whole cache, so no key ever leaves it.
    "attn128": (
        PrefillAttention,
        dict(max_context=2048, head_dim=128),
        [
            (0, 128, 2048),
            (0, 512, 2048),
            (128, 384, 2048),
            # Every key from token 0 to 2047: past any 512-key window.
            (1024, 2048, 2048),
            (0, 256, 512),
        ],
    ),
    "swa128": (
        PrefillSlidingAttention,
        dict(max_context=2048, window=512, head_dim=128),
        [
            (0, 128, 2048),
            (0, 1024, 2048),
            (512, 1024, 2048),
            (1024, 2048, 2048),
            (0, 512, 1024),
        ],
    ),
}


def _inputs(op, max_l, seed):
    """Draw q and a KV cache whose scores stay in softmax's useful range."""
    rng = np.random.default_rng(seed)
    dh = op.head_dim
    q = (rng.standard_normal(op.max_context * NUM_HEADS * dh) * 0.2).astype(bfloat16)
    half = max_l * op.num_kv_heads * dh
    kv = np.zeros(2 * op.max_context * op.num_kv_heads * dh, dtype=bfloat16)
    kv[:half] = (rng.standard_normal(half) * 0.2).astype(bfloat16)
    kv[half : 2 * half] = rng.standard_normal(half).astype(bfloat16)
    return q, kv


def _record(op, bufs, L_begin, L_end, max_l, record):
    """Time more dispatches and record their median latency, bandwidth and throughput.

    Bytes count the query/output rows and the K/V rows its queries read;
    FLOPs count the scores and the weighted sum of V.
    """
    dh = op.head_dim
    keys = np.arange(L_begin, L_end) + 1
    if op.window is not None:
        keys = np.minimum(keys, op.window)
    rows_read = L_end if op.window is None else L_end - max(L_begin - op.window, 0)
    total_bytes = (
        2 * dh * (2 * (L_end - L_begin) * NUM_HEADS + 2 * rows_read * op.num_kv_heads)
    )
    flops = 4 * NUM_HEADS * dh * int(keys.sum())
    time_call(
        op,
        *bufs,
        bytes_moved=total_bytes,
        ops=flops,
        record=record,
        L_begin=L_begin,
        L_end=L_end,
        max_l=max_l,
    )


def _check(op, L_begin, L_end, max_l, seed, record=None):
    q, kv = _inputs(op, max_l, seed)
    tensor = aie_utils.DEFAULT_TENSOR_CLASS
    bufs = (tensor(np.full(q.size, SENTINEL, dtype=bfloat16)), tensor(q), tensor(kv))
    op(*bufs, L_begin=L_begin, L_end=L_end, max_l=max_l)

    o = bufs[0].numpy().astype(np.float32)
    # Before the reference: numpy's BLAS threads spin on after a matmul and
    # slow the host's timing of the calls.
    if record is not None:
        _record(op, bufs, L_begin, L_end, max_l, record)
    n = (L_end - L_begin) * NUM_HEADS * op.head_dim
    expected = op.reference(q, kv, L_begin, L_end, max_l)
    error = np.abs(o[:n] - expected)
    label = f"L=[{L_begin},{L_end}) max_l={max_l}"
    assert not np.isnan(error).any(), f"{label}: NaN in the output"
    assert error.max() <= MAX_ERROR, f"{label}: max |error| {error.max():.3f}"
    assert error.mean() <= MEAN_ERROR, f"{label}: mean |error| {error.mean():.4f}"
    assert np.all(o[n:] == SENTINEL), f"{label}: wrote past its rows"


def _build(kind, **overrides):
    cls, kwargs, _ = OPERATORS[kind]
    return cls(num_heads=NUM_HEADS, **{**kwargs, **overrides})


# One 512-token prompt chunk per operator, the chunk length of Gemma 4's engine.
# The sliding-window chunk starts past the window, so the window cuts its keys.
# At head dim 128, a chunk deep in the cache, where attention costs most.
BENCH = {
    ("attn", 0, 512, 1024, 1),
    ("swa", 512, 1024, 2048, 1),
    ("attn128", 1024, 2048, 2048, 1),
}

# Every range at the GQA ratio the other tests in this file use (num_kv_heads=1),
# plus one case per kind at ratio 4 (num_kv_heads=2) to confirm the grouping
# itself works; the window/cache edge cases above don't depend on the ratio.
CASES = [
    pytest.param(
        kind, *r, 1, marks=[pytest.mark.bench] if (kind, *r, 1) in BENCH else []
    )
    for kind, (_, _, ranges) in OPERATORS.items()
    for r in ranges
] + [pytest.param(kind, *ranges[0], 2) for kind, (_, _, ranges) in OPERATORS.items()]


@pytest.mark.parametrize("kind, L_begin, L_end, max_l, num_kv_heads", CASES)
def test_matches_reference(kind, L_begin, L_end, max_l, num_kv_heads, record_property):
    op = _build(kind, num_kv_heads=num_kv_heads)
    _check(op, L_begin, L_end, max_l, seed=L_end, record=record_property)


@pytest.mark.parametrize("kind", OPERATORS)
def test_one_image_serves_every_range(kind):
    """Check that each dispatch runs its own token range.

    Ranges run back to back on one loaded xclbin (growing, shrinking,
    repeated); a stale range appears only from the second dispatch after a
    load.
    """
    op = _build(kind, num_kv_heads=1)
    ranges = OPERATORS[kind][2]
    for seed, i in enumerate((0, 1, 1, 2, 4, 3, 0)):
        L_begin, L_end, max_l = ranges[i]
        _check(op, L_begin, L_end, max_l, seed)


@pytest.mark.parametrize(
    "cls, head_dim", [(PrefillAttention, 256), (PrefillSlidingAttention, 512)]
)
def test_refuses_unbuilt_head_dims(cls, head_dim):
    """Each operator names the head dims it builds."""
    with pytest.raises(ValueError, match="head_dim"):
        cls(max_context=1024, num_heads=NUM_HEADS, num_kv_heads=1, head_dim=head_dim)


@pytest.mark.parametrize(
    "L_begin, L_end, max_l, match",
    [
        (0, 200, 1024, "L_end must be a multiple of 128"),
        (64, 256, 1024, "L_begin must be a multiple of 128"),
        (-128, 256, 1024, "L_begin must be >= 0"),
        (0, 256, 2048, "max_l exceeds max_context"),
        (0, 512, 256, "slice stop exceeds the dimension"),
    ],
)
def test_refuses_unservable_ranges(L_begin, L_end, max_l, match):
    """The dispatch checks the token range before the array runs."""
    op = _build("attn", num_kv_heads=1)
    tensor = aie_utils.DEFAULT_TENSOR_CLASS
    bufs = [
        tensor(np.zeros(n, dtype=bfloat16)) for n in (op.qo_len, op.qo_len, op.kv_len)
    ]
    with pytest.raises(HostRuntimeError, match=match):
        op(*bufs, L_begin=L_begin, L_end=L_end, max_l=max_l)


@pytest.mark.extensive
@pytest.mark.parametrize("num_kv_heads", [1, 2])
@pytest.mark.parametrize("kind", OPERATORS)
def test_gemma4_cache_bound(kind, num_kv_heads):
    """Check the cache bound of Gemma 4's engine: 32768 rows."""
    op = _build(kind, num_kv_heads=num_kv_heads, max_context=32768)
    for seed, (L_begin, L_end, max_l) in enumerate(
        [(0, 2048, 4096), (2048, 2304, 4096), (0, 1024, 32768)]
    ):
        _check(op, L_begin, L_end, max_l, seed)


# The per-call operators, run as one-step full-ELF graphs.
PER_CALL = {
    PrefillAttention: PrefillAttentionPerCall,
    PrefillSlidingAttention: PrefillSlidingAttentionPerCall,
}


@functools.cache
def _version(kind, **overrides):
    """Compile ``kind``'s per-call operator as a graph, its range scratchpad words."""
    cls, kwargs, _ = OPERATORS[kind]
    cls = PER_CALL[cls]
    params = dict(num_heads=NUM_HEADS, **{**kwargs, **overrides})
    op = cls(**params)

    class Attend(iron.Graph):
        def body(
            self,
            q,
            kv,
            *,
            L_begin: Scratchpad[np.int32],
            L_end: Scratchpad[np.int32],
            max_l: Scratchpad[np.int32],
        ):
            values = dict(L_begin=L_begin, L_end=L_end, max_l=max_l)
            return cls.step(q, kv, **values, **params)

    shapes = dict(q=((op.q_len,), bfloat16), kv=((op.kv_len,), bfloat16))
    return op, Attend().compile(full_elf=True, **shapes)


def _check_per_call(kind, L_begin, L_end, max_l, seed, before=None, **overrides):
    """Run one call and check it; return its o.

    With ``before``, the o of the previous call on the same version: the
    rows past this call's range must keep it.
    """
    op, version = _version(kind, **overrides)
    q, kv = _inputs(op, max_l, seed)
    o = np.asarray(version(q, kv, L_begin=L_begin, L_end=L_end, max_l=max_l))
    o = o.reshape(-1).astype(np.float32)
    n = (L_end - L_begin) * NUM_HEADS * op.head_dim
    expected = op.reference(q, kv, L_begin, L_end, max_l)
    error = np.abs(o[:n] - expected)
    label = f"L=[{L_begin},{L_end}) max_l={max_l}"
    assert not np.isnan(error).any(), f"{label}: NaN in the output"
    assert error.max() <= MAX_ERROR, f"{label}: max |error| {error.max():.3f}"
    assert error.mean() <= MEAN_ERROR, f"{label}: mean |error| {error.mean():.4f}"
    if before is not None:
        assert np.array_equal(
            o[n:], before[n:], equal_nan=True
        ), f"{label}: wrote past its rows"
    return o


@pytest.mark.parametrize("kind, L_begin, L_end, max_l, num_kv_heads", CASES)
def test_per_call_matches_reference(
    kind, L_begin, L_end, max_l, num_kv_heads, record_property
):
    _check_per_call(kind, L_begin, L_end, max_l, seed=L_end, num_kv_heads=num_kv_heads)
    # The call just checked, again: submit to completion, as a graph's
    # loaded callable reports it.
    op, version = _version(kind, num_kv_heads=num_kv_heads)
    timing = run_iters(version.callable, warmup=3, iters=20).dispatch
    assert timing is not None
    keys = np.arange(L_begin, L_end) + 1
    if op.window is not None:
        keys = np.minimum(keys, op.window)
    flops = 4 * NUM_HEADS * op.head_dim * int(keys.sum())
    record_property("Latency", timing.median_us)
    record_property("Latency MAD", timing.mad_us)
    record_property("Throughput", flops / (timing.median_us * 1e-6) / 1e9)


@pytest.mark.parametrize("kind", OPERATORS)
def test_per_call_one_full_elf_serves_every_range(kind):
    """Check that each call of one loaded full ELF runs its own token range.

    And leaves the rows past it as the previous call wrote them.
    """
    ranges = OPERATORS[kind][2]
    o = None
    for seed, i in enumerate((0, 1, 1, 2, 4, 3, 0)):
        L_begin, L_end, max_l = ranges[i]
        o = _check_per_call(kind, L_begin, L_end, max_l, seed, o, num_kv_heads=1)


@pytest.mark.parametrize(
    "L_begin, L_end, max_l, match",
    [
        (0, 200, 1024, "L_end must be a multiple of 128"),
        (64, 256, 1024, "L_begin must be a multiple of 128"),
        (-128, 256, 1024, "L_begin must be >= 0"),
        (256, 256, 1024, "L_end must exceed L_begin"),
        (0, 256, 2048, "max_l exceeds max_context"),
        (0, 512, 256, "L_end exceeds max_l"),
    ],
)
def test_per_call_refuses_unservable_ranges(L_begin, L_end, max_l, match):
    """The host checks the token range before the array runs."""
    op, version = _version("attn", num_kv_heads=1)
    args = [np.zeros(n, dtype=bfloat16) for n in (op.q_len, op.kv_len)]
    with pytest.raises(ValueError, match=match):
        version(*args, L_begin=L_begin, L_end=L_end, max_l=max_l)
