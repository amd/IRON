# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""What a tune decides before it searches.

The planner's seed, the transforms whose legality is a fact of the graph and its weights
rather than a timing, checked end to end before the search starts from them; and which
searches the survey says pay.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable, Hashable, Sequence
from typing import Any

from aie.iron.device import Device

from iron.common.declare import Profile
from iron.common.declare.composition import Version
from iron.common.declare.operator import coding_tunables

from .autotune import Shape, Timed, merged, replacing
from .failures import Kind, Ledger
from .fusions import Applied, Compared, NotBitIdentical, compare_graphs
from .measure import CheckTooLong, CpuWaitRefused, NpuLock, Timing
from .packings import MIN_SWITCH_SHARE
from .search import CallTime
from .survey import Survey

# A fold or fusion search runs where what it could remove is this share of a
# version, or this long: an untuned version's share understates it.
ESTIMATE_SHARE = 0.01
ESTIMATE_US = 1000.0


def _coded_member(
    member: tuple[type, dict[str, Any], dict[str, Any] | None],
    coded: Sequence[tuple[type, dict[str, Any], set[str]]],
) -> tuple[type, dict[str, Any], dict[str, Any] | None]:
    """``member``, a fusion step or packing member, with each coding flag its tunables name set where it matches a resolved shape in ``coded``."""
    cls, dims, tunables = member
    if tunables is None:
        return member
    for kind, resolved, names in coded:
        if issubclass(kind, cls) and Profile.matches(dims, resolved):
            tunables = {**tunables, **{n: True for n in names if n in tunables}}
    return cls, dims, tunables


class Coding:
    """The shapes ``profile``'s calls could read coded, and ``profile`` with a set of them coded."""

    def __init__(self, calls: Sequence[Timed], dev, profile: Profile):
        self.base = profile
        self.resolved = [s.op.resolved(dev) for c in calls for s in c.recording.steps]
        self.shapes: dict[Hashable, Shape] = {}
        self.flags: dict[Hashable, set[str]] = {}
        # A fusion or packing entry names the dims a resolved operator holds.
        self.dims: dict[Hashable, dict[str, Any]] = {}
        self.arrays: dict[Hashable, set[Hashable]] = {}
        for call in calls:
            for step in call.recording.steps:
                names = coding_tunables(type(step.op))
                if not names:
                    continue
                shape = Shape(step.op)
                self.shapes.setdefault(shape.key, shape)
                self.flags.setdefault(shape.key, set()).update(names)
                op = step.op.resolved(dev)
                self.dims.setdefault(shape.key, Profile.dims(type(op), vars(op)))
                self.arrays.setdefault(op.array_key(), set()).add(shape.key)

    def profile(self, keys) -> Profile:
        """Return the profile with the shapes ``keys`` name coded, in their entries, fusions and packings, its other choices as they are.

        A composition entry's member keeps its coding flag as given: a build
        reads coding as recorded (``Member.uncoded_tunables``), so the shape
        entries' flags decide it.
        """
        covering, held = replacing(self.base, [self.shapes[k] for k in keys])
        out = merged(
            self.base,
            [
                (
                    self.shapes[k].cls,
                    self.shapes[k].entry(covering[k], frozenset(), self.resolved),
                    {**held[k], **dict.fromkeys(self.flags[k], True)},
                )
                for k in keys
            ],
        )
        given = [(self.shapes[k].cls, self.dims[k], self.flags[k]) for k in keys]
        for f in self.base.fusions():
            out.add_fusion(
                f.kind,
                [_coded_member(s, given) for s in f.steps],
                f.edges,
                f.versions,
                f.phased,
            )
        for packing in self.base.packings():
            out.add_packing(
                [_coded_member(m, given) for m in packing.members], packing.versions
            )
        for entry in self.base.entries():
            out.add_entry(entry)
        for schedule in self.base.schedules():
            out.add_schedule(schedule)
        for variants in self.base.variants():
            out.add_variants(variants)
        for binding in self.base.bindings():
            out.add_binding(binding)
        for layout in self.base.state_layouts():
            out.add_state_layout(layout)
        for substitution in self.base.substitutions():
            out.add_substitution(substitution)
        return out

    def seedable(
        self,
        record: Callable[[Profile], Sequence[Timed]],
        dev,
        log: Callable[[str], None] = print,
    ) -> set[Hashable]:
        """Return the shapes to code: each whose array codes whole.

        A shape is coded only where every array its steps share with other
        shapes (``array_key`` as the base runs them) holds shapes that all
        record coded and whose coded weights all fit their rows' capacity
        (``Recording.code_weights``). Coding part of an array would split it
        into a coded and a plain one, more cores than it fits.
        """
        legal = self.recordable(record, dev, log)
        fits = set(legal)
        for call in record(self.profile(legal)):
            recording = call.recording
            recording.code_weights()
            refused = set(recording.read_plain)
            for step in recording.steps:
                if any(h.ref().root in refused for h in step.slots):
                    fits.discard(Shape(step.op).key)
        for key in legal - fits:
            log(f"coded: {self.shapes[key]} has a weight past its rows' capacity")
        taken = self.whole(fits, log)
        for key in taken:
            log(f"coded: {self.shapes[key]}")
        return taken

    def whole(
        self, keys: set[Hashable], log: Callable[[str], None] = print
    ) -> set[Hashable]:
        """Return ``keys`` less each shape sharing an array (``array_key``) with a shape left out of them: coding part of an array splits it."""
        taken = set(keys)
        mixed = [m for m in self.arrays.values() if m & taken and not m <= taken]
        while mixed:
            for key in mixed[0] & taken:
                log(
                    f"coded: {self.shapes[key]} shares an array with a shape kept plain"
                )
            taken -= mixed[0]
            mixed = [m for m in self.arrays.values() if m & taken and not m <= taken]
        return taken

    def recordable(
        self,
        record: Callable[[Profile], Sequence[Timed]],
        dev,
        log: Callable[[str], None] = print,
    ) -> set[Hashable]:
        """Return the shapes whose calls record and resolve coded, each coded alone."""
        legal = set()
        for key, shape in self.shapes.items():
            try:
                for call in record(self.profile([key])):
                    for step in call.recording.steps:
                        if Shape(step.op).key == key:
                            step.op.resolved(dev)
            except (TypeError, ValueError) as e:
                log(f"coded: {shape} records only plain: {e}")
                continue
            legal.add(key)
        return legal


def coded_seed(
    record: Callable[[Profile], Sequence[Timed]],
    dev,
    profile: Profile,
    log: Callable[[str], None] = print,
) -> Profile:
    """Return ``profile`` with every input a tunable can code coded wherever its array codes whole (``Coding.seedable``)."""
    coding = Coding(record(profile), dev, profile)
    taken = coding.seedable(record, dev, log)
    return coding.profile(taken) if taken else profile


def seeded(
    record: Callable[[Profile], Sequence[Timed]],
    dev: Device,
    start: Profile,
    *,
    timing: Timing = Timing(rounds=3, calls=10),
    lock: NpuLock | None = None,
    log: Callable[[str], None] = print,
    ledger: Ledger | None = None,
) -> Profile:
    """Return the coded seed (``coded_seed``) where it gains end to end, else ``start``.

    Each version the seed builds otherwise than ``start`` is timed against
    ``start``'s at its call's shortest point (a weight read costs alike at
    every point), held bit-identical (``compare_graphs``). A version slower
    beyond its noise (``CallTime.loses``), not bit-identical (recorded in
    ``ledger`` where given), or whose timing the host refuses
    (``CpuWaitRefused``, ``CheckTooLong``), takes ``start``'s coding back:
    the shapes it
    runs read plain again, with every shape sharing an array with one
    (``Coding.whole``), and the rest is timed again, until no changed
    version loses. The seed is kept where one then gains; ``start`` where
    taking the coding back leaves the seed as it was.

    Args:
        record: The calls, recorded under a profile.
        dev: The device.
        start: The profile the tune starts from.
        timing: How each version is timed end to end.
        lock: Held around each timing on the NPU; none taken where None.
        log: Where each version's time and each shape coded is logged.
        ledger: Where a coded version not bit-identical is recorded, with
            the seed; none kept where None.
    """
    coding = Coding(record(start), dev, start)
    taken = coding.seedable(record, dev, log)
    old = {c.recording.version: c for c in record(start)}
    while taken:
        seed = coding.profile(taken)
        times: list[CallTime] = []
        lost: set[Version] = set()
        for call in record(seed):
            version = call.recording.version
            was = Applied.of(old[version], start, dev)
            now = Applied.of(call, seed, dev, required=True)
            if was.fingerprint(dev) == now.fingerprint(dev):
                continue
            first = old[version].shortest()
            known = Compared()
            try:
                compare_graphs(
                    first,
                    was.built(dev),
                    now.built(dev),
                    timing=timing,
                    known=known,
                    lock=lock,
                    log=log,
                )
            except NotBitIdentical as e:
                log(f"coded seed: {call.recording.name} built wrong coded: {e}")
                if ledger is not None:
                    ledger.refused(
                        Kind.MISMATCH, dev.name, str(e), "the coded seed", seed
                    )
                lost.add(version)
                continue
            except (CpuWaitRefused, CheckTooLong) as e:
                log(
                    f"coded seed: {call.recording.name} not confirmed, its timing refused: {e}"
                )
                lost.add(version)
                continue
            found = known.weighted(first)
            assert found is not None, "its one point is timed above"
            base_us = sum(
                weight * known.medians[tuple(sorted(values.items()))][0]
                for weight, values in first.timed_points()
            )
            times.append(CallTime(version, base_us, *found))
            log(f"coded seed: {call.recording.name} {times[-1]}")
        lost |= {t.version for t in times if t.loses}
        if not lost:
            return seed if any(t.gains for t in times) else start
        plain = {
            Shape(step.op).key
            for call in record(seed)
            if call.recording.version in lost
            for step in call.recording.steps
        }
        shrunk = coding.whole(taken - plain, log)
        if shrunk == taken:
            # What loses is none of the coded shapes: the seed cannot gain there.
            return start
        taken = shrunk
    return start


@dataclasses.dataclass(frozen=True)
class Search:
    """One search a tune may run, whether the plan runs it, and why."""

    name: str
    runs: bool
    why: str


def searches(surveys: Sequence[Survey]) -> list[Search]:
    """Return which searches pay for their device time, from each version's survey.

    Packing where a version's switches cost ``MIN_SWITCH_SHARE`` of its steps; folds
    and fusions where what they could remove (the survey's estimate) is
    ``ESTIMATE_SHARE`` of a version, or ``ESTIMATE_US``. Fusions are judged on the
    packed version (``confirm_fusions``), so one that splits what a packing groups
    is dropped there.
    """
    packing = [
        s.name
        for s in surveys
        if s.estimates["packing"].us >= MIN_SWITCH_SHARE * s.steps_us
    ]
    worth = {
        kind: [
            s.name
            for s in surveys
            if s.estimates[kind].us
            >= min(ESTIMATE_US, ESTIMATE_SHARE * (s.steps_us + s.switch_us))
        ]
        for kind in ("folds", "fusions")
    }
    floor = f"{ESTIMATE_SHARE:.0%} or {ESTIMATE_US / 1000:.0f} ms"
    return [
        Search(
            "packing",
            bool(packing),
            f"switches cost at least {MIN_SWITCH_SHARE:.0%} of the steps "
            f"in {packing or 'no version'}",
        ),
        Search(
            "folds",
            bool(worth["folds"]),
            f"removable steps are {floor} of {worth['folds'] or 'no version'}",
        ),
        Search(
            "fusions",
            bool(worth["fusions"]),
            f"what fusions could remove is {floor} of "
            f"{worth['fusions'] or 'no version'}",
        ),
    ]
