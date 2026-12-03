# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Carried values, on a device, with no host between the steps.

The graph walks a linked list and records each node in a state at the step
count. Its first version is seeded by the host: it jumps into the list
through a table it takes as input, at a plain per-call value. Every later
step is the body version, which takes nothing from the host: its Emit writes
the next run's scratchpad from the node it gathered and the step count it
started from. A step that read a stale or misplaced word leaves the cycle or
records at the wrong index, and the trail shows where.
"""

import time

import numpy as np
import pytest
from aie.utils.verify import compare
from ml_dtypes import bfloat16

import iron
from iron import Precision, Scratchpad
from iron.operators.gemm import GEMM
from iron.operators.relu import ReLU
from iron.tests.support.graphs import Trail
from iron.tests.support.toys_settings import BoundRows

N = 64
STEPS = 3 * N


def _expected(successor, start):
    trail = [start]
    for _ in range(STEPS):
        trail.append(successor[trail[-1]])
    return np.array(trail, dtype=np.int32)


@pytest.mark.supported_devices("npu2")
@pytest.mark.parametrize("depth", [1, 2, 3])
def test_a_carried_loop_walks_a_linked_list_on_the_device(depth):
    rng = np.random.default_rng(depth)
    successor = rng.permutation(N).astype(np.int32)
    jump = rng.permutation(N).astype(np.int32)
    walk = Trail(successor, STEPS)
    body = walk.compile()
    first = walk.compile(jump=((N,), np.int32), feeds=body)
    assert body.plan.full_elf and first.plan.full_elf
    assert [p.kind for p in body.parameters] == ["addr", "addr"]

    loop = iron.CarriedLoop(first, body, depth=depth)
    for skip in (5, 40):
        t0 = time.perf_counter()
        done = list(loop.run(STEPS, jump, node=0, steps=0, skip=skip))
        elapsed = time.perf_counter() - t0
        assert done == list(range(STEPS))
        # first ran once and is dead now: its ctrlcode heap copy is freed
        # (not held for the loop's life), each run recreating it the same.
        assert first.callable._run is None
        got = body.read(walk.trail)
        want = _expected(successor, jump[skip])
        wrong = np.flatnonzero(got != want)
        assert not wrong.size, f"skip {skip}: first wrong step {wrong[0]}: {got[:8]}"
        # The carry holds what a next step would start from: the last node.
        planes = body.read(walk._carry)
        assert planes[0].tolist() == [want[-1], STEPS + 1], planes
        print(f"depth {depth}: {elapsed / (STEPS + 1) * 1e6:.1f} us/step")

    # The host path of the same versions still works, carry and all.
    nxt = body(node=int(want[-1]), steps=7, skip=0)
    assert dict(nxt) == {"node": successor[want[-1]], "steps": 8}
    assert body.read(walk.trail)[7] == successor[want[-1]]


class _Rectified(iron.Graph):
    """ReLU on a vector, a version taking a tensor each call and keeping nothing."""

    def body(self, x):
        return ReLU.step(x, num_aie_columns=1)


@pytest.mark.supported_devices("npu2")
@pytest.mark.parametrize("depth", [1, 2, 3])
def test_a_batch_of_calls_in_flight_each_reads_and_returns_its_own(depth):
    """Calls of a version taking a tensor, ``depth`` in flight, each return ReLU of their own input.

    Each runs in its run's own input and output buffers, so none reads or
    returns a neighbour's.
    """
    version = _Rectified().compile(x=((2048,), bfloat16))
    rng = np.random.default_rng(depth)
    inputs = [rng.standard_normal(2048).astype(bfloat16) for _ in range(2 * depth + 1)]
    loop = iron.CarriedLoop(version, version, depth=depth)
    results = loop.calls([((x,), {}) for x in inputs])
    assert len(results) == len(inputs)
    for k, (x, got) in enumerate(zip(inputs, results, strict=True)):
        (out,) = got.values()
        want = np.maximum(x, bfloat16(0))
        assert np.array_equal(out.view(np.uint16), want.view(np.uint16)), k


class _SliceOfRectified(iron.Graph):
    """ReLU of the first half of a ReLU: the inner one's output is pinned, which ``Recording.carried`` holds from one call to the next."""

    def body(self, x):
        return ReLU.step(ReLU.step(x, num_aie_columns=1)[:1024], num_aie_columns=1)


@pytest.mark.supported_devices("npu2")
def test_an_xclbin_per_step_in_flight_refuses_a_buffer_it_carries_by_name():
    """An xclbin per step's loop of 2 in flight is refused where a step writes a buffer that outlasts the call, naming it; one at a time it runs."""
    version = _SliceOfRectified().compile(x=((2048,), bfloat16), full_elf=False)
    assert not version.plan.full_elf
    with pytest.raises(NotImplementedError, match="holding relu0, which step 0"):
        iron.CarriedLoop(version, version, depth=2)
    x = np.random.default_rng(0).standard_normal(2048).astype(bfloat16)
    (got,) = iron.CarriedLoop(version, version, depth=1).calls([((x,), {})])
    (out,) = got.values()
    want = np.maximum(x[:1024], bfloat16(0))
    assert np.array_equal(out.view(np.uint16), want.view(np.uint16))


@pytest.mark.supported_devices("npu2")
def test_calls_in_flight_on_an_xclbin_per_step_skip_a_step_bounded_to_nothing():
    """``BoundRows`` at ``n`` = 0, 2, 1, 0, two in flight on an xclbin per step: each returns numpy's first ``n`` rows, a call at 0 starting none of its add.

    As one at a time (``Plan.idle``): a dispatch at 0 rows would refuse its
    transfers' sizes.
    """
    version = BoundRows().compile(x=(2, 256), b=(2, 256), full_elf=False)
    assert not version.plan.full_elf
    rng = np.random.default_rng(0)
    calls = [
        (
            rng.standard_normal((2, 256)).astype(bfloat16),
            rng.standard_normal((2, 256)).astype(bfloat16),
            n,
        )
        for n in (0, 2, 1, 0)
    ]
    results = iron.CarriedLoop(version, version, depth=2).calls(
        [((x, b), {"n": n}) for x, b, n in calls]
    )
    for (x, b, n), got in zip(calls, results, strict=True):
        (out,) = got.values()
        want = (x[:n].astype(np.float32) + b[:n].astype(np.float32)).astype(bfloat16)
        rows = np.asarray(out).reshape(2, 256)[:n]
        assert np.array_equal(rows.view(np.uint16), want.view(np.uint16)), n


ROWS, SEQ, D = 128, 2048, 128


class _Product(iron.Graph):
    """GEMM over the first ``n`` keys: ``a``'s columns and ``b``'s rows."""

    def body(self, a, b, *, n: Scratchpad[np.int32]):
        return GEMM.step(a[:, :n], b[:n], precision=Precision.HIGHEST)


@pytest.mark.supported_devices("npu2")
def test_calls_in_flight_on_an_xclbin_per_step_reduce_over_nothing_to_zeros():
    """Products over ``n`` = 1000 keys and over none, two in flight on an xclbin per step: numpy's within its tolerance, then numpy's zeros bit for bit.

    The bound limits the reduction, not C, so the step at 0 runs
    (``Plan.idle`` idles only a step whose bound empties every output).
    """
    product = _Product()
    version = product.compile(a=(ROWS, SEQ), b=(SEQ, D), full_elf=False)
    assert not version.plan.full_elf
    rng = np.random.default_rng(0)
    a = rng.standard_normal((ROWS, SEQ)).astype(bfloat16)
    b = rng.standard_normal((SEQ, D)).astype(bfloat16)
    first, second = iron.CarriedLoop(version, version, depth=2).calls(
        [((a, b), {"n": 1000}), ((a, b), {"n": 0})]
    )
    (full,) = first.values()
    (empty,) = second.values()
    tile_k = GEMM(M=ROWS, K=SEQ, N=D, precision=Precision.HIGHEST).tile_k
    k = -(-1000 // tile_k) * tile_k
    a_k, b_k = np.zeros_like(a[:, :k]), np.zeros_like(b[:k])
    a_k[:, :1000], b_k[:1000] = a[:, :1000], b[:1000]
    tolerance = GEMM(M=ROWS, K=k, N=D, precision=Precision.HIGHEST).tolerance()
    verdict = compare(
        np.asarray(full).reshape(ROWS, D),
        product.reference(a, b, n=1000),
        tolerance,
        bound=tolerance.bound(a_k, b_k),
    )
    assert verdict, verdict.detail
    zeros = np.asarray(product.reference(a, b, n=0)).reshape(ROWS, D)
    assert (zeros == 0).all()
    assert np.array_equal(
        np.asarray(empty).reshape(ROWS, D).view(np.uint16), zeros.view(np.uint16)
    )
