# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0
"""How a profile names IRON's operations composed onto the array.

One recursive entry, ``Entry``, whose root is a ``Configuration`` (designs
loaded together, run in schedule order) or a ``Region`` (parts run at once,
linked on chip by ``Edge``s). A ``Member`` is one step, named by its
operator class, dims and tunables as a profile entry names it. Beside the
entries, a profile carries per-version ``Schedule``s, per-call
``Variants`` and ``Binding``s, one ``StateLayout`` per persistent buffer,
and ``Substitution``s, steps run as an equivalent graph of other
operators. A composition names choices only; what the operators and the
recording already fix (an edge's tokens, lanes, type and initial values, a
dependence through memory) the dataflow analysis derives. Placement and
transport are the compiler's: a composition names counts and constraints,
never tiles or channels.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
from enum import Enum
from typing import Any, Literal

import numpy as np
from aie.iron import In
from aie.utils.compile.jit.params import Select

from ..image.step import Edge, EdgeKind
from .operator import coding_tunables

Version = tuple[tuple[str, tuple[int, ...], str], ...]


class Versions(frozenset):
    """Graph versions (``Recording.version``), shown sorted.

    A set of strings iterates in ``PYTHONHASHSEED`` order, and an edit is
    known by its repr from one run to the next (``search``'s ``hung``).
    """

    def __repr__(self) -> str:
        return f"frozenset({sorted(self)!r})"


class EdgeWaits(NotImplementedError):
    """What is not built or modelled yet of one edge of a region: holding that edge elsewhere may build it.

    Attributes:
        edge: The edge.
        role: Its consumer's operator class and input: the edges a held
            form moves together (``Region.held_forms``).
    """

    def __init__(self, message: str, edge: Edge, consumer: type) -> None:
        super().__init__(message)
        self.edge = edge
        self.role = (consumer, edge.input)


class Unschedulable(ValueError):
    """The profile asks for what no build of its steps runs.

    A step run again, split or gathered where that breaks a dependence or
    changes what it computes, a call split where its graph does not record
    the part, or one region of steps on two runtime plans.
    """


class Hold(Enum):
    """Where an edge's value waits between its producer and its consumer.

    ``L1``: in the consumer's core, the two steps on one worker; ``MEMTILE``:
    staged through a memtile; ``DDR``: in host memory, a phase wait;
    ``LATER_PHASE``: staged, its consumer and all it feeds a phase later;
    ``CASCADE``: on the cascade from the producer's core to the adjacent
    consumer's, in neither's memory; ``MEMORY``: no edge at all, the value
    left where its producer writes it, a dependence the analysis derives.
    """

    L1 = "l1"
    MEMTILE = "memtile"
    DDR = "ddr"
    LATER_PHASE = "later_phase"
    CASCADE = "cascade"
    MEMORY = "memory"


class Switch(Enum):
    """How a call enters a configuration: a full ``RELOAD``, only the ``CHANGED_CORES``, or ``CONTROL_PACKETS``, streamed once the configuration before has run."""

    RELOAD = "reload"
    CHANGED_CORES = "changed_cores"
    CONTROL_PACKETS = "control_packets"


class Refinement(Enum):
    """How a change relates to the untuned build.

    ``EXACT`` changes are bit-identical; ``NO_WORSE`` changes (a regrouped
    sum, a rounding moved) are admitted only where no input is worse than
    the untuned build's against the operator's reference.
    """

    EXACT = "exact"
    NO_WORSE = "no_worse"


@dataclass(frozen=True)
class Member:
    """One step, named by shape.

    Attributes:
        cls: The operator class.
        dims: The dims the step is constructed with.
        tunables: The tunables it takes here, where they differ from its own.
        runs_on: Where the step runs.
        part: For a step split by fission, ``(dimension, lo, hi)`` of its work.
    """

    cls: type
    dims: dict[str, Any]
    tunables: dict[str, Any] | None = None
    runs_on: Literal["npu", "host"] = "npu"
    part: tuple[str, int, int] | None = None

    def steps(self) -> tuple[Member, ...]:
        """Return this step, the one a tree of steps names it as."""
        return (self,)

    def uncoded_tunables(self) -> dict[str, Any]:
        """Return the tunables it takes here but its coding ones (``In(coded=)``).

        A coding tunable stays at the step's recorded value, as a shape entry
        leaves it (``Profile.moved``) and the build keeps it
        (``fusion_tunables.rebuild``): coding is decided per array before the
        search (``Recording.code_weights``).
        """
        return {
            n: v
            for n, v in (self.tunables or {}).items()
            if n not in coding_tunables(self.cls)
        }

    def wiring(
        self, first: int = 0
    ) -> tuple[tuple[tuple[Edge, int, int], ...], tuple[tuple[Inflow, int], ...]]:
        """Return no edges and no inflows: one step wires nothing."""
        return (), ()


@dataclass(frozen=True)
class RuntimePlan:
    """How a region's transfers run.

    Attributes:
        waits: A full barrier between phases, or awaits per channel.
        overlap: None, the next phase prefetched, or a software-pipelined loop.
        chunks: Phases repeated over this many chunks within one call.
        in_flight: Tasks in flight per channel; None for the channel's queue depth.
        chained: One task with chained buffer descriptors rather than many tasks.
        burst: The DDR burst length; None for mlir-aie's default.
        transfer_bytes: Bytes per transfer; None for the operator's own.
    """

    waits: Literal["barrier", "per_channel"] = "barrier"
    overlap: Literal["none", "prefetch", "pipelined"] = "none"
    chunks: int = 1
    in_flight: int | None = None
    chained: bool = False
    burst: int | None = None
    transfer_bytes: int | None = None


@dataclass(frozen=True)
class Inflow:
    """A buffer from outside a region read once and fed on chip to one of its steps.

    Inflows naming one buffer share that one read, fanned out to each consumer.

    Attributes:
        buffer: The recording's buffer.
        consumer: The consuming step.
        input: The consumer's input.
        kind: The path the objects take.
        depth: Objects in flight; None for the dataflow analysis's minimum.
    """

    buffer: str
    consumer: int
    input: str
    kind: EdgeKind = EdgeKind.STREAM
    depth: int | None = None


@dataclass(frozen=True)
class Region:
    """Parts that run at once, linked on chip.

    Indices name the region's steps depth-first through its nested regions.

    Attributes:
        parts: Steps or nested regions.
        edges: Edges between steps; none for parts that share no data and are
            issued at once.
        inflows: Outside buffers read once and fed on chip.
        workers: Steps composed onto one worker, each tuple in firing order.
        phases: A phase per edge; None for one phase.
        runtime: How the region's transfers run; None for one task group.
    """

    parts: tuple[Member | Region, ...]
    edges: tuple[Edge, ...] = ()
    inflows: tuple[Inflow, ...] = ()
    workers: tuple[tuple[int, ...], ...] = ()
    phases: tuple[int, ...] | None = None
    runtime: RuntimePlan | None = None

    def steps(self) -> tuple[Member, ...]:
        """Return its steps depth-first through nested regions, the order its indices name them in."""
        return tuple(m for part in self.parts for m in part.steps())

    def step_phases(
        self, waits: Iterable[tuple[int, int]] = ()
    ) -> tuple[int, ...] | None:
        """Return each step's phase, its in-edges' chosen one, else the first, lifted past ``waits``; None where its phases are not chosen.

        A step waiting on another runs a phase after it, and each edge keeps
        the gap the region chose, to a fixpoint: the one phase of each step
        the composer builds, and fit, the analysis and the recording's order
        read (``fusion.composed``).

        Args:
            waits: Pairs ``(earlier, later)`` of its steps the region names
                no edge between, the later run after the earlier (it reads in
                host memory what the earlier writes, or a configuration runs
                its part in turn).
        """
        if self.phases is None:
            return None
        chosen = [
            max(
                (p for e, p in zip(self.edges, self.phases) if e.consumer == i),
                default=0,
            )
            for i in range(len(self.steps()))
        ]
        lifted, waits = list(chosen), list(waits)
        while True:
            before = list(lifted)
            for earlier, later in waits:
                lifted[later] = max(lifted[later], lifted[earlier] + 1)
            for e in self.edges:
                gap = chosen[e.consumer] - chosen[e.producer]
                if e.producer != e.consumer and not e.across_calls and gap >= 0:
                    lifted[e.consumer] = max(
                        lifted[e.consumer], lifted[e.producer] + gap
                    )
            if lifted == before:
                return tuple(lifted)

    def step_tunables(self) -> tuple[dict[str, Any], ...]:
        """Return each step's tunables: its member's own, and the form an edge feeding it on chip needs.

        An input whose stream its operator declares under a flag (``obj_shape=
        Select(flag, ...)``, one branch no stream: GEMV's ``feed_b``) is fed
        on chip only in the form that streams it. Without a stream of its own
        an input rides another's from the host, which an input fed on chip
        does not carry. So a stream or staged edge into a step sets each such
        tunable of its inputs so: the fed input's own, and its riders' (a fed
        A streams GEMV's B as a fed B does). So does an inflow into each step
        reading its buffer, the host's fill as its readers on chip. A tunable
        the member names stays as it names it, but a coding tunable, left at
        the step's recorded value (``Member.uncoded_tunables``).
        """
        steps = self.steps()
        tunables = [m.uncoded_tunables() for m in steps]
        fed = [
            e.consumer
            for e in self.edges
            if e.kind in (EdgeKind.STREAM, EdgeKind.STAGED) and not e.across_calls
        ] + [
            i.consumer
            for i in self.inflows
            if i.kind in (EdgeKind.STREAM, EdgeKind.STAGED)
        ]
        for consumer in fed:
            for flag, streams in streamed_flags(steps[consumer].cls).values():
                tunables[consumer].setdefault(flag, streams)
        return tuple(tunables)

    def held_forms(self, role: tuple[type, str] | None = None) -> tuple[Region, ...]:
        """Return the regions one move of holds takes this one to, a whole role's edges held at once.

        A role is one input of one operator class: the edges into it, in
        ``wiring``'s order. A move holds each role's edges at each place; for
        an operator class reading two or more roles on chip, one role's edges
        in ``L1`` and another's on the cascade (a reader on one producer's
        cores taking the rest from its neighbours, as a running sum does),
        the rest as they are; one role in ``L1`` and another in host memory,
        or left in memory; and every edge in host memory, left in memory, or
        a phase later. A form needing two moves (a role broken at one of its
        edges) is not among them. None is this region, and none is repeated.

        Args:
            role: Only moves holding this role's edges (an ``EdgeWaits``'
                role), its class a member's or a subclass, as an entry's
                occurrences match; None for every move.
        """
        wired, _ = self.wiring()
        steps = self.steps()
        roles: dict[tuple[type, str], list[int]] = {}
        for index, (edge, _, consumer) in enumerate(wired):
            roles.setdefault((steps[consumer].cls, edge.input), []).append(index)
        moves = [
            {index: place for index in edges}
            for edges in roles.values()
            for place in Hold
        ]
        for spliced, other in itertools.permutations(roles, 2):
            places = [Hold.DDR, Hold.MEMORY]
            if spliced[0] is other[0]:
                places.append(Hold.CASCADE)
            moves += [
                {
                    **{index: place for index in roles[other]},
                    **{index: Hold.L1 for index in roles[spliced]},
                }
                for place in places
            ]
        moves += [
            {index: place for index in range(len(wired))}
            for place in (Hold.DDR, Hold.MEMORY, Hold.LATER_PHASE)
        ]
        touched = (
            None
            if role is None
            else {
                index
                for (cls, name), edges in roles.items()
                if name == role[1] and issubclass(role[0], cls)
                for index in edges
            }
        )
        forms: list[Region] = []
        for move in moves:
            if touched is not None and not touched & move.keys():
                continue
            form = self
            # Highest first: a MEMORY hold drops its edge, moving those after it.
            for index in sorted(move, reverse=True):
                form = form.held(index, move[index])
            if form != self and form not in forms:
                forms.append(form)
        return tuple(forms)

    def cores(self, alone: Sequence[int]) -> int:
        """Return the cores its steps take, steps sharing a worker counted once, at the most any of them takes.

        Args:
            alone: The cores each of its steps takes built alone, depth-first.
        """
        workers = self.flattened().workers
        shared = {s for worker in workers for s in worker}
        return sum(k for s, k in enumerate(alone) if s not in shared) + sum(
            max(alone[s] for s in worker) for worker in workers
        )

    def shared_reads(
        self, waits: Iterable[tuple[int, int]] = ()
    ) -> tuple[tuple[int, str, Inflow], ...]:
        """Return each inflow but its buffer's first in its phase, read from that first's host fill: ``(first, its input, inflow)``.

        Its steps in recorded order, as a match and ``flattened`` place them.
        A phase's sequence awaits its own fills, so readers in several phases
        read the buffer once a phase: each step's chosen phase, lifted past
        ``waits`` (``step_phases``), else the least its DDR edges and
        ``waits`` leave it.

        Args:
            waits: Pairs ``(earlier, later)`` of its steps, the later reading
                in host memory what the earlier writes (``Fusion.waits``).
        """
        waits = list(waits)
        phase = self.step_phases(waits)
        if phase is None:
            least = [0] * len(self.steps())
            ordered = [*waits]
            ordered += [
                (e.producer, e.consumer)
                for e in self.edges
                if e.kind is EdgeKind.DDR and not e.across_calls
            ]
            # Each pair runs forward: by its later step, each earlier is final.
            for earlier, later in sorted(ordered, key=lambda w: w[1]):
                least[later] = max(least[later], least[earlier] + 1)
            phase = tuple(least)
        readers: dict[tuple[str, int], list[Inflow]] = {}
        for inflow in self.inflows:
            readers.setdefault((inflow.buffer, phase[inflow.consumer]), []).append(
                inflow
            )
        pairs: list[tuple[int, str, Inflow]] = []
        for group in readers.values():
            first, *rest = sorted(group, key=lambda i: i.consumer)
            pairs += [(first.consumer, first.input, i) for i in rest]
        return tuple(pairs)

    def read_deepened(self, index: int, depth: int | None) -> Region:
        """Return this region with inflow ``index`` read ``depth`` objects deep; None, as its reader's later end takes it.

        ``index`` counts inflows in ``wiring``'s order: past its own, a nested
        region's, read so there.
        """
        if index >= len(self.inflows):
            return self._in_part(
                index - len(self.inflows), True, Region.read_deepened, depth
            )
        inflows = tuple(
            replace(i, depth=depth) if k == index else i
            for k, i in enumerate(self.inflows)
        )
        return replace(self, inflows=inflows)

    def deepened(self, index: int, depth: int | None) -> Region:
        """Return this region with edge ``index`` (in ``wiring``'s order, through nested regions) held ``depth`` objects deep; None, the analysis's minimum."""
        if index >= len(self.edges):
            return self._in_part(index - len(self.edges), False, Region.deepened, depth)
        edges = tuple(
            replace(e, depth=depth) if i == index else e
            for i, e in enumerate(self.edges)
        )
        return replace(self, edges=edges)

    def _in_part(self, index: int, inflow: bool, change: Any, *args: Any) -> Region:
        """Return this region with ``change`` made to edge (or ``inflow``) ``index`` of its nested regions, counted in ``wiring``'s order.

        Raises:
            IndexError: Its nested regions have no such edge or inflow.
        """
        parts = list(self.parts)
        for k, part in enumerate(parts):
            if not isinstance(part, Region):
                continue
            count = len(part.wiring()[inflow])
            if index < count:
                parts[k] = change(part, index, *args)
                return replace(self, parts=tuple(parts))
            index -= count
        raise IndexError(
            f"its nested regions have no {'inflow' if inflow else 'edge'} {index}"
        )

    def repeated(self, calls: int) -> Region:
        """Return this region over ``calls`` calls one command runs, as one region.

        Each part once a call, in turn; each edge within a call once a call;
        each edge across calls (``Edge.across_calls``) from each call's
        producer into the next call's consumer, a stream putting the two on
        one worker, so the value stays in that core's memory.

        Raises:
            NotImplementedError: It chooses phases, nests regions or takes
                inflows: repeating those is not built yet.
        """
        if (
            self.phases is not None
            or self.inflows
            or not all(isinstance(p, Member) for p in self.parts)
        ):
            raise NotImplementedError(
                f"{calls} calls of a region with chosen phases, nested regions or "
                f"inflows as one region are not built yet"
            )
        k = len(self.parts)
        edges = tuple(
            replace(
                e,
                producer=e.producer + j * k,
                consumer=e.consumer + (j + e.across_calls) * k,
            )
            for j in range(calls)
            for e in self.edges
            if not e.across_calls or j + 1 < calls
        )
        groups = [
            {s + j * k for s in group} for j in range(calls) for group in self.workers
        ]
        for e in edges:
            if e.kind is EdgeKind.STREAM and e.producer // k != e.consumer // k:
                joined = {e.producer, e.consumer}
                for group in [g for g in groups if g & joined]:
                    joined |= group
                    groups.remove(group)
                groups.append(joined)
        return Region(
            self.parts * calls,
            edges,
            workers=tuple(sorted(tuple(sorted(g)) for g in groups)),
            runtime=self.runtime,
        )

    def held(self, index: int, place: Hold) -> Region:
        """Return this region with edge ``index`` held at ``place``.

        ``L1`` makes the edge a stream and puts its two steps on one worker,
        with any each already shares one with; any other place splits their
        worker into the steps its other ``L1`` edges still join, so a step a
        hand-written worker holds that no ``L1`` edge joins leaves it too.
        ``MEMTILE`` and ``LATER_PHASE`` make it staged, ``DDR`` a DDR edge,
        ``CASCADE`` a cascade edge. ``LATER_PHASE`` runs its consumer a phase after its producer, and every step
        downstream of it later with it: a step's phase is the largest of its
        producers', one more across each edge held a phase later or through
        host memory, whose reader waits on its writer's whole call; a carry
        into the next call is neither. Where phases are chosen, any hold
        takes them again, so an edge held off a later phase or host memory
        stops being a boundary.
        ``MEMORY`` drops the edge (and its phase), so the edges after it move
        down one index. ``index`` counts edges in ``wiring``'s order: past
        its own, a nested region's, held there.
        """
        if index >= len(self.edges):
            return self._in_part(index - len(self.edges), False, Region.held, place)
        edge = self.edges[index]
        if place is Hold.MEMORY:
            edges = self.edges[:index] + self.edges[index + 1 :]
        else:
            kinds = {
                Hold.L1: EdgeKind.STREAM,
                Hold.MEMTILE: EdgeKind.STAGED,
                Hold.DDR: EdgeKind.DDR,
                Hold.LATER_PHASE: EdgeKind.STAGED,
                Hold.CASCADE: EdgeKind.CASCADE,
            }
            edges = tuple(
                replace(e, kind=kinds[place]) if i == index else e
                for i, e in enumerate(self.edges)
            )
        workers = self.workers
        if place is Hold.L1 and edge.producer != edge.consumer:
            joined = {edge.producer, edge.consumer}
            apart = []
            for group in self.workers:
                if joined & set(group):
                    joined |= set(group)
                else:
                    apart.append(group)
            workers = tuple(sorted([*apart, tuple(sorted(joined))]))
        elif place is not Hold.L1:
            # Off L1, a worker keeps the steps its other L1 edges still join.
            regrouped = []
            for group in self.workers:
                if not {edge.producer, edge.consumer} <= set(group):
                    regrouped.append(group)
                    continue
                reach = {s: {s} for s in group}
                for e in edges:
                    if (
                        e.kind is EdgeKind.STREAM
                        and e.producer in reach
                        and e.consumer in reach
                    ):
                        merged = reach[e.producer] | reach[e.consumer]
                        for s in merged:
                            reach[s] = merged
                regrouped += sorted(
                    {tuple(sorted(r)) for r in reach.values() if len(r) > 1}
                )
            workers = tuple(sorted(regrouped))
        if place is Hold.MEMORY:
            return replace(
                self,
                edges=edges,
                workers=workers,
                phases=(
                    None
                    if self.phases is None
                    else self.phases[:index] + self.phases[index + 1 :]
                ),
            )
        phases = self.phases
        if place is Hold.LATER_PHASE or phases is not None:
            old = {e.consumer: p for e, p in zip(self.edges, self.phases or ())}
            # Each other edge whose consumer runs a phase after its producer
            # stays a boundary as phases move; a carry into the next call
            # (``Edge.across_calls``) is read in its consumer's next call, not
            # a phase.
            boundaries = {
                i
                for i, (e, p) in enumerate(zip(self.edges, self.phases or ()))
                if i != index and not e.across_calls and p > old.get(e.producer, 0)
            }
            boundaries |= {
                i
                for i, e in enumerate(edges)
                if e.kind is EdgeKind.DDR and not e.across_calls
            }
            if place is Hold.LATER_PHASE and not edge.across_calls:
                boundaries.add(index)
            step: dict[int, int] = {}
            for i, e in sorted(enumerate(edges), key=lambda ie: ie[1].consumer):
                if not e.across_calls:
                    step[e.consumer] = max(
                        step.get(e.consumer, 0),
                        step.get(e.producer, 0) + (i in boundaries),
                    )
            phases = tuple(step.get(e.consumer, 0) for e in edges)
        return replace(self, edges=edges, workers=workers, phases=phases)

    def wiring(
        self, first: int = 0
    ) -> tuple[tuple[tuple[Edge, int, int], ...], tuple[tuple[Inflow, int], ...]]:
        """Return every edge and inflow under it, each with its steps' indices in the whole tree.

        Args:
            first: The index of its first step in the whole tree.

        Returns:
            Each edge with its producer's and consumer's indices, and each
            inflow with its consumer's.
        """
        edges = tuple((e, first + e.producer, first + e.consumer) for e in self.edges)
        inflows = tuple((i, first + i.consumer) for i in self.inflows)
        at = first
        for part in self.parts:
            part_edges, part_inflows = part.wiring(at)
            edges += part_edges
            inflows += part_inflows
            at += len(part.steps())
        return edges, inflows

    def nested(self) -> tuple[tuple[Region, int], ...]:
        """Return each region under it, itself first, depth-first, with the index of its first step in the whole tree."""
        found = [(self, 0)]
        at = 0
        for part in self.parts:
            if isinstance(part, Region):
                found += [(r, at + first) for r, first in part.nested()]
            at += len(part.steps())
        return tuple(found)

    def flattened(self, at: tuple[int, ...] | None = None) -> Region:
        """Return this region as one of steps: its nested regions' steps, edges, inflows and workers its own.

        Nested regions' parts run at once with their siblings, so the one
        region runs what the tree runs. Each edge keeps the phase its own
        region chooses for it, the first where its region chooses none; the
        one region's runtime plan is the one its regions choose.

        Args:
            at: The recorded step each of its steps is (a match, depth-first);
                the flat region's steps follow it in recorded order. None
                keeps them depth-first.

        Raises:
            Unschedulable: Its regions choose different runtime plans: one region
                of steps runs one.
        """
        steps = self.steps()
        order = sorted(range(len(steps)), key=lambda i: (i if at is None else at[i], i))
        if all(isinstance(p, Member) for p in self.parts) and order == sorted(order):
            return self
        tree = self.nested()
        plans = list(dict.fromkeys(r.runtime for r, _ in tree if r.runtime is not None))
        if len(plans) > 1:
            raise Unschedulable(
                f"its regions choose runtime plans {plans[0]} and {plans[1]}: one "
                f"region of steps runs one plan"
            )
        to = {old: new for new, old in enumerate(order)}
        wired, fed = self.wiring()
        # Wiring lists each region's edges in turn, in the tree's order.
        chosen = [
            p
            for r, _ in tree
            for p in (r.phases if r.phases is not None else (0,) * len(r.edges))
        ]
        edges = sorted(
            (
                (replace(e, producer=to[p], consumer=to[c]), phase)
                for (e, p, c), phase in zip(wired, chosen, strict=True)
            ),
            key=lambda ep: (ep[0].producer, ep[0].consumer, ep[0].output, ep[0].input),
        )
        groups = [
            tuple(sorted(to[first + s] for s in group))
            for r, first in tree
            for group in r.workers
        ]
        return Region(
            tuple(steps[i] for i in order),
            tuple(e for e, _ in edges),
            tuple(replace(i, consumer=to[c]) for i, c in fed),
            workers=tuple(sorted(groups)),
            phases=(
                tuple(p for _, p in edges)
                if any(r.phases is not None for r, _ in tree)
                else None
            ),
            runtime=plans[0] if plans else None,
        )


@dataclass(frozen=True)
class Configuration:
    """Designs loaded together, their parts run in schedule order.

    One of steps alone, run in turn (``by_shape``), names designs: each step
    loads every run of its shape, in any order, as one match, and a step
    whose shape a version does not run loads nothing there (``present``).
    One holding a region, or run at once with others, is built at each run
    of its steps in recorded order.

    Attributes:
        parts: Regions or steps.
        teardown: Tear the configuration down after use; None for the build's default.
        resident: Buffers kept on chip into the next configuration.
        columns: A partial width as a column count; the placer chooses which.
        concurrent: Configurations sharing this id run at once, on disjoint columns.
        switch: How a call enters it; None expands each load into writes.
            An image enters every configuration alike, so one entry's
            switch enters those naming none too (``packaged``).
    """

    parts: tuple[Region | Member, ...]
    teardown: bool | None = None
    resident: tuple[str, ...] = ()
    columns: int | None = None
    concurrent: int | None = None
    switch: Switch | None = None

    @property
    def by_shape(self) -> bool:
        """Whether it names designs: its parts are steps alone, none run at once with another configuration's."""
        return self.concurrent is None and all(
            isinstance(p, Member) for p in self.parts
        )

    def present(self, runs: Sequence[Sequence[int]]) -> Configuration:
        """Return it with only the parts that run: ``runs`` holds each part's steps (``Recording.runs``), none for one that runs nowhere."""
        return replace(
            self, parts=tuple(p for p, r in zip(self.parts, runs, strict=True) if r)
        )

    def steps(self) -> tuple[Member, ...]:
        """Return its steps depth-first through its parts."""
        return tuple(m for part in self.parts for m in part.steps())

    def wiring(
        self, first: int = 0
    ) -> tuple[tuple[tuple[Edge, int, int], ...], tuple[tuple[Inflow, int], ...]]:
        """Return every edge and inflow in its regions, each with its steps' indices in the whole tree.

        Args:
            first: The index of its first step in the whole tree.

        Returns:
            Each edge with its producer's and consumer's indices, and each
            inflow with its consumer's.
        """
        edges: tuple[tuple[Edge, int, int], ...] = ()
        inflows: tuple[tuple[Inflow, int], ...] = ()
        at = first
        for part in self.parts:
            part_edges, part_inflows = part.wiring(at)
            edges += part_edges
            inflows += part_inflows
            at += len(part.steps())
        return edges, inflows


@dataclass(frozen=True)
class Scope:
    """Where an entry applies.

    Attributes:
        versions: The versions' input shapes it is limited to; None for all.
        occurrences: The runs of its shape it is limited to; None for all.
        device_part: The device part it is limited to; None for every part.
        except_versions: The versions it does not apply in, of those
            ``versions`` gives; None for none.
    """

    versions: frozenset[Version] | None = None
    occurrences: tuple[int, ...] | None = None
    device_part: str | None = None
    except_versions: frozenset[Version] | None = None

    def __post_init__(self) -> None:
        for name in ("versions", "except_versions"):
            if vars(self)[name] is not None:
                object.__setattr__(self, name, Versions(vars(self)[name]))

    def applies(self, version: Version | None) -> bool:
        """Return whether it applies in graph version ``version``; None is outside any, where one limited to versions does not."""
        if self.versions is not None and version not in self.versions:
            return False
        return self.except_versions is None or version not in self.except_versions


@dataclass(frozen=True)
class Entry:
    """A profile's composition entry: a tree of configurations, regions and steps, or one step."""

    root: Configuration | Region | Member
    scope: Scope = field(default_factory=Scope)


@dataclass(frozen=True)
class Schedule:
    """How a version's parts and calls are ordered.

    Attributes:
        version: The version it schedules.
        order: A partial order between top-level parts beyond their dependences.
        recompute: The steps run again where each is read, each named by a
            buffer it writes whole, which no substitution, split or gather of
            other steps renames.
        calls_per_command: Calls dispatched in one command.
        calls_overlapped: Calls in flight inside one command.
        commands_in_flight: Commands submitted before the previous completes.
        interleave_with: Versions mixed into the same command.
        size: A derived version to run instead, by name: ``"merged_<k>x"``,
            ``k`` calls merged into one, the one built; ``"half_chunk"``, a
            call run as two, each over half of every input's leading rows.
        packaging: One full ELF, or an xclbin per step; None for the device's default.
    """

    version: Version
    order: tuple[tuple[int, int], ...] = ()
    recompute: tuple[str, ...] = ()
    calls_per_command: int = 1
    calls_overlapped: int = 0
    commands_in_flight: int = 1
    interleave_with: tuple[Version, ...] = ()
    size: str | None = None
    packaging: Literal["full_elf", "xclbin"] | None = None

    @property
    def merged_calls(self) -> int:
        """The calls ``size`` merges into one call (``"merged_<k>x"``, ``k`` past one); 1 where it names no merge."""
        k = (self.size or "").removeprefix("merged_").removesuffix("x")
        if self.size == f"merged_{k}x" and k.isdigit() and int(k) > 1:
            return int(k)
        return 1

    @property
    def split_calls(self) -> int:
        """The calls ``size`` runs one call as (``"half_chunk"``: two); 1 where it names no split."""
        return 2 if self.size == "half_chunk" else 1


@dataclass(frozen=True)
class Variants:
    """A design per range of one or more per-call values.

    Attributes:
        values: The per-call values the ranges are over.
        ranges: Each range, one ``(lo, hi)`` per value, with its entry.
        selected: Chosen by the host per command, or inside the runtime sequence.
        versions: The graph versions it applies in; None for every one.
    """

    values: tuple[str, ...]
    ranges: tuple[tuple[tuple[tuple[int, int], ...], Entry], ...]
    selected: Literal["host", "sequence"] = "host"
    versions: frozenset[Version] | None = None

    def __post_init__(self) -> None:
        if self.versions is not None:
            object.__setattr__(self, "versions", Versions(self.versions))


@dataclass(frozen=True)
class Binding:
    """How a per-call value reaches a design: baked in, read per call, or specialized per range.

    Attributes:
        value: The per-call value.
        how: How it reaches the design.
        versions: The graph versions it applies in; None for every one.
    """

    value: str
    how: Literal["compile", "runtime", "per_range"]
    versions: frozenset[Version] | None = None

    def __post_init__(self) -> None:
        if self.versions is not None:
            object.__setattr__(self, "versions", Versions(self.versions))


@dataclass(frozen=True)
class StateLayout:
    """One layout for a persistent buffer, in every version that writes or reads it.

    Attributes:
        buffer: The persistent buffer.
        order: Its dimensions' order in memory.
        tile: The tile its elements are grouped in, if any.
        versions: The graph versions it applies in, every one of a graph
            that writes or reads the buffer; None for every one.
    """

    buffer: str
    order: tuple[str, ...]
    tile: tuple[int, ...] | None = None
    versions: frozenset[Version] | None = None

    def __post_init__(self) -> None:
        if self.versions is not None:
            object.__setattr__(self, "versions", Versions(self.versions))

    def walk(self, shape: tuple[int, ...]) -> tuple[tuple[int, ...], tuple[int, ...]]:
        """Return how memory walks a buffer of ``shape``: each dimension's size, outermost first, and its stride as recorded.

        A buffer is its ``"position"``s (its leading axis, where it has two
        or more; one position otherwise) of ``"element"``s each (the rest).
        ``order`` puts one of the two outermost; ``tile`` cuts the inner one
        in runs of its one size, each run's elements together and the runs
        outermost: positions then elements in runs of ``t`` elements walk
        ``[e // t][p][e % t]``, and elements then positions in runs of ``t``
        positions (keys transposed a block at a time) ``[p // t][e][p % t]``.

        Raises:
            ValueError: ``order`` is not position and element in some order,
                or ``tile`` is not one size dividing the axis it cuts.
        """
        if sorted(self.order) != ["element", "position"]:
            raise ValueError(
                f"{self.buffer!r} is laid out by {self.order}; a layout orders "
                f"'position' and 'element'"
            )
        positions = shape[0] if len(shape) > 1 else 1
        elements = math.prod(shape) // positions
        size = {"position": positions, "element": elements}
        stride = {"position": elements, "element": 1}
        outer, inner = self.order
        if self.tile is None:
            return (size[outer], size[inner]), (stride[outer], stride[inner])
        if len(self.tile) != 1 or self.tile[0] < 1 or size[inner] % self.tile[0]:
            raise ValueError(
                f"{self.buffer!r}'s tile {self.tile} does not cut its "
                f"{size[inner]} {inner}s in whole runs"
            )
        (t,) = self.tile
        return (
            (size[inner] // t, size[outer], t),
            (t * stride[inner], stride[outer], stride[inner]),
        )

    def kept(self, shape: tuple[int, ...]) -> bool:
        """Return whether it lays a buffer of ``shape`` out as recorded: memory walks its elements in order.

        Raises:
            ValueError: As ``walk``.
        """
        return self.run(shape) == math.prod(shape)

    def run(self, shape: tuple[int, ...]) -> int:
        """Return the elements of each run it keeps in order: consecutive as recorded, and in memory.

        Raises:
            ValueError: As ``walk``.
        """
        sizes, strides = self.walk(shape)
        run = 1
        for size, stride in reversed(list(zip(sizes, strides))):
            if size == 1:
                continue
            if stride != run:
                break
            run *= size
        return run

    def arrangement(self, shape: tuple[int, ...]) -> np.ndarray:
        """Return, for each element of a buffer of ``shape`` in memory, its index as recorded (flat).

        Raises:
            ValueError: As ``walk``.
        """
        sizes, strides = self.walk(shape)
        index = np.zeros((), dtype=np.int64)
        for size, stride in zip(sizes, strides):
            index = index[..., None] + stride * np.arange(size, dtype=np.int64)
        return index.reshape(-1)


@dataclass(frozen=True)
class Substitution:
    """Steps of one shape run as a graph of other operators their operator declares equivalent (``Operator.equivalents``).

    Applied before the entries, which name the steps the graph records.

    Attributes:
        member: The steps replaced: each of its class whose dims it names, by
            shape alone (no tunables).
        by: The graph, by the name its operator declares it under.
        versions: The graph versions it applies in; None for every one.
    """

    member: Member
    by: str
    versions: frozenset[Version] | None = None

    def __post_init__(self) -> None:
        if self.versions is not None:
            object.__setattr__(self, "versions", Versions(self.versions))


def streamed_flags(cls: type) -> dict[str, tuple[str, bool]]:
    """Return each input of ``cls`` whose stream a flag declares, by name: the flag and the value that streams it.

    An input declared ``obj_shape=Select(flag, ...)`` with one branch no
    stream (GEMV's ``B`` under ``feed_b``), its flag a tunable.
    """
    declaration = cls.declaration
    found = {}
    for operand in declaration.operands:
        dims = operand.obj_dims
        if (
            not isinstance(operand, In)
            or dims is None
            or len(dims) != 1
            or not isinstance(dims[0], Select)
        ):
            continue
        shape = dims[0]
        streams = shape.when_true is not None
        if (
            shape.flag.name in declaration.tunables
            and (shape.when_false is None) == streams
        ):
            found[operand.name] = (shape.flag.name, streams)
    return found


def refinement(cls: type, tunable: str) -> Refinement:
    """Return how moving ``cls``'s ``tunable`` off its value relates to the untuned build.

    ``EXACT`` unless the tunable is declared ``tunable(exact=False)``.

    Raises:
        ValueError: ``tunable`` is not one of ``cls``'s tunables.
    """
    declaration = cls.declaration
    if tunable not in declaration.tunables:
        raise ValueError(f"{cls.__name__} has no tunable {tunable!r}")
    return (
        Refinement.EXACT if declaration.params[tunable].exact else Refinement.NO_WORSE
    )
