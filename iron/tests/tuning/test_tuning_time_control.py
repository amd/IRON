# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""How a search spends its time at a model's scale, device-free.

The most an edit can save (``Headroom``): what orders a round's edits and
what passes over one no pricing could tell from its noise.
"""

from iron.common.declare import Profile
from iron.common.declare.composition import Region
from iron.operators.elementwise_mul import ElementwiseMul
from iron.operators.gemv import GEMV
from iron.tests.support.fusable import gemv_silu_mul, gemv_silu_mul_recording
from iron.tune.autotune import Timed
from iron.tune.search import (
    AddEntry,
    Headroom,
    ScheduleVersion,
    SetTunables,
    candidates,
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
    assert headroom.saved_us(pair) == {recording.version: 30.0}
    assert headroom.saved_us(halves) == {recording.version: 105.0}
    # A schedule can change any step of its version.
    assert headroom.saved_us(schedule) is None


def test_a_round_orders_its_edits_by_the_most_each_can_save(device):
    """The most saved first, one shape's settings together; what can change any step last, as proposed."""
    recording, edits = _toy(device)
    headroom = _headroom(recording)
    ordered = headroom.order(edits)
    assert sorted(map(repr, ordered)) == sorted(map(repr, edits))
    saved = [headroom.saved_us(e) for e in ordered]
    known = [s[recording.version] for s in saved if s is not None]
    assert known == sorted(known, reverse=True) and known[0] == 135.0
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
    assert headroom.out_of_reach(mul, {version: 16.0})
    assert not headroom.out_of_reach(mul, {version: 15.0})
    # No pricing has told a change from its noise yet: any edit may gain.
    assert not headroom.out_of_reach(mul, {})
    assert not headroom.out_of_reach(schedule, {version: 1e9})
