# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Pricing on-chip fusions.

Grouping the fusions a tuner's calls admit, and choosing among them cheapest first. No device below the line.
"""

import hashlib
import json
import math
import re
from pathlib import Path

import aie.utils as aie_utils
import numpy as np
import pytest
from aie.helpers.taplib import TensorAccessPattern
from aie.iron.device import from_name
from aie.utils.verify import Tolerance, compare
from ml_dtypes import bfloat16

import iron
from iron import Profile, Scratchpad
from iron.common.design import OperatorDesign
from iron.common.graph.compiled import CompiledGraph, _step_words, apply_profile
from iron.common.graph.fusion import candidates
from iron.common.graph.record import Recording
from iron.common.image.compose import PLACERS, SHIM_SHORT, fits
from iron.common.image.packaging import plan
from iron.common.image.step import Edge, Fusion, FusionKind
from iron.lm.generation import Sampler
from iron.lm.tune import calls
from iron.operators.copy import Copy
from iron.operators.elementwise_add import ElementwiseAdd
from iron.operators.elementwise_mul import ElementwiseMul
from iron.operators.gemv import GEMV
from iron.operators.relu import ReLU
from iron.operators.rms_norm import RMSNorm
from iron.operators.silu import SiLU
from iron.operators.tanh import Tanh
from iron.tests.support import sequences
from iron.tests.support.graphs import Chain as ChainGraph
from iron.tests.support.graphs import Rotate
from iron.tests.support.llama_model import small
from iron.tune.autotune import Point, Timed, Trial
from iron.tune.fusions import (
    FusionGroup,
    _bound_points,
    _checkpoint,
    _dominates,
    _fed_widths,
    _gather_table_rows,
    _group_key,
    _load_by_group,
    _save_by_group,
    _widths,
    compare_graphs,
    confirm_fusions,
    fusion_groups,
    group_fit_verdict,
    narrow_group,
    narrowings,
    price_fusions,
    refuse_group,
    select_rewrites,
)
from iron.tune.measure import (
    Budget,
    Cache,
    Standalone,
    Timing,
    _rewrite_mismatch,
    platform,
    repeat_fusion,
    written_steps,
)

pytestmark = pytest.mark.usefixtures("npu2")

LLAMA_NPU2_PROFILE = Profile.load(
    Path(__file__).resolve().parents[2] / "applications/llama/profiles/npu2.json"
)
LLAMA_NPU1_PROFILE = Profile.load(
    Path(__file__).resolve().parents[2] / "applications/llama/profiles/npu1.json"
)

W = np.random.default_rng(1).standard_normal(2048).astype(bfloat16)
VERSION = (("x", (2048,), "bfloat16"),)


def _fused_graph():
    """Return a graph recording ``ElementwiseMul(SiLU(x), W)``, fusable at size=2048."""

    class Fused(iron.Graph):
        def body(self, x):
            gate = SiLU.step(x, tile_size=2048, num_aie_columns=1)
            return ElementwiseMul.step(gate, W, tile_size=2048, num_aie_columns=1)

    return Fused()


def _group(dev, first: int, rid: int = 0) -> FusionGroup:
    """Return a ``FusionGroup`` of SiLU -> ElementwiseMul, occurring once starting at ``first`` of recording ``rid``.

    Enough for ``select_rewrites``.
    """
    silu = SiLU(size=2048, tile_size=2048, num_aie_columns=1).resolved(dev)
    mul = ElementwiseMul(size=2048, tile_size=2048, num_aie_columns=1).resolved(dev)
    group = FusionGroup(FusionKind.STREAM, [silu, mul], [(0, "y", 1, "a")])
    group.occurrences = [(rid, first)]
    group.versions = {VERSION}
    return group


# ---------------------------------------------------------------------------
# fusion_groups: grouping and weights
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


def test_fusion_groups_merges_identical_shapes_across_llama_layers(llama_recordings):
    decode, prompt = llama_recordings
    dev = aie_utils.ensure_current_device()
    groups = fusion_groups([decode, prompt], dev)

    def silu_group(recording):
        rid = id(recording)
        return next(
            g
            for g in groups
            if g.kind is FusionKind.STREAM
            and len(g.steps) == 2
            and type(g.steps[0]) is SiLU
            and type(g.steps[1]) is ElementwiseMul
            and g.occurrences[0][0] == rid
        )

    def silu_pairs(recording):
        return [
            f
            for f in candidates(recording)
            if len(f.steps) == 2
            and type(recording.steps[f.steps[0]].op.resolved(dev)) is SiLU
            and type(recording.steps[f.steps[1]].op.resolved(dev)) is ElementwiseMul
        ]

    decode_group = silu_group(decode.recording)
    prompt_group = silu_group(prompt.recording)
    assert (
        len(decode_group.occurrences) == len(silu_pairs(decode.recording)) == 2
    )  # per layer
    assert len(prompt_group.occurrences) == len(silu_pairs(prompt.recording)) == 2
    # Every layer shares one identity: its points are not counted per layer.
    assert len(decode_group.points) == 1
    assert len(prompt_group.points) == 1


def test_fusion_groups_merges_repeated_shapes_and_tracks_every_occurrence():
    dev = aie_utils.ensure_current_device()
    recording = ChainGraph(size=2048, tile=2048, columns=1).record(a=(2048,), b=(2048,))
    groups = [
        g
        for g in fusion_groups([Timed(recording)], dev)
        if g.kind is FusionKind.STREAM and len(g.steps) == 2
    ]
    assert len(groups) == 3

    add_to_silu = next(g for g in groups if type(g.steps[0]) is ElementwiseAdd)
    assert sorted(p for _, p in add_to_silu.occurrences) == [0, 3]
    assert len(add_to_silu.points) == 1  # both occurrences share one identity

    silu_to_mul = next(g for g in groups if type(g.steps[1]) is ElementwiseMul)
    assert sorted(p for _, p in silu_to_mul.occurrences) == [1]

    mul_to_add = next(g for g in groups if type(g.steps[0]) is ElementwiseMul)
    assert sorted(p for _, p in mul_to_add.occurrences) == [2]


def test_fusion_groups_carries_each_points_weight():
    dev = aie_utils.ensure_current_device()
    recording = _fused_graph().record(x=(2048,))
    calls = [Timed(recording, points=[Point(0.3, {}), Point(0.7, {})])]
    [group] = [
        g
        for g in fusion_groups(calls, dev)
        if g.kind is FusionKind.STREAM and len(g.steps) == 2
    ]
    assert [weight for weight, _ in group.points] == [0.3, 0.7]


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
# select_rewrites: cheapest first, never two sharing a step
# ---------------------------------------------------------------------------


def test_select_rewrites_takes_every_non_overlapping_gain():
    dev = aie_utils.ensure_current_device()
    a, b = _group(dev, 0), _group(dev, 4)
    priced = [(a, Trial({}, -10.0, 1.0)), (b, Trial({}, -5.0, 1.0))]
    assert set(select_rewrites(priced, log=lambda _: None)) == {a, b}


def test_select_rewrites_prefers_the_cheaper_of_two_overlapping_gains():
    dev = aie_utils.ensure_current_device()
    costlier, cheaper = _group(dev, 0), _group(dev, 0)
    # The cheaper is priced second: cost, not discovery order, decides.
    priced = [
        (costlier, Trial({}, -5.0, 1.0)),
        (cheaper, Trial({}, -20.0, 1.0)),
    ]
    assert select_rewrites(priced, log=lambda _: None) == [cheaper]


def test_select_rewrites_excludes_a_trial_that_does_not_gain():
    dev = aie_utils.ensure_current_device()
    gains, flat = _group(dev, 0), _group(dev, 4)
    priced = [(gains, Trial({}, -10.0, 1.0)), (flat, Trial({}, 2.0, 1.0))]
    assert select_rewrites(priced, log=lambda _: None) == [gains]


def test_select_rewrites_excludes_a_refused_trial():
    dev = aie_utils.ensure_current_device()
    group = _group(dev, 0)
    priced = [(group, Trial({}, -10.0, 1.0, refused="not bit-identical"))]
    assert select_rewrites(priced, log=lambda _: None) == []


# ---------------------------------------------------------------------------
# measure_fusion: wiring and output comparison kept kind-agnostic, for a
# fan-out's several edges and several host-visible outputs
# ---------------------------------------------------------------------------


def test_repeat_fusion_keeps_edges_for_a_kind_other_than_stream():
    """A staged fan-out's edges stay wired.

    ``Fusion`` itself refuses any only for ``PACK`` and ``MERGE``.
    """
    fusion = repeat_fusion(FusionKind.STAGED, 3, 2, [(0, "y", 1, "a")])
    assert fusion.steps == (3, 4)
    assert fusion.edges == (Edge(3, "y", 4, "a"),)


def test_repeat_fusion_takes_no_edges_for_pack_or_merge():
    fusion = repeat_fusion(FusionKind.PACK, 0, 2, [])
    assert fusion.edges == ()


def test_written_steps_keys_by_step_so_same_named_outputs_do_not_collide():
    dev = aie_utils.ensure_current_device()
    a = SiLU(size=2048, tile_size=2048, num_aie_columns=1).resolved(dev)
    b = SiLU(size=4096, tile_size=4096, num_aie_columns=1).resolved(dev)
    run = Standalone("two_silus", [a, b], full_elf=True)
    assert set(written_steps(run)) == {"0.y", "1.y"}


def test_rewrite_mismatch_is_none_when_every_key_matches_bit_for_bit():
    out = {"0.y": np.arange(4, dtype=np.float32)}
    assert _rewrite_mismatch(out, dict(out)) is None


def test_rewrite_mismatch_names_the_differing_key_count_and_max_diff():
    recorded = {"0.y": np.array([1.0, 2.0, 3.0], dtype=np.float32)}
    rewritten = {"0.y": np.array([1.0, 2.0, 3.5], dtype=np.float32)}
    reason = _rewrite_mismatch(recorded, rewritten)
    assert reason is not None
    assert "0.y: 1/3 elements differ, max abs diff 0.5" in reason


def test_rewrite_mismatch_names_missing_and_extra_keys():
    reason = _rewrite_mismatch({"0.y": np.zeros(2)}, {"1.y": np.zeros(2)})
    assert reason == "keys differ: missing ['0.y'], extra ['1.y']"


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
# Joint narrowing: searching the fused form's tunables, and sharing a
# member's shape safely with an occurrence a fusion does not narrow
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


def test_widths_orders_widest_first_and_keeps_its_own_setting():
    dev = aie_utils.ensure_current_device()
    gemv = LLAMA_NPU2_PROFILE.make(GEMV, M=2048, K=2048)
    found = _widths(gemv, dev)
    cols = [w["num_aie_columns"] for w in found]
    assert cols == sorted(cols, reverse=True)
    own = vars(gemv.resolved(dev))["num_aie_columns"]
    assert any(w["num_aie_columns"] == own for w in found)


def test_fed_widths_only_tries_feed_b_true():
    """A member fed into its ``B`` may only admit the edge at ``feed_b`` true.

    Its own unfused ``feed_b=False`` width never builds for it, so it is never even tried, leaving the exhaustive cap only combinations that can work.
    """
    dev = aie_utils.ensure_current_device()
    gemv = LLAMA_NPU2_PROFILE.make(GEMV, M=2048, K=2048)
    found = _fed_widths(gemv, dev)
    assert found and all(w["feed_b"] for w in found)


def test_fed_widths_offers_only_widths_that_resolve_fed(npu1):
    """On npu1 a fed B is one more shim stream: Q's own four columns at two channels no longer fit, so its four columns are offered at one channel."""
    gemv = LLAMA_NPU1_PROFILE.make(GEMV, M=2048, K=2048).resolved(npu1)
    found = _fed_widths(gemv, npu1)
    assert found
    for s in found:
        gemv._with_tunables(**s).resolved(npu1)
    own = (vars(gemv)["num_aie_columns"], vars(gemv)["num_channels"])
    assert own == (4, 2)
    assert (4, 1) in [(s["num_aie_columns"], s["num_channels"]) for s in found]


def test_fed_widths_is_plain_widths_without_feed_b():
    dev = aie_utils.ensure_current_device()
    rms = LLAMA_NPU2_PROFILE.make(RMSNorm, rows=1, tile_size=2048, weighted=True)
    assert _fed_widths(rms, dev) == _widths(rms, dev)


def test_dominates_requires_every_member_at_least_as_wide():
    wide = [{"num_aie_columns": 8}, {"num_aie_columns": 4}]
    narrower = [{"num_aie_columns": 4}, {"num_aie_columns": 4}]
    assert _dominates(wide, narrower)
    assert not _dominates(narrower, wide)
    assert not _dominates(wide, wide)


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


def test_a_group_refused_past_placement_stays_refused_under_every_placer(tmp_path):
    """Two SiLUs that place together, then refused by a build that failed: every placer answers the build's refusal.

    The refusal is kept apart from the placement verdicts, so the annealing
    placer, tried after the sequential one, does not place the group again.
    """
    dev = aie_utils.ensure_current_device()
    ops = [
        SiLU(size=2048, tile_size=2048, num_aie_columns=1).resolved(dev)
        for _ in range(2)
    ]
    assert group_fit_verdict(ops, tmp_path) is None
    refuse_group(ops, "build: the group's xclbin did not link", tmp_path)
    verdict = group_fit_verdict(ops, tmp_path)
    assert verdict is not None
    assert verdict.count("the group's xclbin did not link") == len(PLACERS), verdict


def test_narrowings_searches_down_from_the_widest_to_what_is_feasible():
    """A fan-out's combinations are searched from every member at its widest down, one width narrower at a time, stopping below the first feasible combination.

    Here q/k/v fit together within 14 columns, and the widest that do are all returned, none narrower than another.
    """
    dev = aie_utils.ensure_current_device()
    rms = LLAMA_NPU2_PROFILE.make(RMSNorm, rows=1, tile_size=2048, weighted=True)
    q = LLAMA_NPU2_PROFILE.make(GEMV, M=2048, K=2048, num_batches=1, num_matrices=1)
    k = LLAMA_NPU2_PROFILE.make(GEMV, M=512, K=2048, num_batches=1, num_matrices=1)
    v = LLAMA_NPU2_PROFILE.make(GEMV, M=512, K=2048, num_batches=1, num_matrices=1)
    group = FusionGroup(
        FusionKind.STAGED,
        [rms.resolved(dev), q.resolved(dev), k.resolved(dev), v.resolved(dev)],
        [(0, "y", 1, "B"), (0, "y", 2, "B"), (0, "y", 3, "B")],
    )
    tried: list[tuple] = []

    def within(combo) -> bool:
        cols = tuple(s.get("num_aie_columns") for s in combo)
        tried.append(cols)
        return sum(cols[1:]) <= 14

    combos = narrowings(group, dev, within)
    found = [tuple(s.get("num_aie_columns") for s in c) for c in combos]
    assert (1, 8, 4, 2) in found and all(sum(c[1:]) <= 14 for c in found)
    assert not any(
        a != b and all(x >= y for x, y in zip(a, b)) for a in found for b in found
    )
    assert all(s["feed_b"] for c in combos for s in c[1:])
    assert tried[0] == found[0] or sum(tried[0][1:]) > 14  # the widest is tried first


def test_narrowings_narrows_only_the_member_that_needs_it(tmp_path):
    dev = aie_utils.ensure_current_device()
    rms, gemv, add = _merge_members(dev)
    group = FusionGroup(FusionKind.MERGE, [rms, gemv, add], [])

    def fits(combo) -> bool:
        ops = [
            op._with_tunables(**s).resolved(dev) for op, s in zip(group.steps, combo)
        ]
        return (
            group_fit_verdict(ops, tmp_path, kind=group.kind, packet_fills=False)
            is None
        )

    combos = narrowings(group, dev, fits)
    assert combos, "expected at least one combination that co-resides"
    cols = [s.get("num_aie_columns") for s in combos[0]]
    assert cols[1] == vars(gemv)["num_aie_columns"]  # GEMV never narrows
    assert cols[2] < vars(add)["num_aie_columns"]  # ElementwiseAdd does


def test_a_fusion_entry_names_no_dimension_a_host_sizes():
    """A host fits its own context, which sizes the decode step's KV cache and so MHA and the cache copies.

    A fusion entry found at one context names none of those dimensions, so a model fitted to another fuses the same steps.
    """
    dev = aie_utils.ensure_current_device()
    model, sibling = small(), small(max_seq_len=512)
    [decode] = calls(
        model, 0, 0, 256, 1, Sampler(0.7, 50), sibling, versions=["decode"]
    )
    named = [
        (decode.varying[shape.key], dims)
        for g in fusion_groups([decode], dev)
        for (_, dims, _), shape in zip(g.dims(), g.shapes)
        if decode.varying.get(shape.key)
    ]
    assert named and not any(sized & dims.keys() for sized, dims in named)


def test_group_dims_carries_the_narrowed_combos_tunables():
    """``FusionGroup.dims(combo)`` names each step's tunables for ``Profile.add_fusion``, so a narrowed member takes that setting only inside this fusion."""
    dev = aie_utils.ensure_current_device()
    rms, gemv, add = _merge_members(dev)
    group = FusionGroup(FusionKind.MERGE, [rms, gemv, add], [])
    combo = ({}, {}, {"num_aie_columns": 2})
    dims = group.dims(combo)
    assert [t for _, _, t in dims] == list(combo)
    assert group.dims(None) == [(cls, d, None) for cls, d, _ in dims]


# ---------------------------------------------------------------------------
# price_fusions: the profile it returns
# ---------------------------------------------------------------------------


def test_price_fusions_with_no_candidates_keeps_tunables_and_fusion_entries():
    dev = aie_utils.ensure_current_device()
    profile = Profile()
    profile.add(SiLU, num_aie_columns=1)
    profile.add_fusion(
        FusionKind.STREAM,
        [(SiLU, dict(size=4096)), (ElementwiseMul, dict(size=4096))],
        [(0, "y", 1, "a")],
    )
    out = price_fusions([], dev, profile, full_elf=True, log=lambda _: None)
    assert out.tunables_for(SiLU, {}) == {"num_aie_columns": 1}
    gate = SiLU(size=4096, tile_size=4096, num_aie_columns=1).resolved()
    up = ElementwiseMul(size=4096, tile_size=4096, num_aie_columns=1).resolved()
    assert out.fused(FusionKind.STREAM, [gate, up], [(0, "y", 1, "a")])


def test_price_fusions_keeps_the_packings_its_fusions_are_judged_with():
    """Fusions are priced on the packed versions.

    So the profile they come back in keeps the packings it was given.
    """
    dev = aie_utils.ensure_current_device()
    profile = Profile()
    profile.add_packing([(SiLU, dict(size=4096)), (ElementwiseMul, dict(size=4096))])
    out = price_fusions([], dev, profile, full_elf=True, log=lambda _: None)
    assert out.packings() == profile.packings()


# ---------------------------------------------------------------------------
# price_fusions checkpoints its decisions so far as it goes
# ---------------------------------------------------------------------------


def test_checkpoint_writes_the_fusions_taken_so_far(tmp_path):
    dev = aie_utils.ensure_current_device()
    gaining, flat = _group(dev, 0), _group(dev, 4)
    priced = [(gaining, Trial({}, -10.0, 1.0)), (flat, Trial({}, 2.0, 1.0))]
    checkpoint = tmp_path / "profile.progress.json"
    _checkpoint(None, priced, {gaining: None, flat: None}, checkpoint)

    loaded = Profile.load(checkpoint)
    silu = SiLU(size=2048, tile_size=2048, num_aie_columns=1).resolved(dev)
    mul = ElementwiseMul(size=2048, tile_size=2048, num_aie_columns=1).resolved(dev)
    assert loaded.fused(FusionKind.STREAM, [silu, mul], [(0, "y", 1, "a")], VERSION)


def test_checkpoint_overwrites_the_previous_one_atomically(tmp_path):
    dev = aie_utils.ensure_current_device()
    gaining = _group(dev, 0)
    checkpoint = tmp_path / "profile.progress.json"
    _checkpoint(None, [], {}, checkpoint)
    assert Profile.load(checkpoint).fusions() == []

    _checkpoint(None, [(gaining, Trial({}, -10.0, 1.0))], {gaining: None}, checkpoint)
    assert len(Profile.load(checkpoint).fusions()) == 1
    # Only the final, whole file is ever on disk at that name: no partial
    # left behind beside it.
    assert list(tmp_path.iterdir()) == [checkpoint]


def test_refused_round_trips_through_its_file_atomically(tmp_path):
    dev = aie_utils.ensure_current_device()
    group = _group(dev, 0)
    path = tmp_path / "profile.progress.refused.json"
    assert _load_by_group(path) == {}

    _save_by_group({_group_key(group): "hung on the device: ..."}, path)
    loaded = _load_by_group(path)
    assert loaded == {_group_key(group): "hung on the device: ..."}
    # Only the final, whole file is ever on disk at that name.
    assert list(tmp_path.iterdir()) == [path]


def test_price_fusions_skips_a_group_already_refused_as_hung(tmp_path):
    """A group a prior call's device timeout refused is never retried.

    Its key is loaded back and the group dropped before ``narrow_group`` sees it again; every group here is pre-refused, so the device is never reached.
    """
    dev = aie_utils.ensure_current_device()
    recording = ChainGraph(size=2048, tile=2048, columns=1).record(a=(2048,), b=(2048,))
    calls = [Timed(recording)]
    groups = fusion_groups(calls, dev)
    assert groups

    checkpoint = tmp_path / "profile.progress.json"
    refused_path = checkpoint.with_suffix(".refused.json")
    refused_path.write_text(
        json.dumps(
            {_group_key(g): "hung on the device: ERT_CMD_STATE_TIMEOUT" for g in groups}
        )
    )

    logs: list[str] = []
    profile = price_fusions(
        calls,
        dev,
        full_elf=True,
        checkpoint=checkpoint,
        confirm=False,
        log=logs.append,
    )
    assert profile is not None
    assert profile.fusions() == []
    assert len([line for line in logs if "skipped, refused earlier" in line]) == len(
        groups
    )
    assert not any(" us" in line for line in logs)  # narrow_group's own price line


def test_a_later_batch_takes_the_groups_earlier_batches_priced(tmp_path):
    """A ``max_price`` batch prices only groups no earlier call priced.

    Every group here was already priced by earlier batches, so this call prices none, selects among them and returns the profile.
    """
    dev = aie_utils.ensure_current_device()
    recording = ChainGraph(size=2048, tile=2048, columns=1).record(a=(2048,), b=(2048,))
    calls = [Timed(recording)]
    groups = fusion_groups(calls, dev)
    assert len(groups) > 1
    [gaining] = [
        g
        for g in groups
        if g.kind is FusionKind.STREAM
        and [type(s) for s in g.steps] == [SiLU, ElementwiseMul]
    ]
    checkpoint = tmp_path / "profile.progress.json"
    priced_path = checkpoint.with_suffix(".priced.json")
    flat = {"delta_us": 2.0, "noise_us": 1.0, "refused": None, "combo": None}
    priced = {_group_key(g): flat for g in groups}
    priced[_group_key(gaining)] = {**flat, "delta_us": -10.0}
    _save_by_group(priced, priced_path)

    logs: list[str] = []
    profile = price_fusions(
        calls,
        dev,
        full_elf=True,
        checkpoint=checkpoint,
        max_price=1,
        confirm=False,
        log=logs.append,
    )
    assert profile is not None
    assert len([line for line in logs if "priced earlier" in line]) == len(groups)
    assert not any(" ± " in line for line in logs)  # narrow_group's own price line
    [entry] = profile.fusions()
    assert entry.kind is gaining.kind and entry.versions == {recording.version}
    assert profile.fused(gaining.kind, gaining.steps, gaining.edges, recording.version)
    assert not priced_path.exists()


def test_price_fusions_keeps_an_entry_in_the_versions_it_does_not_search(tmp_path):
    """A tune of one version replaces an entry there only: one scoped to a version it skips is kept, one scoped to both loses only the version searched."""
    dev = aie_utils.ensure_current_device()
    recording = ChainGraph(size=2048, tile=2048, columns=1).record(a=(2048,), b=(2048,))
    calls = [Timed(recording)]
    groups = fusion_groups(calls, dev)
    [silu_mul] = [
        g
        for g in groups
        if g.kind is FusionKind.STREAM
        and [type(s) for s in g.steps] == [SiLU, ElementwiseMul]
    ]
    checkpoint = tmp_path / "profile.progress.json"
    _save_by_group(
        {_group_key(g): "hung on the device: ERT_CMD_STATE_TIMEOUT" for g in groups},
        checkpoint.with_suffix(".refused.json"),
    )
    other = (("a", (4096,), "bfloat16"), ("b", (4096,), "bfloat16"))
    profile = Profile()
    profile.add_fusion(silu_mul.kind, silu_mul.dims(), silu_mul.edges, [other])
    profile.add_fusion(
        silu_mul.kind, silu_mul.dims(), silu_mul.edges, [other, recording.version]
    )
    out = price_fusions(
        calls,
        dev,
        profile,
        full_elf=True,
        checkpoint=checkpoint,
        confirm=False,
        log=lambda _: None,
    )
    assert out is not None
    assert [f.versions for f in out.fusions()] == [
        frozenset({other}),
        frozenset({other}),
    ]


def test_a_tune_of_one_version_keeps_an_unscoped_entry_in_the_others(tmp_path):
    """An unscoped entry the decode step's search replaces still applies in the prompt chunk.

    The decode call names the prompt chunk's version though ``--versions`` leaves it out, so the entry comes back scoped to it.
    """
    dev = aie_utils.ensure_current_device()
    model = small()
    [decode] = calls(model, 0, 0, 256, 1, Sampler(0.7, 50), versions=["decode"])
    prompt = model.record(**model.shapes()[1]).version
    assert decode.versions == {decode.recording.version, prompt}
    groups = fusion_groups([decode], dev)
    silu_mul = next(
        g
        for g in groups
        if g.kind is FusionKind.STREAM
        and [type(s) for s in g.steps] == [SiLU, ElementwiseMul]
    )
    checkpoint = tmp_path / "profile.progress.json"
    _save_by_group(
        {_group_key(g): "hung on the device: ERT_CMD_STATE_TIMEOUT" for g in groups},
        checkpoint.with_suffix(".refused.json"),
    )
    profile = Profile()
    profile.add_fusion(silu_mul.kind, silu_mul.dims(), silu_mul.edges)
    out = price_fusions(
        [decode],
        dev,
        profile,
        full_elf=True,
        checkpoint=checkpoint,
        confirm=False,
        log=lambda _: None,
    )
    assert out is not None
    assert [f.versions for f in out.fusions()] == [frozenset({prompt})]


# ---------------------------------------------------------------------------
# On the device: a gaining fusion is written and runs bit-identically.
# ---------------------------------------------------------------------------

FUSION_SIZE, FUSION_TILE, FUSION_COLS = 2**22, 4096, 8
W_BIG = np.random.default_rng(2).standard_normal(FUSION_SIZE).astype(bfloat16)


def _big_fused_graph():
    class Fused(iron.Graph):
        def body(self, x):
            gate = SiLU.step(x, tile_size=FUSION_TILE, num_aie_columns=FUSION_COLS)
            return ElementwiseMul.step(
                gate, W_BIG, tile_size=FUSION_TILE, num_aie_columns=FUSION_COLS
            )

    return Fused()


@pytest.mark.supported_devices("npu2")
@pytest.mark.extensive
def test_max_price_prices_a_batch_then_stops_until_every_group_is_priced(tmp_path):
    """A caller holding the device lock for one call, not a whole sweep, calls again for the rest.

    Each call with ``max_price`` prices a batch the calls before it did not, returning None until every group is priced.
    """
    dev = aie_utils.ensure_current_device()
    recording = ChainGraph(size=2048, tile=2048, columns=1).record(a=(2048,), b=(2048,))
    calls = [Timed(recording)]
    n = len(fusion_groups(calls, dev))
    assert n > 1
    report = platform()
    cache = Cache(report["Name"], report["Power Mode"], root=tmp_path / "c")
    kwargs = dict(
        full_elf=True,
        timing=Timing(rounds=2, calls=5),
        cache=cache,
        checkpoint=tmp_path / "profile.progress.json",
        log=lambda _: None,
    )
    batches = 1
    while price_fusions(calls, dev, max_price=2, **kwargs) is None:
        batches += 1
        assert batches <= n, "a batch priced nothing new"
    assert batches == math.ceil(n / 2)


@pytest.mark.supported_devices("npu2")
@pytest.mark.extensive
def test_pricing_a_gaining_fusion_writes_an_entry_that_runs_bit_identically(tmp_path):
    recording = _big_fused_graph().record(x=(FUSION_SIZE,))
    dev = aie_utils.ensure_current_device()
    report = platform()
    cache = Cache(report["Name"], report["Power Mode"], root=tmp_path / "c")
    profile = price_fusions(
        [Timed(recording)],
        dev,
        full_elf=True,
        timing=Timing(rounds=2, calls=5),
        cache=cache,
        log=lambda _: None,
    )
    gate = SiLU(
        size=FUSION_SIZE, tile_size=FUSION_TILE, num_aie_columns=FUSION_COLS
    ).resolved()
    up = ElementwiseMul(
        size=FUSION_SIZE, tile_size=FUSION_TILE, num_aie_columns=FUSION_COLS
    ).resolved()
    assert profile.fused(
        FusionKind.STREAM, [gate, up], [(0, "y", 1, "a")], recording.version
    )

    fused_graph = _big_fused_graph()
    fused_graph.profile = profile
    fused = fused_graph.compile(full_elf=True, x=(FUSION_SIZE,))
    plain = _big_fused_graph().compile(full_elf=True, x=(FUSION_SIZE,))

    rng = np.random.default_rng(0)
    x = (rng.random(FUSION_SIZE) * 4 - 2).astype(bfloat16)
    want = np.array(plain(x).numpy()[:FUSION_SIZE])
    got = np.array(fused(x).numpy()[:FUSION_SIZE])
    assert want.view(np.uint16).tolist() == got.view(np.uint16).tolist()
    tolerance = Tolerance.bf16_ulps(
        3,
        atol=up.tolerance().atol,
        note="SiLU's 1 ulp through the multiply (2), plus both roundings",
    )
    verdict = compare(got, np.asarray(_big_fused_graph().reference(x)), tolerance)
    assert verdict, verdict.detail


# ---------------------------------------------------------------------------
# On the device: the fixed frame against an independent in-image measurement.
# ---------------------------------------------------------------------------

_END_TO_END = re.compile(r"([-+]\d+\.\d+) ± (\?|\d+\.\d+) us end to end")


class Beside(iron.Graph):
    """Two independent ReLUs, each on every column at two channels: packed, twice a shim's channels."""

    def body(self, x, y):
        return (
            ReLU.step(x, num_aie_columns=8, num_channels=2),
            ReLU.step(y, num_aie_columns=8, num_channels=2),
        )


def test_confirm_fusions_drops_the_worst_group_on_a_build_failure():
    """A version (one combination of active groups' fusions) that fails to BUILD is a real aiecc compile error, device-free to hit.

    Two ReLUs packed at their own width ask every shim for twice the channels it has; this must drop the candidate, not crash the whole sweep.
    """
    dev = aie_utils.ensure_current_device()
    call = Timed(Beside().record(x=(2**16,), y=(2**16,)))
    [group] = fusion_groups([call], dev, kinds=(FusionKind.PACK,))
    logged = []
    taken = confirm_fusions(
        [call],
        dev,
        [group],
        {group: Trial({}, -1e6, 1.0)},
        Profile(),
        {group: None},  # no narrowing: its own (recorded, non-co-resident) width
        full_elf=True,
        log=logged.append,
    )
    assert taken == {}
    assert any("does not build fused" in line for line in logged)


class BoundedChain(iron.Graph):
    def body(self, x, *, n: Scratchpad[np.int32]):
        return Tanh.step(ReLU.step(x[:n], num_aie_columns=4), num_aie_columns=4)


@pytest.mark.supported_devices("npu2")
def test_confirm_fusions_decides_at_the_shortest_point():
    """A second point bounding past the graph's input is a call it refuses.

    Confirming runs the call at its shortest point alone, so it never reaches it.
    """
    dev = aie_utils.ensure_current_device()
    call = Timed(
        BoundedChain().record(x=(4096,)),
        values=dict(n=4096),
        points=[Point(0.5, dict(n=4096)), Point(0.5, dict(n=8192))],
    )
    [group] = fusion_groups([call], dev, kinds=(FusionKind.STREAM,))
    logged = []
    confirm_fusions(
        [call],
        dev,
        [group],
        {group: Trial({}, -1e6, 1.0)},
        Profile(),
        {group: None},
        full_elf=True,
        timing=Timing(rounds=2, calls=3),
        log=logged.append,
    )
    assert any("end to end" in line for line in logged), logged


@pytest.mark.supported_devices("npu2")
@pytest.mark.parametrize("full_elf", [True, False])
def test_a_narrowed_packing_holds_bit_identical_at_partial_bounds(full_elf):
    """A packing narrowing two bounded steps, against them unpacked at the full bound and at half of it.

    A narrowed design whose per-call values went unwritten agrees at the full bound but not at half (``compare_graphs`` raises).
    """
    dev = aie_utils.ensure_current_device()
    call = Timed(BoundedChain().record(x=(4096,)), values=dict(n=4096))
    assert _bound_points(call.recording, call.values) == [dict(n=2048)]
    packed = Profile()
    packed.add_packing(
        [
            (ReLU, dict(size=4096), {"num_aie_columns": 2}),
            (Tanh, dict(size=4096), {"num_aie_columns": 2}),
        ]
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
    """The prompt chunk's embedding reads its ``ids`` input through a ``Gather``; its table row count is what ``confirm_fusions`` draws random ids within.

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


@pytest.mark.supported_devices("npu2")
@pytest.mark.extensive
def test_fixed_frame_agrees_with_decode_groups_priced_in_the_whole_step(
    llama_recordings, tmp_path
):
    """Each of decode's 2-step fusion groups prices standalone (``narrow_group``) as it does fused in the whole step, divided by its occurrences.

    The band is each side's standard error, summed in quadrature and multiplied by 3: a fused group's placement among decode's other designs is not pinned.
    """
    decode, _ = llama_recordings
    dev = aie_utils.ensure_current_device()
    groups = [
        g
        for g in fusion_groups([decode], dev)
        if g.kind is FusionKind.STREAM and len(g.steps) == 2
    ]
    assert len(groups) >= 2, "expected at least SiLU -> Mul and a GEMV -> Add shape"

    timing = Timing(rounds=8, calls=10)
    report = platform()
    cache = Cache(report["Name"], report["Power Mode"], root=tmp_path / "c")
    # decode's own Timed, for pricing alone, gives no per-call values; a
    # decode step CompiledGraph dispatches, so needs one.
    dispatched = Timed(decode.recording, values=dict(position=0, token=0))

    for group in groups:
        trial, combo = narrow_group(
            group,
            dev,
            full_elf=True,
            timing=timing,
            cache=cache,
            fit_cache=tmp_path / "fits",
            log=lambda _: None,
        )
        assert trial.refused is None and trial.noise_us is not None

        logged = []
        confirm_fusions(
            [dispatched],
            dev,
            [group],
            {group: Trial({}, -1e6, 1.0)},  # the only candidate: its figure unread
            Profile(),
            {group: combo},  # its own setting where it builds so, else narrow_group's
            full_elf=True,
            timing=timing,
            log=logged.append,
        )
        [line] = [m for m in logged if "end to end" in m]
        delta_s, noise_s = _END_TO_END.search(line).groups()
        occurrences = len(group.occurrences)
        in_image = float(delta_s) / occurrences
        in_image_noise = float(noise_s) / occurrences

        band = max(3 * math.hypot(trial.noise_us, in_image_noise), 80.0)
        assert abs(trial.delta_us - in_image) < band, (
            f"{group}: standalone {trial.delta_us:+.1f} us vs in-image "
            f"{in_image:+.1f} us, band {band:.1f} us"
        )


# ---------------------------------------------------------------------------
# On the device: a pack that already co-resides, and a merge that only
# fits its members narrowed.
# ---------------------------------------------------------------------------


def _qkv_recording(dev):
    """Llama decode's q/k/v GEMVs (M=2048/512/512, K=2048), independent.

    Co-reside at the profile's own width, so packing them needs no narrowing.
    """
    q = LLAMA_NPU2_PROFILE.make(GEMV, M=2048, K=2048).resolved(dev)
    k = LLAMA_NPU2_PROFILE.make(GEMV, M=512, K=2048).resolved(dev)
    v = LLAMA_NPU2_PROFILE.make(GEMV, M=512, K=2048).resolved(dev)
    steps = sequences.steps(
        (q, "Aq", "x", "oq"), (k, "Ak", "x", "ok"), (v, "Av", "x", "ov")
    )
    return Recording.of_steps("qkv", steps, ["Aq", "Ak", "Av", "x"], ["oq", "ok", "ov"])


def _short_decode_recording(dev):
    rms, gemv, add = _merge_members(dev)
    steps = sequences.steps(
        (rms, "x", "w", "n"), (gemv, "A", "n", "c"), (add, "r", "c", "out")
    )
    return Recording.of_steps("short_decode", steps, ["x", "w", "A", "r"], ["out"])


@pytest.mark.supported_devices("npu2")
@pytest.mark.extensive
def test_narrow_group_narrows_the_qkv_pack_to_fit(tmp_path):
    """q, k and v each resolve to 8 columns alone: one output DMA channel a column, so three such streams want 24 of npu2's 16.

    The pack never co-resides at the profile's own width; ``narrow_group`` finds the Pareto-maximal combination that does co-reside instead.
    """
    dev = aie_utils.ensure_current_device()
    q = LLAMA_NPU2_PROFILE.make(GEMV, M=2048, K=2048).resolved(dev)
    k = LLAMA_NPU2_PROFILE.make(GEMV, M=512, K=2048).resolved(dev)
    v = LLAMA_NPU2_PROFILE.make(GEMV, M=512, K=2048).resolved(dev)
    group = FusionGroup(FusionKind.PACK, [q, k, v], [])
    report = platform()
    cache = Cache(report["Name"], report["Power Mode"], root=tmp_path / "c")
    trial, combo = narrow_group(
        group,
        dev,
        full_elf=True,
        timing=Timing(rounds=2, calls=5),
        cache=cache,
        fit_cache=tmp_path / "fits",
        log=lambda _: None,
    )
    assert trial.refused is None
    assert combo is not None, "q/k/v at 8/8/8 columns want 24 output channels of 16"
    assert [s["num_aie_columns"] for s in combo] == [8, 4, 4]


@pytest.mark.supported_devices("npu2")
@pytest.mark.extensive
def test_price_fusions_takes_the_qkv_pack_without_confirming_end_to_end(tmp_path):
    """Three GEMVs alone, with no other step to amortize a configure, do not gain from packing end to end, so ``confirm_fusions`` would drop the pack.

    ``confirm=False`` checks only that ``price_fusions`` finds and takes a pack on its standalone price.
    """
    dev = aie_utils.ensure_current_device()
    recording = _qkv_recording(dev)
    report = platform()
    cache = Cache(report["Name"], report["Power Mode"], root=tmp_path / "c")
    profile = price_fusions(
        [Timed(recording)],
        dev,
        full_elf=True,
        timing=Timing(rounds=4, calls=10),
        cache=cache,
        fit_cache=tmp_path / "fits",
        confirm=False,
        log=lambda _: None,
    )
    kinds = [f.kind for f in profile.fusions()]
    assert kinds == [FusionKind.PACK]


@pytest.mark.supported_devices("npu2")
@pytest.mark.extensive
def test_narrow_group_prices_the_merge_that_only_fits_narrowed(tmp_path):
    dev = aie_utils.ensure_current_device()
    rms, gemv, add = _merge_members(dev)
    group = FusionGroup(FusionKind.MERGE, [rms, gemv, add], [])
    report = platform()
    cache = Cache(report["Name"], report["Power Mode"], root=tmp_path / "c")
    trial, combo = narrow_group(
        group,
        dev,
        full_elf=True,
        timing=Timing(rounds=2, calls=5),
        cache=cache,
        fit_cache=tmp_path / "fits",
        log=lambda _: None,
    )
    assert combo is not None, "the profile's own width should not co-reside"
    assert combo[1]["num_aie_columns"] == vars(gemv)["num_aie_columns"]
    assert combo[2]["num_aie_columns"] < vars(add)["num_aie_columns"]
    assert trial.refused is None


@pytest.mark.supported_devices("npu2")
@pytest.mark.extensive
def test_price_fusions_takes_the_cheaper_of_two_overlapping_fusions(tmp_path):
    """RMSNorm -> GEMV -> ElementwiseAdd admits both a GEMV -> ElementwiseAdd stream and the whole chain as one stream, overlapping at GEMV.

    The whole-chain stream prices cheapest (one reconfigure instead of two), so ``select_rewrites`` takes it and skips the plain stream it already claims.
    """
    dev = aie_utils.ensure_current_device()
    recording = _short_decode_recording(dev)
    report = platform()
    cache = Cache(report["Name"], report["Power Mode"], root=tmp_path / "c")
    profile = price_fusions(
        [Timed(recording)],
        dev,
        full_elf=True,
        timing=Timing(rounds=2, calls=5),
        cache=cache,
        fit_cache=tmp_path / "fits",
        kinds=tuple(FusionKind),
        log=lambda _: None,
    )
    rms, gemv, add = _merge_members(dev)
    assert profile.fused(
        FusionKind.STREAM,
        [rms, gemv, add],
        [(0, "y", 1, "B"), (1, "C", 2, "b")],
        recording.version,
    )
    assert not profile.fused(
        FusionKind.STREAM, [gemv, add], [(0, "C", 1, "b")], recording.version
    )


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


@pytest.mark.supported_devices("npu2")
def test_a_spent_budget_prices_one_fusion_and_takes_none_unpriced(tmp_path):
    """Out of time, the first group is priced and the rest are left out, not priced in batches."""
    dev = aie_utils.ensure_current_device()
    call = Timed(ChainGraph(2048, 256, columns=1).record(a=(2048,), b=(2048,)))
    found = fusion_groups([call], dev, kinds=(FusionKind.STREAM,))
    assert len(found) > 1
    logged = []
    profile = price_fusions(
        [call],
        dev,
        Profile(),
        full_elf=True,
        timing=Timing(rounds=2, calls=5),
        confirm=False,
        fit_cache=tmp_path / "fit",
        kinds=(FusionKind.STREAM,),
        log=logged.append,
        budget=Budget(0, logged.append),
    )
    assert profile is not None
    assert f"{len(found) - 1} group(s) left unpriced: the budget ended" in logged
    assert len(profile.fusions()) <= 1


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
