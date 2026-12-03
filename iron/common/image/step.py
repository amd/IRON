# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""A step of a sequence, and where its buffers are in the image's."""

from __future__ import annotations

import hashlib
from collections.abc import Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass
from enum import Enum

from ..declare import Operator


@dataclass(frozen=True)
class BufferRef:
    """Where a step's buffer is.

    ``nbytes`` bytes of the image's buffer ``root`` from byte ``start``, or
    all of it where ``nbytes`` is None.
    """

    root: str
    start: int = 0
    nbytes: int | None = None

    def place(self, layout: Mapping[str, tuple[str, int, int]]) -> tuple[str, int, int]:
        """Return where this is, ``layout`` placing each buffer.

        Its ``(argument kind, byte offset, bytes)``.
        """
        kind, offset, nbytes = layout[self.root]
        return kind, offset + self.start, nbytes if self.nbytes is None else self.nbytes

    def __str__(self) -> str:
        if self.nbytes is None:
            return self.root
        return f"{self.root}[{self.start}:{self.start + self.nbytes}]"


class FusionKind(Enum):
    """How a fusion's steps run as one device configuration.

    ``STREAM`` (consecutive steps, each edge a fifo its lanes meet directly), ``STAGED``
    (as a stream, an edge whose lanes do not meet restaged through memtiles), ``PACK``
    (independent steps co-resident, issued concurrently), ``MERGE`` (consecutive steps
    sharing a configuration, run back to back with no edge), or ``FOLD`` (a consumer's
    kernel run in its producer's cores, applied to the recording before planning).
    """

    STREAM = "stream"
    STAGED = "staged"
    FOLD = "fold"
    PACK = "pack"
    MERGE = "merge"


class EdgeKind(Enum):
    """The path an edge's objects take: a core-to-core ``STREAM``, ``STAGED`` through memtiles, ``DDR``, or the ``CASCADE``."""

    STREAM = "stream"
    STAGED = "staged"
    DDR = "ddr"
    CASCADE = "cascade"


class HandOff(Enum):
    """How a producer's lanes map onto a consumer's, as the dataflow analysis derives it."""

    EQUAL = "equal"
    JOIN = "join"
    SPLIT = "split"
    RATIO = "ratio"
    BROADCAST = "broadcast"
    SLICES = "slices"
    LAYOUT = "layout"


@dataclass(frozen=True)
class Edge:
    """Step ``producer``'s output ``output`` fed on-chip into step ``consumer``'s input ``input``.

    Indices name a region's steps depth-first through its nested regions, so
    an edge may join steps of different nested regions; it sits in the
    innermost region holding both. Several edges may share one
    ``(producer, output)``, fanning out to more than one consumer. An edge
    names only choices: the tokens, lanes, type and initial values it
    carries are the operators' and the recording's, which the dataflow
    analysis derives.

    Attributes:
        producer: The producing step.
        output: The producer's output.
        consumer: The consuming step.
        input: The consumer's input.
        kind: The path the objects take.
        depth: Objects in flight; None for the dataflow analysis's minimum.
    """

    producer: int
    output: str
    consumer: int
    input: str
    kind: EdgeKind = EdgeKind.STREAM
    depth: int | None = None

    @property
    def across_calls(self) -> bool:
        """Whether it carries what its producer writes into its consumer's next call: a self-loop, or a consumer earlier than its producer."""
        return self.consumer <= self.producer


@dataclass(frozen=True)
class Fusion:
    """A set of steps that build and dispatch as one device configuration, with no host transfer between.

    ``kind`` how, ``steps`` its members (increasing, distinct indices into a sequence)
    and ``edges`` each on-chip hand-off among them. A ``phased`` stream or staged
    fusion runs one sequence per phase in its configuration, not one for all
    (``compose.fused_configuration``), so its phases take the shim's channels in
    turn, as a packing's members do.

    An edge between two steps that are not adjacent in ``steps`` is only
    valid where every step between them (by index) is also a member; a
    stream or staged fusion's edges run forward, producer before consumer.
    ``kept`` names each edge's ``(producer, output)`` whose buffer a step
    past the fusion or the host also reads: its drain to host is kept beside
    its on-chip readers (a tee). ``waits`` names each ``(producer, consumer)``
    of members where the consumer reads, in host memory, what the producer
    writes there (a DDR edge): a phased fusion runs the consumer a phase or
    more after the producer; ``filled`` names each such consumer's
    ``(consumer, input, depth)`` where the edge's depth is chosen, its own
    fill from host memory that many objects deep. ``workers`` names each group of members whose
    cores are one, in firing order: each lane's core runs the group's
    members' bodies in turn, the edges among them fifos within its tile.
    ``packets`` True sends its members' host fills as packet flows, sharing
    the shim's sending channels, joins each restage held in L1 out of
    order over packets, sharing the joining core's input channel, and on a
    core with more fifo ends than channels shares one among those
    (``compose.short_channels``); False keeps them circuits; None leaves it
    to the placer: packets only where circuits run the channels short and
    packets place (``compose.placer_and_transport``). ``drains`` above one
    joins each run of that many lanes of a member's output drained only to
    the host in a memtile into one host lane, taking fewer of the shim's
    receiving channels; 1 drains each lane on its own; None leaves it to
    the placer, as ``packets``. ``fills`` above one takes each run of that
    many lanes of a member's input filled only from the host off one host
    lane a memtile splits, taking fewer of the shim's sending channels; None
    or 1 fills each lane on its own.
    ``phases`` names each member's phase, in ``steps``' order, where they are
    chosen rather than derived (``compose.phases``). ``slices`` names each
    ``(consumer, input, at)`` of an edge whose consumer reads part of what its
    producer makes, from the producer's element ``at`` on (``Slicing``).
    ``inflows`` names each ``(source, input, reader, input, depth)`` of two
    members reading one host buffer: the reader's input reads the stream the
    host fills the source's with, so one read of the buffer feeds both, its
    end ``depth`` objects deep (None: a call's objects, as an output's later
    reader's, ``Operand.reader``).
    ``burst`` is the shim DMA burst length, in bytes, every host transfer of
    its members takes; None leaves it to mlir-aie (the longest).
    ``least`` names, in ``edges``' order, each edge's least depth as the
    dataflow analysis derives it, None where it does not model the edge: an
    edge with no chosen depth is read that deep at least, and no deeper
    than the composer's own depths ask, in place of a call's objects
    (``Operand.least_depth``); empty where the fusion was not analysed.
    ``transfer_bytes`` cuts each host transfer of its members into shim DMA
    tasks of that many bytes; None leaves each one task. ``chunks`` cuts each
    into that many tasks of whole objects instead; 1 leaves each one task.
    ``in_flight`` keeps that many tasks in flight on a channel, the rest
    issued in turn once every other transfer is; None leaves the channel's
    queue depth. ``hoisted`` names each ``(step, input)`` of a phased
    fusion's member whose host fill runs in the phase before the member's,
    its lanes pooled a call deep in memtiles (``Operand.pooled``), so that
    phase hides the fill's DDR time (``RuntimePlan.overlap`` "prefetch").
    ``bypassed`` names each of ``edges`` out of a member that passes through
    (a Copy) whose reader reads the member's source through its walk
    (``Operator.moved_through``), the stream between them built as no
    lanes: the member still runs for its other readers, else builds
    nothing (``dissolved``).
    """

    kind: FusionKind
    steps: tuple[int, ...]
    edges: tuple[Edge, ...] = ()
    phased: bool = False
    kept: tuple[tuple[int, str], ...] = ()
    waits: tuple[tuple[int, int], ...] = ()
    workers: tuple[tuple[int, ...], ...] = ()
    packets: bool | None = None
    phases: tuple[int, ...] | None = None
    drains: int | None = None
    fills: int | None = None
    slices: tuple[tuple[int, str, int], ...] = ()
    filled: tuple[tuple[int, str, int], ...] = ()
    inflows: tuple[tuple[int, str, int, str, int | None], ...] = ()
    burst: int | None = None
    least: tuple[int | None, ...] = ()
    transfer_bytes: int | None = None
    bypassed: tuple[Edge, ...] = ()
    chunks: int = 1
    in_flight: int | None = None
    hoisted: tuple[tuple[int, str], ...] = ()

    def __post_init__(self) -> None:
        if len(self.steps) < 2:
            raise ValueError("a fusion needs at least two steps")
        if self.chunks < 1:
            raise ValueError(f"fusion {self.steps}: {self.chunks} chunks")
        if self.hoisted and not self.phased:
            raise ValueError(
                f"fusion {self.steps} hoists fills {self.hoisted}, which only a "
                f"phased fusion's phases can run early"
            )
        if any(s not in self.steps for s, _ in self.hoisted):
            raise ValueError(
                f"fusion {self.steps} hoists fills {self.hoisted} of a step it "
                f"does not hold"
            )
        if self.least and len(self.least) != len(self.edges):
            raise ValueError(
                f"fusion {self.steps}: {len(self.least)} least depths for "
                f"{len(self.edges)} edges"
            )
        if self.phases is not None and (
            not self.phased or len(self.phases) != len(self.steps)
        ):
            raise ValueError(
                f"fusion {self.steps}: chosen phases {self.phases} name a phase "
                f"for each member of a phased fusion"
            )
        if self.phased and self.kind not in (FusionKind.STREAM, FusionKind.STAGED):
            raise ValueError(f"a {self.kind.value} fusion has no phases to run apart")
        if list(self.steps) != sorted(set(self.steps)):
            raise ValueError(
                f"fusion steps {self.steps} must be increasing and distinct"
            )
        if self.kind in (FusionKind.PACK, FusionKind.MERGE) and self.edges:
            raise ValueError(f"a {self.kind.value} fusion takes no edges")
        if any(e not in self.edges for e in self.bypassed):
            raise ValueError(
                f"fusion {self.steps}: bypassed {self.bypassed} are not all its edges"
            )
        members = set(self.steps)
        fed: set[tuple[int, str]] = set()
        for edge in self.edges:
            if edge.producer == edge.consumer:
                raise ValueError(f"{edge} feeds a step from itself")
            if (
                self.kind in (FusionKind.STREAM, FusionKind.STAGED)
                and edge.producer >= edge.consumer
            ):
                raise ValueError(
                    f"a {self.kind.value} fusion's edges run forward; {edge} does not"
                )
            if edge.producer not in members or edge.consumer not in members:
                raise ValueError(f"{edge} names a step outside {self.steps}")
            lo, hi = sorted((edge.producer, edge.consumer))
            if not set(range(lo, hi + 1)) <= members:
                raise ValueError(f"{edge} skips a step between {lo} and {hi} not in it")
            if (edge.consumer, edge.input) in fed:
                raise ValueError(
                    f"step {edge.consumer}'s input {edge.input!r} is fed twice"
                )
            fed.add((edge.consumer, edge.input))
        for source, _, reader, input, _ in self.inflows:
            if source not in members or reader not in members or source >= reader:
                raise ValueError(
                    f"inflow ({source}, {reader}) is no forward pair of {self.steps}"
                )
            if (reader, input) in fed:
                raise ValueError(f"step {reader}'s input {input!r} is fed twice")
            fed.add((reader, input))
        if self.drains is not None and self.drains < 1:
            raise ValueError(
                f"fusion {self.steps} joins drains in runs of {self.drains}; a run "
                f"is a lane or more"
            )
        if self.waits and not self.phased:
            raise ValueError(
                f"fusion {self.steps} waits on host memory, which only a phased "
                f"fusion's later phase can"
            )
        for producer, consumer in self.waits:
            if not (
                producer in members and consumer in members and producer < consumer
            ):
                raise ValueError(
                    f"wait ({producer}, {consumer}) is no forward pair of {self.steps}"
                )
        grouped = [s for group in self.workers for s in group]
        if self.workers and (
            self.kind not in (FusionKind.STREAM, FusionKind.STAGED)
            or len(grouped) != len(set(grouped))
            or not set(grouped) <= members
            or any(len(group) < 2 for group in self.workers)
        ):
            raise ValueError(
                f"fusion {self.steps}: workers {self.workers} are not disjoint "
                f"groups of two or more of its members, in a stream or staged "
                f"fusion"
            )
        made = {(e.producer, e.output) for e in self.edges}
        for producer, output in self.kept:
            if (producer, output) not in made:
                raise ValueError(
                    f"kept ({producer}, {output!r}) is no edge's producer output"
                )

    @property
    def local_edges(self) -> tuple[tuple[int, str, int, str], ...]:
        """Each edge as ``(producer, output, consumer, input)``, its steps by their place in ``steps``."""
        return tuple(
            (
                self.steps.index(e.producer),
                e.output,
                self.steps.index(e.consumer),
                e.input,
            )
            for e in self.edges
        )

    @staticmethod
    def dispatches(
        fusions: Sequence[Fusion], n: int
    ) -> Iterator[tuple[int, Fusion | None]]:
        """Each dispatch of ``n`` steps run with ``fusions``: its first step, and its fusion or None for a step alone."""
        starts = {fusion.steps[0]: fusion for fusion in fusions}
        i = 0
        while i < n:
            fusion = starts.get(i)
            yield i, fusion
            i = i + 1 if fusion is None else fusion.steps[-1] + 1

    def dissolved(self, ops: Sequence[Operator]) -> dict[Edge, int]:
        """Return each edge whose member at one end passes through, dissolved into the other's DMA, and that member (``dissolved``).

        A ``bypassed`` edge's member dissolves where it has no reader left
        (``unread``).

        Args:
            ops: The members' operators, in ``steps``' order.
        """
        found = dissolved(
            self.edges, self.workers, dict(zip(self.steps, ops, strict=True))
        )
        for e in unread(self.bypassed, self.edges, self.kept):
            found[e] = e.producer
        return found

    def read_through(self, ops: Sequence[Operator]) -> dict[Edge, int]:
        """Return each edge whose neighbour's operand moves its member's other buffer through that member's walk, and that member.

        Those ``dissolved`` and those ``bypassed``.

        Args:
            ops: The members' operators, in ``steps``' order.
        """
        return {e: e.producer for e in self.bypassed} | self.dissolved(ops)

    def on_chip(self, ops: Sequence[Operator]) -> set[tuple[int, str]]:
        """Each ``(step, buffer name)`` of its members the host does not see: an edge's ends and an inflow's reader, but a kept output.

        An edge read through a member's walk (``read_through``) is no
        hand-off on chip: its neighbour's buffer moves to and from the host.

        Args:
            ops: The members' operators, in ``steps``' order.
        """
        through = self.read_through(ops)
        return (
            {(e.producer, e.output) for e in self.edges if e not in through}
            - set(self.kept)
            | {(e.consumer, e.input) for e in self.edges if e not in through}
            | {(reader, input) for _, _, reader, input, _ in self.inflows}
        )

    def host_refs(self, steps: Sequence[SequenceStep]) -> tuple[BufferRef, ...]:
        """Its members' buffers in ``steps`` the host sees, in member order (all but ``on_chip``).

        A member dissolved into its neighbour's DMA (``dissolved``) shows the
        host nothing: its neighbour's operand moves its other buffer instead,
        as a ``bypassed`` edge's reader does, its member still running.
        """
        ops = [steps[j].op for j in self.steps]
        gone = set(self.dissolved(ops).values())
        elided = self.on_chip(ops)
        moved: dict[tuple[int, str], BufferRef] = {}
        for e, j in self.read_through(ops).items():
            near, neighbour = (
                (e.input, (e.producer, e.output))
                if j == e.consumer
                else (e.output, (e.consumer, e.input))
            )
            (far,) = [
                ref
                for ref, b in zip(steps[j].buffers, steps[j].op.buffers)
                if b.name != near
            ]
            moved[neighbour] = far
        return tuple(
            moved.get((j, b.name), ref)
            for j in self.steps
            if j not in gone
            for ref, b in zip(steps[j].buffers, steps[j].op.buffers)
            if (j, b.name) not in elided
        )

    def name(self, designs: Sequence[str]) -> str:
        """Return this fusion's device symbol, ``designs`` its members' design names.

        Content-named, so one hits the cache across processes, and distinct from any
        member's own, and a phased one's from its members unphased. Wiring is spelled by
        each member's place in the fusion, not in the sequence, so one recurring down a
        model shares a symbol.
        """
        wiring = ",".join(f"{p}:{o}>{c}:{i}" for p, o, c, i in self.local_edges)
        wiring += "".join(f"+{self.steps.index(p)}:{o}" for p, o in self.kept)
        wiring += "".join(
            f"#{self.steps.index(e.producer)}:{e.output}={e.depth}"
            for e in self.edges
            if e.depth is not None
        )
        wiring += "".join(
            f"~{self.steps.index(p)}>{self.steps.index(c)}" for p, c in self.waits
        )
        wiring += "".join(
            "@" + "+".join(str(self.steps.index(s)) for s in group)
            for group in self.workers
        )
        if self.phases is not None:
            wiring += "%" + ",".join(map(str, self.phases))
        wiring += "".join(
            f"&{self.steps.index(s)}:{a}>{self.steps.index(r)}:{b}"
            + ("" if d is None else f"={d}")
            for s, a, r, b, d in self.inflows
        )
        if self.burst is not None:
            wiring += f"^{self.burst}"
        if self.transfer_bytes is not None:
            wiring += f"/{self.transfer_bytes}"
        if self.chunks != 1:
            wiring += f"*{self.chunks}"
        if self.in_flight is not None:
            wiring += f"${self.in_flight}"
        wiring += "".join(f"?{self.steps.index(s)}:{i}" for s, i in self.hoisted)
        wiring += "".join(f"<{self.steps.index(c)}:{i}={d}" for c, i, d in self.filled)
        wiring += "".join(
            f"!{self.steps.index(e.producer)}:{e.output}>{self.steps.index(e.consumer)}"
            f":{e.input}"
            for e in self.bypassed
        )
        kind = f"{self.kind.value}/phased" if self.phased else self.kind.value
        digest = hashlib.sha256(
            f"{kind}[{'|'.join(designs)}]({wiring})".encode()
        ).hexdigest()[:8]
        return f"fusion{len(designs)}_{digest}"


def dissolved(
    edges: Sequence[Edge],
    workers: Sequence[Sequence[int]],
    ops: Mapping[int, Operator],
) -> dict[Edge, int]:
    """Return each stream edge held in L1 (its two steps in one of ``workers``) whose step at one end passes through, and that step.

    Such a step (``Operator.moved_through``, of its neighbour's operand on
    the edge) builds no core: its neighbour's DMA moves the neighbour's
    operand straight to or from the step's other buffer, element for
    element. Where both ends pass through (a copy into a copy), the one on
    no other edge dissolves, the producer first: its neighbour's walk
    reads or writes past it.

    Args:
        edges: The edges, their steps keys of ``ops``.
        workers: The groups of steps sharing cores.
        ops: Each step's operator.
    """
    found: dict[Edge, int] = {}
    for e in edges:
        if (
            e.kind is not EdgeKind.STREAM
            or e.across_calls
            or not any({e.producer, e.consumer} <= set(group) for group in workers)
        ):
            continue
        ends = {e.producer: e.output, e.consumer: e.input}
        through = [
            s
            for s, other in ((e.producer, e.consumer), (e.consumer, e.producer))
            if ops[s].moved_through(
                next(b for b in ops[other].buffers if b.name == ends[other])
            )
            is not None
        ]
        free = [
            s
            for s in through
            if not any(d != e and s in (d.producer, d.consumer) for d in edges)
        ]
        if through:
            found[e] = (free or through)[0]
    return found


def unread(
    bypassed: Sequence[Edge],
    edges: Sequence[Edge],
    kept: Collection[tuple[int, str]],
) -> list[Edge]:
    """Return each of ``bypassed`` whose producer no reader is left: its output ``kept`` for none, and on no other of ``edges`` but those bypassed out of it.

    Each bypassed edge's reader reads the producer's source through its
    walk (``Fusion.bypassed``), so the producer runs only for a reader that
    reads what it makes.

    Args:
        bypassed: The bypassed edges.
        edges: The on-chip edges, ``bypassed`` among them.
        kept: Each ``(step, output)`` the host keeps (``Fusion.kept``).
    """
    return [
        e
        for e in bypassed
        if (e.producer, e.output) not in kept
        and all(
            e.producer not in (d.producer, d.consumer)
            or (d in bypassed and d.producer == e.producer)
            for d in edges
        )
    ]


@dataclass(frozen=True)
class SequenceStep:
    """One step: an operator, and where each of its declared buffers is."""

    op: Operator
    buffers: tuple[BufferRef, ...]

    def roots(self) -> tuple[list[str], list[str]]:
        """Return the buffer roots this step fills and those it drains, a root once per buffer naming it."""
        reads: list[str] = []
        writes: list[str] = []
        for ref, b in zip(self.buffers, self.op.buffers):
            if b.fills:
                reads.append(ref.root)
            if b.drains:
                writes.append(ref.root)
        return reads, writes

    def conflicts(
        self, other: SequenceStep, apart: Collection[tuple[str, str]] = ()
    ) -> bool:
        """Whether one of the two steps writes bytes the other reads or writes: two parts of one buffer meet only where their runs do.

        Args:
            other: The other step.
            apart: Pairs of this step's and ``other``'s buffer names not
                counted (an edge carries them on chip).
        """
        return any(
            a.root == b.root
            and (x.drains or y.drains)
            and (x.name, y.name) not in apart
            and (
                a.nbytes is None
                or b.nbytes is None
                or a.start < b.start + b.nbytes
                and b.start < a.start + a.nbytes
            )
            for a, x in zip(self.buffers, self.op.buffers)
            for b, y in zip(other.buffers, other.op.buffers)
        )
