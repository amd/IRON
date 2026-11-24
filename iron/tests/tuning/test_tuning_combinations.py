# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Combinations: an all-pairs cover over the edge axes."""

from __future__ import annotations

import dataclasses
import re

import pytest
from aie.dialects.aie import get_target_model
from aie.iron import Port, Program
from aie.iron.dataflow.objectfifo import ObjectFifoHandle
from aie.passmanager import PassManager

from iron.common.declare import Profile
from iron.common.declare.composition import Entry, Refinement
from iron.common.design import OperatorDesign
from iron.common.graph.fusion import composed
from iron.common.graph.sdf import Derivation, analyze
from iron.common.image.compose import (
    ANNEALED,
    SEQUENTIAL,
    fused_configuration,
    placer_and_transport,
)
from iron.common.image.step import HandOff
from iron.tests.support.tools import DEVICES
from iron.tests.support.toys_edges import (
    all_combinations,
    combination_toy,
    depth_from_bounds,
    with_resolved_depth,
)
from iron.tests.support.tuning import reached_by_candidates, unbuilt
from iron.tune.autotune import Timed
from iron.tune.ddr import Ceiling
from iron.tune.search import _restaged_on_cores, check, fit, search

COMBOS = all_combinations()
AXES = ("shape", "role", "held", "depth", "rate", "size")

# Each device's combos the composer builds bit-identical, or that fit refuses
# below the minimum, or where the analysis finds no depth that runs, there;
# npu1's wait on host 203.
_BUILT_COMBOS = {
    "npu1": {
        (HandOff.RATIO, "fan_out", "later_phase", "min_minus_one", "same", "recorded"),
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
# restage held in L1 on a core past a core tile's locks, its pools a pair a
# segment and its barrier.
_REFUSED_COMBOS = {
    "npu1": dict.fromkeys(_PAST_A_CORE, "input channels"),
    "npu2": {
        **dict.fromkeys(_PAST_A_CORE, "input channels"),
        (HandOff.SPLIT, "skip", "l1", "min", "same", "recorded"): "takes 19 locks",
        (HandOff.BROADCAST, "skip", "l1", "knee", "same", "recorded"): (
            "takes 19 locks"
        ),
        (HandOff.SPLIT, "chain", "later_phase", "more", "same", "recorded"): (
            "takes 23 locks"
        ),
    },
}


# Combos fit refuses at the analysis whatever their depth, on every device,
# and what the refusal names: a tail bounded at 0 that reads none of what its
# producer writes it through a memtile.
_REFUSED_AT_ANALYSIS = dict.fromkeys(
    (
        (HandOff.SPLIT, "diamond", "l1", "min_minus_one", "different", "smaller"),
        (HandOff.RATIO, "skip", "l1", "min", "same", "smaller"),
        (HandOff.JOIN, "fan_in", "ddr", "knee", "same", "smaller"),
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
    ("device", "combo", "refused", "refusal"),
    [
        pytest.param(
            name,
            combo,
            _REFUSED_COMBOS[name].get(combo),
            _REFUSED_AT_ANALYSIS.get(combo),
            id=f"device_{name}-{_combo_id(combo)}",
            marks=(
                ()
                if combo
                in _BUILT_COMBOS[name]
                | _REFUSED_COMBOS[name].keys()
                | _REFUSED_AT_ANALYSIS.keys()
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
    combo, refused, refusal, device
):
    """Each toy, at its depth resolved from the analysis, is bit-identical to the steps run apart; below the minimum it is refused.

    A toy past a core's locks (``refused``, the count it names) is refused
    at every depth, as is one the analysis finds no depth for (an L1 hold
    across a phase, say).
    One fit refuses at the analysis whatever its depth (``refusal``, a phrase
    the refusal names) is refused so before any depth is read.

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
    if refused is not None:
        assert not verdict.ok
        assert verdict.stage == "counts"
        assert refused in (verdict.why or "")
        return
    assert verdict.ok, verdict.why
    base = Profile()
    result = check(profile, base, [call], device, Refinement.EXACT)
    assert result.ok, result.why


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


@pytest.mark.parametrize(
    "device", [pytest.param("npu2", id="device_npu2")], indirect=True
)
def test_a_refused_combination_s_lock_count_is_its_placed_build_s(device):
    """BROADCAST skip l1 knee: fit's count of its worst core's locks is the count its composed module holds there, placed by either placer and split.

    A pair a pool segment and one a runtime-parameter barrier; the count
    does not depend on the edge's depth, so a fixed one stands for the knee.
    """
    combo = (HandOff.BROADCAST, "skip", "l1", "knee", "same", "recorded")
    _, recording, region, index = combination_toy(device, *combo)
    region = with_resolved_depth(region, index, 2)
    model = get_target_model(device.resolve())
    derivation = Derivation(region, recording, device, Timed(recording).values)
    held = region.edges[index]
    ((p, c),) = [(p, c) for e, p, c in derivation.wired if e == held]
    counted = _restaged_on_cores(derivation, held, (p, c), False, model)
    assert counted is not None and counted[0] == "locks"
    profile = Profile()
    profile.add_entry(Entry(region))
    _, (fusion,) = composed(recording, profile)
    designs = [OperatorDesign(recording.steps[s].op.resolved()) for s in fusion.steps]
    _, chosen, _ = placer_and_transport(fusion, designs)
    for placer in (SEQUENTIAL, ANNEALED):
        configured, _ = fused_configuration("locks", chosen, designs)
        module = Program.compose(
            [configured], entry=configured.runtimes[0]
        ).resolve_program()
        PassManager.parse(
            f"builtin.module(aie-place-tiles{{placer={placer}}}, aie.device(aie-objectfifo-split))",
            module.context,
        ).run(module.operation)
        text = str(module)
        locks: dict[str, int] = {}
        for pool, tile, body in re.findall(
            r"aie\.objectfifo\.pool @(\S+)\((%\w+)\)[^{]*\{[^}]*\}[^{]*\{(.*?)\n    \}",
            text,
            re.S,
        ):
            locks[tile] = locks.get(tile, 0) + 2 * body.count("objectfifo.segment")
        for tile in re.findall(r"= aie\.lock\((%\w+)\)", text):
            locks[tile] = locks.get(tile, 0) + 1
        worst = max(
            n
            for tile, n in locks.items()
            if model.is_core_tile(*map(int, re.findall(r"\d+", tile)[-2:]))
        )
        assert f"takes {worst} locks" in counted[1], (placer, worst, counted[1])
