# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Combinations: an all-pairs cover over the edge axes."""

from __future__ import annotations

import dataclasses
import os
import re
import subprocess
import sys

import aie.utils as aie_utils
import pytest
from aie import ir
from aie.dialects.aie import get_target_model
from aie.iron import Port, Program
from aie.iron.dataflow.objectfifo import ObjectFifoHandle

from iron.common.declare import Profile
from iron.common.declare.composition import Entry, Refinement, Schedule
from iron.common.declare.operand import JOIN_PIECES, OutOfOrderSlots
from iron.common.design import OperatorDesign
from iron.common.graph.fusion import composed
from iron.common.graph.sdf import Derivation, analyze, least_depths
from iron.common.image.compose import (
    ANNEALED,
    SEQUENTIAL,
    UNREPLENISHED,
    core_counts,
    core_shortfall,
    fits,
    fused_configuration,
    placer_and_transport,
    places,
)
from iron.common.image.link import FusedDesign
from iron.common.image.step import EdgeKind, FusionKind, HandOff
from iron.tests.support.tools import DEVICES
from iron.tests.support.toys_edges import (
    all_combinations,
    combination_toy,
    depth_from_bounds,
    join_read_first_outside_its_group,
    racing_skip,
    with_resolved_depth,
)
from iron.tests.support.tuning import (
    reached_by_candidates,
    split_core_counts,
    unbuilt,
)
from iron.tune.autotune import Timed
from iron.tune.ddr import Ceiling
from iron.tune.fusions import _composed_module
from iron.tune.search import _restaged_on_cores, check, fit, search

COMBOS = all_combinations()
AXES = ("shape", "role", "held", "depth", "rate", "size")

# Prints RATIO fan_out later_phase min's fused configuration on npu2.
_RATIO_MODULE = """
import aie.utils as aie_utils
from aie.iron import Program

from iron.common.declare import Profile
from iron.common.declare.composition import Entry
from iron.common.design import OperatorDesign
from iron.common.graph.fusion import composed
from iron.common.image.compose import fused_configuration
from iron.common.image.step import HandOff
from iron.tests.support.tools import DEVICES
from iron.tests.support.toys_edges import combination_toy

dev = DEVICES["npu2"]()
with aie_utils.set_current_device(dev):
    _, recording, region, _ = combination_toy(
        dev, HandOff.RATIO, "fan_out", "later_phase", "min", "same", "recorded"
    )
    profile = Profile()
    profile.add_entry(Entry(region))
    _, fused = composed(recording, profile)
    (fusion,) = [f for f in fused if len(f.steps) > 1]
    designs = [OperatorDesign(recording.steps[s].op.resolved()) for s in fusion.steps]
    configured, _ = fused_configuration("fused", fusion, designs)
    print(Program.compose([configured], entry=configured.runtimes[0]).resolve_program())
"""

# Each device's combos the composer builds bit-identical, or that fit refuses
# below the minimum, or where the analysis finds no depth that runs, there;
# npu1's builds as host 203 ran them.
_BUILT_COMBOS = {
    "npu1": {
        (HandOff.RATIO, "fan_out", "later_phase", "min_minus_one", "same", "recorded"),
        (HandOff.RATIO, "fan_in", "l1", "more", "same", "recorded"),
        (HandOff.SLICES, "fan_out", "l1", "more", "same", "recorded"),
        *(
            (shape, "through_memory", "l1", "min_minus_one", "same", "recorded")
            for shape in (
                HandOff.BROADCAST,
                HandOff.JOIN,
                HandOff.RATIO,
                HandOff.SLICES,
            )
        ),
        (
            HandOff.LAYOUT,
            "through_memory",
            "later_phase",
            "min_minus_one",
            "same",
            "recorded",
        ),
        (
            HandOff.BROADCAST,
            "fan_in",
            "memtile",
            "min_minus_one",
            "different",
            "recorded",
        ),
        *(
            (shape, role, held, "min_minus_one", "same", "recorded")
            for shape, role, held in (
                (HandOff.LAYOUT, "chain", "ddr"),
                (HandOff.RATIO, "diamond", "ddr"),
                (HandOff.SLICES, "skip", "ddr"),
                (HandOff.EQUAL, "chain", "l1"),
                (HandOff.JOIN, "chain", "l1"),
                (HandOff.BROADCAST, "diamond", "l1"),
                (HandOff.SLICES, "diamond", "l1"),
                (HandOff.EQUAL, "fan_in", "l1"),
                (HandOff.LAYOUT, "fan_in", "l1"),
                (HandOff.SPLIT, "fan_in", "l1"),
                (HandOff.BROADCAST, "fan_out", "l1"),
                (HandOff.JOIN, "fan_out", "l1"),
                (HandOff.LAYOUT, "fan_out", "l1"),
                (HandOff.EQUAL, "feedback", "l1"),
                (HandOff.JOIN, "feedback", "l1"),
                (HandOff.SLICES, "feedback", "l1"),
                (HandOff.SPLIT, "feedback", "l1"),
                (HandOff.LAYOUT, "skip", "l1"),
                (HandOff.SPLIT, "skip", "l1"),
                (HandOff.RATIO, "chain", "memtile"),
                (HandOff.EQUAL, "skip", "memtile"),
            )
        ),
        (HandOff.SPLIT, "skip", "l1", "min", "same", "recorded"),
        (HandOff.LAYOUT, "through_memory", "l1", "knee", "different", "smaller"),
    },
    "npu2": {
        (HandOff.RATIO, "chain", "memtile", "min_minus_one", "same", "recorded"),
        (HandOff.SLICES, "chain", "memtile", "knee", "different", "smaller"),
        (HandOff.JOIN, "diamond", "memtile", "min", "same", "recorded"),
        (HandOff.LAYOUT, "diamond", "memtile", "more", "same", "recorded"),
        (
            HandOff.BROADCAST,
            "fan_in",
            "memtile",
            "min_minus_one",
            "different",
            "recorded",
        ),
        (HandOff.EQUAL, "fan_out", "memtile", "min", "different", "smaller"),
        (HandOff.EQUAL, "skip", "memtile", "min_minus_one", "same", "recorded"),
        (HandOff.SLICES, "skip", "ddr", "min_minus_one", "same", "recorded"),
        (HandOff.BROADCAST, "chain", "ddr", "min", "same", "recorded"),
        (HandOff.SPLIT, "fan_out", "ddr", "knee", "same", "recorded"),
        (HandOff.RATIO, "feedback", "ddr", "knee", "different", "recorded"),
        (HandOff.EQUAL, "through_memory", "ddr", "more", "same", "recorded"),
        (HandOff.RATIO, "diamond", "ddr", "min_minus_one", "same", "recorded"),
        (HandOff.LAYOUT, "chain", "ddr", "min_minus_one", "same", "recorded"),
        (HandOff.SPLIT, "through_memory", "memtile", "min", "same", "recorded"),
        # The cache write held in L1 dissolves into its producer's drain, the
        # read into its consumer's fill.
        *(
            (shape, "through_memory", "l1", "min_minus_one", "same", "recorded")
            for shape in (
                HandOff.BROADCAST,
                HandOff.JOIN,
                HandOff.LAYOUT,
                HandOff.RATIO,
                HandOff.SLICES,
            )
        ),
        (
            HandOff.LAYOUT,
            "through_memory",
            "later_phase",
            "min_minus_one",
            "same",
            "recorded",
        ),
        (HandOff.LAYOUT, "through_memory", "l1", "knee", "different", "smaller"),
        (HandOff.LAYOUT, "feedback", "memtile", "min", "same", "recorded"),
        (HandOff.EQUAL, "chain", "l1", "min_minus_one", "same", "recorded"),
        (HandOff.EQUAL, "fan_in", "l1", "min_minus_one", "same", "recorded"),
        # Its joining core's channels shared by packets, placed by annealing.
        (HandOff.RATIO, "fan_in", "l1", "more", "same", "recorded"),
        # Its restage's locks within a core tile's 16 (15 on its worst core).
        (HandOff.BROADCAST, "skip", "l1", "knee", "same", "recorded"),
        # 16 locks on each lead core, their barriers homed on a core tile
        # beside them.
        (HandOff.SPLIT, "skip", "l1", "min", "same", "recorded"),
        # Mul's two whole lanes join core 0's pool out of order on its shared
        # input channel, its barriers homed beside it.
        (HandOff.SLICES, "fan_in", "later_phase", "min", "same", "recorded"),
        *(
            (shape, "feedback", "l1", "min_minus_one", "same", "recorded")
            for shape in (HandOff.EQUAL, HandOff.JOIN, HandOff.SLICES, HandOff.SPLIT)
        ),
        (HandOff.BROADCAST, "diamond", "l1", "min_minus_one", "same", "recorded"),
        (HandOff.BROADCAST, "fan_out", "l1", "min_minus_one", "same", "recorded"),
        (HandOff.JOIN, "fan_out", "l1", "min_minus_one", "same", "recorded"),
        (HandOff.SLICES, "fan_out", "l1", "more", "same", "recorded"),
        *(
            (shape, role, "l1", "min_minus_one", "same", "recorded")
            for shape, role in (
                (HandOff.JOIN, "chain"),
                (HandOff.SPLIT, "fan_in"),
                (HandOff.SPLIT, "skip"),
                (HandOff.SLICES, "diamond"),
                (HandOff.LAYOUT, "fan_out"),
                (HandOff.LAYOUT, "fan_in"),
                (HandOff.LAYOUT, "skip"),
            )
        ),
    },
}

# A norm and the two GEMVs reading it on one core: the norm's input and both
# weights, three input channels where a core has two. Two share one, each
# holding its call on a memtile as the composer pools it: a call of weights,
# past a memtile's memory.
_PAST_A_CORE = {
    (HandOff.RATIO, "fan_out", "later_phase", "min_minus_one", "same", "recorded")
}

# Each device's combos fit refuses at every depth before any build, however
# placed, and the count it names: a core's own ends past its channels, or a
# restage held in L1 on a core past a core tile's locks, a pair a segment a
# DMA there fills or drains.
# Five inputs on the diamond's one core: a fill sharing a channel holds its
# call of a GEMV's weights on a memtile, past its memory.
_DIAMOND_PAST_A_CORE = {
    (HandOff.EQUAL, "diamond", "later_phase", "knee", "same", "recorded")
}
_REFUSED_COMBOS = {
    "npu1": dict.fromkeys(_PAST_A_CORE | _DIAMOND_PAST_A_CORE, "input channels"),
    "npu2": {
        **dict.fromkeys(_PAST_A_CORE | _DIAMOND_PAST_A_CORE, "input channels"),
        (HandOff.SPLIT, "chain", "later_phase", "more", "same", "recorded"): (
            "takes 20 locks"
        ),
    },
}

# Each device's combos within fit's counts, a lower bound, whose placement
# every placer fit may try refuses, and what the placers name: fit waits on
# the placers it does not try. The broadcast held in L1 across the skip on
# npu1: its restage's locks, as AIE2 groups them, past every core tile's.
_PLACED_PAST = {
    "npu1": {
        (HandOff.BROADCAST, "skip", "l1", "knee", "same", "recorded"): (
            "lock capacity unsatisfiable"
        ),
    },
    "npu2": {},
}


# Combos fit refuses at the analysis whatever their depth, on every device,
# and what the refusal names: a tail bounded at 0 that reads none of what its
# producer writes it through a memtile.
_REFUSED_AT_ANALYSIS = dict.fromkeys(
    (
        (HandOff.SPLIT, "diamond", "l1", "min_minus_one", "different", "smaller"),
        (HandOff.RATIO, "skip", "l1", "min", "same", "smaller"),
        (HandOff.JOIN, "fan_in", "ddr", "knee", "same", "smaller"),
        (HandOff.BROADCAST, "feedback", "later_phase", "more", "same", "smaller"),
    ),
    "at n = 0,",
)


def _combo_id(combo: tuple) -> str:
    """Return a readable parametrize id for one combo tuple."""
    shape, role, held, depth, rate, size = combo
    return f"{role}_{shape.value}_{held}_{depth}_{rate}_{size}"


def test_the_cover_covers_every_axis_pair_and_the_known_triple():
    """Every pair of values from two different axes appears in at least one combo, computed from the combos themselves."""
    from iron.tests.support.toys_edges import DEPTHS, HELDS, RATES, ROLES, SHAPES, SIZES

    axes = [SHAPES, ROLES, HELDS, DEPTHS, RATES, SIZES]
    seen = {
        (i, j, combo[i], combo[j])
        for combo in COMBOS
        for i in range(len(axes))
        for j in range(i + 1, len(axes))
    }
    missing = [
        (AXES[i], AXES[j], a, b)
        for i in range(len(axes))
        for j in range(i + 1, len(axes))
        for a in axes[i]
        for b in axes[j]
        if (i, j, a, b) not in seen
    ]
    assert not missing, missing
    assert any(
        role == "skip" and shape == HandOff.SPLIT and held == "l1"
        for shape, role, held, _, _, _ in COMBOS
    )


def test_varying_one_axis_yields_distinct_toys_for_every_role(device):
    """For each role, varying shape, held, rate or size alone yields distinct (recorded operators, Region) pairs.

    ``depth`` is excluded here: a combo's depth is a name (min−1, min, knee,
    more), resolved against ``analyze``'s real ``min_depth``/``knee_depth``
    only inside a test body (never here, since nothing may call the stubbed
    analysis at collection); the device-free distinctness this test checks
    is over the axes a toy's builder encodes directly.
    """
    roles = sorted({role for _, role, _, _, _, _ in COMBOS})
    from iron.tests.support.toys_edges import HELDS, RATES, SHAPES, SIZES

    for role in roles:
        for axis_name, axis_values, fixed in [
            ("shape", SHAPES, dict(held=HELDS[0], rate="same", size="recorded")),
            ("held", HELDS, dict(shape=SHAPES[0], rate="same", size="recorded")),
            ("rate", RATES, dict(shape=SHAPES[0], held=HELDS[0], size="recorded")),
            ("size", SIZES, dict(shape=SHAPES[0], held=HELDS[0], rate="same")),
        ]:
            seen = []
            for value in axis_values:
                kwargs = dict(fixed, **{axis_name: value})
                _, recording, region, _ = combination_toy(
                    device,
                    kwargs["shape"],
                    role,
                    kwargs["held"],
                    "min",
                    kwargs["rate"],
                    kwargs["size"],
                )
                key = (tuple(s.op for s in recording.steps), region)
                assert not any(
                    key == other for other in seen
                ), f"{role}: varying {axis_name} did not change the toy at {value!r}"
                seen.append(key)


@pytest.mark.parametrize("combo", COMBOS, ids=_combo_id)
def test_each_toys_region_matches_its_own_recording(combo, device):
    """Each toy's region matches exactly one run of its own recording's steps, so a test of it tests the steps it names."""
    _, recording, region, _ = combination_toy(device, *combo)
    assert len(recording.occurrences(Entry(region))) == 1


# A memtile hold whose copy reads straight from the host: a fifo only host
# streams touch, no core's.
_HOST_ONLY = (HandOff.BROADCAST, "through_memory", "memtile", "more", "same", "smaller")


def test_a_fifo_only_host_streams_touch_runs_in_its_step_s_phase(device):
    """The analysis gives a fifo only host streams touch its transferring step's phase.

    So the toy's least depths are read and fit holds it, where it raised
    KeyError.
    """
    _, recording, region, _ = combination_toy(device, *_HOST_ONLY)
    assert set(least_depths(region, recording, device)) == set(region.edges)
    profile = Profile()
    profile.add_entry(Entry(region))
    verdict = fit(profile, [Timed(recording)], device)
    assert verdict.ok, verdict.why


@pytest.mark.supported_devices("npu2")
def test_a_fifo_only_host_streams_touch_is_bit_identical_past_its_knee(device):
    """That toy at the depth "more" names (its knee and one): bit-identical to the steps apart."""
    _, recording, region, index = combination_toy(device, *_HOST_ONLY)
    call = Timed(
        recording,
        values={
            v.name: limit.hi - 1 for v, limit in zip(recording.values, recording.limits)
        },
    )
    ceiling = Ceiling.stored(device.name)
    analysis = analyze(
        region,
        recording,
        device,
        call.values,
        None if ceiling is None else ceiling.mixed,
    )
    edge = region.edges[index]
    depth = depth_from_bounds(
        "more", analysis.min_depth[edge], analysis.knee_depth[edge]
    )
    profile = Profile()
    profile.add_entry(Entry(with_resolved_depth(region, index, depth)))
    verdict = fit(profile, [call], device)
    assert verdict.ok, verdict.why
    result = check(profile, Profile(), [call], device, Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.parametrize("combo", COMBOS, ids=_combo_id)
def test_fit_with_no_device_bound_gives_each_toy_the_verdict_it_gives_bound(
    combo, device
):
    """``search`` calls ``fit`` with no device bound: each toy gets the verdict, or the wait, it gets with the device bound, never another raise."""
    _, recording, region, _ = combination_toy(device, *combo)
    profile = Profile()
    profile.add_entry(Entry(region))
    outcomes = []
    for binding in (device, None):
        with aie_utils.set_current_device(binding):
            try:
                verdict = fit(profile, [Timed(recording)], device)
                outcomes.append((verdict.ok, verdict.stage, verdict.why))
            except NotImplementedError as e:
                outcomes.append(("waits", str(e)))
    assert outcomes[1] == outcomes[0]


@pytest.mark.parametrize("combo", COMBOS, ids=_combo_id)
def test_each_toy_round_trips_and_is_reached_by_candidate_edits(
    combo, tmp_path, device
):
    """Each toy's region round-trips through the profile, and composing ``candidates``' edits reaches it.

    First the region's own edit, every hand-off an edge of the analysis's
    kind, then one edge's hold at a time, each an edit ``candidates`` yields
    for the profile as it then stands.
    """
    _, recording, region, _ = combination_toy(device, *combo)
    entry = Entry(region)
    profile = Profile()
    profile.add_entry(entry)
    profile.save(tmp_path / "combination.json")
    loaded = Profile.load(tmp_path / "combination.json")
    assert loaded.entries() == [entry]
    reached = reached_by_candidates(region, [Timed(recording)], device)
    assert reached.entries() == [entry]


@pytest.mark.parametrize(
    "device", [pytest.param("npu1", id="device_npu1")], indirect=True
)
def test_the_diamond_past_a_core_is_refused_at_counts_on_npu1(device):
    """The diamond equal later_phase knee on npu1, as on npu2: fit refuses it at counts, its core past a core tile's input channels, before any composition."""
    (combo,) = _DIAMOND_PAST_A_CORE
    _, recording, region, _ = combination_toy(device, *combo)
    profile = Profile()
    profile.add_entry(Entry(region))
    call = Timed(
        recording,
        values={
            v.name: limit.hi - 1 for v, limit in zip(recording.values, recording.limits)
        },
    )
    verdict = fit(profile, [call], device)
    assert not verdict.ok and verdict.stage == "counts", verdict
    assert "input channels" in (verdict.why or ""), verdict.why


@pytest.mark.parametrize(
    ("device", "combo", "refused", "refusal", "placed_past"),
    [
        pytest.param(
            name,
            combo,
            _REFUSED_COMBOS[name].get(combo),
            _REFUSED_AT_ANALYSIS.get(combo),
            _PLACED_PAST[name].get(combo),
            id=f"device_{name}-{_combo_id(combo)}",
            marks=(
                ()
                if combo
                in _BUILT_COMBOS[name]
                | _REFUSED_COMBOS[name].keys()
                | _REFUSED_AT_ANALYSIS.keys()
                | _PLACED_PAST[name].keys()
                else unbuilt
            ),
        )
        for name in sorted(DEVICES)
        for combo in COMBOS
    ],
    indirect=["device"],
)
@pytest.mark.supported_devices("npu1", "npu2")
def test_each_toy_is_bit_identical_or_refused_below_the_minimum_depth(
    combo, refused, refusal, placed_past, device
):
    """Each toy, at its depth resolved from the analysis, is bit-identical to the steps run apart; below the minimum it is refused.

    A toy past a core's locks (``refused``, the count it names) is refused
    at every depth, as is one the analysis finds no depth for (an L1 hold
    across a phase, say).
    One fit refuses at the analysis whatever its depth (``refusal``, a phrase
    the refusal names) is refused so before any depth is read. One every
    placer fit may try refuses (``placed_past``, a phrase the placers name)
    is waited on, naming it.

    The depth is resolved from ``analyze`` inside this test body, never at
    collection or in the toy builder: a hard-coded depth is not the minimum
    for every edge, so only the analysis, run on this toy's own region and
    recording, says what minimum/knee are here. It is the analysis ``fit``
    runs, at the device's stored DDR rates, and one below the minimum is
    refused naming that minimum, so the minimum is the boundary.
    """
    shape, role, held, depth, rate, size = combo
    _, recording, region, index = combination_toy(device, *combo)
    # A bounded toy runs at the most its per-call value may be.
    call = Timed(
        recording,
        values={
            v.name: limit.hi - 1 for v, limit in zip(recording.values, recording.limits)
        },
    )
    if refusal is not None:
        profile = Profile()
        profile.add_entry(Entry(region))
        verdict = fit(profile, [call], device)
        assert not verdict.ok
        assert verdict.stage == "analysis"
        assert refusal in (verdict.why or "")
        return
    if refused is not None:
        profile = Profile()
        profile.add_entry(Entry(region))
        verdict = fit(profile, [call], device)
        assert not verdict.ok
        assert verdict.stage == "counts"
        assert refused in (verdict.why or "")
        return
    if placed_past is not None:
        profile = Profile()
        profile.add_entry(Entry(region))
        with pytest.raises(NotImplementedError, match=placed_past):
            fit(profile, [call], device)
        return
    ceiling = Ceiling.stored(device.name)
    analysis = analyze(
        region,
        recording,
        device,
        call.values,
        None if ceiling is None else ceiling.mixed,
    )
    edge = region.edges[index]
    if edge not in analysis.min_depth:
        # No depth the region runs at: refused at every one.
        profile = Profile()
        profile.add_entry(Entry(region))
        verdict = fit(profile, [call], device)
        assert not verdict.ok
        assert verdict.stage == "analysis"
        return
    least = analysis.min_depth[edge]
    knee = least if depth == "min_minus_one" else analysis.knee_depth[edge]
    resolved = with_resolved_depth(region, index, depth_from_bounds(depth, least, knee))
    profile = Profile()
    profile.add_entry(Entry(resolved))
    verdict = fit(profile, [call], device)
    if depth == "min_minus_one":
        assert not verdict.ok
        assert verdict.stage == "analysis"
        assert f"below its least depth, {least}" in (verdict.why or "")
        return
    assert verdict.ok, verdict.why
    base = Profile()
    result = check(profile, base, [call], device, Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.supported_devices("npu2")
def test_a_fusion_only_the_annealing_placer_places_builds_as_an_xclbin_per_step(
    device,
):
    """The fan-out of slices held in L1 at its least depth, an xclbin per step: bit-identical to the steps apart.

    The sequential placer finds no core beside the owner of the slices' shared
    L1 buffer for every reader; the annealing one places them all, as a full
    ELF's build does.
    """
    combo = (HandOff.SLICES, "fan_out", "l1", "more", "same", "recorded")
    _, recording, region, index = combination_toy(device, *combo)
    least = analyze(region, recording, device).min_depth[region.edges[index]]
    profile, base = Profile(), Profile()
    profile.add_entry(Entry(with_resolved_depth(region, index, least)))
    for p in (profile, base):
        p.add_schedule(Schedule(version=recording.version, packaging="xclbin"))
    result = check(profile, base, [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.parametrize(
    "combo",
    [
        (HandOff.JOIN, "chain", "l1", "min_minus_one", "same", "recorded"),
        (HandOff.LAYOUT, "fan_in", "l1", "min_minus_one", "same", "recorded"),
    ],
    ids=_combo_id,
)
@pytest.mark.supported_devices("npu2")
def test_a_toy_the_table_holds_below_its_least_depth_is_bit_identical_at_it(
    combo, device
):
    """A toy whose L1 join takes whole source lanes over packets, tabled only below its least depth, is bit-identical at that least depth.

    Its held join's whole lanes ride out-of-order packet flows onto the
    joining tile's one shared input channel (``Staging.whole_joined``).
    """
    _, recording, region, index = combination_toy(device, *combo)
    call = Timed(
        recording,
        values={
            v.name: limit.hi - 1 for v, limit in zip(recording.values, recording.limits)
        },
    )
    ceiling = Ceiling.stored(device.name)
    least = analyze(
        region,
        recording,
        device,
        call.values,
        None if ceiling is None else ceiling.mixed,
    ).min_depth[region.edges[index]]
    profile = Profile()
    profile.add_entry(Entry(with_resolved_depth(region, index, least)))
    result = check(profile, Profile(), [call], device, Refinement.EXACT)
    assert result.ok, result.why


def test_a_join_s_pool_two_readers_take_off_its_own_tile_waits_on_the_dialect():
    """JOIN fan_out held in L1 on npu1, at its least depth: the join's pool, on a tile of its own, is read by the core and a memtile restage, and fit waits naming the dialect's 1-to-1 allocate."""
    device = DEVICES["npu1"]()
    combo = (HandOff.JOIN, "fan_out", "l1", "min_minus_one", "same", "recorded")
    with aie_utils.set_current_device(device):
        _, recording, region, index = combination_toy(device, *combo)
        call = Timed(recording)
        least = analyze(region, recording, device, call.values, None).min_depth[
            region.edges[index]
        ]
        profile = Profile()
        profile.add_entry(Entry(with_resolved_depth(region, index, least)))
        with pytest.raises(NotImplementedError, match="allocates a pool to one reader"):
            fit(profile, [call], device)


_SKIP_JOIN = (HandOff.JOIN, "skip", "later_phase", "more", "different", "recorded")


@pytest.mark.parametrize(
    "device", [pytest.param("npu2", id="device_npu2")], indirect=True
)
def test_an_output_restages_read_in_l1_and_through_memtiles_delivers_both_its_slots(
    device,
):
    """skip_join later_phase more different: Add's ``y``, joined in L1 for RMSNorm and restaged through memtiles for the later Add, delivers each lane's 192-element slot to both.

    The region's staged edge stays staged in the fusion: its reader restages
    through memtiles, taking the slot as ``y``'s object.
    """
    _, recording, region, _ = combination_toy(device, *_SKIP_JOIN)
    profile = Profile()
    profile.add_entry(Entry(region))
    _, fused = composed(recording, profile)
    (fusion,) = [f for f in fused if len(f.steps) > 1]
    assert EdgeKind.STAGED in {e.kind for e in fusion.edges}
    designs = [OperatorDesign(recording.steps[s].op.resolved()) for s in fusion.steps]
    configured, _ = fused_configuration("skip_join", fusion, designs)
    text = str(
        Program.compose([configured], entry=configured.runtimes[0]).resolve_program()
    )
    delivered = re.findall(
        r"objectfifo @\w+\(%\w+, \{%\w+, %\w+\}, [^)]*\) : "
        r"!aie\.objectfifo<memref<96xbf16>>\s+-> !aie\.objectfifo<memref<192xbf16>>",
        text,
    )
    assert len(delivered) == 8, delivered


@pytest.mark.skipif(
    JOIN_PIECES,
    reason="the installed mlir-aie lands an out-of-order join source's slot of "
    "several objects (aie.objectfifo.segment locksOf), so nothing waits on it",
)
@pytest.mark.parametrize(
    "device", [pytest.param("npu2", id="device_npu2")], indirect=True
)
def test_a_lane_delivering_its_slot_out_of_order_waits_on_the_dialect(device):
    """skip_join's join takes seven DMA lanes past its core's channels, so over packets each rides an out-of-order flow.

    An out-of-order descriptor fills one whole receiving descriptor, not a
    slot of two objects: the composer and fit both wait on the dialect
    landing a source's slot an object a descriptor.
    """
    _, recording, region, _ = combination_toy(device, *_SKIP_JOIN)
    profile = Profile()
    profile.add_entry(Entry(region))
    _, fused = composed(recording, profile)
    (fusion,) = [f for f in fused if len(f.steps) > 1]
    designs = [OperatorDesign(recording.steps[s].op.resolved()) for s in fusion.steps]
    with pytest.raises(NotImplementedError, match="an out-of-order flow does not"):
        fused_configuration(
            "skip_join", dataclasses.replace(fusion, packets=True), designs
        )
    call = Timed(
        recording,
        values={
            v.name: limit.hi - 1 for v, limit in zip(recording.values, recording.limits)
        },
    )
    with pytest.raises(NotImplementedError, match="an out-of-order flow does not take"):
        fit(profile, [call], device)


@pytest.mark.skipif(
    not JOIN_PIECES,
    reason="needs mlir-aie landing an out-of-order join source's slot of several "
    "objects, one segment each (aie.objectfifo.segment locksOf, batch-8)",
)
@pytest.mark.parametrize(
    "device", [pytest.param("npu2", id="device_npu2")], indirect=True
)
def test_a_lane_delivering_its_slot_out_of_order_lands_an_object_a_descriptor(device):
    """skip_join over packets: each of ``y``'s lanes rides an out-of-order flow as its own 96-element objects, two to a 192-element slot of each join.

    Fit counts a descriptor an object: with the staged edge one deep, the
    RMSNorm join's seven DMA lanes take 14 of a core tile's 16, and three
    deep, the staged join's three take 18 (refused). A lane is one fifo to
    both readers' joins, whose out-of-order destinations land as many
    descriptors, the deepest pool's: with the staged edge deeper than the
    RMSNorm join's pool, that join waits on a send to each reader.
    """
    _, recording, region, index = combination_toy(device, *_SKIP_JOIN)
    profile = Profile()
    profile.add_entry(Entry(region))
    _, fused = composed(recording, profile)
    (fusion,) = [f for f in fused if len(f.steps) > 1]
    designs = [OperatorDesign(recording.steps[s].op.resolved()) for s in fusion.steps]
    configured, _ = fused_configuration(
        "skip_join", dataclasses.replace(fusion, packets=True), designs
    )
    text = str(
        Program.compose([configured], entry=configured.runtimes[0]).resolve_program()
    )
    pieced = re.findall(
        r"objectfifo @\w+\(%\w+, \{%\w+, %\w+\}, \[(\d+) : i32[^)]*\) \{[^\n]*"
        r"out_of_order = true[^\n]*\} : !aie\.objectfifo<memref<96xbf16>> *$",
        text,
        re.M,
    )
    assert len(pieced) == 8, pieced
    # Both joins land each lane on their tile's shared channel 0.
    ports = re.findall(
        r"objectfifo @\w+\(%\w+, \{%\w+, %\w+\}, [^)]*\) \{cons_ports = \[([^\]]*)\]"
        r"[^\n]*out_of_order = true[^\n]*\} : !aie\.objectfifo<memref<96xbf16>> *$",
        text,
        re.M,
    )
    assert ports == ["#aie.end_port<DMA : 0>, #aie.end_port<DMA : 0>"] * 8, ports
    # Each lane sends from as many buffers as the RMSNorm join receives into:
    # its pool's depth, two descriptors a slot.
    (joined,) = re.findall(
        r"objectfifo\.link \[(?:@\w+, ){7}@\w+\] -> \[@(\w+)\]", text
    )
    (pool,) = re.findall(
        rf"objectfifo @{joined}\(%\w+, \{{%\w+\}}, \[(\d+) : i32, (\d+) : i32\]\)", text
    )
    assert {int(d) for d in pieced} == {2 * max(map(int, pool))}, (pieced, pool)
    # Every join the lanes reach, the later Add's memtile joins too, lands
    # as many: its pool's rounds, two descriptors a slot.
    joins = re.findall(
        r"objectfifo\.link \[(?:@\w+, ){3,7}@\w+\] -> \[@(\w+)\]\(\[0, 192", text
    )
    pools = [
        int(d)
        for name in joins
        for d in re.findall(
            rf"objectfifo @{name}\(%\w+, \{{%\w+\}}, \[(\d+) : i32", text
        )
    ]
    assert len(pools) == 3 and {2 * d for d in pools} == {int(d) for d in pieced}, (
        joins,
        pools,
        pieced,
    )
    model = get_target_model(device.resolve())
    joins = {}
    for depth in (1, 2, 3):
        derivation = Derivation(
            with_resolved_depth(region, index, depth),
            recording,
            device,
            Timed(recording).values,
        )
        joins[depth] = {
            edge.input: (derivation, edge, (p, c))
            for edge, p, c in derivation.wired
            if (edge.producer, edge.output) == (0, "y")
        }
    for derivation, edge, ends in joins[1].values():
        assert _restaged_on_cores(derivation, edge, ends, False, model) is None
    derivation, edge, ends = joins[2]["x"]
    with pytest.raises(NotImplementedError, match="a send to each reader"):
        _restaged_on_cores(derivation, edge, ends, False, model)
    derivation, edge, ends = joins[3]["b"]
    what, why = _restaged_on_cores(derivation, edge, ends, False, model)
    assert what == "buffer descriptors" and "takes 18 buffer descriptors" in why, why


@pytest.mark.skipif(
    not JOIN_PIECES,
    reason="needs mlir-aie landing an out-of-order join source's slot of several "
    "objects, one segment each (aie.objectfifo.segment locksOf, batch-8)",
)
@pytest.mark.parametrize(
    "device", [pytest.param("npu2", id="device_npu2")], indirect=True
)
def test_a_core_reading_a_join_beside_it_shares_only_the_inputs_past_its_channels(
    device,
):
    """skip_join over packets: RMSNorm's core reads its join's pool in place on the free core tile beside it, which takes none of its channels.

    Its other inputs share its two input channels only as many as run it
    short, so the GEMV's weights, a call of which no memtile holds, keep a
    channel of their own, filled straight from the shim.
    """
    _, recording, region, _ = combination_toy(device, *_SKIP_JOIN)
    profile = Profile()
    profile.add_entry(Entry(region))
    _, fused = composed(recording, profile)
    (fusion,) = [f for f in fused if len(f.steps) > 1]
    designs = [OperatorDesign(recording.steps[s].op.resolved()) for s in fusion.steps]
    configured, _ = fused_configuration(
        "skip_join", dataclasses.replace(fusion, packets=True), designs
    )
    text = str(
        Program.compose([configured], entry=configured.runtimes[0]).resolve_program()
    )
    weights = re.findall(
        r"objectfifo @\w+\(%(\w+?)(?:_\d+)?, \{%(\w+?)(?:_\d+)?\}, (\d+) : i32\)"
        r"[^\n]*!aie\.objectfifo<memref<2x1536xbf16>>",
        text,
    )
    assert weights == [("logical_shim_noc", "logical_core", "2")], weights


@pytest.mark.skipif(
    not JOIN_PIECES,
    reason="needs mlir-aie landing an out-of-order join source's slot of several "
    "objects, one segment each (aie.objectfifo.segment locksOf, batch-8)",
)
@pytest.mark.parametrize(
    "device", [pytest.param("npu2", id="device_npu2")], indirect=True
)
def test_a_pieced_lane_read_first_outside_its_group_still_sends_from_d_k_buffers(
    device,
):
    """Add's lanes, read first by a step outside the worker group with no chosen depth, send their slots out of order from D * k buffers all the same.

    Each lane lands its 192-element slot as two 96-element objects at both
    joins, neither on a core, so re-armed every call: the call's one round
    deep, two buffers.
    """
    recording, region = join_read_first_outside_its_group()
    profile = Profile()
    profile.add_entry(Entry(region))
    _, fused = composed(recording, profile)
    (fusion,) = [f for f in fused if len(f.steps) > 1]
    designs = [OperatorDesign(recording.steps[s].op.resolved()) for s in fusion.steps]
    configured, _ = fused_configuration(
        "first_outside", dataclasses.replace(fusion, packets=True), designs
    )
    text = str(
        Program.compose([configured], entry=configured.runtimes[0]).resolve_program()
    )
    senders = re.findall(
        r"objectfifo @\w+\(%\w+, \{%\w+, %\w+\}, \[(\d+) : i32[^\n]*"
        r"out_of_order = true[^\n]*memref<96xbf16>",
        text,
    )
    (joined,) = re.findall(
        r"objectfifo\.link \[(?:@\w+, ){7}@\w+\] -> \[@(\w+)\]", text
    )
    (pool,) = re.findall(
        rf"objectfifo @{joined}\(%\w+, \{{%\w+\}}, \[(\d+) : i32, (\d+) : i32\]\)", text
    )
    assert pool == ("1", "1"), pool
    assert senders == ["2"] * 8, senders


@pytest.mark.parametrize(
    "device", [pytest.param("npu2", id="device_npu2")], indirect=True
)
def test_a_shared_output_s_lanes_joined_out_of_order_ride_out_of_order(device):
    """fan_out join later_phase over packets: RMSNorm's lanes, sent on a shared channel, ride out of order wherever they land on a channel 0.

    Both of core 0's joins take each lane on channel 0; a lane landing there
    in order would share it with the out-of-order ones, which the dialect
    refuses (a channel its fifos reach in turn holds their order).
    """
    combo = (HandOff.JOIN, "fan_out", "later_phase", "min", "same", "recorded")
    _, recording, region, _ = combination_toy(device, *combo)
    profile = Profile()
    profile.add_entry(Entry(region))
    _, fused = composed(recording, profile)
    (fusion,) = [f for f in fused if len(f.steps) > 1]
    designs = [OperatorDesign(recording.steps[s].op.resolved()) for s in fusion.steps]
    configured, _ = fused_configuration(
        "fan_out_join", dataclasses.replace(fusion, packets=True), designs
    )
    text = str(
        Program.compose([configured], entry=configured.runtimes[0]).resolve_program()
    )
    pinned = [
        line
        for line in text.splitlines()
        if re.search(r"objectfifo @\w+\(.*cons_ports = \[[^\]]*DMA : 0", line)
    ]
    assert pinned
    assert all("out_of_order = true" in line for line in pinned), pinned


@pytest.mark.skipif(
    not JOIN_PIECES,
    reason="needs mlir-aie landing an out-of-order join source's slot of several "
    "objects, one segment each (aie.objectfifo.segment locksOf, batch-8)",
)
@pytest.mark.parametrize(
    "device", [pytest.param("npu2", id="device_npu2")], indirect=True
)
def test_skip_join_one_deep_s_beside_join_holds_its_call_s_one_round(device):
    """skip_join one deep: the beside join of y's 8 lanes pools the call's one round, 16 descriptors, read one deep.

    The join sits on the free core tile beside RMSNorm's core, which reads it
    there in place. Each lane lands its two-object slot, two descriptors a
    lane, as in the later Add's memtile joins, also one round. Two
    rounds deep, as RMSNorm's own end would keep it, the tile took 32, past
    16; re-armed every call, the join holds only the call's rounds. Every
    core tile is then within its locks and descriptors.
    """
    _, recording, region, index = combination_toy(device, *_SKIP_JOIN)
    profile = Profile()
    profile.add_entry(Entry(with_resolved_depth(region, index, 1)))
    _, fused = composed(recording, profile)
    (fusion,) = [f for f in fused if len(f.steps) > 1]
    designs = [OperatorDesign(recording.steps[s].op.resolved()) for s in fusion.steps]
    configured, _ = fused_configuration(
        "skip_join", dataclasses.replace(fusion, packets=True), designs
    )
    module = Program.compose(
        [configured], entry=configured.runtimes[0]
    ).resolve_program()
    (join,) = [
        line
        for line in re.findall(
            r"aie\.objectfifo\.link \[[^\]]*\] -> \[@\w+\]", str(module)
        )
        if line.count("@") == 9
    ]
    (out,) = re.findall(r"-> \[@(\w+)\]", join)
    assert re.search(
        rf"aie\.objectfifo @{out}\([^\n]*\[1 : i32, 1 : i32\]", str(module)
    )
    counts = core_counts(module, device)
    assert (16, 16) in {(c.locks, c.bds) for c in counts.values()}
    assert core_shortfall(module, device) is None


@pytest.mark.skipif(
    not JOIN_PIECES,
    reason="needs mlir-aie landing an out-of-order join source's slot of several "
    "objects, one segment each (aie.objectfifo.segment locksOf, batch-8)",
)
@pytest.mark.parametrize(
    "device", [pytest.param("npu2", id="device_npu2")], indirect=True
)
def test_skip_join_s_links_between_core_0_and_core_3_are_homed_on_core_3(device):
    """skip_join one deep: C's distribute and the tail's join, between the hub (core 0) and core 3, sit on core 3's tile.

    Their pools leave the hub: core 0 writes and reads them there in place
    as a neighbour, core 3 its own lanes on its tile, no flow between the
    two. Core 0 then takes 14 locks and 14 descriptors that cannot leave
    its tile, core 3 12 locks (4 of them the pools' segments both cores
    use) and 8; a segment only core 0 uses may hold its pair on either.
    """
    _, recording, region, index = combination_toy(device, *_SKIP_JOIN)
    profile = Profile()
    profile.add_entry(Entry(with_resolved_depth(region, index, 1)))
    _, fused = composed(recording, profile)
    (fusion,) = [f for f in fused if len(f.steps) > 1]
    designs = [OperatorDesign(recording.steps[s].op.resolved()) for s in fusion.steps]
    configured, _ = fused_configuration(
        "skip_join", dataclasses.replace(fusion, packets=True), designs
    )
    module = Program.compose(
        [configured], entry=configured.runtimes[0]
    ).resolve_program()
    text = str(module)
    allocated = dict(re.findall(r"aie\.objectfifo\.allocate @(\w+)\((%\w+)\)", text))
    homed = {
        name: allocated[name]
        for link in re.findall(r"objectfifo\.link \[[^\]]*\] -> \[[^\]]*\]", text)
        for name in re.findall(r"@(\w+)", link)
        if len(re.findall(r"@(\w+)", link)) == 3
        and allocated.get(name, "%logical_core") != "%logical_core"
    }
    for name in homed:
        (line,) = re.findall(rf"aie\.objectfifo @{name}\([^\n]*", text)
        assert "transport" not in line, line
    assert len(homed) == 6 and len(set(homed.values())) == 1, homed
    (core_3,) = set(homed.values())
    counts = core_counts(module, device)
    assert (counts["%logical_core"].locks, counts["%logical_core"].bds) == (14, 14)
    assert (counts[core_3].locks, counts[core_3].bds) == (12, 8)


@pytest.mark.extensive
@pytest.mark.skipif(
    not JOIN_PIECES,
    reason="needs mlir-aie landing an out-of-order join source's slot of several "
    "objects, one segment each (aie.objectfifo.segment locksOf, batch-8)",
)
@pytest.mark.parametrize(
    "device", [pytest.param("npu2", id="device_npu2")], indirect=True
)
def test_fit_s_core_counts_agree_with_the_split_pools_of_skip_join_one_deep(device):
    """skip_join one deep, placed and split into pools: each core's DMA and link-segment locks and descriptors are fit's counts (``split_core_counts``)."""
    _, recording, region, index = combination_toy(device, *_SKIP_JOIN)
    profile = Profile()
    profile.add_entry(Entry(with_resolved_depth(region, index, 1)))
    _, fused = composed(recording, profile)
    (fusion,) = [f for f in fused if len(f.steps) > 1]
    designs = [OperatorDesign(recording.steps[s].op.resolved()) for s in fusion.steps]
    configured, _ = fused_configuration(
        "skip_join", dataclasses.replace(fusion, packets=True), designs
    )
    module = Program.compose(
        [configured], entry=configured.runtimes[0]
    ).resolve_program()
    assert re.search(r"objectfifo\.link \[", str(module))
    assert split_core_counts(str(module), seconds=1200) == sorted(
        (c.locks, c.bds)
        for c in core_counts(module, device).values()
        if c.locks or c.bds
    )


@pytest.mark.skipif(
    not JOIN_PIECES,
    reason="needs mlir-aie landing an out-of-order join source's slot of several "
    "objects, one segment each (aie.objectfifo.segment locksOf, batch-8)",
)
@pytest.mark.parametrize(
    "device", [pytest.param("npu2", id="device_npu2")], indirect=True
)
def test_skip_join_s_out_of_order_joins_with_no_core_of_their_own_wait_at_compose(
    device,
):
    """skip_join over packets: y's lanes land out of order where no core replenishes the channel; the build refuses it and fit waits on it.

    RMSNorm's join sits on a free core tile beside its core, and the later
    Add's joins on memtiles: none has a core of its own to push the
    channel's tasks again as it releases them.
    """
    _, recording, region, index = combination_toy(device, *_SKIP_JOIN)
    region = with_resolved_depth(region, index, 1)
    profile = Profile()
    profile.add_entry(Entry(region))
    _, fused = composed(recording, profile)
    (fusion,) = [f for f in fused if len(f.steps) > 1]
    designs = {
        str(s): OperatorDesign(recording.steps[s].op.resolved()) for s in fusion.steps
    }
    refused = fits(
        designs, fusion=dataclasses.replace(fusion, packets=True), placer=SEQUENTIAL
    )
    assert refused is not None and UNREPLENISHED in refused, refused
    with pytest.raises(NotImplementedError, match=re.escape(UNREPLENISHED)):
        fit(profile, [Timed(recording)], device)


def test_a_lane_filled_in_pieces_and_read_elsewhere_too_waits_at_compose(device):
    """A lane filled in pieces, read in place by a restage and through a memtile: the build waits naming it, at either transport, and fit waits on it.

    skip split l1 more different: the first add fills each object of its
    lanes in two pieces, the second add's restage reads them in place on its
    core and RMSNorm through a memtile. The dialect fills an object in pieces
    in place for one reader only; its allocate refused the lane at resolve.
    """
    _, recording, region, _ = combination_toy(
        device, HandOff.SPLIT, "skip", "l1", "more", "different", "recorded"
    )
    profile = Profile()
    profile.add_entry(Entry(region))
    _, fused = composed(recording, profile)
    (fusion,) = [f for f in fused if len(f.steps) > 1]
    designs = [OperatorDesign(recording.steps[s].op.resolved()) for s in fusion.steps]
    for packets in (False, True):
        with pytest.raises(NotImplementedError, match="elements a piece into the"):
            fused_configuration(
                "skip", dataclasses.replace(fusion, packets=packets), designs
            )
    with pytest.raises(NotImplementedError, match="in place for one reader only"):
        fit(profile, [Timed(recording)], device)


@pytest.mark.skipif(
    not JOIN_PIECES,
    reason="needs mlir-aie landing an out-of-order join source's slot of several "
    "objects, one segment each (aie.objectfifo.segment locksOf, batch-8)",
)
@pytest.mark.parametrize("shape", [HandOff.SPLIT, HandOff.EQUAL])
def test_a_lane_out_of_order_in_pieces_read_alone_elsewhere_refuses_packets(
    device, shape
):
    """skip later_phase different over packets: the add's lanes go out of order to RMSNorm's held join in pieces, and the later add takes each lane alone, so packets are refused and circuits build.

    Only a join lands a lane's slot a segment each; a restage of one lane
    (split) or the lane read as it is on the add's own core (equal) would
    receive the pieces as slots: the build's link offsets or kernel call
    failed the verifier at resolve.
    """
    _, recording, region, _ = combination_toy(
        device, shape, "skip", "later_phase", "min", "different", "recorded"
    )
    profile = Profile()
    profile.add_entry(Entry(region))
    _, fused = composed(recording, profile)
    (fusion,) = [f for f in fused if len(f.steps) > 1]
    designs = [OperatorDesign(recording.steps[s].op.resolved()) for s in fusion.steps]
    with pytest.raises(OutOfOrderSlots, match="only a join lands"):
        fused_configuration("skip", dataclasses.replace(fusion, packets=True), designs)
    configured, _ = fused_configuration(
        "skip", dataclasses.replace(fusion, packets=False), designs
    )
    Program.compose([configured], entry=configured.runtimes[0]).resolve_program()


@pytest.mark.parametrize(
    "device", [pytest.param("npu2", id="device_npu2")], indirect=True
)
def test_fit_composes_a_staged_edge_within_a_worker_group_as_the_build_does(device):
    """skip_join one deep: fit's module, its region's edges passed as they are, is the build's, the staged edge restaged through memtiles.

    Between steps of one worker group a stream whose lanes do not meet is
    held in L1; a staged edge is restaged through memtiles. Fit composes the
    region's own edges, kinds and depths, as ``composed`` gives the build.
    """
    _, recording, region, index = combination_toy(device, *_SKIP_JOIN)
    region = with_resolved_depth(region, index, 1)
    profile = Profile()
    profile.add_entry(Entry(region))
    _, fused = composed(recording, profile)
    (fusion,) = [f for f in fused if len(f.steps) > 1]
    ops = [recording.steps[s].op.resolved() for s in fusion.steps]
    for packets in (False, True):
        configured, _ = fused_configuration(
            "fused",
            dataclasses.replace(fusion, packets=packets, drains=1),
            [OperatorDesign(op) for op in ops],
        )
        built = str(
            Program.compose(
                [configured], entry=configured.runtimes[0]
            ).resolve_program()
        )
        fitted = str(
            _composed_module(
                {str(k): OperatorDesign(op) for k, op in enumerate(ops)},
                FusionKind.STAGED,
                edges=[e for e in region.edges if not e.across_calls],
                workers=region.workers,
                packets=packets,
                phases=fusion.phases,
            )
        )
        assert fitted == built
        # The later Add's half of y joins on a memtile.
        assert re.search(
            r"objectfifo\.link \[(?:@\w+, ){3}@\w+\] -> \[@(\w+)\]", fitted
        ), fitted


@pytest.mark.parametrize(
    "device", [pytest.param("npu2", id="device_npu2")], indirect=True
)
def test_a_memtile_join_lanes_race_into_out_of_order_holds_a_call_s_rounds(device):
    """Three of each four lanes racing out of order into a memtile join pool a call's rounds there, as in Mul's join they reach too; past a memtile, it waits.

    Bounded, each SiLU lane moves eight tiles a call round-robin, so each
    join takes eight rounds a call. On their shared channel, a lane a round
    ahead into a full slot stalls the others' packets behind it
    (COMPILER-FAILURES #30): Add's memtile join, chosen one deep, pools all
    eight, as Mul's join on its core does.
    """
    for rounds, within in ((8, True), (300, False)):
        recording, region = racing_skip(rounds)
        profile = Profile()
        profile.add_entry(Entry(region))
        _, fused = composed(recording, profile)
        (fusion,) = [f for f in fused if len(f.steps) > 1]
        designs = [
            OperatorDesign(recording.steps[s].op.resolved()) for s in fusion.steps
        ]
        packeted = dataclasses.replace(fusion, packets=True)
        if not within:
            with pytest.raises(NotImplementedError, match="COMPILER-FAILURES #30"):
                fused_configuration("racing_skip", packeted, designs)
            continue
        configured, _ = fused_configuration("racing_skip", packeted, designs)
        text = str(
            Program.compose(
                [configured], entry=configured.runtimes[0]
            ).resolve_program()
        )
        pools = re.findall(
            r"objectfifo @\w+\(%logical_mem\w*, \{%logical_core\w*\}, \[(\d+) : i32",
            text,
        )
        assert pools == [str(rounds)] * 2, pools


@pytest.mark.extensive
@pytest.mark.parametrize("combo", COMBOS, ids=_combo_id)
@pytest.mark.supported_devices("npu1", "npu2")
def test_each_toy_is_searched_and_the_result_passes_check(combo, device):
    """The tuner, run on each toy alone, keeps a profile that passes ``check`` against the start, exact."""
    _, recording, _, _ = combination_toy(device, *combo)
    # A bounded toy runs at the most its per-call value may be.
    call = Timed(
        recording,
        values={
            v.name: limit.hi - 1 for v, limit in zip(recording.values, recording.limits)
        },
    )
    start = Profile()
    found = search([call], start, device, budget_s=10.0)
    result = check(found, start, [call], device, Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.parametrize(
    "device", [pytest.param("npu2", id="device_npu2")], indirect=True
)
@pytest.mark.parametrize("shape", [HandOff.BROADCAST, HandOff.SLICES])
def test_a_diamond_held_in_l1_shares_its_joining_core_s_input_channel(shape, device):
    """The diamond held in L1, built with packets, reads its joining core's inputs from another core and a memtile out of order on one channel.

    The core joining the Q projection and the merge reads the norm's
    broadcast, the K projection's output staged on a memtile and its own
    weight: three inputs. The weight holds no call in a core's memory, so
    the other two arrive through memtiles out of order on input channel 0.
    """
    combo = (shape, "diamond", "l1", "min", "same", "recorded")
    _, recording, region, index = combination_toy(device, *combo)
    values = {
        v.name: limit.hi - 1 for v, limit in zip(recording.values, recording.limits)
    }
    analysis = analyze(region, recording, device, values, None)
    least = analysis.min_depth[region.edges[index]]
    profile = Profile()
    profile.add_entry(Entry(with_resolved_depth(region, index, least)))
    _, (fusion,) = composed(recording, profile)
    designs = [OperatorDesign(recording.steps[s].op.resolved()) for s in fusion.steps]
    _, arrays = fused_configuration(
        "diamond", dataclasses.replace(fusion, packets=True), designs
    )
    shared = [
        sum(
            isinstance(h, ObjectFifoHandle)
            and h.handle_type == "cons"
            and h.port == Port.dma(0)
            and h.object_fifo.transport is not None
            and h.object_fifo.transport.out_of_order
            for h in w.fifos
        )
        for array in arrays
        for w in array.workers
    ]
    assert max(shared) == 2


@pytest.mark.parametrize("shape", [HandOff.BROADCAST, HandOff.SLICES])
def test_a_diamond_held_in_l1_fits_as_the_build_shares_its_joining_core_s_inputs(
    shape, device
):
    """The diamond held in L1, no depth chosen: fit counts the norm's broadcast and the K projection's staged lane as the build shares them, and fits it.

    Built alone, each step reads both off the host, the broadcast formed
    for several cores, which shares no channel; the fused build feeds them,
    and its chooser places them on one input channel over packets.
    """
    combo = (shape, "diamond", "l1", "min", "same", "recorded")
    _, recording, region, _ = combination_toy(device, *combo)
    profile = Profile()
    profile.add_entry(Entry(region))
    result = fit(profile, [Timed(recording)], device)
    assert result.ok, result.why
    _, fused = composed(recording, profile, device)
    (fusion,) = [f for f in fused if len(f.steps) > 1]
    designs = [OperatorDesign(recording.steps[s].op.resolved()) for s in fusion.steps]
    _, chosen, refused = placer_and_transport(fusion, designs)
    assert refused is None and chosen.packets, refused


# fit's lock count on a restage held in L1, and how the composed module's
# locks are allocated once placed: BROADCAST skip fits a core tile's 16 (15 on
# its worst core); SPLIT chain does not (21, refused).
_LOCKS = {
    "broadcast_skip": (
        (HandOff.BROADCAST, "skip", "l1", "knee", "same", "recorded"),
        None,
    ),
    "split_chain": (
        (HandOff.SPLIT, "chain", "later_phase", "more", "same", "recorded"),
        "takes 20 locks",
    ),
}


@pytest.mark.parametrize(
    "device", [pytest.param("npu2", id="device_npu2")], indirect=True
)
@pytest.mark.parametrize("toy", sorted(_LOCKS))
def test_fit_s_lock_count_agrees_with_the_allocation(toy, device):
    """Fit refuses a restage held in L1 by its locks exactly where its composed module's locks do not fit once placed.

    A segment a DMA on a core fills or drains holds its lock pair there; one
    only cores touch may hold it on any tile they reach. The count does not
    depend on the edge's depth, so a fixed one stands for the analysis's.
    """
    combo, refused = _LOCKS[toy]
    _, recording, region, index = combination_toy(device, *combo)
    region = with_resolved_depth(region, index, 2)
    model = get_target_model(device.resolve())
    derivation = Derivation(region, recording, device, Timed(recording).values)
    counted = []
    for edge, p, c in derivation.wired:
        try:
            counted.append(_restaged_on_cores(derivation, edge, (p, c), False, model))
        except NotImplementedError:
            continue
    locks = [why for what, why in filter(None, counted) if what == "locks"]
    profile = Profile()
    profile.add_entry(Entry(region))
    _, (fusion,) = composed(recording, profile)
    designs = [OperatorDesign(recording.steps[s].op.resolved()) for s in fusion.steps]
    _, chosen, _ = placer_and_transport(fusion, designs)
    configured, _ = fused_configuration("locks", chosen, designs)
    text = str(
        Program.compose([configured], entry=configured.runtimes[0]).resolve_program()
    )
    allocated = places(ir.Module.parse(text, ir.Context()), ANNEALED)
    if refused is None:
        assert not locks, locks
        assert allocated is None, allocated
    else:
        assert any(refused in why for why in locks), locks
        assert "could not place locks within tile lock capacity" in (allocated or "")


@pytest.mark.parametrize(
    "device", [pytest.param("npu2", id="device_npu2")], indirect=True
)
def test_an_xclbin_build_places_its_fusion_as_fit_chose(device):
    """BROADCAST fan_out l1's fusion, which only the annealing placer places, reaches aiecc as an xclbin placed so.

    aiecc's default placer keeps the placement.

    Fit tries every placer a build does (``compose.PLACERS``); the xclbin's
    module, placed before aiecc, takes the one fit chose.
    """
    combo = (HandOff.BROADCAST, "fan_out", "l1", "min_minus_one", "same", "recorded")
    _, recording, region, index = combination_toy(device, *combo)
    profile = Profile()
    profile.add_entry(Entry(with_resolved_depth(region, index, 2)))
    _, (fusion,) = composed(recording, profile)
    ops = [recording.steps[s].op.resolved() for s in fusion.steps]
    placer, _, refused = placer_and_transport(
        fusion, [OperatorDesign(op) for op in ops]
    )
    assert placer == ANNEALED and refused is None, refused
    design = FusedDesign(fusion, ops)
    module = design.module(
        **{
            f"{v.symbol}_{pos}": 1
            for pos, d in enumerate(design.designs)
            for v in d.op.values
        }
    )
    assert "logical_tile" not in str(module)
    assert places(module, SEQUENTIAL) is None


@pytest.mark.supported_devices("npu2")
def test_a_bounded_fusion_dissolving_its_memory_steps_runs_as_an_xclbin_per_step(
    device,
):
    """LAYOUT through_memory l1 knee, phased and bounded by n, an xclbin per step: bit-identical to the steps apart at its knee.

    Its write to memory and read back are dissolved into their neighbours'
    DMA, each moved by its neighbour's own bound.
    """
    combo = (HandOff.LAYOUT, "through_memory", "l1", "knee", "different", "smaller")
    _, recording, region, index = combination_toy(device, *combo)
    call = Timed(
        recording,
        values={
            v.name: limit.hi - 1 for v, limit in zip(recording.values, recording.limits)
        },
    )
    ceiling = Ceiling.stored(device.name)
    knee = analyze(
        region,
        recording,
        device,
        call.values,
        None if ceiling is None else ceiling.mixed,
    ).knee_depth[region.edges[index]]
    profile, base = Profile(), Profile()
    profile.add_entry(Entry(with_resolved_depth(region, index, knee)))
    for p in (profile, base):
        p.add_schedule(Schedule(version=recording.version, packaging="xclbin"))
    verdict = fit(profile, [call], device)
    assert verdict.ok, verdict.why
    result = check(profile, base, [call], device, Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.parametrize(
    "device", [pytest.param("npu2", id="device_npu2")], indirect=True
)
def test_an_xclbin_fusion_takes_no_dispatch_parameter_for_a_dissolved_step(device):
    """LAYOUT through_memory l1 knee, its cache write and read dissolved into their neighbours' DMA, generates as an xclbin.

    A dissolved step runs no sequence, so no runtime binds a dispatch
    parameter of its per-call bound (its neighbour's own bound moves it):
    the fused design declares none for it.
    """
    combo = (HandOff.LAYOUT, "through_memory", "l1", "knee", "different", "smaller")
    _, recording, region, index = combination_toy(device, *combo)
    least = analyze(region, recording, device).min_depth[region.edges[index]]
    profile = Profile()
    profile.add_entry(Entry(with_resolved_depth(region, index, least)))
    _, (fusion,) = composed(recording, profile)
    ops = [recording.steps[s].op.resolved() for s in fusion.steps]
    at = [fusion.steps.index(j) for j in fusion.dissolved(ops).values()]
    assert at and any(ops[pos].values for pos in at)
    design = FusedDesign(fusion, ops)
    design.compilable().generate_mlir()
    assert not {f"{v.symbol}_{pos}" for pos in at for v in ops[pos].values} & set(
        design.symbols
    )


@pytest.mark.parametrize(
    "device", [pytest.param("npu2", id="device_npu2")], indirect=True
)
def test_a_fused_module_s_text_is_the_same_under_any_hash_seed(device):
    """RATIO fan_out later_phase min, one output restaged in L1 for two readers, composes one module text under two hash seeds.

    The composer declares each restage in its fusion's edge order.
    """
    texts = [
        subprocess.run(
            [sys.executable, "-c", _RATIO_MODULE],
            env={**os.environ, "PYTHONHASHSEED": seed},
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        for seed in ("1", "2")
    ]
    assert "objectfifo.allocate" in texts[0]
    assert texts[0] == texts[1]
