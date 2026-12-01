# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""A recording's admissible fusions, and which a profile names."""

from __future__ import annotations

import dataclasses
import logging
import math
from collections.abc import Sequence
from typing import Any

import numpy as np
from aie.iron.device import Device
from aie.utils import bfp

from ..declare import Operator, Unresolvable
from ..declare.composition import (
    Configuration,
    EdgeWaits,
    Member,
    Region,
    RuntimePlan,
    Schedule,
    Unschedulable,
)
from ..declare.operand import Slicing, Undescribed
from ..declare.profile import Profile
from ..design import BuiltArray, OperatorDesign
from ..image.compose import hoistable
from ..image.step import Edge, EdgeKind, Fusion, FusionKind, dissolved
from .record import Recording

logger = logging.getLogger(__name__)

# How a producer's output can feed a consumer's input, by the pair's
# OperatorDesign identities and buffer names: layers of one shape, repeated
# down a model, build once.
_built: dict[tuple[str, str, str, str], FusionKind | None] = {}


def admits(
    producer: Operator, output: str, consumer: Operator, input_: str
) -> FusionKind | None:
    """Return how ``producer``'s resolved ``output`` can feed ``consumer``'s resolved ``input_`` on-chip.

    ``STREAM`` where the pair's ``BuiltArray``s build fed directly (``Operand.feed``'s
    checks pass), else ``STAGED`` where they build staged through memtiles; None where
    neither does, or an operand's lanes are undescribed (``Undescribed``). Whether it
    places is left to the widths its members run at fused, which a tuner chooses.

    Raises:
        NotImplementedError: A feed the build does not make yet, naming it.
    """
    try:
        producer_design = OperatorDesign(producer)
        consumer_design = OperatorDesign(consumer)
    except TypeError:  # reference-only: no kernel, so no array to feed
        return None
    key = (producer_design.identity, output, consumer_design.identity, input_)
    if key in _built:
        return _built[key]
    made = {b.name: b for b in producer_design.op.buffers}[output]
    taken = {b.name: b for b in consumer_design.op.buffers}[input_]
    sizes = (
        (math.prod(made.obj_shape), math.prod(taken.obj_shape))
        if made.streamed and taken.streamed
        else (0, 0)
    )
    # Streamed, either end's objects a whole number of the other's: one fifo
    # delivers them (``Operand.delivers``).
    delivers = (
        {output: taken.obj_type}
        if sizes[0] != sizes[1]
        and max(sizes) % min(sizes) == 0
        and np.dtype(made.dtype) == np.dtype(taken.dtype)
        else {}
    )
    found = None
    for kind in (FusionKind.STREAM, FusionKind.STAGED):
        try:
            producer_array = BuiltArray(
                producer_design,
                delivers=delivers if kind is FusionKind.STREAM else None,
            )
            (source,) = (b for b in producer_array.op.buffers if b.name == output)
            BuiltArray(
                consumer_design,
                fed={input_: source},
                staged=kind is FusionKind.STAGED,
            )
        except (Undescribed, ValueError):
            continue
        found = kind
        break
    _built[key] = found
    return found


def _hand_offs(
    recording: Recording, ops: list[Operator]
) -> dict[str, tuple[int, str, dict[int, str]]]:
    """Each buffer root one step's output can hand on-chip to every reader that admits it.

    ``{root: (writer, output, {reader: input})}``; ``ops`` the steps' resolved
    operators, updated in place where a reader's tunable must flip to admit.
    """
    excluded = recording.held
    readers, writers = recording.users()
    found: dict[str, tuple[int, str, dict[int, str]]] = {}
    for i, step in enumerate(recording.steps):
        for buf, ref in zip(step.op.buffers, step.refs()):
            root = ref.root
            if not buf.drains or not buf.streamed or ref.nbytes is not None:
                continue
            if root in excluded or writers.get(root) != [i]:
                continue
            reads = readers.get(root, [])
            if not reads or min(reads) <= i:
                continue
            fed: dict[int, str] = {}
            chosen: dict[int, Operator] = {}
            for j in dict.fromkeys(reads):
                nxt = recording.steps[j]
                inputs = [
                    (cbuf, cref)
                    for cbuf, cref in zip(nxt.op.buffers, nxt.refs())
                    if cbuf.fills and cref.root == root
                ]
                if len(inputs) != 1:
                    break
                ((cbuf, cref),) = inputs
                if cref.nbytes is not None or cbuf.replicate:
                    break
                reader = ops[j]
                if not cbuf.streamed:
                    flipped = []
                    for name in type(reader).declaration.tunables:
                        if not isinstance(vars(reader)[name], bool):
                            continue
                        try:
                            flipped.append(
                                reader._with_tunables(
                                    **{name: not vars(reader)[name]}
                                ).resolved()
                            )
                        except ValueError:  # the flip does not resolve here
                            continue
                    reader = next(
                        (
                            v
                            for v in flipped
                            if next(
                                b for b in v.buffers if b.name == cbuf.name
                            ).streamed
                            and admits(ops[i], buf.name, v, cbuf.name) is not None
                        ),
                        None,
                    )
                    if reader is None:
                        break
                elif admits(ops[i], buf.name, reader, cbuf.name) is None:
                    break
                chosen[j] = reader
                fed[j] = cbuf.name
            else:
                for j, reader in chosen.items():
                    ops[j] = reader
                found[root] = (i, buf.name, fed)
    return found


def _stream_runs(recording: Recording) -> list[Fusion]:
    """Every window of 2 or more consecutive steps, no host step crossing it, that runs as one stream or staged fusion, ordered by first step then length.

    At least one on-chip hand-off, not every member on one: a member no edge touches may
    still be in the window, independent of its neighbours (``_validate_fusions`` holds it
    at build).
    """
    resolved = [step.op.resolved() for step in recording.steps]
    hand_offs = _hand_offs(recording, resolved)
    uses = [step.roots() for step in recording.steps]
    found: list[Fusion] = []
    n = len(recording.steps)
    if not n:
        return found
    # A stream's steps all run at once, each on cores of its own: no window
    # holds more steps than the array has cores.
    dev = resolved[0].dev
    if dev is None:
        raise Unresolvable("a stream window's length needs a bound device")
    cores = dev.cols * len(dev.core_rows)
    for lo in range(n):
        for hi in range(lo + 1, min(lo + cores, n)):
            if recording.crosses_host(lo, hi):
                break
            window = range(lo, hi + 1)
            touched: dict[str, list[int]] = {}
            for s in window:
                for root in dict.fromkeys(uses[s][0] + uses[s][1]):
                    touched.setdefault(root, []).append(s)
            edges: list[Edge] = []
            valid = True
            for root, steps in touched.items():
                if len(steps) < 2 or not any(root in uses[s][1] for s in steps):
                    continue
                if root not in hand_offs:
                    valid = False
                    break
                writer, output, fed = hand_offs[root]
                if set(steps) != {writer, *fed}:
                    valid = False
                    break
                edges.extend(Edge(writer, output, j, fed[j]) for j in sorted(fed))
            # A member the edges never touch rides beside the chain: _validate_fusions
            # holds it independent of every other member at build, the same way a
            # pack's members are, since nothing here records why it is safe.
            if not valid or not edges:
                continue
            edges.sort(key=lambda e: (e.producer, e.consumer))
            ops = resolved[lo : hi + 1]
            staged = any(
                admits(ops[e.producer - lo], e.output, ops[e.consumer - lo], e.input)
                is FusionKind.STAGED
                for e in edges
            )
            kind = FusionKind.STAGED if staged else FusionKind.STREAM
            fusion = Fusion(kind, tuple(window), tuple(edges))
            found.append(fusion)
    return found


class NoCoreHolds(Unschedulable):
    """An edge held in L1 between two steps that compute nothing, whose buffer between them is kept, so neither dissolves."""


def dissolves(
    recording: Recording, match: Sequence[int], region: Region
) -> dict[Edge, int]:
    """Return each of ``region``'s edges, matched at ``match``, whose step at one end dissolves into its neighbour's DMA, and that step (``step.dissolved``).

    Raises:
        NoCoreHolds: Both steps pass through, so no core holds the edge, and
            the buffer between them is read by another step or held by the
            host, so neither dissolves.
        NotImplementedError: What the composer does not build of one: the
            dissolved step on another edge, or its neighbour's operand on
            another; the buffer between them read by any other step or held
            by the host; or the step's other buffer one its neighbour also
            reads or writes.
    """
    ops = {i: recording.steps[s].op for i, s in enumerate(match)}
    found = dissolved(region.edges, region.workers, ops)
    readers, _ = recording.users()
    for e, j in found.items():
        near, (neighbour, name) = (
            (e.input, (e.producer, e.output))
            if j == e.consumer
            else (e.output, (e.consumer, e.input))
        )
        roots = {
            b.name: ref.root
            for b, ref in zip(
                recording.steps[match[j]].op.buffers,
                recording.steps[match[j]].refs(),
            )
        }
        (far,) = [root for b, root in roots.items() if b != near]
        between = roots[near]
        others = {
            ref.root
            for b, ref in zip(
                recording.steps[match[neighbour]].op.buffers,
                recording.steps[match[neighbour]].refs(),
            )
            if b.name != name
        }
        kept = between in recording.held or set(readers.get(between, [])) != {
            match[e.consumer]
        }
        (moved,) = [b for b in ops[j].buffers if b.name == near]
        if kept and ops[neighbour].moved_through(moved) is not None:
            raise NoCoreHolds(
                f"{e}: an edge held in L1 between two steps that compute nothing "
                f"has no core to hold it, and the buffer between them is kept "
                f"(held, or read by another step), so neither dissolves"
            )
        if (
            any(
                d != e
                and (
                    j in (d.producer, d.consumer)
                    or (neighbour, name)
                    in ((d.producer, d.output), (d.consumer, d.input))
                )
                for d in region.edges
            )
            or kept
            or far in others
        ):
            raise NotImplementedError(
                f"{e}: a step dissolved into its neighbour's DMA whose buffers "
                f"another edge, step or the host also reads, or whose other "
                f"buffer its neighbour also moves, is not built yet"
            )
    return found


def keeps(
    recording: Recording, match: Sequence[int], region: Region
) -> list[tuple[int, str]]:
    """Return each ``(member, output)`` of ``region``'s on-chip edges, at ``match``, that the host keeps (``Fusion.kept``, by member).

    One a step outside the region reads, the host holds, or a DDR edge of
    the region reads through host memory. Its members are its whole tree's,
    each edge's ends as ``Region.wiring`` numbers them.
    """
    readers, _ = recording.users()
    wired, _ = region.wiring()
    found: list[tuple[int, str]] = []
    for e, p, _ in wired:
        if e.across_calls or e.kind is EdgeKind.DDR or (p, e.output) in found:
            continue
        step = recording.steps[match[p]]
        (root,) = [
            ref.root
            for ref, b in zip(step.refs(), step.op.buffers)
            if b.name == e.output
        ]
        if (
            set(readers.get(root, [])) - set(match)
            or root in recording.held
            or any(
                d.kind is EdgeKind.DDR
                and not d.across_calls
                and (q, d.output) == (p, e.output)
                for d, q, _ in wired
            )
        ):
            found.append((p, e.output))
    return found


def bypasses(recording: Recording, match: Sequence[int], region: Region) -> list[Edge]:
    """Return each of ``region``'s stream edges, at ``match``, whose reader reads its producer's source through its walk (``Fusion.bypassed``).

    The stream is built as no lanes.

    A stream out of a step that passes through (``Operator.moved_through``,
    a Copy) to a reader on cores apart, reading the whole of its output on
    lanes of its own, which the composer builds as no lanes of the two
    (``admits``): the reader's fill reads what the producer reads, as its
    walk moves it, at its per-call offset. The producer still runs where
    another step or the host reads its output; else it builds nothing
    (``Fusion.dissolved``, ``step.unread``). The region's step tunables
    resolve each end, with the device bound.

    Raises:
        NotImplementedError: A step between the two writes the producer's
            source, so the reader would read other values than it copied;
            or a step of the region writes it, whose lifetime on chip the
            read is not shown to fall within.
    """
    given = region.step_tunables()
    steps = region.steps()
    _, writers = recording.users()
    within = set(match)
    found = []
    for e in region.edges:
        if (
            e.kind is not EdgeKind.STREAM
            or e.across_calls
            or any({e.producer, e.consumer} <= set(group) for group in region.workers)
        ):
            continue
        made, taken = (
            {
                b.name: (ref.start, ref.nbytes)
                for ref, b in zip(step.refs(), step.op.buffers)
            }[name]
            for step, name in (
                (recording.steps[match[e.producer]], e.output),
                (recording.steps[match[e.consumer]], e.input),
            )
        )
        if made != taken:
            continue
        copy, reader = (
            recording.steps[match[i]].op._with_tunables(**given[i]).resolved()
            for i in (e.producer, e.consumer)
        )
        (read,) = [b for b in reader.buffers if b.name == e.input]
        # An operand riding another's lanes has no fill of its own to land.
        if (
            not read.streamed
            or copy.moved_through(read) is None
            or admits(copy, e.output, reader, e.input) is FusionKind.STREAM
        ):
            continue
        (source,) = [
            ref.root
            for ref, b in zip(recording.steps[match[e.producer]].refs(), copy.buffers)
            if b.name != e.output
        ]
        first, last = match[e.producer], match[e.consumer]
        if any(first < w < last for w in writers.get(source, [])):
            raise NotImplementedError(
                f"{e}: {steps[e.consumer].cls.__name__} reading {source} through "
                f"{steps[e.producer].cls.__name__}'s walk, which a step between "
                f"them writes, is not built yet: it would read other values than "
                f"were copied"
            )
        if within & set(writers.get(source, [])):
            raise NotImplementedError(
                f"{e}: {steps[e.consumer].cls.__name__} reading {source} through "
                f"{steps[e.producer].cls.__name__}'s walk, a step of the region "
                f"writing it, is not built yet: the read is not shown to fall "
                f"within its lifetime on chip"
            )
        found.append(e)
    return found


def _pack_runs(recording: Recording) -> list[Fusion]:
    """Every maximal run of consecutive, pairwise independent steps.

    ``Recording.dependences``, no host step crossing it, and all of their contiguous
    sub-runs of 2+, overlapping ones included.
    """
    conflicts = recording.dependences()
    n = len(recording.steps)
    found: list[Fusion] = []
    start = 0
    while start < n:
        end = start
        while (
            end + 1 < n
            and not any((i, end + 1) in conflicts for i in range(start, end + 1))
            and not recording.crosses_host(start, end + 1)
        ):
            end += 1
        if end > start:
            for lo in range(start, end + 1):
                for hi in range(lo + 1, end + 1):
                    found.append(Fusion(FusionKind.PACK, tuple(range(lo, hi + 1))))
            start = end + 1
        else:
            start += 1
    return found


def candidates(
    recording: Recording,
    kinds: Sequence[FusionKind] = (FusionKind.STREAM, FusionKind.STAGED),
) -> tuple[Fusion, ...]:
    """Return every admissible fusion of ``kinds`` (default the on-chip edge kinds, stream and staged).

    Stream and staged runs (``_stream_runs``) and pack runs (``_pack_runs``), ordered by
    first step then length. The tuner prices each and ``fusions`` picks among them. A
    merge is not one: it is what a packing runs as on an xclbin (``packing.merges``).
    """
    found: list[Fusion] = []
    if FusionKind.STREAM in kinds or FusionKind.STAGED in kinds:
        found.extend(f for f in _stream_runs(recording) if f.kind in kinds)
    if FusionKind.PACK in kinds:
        found.extend(_pack_runs(recording))
    return tuple(found)


_EVERY_KIND = (
    FusionKind.STREAM,
    FusionKind.STAGED,
    FusionKind.PACK,
)


def named(
    recording: Recording, profile: Profile, ordered: Sequence[Fusion]
) -> tuple[Fusion, ...]:
    """Return the fusions of ``ordered`` that ``profile`` names (``Profile.fused``) in ``recording.version``, a step in at most one.

    The first of ``ordered`` wins; a stream or staged candidate is matched as it is or, failing
    that, phased (``Fusion.phased``), so a profile naming the phased form of an admissible
    window is honoured without ``candidates`` itself doubling every stream and staged run (which
    would otherwise reach IRON's own fusion search, ``tune.fusions.fusion_groups``, whose
    ``FusionGroup`` key does not carry ``phased`` and would double-count one occurrence).
    """
    found: list[Fusion] = []
    taken: set[int] = set()
    version = recording.version
    for fusion in ordered:
        if taken & set(fusion.steps):
            continue
        steps = [recording.steps[i].op.resolved() for i in fusion.steps]
        forms = (
            (fusion, dataclasses.replace(fusion, phased=True))
            if (fusion.kind in (FusionKind.STREAM, FusionKind.STAGED))
            else (fusion,)
        )
        form = next(
            (
                f
                for f in forms
                if profile.fused(f.kind, steps, f.local_edges, version, f.phased)
            ),
            None,
        )
        if form is None:
            continue
        found.append(form)
        taken.update(form.steps)
    return tuple(found)


def fusions(recording: Recording, profile: Profile) -> tuple[Fusion, ...]:
    """Return ``candidates(recording, kinds)`` of every kind that ``profile`` names, a step in at most one fusion (``named``).

    First in step order wins: the earliest first step, at a tie a stream or staged run
    before a pack, then the shorter.
    """
    return named(
        recording,
        profile,
        sorted(candidates(recording, _EVERY_KIND), key=lambda f: f.steps[0]),
    )


def narrowed(
    configuration: Configuration,
    match: Sequence[int],
    recording: Recording,
    runs: Sequence[Sequence[int]] | None = None,
) -> Configuration:
    """Return ``configuration`` with each step at ``match`` wider than its ``columns`` narrowed to fit, as a packing member's tunables narrow it to co-reside.

    Each step reading a buffer it keeps on chip is at the settings that
    keep it (``Operator.resident_settings``); given ``runs``, each step's
    every run (one naming designs, ``Configuration.by_shape``), a step any
    of whose runs reads one. A step's width is its ``num_aie_columns``, resolved on the bound device
    with its member's tunables but coding ones (``Member.uncoded_tunables``),
    which win: a member given a wider width is
    left for the counts to refuse, as is one taking no narrower width. A
    narrowed step takes the widest it resolves at, no wider than
    ``columns``. Which columns is the placer's. A setting the member gives
    wins over a resident one, for ``Recording.resided`` to refuse.

    Raises:
        NotImplementedError: ``columns`` is given and a step's operator
            declares no ``num_aie_columns`` to narrow.
    """
    if configuration.columns is None and not configuration.resident:
        return configuration
    steps = iter(match)
    every = iter(runs) if runs is not None else iter([(s,) for s in match])
    parts: list[Region | Member] = []
    for part in configuration.parts:
        members = []
        for m in part.steps():
            step = recording.steps[next(steps)]
            op = step.op
            uncoded = m.uncoded_tunables()
            given = dict(uncoded)
            for run in next(every):
                for ref, b in zip(recording.steps[run].refs(), op.buffers):
                    if ref.root in configuration.resident:
                        for name, value in op.resident_settings(b.name).items():
                            given.setdefault(name, value)
            if given != uncoded:
                m = dataclasses.replace(m, tunables={**(m.tunables or {}), **given})
            if configuration.columns is None:
                members.append(m)
                continue
            if "num_aie_columns" not in op.declaration.tunables:
                raise NotImplementedError(
                    f"narrowing {type(op).__name__}, which declares no column count, "
                    f"to a configuration's {configuration.columns} columns is not "
                    f"built yet"
                )
            own = (op._with_tunables(**given) if given else op).resolved()
            if (
                own.num_aie_columns <= configuration.columns
                or "num_aie_columns" in given
            ):
                members.append(m)
                continue
            # The widest that fits and the operator takes; none leaves it wide
            # for the counts to refuse.
            for width in range(configuration.columns, 0, -1):
                try:
                    op._with_tunables(**given, num_aie_columns=width).resolved()
                except ValueError:
                    continue
                m = dataclasses.replace(
                    m, tunables={**(m.tunables or {}), "num_aie_columns": width}
                )
                break
            members.append(m)
        parts.append(
            members[0]
            if isinstance(part, Member)
            else dataclasses.replace(part, parts=tuple(members))
        )
    return dataclasses.replace(configuration, parts=tuple(parts))


def in_turn(
    configuration: Configuration, at: Sequence[int] | None = None
) -> tuple[Region, tuple[tuple[int, int], ...]]:
    """Return ``configuration``, regions among its parts, as the one region its steps run in, and the waits running its parts in turn.

    Each region part keeps its edges and workers among its own steps; a
    step part is a step alone. Each part runs a phase after the one before:
    every step of it waits on the last of the part before to run, as a step
    waits on one it reads in host memory (``Fusion.waits``), so one device
    configuration runs the parts one after another.

    Args:
        configuration: The configuration.
        at: Each of its steps' place in recorded order, depth-first
            (``Recording.places`` of a match): a part's last to run is the
            one recorded last, which nested regions interleaving their
            steps need not put last depth-first. None takes depth-first.

    Raises:
        NotImplementedError: Its parts run at once, it takes a partial
            width, or a part takes inflows or chooses phases.
    """
    # A part nesting regions is the one region of its steps.
    flat = [p.flattened() if isinstance(p, Region) else p for p in configuration.parts]
    parts = [p.parts if isinstance(p, Region) else (p,) for p in flat]
    if (
        configuration.concurrent is not None
        or configuration.columns is not None
        or any(
            isinstance(p, Region) and (p.inflows or p.phases is not None) for p in flat
        )
    ):
        raise NotImplementedError(
            f"building {configuration} is not built yet: regions among its parts "
            f"run at once, at a partial width, with inflows or chosen phases"
        )
    edges, workers, turns, previous, first = [], [], [], 0, 0
    for part, members in zip(flat, parts):
        if isinstance(part, Region):
            edges += [
                dataclasses.replace(
                    e, producer=e.producer + first, consumer=e.consumer + first
                )
                for e in part.edges
            ]
            workers += [tuple(s + first for s in group) for group in part.workers]
        if first:
            last = max(
                range(previous, first),
                key=lambda i: (i if at is None else at[i], i),
            )
            turns += [(last, first + k) for k in range(len(members))]
        previous, first = first, first + len(members)
    region = Region(
        tuple(m for members in parts for m in members),
        tuple(edges),
        workers=tuple(workers),
    )
    return region, tuple(turns)


def composed(
    recording: Recording, profile: Profile, device: Device | None = None
) -> tuple[dict[int, dict[str, Any]], tuple[Fusion, ...]]:
    """Return what ``profile``'s composition entries build in ``recording``: each step's tunables, by index, and each region of two or more steps as a fusion.

    At every match (``Recording.occurrences``) of a region of steps, the
    first entry naming a step wins. A member's tunables are its step's, the
    first entry naming each one winning. A
    region of consecutive steps runs as one stream or staged fusion where
    its on-chip edges are all streams, as one staged fusion where any is
    staged (its stream edges fed as they are, a staged edge restaged through
    memtiles even between steps of one worker), and as a pack where it has no
    edge and no two of its steps depend. A DDR edge's consumer reads what its
    producer wrote to host memory a phase or more later (a phased fusion,
    ``Fusion.waits``), and so does the later of two steps that depend
    through host memory with no edge between them (``Recording.memory_waits``). A cascade
    edge carries its producer's output to its consumer's core over the
    cascade (``Operand.cascade_to``). Chosen phases run each step in its in-edges'
    phase (``Fusion.phases``). An edge across calls (``Edge.across_calls``)
    held in DDR is the recording's own carry of the buffer it names, read by
    the next call from host memory, so it adds nothing to the fusion. A
    region nesting regions runs as the one region of its steps
    (``Region.flattened``), in recorded order. An inflow's buffer is read
    once a phase, by its first reader there, and each other reader in that
    phase takes that stream on chip (``Region.shared_reads``,
    ``Fusion.inflows``).

    A configuration of steps gives each its member's tunables; which
    designs it loads together is the packing's (``packing.configured``). The
    steps of the configurations concurrent under one id, at every match, run
    at once as one pack where they are consecutive and no region holds them;
    where one does, they give way to it, logged.

    Given ``device``, a region's fusion carries each edge's least depth on it
    (``Fusion.least``), the most the dataflow analysis asks at any value the
    image serves (``least_depths``), which ``fit`` places and the composer
    builds alike; the analysis itself composes without one.

    Raises:
        NotImplementedError: What the composer does not build yet: a
            profile's schedules beyond their order and recomputed steps
            (``Recording.ordered``), packaging, calls a command
            (``Recording.repeated``), merged calls (``Recording.merged``) and
            commands in flight (the host's, ``CarriedLoop``), variants,
            values bound at compile time (``Recording.selected`` fixes them,
            a design per value; one bound at run time or per range builds as
            recorded, the variants choosing the design per range),
            steps run at once that are not consecutive, a
            configuration holding regions
            or at a partial width over a step that declares no column count
            (``narrowed``), a runtime plan other than one task
            group, chosen phases a fusion's demands do not meet
            (``compose.phases``, at build), or an entry rooted at a step,
            with shared workers, nested regions choosing
            phases or a runtime plan (``Region.flattened``), an edge
            across calls held on chip (the carry resident between calls),
            cascades beside staged or DDR edges, matching steps that are not
            consecutive, an edge the composer does not build as its kind
            (``admits``), or, given ``device``, a region with an edge of no
            chosen depth the analysis does not model (``least_depths``). An edge
            out of a buffer steps past the region, a DDR edge or the host
            also read keeps its drain to host (a tee, ``Fusion.kept``).
        Unschedulable: An edge across calls names a buffer the recording
            does not carry, or one other than its consumer reads, or an inflow
            is held other than on chip.
        ValueError: Given ``device``, a per-call value it reads is bounded
            nowhere (``least_depths``).
    """
    for kind, kept in (
        (
            "schedules beyond their order, recomputed steps, packaging, calls "
            "a command, merged calls and commands in flight",
            [
                s
                for s in profile.schedules()
                if dataclasses.replace(
                    s,
                    order=(),
                    recompute=(),
                    packaging=None,
                    commands_in_flight=1,
                    calls_per_command=1,
                    size=None,
                )
                != Schedule(s.version)
            ],
        ),
        ("variants", profile.variants()),
        (
            "values bound at compile time",
            [b for b in profile.bindings() if b.how == "compile"],
        ),
    ):
        if kept:
            raise NotImplementedError(f"building a profile's {kind} is not built yet")
    tunables: dict[int, dict[str, Any]] = {}
    fused: list[Fusion] = []
    taken: set[int] = set()
    leasts: dict[tuple[str, tuple[int, ...]], tuple[int | None, ...]] = {}
    readers, _ = recording.users()
    # The steps of the configurations concurrent under each id, run as one pack.
    at_once: dict[int, set[int]] = {}
    # Each step at its shape's entries, which a configuration narrows from and
    # a region's dissolves, bypasses and least depths read, as fit reads them.
    at_entries = profile.tuned(recording)
    for entry in profile.entries():
        root = entry.root
        if isinstance(root, Configuration):
            for match in recording.occurrences(entry):
                # One naming designs gives each of its steps' tunables at every run.
                runs = (
                    [r for r in recording.runs(entry) if r]
                    if root.by_shape
                    else [(s,) for s in match]
                )
                present = root.present(recording.runs(entry)) if root.by_shape else root
                members = narrowed(
                    present, match, at_entries, runs if root.by_shape else None
                ).steps()
                for steps, m in zip(runs, members, strict=True):
                    for s in steps:
                        for name, value in m.uncoded_tunables().items():
                            tunables.setdefault(s, {}).setdefault(name, value)
                if root.concurrent is not None:
                    at_once.setdefault(root.concurrent, set()).update(match)
            if all(isinstance(p, Member) for p in root.parts):
                continue
            # Regions among its parts: the one region they run in, in turn.
            found = recording.occurrences(entry)
            root, turns = in_turn(root, recording.places(found[0]) if found else None)
        else:
            turns = ()
        if not isinstance(root, Region):
            raise NotImplementedError(
                f"building {entry} is not built yet: the composer builds a "
                f"region of steps"
            )
        # Several calls a command carry from one to the next within it, as one
        # region over the command's calls; one call a command, a carry held
        # on chip is filled on the call and drained after it, as one through
        # host memory is.
        spanned = recording.spanned(entry)
        if spanned is not None:
            root, matches = spanned[0], (spanned[1],)
        else:
            matches = recording.occurrences(entry)
        # Nested regions run at once beside their siblings: one region of
        # steps, in recorded order at each match.
        nested = not all(isinstance(part, Member) for part in root.parts)
        flat = root.flattened()
        within = [e for e in flat.edges if not e.across_calls]
        kinds = {e.kind for e in within}
        # An inflow's reader whose lanes differ reads the host's stream restaged.
        staged = EdgeKind.STAGED in kinds or any(
            i.kind is EdgeKind.STAGED for i in flat.inflows
        )
        phased = any(e.kind is EdgeKind.DDR for e in within) or flat.phases is not None
        plan = flat.runtime or RuntimePlan()
        # One task group: every task issued at once, then each awaited. In one
        # phase a barrier and per-channel awaits are the same awaits.
        unbuilt = [
            what
            for what, kept in (
                (
                    "per-channel awaits between phases",
                    plan.waits == "per_channel" and phased,
                ),
                # Prefetch hoists fills a phase early; a pipelined loop runs
                # chunks across phases.
                ("pipelined overlap", plan.overlap == "pipelined"),
                # In one phase a chunk's transfers are its tasks; across
                # phases each phase would run again a chunk at a time.
                (f"{plan.chunks} chunks across phases", plan.chunks != 1 and phased),
                ("chained buffer descriptors", plan.chained),
            )
            if kept
        ]
        if unbuilt:
            raise NotImplementedError(
                f"building {entry} is not built yet: a runtime plan with "
                f"{unbuilt[0]}"
            )
        if flat.workers and kinds - {
            EdgeKind.STREAM,
            EdgeKind.CASCADE,
            EdgeKind.STAGED,
        }:
            raise NotImplementedError(
                f"building {entry} is not built yet: steps on one core joined "
                f"by edges other than streams, cascades and memtile stages"
            )
        if EdgeKind.CASCADE in kinds and kinds - {EdgeKind.STREAM, EdgeKind.CASCADE}:
            raise NotImplementedError(
                f"building {entry} is not built yet: cascades beside staged or "
                f"DDR edges"
            )
        read = [
            i for i in flat.inflows if i.kind not in (EdgeKind.STREAM, EdgeKind.STAGED)
        ]
        if read:
            raise Unschedulable(
                f"{read[0]} is held in {read[0].kind.value}: an inflow is read on "
                f"chip, as a stream or staged; a buffer read in host memory is "
                f"each reader's own read, no inflow"
            )
        carried = set(recording.feedback) | {
            h.ref().root for _, h in recording.states.values()
        }
        for match in matches:
            if taken & set(match):
                continue
            # A match no order gathers (``Recording.ordered`` leaves it apart)
            # runs apart, as one another region took does.
            if (
                spanned is None
                and len(match) > 1
                and not recording.gatherable(sorted(match))
            ):
                logger.info(
                    "composed: %s at steps %s runs apart: no order gathers them",
                    type(root).__name__,
                    sorted(match),
                )
                continue
            region = root
            if nested:
                places = recording.places(match)
                region = root.flattened(places)
                match = tuple(s for _, s in sorted(zip(places, match)))
            across = [e for e in region.edges if e.across_calls]
            on_chip = [
                e
                for e in region.edges
                if not e.across_calls and e.kind is not EdgeKind.DDR
            ]
            through_memory = [
                e for e in region.edges if not e.across_calls and e.kind is EdgeKind.DDR
            ]
            given = region.step_tunables()
            # Each step as the build makes it: its shape's entries, then the region's.
            tuned = [
                recording.steps[s].op._with_tunables(
                    **profile.as_built(
                        recording.steps[s].op, given[k], recording.version
                    )
                )
                for k, s in enumerate(match)
            ]
            # Its steps as they run, which an order may have moved from recorded.
            running = tuple(sorted(match))
            if running != tuple(range(running[0], running[-1] + 1)):
                raise NotImplementedError(
                    f"building a region of steps {running}, which are not "
                    f"consecutive, is not built yet"
                )
            # Held in host memory, a carry across calls is the recording's own
            # round trip of a carried buffer: the step reads what the call
            # before wrote, as it does with no edge.
            for e in across:
                made, read = (
                    {
                        ref.root
                        for ref, b in zip(step.refs(), step.op.buffers)
                        if b.name == name
                    }
                    for step, name in (
                        (recording.steps[match[e.producer]], e.output),
                        (recording.steps[match[e.consumer]], e.input),
                    )
                )
                if made != read or not made <= carried:
                    raise Unschedulable(
                        f"{e} carries {sorted(made)} into the next call, which "
                        f"reads {sorted(read)}: a carry across calls is a buffer "
                        f"the recording carries, read where it was written"
                    )
            dissolves(at_entries, match, region)
            bypass = bypasses(at_entries, match, region)
            ordered = (
                *recording.memory_waits(match, region.edges),
                *((match[a], match[b]) for a, b in turns),
            )
            # Chosen phases carry what the region names no edge for: a step
            # ordered after another runs a phase later.
            region_step = {s: k for k, s in enumerate(match)}
            chosen = region.step_phases(
                (region_step[a], region_step[b]) for a, b in ordered
            )
            inflows = tuple(
                (match[first], into, match[i.consumer], i.input, i.depth)
                for first, into, i in region.shared_reads(
                    (match.index(a), match.index(b)) for a, b in ordered
                )
            )
            kept = [(match[m], output) for m, output in keeps(recording, match, region)]
            slices: list[tuple[int, str, int]] = []
            sliced: dict[tuple[int, str, bool], list[tuple[Operator, str, int]]] = {}
            for e in on_chip:
                made = recording.steps[match[e.producer]]
                ((made_ref, made_buffer),) = [
                    (ref, b)
                    for ref, b in zip(made.refs(), made.op.buffers)
                    if b.name == e.output
                ]
                (read_ref,) = [
                    ref
                    for ref, b in zip(
                        recording.steps[match[e.consumer]].refs(),
                        recording.steps[match[e.consumer]].op.buffers,
                    )
                    if b.name == e.input
                ]
                # Each as the region builds it, its tunables there.
                p, c = (tuned[i].resolved() for i in (e.producer, e.consumer))
                # Steps on one core meet lane by lane, or the consumer runs
                # spliced into the producer's cores, and a cascade into or out
                # of such a core runs core to core: the composer's to say.
                grouped = {s for group in region.workers for s in group}
                if (read_ref.start, read_ref.nbytes) != (
                    made_ref.start,
                    made_ref.nbytes,
                ):
                    at = (read_ref.start - made_ref.start) // bfp.itemsize(
                        made_buffer.dtype
                    )
                    # A slice is read off a memtile, or in place on its
                    # producer's core where the two share a worker.
                    held = e.kind is EdgeKind.STREAM and any(
                        {e.producer, e.consumer} <= set(group)
                        for group in region.workers
                    )
                    if e.kind is not EdgeKind.STAGED and not held:
                        raise EdgeWaits(
                            f"building {e}, whose consumer reads part of what its "
                            f"producer makes, as a {e.kind.value} edge is not "
                            f"built yet: a slice is restaged through a memtile, "
                            f"or read in place on its producer's core",
                            e,
                            type(recording.steps[match[e.consumer]].op),
                        )
                    slices.append((match[e.consumer], e.input, at))
                    sliced.setdefault((e.producer, e.output, held), []).append(
                        (c, e.input, at)
                    )
                    continue
                # A bypassed stream builds no lanes to meet.
                if (
                    e in bypass
                    or (
                        e.kind is EdgeKind.STREAM
                        and any(
                            {e.producer, e.consumer} <= set(group)
                            for group in region.workers
                        )
                    )
                    or (
                        e.kind is EdgeKind.CASCADE
                        and bool({e.producer, e.consumer} & grouped)
                    )
                ):
                    continue
                built = admits(p, e.output, c, e.input)
                if built is None or (
                    e.kind in (EdgeKind.STREAM, EdgeKind.CASCADE)
                    and built is not FusionKind.STREAM
                ):
                    raise EdgeWaits(
                        f"building {type(p).__name__}.{e.output} -> "
                        f"{type(c).__name__}.{e.input} as a {e.kind.value} edge is "
                        f"not built yet: the composer builds it "
                        + ("neither way" if built is None else f"only {built.value}"),
                        e,
                        type(c),
                    )
            for (i, output, held), group in sliced.items():
                made = tuned[i]
                try:
                    (source,) = [
                        b
                        for b in OperatorDesign(made.resolved()).op.buffers
                        if b.name == output
                    ]
                    Slicing(
                        source,
                        [
                            (
                                next(
                                    b
                                    for b in OperatorDesign(c).op.buffers
                                    if b.name == input_
                                ),
                                at,
                            )
                            for c, input_, at in group
                        ],
                        held,
                    )
                except ValueError as why:
                    raise NotImplementedError(
                        f"building {type(made).__name__}.{output}'s slices is not "
                        f"built yet: {why}"
                    ) from why
            # The first entry naming a step's tunable wins, as for its region.
            for s, named in zip(match, given):
                for name, value in named.items():
                    tunables.setdefault(s, {}).setdefault(name, value)
            # Each match analysed where it is built; alike ones are kept once
            # (``least_depths``).
            key = (repr(region), tuple(match))
            if key not in leasts:
                leasts[key] = ()
                if device is not None and any(e.depth is None for e in on_chip):
                    # sdf imports this module's composed: a cycle.
                    from .sdf import least_depths

                    least = least_depths(region, at_entries, device, match)
                    leasts[key] = tuple(least.get(e) for e in on_chip)
            if len(match) > 1:
                fusion = Fusion(
                    (
                        FusionKind.STAGED
                        if staged
                        else (
                            FusionKind.STREAM if kinds or ordered else FusionKind.PACK
                        )
                    ),
                    running,
                    tuple(
                        Edge(
                            match[e.producer],
                            e.output,
                            match[e.consumer],
                            e.input,
                            kind=(
                                e.kind
                                if e.kind in (EdgeKind.CASCADE, EdgeKind.STAGED)
                                else EdgeKind.STREAM
                            ),
                            depth=e.depth,
                        )
                        for e in on_chip
                    ),
                    phased=phased or bool(ordered),
                    kept=tuple(kept),
                    bypassed=tuple(
                        Edge(
                            match[e.producer],
                            e.output,
                            match[e.consumer],
                            e.input,
                            depth=e.depth,
                        )
                        for e in bypass
                    ),
                    waits=(
                        *(
                            (match[e.producer], match[e.consumer])
                            for e in through_memory
                        ),
                        *ordered,
                    ),
                    # A step alone on a worker is a step on its own cores.
                    workers=tuple(
                        tuple(match[i] for i in group)
                        for group in region.workers
                        if len(group) > 1
                    ),
                    phases=(
                        None
                        if chosen is None
                        else tuple(chosen[match.index(s)] for s in running)
                    ),
                    slices=tuple(slices),
                    filled=tuple(
                        (match[e.consumer], e.input, e.depth)
                        for e in through_memory
                        if e.depth is not None
                    ),
                    inflows=inflows,
                    burst=plan.burst,
                    least=leasts[key],
                    transfer_bytes=plan.transfer_bytes,
                    chunks=plan.chunks,
                    in_flight=plan.in_flight,
                )
                if plan.overlap == "prefetch" and fusion.phased:
                    fusion = dataclasses.replace(
                        fusion,
                        hoisted=hoistable(
                            fusion,
                            {s: tuned[match.index(s)].resolved() for s in fusion.steps},
                        ),
                    )
                fused.append(fusion)
                taken.update(match)
    for group, together in at_once.items():
        steps = tuple(sorted(together))
        if len(steps) < 2:
            continue
        if taken & together:
            logger.info(
                "composed: the configurations concurrent as %s over steps %s give "
                "way to the regions holding steps %s: they do not run at once",
                group,
                steps,
                sorted(taken & together),
            )
            continue
        if steps != tuple(range(steps[0], steps[-1] + 1)):
            raise NotImplementedError(
                f"building steps {steps} at once (configurations concurrent as "
                f"{group}), which are not consecutive, is not built yet"
            )
        fused.append(Fusion(FusionKind.PACK, steps))
        taken.update(steps)
    return tunables, tuple(fused)
