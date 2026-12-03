# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""How a search spends its time at a model's scale, device-free.

The most an edit can save (``Headroom``): what orders a round's edits and
what passes over one no pricing could tell from its noise. What a search
took over each kind of edit (``Pace``), and what a dry run sizes a round's
time from (``cli.dry_run``). A kind a round stops pricing (``Stalls``). The
least time a call's bytes take at the device's DDR rates (``cli.roofline``).
"""

import dataclasses
import json
from collections import Counter

import numpy as np
from aie.helpers.taplib import TensorAccessPattern
from ml_dtypes import bfloat16

from iron.common.declare import Profile
from iron.common.declare.composition import Configuration, Region
from iron.common.graph.record import Recording
from iron.operators.copy import Copy
from iron.operators.elementwise_mul import ElementwiseMul
from iron.operators.gemv import GEMV
from iron.tests.support.fusable import (
    gemv_silu_mul,
    gemv_silu_mul_recording,
    silu_mul,
    silu_mul_recording,
)
from iron.tests.support.toys_base_operators import Lookup
from iron.tune.autotune import Timed
from iron.tune.cli import dry_run, roofline
from iron.tune.ddr import Ceiling, step_bytes
from iron.tune.measure import Cache, Measurement
from iron.tune.pace import Expected, Pace, Paced
from iron.tune.search import (
    STALL_AFTER,
    AddEntry,
    Balance,
    CallTime,
    Headroom,
    Measured,
    Passed,
    ScheduleVersion,
    SetTunables,
    Stalls,
    Tally,
    Tried,
    _Held,
    candidates,
    kind_of,
    taken_in_order,
)


def _toy(device):
    """Return GEMV -> SiLU -> mul's one call, and its edits ``candidates`` proposes with no profile."""
    recording = gemv_silu_mul_recording(
        "headroom", *(op.resolved(device) for op in gemv_silu_mul(256, 1, 64))
    )
    calls = [Timed(recording)]
    return recording, list(candidates(calls, Profile(), device))


def _headroom(recording) -> Headroom:
    """Return the toy's headroom: GEMV 100 us, SiLU and the multiply 10 us each, a 5 us switch into each."""
    return Headroom((recording,), ((100.0, 10.0, 10.0),), ((5.0, 5.0, 5.0),), {})


def test_an_edit_saves_at_most_the_runs_and_switches_of_the_steps_it_can_change(
    device,
):
    recording, edits = _toy(device)
    headroom = _headroom(recording)
    gemv = next(e for e in edits if isinstance(e, SetTunables) and e.cls is GEMV)
    mul = next(
        e for e in edits if isinstance(e, SetTunables) and e.cls is ElementwiseMul
    )
    pair = next(
        e
        for e in edits
        if isinstance(e, AddEntry)
        and isinstance(e.entry.root, Region)
        and not e.entry.root.workers
        and e.within(recording) == {1, 2}
    )
    # Split by fission, the GEMV is still the step it can change.
    halves = next(
        e
        for e in edits
        if isinstance(e, AddEntry)
        and any(m.part is not None and m.cls is GEMV for m in e.entry.root.steps())
    )
    schedule = next(e for e in edits if isinstance(e, ScheduleVersion))
    assert headroom.saved_us(gemv) == {recording.version: 105.0}
    assert headroom.saved_us(mul) == {recording.version: 15.0}
    # Its runs and switches bound it: kept on chip, its hand-off may run the
    # slower step faster than alone.
    assert headroom.saved_us(pair) == {recording.version: 30.0}
    # In a 150 us call, its runs' 20 us and the 30 us no step runs; the switch
    # bounds (15 us) are not subtracted.
    assert headroom.saved_us(pair, {recording.version: 150.0}) == {
        recording.version: 50.0
    }
    # Ranked, about as long as its slower step stands: 10 us of its 30.
    assert headroom.saved_us(pair, by_kind=True) == {recording.version: 20.0}
    assert headroom.saved_us(pair, {recording.version: 150.0}, by_kind=True) == {
        recording.version: 40.0
    }
    assert headroom.saved_us(halves) == {recording.version: 105.0}
    # A schedule can change any step of its version.
    assert headroom.saved_us(schedule) is None


def test_a_configuration_saves_at_most_its_switches_and_a_fold_its_consumers(
    device,
):
    """Loaded together, the toy's designs save their switches alone; GEMV, SiLU and the multiply fused save all but the GEMV's 100 us run; folded onto the SiLU, the multiply saves its own run and switch."""
    recording, edits = _toy(device)
    headroom = _headroom(recording)
    version = recording.version
    configuration = next(
        e
        for e in edits
        if isinstance(e, AddEntry)
        and isinstance(e.entry.root, Configuration)
        and e.within(recording) == {0, 1, 2}
    )
    assert headroom.saved_us(configuration, by_kind=True) == {version: 15.0}
    # In a 150 us call, the 30 us no step runs, but no run.
    assert headroom.saved_us(configuration, {version: 150.0}, by_kind=True) == {
        version: 30.0
    }
    region = next(
        e
        for e in edits
        if isinstance(e, AddEntry)
        and isinstance(e.entry.root, Region)
        and not e.entry.root.workers
        and all(m.tunables is None for m in e.entry.root.steps())
        and e.within(recording) == {0, 1, 2}
    )
    assert headroom.saved_us(region, by_kind=True) == {version: 35.0}
    fold = next(
        e
        for e in edits
        if isinstance(e, AddEntry)
        and isinstance(e.entry.root, Region)
        and len(e.entry.root.workers) == 1
        and e.within(recording) == {1, 2}
    )
    assert headroom.saved_us(fold, by_kind=True) == {version: 15.0}
    # Its members at another width may run the slowest faster: not bounded.
    widened = next(
        e
        for e in edits
        if isinstance(e, AddEntry)
        and isinstance(e.entry.root, Region)
        and any(m.tunables for m in e.entry.root.steps())
        and e.within(recording) == {0, 1, 2}
    )
    assert headroom.saved_us(widened, by_kind=True) == {version: 135.0}


def test_a_configuration_over_a_region_gaining_as_much_is_taken_after_it(device):
    """The toy's configuration of all three steps and SiLU -> multiply: the region gaining at least as much is taken first, the configuration after every other gainer; the configuration gaining more is taken first, as measured; one over steps no gaining region names keeps its place."""
    recording, edits = _toy(device)
    every = next(
        e
        for e in edits
        if isinstance(e, AddEntry)
        and isinstance(e.entry.root, Configuration)
        and e.within(recording) == {0, 1, 2}
    )
    pair = next(
        e
        for e in edits
        if isinstance(e, AddEntry)
        and isinstance(e.entry.root, Region)
        and not e.entry.root.workers
        and e.within(recording) == {1, 2}
    )
    gemv = next(e for e in edits if isinstance(e, SetTunables) and e.cls is GEMV)
    # The region gaining at least as much as the configuration: it first.
    priced = [(-0.1, gemv), (-0.3, every), (-0.4, pair)]
    assert taken_in_order(priced, [recording]) == [pair, gemv, every]
    # The configuration gaining more (SMALL: -1297 us against the region's
    # -1048 us, which with it kept gained -88 us more): best first.
    priced = [(-0.1, gemv), (-0.5, every), (-0.2, pair)]
    assert taken_in_order(priced, [recording]) == [every, pair, gemv]
    # With no region gaining over its steps, best first as measured.
    assert taken_in_order([(-0.1, gemv), (-0.5, every)], [recording]) == [every, gemv]


def test_a_round_orders_its_edits_by_the_most_each_can_save(device):
    """The most saved first, one shape's settings together; what can change any step last, as proposed."""
    recording, edits = _toy(device)
    headroom = _headroom(recording)
    ordered = headroom.order(edits)
    assert sorted(map(repr, ordered)) == sorted(map(repr, edits))
    saved = [headroom.saved_us(e, by_kind=True) for e in ordered]
    known = [s[recording.version] for s in saved if s is not None]
    # A region at another width first: it may run the GEMV faster too. As
    # recorded, a fusion leaves the GEMV's 100 us run standing, after its setting.
    assert known == sorted(known, reverse=True) and known[0] == 135.0
    first = ordered[0]
    assert isinstance(first, AddEntry) and any(
        m.tunables for m in first.entry.root.steps()
    )
    as_recorded = next(
        k
        for k, e in enumerate(ordered)
        if isinstance(e, AddEntry)
        and isinstance(e.entry.root, Region)
        and all(m.tunables is None for m in e.entry.root.steps())
        and e.within(recording) == {0, 1, 2}
    )
    setting = next(
        k for k, e in enumerate(ordered) if isinstance(e, SetTunables) and e.cls is GEMV
    )
    assert setting < as_recorded
    unknown = [e for e, s in zip(ordered, saved) if s is None]
    assert ordered[len(known) :] == unknown
    assert unknown == [e for e in edits if headroom.saved_us(e) is None]
    gemvs = [
        k for k, e in enumerate(ordered) if isinstance(e, SetTunables) and e.cls is GEMV
    ]
    assert gemvs == list(range(gemvs[0], gemvs[0] + len(gemvs)))


def test_an_edit_saving_less_than_the_noise_floor_in_every_call_is_out_of_reach(
    device,
):
    recording, edits = _toy(device)
    headroom = _headroom(recording)
    mul = next(
        e for e in edits if isinstance(e, SetTunables) and e.cls is ElementwiseMul
    )
    schedule = next(e for e in edits if isinstance(e, ScheduleVersion))
    version = recording.version
    assert headroom.out_of_reach(mul, {version: 16.0}, {version: 135.0})
    assert not headroom.out_of_reach(mul, {version: 15.0}, {version: 135.0})
    # No pricing has told a change from its noise yet: any edit may gain.
    assert not headroom.out_of_reach(mul, {}, {})
    assert not headroom.out_of_reach(schedule, {version: 1e9}, {version: 135.0})


def test_a_fusion_saving_mostly_the_gap_between_its_steps_is_never_passed_over(
    device,
):
    """Two steps of 5 us each and a 1 us switch into each, in a call measured at 212 us: 200 us no step owns.

    Fused, they can save that gap, so the pair is in reach of a 50 us floor
    its steps' own 12 us is under. One step's setting saves no gap and is
    out of reach, and with no call time measured nothing is.
    """
    silu, mul = silu_mul(2048, 1024)
    recording = silu_mul_recording("gap", silu.resolved(device), mul.resolved(device))
    edits = list(candidates([Timed(recording)], Profile(), device))
    headroom = Headroom((recording,), ((5.0, 5.0),), ((1.0, 1.0),), {})
    version = recording.version
    pair = next(
        e
        for e in edits
        if isinstance(e, AddEntry)
        and isinstance(e.entry.root, Region)
        and e.within(recording) == {0, 1}
    )
    setting = next(e for e in edits if isinstance(e, SetTunables))
    assert headroom.saved_us(pair) == {version: 12.0}
    assert headroom.saved_us(pair, {version: 212.0}) == {version: 212.0}
    assert headroom.out_of_reach(pair, {version: 50.0}, {}) is False
    assert not headroom.out_of_reach(pair, {version: 50.0}, {version: 212.0})
    assert headroom.out_of_reach(setting, {version: 50.0}, {version: 212.0})


def test_a_fusion_ranked_below_the_noise_floor_is_still_in_reach_by_its_full_bound(
    device,
):
    """In a 135 us call, SiLU -> multiply ranks at 25 us (its slower step left standing), but kept on chip it may run that step faster: under a 30 us floor it is not passed over, its runs and the 15 us no step runs (35 us) being the bound a pass over reads."""
    recording, edits = _toy(device)
    headroom = _headroom(recording)
    version = recording.version
    pair = next(
        e
        for e in edits
        if isinstance(e, AddEntry)
        and isinstance(e.entry.root, Region)
        and not e.entry.root.workers
        and e.within(recording) == {1, 2}
    )
    called = {version: 135.0}
    assert headroom.saved_us(pair, called, by_kind=True) == {version: 25.0}
    assert not headroom.out_of_reach(pair, {version: 30.0}, called)
    assert headroom.out_of_reach(pair, {version: 36.0}, called)


def test_an_edit_passed_over_out_of_reach_is_priced_once_a_later_round_s_floor_falls(
    device,
):
    """Round 1's floor, a model-scale call's noise, passes over the multiply's setting; round 2's, fallen, prices it; what round 1 priced, never again."""
    recording, edits = _toy(device)
    headroom = _headroom(recording)
    version = recording.version
    ordered = headroom.order(edits)
    mul = next(
        e for e in edits if isinstance(e, SetTunables) and e.cls is ElementwiseMul
    )
    tried = Tried()
    # 40 us of noise: nothing saving under 80 us in the call is told from it.
    tried.priced(Measured(1.0, 0.035, 0.035, (CallTime(version, 35e3, 0.0, 40.0),)))
    first = [tried.passes(e, headroom, Stalls(STALL_AFTER)) for e in ordered]
    assert first[ordered.index(mul)] is Passed.OUT_OF_REACH
    tried.priced(Measured(1.0, 135e-6, 135e-6, (CallTime(version, 135.0, 0.0, 5.0),)))
    second = [tried.passes(e, headroom, Stalls(STALL_AFTER)) for e in ordered]
    assert second[ordered.index(mul)] is None
    assert all(then is Passed.TRIED for now, then in zip(first, second) if now is None)


def _cached(recording, device, root) -> Cache:
    """Return a cost cache under ``root`` holding the toy's steps at 100, 10 and 10 us and a 5 us switch, as a survey would leave it."""
    cache = Cache("toy", "turbo", root=root)
    built, _, _ = Timed(recording).under(Profile(), device)
    for step, us in zip(built.recording.steps, (100.0, 10.0, 10.0)):
        op = step.op.resolved(device)
        for _, values in built.op_points(step.op):
            key = cache.key(
                op, values, built.op_inputs(step.op), device.can_dispatch_full_elf
            )
            cache.put(key, Measurement(us, (us,), "", "toy", "turbo", 1))
    cache.put_switch_cost(Cache.switch_cost_key(device), (5.0, 0.0))
    return cache


def test_a_cached_survey_bounds_an_edit_as_a_timed_one_does(device, tmp_path):
    recording, edits = _toy(device)
    cached = Headroom.cached(
        [Timed(recording)], Profile(), device, _cached(recording, device, tmp_path)
    )
    assert [cached.saved_us(e) for e in edits] == [
        _headroom(recording).saved_us(e) for e in edits
    ]


def test_a_step_no_cache_holds_leaves_an_edit_over_it_unknown(device, tmp_path):
    recording, edits = _toy(device)
    cached = Headroom.cached(
        [Timed(recording)], Profile(), device, Cache("toy", "turbo", root=tmp_path)
    )
    assert all(cached.saved_us(e) is None for e in edits)
    # Its order is candidates' own.
    assert cached.order(edits) == edits


def test_pace_round_trips_and_expects_an_edit_from_the_records_most_like_it(
    tmp_path,
):
    pace = Pace("toy")
    pace.add(Paced("AddEntry/Region", 2, 10.0, 1.0, 6.0, 3.0, "T"), root=tmp_path)
    pace.add(Paced("AddEntry/Region", 2, 20.0, 3.0, 12.0, 0.0, "T"), root=tmp_path)
    pace.add(Paced("AddEntry/Region", 9, 0.5, 0.5, 0.0, 0.0, "T"), root=tmp_path)
    pace.add(Paced("SetTunables", 1, 4.0, 0.5, 0.0, 2.0, "T"), root=tmp_path)
    loaded = Pace.load("toy", root=tmp_path)
    assert loaded.records == pace.records and not loaded.seeded
    # Another graph's calls, so none of its own.
    assert loaded.expected("AddEntry/Region", 2, "U") == Expected(
        15.0, 2.0, 9.0, 1.5, 0.5, "kind and steps"
    )
    assert loaded.expected("AddEntry/Region", 3, "U") == Expected(
        30.5 / 3, 1.5, 6.0, 1.0, 1 / 3, "kind"
    )
    assert loaded.expected("Retile", 1, "U") == Expected(
        8.625, 1.25, 4.5, 1.25, 0.5, "every kind"
    )
    assert Pace("none").expected("SetTunables", 1, "U") is None


def test_pace_expects_an_edit_from_its_own_graph_s_records_first(tmp_path):
    """A record from before graphs were named loads as no graph's."""
    pace = Pace("toy")
    for steps, wall, graph in (
        (2, 10.0, "Small"),
        (2, 30.0, "toy"),
        (4, 50.0, "Small"),
    ):
        pace.add(Paced("AddEntry/Region", steps, wall, 0.0, 0.0, 0.0, graph), tmp_path)
    unnamed = {"format": 1, "kind": "SetTunables", "steps": 1, "wall_s": 4.0}
    with open(tmp_path / "toy.jsonl", "a") as f:
        f.write(json.dumps(unnamed | {"plan_s": 0.0, "build_s": 0.0, "timing_s": 0.0}))
    loaded = Pace.load("toy", root=tmp_path)
    assert loaded.records[-1].graph == ""
    for steps, graph, wall, alike in (
        (2, "Small", 10.0, "graph, kind and steps"),
        (3, "Small", 30.0, "graph and kind"),
        (2, "Llama", 20.0, "kind and steps"),
    ):
        expected = loaded.expected("AddEntry/Region", steps, graph)
        assert expected is not None
        assert (expected.wall_s, expected.alike) == (wall, alike)


def test_pace_reads_formats_1_and_2_and_skips_any_other_counting_them(tmp_path, caplog):
    """A format-1 line (no graph) loads beside a format-2 one; a line of format 3, or of none (no ``plan_s``), is skipped and counted, never a TypeError."""
    seconds = {"wall_s": 4.0, "plan_s": 0.5, "build_s": 0.0, "timing_s": 2.0}
    lines = [
        {"kind": "SetTunables", "steps": 1, "wall_s": 4.0, "timing_s": 2.0},
        {"format": 1, "kind": "SetTunables", "steps": 1, **seconds},
        {"format": 3, "kind": "SetTunables", "steps": 1, "graph": "T", **seconds},
    ]
    (tmp_path / "toy.jsonl").write_text("".join(json.dumps(x) + "\n" for x in lines))
    pace = Pace("toy")
    pace.add(Paced("AddEntry/Region", 2, 10.0, 1.0, 6.0, 3.0, "T"), root=tmp_path)
    with caplog.at_level("WARNING"):
        loaded = Pace.load("toy", root=tmp_path).records
    assert loaded == [Paced("SetTunables", 1, 4.0, 0.5, 0.0, 2.0, ""), *pace.records]
    (message,) = [r.getMessage() for r in caplog.records]
    assert "skipped 2 of 4 lines" in message
    # A last line cut short (the disk full mid-write) is skipped too.
    with open(tmp_path / "toy.jsonl", "a") as f:
        f.write('{"format": 2, "kind": "Set')
    caplog.clear()
    with caplog.at_level("WARNING"):
        assert len(Pace.load("toy", root=tmp_path).records) == 2
    (message,) = [r.getMessage() for r in caplog.records]
    assert "skipped 3 of 5 lines" in message


def test_a_dry_run_sizes_the_first_round_from_its_edits_and_pace(device, tmp_path):
    """The toy's edits by kind at the pace recorded: every region timed, the first composition timed by the first edit."""
    recording, edits = _toy(device)
    pace = Pace(device.name)
    for kind, wall in (("AddEntry/Region", 10.0), ("SetTunables", 2.0)):
        pace.add(Paced(kind, 1, wall, wall / 4, wall / 2, wall / 4, ""), root=tmp_path)
    lines = dry_run(
        [Timed(recording)],
        Profile(),
        device,
        _cached(recording, device, tmp_path),
        pace,
        budget_s=100.0,
    )
    report = "\n".join(lines)
    assert f"{len(edits)} edits in round 1" in lines[0]
    assert "3 of 3 steps' times cached" in lines[0]
    kinds = Counter(kind_of(e) for e in edits)
    n = kinds["SetTunables"]
    assert (
        f"  SetTunables: {n} edits, about 2.0 s each (fitting 0.5 s), {2 * n} s in all"
        in report
    )
    total = sum(
        pace.expected(kind_of(e), len(e.touches), recording.name).wall_s for e in edits
    )
    assert f"round 1: about {total:.0f} s in all" in report
    assert "its first composition timed by about edit 1, at about 10 s" in report
    assert "--budget 100 s: about 60 s searching" in lines[-1]


def test_a_tally_counts_each_kind_at_each_stage_it_reached(device):
    """The toy's edits tallied by kind: every one proposed, a region and a setting carried further, a table line a kind, the most proposed first."""
    _, edits = _toy(device)
    tally = Tally()
    for edit in edits:
        tally.add("proposed", edit)
    region = next(e for e in edits if kind_of(e) == "AddEntry/Region")
    setting = next(e for e in edits if isinstance(e, SetTunables))
    for stage in ("tried", "fit", "priced", "gained", "kept"):
        tally.add(stage, region)
    for stage in ("tried", "fit", "priced"):
        tally.add(stage, setting)
    kinds = Counter(kind_of(e) for e in edits)
    assert {k: c["proposed"] for k, c in tally.counts.items()} == kinds
    header, *rows = tally.table()
    assert header.split() == [
        "kind",
        "proposed",
        "tried",
        "fit",
        "priced",
        "gained",
        "kept",
    ]
    assert [row.split()[0] for row in rows] == sorted(
        kinds, key=lambda k: (-kinds[k], k)
    )
    by_kind = {row.split()[0]: [int(n) for n in row.split()[1:]] for row in rows}
    assert by_kind["AddEntry/Region"] == [kinds["AddEntry/Region"], 1, 1, 1, 1, 1]
    assert by_kind["SetTunables"] == [kinds["SetTunables"], 1, 1, 1, 0, 0]


def test_a_kind_stalls_after_its_priced_edits_in_a_row_gain_nothing(device):
    """Three regions priced in a row, none gaining, stall regions; a shape's settings and configurations go on, and a gain clears a kind."""
    _, edits = _toy(device)
    regions = [e for e in edits if kind_of(e) == "AddEntry/Region"]
    gemv = [e for e in edits if isinstance(e, SetTunables) and e.cls is GEMV]
    stalls = Stalls(3)
    for edit in regions[:2]:
        stalls.priced(edit, gains=False)
    assert not stalls.passes_over(regions[2])
    stalls.priced(regions[2], gains=False)
    assert stalls.passes_over(regions[3]) and stalls.passes_over(regions[4])
    assert not stalls.passes_over(gemv[0])
    assert stalls.stalled == {"AddEntry/Region": 2}
    stalls.priced(regions[0], gains=True)
    assert not stalls.passes_over(regions[3])
    # One shape's settings stall apart from another's.
    for edit in gemv[:3]:
        stalls.priced(edit, gains=False)
    assert stalls.passes_over(gemv[3])
    mul = next(
        e for e in edits if isinstance(e, SetTunables) and e.cls is ElementwiseMul
    )
    assert not stalls.passes_over(mul)
    assert not Stalls(None).passes_over(regions[0])


def test_a_stone_is_never_stalled_since_no_later_round_proposes_it(device):
    """Regions stalled, a region's version-scoped re-pricing and its held forms are still priced.

    Candidates on the same base never propose them again.
    """
    recording, edits = _toy(device)
    calls = [Timed(recording)]
    # Plain regions: a balanced window (``Balance``) is a kind of its own.
    regions = [
        e
        for e in edits
        if isinstance(e, AddEntry)
        and isinstance(e.entry.root, Region)
        and not isinstance(e, Balance)
    ]
    stalls = Stalls(STALL_AFTER)
    for edit in regions[:STALL_AFTER]:
        stalls.priced(edit, gains=False)
    parent = regions[0]
    scoped = dataclasses.replace(
        parent,
        entry=dataclasses.replace(
            parent.entry,
            scope=dataclasses.replace(
                parent.entry.scope, versions=frozenset({recording.version})
            ),
        ),
    )
    stones = [scoped, *_Held(calls, device).forms(parent, Profile())]
    again = {repr(e) for e in candidates(calls, Profile(), device)}
    assert repr(scoped) not in again
    for stone in stones:
        assert not stalls.passes_over(stone, stone=True)
    assert not stalls.stalled
    # As proposed, the same region is passed over, which the next round
    # prices: a round that stalled a kind is not the search's last.
    assert stalls.passes_over(scoped) and stalls.stalled


def test_a_roofline_floors_a_call_at_the_bytes_its_steps_move(device, tmp_path):
    """GEMV 256x256 -> SiLU -> multiply in bf16: each operand's bytes once, a fused intermediate none, a walk or gather what it visits; at the best rates."""
    recording, edits = _toy(device)
    call = Timed(recording)
    row = 256 * 2
    assert step_bytes(call) == [(256 * row + row, row), (row, row), (2 * row, row)]
    pair = next(
        e
        for e in edits
        if isinstance(e, AddEntry)
        and isinstance(e.entry.root, Region)
        and not e.entry.root.workers
        and e.within(recording) == {1, 2}
    )
    built, fused, _ = call.under(pair.apply(Profile()), device)
    assert step_bytes(built, fused) == [
        (256 * row + row, row),
        (row, 0.0),
        (row, row),
    ]
    # A copy of a table's row moves the row, not the table.
    copy = Copy(
        input_buffer_size=64 * 32,
        src=TensorAccessPattern([64, 32], 0, [32], [1]),
        output_buffer_size=32,
        dst=TensorAccessPattern([1, 32], 0, [1, 32], [0, 1]),
    ).resolved(device)
    assert step_bytes(Timed(Recording.of_step(copy))) == [(64.0, 64.0)]
    # A gather reads the rows its ids name, not its table.
    lookup = Lookup(np.zeros((1024, 256), dtype=bfloat16)).record(ids=((8,), np.int32))
    control = lookup.steps[0].slots[1].nbytes
    assert step_bytes(Timed(lookup)) == [(8 * row + control, 8 * row)]
    # 2 bytes a cycle reading (4 streams), 4 reading and writing (2 streams).
    ceiling = Ceiling(1000.0, {2: 2.0}, {}, {1: 1.0, 4: 0.5})
    read, written = 256 * row + 4 * row, 3 * row
    assert ceiling.floor_us(read, written) == read / 2 / 1000
    assert ceiling.floor_us(0, written) == written / 4 / 1000
    cache = _cached(recording, device, tmp_path)
    lines = roofline(
        [call], Profile(), device, ceiling, cache, {recording.version: 200.0}
    )
    assert "reads at most 2.0 GB/s, reads and writes together 4.0 GB/s" in lines[0]
    assert lines[1].endswith(
        "0.133 MB read and 0.002 MB written a call, floor 66.6 us; "
        "200.0 us measured, 3.00x the floor"
    )
    # The GEMV's floor is the largest, and the cache holds its 100 us alone.
    assert lines[2].startswith("    GEMV ")
    assert lines[2].endswith(
        ": 1 step, 0.132 MB read and 0.001 MB written, floor 65.8 us; "
        "100.0 us alone, 1.52x the floor"
    )
