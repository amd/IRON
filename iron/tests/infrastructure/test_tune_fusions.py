# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Fusions' building blocks: a call's points, standalone runs, group placement and two builds compared.

Device-free but where a test is marked for a device.
"""

import hashlib
from pathlib import Path

import aie.utils as aie_utils
import numpy as np
import pytest
from aie.helpers.taplib import TensorAccessPattern
from aie.iron.device import from_name

import iron
from iron import Profile, Scratchpad
from iron.common.declare.composition import Configuration, Entry, Member
from iron.common.design import OperatorDesign
from iron.common.graph.compiled import CompiledGraph, _step_words, apply_profile
from iron.common.graph.fusion import candidates
from iron.common.image.compose import SHIM_SHORT, fits
from iron.common.image.packaging import plan
from iron.common.image.step import Edge, Fusion, FusionKind
from iron.operators.copy import Copy
from iron.operators.elementwise_add import ElementwiseAdd
from iron.operators.elementwise_mul import ElementwiseMul
from iron.operators.gemv import GEMV
from iron.operators.relu import ReLU
from iron.operators.rms_norm import RMSNorm
from iron.operators.silu import SiLU
from iron.operators.tanh import Tanh
from iron.tests.support.graphs import Rotate
from iron.tests.support.llama_model import small
from iron.tune.autotune import Point, Timed
from iron.tune.fusions import (
    _bound_points,
    _gather_table_rows,
    compare_graphs,
    group_fit_verdict,
)
from iron.tune.measure import (
    Standalone,
    Timing,
)

pytestmark = pytest.mark.usefixtures("npu2")

LLAMA_NPU2_PROFILE = Profile.load(
    Path(__file__).resolve().parents[2] / "applications/llama/profiles/npu2.json"
)
LLAMA_NPU1_PROFILE = Profile.load(
    Path(__file__).resolve().parents[2] / "applications/llama/profiles/npu1.json"
)


# ---------------------------------------------------------------------------
# A call's points.
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def llama_recordings():
    model = small()
    decode_shapes, prompt_shapes = model.shapes()
    C = model.config.prefill_chunk
    decode = Timed(model.record(**decode_shapes), values=dict(position=0, token=0))
    prompt = Timed(
        model.record(**prompt_shapes),
        values=dict(position=C - 1, token=0, start=0, rows=C, rope_start=0),
    )
    return decode, prompt


def test_op_values_falls_back_to_the_calls_own_value_a_point_does_not_give():
    """A point need not repeat every per-call value the call itself already gives.

    ``n`` comes from ``Timed.values`` alone since neither point moves it, both folding into the one identity it gives.
    """
    recording = Rotate().record(x=(256, 64), angles=(256, 64))
    call = Timed(recording, values={"n": 128}, points=[Point(0.4, {}), Point(0.6, {})])
    [op] = {s.op for s in recording.steps}
    assert call.op_points(op) == [(1.0, {"valid": 128, "valid_angles": 128})]


def test_one_point_times_an_operator_where_the_point_says():
    """A call timed at one point (``--points 1``) times its operators at that point's values, not the call's own."""
    recording = Rotate().record(x=(256, 64), angles=(256, 64))
    call = Timed(recording, values={"n": 128}, points=[Point(1.0, {"n": 64})])
    [op] = {s.op for s in recording.steps}
    assert call.op_points(op) == [(1.0, {"valid": 64, "valid_angles": 64})]


# ---------------------------------------------------------------------------
# A standalone run of several steps, fused or packed.
# ---------------------------------------------------------------------------


def test_standalone_refuses_shared_buffers_for_a_fused_edge():
    """Not distinct, a repeat past the first resolves an edge's buffer name from another repeat's canonical slot, silently unwiring the feed.

    A pack or a merge takes no edges, so it is spared the refusal below.
    """
    dev = aie_utils.ensure_current_device()
    silu = SiLU(size=2048, tile_size=2048, num_aie_columns=1).resolved(dev)
    mul = ElementwiseMul(size=2048, tile_size=2048, num_aie_columns=1).resolved(dev)
    fusion = Fusion(FusionKind.STREAM, (0, 1), (Edge(0, "y", 1, "a"),))
    with pytest.raises(ValueError, match="distinct=True"):
        Standalone("x", [silu, mul], distinct=False, fusions=[fusion], full_elf=True)


def test_standalone_allows_shared_buffers_for_a_pack():
    dev = aie_utils.ensure_current_device()
    a = SiLU(size=2048, tile_size=2048, num_aie_columns=1).resolved(dev)
    b = SiLU(size=4096, tile_size=4096, num_aie_columns=1).resolved(dev)
    fusion = Fusion(FusionKind.PACK, (0, 1))
    Standalone("x", [a, b], distinct=False, fusions=[fusion], full_elf=True)


# ---------------------------------------------------------------------------
# group_fit_verdict: whether steps share one device, cached.
# ---------------------------------------------------------------------------


def _merge_members(dev, add_cols=None):
    """RMSNorm -> GEMV -> ElementwiseAdd at Llama 1B decode's own shape (``rows=1``, ``M=K=2048``).

    The profile's own widths do not co-reside; narrowing ElementwiseAdd alone lets them.
    """
    rms = LLAMA_NPU2_PROFILE.make(RMSNorm, rows=1, tile_size=2048, weighted=True)
    gemv = LLAMA_NPU2_PROFILE.make(GEMV, M=2048, K=2048)
    add = LLAMA_NPU2_PROFILE.make(ElementwiseAdd, size=2048)
    if add_cols is not None:
        add = add._with_tunables(num_aie_columns=add_cols)
    return rms.resolved(dev), gemv.resolved(dev), add.resolved(dev)


def test_group_fit_verdict_finds_the_merge_that_only_fits_narrowed(tmp_path):
    """As circuits the merge fits only with its add narrowed; with packet fills, at its own widths."""
    dev = aie_utils.ensure_current_device()
    rms, gemv, add = _merge_members(dev)
    kind = FusionKind.MERGE
    circuits = group_fit_verdict(
        [rms, gemv, add], tmp_path, kind=kind, packet_fills=False
    )
    assert circuits is not None and SHIM_SHORT in circuits
    assert group_fit_verdict([rms, gemv, add], tmp_path, kind=kind) is None
    _, _, narrow_add = _merge_members(dev, add_cols=2)
    assert (
        group_fit_verdict(
            [rms, gemv, narrow_add], tmp_path, kind=kind, packet_fills=False
        )
        is None
    )


def test_group_fit_verdict_misses_a_record_keyed_on_recipes_alone(tmp_path):
    """A verdict cached by recipe hash alone, never read.

    The real key is the composed module's own text plus each design's build, which cannot collide with a recipe-only one.
    """
    dev = aie_utils.ensure_current_device()
    ops = [
        SiLU(size=2048, tile_size=2048, num_aie_columns=1).resolved(dev),
        ElementwiseMul(size=2048, tile_size=2048, num_aie_columns=1).resolved(dev),
    ]
    designs = [OperatorDesign(op.resolved()) for op in ops]
    recipe_only_key = hashlib.sha256(
        repr(sorted(d.compilable().recipe_hash for d in designs)).encode()
    ).hexdigest()[:24]
    (tmp_path / recipe_only_key).write_text(
        "refused: a verdict from a key that never composed these designs"
    )

    # These two co-reside; a verdict read from the stale record above would
    # wrongly refuse them. The real key is the composed module's own text,
    # which cannot be the recipe-only one above.
    assert group_fit_verdict(ops, tmp_path, kind=FusionKind.MERGE) is None


def test_group_fit_verdict_caches_a_different_record_for_a_different_kind(tmp_path):
    """The module ``fits`` composes differs by kind even over the same designs: a pack gives each member its own array, a merge shares one by identity.

    So each kind gets its own cache record, never reusing the other's verdict.
    """
    dev = aie_utils.ensure_current_device()
    a = SiLU(size=2048, tile_size=2048, num_aie_columns=1).resolved(dev)
    b = SiLU(size=2048, tile_size=2048, num_aie_columns=1).resolved(dev)
    group_fit_verdict([a, b], tmp_path, kind=FusionKind.PACK)
    group_fit_verdict([a, b], tmp_path, kind=FusionKind.MERGE)
    assert len(list(tmp_path.iterdir())) == 2


# ---------------------------------------------------------------------------
# Two builds of a call compared at its bound points.
# ---------------------------------------------------------------------------


class BoundedChain(iron.Graph):
    def body(self, x, *, n: Scratchpad[np.int32]):
        return Tanh.step(ReLU.step(x[:n], num_aie_columns=4), num_aie_columns=4)


@pytest.mark.supported_devices("npu2")
@pytest.mark.parametrize("full_elf", [True, False])
def test_a_narrowed_packing_holds_bit_identical_at_partial_bounds(full_elf):
    """A configuration narrowing two bounded steps, against them unpacked at the full bound and at half of it.

    A narrowed design whose per-call values went unwritten agrees at the full bound but not at half (``compare_graphs`` raises).
    """
    dev = aie_utils.ensure_current_device()
    call = Timed(BoundedChain().record(x=(4096,)), values=dict(n=4096))
    assert _bound_points(call.recording, call.values) == [dict(n=2048)]
    packed = Profile()
    packed.add_entry(
        Entry(
            Configuration(
                parts=(
                    Member(ReLU, dict(size=4096), {"num_aie_columns": 2}),
                    Member(Tanh, dict(size=4096), {"num_aie_columns": 2}),
                )
            )
        )
    )
    versions = []
    for profile in (Profile(), packed):
        recording, fused, packing = apply_profile(call.recording, profile, dev)
        chosen = plan(
            dev, recording, full_elf, step_words=_step_words(recording), fusions=fused
        )
        versions.append(
            CompiledGraph(recording, chosen, fusions=fused, packing=packing)
        )
    merged = (
        () if full_elf else (Fusion(FusionKind.MERGE, (0, 1), packets=False, drains=1),)
    )
    assert versions[1].sequence.fusions == merged
    compare_graphs(call, *versions, timing=Timing(rounds=1, calls=2))


def test_bound_points_confirm_a_prompt_chunk_at_partial_rows(llama_recordings):
    """A full chunk runs every bound at its largest, where a design reading its rows wrongly still agrees.

    Confirmation also runs each bound halved: a full chunk's rows ending at half the position would be queries past their keys, which MHA refuses.
    """
    _, prompt = llama_recordings
    recording, values = prompt.recording, prompt.values
    points = _bound_points(recording, values)
    assert {**values, "rows": values["rows"] // 2} in points
    assert {**values, "position": values["position"] // 2} not in points
    assert dict(values) not in points
    for point in points:
        recording.check_limits(point)


def test_gather_table_rows_names_an_input_roles_ids_handle(llama_recordings):
    """The prompt chunk's embedding reads its ``ids`` input through a ``Gather``; its table row count is what ``drawn_inputs`` draws random ids within.

    Not raw bytes, which range past any real vocabulary and ``Gather.control_words`` refuses.
    """
    _, prompt = llama_recordings
    recording = prompt.recording
    table_rows = _gather_table_rows(recording)
    [ids] = [h for h in recording.inputs if h.role == "input"]
    assert table_rows == {ids.name: 1024}

    gather = next(s for s in recording.steps if s.gather is not None)
    rng = np.random.default_rng(0)
    bounded = rng.integers(0, table_rows[ids.name], ids.shape).astype(ids.dtype)
    gather.op.control_words(bounded, address=0)  # must not raise

    raw = rng.integers(0, 2**31, ids.shape, dtype=np.int64).astype(ids.dtype)
    with pytest.raises(IndexError, match="gathering"):
        gather.op.control_words(raw, address=0)


# ---------------------------------------------------------------------------
# What a group's composed module refuses or counts.
# ---------------------------------------------------------------------------


class LongChain(iron.Graph):
    """Ten elementwise steps, each reading the last: one stream if it fits."""

    def body(self, x):
        for _ in range(5):
            x = Tanh.step(ReLU.step(x, num_aie_columns=1), num_aie_columns=1)
        return x


def test_a_stream_window_is_bounded_by_the_array_not_a_count():
    """A stream window may hold as many steps as the array has cores: the whole ten-step chain is a candidate, where a fixed cap of eight left it out."""
    recording = LongChain().record(x=(2048,))
    found = candidates(recording, (FusionKind.STREAM,))
    assert max(len(f.steps) for f in found) == len(recording.steps) == 10


class _UnnamedLane(ElementwiseAdd):
    """ElementwiseAdd whose sequence fills its two-lane ``a`` naming no lane: a bug in an operator's own sequence."""

    def sequence(self, rt):
        self.a.fill()


def test_a_sequence_bug_composing_a_group_raises_rather_than_refuses(tmp_path):
    """Composing a group, an operator's ValueError escapes ``group_fit_verdict``; only the placer's MLIRError and the typed refusals are its verdicts."""
    op = _UnnamedLane(size=2048, tile_size=256, num_aie_columns=2)
    with pytest.raises(ValueError, match="name a lane"):
        group_fit_verdict([op], fit_cache=tmp_path)


def test_a_drain_join_no_descriptor_takes_is_refused(tmp_path):
    """Two 2-lane ReLUs packed on a one-column npu2 run the shim short; their drains joined two to a host lane walk no one descriptor: refused.

    A verdict, not a raise: ``group_fit_verdict`` retries a group short of
    shim channels with its drains joined.
    """
    npu2 = from_name("npu2", n_cols=1)
    with aie_utils.set_current_device(npu2):
        ops = [
            ReLU(
                size=(1 << 22) + 4096 * k,
                tile_size=256,
                num_aie_columns=1,
                num_channels=2,
            ).resolved(npu2)
            for k in range(2)
        ]
        refused = group_fit_verdict(ops, kind=FusionKind.PACK, fit_cache=tmp_path)
    assert refused is not None and "no one-descriptor host pattern" in refused


def test_a_group_loaded_as_control_packets_counts_the_overlays_shim_channel(tmp_path):
    """An add and a 2-lane ReLU packed on a one-column npu2 need three of its shim's two sending channels; control packets take one more.

    fit's verdict (``group_fit_verdict``) and the build's (``compose.fits``)
    count it alike, as aiecc's placer does.
    """
    npu2 = from_name("npu2", n_cols=1)
    with aie_utils.set_current_device(npu2):
        ops = [
            ElementwiseAdd(size=4096, tile_size=256, num_aie_columns=1).resolved(npu2),
            ReLU(size=4096, tile_size=256, num_aie_columns=1, num_channels=2).resolved(
                npu2
            ),
        ]
        verdicts = [
            group_fit_verdict(
                ops,
                kind=FusionKind.PACK,
                fit_cache=tmp_path,
                packet_fills=False,
                streams=streams,
            )
            for streams in (False, True)
        ]
        designs = {str(k): OperatorDesign(op) for k, op in enumerate(ops)}
        built = [
            fits(designs, fusion=Fusion(FusionKind.PACK, (0, 1)), streams=streams)
            for streams in (False, True)
        ]
    for plain, streamed in (verdicts, built):
        assert plain is not None and "2/2 output channels used" in plain
        assert streamed is not None and "3/2 output channels used" in streamed


def test_the_control_overlay_is_not_counted_where_it_shares_a_channel(tmp_path):
    """A 2-lane ReLU takes both of a one-column npu2's shim sending channels, and still places loaded as control packets: no channel over-counted.

    The overlay shares MM2S 0 with the packet-switched fill. Beside the pack the overlay does push past the channels
    (``test_a_group_loaded_as_control_packets_counts_the_overlays_shim_channel``).
    """
    npu2 = from_name("npu2", n_cols=1)
    with aie_utils.set_current_device(npu2):
        relu = ReLU(
            size=4096, tile_size=256, num_aie_columns=1, num_channels=2
        ).resolved(npu2)
        assert group_fit_verdict([relu], fit_cache=tmp_path, streams=True) is None
        assert fits({"0": OperatorDesign(relu)}, streams=True) is None


def test_a_bounded_copy_no_descriptor_takes_is_refused(tmp_path):
    """A Copy bounded on its first axis, each bounded row 1032 strided rows of 1032, fits no one descriptor: a verdict, not a raise.

    A descriptor dimension other than the bounded one wraps at 1023.
    """
    npu2 = from_name("npu2", n_cols=8)
    with aie_utils.set_current_device(npu2):
        src = TensorAccessPattern(
            (2, 1032, 2064), 0, [2, 1032, 1032], [1032 * 2064, 2064, 1]
        )
        op = Copy(
            input_buffer_size=2 * 1032 * 2064, src=src, src_bound=0, num_channels=1
        ).resolved(npu2)
        refused = group_fit_verdict([op], fit_cache=tmp_path)
    assert refused is not None and "does not fit one descriptor per channel" in refused
