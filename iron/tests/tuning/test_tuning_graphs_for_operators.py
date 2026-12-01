# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""MHA and AXPY as graphs of IRON's existing operators, over the composition contract."""

from __future__ import annotations

import dataclasses
import logging
import re

import numpy as np
import pytest
from aie.utils import set_current_device
from ml_dtypes import bfloat16

import iron
from iron import Precision, Scratchpad
from iron.common.declare.composition import (
    Edge as CompositionEdge,
)
from iron.common.declare.composition import (
    Entry,
    Member,
    Refinement,
    Region,
    Substitution,
)
from iron.common.declare.profile import Profile
from iron.common.design import OperatorDesign
from iron.common.graph.compiled import CompiledGraph, _step_words, apply_profile
from iron.common.graph.fusion import composed
from iron.common.graph.record import Recording
from iron.common.graph.sdf import analyze
from iron.common.image.compose import fused_configuration, placer_and_transport
from iron.common.image.packaging import plan
from iron.common.image.step import EdgeKind
from iron.operators import GEMM, GEMV, MHA, ElementwiseAdd, ElementwiseMul, Softmax
from iron.tests.support import sequences
from iron.tests.support import toys_composition as toys
from iron.tests.support.tools import DEVICES
from iron.tests.support.toys_edges import member
from iron.tests.support.tuning import unbuilt
from iron.tune.autotune import Timed
from iron.tune.fusions import compare_graphs
from iron.tune.measure import Timing
from iron.tune.search import (
    AddEntry,
    Substitute,
    candidates,
    check,
    fit,
    measure,
    search,
)

pytestmark = pytest.mark.usefixtures("device")

KV_LEN, HEAD_DIM, ROWS = 128, 64, 32
SEQ = 32
# MHA pads a prefill chunk's queries to a multiple of 64: at 64 it pads none,
# so the graph and the fused MHA take one Q.
PREFILL_SEQ = 64

# Llama 3.2 1B's shipped decode and prefill mapping, at their own sizes (no padding to a
# toy size): decode packs its 32 query heads into rows, prefill chunks 128 queries over
# its 2048-token context.
LLAMA1B_DECODE = dict(heads=32, head_dim=64, kv_len=2048)
LLAMA1B_PREFILL = dict(seq=128, head_dim=64, kv_len=2048)


def _decode_region(
    kv_len: int = KV_LEN, head_dim: int = HEAD_DIM, rows: int = ROWS
) -> Region:
    return Region(
        parts=(
            Member(GEMV, dict(M=kv_len, K=head_dim, output_dtype=np.float32)),
            Member(Softmax, dict(rows=rows, cols=kv_len, input_dtype=np.float32)),
            Member(GEMV, dict(M=head_dim, K=kv_len)),
        ),
        edges=(
            CompositionEdge(0, "C", 1, "x", kind=EdgeKind.STAGED),
            CompositionEdge(1, "y", 2, "B", kind=EdgeKind.STAGED),
        ),
    )


def _prefill_region(
    seq: int = SEQ,
    kv_len: int = KV_LEN,
    head_dim: int = HEAD_DIM,
    scores_dtype: type | None = None,
) -> Region:
    qk_dims = dict(M=seq, K=head_dim, N=kv_len)
    if scores_dtype is not None:
        qk_dims = {**qk_dims, "output_dtype": scores_dtype}
    return Region(
        parts=(
            Member(GEMM, qk_dims),
            Member(ElementwiseAdd, dict(size=seq * kv_len)),
            Member(Softmax, dict(rows=seq, cols=kv_len)),
            Member(GEMM, dict(M=seq, K=kv_len, N=head_dim)),
        ),
        # The scores' tiles reach the mask in rows (a ratio), and the
        # softmax's rows join into the GEMM's tiles: both through a memtile.
        edges=(
            CompositionEdge(0, "C", 1, "a", kind=EdgeKind.STAGED),
            CompositionEdge(1, "y", 2, "x"),
            CompositionEdge(2, "y", 3, "A", kind=EdgeKind.STAGED),
        ),
    )


def _axpy_region() -> Region:
    return Region(
        parts=(
            Member(ElementwiseMul, dict(size=2048)),
            Member(ElementwiseAdd, dict(size=2048)),
        ),
        # ElementwiseMul's y has no dtype parameter (always bf16): AXPY's
        # a*x hand-off cannot be named float32, a gap this graph reports
        # rather than works around.
        edges=(CompositionEdge(0, "y", 1, "a"),),
    )


def test_the_decode_graph_round_trips_as_an_entry_and_is_proposed(tmp_path, device):
    qk, softmax, pv = toys.decode_attention_ops(KV_LEN, HEAD_DIM, ROWS)
    entry = Entry(
        root=Region(
            parts=tuple(member(op) for op in (qk, softmax, pv)),
            edges=_decode_region().edges,
        )
    )
    profile = Profile()
    profile.add_entry(entry)
    profile.save(tmp_path / "profile.json")
    loaded = Profile.load(tmp_path / "profile.json")
    assert loaded.entries() == profile.entries()
    recording = toys.decode_attention_recording("decode", qk, softmax, pv)
    calls = [Timed(recording)]
    assert any(
        entry in edit.apply(Profile()).entries()
        for edit in candidates(calls, Profile(), device)
    )


def test_the_prefill_graph_round_trips_as_an_entry_and_is_proposed(tmp_path, device):
    qk, add_mask, softmax, pv = toys.prefill_attention_ops(SEQ, KV_LEN, HEAD_DIM)
    entry = Entry(
        root=Region(
            parts=tuple(member(op) for op in (qk, add_mask, softmax, pv)),
            edges=_prefill_region().edges,
        )
    )
    profile = Profile()
    profile.add_entry(entry)
    profile.save(tmp_path / "profile.json")
    loaded = Profile.load(tmp_path / "profile.json")
    assert loaded.entries() == profile.entries()
    recording = toys.prefill_attention_recording("prefill", qk, add_mask, softmax, pv)
    calls = [Timed(recording)]
    assert any(
        entry in edit.apply(Profile()).entries()
        for edit in candidates(calls, Profile(), device)
    )


def test_the_axpy_graph_round_trips_as_an_entry_and_is_proposed(tmp_path, device):
    mul, add = toys.axpy_ops()
    entry = Entry(
        root=Region(parts=(member(mul), member(add)), edges=_axpy_region().edges)
    )
    profile = Profile()
    profile.add_entry(entry)
    profile.save(tmp_path / "profile.json")
    loaded = Profile.load(tmp_path / "profile.json")
    assert loaded.entries() == profile.entries()
    recording = toys.axpy_recording("axpy", mul, add)
    calls = [Timed(recording)]
    assert any(
        entry in edit.apply(Profile()).entries()
        for edit in candidates(calls, Profile(), device)
    )


def test_every_known_mha_mapping_composes_as_the_graph(device):
    """Replaces ``tests/applications/test_attention_shapes.py``: every known mapping composes, decode and prefill."""
    qk, softmax, pv = toys.decode_attention_ops(
        LLAMA1B_DECODE["kv_len"], LLAMA1B_DECODE["head_dim"], LLAMA1B_DECODE["heads"]
    )
    decode_entry = Entry(
        root=Region(
            parts=tuple(member(op) for op in (qk, softmax, pv)),
            edges=_decode_region().edges,
        )
    )
    decode_recording = toys.decode_attention_recording(
        "llama1b_decode", qk, softmax, pv
    )
    assert any(
        decode_entry in edit.apply(Profile()).entries()
        for edit in candidates([Timed(decode_recording)], Profile(), device)
    )

    qk, add_mask, softmax, pv = toys.prefill_attention_ops(
        LLAMA1B_PREFILL["seq"], LLAMA1B_PREFILL["kv_len"], LLAMA1B_PREFILL["head_dim"]
    )
    prefill_entry = Entry(
        root=Region(
            parts=tuple(member(op) for op in (qk, add_mask, softmax, pv)),
            edges=_prefill_region().edges,
        )
    )
    prefill_recording = toys.prefill_attention_recording(
        "llama1b_prefill", qk, add_mask, softmax, pv
    )
    assert any(
        prefill_entry in edit.apply(Profile()).entries()
        for edit in candidates([Timed(prefill_recording)], Profile(), device)
    )


def _fused_attention(which: str):
    """Return the fused ``MHA`` decode or prefill toy, its recording, and the classes of the graph it runs as."""
    if which == "decode":
        mha = toys.decode_attention_operator(KV_LEN, HEAD_DIM, ROWS)
        recording = toys.decode_attention_operator_recording("decode_mha", mha)
        return mha, recording, [ElementwiseMul, GEMV, Softmax, GEMM]
    mha = toys.prefill_attention_operator(PREFILL_SEQ, KV_LEN, HEAD_DIM)
    recording = toys.prefill_attention_operator_recording("prefill_mha", mha)
    return mha, recording, [ElementwiseMul, GEMM, ElementwiseAdd, Softmax, GEMM]


@pytest.mark.parametrize("which", ["decode", "prefill"])
def test_the_fused_mha_is_proposed_as_its_graph(which, tmp_path, device):
    """``candidates`` proposes the fused ``MHA`` run as its graph (a ``Substitution``), which round-trips.

    Its graph is proposed composed, as one region over its steps: apart it
    would pay a configuration switch a step more than the MHA. The call
    runs the graph's steps over the MHA's own buffers, and fits.
    """
    mha, recording, graph = _fused_attention(which)
    substitution = Substitution(member(mha), "graph")
    profile = Profile()
    profile.add_substitution(substitution)
    profile.save(tmp_path / "profile.json")
    assert Profile.load(tmp_path / "profile.json").substitutions() == [substitution]
    calls = [Timed(recording)]
    composed = next(
        edit
        for edit in candidates(calls, Profile(), device)
        if isinstance(edit, Substitute) and edit.substitution == substitution
    )
    (entry,) = composed.entries
    assert [m.cls for m in entry.root.steps()] == graph
    substituted = recording.substituted(profile)
    assert [type(step.op) for step in substituted.steps] == graph
    assert {h.name for h in substituted.inputs} == {"Q", "K", "V"}
    assert fit(profile, calls, device).ok


class _BoundedDecode(iron.Graph):
    """Decode's fused MHA over the keys a per-call bound ``n`` keeps."""

    def body(self, q, k, v, *, n: Scratchpad[np.int32]):
        return MHA.step(
            q, K=k[:, :n], V=v[:, :n], heads_interleaved=True, kv_interleaved=False
        )


def test_an_mha_its_call_bounds_is_not_run_as_its_graph(device):
    """A decode MHA whose keys a per-call bound cuts is proposed as no graph, whose mask and ``Softmax`` span every key."""
    recording = _BoundedDecode().record(
        q=(1, ROWS, HEAD_DIM), k=(1, KV_LEN, HEAD_DIM), v=(1, KV_LEN, HEAD_DIM)
    )
    calls = [Timed(recording, values={"n": KV_LEN // 2})]
    assert not [
        edit
        for edit in candidates(calls, Profile(), device)
        if isinstance(edit, Substitute)
    ]


def test_a_region_and_a_substitution_of_its_step_are_refused_together(device):
    """A region and a substitution of one of its steps, both proposed from blank, are refused together by ``fit``, and none is proposed beside the region."""
    qk, softmax, pv = toys.decode_attention_ops(KV_LEN, HEAD_DIM, ROWS)
    recording = toys.decode_attention_recording("decode_both", qk, softmax, pv)
    calls = [Timed(recording)]
    blank = list(candidates(calls, Profile(), device))
    (region,) = [
        edit
        for edit in blank
        if isinstance(edit, AddEntry)
        and isinstance(edit.entry.root, Region)
        and [m.cls for m in edit.entry.root.steps()] == [GEMV, Softmax, GEMV]
        and not any(m.tunables for m in edit.entry.root.steps())
    ]
    (substitute,) = [
        edit
        for edit in blank
        if isinstance(edit, Substitute) and edit.substitution.member == member(pv)
    ]
    verdict = fit(substitute.apply(region.apply(Profile())), calls, device)
    assert not verdict.ok and verdict.stage == "counts"
    assert "which a substitution runs as" in (verdict.why or "")
    assert not any(
        isinstance(edit, Substitute)
        for edit in candidates(calls, region.apply(Profile()), device)
    )


def test_a_later_shape_s_graph_is_proposed_beside_an_earlier_substitution(device):
    """With decode's MHA run as its graph, the prefill MHA beside it is still proposed as its graph composed."""
    decode = toys.decode_attention_operator(KV_LEN, HEAD_DIM, ROWS)
    prefill = toys.prefill_attention_operator(PREFILL_SEQ, KV_LEN, HEAD_DIM)
    recording = Recording.of_steps(
        "two_mhas",
        sequences.steps(
            (decode, "Qd", "Kd", "Vd", "out_d"), (prefill, "Qp", "Kp", "Vp", "out_p")
        ),
        ["Qd", "Kd", "Vd", "Qp", "Kp", "Vp"],
        ["out_d", "out_p"],
    )
    profile = Profile()
    profile.add_substitution(Substitution(member(decode), "graph"))
    composed = [
        edit
        for edit in candidates([Timed(recording)], profile, device)
        if isinstance(edit, Substitute)
        and edit.substitution.member == member(prefill)
        and edit.entries
    ]
    assert composed
    for edit in composed:
        (entry,) = edit.entries
        assert [m.cls for m in entry.root.steps()] == [
            ElementwiseMul,
            GEMM,
            ElementwiseAdd,
            Softmax,
            GEMM,
        ]


def test_a_shape_an_earlier_graph_also_makes_is_proposed_as_its_own_graph(device):
    """Beside decode's MHA run as its graph, a GEMV of the graph's scores GEMV's shape is proposed as GEMM, the graph's own left as it is."""
    mha = toys.decode_attention_operator(KV_LEN, HEAD_DIM, ROWS)
    alone = Profile()
    alone.add_substitution(Substitution(member(mha), "graph"))
    graph = toys.decode_attention_operator_recording("scores_of", mha).substituted(
        alone
    )
    (scores,) = [s.op for s in graph.steps if isinstance(s.op, GEMV)]
    twin = GEMV(**{n: vars(scores)[n] for n in scores.given})
    recording = Recording.of_steps(
        "mha_and_twin",
        sequences.steps((mha, "Q", "K", "V", "out"), (twin, "A", "B", "C")),
        ["Q", "K", "V", "A", "B"],
        ["out", "C"],
    )
    proposed = [
        edit
        for edit in candidates([Timed(recording)], alone, device)
        if isinstance(edit, Substitute)
    ]
    assert Substitution(member(twin), "gemm") in [e.substitution for e in proposed]


# npu1's waits on host 203.
@pytest.mark.supported_devices("npu2")
def test_the_graph_composed_is_no_worse_than_the_graph_alone(device):
    """With both sides running the fused MHA as its graph, a region over the graph's steps is held no worse than the graph alone, step for step."""
    mha = toys.decode_attention_operator(KV_LEN, HEAD_DIM, ROWS)
    calls = [Timed(toys.decode_attention_operator_recording("decode_paired", mha))]
    substitution = Substitution(member(mha), "graph")
    composed = next(
        edit
        for edit in candidates(calls, Profile(), device)
        if isinstance(edit, Substitute)
        and edit.substitution == substitution
        and edit.entries
    )
    alone = Profile()
    alone.add_substitution(substitution)
    with_entries = composed.apply(Profile())
    result = check(with_entries, alone, calls, device, Refinement.NO_WORSE)
    assert result.ok, result.why


# npu1's waits on host 203.
@pytest.mark.supported_devices("npu2")
def test_the_fused_mha_run_as_its_composed_graph_is_no_worse(device):
    """Decode's fused ``MHA`` run as its graph composed, the region ``candidates`` proposes first, is no worse than the MHA itself."""
    _, recording, _ = _fused_attention("decode")
    calls = [Timed(recording)]
    composed = next(
        edit
        for edit in candidates(calls, Profile(), device)
        if isinstance(edit, Substitute)
    )
    profile = composed.apply(Profile())
    result = check(profile, Profile(), calls, device, Refinement.NO_WORSE)
    assert result.ok, result.why


# npu1's waits on host 203.
@pytest.mark.supported_devices("npu2")
@pytest.mark.parametrize("which", ["decode", "prefill"])
def test_the_fused_mha_run_as_its_graph_is_no_worse(which, device):
    """The fused ``MHA`` run as its graph is no worse than the MHA itself against its reference: float32 scores, float32 sums."""
    mha, recording, _ = _fused_attention(which)
    profile = Profile()
    profile.add_substitution(Substitution(member(mha), "graph"))
    result = check(profile, Profile(), [Timed(recording)], device, Refinement.NO_WORSE)
    assert result.ok, result.why


def test_prefill_s_float32_scores_do_not_fit_the_bf16_mask_add(device):
    """GEMM can keep ``Q K^T`` in float32 (``output_dtype``), but the mask's ElementwiseAdd reads only bf16.

    The two ends are then not one buffer, which the analysis refuses: the
    prefill graph cannot keep its scores in float32 into the mask until an
    elementwise operator reads float32.
    """
    qk = GEMM(
        M=SEQ,
        K=HEAD_DIM,
        N=KV_LEN,
        b_col_maj=True,
        precision=Precision.MEDIUM,
        output_dtype=np.float32,
    )
    _, add_mask, softmax, pv = toys.prefill_attention_ops(SEQ, KV_LEN, HEAD_DIM)
    recording = toys.prefill_attention_recording(
        "prefill_f32_scores", qk, add_mask, softmax, pv
    )
    region = _prefill_region(SEQ, KV_LEN, HEAD_DIM, scores_dtype=np.float32)
    with pytest.raises(ValueError, match="not one buffer"):
        analyze(region, recording, device)


# npu1's waits on host 203.
@pytest.mark.supported_devices("npu2")
@pytest.mark.parametrize(
    "rows, kv_len",
    [
        (
            32,
            128,
        ),  # padding rows free of NaN (iron/tests/operators/test_mha_bounded_rows.py)
        (16, 128),  # NaN or stale data past the bound
        (32, 96),  # a call whose queries start mid-block
    ],
    ids=["padding_free_of_nan", "stale_past_bound", "mid_block_start"],
)
def test_decode_graph_is_no_worse_than_its_own_untuned_build(rows, kv_len, device):
    qk, softmax, pv = toys.decode_attention_ops(kv_len, HEAD_DIM, rows)
    recording = toys.decode_attention_recording("decode_bounded", qk, softmax, pv)
    region = _decode_region(kv_len, HEAD_DIM, rows)
    profile, base = Profile(), Profile()
    profile.add_entry(Entry(root=region))
    result = check(profile, base, [Timed(recording)], device, Refinement.NO_WORSE)
    assert result.ok, result.why


@pytest.mark.supported_devices("npu1", "npu2")
@pytest.mark.parametrize("position", [1023, 32703])
def test_decode_graph_holds_deep_cache_accuracy(position, device):
    """The fused ``MHA`` reading the cache up to ``position``, run as its graph, is no worse than itself.

    Ports the deep-cache positions of ``test_mha_long_context.py``. Its scores keep float32 into a softmax over the whole row, and P V sums
    in float32 in a GEMM, whose K tiles: past a core's memory (32703) the
    softmax's row streams.
    """
    mha = toys.decode_attention_operator(position + 1, HEAD_DIM, ROWS)
    recording = toys.decode_attention_operator_recording(
        f"decode_mha_at_{position}", mha
    )
    profile = Profile()
    profile.add_substitution(Substitution(member(mha), "graph"))
    result = check(profile, Profile(), [Timed(recording)], device, Refinement.NO_WORSE)
    assert result.ok, result.why


# Where attention's GEMMs compose beside another operator on the device: npu1's
# runs wait to be checked on an npu1 host (they compile and fit here).
_GEMM_COMPOSED = [
    pytest.param(name, id=f"device_{name}", marks=() if name == "npu2" else unbuilt)
    for name in sorted(DEVICES)
]


def test_prefill_scores_stage_into_the_mask_add_and_fit(device):
    """Prefill's float32 scores, QK^T's column halves, staged into the mask add's rows, which stream into the softmax: the region fits.

    A memtile joins the halves and reads them out a row at a time.
    """
    qk, add_mask, softmax, _ = toys.prefill_attention_ops(
        SEQ, KV_LEN, HEAD_DIM, scores=np.float32
    )
    recording = toys.prefill_scores_recording("prefill_scores", qk, add_mask, softmax)
    profile = Profile()
    profile.add_entry(Entry(root=toys.prefill_scores_region(qk, add_mask, softmax)))
    result = fit(profile, [Timed(recording)], device)
    assert result.ok, result.why


@pytest.mark.supported_devices("npu2")
def test_prefill_scores_staged_into_the_mask_add_are_bit_identical(device):
    """The scores' restage moves the same float32 values the host round trip does: the region is bit-identical to its steps run apart."""
    qk, add_mask, softmax, _ = toys.prefill_attention_ops(
        SEQ, KV_LEN, HEAD_DIM, scores=np.float32
    )
    recording = toys.prefill_scores_recording("prefill_scores", qk, add_mask, softmax)
    profile = Profile()
    profile.add_entry(Entry(root=toys.prefill_scores_region(qk, add_mask, softmax)))
    result = check(profile, Profile(), [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.parametrize("device", _GEMM_COMPOSED, indirect=True)
@pytest.mark.supported_devices("npu1", "npu2")
def test_prefill_graph_is_no_worse_than_its_own_untuned_build(device):
    qk, add_mask, softmax, pv = toys.prefill_attention_ops(SEQ, KV_LEN, HEAD_DIM)
    recording = toys.prefill_attention_recording("prefill", qk, add_mask, softmax, pv)
    profile, base = Profile(), Profile()
    profile.add_entry(Entry(root=_prefill_region()))
    result = check(profile, base, [Timed(recording)], device, Refinement.NO_WORSE)
    assert result.ok, result.why


@pytest.mark.supported_devices("npu1", "npu2")
def test_decode_graph_is_no_worse_than_the_fused_mha_it_replaces(device):
    """Held to the fused ``MHA`` operator it replaces, over its own Q, K and V, the graph's float32 scores are no worse."""
    mha = toys.decode_attention_operator(KV_LEN, HEAD_DIM, ROWS)
    graph_recording, region = toys.decode_attention_graph(mha)
    operator_recording = toys.decode_attention_operator_recording("decode_mha", mha)
    profile = Profile()
    profile.add_entry(Entry(root=region))
    result = check(
        profile,
        Profile(),
        [Timed(graph_recording)],
        device,
        Refinement.NO_WORSE,
        base_calls=[Timed(operator_recording)],
    )
    assert result.ok, result.why


def test_the_prefill_region_on_npu1_spreads_its_coupled_packet_fills_and_fits():
    """On npu1 the prefill region places only over packets: its coupled fills each take a shim channel, so fit admits it and the build takes packets.

    Its mask's lanes feed the add, softmax and PV GEMM, which advance
    together, and take more objects a call than their fifos hold: on one
    channel, each sent a whole call after another's, they deadlock (the
    Phoenix run's command timeout, three of its lanes on one channel).
    """
    device = DEVICES["npu1"]()
    with set_current_device(device):
        qk, add_mask, softmax, pv = toys.prefill_attention_ops(SEQ, KV_LEN, HEAD_DIM)
        recording = toys.prefill_attention_recording(
            "prefill", qk, add_mask, softmax, pv
        )
        profile = Profile()
        profile.add_entry(Entry(root=_prefill_region()))
        result = fit(profile, [Timed(recording)], device)
        assert result.ok, result.why
        _, (fusion,) = composed(recording, profile)
        designs = [
            OperatorDesign(recording.steps[j].op.resolved(device)) for j in fusion.steps
        ]
        _, chosen, refused = placer_and_transport(fusion, designs)
        assert refused is None and chosen.packets, refused
        _, arrays = fused_configuration("prefill", chosen, designs)
    (mask,) = [b for b in arrays[1].op.buffers if b.name == "b"]
    assert mask.spread is not None
    assert len(set(mask.spread)) == mask.lanes


@pytest.mark.supported_devices("npu2")
def test_the_prefill_region_over_packets_spreads_its_coupled_fills_and_is_bit_identical(
    device,
):
    """The prefill region over packet flows, as npu1 must build it: its coupled fills spread over shim channels, bit-identical to its steps apart.

    The mask's lanes feed the add, softmax and PV GEMM, which advance
    together and take more objects a call than their fifos hold: on one
    channel, each sent a whole call after another's, they would deadlock.
    """
    qk, add_mask, softmax, pv = toys.prefill_attention_ops(SEQ, KV_LEN, HEAD_DIM)
    recording = toys.prefill_attention_recording("prefill", qk, add_mask, softmax, pv)
    profile = Profile()
    profile.add_entry(Entry(root=_prefill_region()))
    call = Timed(recording)
    versions = []
    for given, packets in ((Profile(), False), (profile, True)):
        steps, fused, packing = apply_profile(call.recording, given, device)
        fused = tuple(dataclasses.replace(f, packets=packets, drains=1) for f in fused)
        chosen = plan(device, steps, True, step_words=_step_words(steps), fusions=fused)
        versions.append(CompiledGraph(steps, chosen, fusions=fused, packing=packing))
    lowered = versions[1].artifacts.entry.lowered_mlir
    assert lowered is not None
    sends = re.findall(
        r"shim_dma_allocation @\w+\(%(\w+), MM2S, (\d+), <pkt_id", lowered.read_text()
    )
    lanes = next(b for b in add_mask.resolved(device).buffers if b.name == "b").lanes
    assert len(set(sends)) >= lanes, sends
    compare_graphs(call, *versions, timing=Timing(rounds=1, calls=1))


def test_the_prefill_graph_composed_is_past_npu1_s_memtiles():
    """On npu1 the prefill graph reads 25 fifo ends on memtiles, past its four's 24 input channels: fit refuses it at counts."""
    device = DEVICES["npu1"]()
    mha = toys.prefill_attention_operator(PREFILL_SEQ, KV_LEN, HEAD_DIM)
    with set_current_device(device):
        graph_recording, region = toys.prefill_attention_graph(mha, scores=np.float32)
        profile = Profile()
        profile.add_entry(Entry(root=region))
        result = fit(profile, [Timed(graph_recording)], device)
    assert not result.ok
    assert result.stage == "counts"
    assert "memtile DMA channels, past the" in (result.why or "")


# npu1's memtiles hold no placement of it (above).
@pytest.mark.supported_devices("npu2")
def test_prefill_graph_is_no_worse_than_the_fused_mha_it_replaces(device):
    """Held to the fused ``MHA`` operator it replaces, over its own Q, K and V, scores matched to its own float32 setting, the graph is no worse."""
    mha = toys.prefill_attention_operator(PREFILL_SEQ, KV_LEN, HEAD_DIM)
    graph_recording, region = toys.prefill_attention_graph(mha, scores=np.float32)
    operator_recording = toys.prefill_attention_operator_recording("prefill_mha", mha)
    profile = Profile()
    profile.add_entry(Entry(root=region))
    result = check(
        profile,
        Profile(),
        [Timed(graph_recording)],
        device,
        Refinement.NO_WORSE,
        base_calls=[Timed(operator_recording)],
    )
    assert result.ok, result.why


@pytest.mark.supported_devices("npu1", "npu2")
def test_a_bf16_mul_then_add_hand_off_is_refused_against_the_fused_axpy(device):
    """``AXPY`` keeps ``scalar_factor * x`` at float32 before the add; the graph's bf16 ``mid`` is refused against it."""
    mul, add = toys.axpy_ops()
    graph_recording = toys.axpy_recording("axpy_vs_fused", mul, add)
    axpy = toys.axpy_operator(size=mul.size, tile=mul.tile_size)
    operator_recording = toys.axpy_operator_recording("axpy_fused", axpy)
    constant_a = np.full(mul.size, axpy.scalar_factor, dtype=bfloat16)
    profile = Profile()
    profile.add_entry(Entry(root=_axpy_region()))
    result = check(
        profile,
        Profile(),
        [Timed(graph_recording, contents={"a": constant_a})],
        device,
        Refinement.NO_WORSE,
        base_calls=[Timed(operator_recording)],
    )
    assert not result.ok
    assert "out is worse" in (result.why or "")


@pytest.mark.extensive
# npu1's waits on host 203.
@pytest.mark.supported_devices("npu2")
def test_exact_takes_beside_the_mha_run_as_its_graph_hold_to_the_profile_so_far(
    device, caplog
):
    """Exact takes after the fused MHA is run as its graph are checked against the profile so far, which no longer matches ``start`` bit for bit."""
    mha = toys.prefill_attention_operator(PREFILL_SEQ, KV_LEN, HEAD_DIM)
    calls = [Timed(toys.prefill_attention_operator_recording("prefill_takes", mha))]
    start = Profile()
    with caplog.at_level(logging.INFO, logger="iron.tune.search"):
        tuned = search(calls, start, device)
    taken = [
        record.args[0]
        for record in caplog.records
        if record.msg.startswith("search: %s fails its check")
    ]
    assert not [edit for edit in taken if edit.refinement is Refinement.EXACT]
    assert Substitution(member(mha), "graph") in tuned.substitutions()
    result = check(tuned, start, calls, device, Refinement.NO_WORSE)
    assert result.ok, result.why


@pytest.mark.extensive
# npu1's waits on host 203.
@pytest.mark.supported_devices("npu2")
def test_search_composes_the_decode_graph_where_it_pays(device):
    qk, softmax, pv = toys.decode_attention_ops(KV_LEN, HEAD_DIM, ROWS)
    entry = Entry(
        root=Region(
            parts=tuple(member(op) for op in (qk, softmax, pv)),
            edges=_decode_region().edges,
        )
    )
    recording = toys.decode_attention_recording("decode_search", qk, softmax, pv)
    calls = [Timed(recording)]
    start = Profile()
    with_entry = Profile()
    with_entry.add_entry(entry)
    ratio = measure(with_entry, start, calls, device).ratio
    tuned = search(calls, start, device)
    # Where the graph composed pays, what search keeps is at least as fast (a
    # later round may hold an edge or batch calls on top).
    if ratio < 0.95:
        assert measure(tuned, with_entry, calls, device).ratio < 1.05
    if ratio > 1.05:
        assert entry not in tuned.entries()
    result = check(tuned, start, calls, device, Refinement.NO_WORSE)
    assert result.ok, result.why


@pytest.mark.extensive
@pytest.mark.parametrize("device", _GEMM_COMPOSED, indirect=True)
@pytest.mark.supported_devices("npu1", "npu2")
def test_search_composes_the_prefill_graph_where_it_pays(device):
    qk, add_mask, softmax, pv = toys.prefill_attention_ops(SEQ, KV_LEN, HEAD_DIM)
    entry = Entry(
        root=Region(
            parts=tuple(member(op) for op in (qk, add_mask, softmax, pv)),
            edges=_prefill_region().edges,
        )
    )
    recording = toys.prefill_attention_recording(
        "prefill_search", qk, add_mask, softmax, pv
    )
    calls = [Timed(recording)]
    start = Profile()
    with_entry = Profile()
    with_entry.add_entry(entry)
    ratio = measure(with_entry, start, calls, device).ratio
    tuned = search(calls, start, device)
    # Where the graph composed pays, what search keeps is at least as fast (a
    # later round may hold an edge or batch calls on top).
    if ratio < 0.95:
        assert measure(tuned, with_entry, calls, device).ratio < 1.05
    if ratio > 1.05:
        assert entry not in tuned.entries()
    result = check(tuned, start, calls, device, Refinement.NO_WORSE)
    assert result.ok, result.why


@pytest.mark.extensive
@pytest.mark.supported_devices("npu1", "npu2")
def test_search_composes_the_axpy_graph_where_it_pays(device):
    mul, add = toys.axpy_ops()
    entry = Entry(
        root=Region(parts=(member(mul), member(add)), edges=_axpy_region().edges)
    )
    recording = toys.axpy_recording("axpy_search", mul, add)
    calls = [Timed(recording)]
    start = Profile()
    with_entry = Profile()
    with_entry.add_entry(entry)
    ratio = measure(with_entry, start, calls, device).ratio
    tuned = search(calls, start, device)
    # Where the window pays, what search keeps is at least as fast (a later
    # round may widen it on top).
    if ratio < 0.95:
        assert measure(tuned, with_entry, calls, device).ratio < 1.05
    if ratio > 1.05:
        assert entry not in tuned.entries()
    result = check(tuned, start, calls, device, Refinement.NO_WORSE)
    assert result.ok, result.why
