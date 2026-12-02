# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""What the transformation tests share.

The marks for a type IRON does not build yet and for one that waits on a
kernel, reaching a region, its runtime plan or a schedule by composing
``candidates``' edits, and a composed module's per-core counts once placed
and split.
"""

import dataclasses
import itertools
import re
from collections import Counter
from collections.abc import Sequence

import pytest
from aie.iron.device import Device

from iron.common.declare import Profile
from iron.common.declare.composition import Hold, Region, RuntimePlan, Schedule
from iron.common.image.compose import run_placement
from iron.common.image.step import EdgeKind
from iron.tune.autotune import Timed
from iron.tune.search import (
    AddEntry,
    DepthEdge,
    HoldEdge,
    PlanRegion,
    ScheduleVersion,
    candidates,
)

unbuilt = pytest.mark.xfail(
    strict=True,
    raises=NotImplementedError,
    reason="not built yet: the composition contract's stubs raise",
)


def _holds_reaching(start: Region, target: Region) -> list[tuple[int, Hold]]:
    """Return a hold for each edge, last first, that takes ``start`` to ``target`` (``Region.held``), skipping an edge whose hold changes nothing.

    Each edge's place is read off its namesake in ``target``: none there a
    ``MEMORY`` hold, a stream whose steps share a worker there ``L1``, a
    staged edge ``MEMTILE`` (or ``LATER_PHASE``, where ``target`` chooses
    phases), a DDR edge ``DDR``, a cascade edge ``CASCADE``. Last first: a ``MEMORY`` hold drops
    its edge, moving those after it down.
    """
    at = {
        (e.producer, e.output, e.consumer, e.input): i
        for i, e in enumerate(target.edges)
    }
    options: list[tuple[Hold | None, ...]] = []
    for edge in start.edges:
        i = at.get((edge.producer, edge.output, edge.consumer, edge.input))
        if i is None:
            options.append((Hold.MEMORY,))
            continue
        kind = target.edges[i].kind
        if kind is EdgeKind.STREAM:
            options.append(
                (Hold.L1,)
                if any({edge.producer, edge.consumer} <= set(g) for g in target.workers)
                else (None,)
            )
        elif kind is EdgeKind.STAGED:
            options.append(
                (Hold.MEMTILE, Hold.LATER_PHASE)
                if target.phases is not None
                else (Hold.MEMTILE,)
            )
        else:
            options.append(
                {EdgeKind.DDR: (Hold.DDR,), EdgeKind.CASCADE: (Hold.CASCADE,)}[kind]
            )
    for choice in itertools.product(*options):
        region, steps = start, []
        for index, place in reversed(list(enumerate(choice))):
            if place is not None and region.held(index, place) != region:
                region = region.held(index, place)
                steps.append((index, place))
        if region == target:
            return steps
    raise NotImplementedError(
        f"candidates proposes no holds taking {start} to {target}"
    )


def reached_by_candidates(
    region: Region, calls: Sequence[Timed], device: Device
) -> Profile:
    """Return the profile composing ``candidates``' edits reaches toward ``region``.

    First the plain region edit of ``region``'s members (no shared workers,
    one phase), every hand-off an edge of the analysis's kind; then one
    edge's hold at a time, then one edge's chosen depth at a time, each an
    edit ``candidates`` yields for the profile as it then stands.
    ``candidates`` raises where it yields no such edit.
    """
    reached = Profile()
    for edit in candidates(calls, reached, device):
        if (
            isinstance(edit, AddEntry)
            and isinstance(edit.entry.root, Region)
            and edit.entry.root.parts == region.parts
            and not edit.entry.root.workers
            and edit.entry.root.phases is None
        ):
            reached = edit.apply(reached)
            break
    (current,) = reached.entries()
    assert isinstance(current.root, Region)
    shallow = region
    for index in range(len(region.edges)):
        shallow = shallow.deepened(index, None)
    for index, place in _holds_reaching(current.root, shallow):
        for edit in candidates(calls, reached, device):
            if (
                isinstance(edit, HoldEdge)
                and edit.entry == current
                and (edit.index, edit.place) == (index, place)
            ):
                reached = edit.apply(reached)
                break
        (current,) = reached.entries()
    for index, edge in enumerate(region.edges):
        if edge.depth is None:
            continue
        for edit in candidates(calls, reached, device):
            if (
                isinstance(edit, DepthEdge)
                and edit.entry == current
                and (edit.index, edit.depth) == (index, edge.depth)
            ):
                reached = edit.apply(reached)
                break
        (current,) = reached.entries()
    return reached


def planned_by_candidates(
    region: Region, calls: Sequence[Timed], device: Device
) -> Profile:
    """Return the profile composing ``candidates``' edits reaches toward ``region``, its runtime plan included.

    The region without its plan as ``reached_by_candidates`` reaches it,
    then each field of the plan off its default, one ``PlanRegion`` edit
    each, as ``candidates`` yields it for the profile as it then stands. The
    default plan named is reached through another wait and back.
    ``candidates`` raises where it yields no such edit.
    """
    reached = reached_by_candidates(
        dataclasses.replace(region, runtime=None), calls, device
    )
    if region.runtime is None:
        return reached
    plan = vars(region.runtime)
    default = vars(RuntimePlan())
    wanted = [(n, v) for n, v in plan.items() if v != default[n]] or [
        ("waits", "per_channel"),
        ("waits", plan["waits"]),
    ]
    for name, value in wanted:
        (current,) = reached.entries()
        reached = next(
            edit
            for edit in candidates(calls, reached, device)
            if isinstance(edit, PlanRegion)
            and edit.entry == current
            and (edit.field, edit.value) == (name, value)
        ).apply(reached)
    return reached


def scheduled_by_candidates(
    schedule: Schedule, calls: Sequence[Timed], device: Device
) -> Profile:
    """Return the profile composing ``candidates``' edits reaches toward ``schedule``, from an empty one.

    Each field of the schedule off its default, in the order ``Schedule``
    declares them, one ``ScheduleVersion`` edit each, as ``candidates``
    yields it for the profile as it then stands. The default schedule named
    is reached through two calls a command and back. ``candidates`` raises
    where it yields no such edit.
    """
    held = vars(schedule)
    default = vars(Schedule(schedule.version))
    wanted = [(n, v) for n, v in held.items() if v != default[n]] or [
        ("calls_per_command", 2),
        ("calls_per_command", held["calls_per_command"]),
    ]
    reached = Profile()
    for name, value in wanted:
        reached = next(
            edit
            for edit in candidates(calls, reached, device)
            if isinstance(edit, ScheduleVersion)
            and (edit.version, edit.field, edit.value)
            == (schedule.version, name, value)
        ).apply(reached)
    return reached


def split_core_counts(module: str, seconds: float = 600) -> list[tuple[int, int]]:
    """Return each core tile's locks and descriptors for its own DMA in ``module`` placed by the annealing placer and split into pools, sorted.

    The split makes a lock pair a pool segment, on the tile of a core's DMA
    using it, else on the pool's where the pool has several segments and two
    cores meet the segment there (one core's alone may go elsewhere); each
    DMA end takes its pool's depth in descriptors a segment it selects. A
    pool one core touches outside a link, and a barrier, are left out, as
    ``compose.core_counts`` leaves them: the allocator may home them on
    another tile.

    Args:
        module: The composed module's text.
        seconds: How long the placement may take.

    Returns:
        Each core tile's ``(locks, descriptors)``, of those with any.
    """
    outcome, split = run_placement(
        module,
        "builtin.module(aie-place-tiles{placer=sa_placer},"
        "aie.device(aie-objectfifo-split))",
        seconds=seconds,
    )
    assert outcome == "fits", split
    pools = {
        name: (tile, int(depth), re.findall(r"segment @(\w+) \{([^}]*)\}", body))
        for name, tile, depth, body in re.findall(
            r"objectfifo\.pool @(\w+)\(%(\w+)\) \{depth = (\d+)[^}]*\}[^{]*\{(.*?)\n    \}",
            split,
            re.S,
        )
    }
    ends = re.findall(
        r"objectfifo\.(core|dma)_endpoint @(\w+)\(%(\w+)\) (?:fills|drains) @(\w+)"
        r"([^\n]*)",
        split,
    )
    locks: Counter[str] = Counter()
    bds: Counter[str] = Counter()
    for name, (tile, depth, segments) in pools.items():
        owners = [s for s, attrs in segments if "locksOf" not in attrs] or [None]
        for owner in owners:
            users = [
                e
                for e in ends
                if e[3] == name
                and (owner is None or "segments" not in e[4] or f"@{owner}" in e[4])
            ]
            dma = {e[2] for e in users if e[0] == "dma" and not e[2].startswith("mem")}
            cores = {e[2] for e in users if e[0] == "core"}
            for at in dma or (
                {tile} if len(segments) > 1 and len(cores) > 1 else set()
            ):
                locks[at] += 2
        for kind, _, at, _, attrs in (e for e in ends if e[3] == name):
            if kind == "dma" and not at.startswith("mem"):
                bds[at] += depth * max(1, attrs.count("@s"))
    return sorted(
        (locks[at], bds[at])
        for at in set(locks) | set(bds)
        if at.startswith("tile_") and (locks[at] or bds[at])
    )
