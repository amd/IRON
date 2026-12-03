# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Folding a step into the producer of its one input.

A recording rewrite collapsing the pair into one step, the producer's operator carrying
the ``finish`` (``Operator.fold``). Unlike a stream fusion, which runs the consumer in
cores of its own fed on-chip from the producer's, a fold leaves the consumer no cores:
its kernel runs inside the producer's, on the tile before it leaves L1.
"""

from __future__ import annotations

import dataclasses
import math
from collections import Counter
from collections.abc import Sequence

from aie.helpers.taplib import Affine

from ..declare.composition import Member, Region
from ..declare.operator import Operator, Unresolvable
from ..declare.profile import Profile
from ..image.step import Edge, Fusion, FusionKind
from .record import Recording, Step


def _admits(producer: Operator, consumer: Operator, at: int) -> Operator | None:
    """``producer.fold(consumer, at)``, or None where it refuses, its validation refuses the fused operator, or it does not resolve on the current device."""
    try:
        fused = producer.fold(consumer, at)
    except (Unresolvable, ValueError):
        return None
    if fused is None:
        return None
    try:
        fused.resolved(fused.dev)
    except (Unresolvable, ValueError):
        return None
    return fused


def _bounded_elements(op: Operator, name: str) -> Affine | None:
    """Return the elements of ``op``'s operand ``name`` a call reaches under its bound extent, in the per-call value; None where no bound extent sizes it."""
    operand = next(b for b in op.buffers if b.name == name)
    bound = op.bound_extents
    for member in op.declaration.per_calls:
        axis = operand.extent_axis(member) if member.name in bound else None
        if axis is not None and bound[member.name] is not None:
            return bound[member.name] * math.prod(operand.shape[axis + 1 :])
    return None


def _fold_edges(recording: Recording) -> dict[int, Edge]:
    """Each step's edge into the one step reading its one output, where that step may finish it.

    Step ``i``'s one output feeds only step ``j``'s one matching input, same tile shape
    and dtype, ``j`` after ``i`` in recorded order with no host step between: the next
    step, or a later one the steps between need not separate from it
    (``Recording.gatherable``).
    """
    excluded = recording.held
    readers, writers = recording.users()
    found: dict[int, Edge] = {}
    for i, step in enumerate(recording.steps):
        outs = [
            (buf, ref, h)
            for buf, ref, h in zip(step.op.buffers, step.refs(), step.slots)
            if buf.drains
        ]
        if len(outs) != 1:
            continue
        buf, ref, tile = outs[0]
        reading = readers.get(ref.root)
        if (
            ref.nbytes is not None
            or ref.root in excluded
            or reading is None
            or len(reading) != 1
            or reading[0] <= i
            or writers.get(ref.root) != [i]
        ):
            continue
        (j,) = reading
        nxt = recording.steps[j]
        if recording.crosses_host(i, j):
            continue
        # Handle-level shapes, not the (possibly unresolved) Operand's: a
        # Select()-shaped operand (ProjectionGEMM's B) needs its dtype
        # tunable resolved before its own elements/dtype read.
        matches = [
            (cbuf, cref, ch)
            for cbuf, cref, ch in zip(nxt.op.buffers, nxt.refs(), nxt.slots)
            if cbuf.fills and cref.root == ref.root
        ]
        if len(matches) != 1 or matches[0][1].nbytes is not None:
            continue
        cbuf, _, _ = matches[0]
        if len([b for b in nxt.op.buffers if b.drains]) != 1:
            continue
        others = [
            (b, r, h)
            for b, r, h in zip(nxt.op.buffers, nxt.refs(), nxt.slots)
            if b.fills and b.name != cbuf.name
        ]
        if any(
            r.nbytes is not None or h.elements != tile.elements or h.dtype != tile.dtype
            for _, r, h in others
        ):
            continue
        # Bound alike, or, a unary reader bounding the tile in units of its
        # own, by one count of the tile's elements a call.
        if set(step.op.bound_extents.values()) != set(
            nxt.op.bound_extents.values()
        ) and (
            others
            or _bounded_elements(step.op, buf.name) is None
            or _bounded_elements(step.op, buf.name)
            != _bounded_elements(nxt.op, cbuf.name)
        ):
            continue
        found[i] = Edge(i, buf.name, j, cbuf.name)
    return found


def _chain_from(
    recording: Recording, lo: int, edges: dict[int, Edge]
) -> list[tuple[int, Operator, int]]:
    """Return the admissible chain folding into step ``lo``.

    Each entry the index folded in, the fused operator, and the input its tile entered
    at, stopping at the first hop ``edges`` lacks, ``_admits`` refuses, or that no
    order keeping every dependence runs together with the chain before it
    (``Recording.gatherable``).
    """
    chain: list[tuple[int, Operator, int]] = []
    current = recording.steps[lo].op
    taken = [lo]
    while True:
        edge = edges.get(taken[-1])
        if edge is None or not recording.gatherable([*taken, edge.consumer]):
            break
        nxt = recording.steps[edge.consumer].op
        at = next((i for i, b in enumerate(nxt.inputs) if b.name == edge.input), None)
        if at is None:
            break
        fused = _admits(current, nxt, at)
        if fused is None:
            break
        current = fused
        taken.append(edge.consumer)
        chain.append((edge.consumer, current, at))
    return chain


def fold_chains(
    recording: Recording,
) -> tuple[tuple[tuple[int, ...], tuple[Edge, ...]], ...]:
    """Return every admissible fold chain of two or more steps (``_chain_from``), overlapping ones included: its steps and the edge into each but the first.

    A chain's steps run together in some order keeping every dependence
    (``Recording.gatherable``): consecutive in recorded order, or gathered so by
    the schedule a profile naming the fold orders them in (``Recording.ordered``),
    as Llama's gate projection and its SiLU with the up projection recorded
    between. A maximal chain from ``lo`` of length ``n`` admits every depth from 1
    to ``n``; a step that folds both its producer's output and its reader's input
    starts a chain of its own.
    """
    edges = _fold_edges(recording)
    calls = Counter(id(s.op) for s in recording.steps)
    found = []
    for lo in range(len(recording.steps) - 1):
        if calls[id(recording.steps[lo].op)] != 1:
            continue
        steps = [lo]
        for k, _, _ in _chain_from(recording, lo, edges):
            steps.append(k)
            found.append((tuple(steps), tuple(edges[s] for s in steps[:-1])))
    return tuple(found)


def fold_candidates(recording: Recording) -> tuple[Fusion, ...]:
    """Return every admissible fold of a run of two or more consecutive steps (``fold_chains``' consecutive ones), overlapping ones included."""
    return tuple(
        Fusion(FusionKind.FOLD, steps, edges)
        for steps, edges in fold_chains(recording)
        if steps == tuple(range(steps[0], steps[-1] + 1))
    )


def composed_folds(recording: Recording, profile: Profile) -> tuple[Fusion, ...]:
    """Return the folds ``profile``'s composition entries with shared workers name in ``recording``.

    A region whose one worker holds all its steps in order, its edges a chain
    from each step's output into the next's input, runs as the fold IRON
    admits for those steps (``fold_candidates``), at every match
    (``Recording.occurrences``); the first entry naming a step wins. Any
    other region with shared workers is left to the composer, which joins
    its members' cores (``fusion.composed``).

    Raises:
        Unresolvable: IRON folds the steps, but the fold does not resolve here
            (it does not fit a core, say): the operator's own reason.
    """
    admitted = {(f.steps, f.edges): f for f in fold_candidates(recording)}
    found: list[Fusion] = []
    taken: set[int] = set()
    for entry in profile.entries():
        root = entry.root
        if not isinstance(root, Region) or not root.workers:
            continue
        n = len(root.parts)
        chain = tuple((i, i + 1) for i in range(n - 1))
        if (
            root.workers != (tuple(range(n)),)
            or tuple((e.producer, e.consumer) for e in root.edges) != chain
            or not all(isinstance(part, Member) for part in root.parts)
            or any(m.tunables or m.part is not None for m in root.parts)
            or root.inflows
            or root.phases is not None
            or root.runtime is not None
            or any(e.depth is not None for e in root.edges)
        ):
            continue  # not a fold's shape: the composer joins its cores
        for match in recording.occurrences(entry):
            if taken & set(match):
                continue
            edges = tuple(
                Edge(match[e.producer], e.output, match[e.consumer], e.input)
                for e in root.edges
            )
            fold = admitted.get((match, edges))
            if fold is None:
                current = recording.steps[match[0]].op
                for edge in edges:
                    consumer = recording.steps[edge.consumer].op
                    at = next(
                        k for k, b in enumerate(consumer.inputs) if b.name == edge.input
                    )
                    fused = current.fold(consumer, at)
                    if fused is None:
                        break
                    # Where the fold is IRON's but does not resolve, its reason.
                    fused.resolved(fused.dev)
                    current = fused
                continue  # IRON does not fold them: the composer joins their cores
            found.append(fold)
            taken.update(match)
    return tuple(found)


def apply_folds(recording: Recording, folds: Sequence[Fusion]) -> Recording:
    """Return ``recording`` with each of ``folds`` (``fold_candidates``'s, not overlapping) applied.

    A run's steps collapsed into one at its first's position, its operator
    ``Operator.fold``-ed in at each edge in turn, its slots the running operator's with
    each hop's other input appended, its output the run's last step's.

    Raises:
        ValueError: Two of ``folds`` share a step, one spans a host step, or a hop no
            longer admits (its operator changed since ``fold_candidates`` ran).
    """
    taken: dict[int, Fusion] = {}
    for fusion in folds:
        if fusion.kind is not FusionKind.FOLD:
            raise ValueError(f"apply_folds: {fusion.kind.value} is not a fold")
        if list(fusion.steps) != list(range(fusion.steps[0], fusion.steps[-1] + 1)):
            raise ValueError(f"a fold's steps must be consecutive, not {fusion.steps}")
        for s in fusion.steps:
            if s in taken:
                raise ValueError(f"step {s} is folded twice")
            taken[s] = fusion
        if recording.crosses_host(fusion.steps[0], fusion.steps[-1]):
            raise ValueError(f"{fusion} folds across a host step")
    steps: list[Step | None] = list(recording.steps)
    replaced: dict[int, list[Operator]] = {}
    for fusion in dict.fromkeys(taken.values()):
        lo = fusion.steps[0]
        start = recording.steps[lo]
        current = start.op
        (out_name,) = (b.name for b in current.buffers if b.drains)
        out_idx = next(k for k, b in enumerate(current.buffers) if b.name == out_name)
        slots = list(start.slots)
        inputs = list(start.inputs)
        result = None
        for edge in fusion.edges:
            nxt = recording.steps[edge.consumer]
            at = next(k for k, b in enumerate(nxt.op.inputs) if b.name == edge.input)
            fused = current.fold(nxt.op, at)
            if fused is None:
                raise ValueError(f"{fusion} no longer admits: {current!r} refuses it")
            current = fused
            (result_name,) = (b.name for b in nxt.op.buffers if b.drains)
            result = next(
                h for b, h in zip(nxt.op.buffers, nxt.slots) if b.name == result_name
            )
            extra = [
                h
                for b, h in zip(nxt.op.buffers, nxt.slots)
                if b.fills and b.name != edge.input
            ]
            slots[out_idx] = result
            slots += extra
            inputs += extra
        steps[lo] = Step(current, slots, inputs, [result], gather=start.gather)
        for s in fusion.steps[1:]:
            steps[s] = None
        for s in fusion.steps:
            replaced.setdefault(id(recording.steps[s].op), []).append(current)
    kept = [s for s in steps if s is not None]
    host = [
        dataclasses.replace(h, at=h.at - sum(s is None for s in steps[: h.at]))
        for h in recording.host
    ]
    recorded_order: tuple[int, ...] = ()
    if recording.recorded_order:
        # A folded step keeps its first step's place in recorded order.
        places = [p for p, s in zip(recording.recorded_order, steps) if s is not None]
        rank = {p: k for k, p in enumerate(sorted(places))}
        recorded_order = tuple(rank[p] for p in places)
    folded = dataclasses.replace(
        recording, steps=kept, host=host, recorded_order=recorded_order
    )
    folded.rebind(replaced)
    return folded
