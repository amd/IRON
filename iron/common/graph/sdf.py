# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0
"""The dataflow analysis of a composed region, before any build.

A region's steps fire as actors and its edges carry tokens. What an edge
carries is the operators' and the recording's, not the composition's: the
analysis derives each edge's tokens per firing at both ends (from the
operands' objects and the operators' programs), how the lanes hand off, the
type, and the initial tokens a carried value puts on it. From those it says
whether the rates balance, how often each step fires per iteration, the
smallest depth per edge that cannot deadlock, the depth past which
throughput stops growing, and the time per iteration a cycle bounds. Every
limit comes from the device's target model.
"""

from __future__ import annotations

import dataclasses
import functools
import itertools
import math
from collections import Counter, OrderedDict
from collections.abc import Collection, Hashable, Mapping, Sequence
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Any, get_origin

import numpy as np
from aie import ir
from aie.dialects._aie_enum_gen import ObjectFifoLinkMode, ObjectFifoPort
from aie.dialects.aiex import shim_dims
from aie.helpers.taplib import Affine, TensorAccessPattern
from aie.iron import DmaEndpoint, Program, Worker
from aie.iron.dataflow.objectfifo import ObjectFifo, ObjectFifoHandle, ObjectFifoLink
from aie.iron.device import Device
from aie.iron.kernel import ExternalFunction
from aie.iron.kernels import Param
from aie.iron.trace import Access, Scope, record
from aie.iron.trace import Recording as Recorded
from aie.utils import bfp, set_current_device

from ..declare import Operator, Value
from ..declare.composition import EdgeWaits, Entry, Inflow, Region, Unschedulable
from ..declare.operand import SizedTransfer, Undescribed, concrete, sized_transfers
from ..declare.profile import Profile
from ..design import BuiltArray, OperatorDesign, configuration
from ..elementwise import Elementwise
from ..image import compose
from ..image.compose import Spliced, cascade_cores, splice, spliceable
from ..image.step import BufferRef, Edge, EdgeKind, HandOff, unread
from .clock import kernel_cycles
from .fusion import bypasses, composed, dissolves, keeps, run_again
from .record import Recording

# The most values of a per-call value a region is analysed at to hold its
# balance, or its least depths, over the range (``Derivation.balanced_at``);
# past it, the region waits.
BALANCED_POINTS = 512


class PinnedLane(NotImplementedError):
    """A lane its build pins to shim channels (a ``DmaEndpoint``) on an edge or inflow kept on chip: no object fifo carries it, which the analysis does not model."""


class Unbounded(ValueError):
    """A per-call value the call does not give and no limit of the recording bounds: no call's largest is known to analyse at."""


@dataclass(frozen=True)
class Event:
    """One objectFIFO acquire or release an actor makes, in program order.

    Attributes:
        channel: The edge it names.
        producer: It is made at the edge's writing end.
        acquire: It acquires (False: it releases).
        count: The objects. An acquire holds that many in all, counting
            those still held; a release gives that many up.
    """

    channel: int
    producer: bool
    acquire: bool
    count: int


@dataclass(frozen=True)
class Channel:
    """An edge between two actors.

    Attributes:
        producer: The writing actor.
        consumer: The reading actor.
        initial: Objects on it before the call starts (a carried value).
        phase: The runtime phase its transfer runs in: it is read only once
            every edge of an earlier phase has had all it moves written.
        floor: Objects it holds whatever its depth: its producer's own end
            buffers, for a core-to-core fifo. Where the two ends share
            memory the lowering makes one pool as deep as the deeper end;
            apart, each end its own pool, more again. A period counts it; a
            deadlock does not, so a depth that runs runs on either.
    """

    producer: int
    consumer: int
    initial: int = 0
    phase: int = 0
    floor: int = 0


class _Noted(dict):
    """Words by symbol, noting each one a lookup asks for (``Derivation.reads``)."""

    def __init__(self, words: Mapping[str, int]) -> None:
        super().__init__(words)
        self.asked: set[str] = set()

    def get(self, key, default=None):
        self.asked.add(key)
        return super().get(key, default)


def changes(form: Affine, lo: int, hi: int, most: int) -> list[int] | None:
    """Return each value in ``(lo, hi]`` of ``form``'s per-call value at which ``form`` differs from the value before; None past ``most`` of them.

    Its floor ``(scale * n + bias) >> down`` steps where ``scale * n + bias``
    crosses a multiple of ``2 ** down``, and only there can the form, a
    function of it, change; each such step is kept where the form does.
    """
    if form.scale == 0 or form.mul == 0 or hi <= lo:
        return []
    unit = 1 << form.down
    floor = [(form.scale * n + form.bias) >> form.down for n in (lo, hi)]
    if abs(floor[1] - floor[0]) > most:
        return None
    if form.scale > 0:
        steps = [
            -(-(k * unit - form.bias) // form.scale)
            for k in range(floor[0] + 1, floor[1] + 1)
        ]
    else:
        steps = [
            (form.bias - k * unit) // -form.scale + 1
            for k in range(floor[0], floor[1], -1)
        ]
    found = []
    for n in steps:
        at = {form.value.name: n}
        before = {form.value.name: n - 1}
        if lo < n <= hi and form.evaluate(at) != form.evaluate(before):
            found.append(n)
    return sorted(set(found))


class Flow:
    """One call of a region as actors replaying their objectFIFO accesses over bounded channels.

    Each actor runs its accesses in program order, as its core does in one
    call, loops unrolled. A reader's acquire waits until the edge holds as
    many objects as it asks to hold; a writer's acquire waits until as many
    slots are free; releases free them or fill them. A core may hold an
    output slot while it waits on an input, as the hardware does. An
    enabled access stays enabled until it runs, since only its own actor
    takes from what it waits on, so whether a call completes does not
    depend on the order actors run in.

    Args:
        channels: The edges.
        programs: Per actor, its accesses in order.
        phases: Per actor, each access's phase, the phase whose sequence runs
            the step it is of, as the build groups its steps' transfers; None
            where that is not known.
    """

    def __init__(
        self,
        channels: Sequence[Channel],
        programs: Sequence[Sequence[Event]],
        phases: Sequence[Sequence[int]] | None = None,
    ) -> None:
        self.channels = tuple(channels)
        self.programs = tuple(tuple(p) for p in programs)
        self.phases = None if phases is None else tuple(tuple(q) for q in phases)
        self._written = [0] * len(self.channels)
        for a, program in enumerate(self.programs):
            for e in program:
                if (
                    e.producer
                    and not e.acquire
                    and self.channels[e.channel].producer == a
                ):
                    self._written[e.channel] += e.count
        # ``runs`` replays each access as (channel, producer, acquire, count).
        self._steps = tuple(
            tuple((e.channel, e.producer, e.acquire, e.count) for e in program)
            for program in self.programs
        )

    def written(self, channel: int) -> int:
        """Return the objects a call writes on ``channel``."""
        return self._written[channel]

    def read(self, channel: int) -> int:
        """Return the objects a call gives up on ``channel`` once read."""
        consumer = self.channels[channel].consumer
        return sum(
            e.count
            for e in self.programs[consumer]
            if e.channel == channel and not e.producer and not e.acquire
        )

    def balance(self) -> str | None:
        """Return why the call leaves an edge with other than its initial objects, or None where every edge balances."""
        for e, channel in enumerate(self.channels):
            if self.written(e) != self.read(e):
                return (
                    f"edge {e} (actor {channel.producer} to {channel.consumer}): "
                    f"{self.written(e)} objects written a call, {self.read(e)} read"
                )
        return None

    def runs(self, depths: Mapping[int, int]) -> str | None:
        """Return why the call deadlocks with each edge ``depths`` deep, or None where it completes."""
        return self._replay(depths)[0]

    def _replay(self, depths: Mapping[int, int]) -> tuple[str | None, list[int]]:
        """Return why the call deadlocks with each edge ``depths`` deep (None where it completes), and the most objects each edge's writer took room for.

        At that most, the edge alone shallower, the call replays as it did.
        """
        room = [0] * len(self.channels)
        filled = [c.initial for c in self.channels]
        totals = self._written
        phase_of = [c.phase for c in self.channels]
        written = [0] * len(self.channels)
        at = [0] * len(self.programs)
        # Per phase, its edges not yet written all a call writes: the least
        # phase holding one is open, each sweep.
        unwritten = Counter(phase_of[e] for e, total in enumerate(totals) if total > 0)
        last = max(phase_of, default=0)
        while True:
            open_phase = min((q for q, n in unwritten.items() if n), default=last)
            ran = False
            for a, program in enumerate(self._steps):
                n, length = at[a], len(program)
                while n < length:
                    e, producer, acquire, count = program[n]
                    if producer and acquire:
                        need = filled[e] + count
                        if need > depths[e]:
                            break
                        if need > room[e]:
                            room[e] = need
                    elif producer:
                        filled[e] += count
                        written[e] += count
                        if totals[e] <= written[e] < totals[e] + count:
                            unwritten[phase_of[e]] -= 1
                    elif acquire:
                        if filled[e] < count or phase_of[e] > open_phase:
                            break
                    else:
                        filled[e] -= count
                    n += 1
                if n != at[a]:
                    at[a] = n
                    ran = True
            if all(n == len(p) for n, p in zip(at, self.programs)):
                return None, room
            if not ran:
                waiting = [
                    f"actor {a} at access {n} of {len(p)}"
                    for a, (n, p) in enumerate(zip(at, self.programs))
                    if n < len(p)
                ]
                return "deadlocks: " + ", ".join(waiting), room

    def _holds(self) -> dict[int, int]:
        """Return each edge's most objects an access holds, its initial ones, or one."""
        most = [max(c.initial, 1) for c in self.channels]
        for program in self._steps:
            for e, _, acquire, count in program:
                if acquire and count > most[e]:
                    most[e] = count
        return dict(enumerate(most))

    def ceiling(self, fixed: Mapping[int, int] | None = None) -> dict[int, int]:
        """Return each edge's depth past which more cannot matter: all a call writes on it, and what it starts with and holds; ``fixed`` edges at theirs."""
        fixed = dict(fixed or {})
        holds = self._holds()
        return {
            e: fixed.get(e, c.initial + self.written(e) + holds[e])
            for e, c in enumerate(self.channels)
        }

    def period(
        self,
        depths: Mapping[int, int],
        costs: Sequence[Sequence[Fraction]],
        calls: int = 4,
    ) -> Fraction | None:
        """Return the time a call takes in steady state, ``calls`` calls run back to back, or None where they deadlock.

        Each actor spends ``costs[a][i]`` before its access ``i`` (its work
        before what it releases), and an access waits, besides on its actor,
        until what it takes is there: an acquire, until the edge last
        changed. A call's end is its last actor's; the period is the time
        between the last two calls' ends. An edge holds at least its
        ``floor``.

        A phased call runs its phases in turn, once: an access of a later
        phase starts only once every access of an earlier one has run, as
        the build awaits each phase's transfers before it issues the next's,
        and a call's command ends before the next call's starts. A core
        running steps of two phases takes each step's accesses in its phase.

        Raises:
            NotImplementedError: An edge runs in a later phase where the
                accesses' phases are not known.
        """
        if any(c.phase for c in self.channels) and self.phases is None:
            raise NotImplementedError(
                "a period over phases the composer does not group is not modelled yet"
            )
        phases = self.phases or tuple((0,) * len(p) for p in self.programs)
        if any(q for program in phases for q in program):
            calls = 1
        depths = {e: max(depths[e], c.floor) for e, c in enumerate(self.channels)}
        filled = [c.initial for c in self.channels]
        changed = [Fraction(0)] * len(self.channels)
        clock = [Fraction(0)] * len(self.programs)
        at = [0] * len(self.programs)
        ends = [Fraction(0)] * calls
        lengths = [len(p) for p in self.programs]
        # Per phase, the accesses the call has yet to run and when its last
        # ran: a phased call runs once.
        left = Counter(q for program in phases for q in program)
        done: dict[int, Fraction] = {}
        while True:
            best: tuple[Fraction, int] | None = None
            for a, program in enumerate(self.programs):
                if at[a] == lengths[a] * calls:
                    continue
                i = at[a] % lengths[a]
                phase = phases[a][i]
                if any(left[q] for q in left if q < phase):
                    continue
                start = max(
                    (t for q, t in done.items() if q < phase), default=Fraction(0)
                )
                event = program[i]
                e = event.channel
                cost = costs[a][i]
                if event.acquire:
                    free = (
                        depths[e] - filled[e] if event.producer else filled[e]
                    ) >= event.count
                    if not free:
                        continue
                    when = max(clock[a], start, changed[e]) + cost
                else:
                    when = max(clock[a], start) + cost
                if best is None or when < best[0]:
                    best = (when, a)
            if best is None:
                if all(n == length * calls for n, length in zip(at, lengths)):
                    return ends[-1] - ends[-2] if calls > 1 else ends[-1]
                return None
            when, a = best
            event = self.programs[a][at[a] % lengths[a]]
            phase = phases[a][at[a] % lengths[a]]
            e = event.channel
            if not event.acquire:
                filled[e] += event.count if event.producer else -event.count
                changed[e] = when
            clock[a] = when
            left[phase] -= 1
            done[phase] = max(done.get(phase, Fraction(0)), when)
            at[a] += 1
            if at[a] % lengths[a] == 0:
                k = at[a] // lengths[a] - 1
                ends[k] = max(ends[k], when)

    def minimum_depths(
        self, fixed: Mapping[int, int] | None = None
    ) -> tuple[dict[int, int], str | None]:
        """Return each searched edge's smallest deadlock-free depth, and why none exists where one does not.

        Every other searched edge is as deep as a call could fill it. A depth
        below the most an access holds on the edge, or below its initial
        objects, cannot run; past what a call ever has on it, more depth
        cannot matter.

        Args:
            fixed: Edges held at a given depth and not searched (an
                operator's own fifos, at the depths its build chose).
        """
        fixed = dict(fixed or {})
        holds = self._holds()
        ceiling = self.ceiling(fixed)
        why, room = self._replay(ceiling)
        if why is not None:
            return {}, why
        depths = {}
        for e in range(len(self.channels)):
            if e in fixed:
                continue
            # The room its writer took at the ceiling runs too (``_replay``).
            low, high = holds[e], max(holds[e], room[e])
            # Most edges run at the least they hold, or need all that room:
            # a replay or two, not a search.
            if low < high and self.runs({**ceiling, e: low}) is None:
                high = low
            elif low < high:
                low += 1
                if low < high and self.runs({**ceiling, e: high - 1}) is not None:
                    low = high
            while low < high:
                middle = (low + high) // 2
                if self.runs({**ceiling, e: middle}) is None:
                    high = middle
                else:
                    low = middle + 1
            depths[e] = low
        return depths, None


@dataclass(frozen=True)
class Analysis:
    """What the dataflow analysis finds for one region.

    A DDR edge's consumer reads in host memory what its producer wrote there,
    a phase later: its channel runs from the shim, which fills the consumer's
    end from host memory as fast as it frees, not from the producer, and
    ``hand_off`` names only the on-chip edges.

    Attributes:
        tokens: Per edge, the objects each firing moves at the producer and
            at the consumer, one count where every firing moves the same. An
            inflow (``Inflow``) is keyed as an edge is, its producer the host's
            stream into its buffer's first reader, in this and every per-edge
            field but ``dtype``.
        hand_off: Per edge, how the producer's lanes map onto the consumer's.
        dtype: Per edge, the type it carries.
        initial: Per edge, the objects on it before the first firing.
        consistent: Whether every edge balances over a call.
        repetition: Per step, the firings of its first core's outermost loop
            in a call.
        min_depth: The smallest depth per edge that cannot deadlock.
        why: The deadlock or imbalance, where there is one.
        flow: The call's actors and channels.
        channels: Per edge, the channels its depth sizes.
        fixed: The channels an operator's own build holds at a depth.
        kernels: Per actor, the kernels its core calls; none for a memtile
            link, which takes no time of a core's.
        calls: Per actor, for each access of its work, the kernel calls
            priced before it, each its kernel (an index into ``kernels``)
            and the scalars its contract leaves unbound. Where the core's
            program is read, every call it makes since the access of its
            work before, its scalars as the core computes them (its words
            read off the program, a loop's index at its trip), else as its
            operator passes them; otherwise one call of the kernel ``fired``
            names, at its operator's scalars, None where it names several.
        work: Per actor, the accesses its work comes before: each output
            it releases (once, not again for each reader a broadcast writes
            to), or, where it writes none, each input it frees; for steps on
            one core, each step's.
        fired: Per actor, for each access of its work, the kernels (indices
            into its ``kernels``) one of whose calls comes before it: the
            one its member calls, for steps on one core in their firing
            order; several where one core's body calls several, in an order
            its accesses do not record; none for no kernel.
        transfers: Per actor the host runs, a shim stream filling or
            draining a fifo, the bytes each of its objects moves; where
            ``rates`` is given, every host transfer is one.
        rates: The bytes a host stream moves a core cycle, against how many
            run at once (``iron.tune.ddr``'s ``Ceiling.mixed``); None where
            the device's are not measured, and its transfers take no time.
        device: The device's name, which a missing measurement is named by.
    """

    tokens: dict[Edge, tuple[tuple[int, ...], tuple[int, ...]]]
    hand_off: dict[Edge, HandOff]
    dtype: dict[Edge, str]
    initial: dict[Edge, int]
    consistent: bool
    repetition: dict[int, int]
    min_depth: dict[Edge, int]
    why: str | None
    flow: Flow = field(repr=False, compare=False)
    channels: dict[Edge, list[int]] = field(repr=False, compare=False)
    fixed: dict[int, int] = field(repr=False, compare=False)
    kernels: list[tuple[ExternalFunction, ...]] = field(repr=False, compare=False)
    calls: list[list[tuple[tuple[int, tuple], ...] | None]] = field(
        repr=False, compare=False
    )
    work: list[list[int]] = field(repr=False, compare=False)
    fired: list[list[tuple[int, ...]]] = field(repr=False, compare=False)
    transfers: dict[int, int] = field(repr=False, compare=False)
    rates: Mapping[int, float] | None = field(repr=False, compare=False)
    device: str = field(repr=False, compare=False)

    def deadlock(self, depths: Mapping[Edge, int]) -> str | None:
        """Return why the region deadlocks with ``depths`` on the edges it names and the minimum on every other, or None where it runs.

        Raises:
            Unschedulable: The region cannot run at any depth (``why``).
        """
        if self.why is not None:
            raise Unschedulable(f"the region cannot run at any depth: {self.why}")
        held = dict(self.fixed)
        for edge, es in self.channels.items():
            held.update((e, depths.get(edge, self.min_depth[edge])) for e in es)
        return self.flow.minimum_depths(held)[1]

    @functools.cached_property
    def costs(self) -> list[list[Fraction]]:
        """Per actor, the cycles it spends before each access: its kernel calls before each access of its work (``calls``), each traced alone on its own NPU.

        Steps on one core cost each its own kernel's calls, in their firing
        order. A host stream spends an object's bytes at ``rates``' figure
        for the streams its phase runs at once, linear between two measured
        counts and the bandwidth past the largest shared among more.

        Raises:
            NotImplementedError: One core's body calls several kernels, in an
                order its accesses do not record, a kernel takes scalars its
                core computes from what the program does not read off the
                call's words (its operator passes none), a
                kernel is built for an NPU other than the one attached
                (``kernel_cycles``), or the call runs in phases and the
                device's DDR rates are not measured.
        """
        accesses = self.flow.phases or tuple((0,) * len(p) for p in self.flow.programs)
        if any(q for program in accesses for q in program) and self.rates is None:
            raise NotImplementedError(
                f"a period over phases waits on {self.device}'s measured DDR rates "
                f"(python -m iron.tune.ddr, in its power mode)"
            )
        # A host stream runs in one phase, its sequence's.
        phases = {a: max(accesses[a], default=0) for a in self.transfers}
        streams = Counter(phases.values())
        measured = sorted(self.rates.items()) if self.rates else []
        costs = []
        for kernels, calls, work, fired, program in zip(
            self.kernels,
            self.calls,
            self.work,
            self.fired,
            self.flow.programs,
            strict=True,
        ):
            row = [Fraction(0)] * len(program)
            for i, ks, made in zip(work, fired, calls, strict=True):
                if made is None:
                    raise NotImplementedError(
                        f"pricing a core whose body calls {len(ks)} kernels "
                        f"({', '.join(kernels[k].name for k in ks)}), in an order "
                        f"its accesses do not record, is not modelled yet"
                    )
                for k, given in made:
                    contract = kernels[k].contract
                    types = kernels[k].arg_types()
                    bound = dict(contract.parameter_bindings)
                    free = sum(
                        r is Param and get_origin(types[n]) is not np.ndarray
                        for n, r in enumerate(contract.roles)
                        if n not in bound
                    )
                    if free and not given:
                        raise NotImplementedError(
                            f"pricing {kernels[k].name}, whose {free} scalar(s) its "
                            f"core computes at run time, is not modelled yet"
                        )
                    row[i] += Fraction(kernel_cycles(kernels[k], given))
            costs.append(row)
        for actor, nbytes in self.transfers.items():
            n = streams[phases[actor]]
            (low, below), (high, above) = (
                max([m for m in measured if m[0] <= n], default=measured[0]),
                min([m for m in measured if m[0] >= n], default=measured[-1]),
            )
            rate = (
                below * low / n
                if n > high
                else (
                    below + (above - below) * (n - low) / (high - low)
                    if high > low
                    else below
                )
            )
            for i in self.work[actor]:
                costs[actor][i] = Fraction(nbytes / rate)
        return costs

    @functools.cached_property
    def period(self) -> Fraction:
        """The cycles a call takes in steady state with every edge as deep as more cannot matter: the bound its slowest actor or cycle sets.

        A call in phases runs them end to end, once (``Flow.period``).

        Raises:
            Unschedulable: The region cannot run at any depth (``why``).
            NotImplementedError: An edge runs in a phase the composer does
                not group, or ``costs`` does not price the call.
        """
        if self.why is not None:
            raise Unschedulable(f"the region cannot run at any depth: {self.why}")
        period = self.flow.period(self.flow.ceiling(self.fixed), self.costs)
        assert period is not None, "the ceiling depths run"
        return period

    @functools.cached_property
    def knee_depth(self) -> dict[Edge, int]:
        """Per edge, the shallowest depth from its minimum at which a call takes ``period``, every other edge as deep as more cannot matter.

        A core-to-core edge holds what its producer's own end buffers too
        (``Channel.floor``), which the device runs ahead into, so a depth
        below that end's buffers gains nothing over them (``add -> SiLU ->
        mul`` at 2**18 elements: depth 2 against 1 measures 0.99 to 1.01,
        where the reading end alone says 0.81). The floor is the pool the
        two ends share, the least either placement gives, so the knee holds
        whichever the placer picks.

        Raises:
            ValueError: The region cannot run at any depth (``why``).
            NotImplementedError: As ``period``.
        """
        target = self.period
        ceiling = self.flow.ceiling(self.fixed)
        knees = {}
        for edge, es in self.channels.items():
            depth = self.min_depth[edge]
            top = max(ceiling[e] for e in es)
            while (
                depth < top
                and self.flow.period(
                    {**ceiling, **dict.fromkeys(es, depth)}, self.costs
                )
                != target
            ):
                depth += 1
            knees[edge] = depth
        return knees


@dataclass
class Alone:
    """A member design built alone, as a ``Derivation`` reads it.

    Attributes:
        array: Its array, built from its operator's design.
        built: What building it recorded.
        workers: Its array's workers as built: no derivation adds any.
        key: Its ``Designs.kept`` key, read back to drop it where resolving
            it raises.
        program: Once a derivation asks (``resolve``), its program resolved,
            what resolving it recorded and the transfers it sized per call.
    """

    array: BuiltArray
    built: Recorded
    workers: tuple[Worker, ...]
    key: Hashable
    program: tuple[ir.Module, Recorded, list[tuple[ObjectFifo, Value, int]]] | None = (
        None
    )

    def recorded(self) -> Recorded:
        """Return a copy of what building it recorded, which a derivation extends with what its resolve records."""
        copy = Recorded()
        copy.cores = list(self.built.cores)
        copy.links = list(self.built.links)
        copy.transfers = list(self.built.transfers)
        return copy

    def resolve(
        self, device: Device
    ) -> tuple[ir.Module, Recorded, list[tuple[ObjectFifo, Value, int]]]:
        """Return its program resolved on ``device``, what resolving it recorded and the transfers it sized per call, resolved the first time."""
        if self.program is None:
            issued: list[tuple[ObjectFifo, Value, int]] = []
            listened = sized_transfers.set(issued)
            try:
                with set_current_device(device), record() as resolved:
                    module = self.array.program().resolve_program()
            finally:
                sized_transfers.reset(listened)
            self.program = (module, resolved, issued)
        return self.program


class Designs:
    """The member designs a search's derivations build alone, each built and resolved once.

    A member is built alone where nothing splices or cascades it, no worker
    shares its cores and no restage lands on them: a derivation reads its
    array, adds none of its workers and copies its record before extending
    it. Kept by ``Operator.design_key``, under which equal operators build
    byte-identical designs, and by which of a derivation's members of that
    design it is: each member is its own actors, so two of one design in a
    region are two arrays. The least recently used past ``size`` is dropped;
    a design whose workers changed after it was kept raises.

    Args:
        size: The most designs kept.
    """

    def __init__(self, size: int = 256) -> None:
        self.size = size
        self.kept: OrderedDict[Hashable, Alone] = OrderedDict()

    def alone(self, op: Operator, device: Device, copy: int = 0) -> Alone:
        """Return ``op``'s design built alone on ``device``, built the first time.

        Args:
            op: The member's operator, resolved.
            device: The device it is built for.
            copy: Which of a derivation's members of its design it is.

        Raises:
            RuntimeError: Its workers changed after it was kept.
        """
        key = (op.design_key(), copy)
        found = self.kept.get(key)
        if found is None:
            with set_current_device(device), record() as built:
                array = BuiltArray(OperatorDesign(op))
            found = Alone(array, built, tuple(array.workers), key)
            self.kept[key] = found
            if len(self.kept) > self.size:
                self.kept.popitem(last=False)
            return found
        self.kept.move_to_end(key)
        if tuple(found.array.workers) != found.workers:
            raise RuntimeError(
                f"{type(op).__name__}'s design built alone changed after it was "
                f"kept: {len(found.workers)} workers built, "
                f"{len(found.array.workers)} now"
            )
        return found

    def cores(self, op: Operator, device: Device) -> int:
        """Return the cores ``op``'s design built alone on ``device`` takes: a worker each."""
        return len(self.alone(op, device).workers)

    def drop(self, alone: Alone) -> None:
        """Remove ``alone`` from ``kept``, where resolving it left it half-resolved: the next derivation of its key builds fresh."""
        self.kept.pop(alone.key, None)


def _bits(kind: ir.Type) -> int | None:
    """Return the bits a word of integer type ``kind`` holds (an index's 64), None where it is no integer."""
    if isinstance(kind, ir.IntegerType):
        return kind.width
    if isinstance(kind, ir.IndexType):
        # aiecc lowers a core's index to i64 on aie2 and aie2p alike: the
        # device sets no data layout, so MLIR's default width holds.
        return 64
    return None


def _wrapped(word: int, bits: int | None, signed: bool = True) -> int:
    """Return ``word`` wrapped to ``bits`` bits, read signed or unsigned; as it is where ``bits`` is None."""
    if bits is None:
        return word
    word %= 1 << bits
    return word - (1 << bits) if signed and word >= 1 << (bits - 1) else word


class Derivation:
    """A region's steps, built with their cores recorded, as one call's actors and channels.

    Each step's operator is built on the host with ``aie.iron.trace``
    recording: its cores' acquires and releases in program order, its memtile
    links, and which fifo is which operand lane. A loop's trip count is
    read off the resolved program where its bounds come from words the call
    fixes (constants, the words the sequence writes, the call's scratchpad
    parameters); any other is solved from what the
    call moves: the objects the runtime sequence fills or drains on each
    fifo (an operand riding another's fifo, GEMV's B in its A, counted with
    it), carried through the links to the fifos the cores touch. A region edge joins the producer's output lanes to the
    consumer's input lanes as searched channels; a step's own fifos keep the
    depth its build chose; a lane fed from or drained to outside the region
    is unbounded, unless the device's DDR rates are given or the composer
    groups the region into several phases: then a host stream fills or
    drains it, an actor (taking time at the rates), whose phase ends only
    once it does. A buffer the region's inflows read once is one host stream
    a lane, an actor whatever the rates, broadcast to its first reader's
    lanes and each other's (as they are, or restaged where they differ), so
    a lagging reader holds the rest back.

    A buffer the recording carries from one call to the next (its feedback,
    or a state the graph holds) arrives whole, so its edge starts the call
    holding every object the call moves on it.

    Steps the composer joins core to core are built as it builds them
    (``compose.splice``, ``compose.cascade_cores``) and resolved as one
    program. A step spliced into its producer's cores runs on each core
    after the producer's body, the two one actor, the core's own tile its
    edge; a cascade into or out of such cores is a channel a core pair, its
    relays the transport, not actors.

    One call is analysed, at its per-call values: a lane whose length a
    per-call word sizes moves that word's tiles at the call's extents
    (``Operand.transfers``), the one array serving every extent. A value the
    call does not give is the largest the recording's limits admit, a whole
    call.

    Args:
        region: The composed region.
        recording: The recording its steps are matched in.
        device: The device every operator is built for.
        values: The call's per-call values, by name (``Timed.values``).
        rates: The device's measured DDR rates (``Analysis.rates``); where
            given and not empty, each host transfer is an actor that takes
            time. Where the composer groups the region into several phases,
            each is an actor rates or none: a phase ends only once its
            transfers do.
        designs: The member designs built alone so far (``Designs``),
            which a search shares across its derivations; None builds each
            afresh.
        match: The match analysed, as given (its caller's, e.g. ``fit``'s
            on the recording its image is composed from); None for its
            first (``Recording.occurrences``).
        walks: Each lane's walk gathered so far (``_streams``), by its
            operand's elements and its transfers' patterns, which
            ``least_depths`` shares across its analyses; None gathers each
            afresh.

    Raises:
        NotImplementedError: What the analysis does not model yet: a
            run-time branch or a ``forever_`` in a core, a transfer sized
            per call other than by a lane's length word, a slice, a
            restaging IRON's ``Staging`` cannot plan, or a loop no fifo's
            objects settle.
        Unresolvable: A member's tunables do not resolve.
        Unschedulable: An edge's two ends are not one buffer.
        Unbounded: A per-call value the call does not give is bounded by no
            limit of the recording.
        ValueError: No ``match`` is given and the region matches none of
            the recording's steps: an error in its caller.
    """

    def __init__(
        self,
        region: Region,
        recording: Recording,
        device: Device,
        values: Mapping[str, int] | None = None,
        rates: Mapping[int, float] | None = None,
        match: tuple[int, ...] | None = None,
        designs: Designs | None = None,
        walks: dict[tuple, np.ndarray] | None = None,
    ) -> None:
        if designs is None:
            designs = Designs()
        self.walks = {} if walks is None else walks
        # A given match is checked as it is: enumerating a region of steps
        # alone runs to every ordered choice of their runs.
        if match is not None and not recording.holds(Entry(region), match):
            raise ValueError(f"the region does not match steps {list(match)}")
        if match is None:
            matches = recording.occurrences(Entry(region))
            if not matches:
                raise ValueError("the region matches none of the recording's steps")
            match = matches[0]
        self.region = region
        self.recording = recording
        self.match = match
        self.device = device
        self.values = dict(values or {})
        # No rates measured are none given: the host streams wait on them.
        self.rates = dict(rates) if rates else None
        self.wired, self.fed = region.wiring()
        groups = [set(group) for group in region.workers]
        # The tree as one region, its steps depth-first as the match takes
        # them: each edge's ends numbered as ``wiring`` numbers them, as
        # ``composed`` decides on the region it flattens.
        flat = region.flattened()
        wired = {
            dataclasses.replace(e, producer=p, consumer=c): e for e, p, c in self.wired
        }
        # A step that passes through, held in L1 beside one that computes, is
        # that step's DMA: it has no actors, and its edge is the neighbour's
        # host stream.
        self.dissolved = {
            wired[e]: j for e, j in dissolves(recording, self.match, flat).items()
        }
        # An edge out of a Copy the composer builds as no lanes: its reader
        # reads the Copy's source through its walk, the Copy still running
        # where another step or the host reads its output, else dissolved
        # (``Fusion.bypassed``), as ``composed`` decides. Each numbered as
        # ``wiring`` numbers its ends.
        with set_current_device(device):
            self.bypassed = bypasses(recording, self.match, flat)
        self.read_through = dict(self.dissolved) | {
            wired[e]: e.producer for e in self.bypassed
        }
        on_chip = [
            e for e in flat.edges if not e.across_calls and e.kind is not EdgeKind.DDR
        ]
        for e in unread(self.bypassed, on_chip, keeps(recording, self.match, flat)):
            self.dissolved[wired[e]] = e.producer
        # Each edge's walk its neighbour's lanes land through, and the per-call
        # value offsetting it.
        self.through: dict[Edge, tuple[TensorAccessPattern, Value | None]] = {}
        # A carry across calls is no splice within the call: its initial
        # objects model it.
        one_core = [
            (e, p, c)
            for e, p, c in self.wired
            if e.kind is EdgeKind.STREAM
            and not e.across_calls
            and e not in self.dissolved
            and any({p, c} <= g for g in groups)
        ]
        # Built as the composer builds them: an output leaving on the cascade,
        # or streaming to a step on its worker, is built to splice. One its
        # reader there restages instead (``compose.spliceable``) is built
        # joined, as alone, its join no actor: its cores are the restage's
        # lanes (``Staging``'s cores).
        splices: dict[int, list[str]] = {}
        restaged_cores: set[tuple[int, str]] = set()
        for e, p, c in self.wired:
            if (e, p, c) in one_core and not spliceable(
                recording.steps[self.match[c]].op
            ):
                restaged_cores.add((p, e.output))
            elif (e.kind is EdgeKind.CASCADE and not e.across_calls) or (
                e,
                p,
                c,
            ) in one_core:
                splices.setdefault(p, []).append(e.output)
        self.ops: list[Operator] = []
        self.recorded: list[tuple[Any, Recorded]] = []
        self.refs: list[dict[str, BufferRef]] = []
        self.spliced: dict[Edge, list[tuple[Worker, Worker, ObjectFifo]]] = {}
        self.per_core: dict[tuple[int, str], list[ObjectFifo]] = {}
        # Each group's program as resolved: its ops (its fifos', its cores')
        # live while it does.
        self.modules: list[ir.Module] = []
        spliced_into: dict[int, tuple[int, Spliced]] = {}
        # The members built alone, from ``designs``, and how many of each
        # design so far.
        held: dict[int, Alone] = {}
        copies: Counter[Hashable] = Counter()
        # Per step, the graph expression each of its per-call values is bound
        # to, and its extents at this call.
        bindings: list[tuple[dict[str, Any], dict[str, int]]] = []
        # Each step's tunables, a producer fed into an input read whole again
        # run once a read, as the composer builds it.
        stepped = list(region.step_tunables())
        for k, again in run_again(
            flat,
            [
                recording.steps[s].op._with_tunables(**g)
                for s, g in zip(self.match, stepped)
            ],
        ).items():
            stepped[k] = {**stepped[k], **again}
        for i, (s, given) in enumerate(zip(self.match, stepped)):
            step = recording.steps[s]
            op = step.op
            bound = {
                b.member.name: b.expression for b in recording.bindings if b.op is op
            }
            # Resolved, as its array builds it: a per-call word it derives reads
            # its resolved tunables.
            with set_current_device(device):
                op = (op._with_tunables(**given) if given else op).resolved(device)
            bindings.append(
                (
                    bound,
                    {
                        name: self._evaluate(recording, bound[name])
                        for name in op.bound_extents
                    },
                )
            )
            self.ops.append(op)
            self.refs.append({b.name: ref for ref, b in zip(step.refs(), op.buffers)})
            into = [
                (e, p)
                for e, p, c in one_core
                if c == i
                and spliceable(op)
                and next(
                    b for b in self.recorded[p][0].op.buffers if b.name == e.output
                ).join
                is not None
            ]
            if (
                not into
                and not splices.get(i)
                and not any(i in g for g in groups)
                and not any(
                    e.kind is EdgeKind.CASCADE and i in (p, c) for e, p, c in self.wired
                )
            ):
                held[i] = designs.alone(op, device, copies[op.design_key()])
                copies[op.design_key()] += 1
                array, recorded = held[i].array, held[i].recorded()
            else:
                with set_current_device(device), record() as recorded:
                    if not into:
                        array = BuiltArray(
                            OperatorDesign(op), splices=splices.get(i, ())
                        )
                    else:
                        (edge, p), *more = into
                        if more or any(i in g and g != {p, i} for g in groups):
                            raise NotImplementedError(
                                f"one core for steps {sorted(g for g in groups if i in g)} "
                                f"is not built yet: a step spliced into its producer's "
                                f"cores shares them with no other"
                            )
                        producer = self.recorded[p][0]
                        cascaded = any(
                            e.kind is EdgeKind.CASCADE and q == i
                            for e, q, _ in self.wired
                        )
                        made = splice(
                            edge,
                            OperatorDesign(op),
                            producer,
                            [e for e, _, c in self.wired if c == i],
                            cascaded,
                        )
                        array = made.array
                        spliced_into[i] = (p, made)
                        (source,) = [
                            b for b in producer.op.buffers if b.name == edge.output
                        ]
                        self.spliced[edge] = [
                            (writer, stage.workers[0], core)
                            for (writer, stage), core in zip(
                                made.cores,
                                [f for fifos in source.core_fifos for f in fifos],
                                strict=True,
                            )
                        ]
                        for name, fifos in made.arriving.items():
                            self.per_core[(i, name)] = fifos
                        if cascaded:
                            self.per_core[(i, array.op.outputs[0].name)] = [
                                stage.op.outputs[0].lane_fifos[0]
                                for _, stage in made.cores
                            ]
            for b in array.op.buffers:
                if (b.splices or (i, b.name) in restaged_cores) and b.join is not None:
                    self.per_core[(i, b.name)] = [f for fs in b.core_fifos for f in fs]
            self.recorded.append((array, recorded))
        # The composer joins these steps' cores core to core, so each group
        # resolves as one program: a spliced step with its producer, and a
        # cascade's ends where either is per core, its relays between them. A
        # relay moves what the cascade edge's channel carries: it is no actor.
        relayed = [
            (e, p, c)
            for e, p, c in self.wired
            if e.kind is EdgeKind.CASCADE
            and ((p, e.output) in self.per_core or (c, e.input) in self.per_core)
        ]
        # Each per-call word a core may read, by its device symbol, at this
        # call; one the call does not fix is left out, its loops solved from
        # the objects they move.
        words: dict[str, int] = {}
        # Each word as a form of the graph's values (``segments``): None where
        # its derivation takes none.
        self.forms: dict[str, Affine | int | None] = {}
        with set_current_device(device):
            for op, (bound, extents) in zip(self.ops, bindings, strict=True):
                for v in op.values:
                    if v.name in bound:
                        name = bound[v.name].value.name
                        if (
                            name in self.values
                            or recording.value_range(name) is not None
                        ):
                            words[v.symbol] = self._evaluate(recording, bound[v.name])
                            self.forms[v.symbol] = bound[v.name]
                    elif v.derive is not None:
                        words[v.symbol] = op.derived_at(v.name, **extents)
                        try:
                            form = op.derived_at(
                                v.name, **{e: bound[e] for e in op.bound_extents}
                            )
                        except (TypeError, ValueError):
                            form = None
                        self.forms[v.symbol] = (
                            form if isinstance(form, (Affine, int)) else None
                        )
        # The words the analysis reads: those a core's loops or kernel calls
        # read (``_read_trips``) and those sizing a lane's transfers.
        self.reads: set[str] = set()
        # A loop's trips the program reads off this call's words, by id of its scope.
        self.read: dict[int, int | tuple[int, ...]] = {}
        # Per core, by id of its scope, for each of its accesses in program
        # order, the kernel calls it makes since the access before, each its
        # callee and operands (``_called``).
        self.called: dict[int, list[tuple[tuple[str, tuple[int | None, ...]], ...]]] = (
            {}
        )
        # Each transfer a sequence sizes per call by a value of its own choosing
        # (not a lane's declared length), as it issues them.
        issued: list[SizedTransfer] = []
        # Each transfer a step's own sequence sizes per call (``settling``).
        self.issued = issued
        part = {i: frozenset([i]) for i in range(len(self.recorded))}
        for p, c in [(p, c) for c, (p, _) in spliced_into.items()] + [
            (p, c) for _, p, c in relayed
        ]:
            merged = part[p] | part[c]
            for j in merged:
                part[j] = merged
        for group in sorted(set(part.values()), key=min):
            steps = sorted(group)
            arrays = {j: self.recorded[j][0] for j in steps}
            # A lane pinned to shim channels its build places itself (a
            # DmaEndpoint) on an edge or an inflow kept on chip, in a call or
            # across calls, waits; one only the host reads or writes, like one
            # over a flow it routes itself, carries no edge's objects, and the
            # analysis leaves it out (below).
            on_chip = {
                end
                for e, p, c in self.wired
                if e.kind is not EdgeKind.DDR
                for end in ((p, e.output), (c, e.input))
            } | {(c, i.input) for i, c in self.fed}
            pinned = [
                (type(arrays[j].op).__name__, b.name, type(h).__name__)
                for j in steps
                for b in arrays[j].op.buffers
                if b.streamed and (j, b.name) in on_chip
                for h in b.lane_handles
                if isinstance(h, DmaEndpoint)
            ]
            if pinned:
                raise PinnedLane(
                    f"{pinned[0][0]}.{pinned[0][1]} moves over a {pinned[0][2]} its "
                    f"build places itself, no object fifo; analysing it is not "
                    f"modelled yet"
                )
            owner = {id(w): j for j in steps for w in arrays[j].workers}
            for c, (p, made) in spliced_into.items():
                if c in group:
                    staged = [stage.workers[0] for _, stage in made.cores]
                    arrays[p].workers += staged
                    owner |= {id(w): c for w in staged}
            if len(steps) == 1 and steps[0] in held:
                alone = held[steps[0]]
                try:
                    module, resolved, sized_alone = alone.resolve(device)
                except Exception:
                    # Its array may be half-resolved: the next derivation of
                    # this key builds fresh rather than retrying it.
                    designs.drop(alone)
                    raise
                issued += sized_alone
            else:
                listened = sized_transfers.set(issued)
                try:
                    with set_current_device(device), record() as resolved:
                        for e, p, c in relayed:
                            if p not in group:
                                continue
                            (sink,) = [
                                b for b in arrays[c].op.buffers if b.name == e.input
                            ]
                            pairs = cascade_cores(
                                e,
                                arrays[p],
                                spliced_into[p][1] if p in spliced_into else None,
                                spliced_into[c][1] if c in spliced_into else None,
                                sink,
                                {},
                                {},
                            )
                            arrays[steps[0]].workers += [
                                w for pair in pairs for w in pair
                            ]
                        if len(steps) == 1:
                            module = arrays[steps[0]].program().resolve_program()
                        else:
                            configured = configuration(
                                "analysed",
                                {str(j): arrays[j] for j in steps},
                                steps=[str(j) for j in steps],
                                fuse=True,
                            )
                            module = Program.compose(
                                [configured], entry=configured.runtimes[0]
                            ).resolve_program()
                finally:
                    sized_transfers.reset(listened)
            self.modules.append(module)
            noted = _Noted(words)
            self._read_trips(module, resolved.cores, noted)
            self.reads |= noted.asked
            # A spliced step's host operands move along its producer's lanes:
            # their transfers are its own. A buffer any of whose lanes is no
            # fifo has none, as below.
            fifo_step = {
                h.object_fifo: j
                for j in steps
                for b in arrays[j].op.buffers
                if b.streamed
                and all(
                    isinstance(h, ObjectFifoHandle) for h in b.lane_handles or [None]
                )
                for h in b.lane_handles
            }
            for core in resolved.cores:
                if id(core.owner) in owner:
                    self.recorded[owner[id(core.owner)]][1].cores.append(core)
            for transfer in resolved.transfers:
                step = fifo_step.get(transfer.fifo, steps[0])
                self.recorded[step][1].transfers.append(transfer)
            self.recorded[steps[0]][1].links.extend(resolved.links)
        ends = {e: (p, c) for e, p, c in self.wired}
        for e, j in self.read_through.items():
            if e in self.dissolved:
                recorded = self.recorded[j][1]
                recorded.cores.clear()
                recorded.links.clear()
                recorded.transfers.clear()
            # Its neighbour's lanes land through its walk as the build moves them.
            p, c = ends[e]
            neighbour, name = (p, e.output) if j == c else (c, e.input)
            (moved,) = [
                b for b in self.recorded[neighbour][0].op.buffers if b.name == name
            ]
            through = self.recorded[j][0].op.moved_through(moved)
            assert through is not None, "dissolves() found it moved through"
            moved.landing(through, device)
            self.through[e] = through
        # A restaged joined output's join and drain are not built: its cores'
        # fifos are read on chip.
        for i, name in restaged_cores:
            array, recorded = self.recorded[i]
            made = next(b for b in array.op.buffers if b.name == name)
            if made.join is None:
                continue
            cores = set(self.per_core[(i, name)])
            recorded.links[:] = [
                link
                for link in recorded.links
                if not any(h.object_fifo in cores for h in link.srcs)
            ]
            recorded.transfers[:] = [
                t for t in recorded.transfers if t.fifo not in made.lane_fifos
            ]
        self.carried = set(recording.feedback) | {
            h.ref().root for _, h in recording.states.values()
        }
        self.objects: dict[ObjectFifo, int] = {}
        self.lanes: list[dict[str, list[ObjectFifo]]] = []
        self.obj_elements: list[dict[str, int]] = []
        with set_current_device(device):
            for op, (array, recorded), (bound, extents) in zip(
                self.ops, self.recorded, bindings, strict=True
            ):
                lanes: dict[str, list[ObjectFifo]] = {}
                obj_elements: dict[str, int] = {}
                # Per fifo, the elements each transfer its lane's per-call length
                # sizes moves this call, in order.
                sized: dict[ObjectFifo, list[int]] = {}
                per_call = any(t.elements is None for t in recorded.transfers)
                for b in array.op.buffers:
                    # A lane pinned to a shim channel or a route is no fifo.
                    if not b.streamed or not all(
                        isinstance(h, ObjectFifoHandle)
                        for h in b.lane_handles or [None]
                    ):
                        continue
                    lanes[b.name] = [h.object_fifo for h in b.lane_handles]
                    obj_elements[b.name] = math.prod(b.obj_shape)
                    # One its own sequence moves under a bound, in no declared
                    # order, is sized by the words it issues (below), or waits.
                    try:
                        described = b.transfers(device) if per_call else []
                    except (Undescribed, ValueError):
                        described = []
                    for lane, tap, length, unit in described:
                        if length is None:
                            continue
                        tiles = (
                            self._evaluate(recording, bound[length.name])
                            if length.name in bound
                            else op.derived_at(length.name, **extents)
                        )
                        self.reads.add(length.symbol)
                        # The length is each of the descriptor's iterations'.
                        _, sizes, _ = shim_dims(tap)
                        iterations, *_ = concrete(sizes, tap)
                        sized.setdefault(lanes[b.name][lane], []).append(
                            tiles * unit * iterations
                        )
                # A sequence of its own sizes its transfers by values it names.
                declared = set(sized)
                own = {f for fifos in lanes.values() for f in fifos}
                for transfer in issued:
                    fifo = transfer.fifo
                    if fifo not in own or fifo in declared:
                        continue
                    elements = transfer.elements(words)
                    self.reads |= {
                        v.symbol
                        for v in (transfer.length, transfer.repeat)
                        if v is not None
                    }
                    if elements is not None:
                        sized.setdefault(fifo, []).append(elements)
                # A lane's transfers stream into its objects in turn, one transfer
                # finishing the object the one before began.
                moved: dict[ObjectFifo, int] = {}
                for transfer in recorded.transfers:
                    fifo = transfer.fifo
                    elements = transfer.elements
                    if elements is None and sized.get(fifo):
                        elements = sized[fifo].pop(0)
                    if elements is None:
                        site = transfer.site
                        raise NotImplementedError(
                            f"{type(array.op).__name__}'s {transfer.kind} of "
                            f"{fifo.name} is sized per call"
                            + (f" ({site.filename}:{site.line})" if site else "")
                            + " other than by a lane's length; analysing it is not "
                            "modelled yet"
                        )
                    moved[fifo] = moved.get(fifo, 0) + elements
                self.objects.update(
                    {
                        f: -(-elements // math.prod(f.shape))
                        for f, elements in moved.items()
                    }
                )
                self.lanes.append(lanes)
                self.obj_elements.append(obj_elements)
                self._through_links(recorded.links)
        # A joined output's core fifos each move their share of what the lane
        # they join into would drain (``Operand.moved_per_lane``), from their
        # offset to the next, whatever reads them instead.
        for i, (array, _) in enumerate(self.recorded):
            for b in array.op.buffers:
                if (i, b.name) in self.per_core and b.join is not None:
                    each = b.moved_per_lane(self.device)
                    per_object = math.prod(b.obj_shape)
                    ends = sorted([*b.join.offsets, per_object])
                    for lane, fifos in enumerate(b.core_fifos):
                        objects = -(-each.get(lane, 0) // per_object)
                        for f, at in zip(fifos, b.join.offsets, strict=True):
                            share = min(e for e in ends if e > at) - at
                            self.objects.setdefault(
                                f, objects * share // math.prod(f.shape)
                            )
        self.links = [link for _, recorded in self.recorded for link in recorded.links]
        self._through_links(self.links)

    def _step_phases(self) -> list[int] | None:
        """Return each of the region's steps' phase as the build's phased fusion groups them (``compose.phases``).

        A region without chosen phases, a DDR edge or a step reading what
        another writes to host memory runs in one. None where the composer
        does not build the fusion (a carry or an inflow it refuses, which the
        analysis names itself, or a match not its own) or group its steps yet.

        Raises:
            Unschedulable: Its edges' demands contradict, so it runs in no
                phases (``compose.phases``).
        """
        if (
            self.region.phases is None
            and not any(e.kind is EdgeKind.DDR for e in self.region.edges)
            and not self.recording.memory_waits(self.match, self.region.edges)
        ):
            return [0] * len(self.match)
        # Composed at the match analysed alone, not at every match of its shape.
        entry = Entry(self.region)
        matches = self.recording.occurrences(entry)
        if self.match not in matches:
            return None
        at = matches.index(self.match)
        alone = Profile()
        alone.add_entry(
            dataclasses.replace(
                entry, scope=dataclasses.replace(entry.scope, occurrences=(at,))
            )
        )
        ops = {s: array.op for s, (array, _) in zip(self.match, self.recorded)}
        try:
            with set_current_device(self.device):
                _, fused = composed(self.recording, alone)
        except (NotImplementedError, ValueError):
            return None
        grouping = [f for f in fused if set(f.steps) == set(self.match)]
        if not grouping:
            # One step composes as no fusion: it runs alone, in one phase.
            return [0] * len(self.match) if len(self.match) == 1 else None
        (fusion,) = grouping
        try:
            with set_current_device(self.device):
                step = compose.phases(fusion, ops)
        except NotImplementedError:
            return None
        return [step[s] for s in self.match]

    def _actor_phases(
        self,
        grouped: Sequence[int] | None,
        of_step: Sequence[int],
        channels: Sequence[Channel],
        events: Sequence[Sequence[Event]],
        hosted: Collection[int],
        makers: Sequence[Sequence[int]],
    ) -> list[list[int]] | None:
        """Return each actor's accesses' phases, their steps' phases ``grouped`` (``_step_phases``), or None where the composer does not group the steps.

        A core's or memtile link's access is its step's (``makers``, the core
        or link each access is of), so a core running steps of two phases
        takes each step's in its phase. Any other actor runs in one phase,
        read off the accesses at its channels' other ends: a host stream the
        analysis adds (``hosted``) in that of the accesses it writes to, or,
        writing to none, of those it reads from, as its sequence issues it;
        a memtile restaging an edge in that of the accesses it reads from: no
        sequence issues its links, so it runs once they write.
        """
        if grouped is None:
            return None
        phase = {
            a: [grouped[of_step[m]] for m in makers[a]] for a in range(len(of_step))
        }
        while len(phase) < len(events):
            known = dict(phase)
            for a in range(len(events)):
                if a in known:
                    continue
                # The phases of the accesses at each channel's other end, by
                # whether it writes to this actor; None where not yet known.
                ends = [
                    (
                        c.consumer == a,
                        (
                            None
                            if b not in known
                            else [
                                q
                                for ev, q in zip(events[b], known[b], strict=True)
                                if ev.channel == e
                            ]
                        ),
                    )
                    for e, c in enumerate(channels)
                    if a in (c.producer, c.consumer)
                    for b in (c.producer if c.consumer == a else c.consumer,)
                ]
                writers = [qs for into, qs in ends if into]
                readers = [qs for into, qs in ends if not into]
                if a not in hosted:
                    if writers and None not in writers:
                        one = max((q for qs in writers for q in qs), default=0)
                        phase[a] = [one] * len(events[a])
                elif readers and None not in readers:
                    one = min((q for qs in readers for q in qs), default=0)
                    phase[a] = [one] * len(events[a])
                elif not readers and writers and None not in writers:
                    one = max((q for qs in writers for q in qs), default=0)
                    phase[a] = [one] * len(events[a])
            if phase == known:
                return None
        return [phase[a] for a in range(len(events))]

    def _evaluate(self, recording: Recording, expression: Any) -> int:
        """Return graph ``expression`` at this call: its value as the call gives it, else the largest every limit of the recording on it admits.

        Raises:
            Unbounded: The call does not give the value and no limit of the
                recording bounds it.
            ValueError: The limits admit none (``Recording.value_range``).
        """
        name = expression.value.name
        if name not in self.values:
            admitted = recording.value_range(name)
            if admitted is None:
                raise Unbounded(
                    f"{recording.name}: the call does not give {name}, and no limit "
                    f"of the recording bounds it"
                )
            self.values[name] = admitted[1]
        return expression.evaluate(self.values)

    def segments(self, name: str, lo: int, hi: int) -> list[int] | None:
        """Return the first value of ``name`` of each run of ``[lo, hi]`` over which every word the analysis reads stays one (``reads``).

        The analysis reads the call's values only through those words: each
        lane's objects and each loop's trips, so it is one analysis a run.
        Each word is a form of one graph value (``forms``), its changes
        read off it (``changes``).

        Returns:
            The values, in order; None where a word read is no such form, or
            past ``BALANCED_POINTS`` runs.
        """
        starts = {lo}
        for symbol in sorted(self.reads):
            if symbol not in self.forms:
                continue  # no word of the call's: the same at every value
            form = self.forms[symbol]
            if form is None:
                return None
            if isinstance(form, int) or form.value.name != name:
                continue
            found = changes(form, lo, hi, BALANCED_POINTS)
            if found is None:
                return None
            starts.update(found)
            if len(starts) > BALANCED_POINTS:
                return None
        return sorted(starts)

    def balanced_at(self, name: str, lo: int, hi: int) -> list[int] | None:
        """Return the values of ``name`` in ``[lo, hi]`` at which a region's balance holds it at every one.

        What a call moves varies with ``name`` only through its steps' per-call
        words and the objects each lane a word sizes moves, each a step function
        of it: past its first ``s`` values, ``f(n + p) - f(n)`` is constant for
        some ``p``, both read off the function's own values (where its
        differences settle into repeating, and their period), the pair taking
        the fewest analyses. With ``S`` the most values any takes to settle and
        ``L`` the least common multiple of every such ``p``, past the first
        ``S`` a count an edge's two ends move differs by a polynomial in ``k``
        on each class ``r + kL``, of degree two at most where two of a call's
        varying counts multiply (a loop's trips by the objects in it): the
        analysis at the first ``S`` values, then at three of each class's, ``L``
        at each end of what is left and ``L`` from its middle, holds every
        value. The whole range where that is no fewer.

        Returns:
            The values, in order; None where more than ``BALANCED_POINTS``.
        """
        start, period = self.settling(name, lo, hi)
        size = hi - start + 1
        if 3 * period >= size:
            points = list(range(lo, hi + 1))
        else:
            middle = start + (size // 2 // period) * period
            points = sorted(
                {
                    *range(lo, start + period),
                    *range(middle, middle + period),
                    *range(hi - period + 1, hi + 1),
                }
            )
        return points if len(points) <= BALANCED_POINTS else None

    def settling(self, name: str, lo: int, hi: int) -> tuple[int, int]:
        """Return where what a call moves settles over ``name`` in ``[lo, hi]`` and its period there (``balanced_at``).

        Past ``hi`` where the words cannot be read at some value: every value
        is then its own.
        """
        others = {k: v for k, v in self.values.items() if k != name}
        series: list[list[int]] = []
        for s, op, (array, _) in zip(self.match, self.ops, self.recorded):
            bound = {
                b.member.name: b.expression
                for b in self.recording.bindings
                if b.op is self.recording.steps[s].op
            }
            if not any(e.value.name == name for e in bound.values()):
                continue
            # What no value changes, read once: each transfer its own sequence
            # moves in no declared order follows the words; each its own
            # sequence sizes per call, in objects of its fifo, a unit that is
            # no whole number of them setting a longer period.
            lengths: list[tuple[str, int, int]] = []
            for b in array.op.buffers:
                if not b.streamed or not b.lane_handles:
                    continue
                try:
                    described = b.transfers(self.device)
                except (Undescribed, ValueError):
                    described = []
                lengths += [
                    (length.name, unit, math.prod(b.obj_shape))
                    for _, _, length, unit in described
                    if length is not None
                ]
            # A word's symbol names the device it is written on.
            with set_current_device(self.device):
                symbol = {v.name: v.symbol for v in op.values}
            own = {
                h.object_fifo
                for b in array.op.buffers
                for h in b.lane_handles or ()
                if isinstance(h, ObjectFifoHandle)
            }
            issued = [t for t in self.issued if t.fifo in own]
            rows: list[list[int]] = []
            for n in range(lo, hi + 1):
                values = {**others, name: n}
                try:
                    extents = {e: bound[e].evaluate(values) for e in op.bound_extents}
                    words = {
                        v.name: (
                            bound[v.name].evaluate(values)
                            if v.name in bound
                            else op.derived_at(v.name, **extents)
                        )
                        for v in op.values
                        if v.name in bound or v.derive is not None
                    }
                except (ValueError, TypeError):
                    return hi + 1, 1  # no settling read: every value
                row = [words[k] for k in sorted(words)]
                row += [
                    -(-words[length] * unit // per_object)
                    for length, unit, per_object in lengths
                    if length in words
                ]
                symbols = {symbol[k]: w for k, w in words.items()}
                for transfer in issued:
                    with set_current_device(self.device):
                        elements = transfer.elements(symbols)
                    if elements is not None:
                        row.append(-(-elements // math.prod(transfer.fifo.shape)))
                rows.append(row)
            series += [list(column) for column in zip(*rows)]
        settled, period = 0, 1
        for values in series:
            steps = np.diff(values)
            # Per p, the s past which steps[i] == steps[i + p]: one past their
            # last difference. p = len(steps) always holds, from s = 0.
            found = [(0, max(len(steps), 1))]
            for p in range(1, min(len(steps), BALANCED_POINTS // 3) + 1):
                differ = np.flatnonzero(steps[:-p] != steps[p:])
                found.append((int(differ[-1]) + 1 if len(differ) else 0, p))
            s, p = min(found, key=lambda sp: sp[0] + 3 * sp[1])
            settled, period = max(settled, s), math.lcm(period, p)
        return lo + settled, period

    def _read_trips(
        self, module: ir.Module, cores: Sequence[Scope], words: Mapping[str, int]
    ) -> None:
        """Note each loop of ``cores`` whose bounds ``module`` computes from words the call fixes: its trips, by ``id`` of its scope.

        The program's cores are the recorded ones in order, and each core's
        ``scf.for`` ops, in order, its ``for`` scopes, each at its scope's
        source line; a core where they differ is not read. A bound is
        followed back through ``arith`` to constants, the words its
        sequence writes to a buffer (``aiex.npu.rtp_write``), the
        scratchpad parameters ``words`` gives (``Value.symbol``), and the
        indices of the loops around it: a loop inside another is read at
        each of its entries, its trips one count where every entry runs
        alike, else one an entry, in program order. A core whose loops are
        all read and that calls a kernel notes too, for each of its accesses,
        the calls it makes since the access before, their operands read off
        the call's words (``_called``), by ``id`` of its scope: the trace's
        accesses, matched by kind and fifo in order.
        """
        written = self._written(module, words)
        programs: list[list[ir.Operation]] = []
        bodies: list[ir.Operation] = []
        # Per core, whether it calls a kernel.
        calling = []
        stack = [module.operation]
        while stack:
            operation = stack.pop()
            if operation.name == "aie.core":
                programs.append([])
                bodies.append(operation)
                calling.append(False)
            elif operation.name == "scf.for" and programs:
                programs[-1].append(operation)
            elif operation.name == "func.call" and programs:
                calling[-1] = True
            stack += reversed(
                [
                    inner.operation
                    for region in operation.regions
                    for block in region.blocks
                    for inner in block.operations
                ]
            )
        if len(programs) != len(cores):
            return
        for core, loops, body, calls in zip(cores, programs, bodies, calling):
            scopes: list[Scope] = []
            nested = [core]
            while nested:
                scope = nested.pop()
                if scope is not core and scope.kind == "for":
                    scopes.append(scope)
                nested += reversed([n for n in scope.body if isinstance(n, Scope)])
            if len(scopes) != len(loops) or any(
                scope.site is None
                or f'"{scope.site.filename}":{scope.site.line}:'
                not in str(loop.location)
                for scope, loop in zip(scopes, loops)
            ):
                continue
            # Each loop's enclosing loop, by its place in pre-order.
            enclosing: list[int | None] = []
            for loop in loops:
                parent = loop.parent.operation
                while parent.name not in ("scf.for", "aie.core"):
                    parent = parent.parent.operation
                enclosing.append(
                    next(
                        (k for k, other in enumerate(loops) if other == parent),
                        None,
                    )
                )
            # Each loop's entries in program order, by the indices and the
            # carried values (``iter_args``) of the loops around it: built only
            # for a loop whose bound reads one, and for the loops around it.
            entries: dict[int, list[tuple[tuple[ir.Value, int | None], ...]] | None]
            entries = {}
            # Per loop, what reading its entries' spans did not evaluate
            # (``_word``'s ``missing``), and each carried value of the loop
            # around it its entries read unknown, with why.
            spanned: dict[int, list[str]] = {}
            unknown: dict[int, list[tuple[ir.Value, str]]] = {}
            for k, (scope, loop) in enumerate(zip(scopes, loops)):
                # A bound no loop index moves is read once.
                bounds = [
                    Derivation._word(v, written, words) for v in loop.operands[:3]
                ]
                if None not in bounds:
                    self.read[id(scope)] = len(range(*bounds))
                    continue
                around = []
                outer = enclosing[k]
                while outer is not None:
                    around.append(outer)
                    outer = enclosing[outer]
                carried = [
                    a for o in around for a in loops[o].regions[0].blocks[0].arguments
                ]
                reads, stack = False, list(loop.operands[:3])
                while stack and not reads:
                    value = stack.pop()
                    reads = any(ir.Value.__eq__(a, value) is True for a in carried)
                    if isinstance(value.owner, ir.OpView):
                        stack += list(value.owner.operation.operands)
                # One no index moves is solved from the objects it moves.
                if not reads:
                    continue
                for o in [*reversed(around), k]:
                    if o in entries:
                        continue
                    outer = enclosing[o]
                    spanned[o], unknown[o] = [], []
                    at: list[tuple[tuple[ir.Value, int | None], ...]] | None = [()]
                    if outer is not None and entries[outer] is None:
                        at = None
                    elif outer is not None:
                        block = loops[outer].regions[0].blocks[0]
                        index, *args = block.arguments
                        (step,) = [op for op in block.operations][-1:]
                        at = []
                        for env in entries[outer]:
                            spans = [
                                Derivation._word(v, written, words, env, spanned[o])
                                for v in loops[outer].operands[:3]
                            ]
                            if None in spans:
                                at = None
                                break
                            # Each trip's carried values: the loop's own at the
                            # first, then what the trip before yields.
                            given, made = list(loops[outer].operands[3:]), env
                            for i in range(*spans):
                                held = []
                                for a, v in zip(args, given):
                                    why: list[str] = []
                                    held.append(
                                        Derivation._word(v, written, words, made, why)
                                    )
                                    unknown[o] += [(a, w) for w in why]
                                trip = (*env, (index, i), *zip(args, held))
                                at.append(trip)
                                given, made = list(step.operation.operands), trip
                    entries[o] = at
                trips: list[int] = []
                missing: list[str] = []
                for env in entries[k] or ():
                    bounds = [
                        Derivation._word(v, written, words, env, missing)
                        for v in loop.operands[:3]
                    ]
                    if None in bounds:
                        break
                    trips.append(len(range(*bounds)))
                # Solved as one count for every entry, it could settle wrongly.
                if entries[k] is None or len(trips) < len(entries[k]):
                    # Its causes: what the bound and the spans around it read,
                    # through each carried value to what starts and yields it.
                    read: list[ir.Value] = []
                    stack = [
                        *loop.operands[:3],
                        *(v for o in around for v in loops[o].operands[:3]),
                    ]
                    while stack:
                        value = stack.pop()
                        if any(ir.Value.__eq__(r, value) is True for r in read):
                            continue
                        read.append(value)
                        if isinstance(value.owner, ir.OpView):
                            stack += list(value.owner.operation.operands)
                        for o in around:
                            block = loops[o].regions[0].blocks[0]
                            _, *args = block.arguments
                            (step,) = [op for op in block.operations][-1:]
                            stack += [
                                v
                                for j, a in enumerate(args)
                                if ir.Value.__eq__(a, value) is True
                                for v in (
                                    loops[o].operands[3 + j],
                                    step.operation.operands[j],
                                )
                            ]
                    for o in [*reversed(around), k]:
                        missing += spanned[o] + [
                            w
                            for a, w in unknown[o]
                            if any(ir.Value.__eq__(a, r) is True for r in read)
                        ]
                    why = (
                        f"through {'; '.join(dict.fromkeys(missing))}"
                        if missing
                        else "at entries whose counts the program does not fix"
                    )
                    raise NotImplementedError(
                        f"the loop at {scope.site.filename}:{scope.site.line} "
                        f"reads the index or a carried value of a loop around "
                        f"it {why}: analysing it is not modelled yet"
                    )
                # One count where every entry runs alike, else one an entry.
                self.read[id(scope)] = (
                    trips[0] if len(set(trips)) == 1 else tuple(trips)
                )
            if not calls or any(id(scope) not in self.read for scope in scopes):
                continue
            # Each access and call in program order: (kind, fifo or callee,
            # the call's operands).
            accesses: list[tuple[str, str, tuple[int | None, ...]]] = []
            if not self._called(body, written, words, (), accesses) or [
                (kind, name) for kind, name, _ in accesses if kind != "call"
            ] != [(a.kind, a.fifo.name) for a in self._events(core.body, self.read)]:
                continue
            spans: list[tuple[tuple[str, tuple[int | None, ...]], ...]] = []
            since: list[tuple[str, tuple[int | None, ...]]] = []
            for kind, name, operands in accesses:
                if kind == "call":
                    since.append((name, operands))
                else:
                    spans.append(tuple(since))
                    since = []
            # Calls after its last access are made with it, as a call's are.
            if spans:
                spans[-1] += tuple(since)
            self.called[id(core)] = spans

    def _called(
        self,
        operation: ir.Operation,
        written: Mapping[tuple[str, int | None], int | None],
        words: Mapping[str, int],
        env: tuple[tuple[ir.Value, int], ...],
        accesses: list[tuple[str, str, tuple[int | None, ...]]],
    ) -> bool:
        """Note each objectFIFO access and kernel call ``operation`` makes, in program order, loops unrolled.

        Args:
            operation: An op of a core's program.
            written: The words the sequence writes to a buffer (``_word``).
            words: The scratchpad parameters' words (``_word``).
            env: The indices of the loops around it at this trip (``_word``).
            accesses: Where each is noted: an access's kind (``"acquire"``
                or ``"release"``) and fifo, or ``"call"``, its callee and its
                operands, each None where not read off the call's words.

        Returns:
            Whether every loop's bounds and branch are read.
        """
        name = operation.name
        if name in ("aie.objectfifo.acquire", "aie.objectfifo.release"):
            fifo = ir.FlatSymbolRefAttr(operation.attributes["objFifo_name"]).value
            accesses.append((name.rsplit(".", 1)[1], fifo, ()))
            return True
        if name == "func.call":
            callee = ir.FlatSymbolRefAttr(operation.attributes["callee"]).value
            accesses.append(
                (
                    "call",
                    callee,
                    tuple(
                        Derivation._word(v, written, words, env)
                        for v in operation.operands
                    ),
                )
            )
            return True
        if name == "scf.if":
            return False
        # Only what accesses a fifo, calls a kernel or nests either is walked.
        inner = [
            op.operation
            for region in operation.regions
            for block in region.blocks
            for op in block.operations
            if op.operation.name
            in ("aie.objectfifo.acquire", "aie.objectfifo.release", "func.call")
            or len(op.operation.regions)
        ]
        if name != "scf.for":
            return all(self._called(op, written, words, env, accesses) for op in inner)
        bounds = [
            Derivation._word(v, written, words, env) for v in operation.operands[:3]
        ]
        if None in bounds:
            return False
        index = operation.regions[0].blocks[0].arguments[0]
        trips = range(*bounds)
        # Where nothing inside reads its index, each trip notes what the first
        # does: noted once and repeated.
        if len(trips) > 1 and not any(Derivation._reads(op, index) for op in inner):
            first = len(accesses)
            if not all(
                self._called(op, written, words, (*env, (index, trips[0])), accesses)
                for op in inner
            ):
                return False
            accesses += accesses[first:] * (len(trips) - 1)
            return True
        return all(
            self._called(op, written, words, (*env, (index, trip)), accesses)
            for trip in trips
            for op in inner
        )

    @staticmethod
    def _reads(operation: ir.Operation, index: ir.Value) -> bool:
        """Return whether an operand of ``operation`` or of an op nested in it is computed from ``index``, through every operand (more than ``_word`` reads)."""
        ops = [operation]
        seen: set[ir.Operation] = set()
        while ops:
            op = ops.pop()
            if op in seen:
                continue
            seen.add(op)
            for value in op.operands:
                # The values' own identity: an arith value's == builds a comparison.
                if ir.Value.__eq__(value, index) is True:
                    return True
                if isinstance(value.owner, ir.OpView):
                    ops.append(value.owner.operation)
            ops += [
                inner.operation
                for region in op.regions
                for block in region.blocks
                for inner in block.operations
            ]
        return False

    @staticmethod
    def _written(
        module: ir.Module, words: Mapping[str, int]
    ) -> dict[tuple[str, int | None], int | None]:
        """Return the words ``module``'s sequence writes into named buffers (``aiex.npu.rtp_write``), by buffer and index.

        A buffer some op uses other than to load from (a store, a kernel
        call, a view, a DMA) is under index None: no word of it is known. A
        word the sequence writes twice differently is None.
        """
        written: dict[tuple[str, int | None], int | None] = {}
        stack = [module.operation]
        while stack:
            operation = stack.pop()
            if (
                operation.name == "aie.buffer"
                and "sym_name" in operation.attributes
                and any(
                    use.owner.operation.name != "memref.load"
                    for use in operation.result.uses
                )
            ):
                sym = ir.StringAttr(operation.attributes["sym_name"]).value
                written[(sym, None)] = None
            elif operation.name == "aiex.npu.rtp_write":
                key = (
                    ir.FlatSymbolRefAttr(operation.attributes["buffer"]).value,
                    ir.IntegerAttr(operation.attributes["index"]).value,
                )
                value = Derivation._word(operation.operands[0], {}, words)
                written[key] = value if written.get(key, value) == value else None
            stack += reversed(
                [
                    inner.operation
                    for region in operation.regions
                    for block in region.blocks
                    for inner in block.operations
                ]
            )
        return written

    @staticmethod
    def _word(
        value: ir.Value,
        written: Mapping[tuple[str, int | None], int | None],
        words: Mapping[str, int],
        env: Sequence[tuple[ir.Value, int | None]] = (),
        missing: list[str] | None = None,
    ) -> int | None:
        """Return ``value`` at this call as the program computes it, None where a word it reads is not known.

        A word is its type's width of bits, read signed (an index as 64): an
        op reads its operands signed, or unsigned where it is an unsigned op,
        and wraps its result to its own width; a division by zero, a signed
        one past its range or a shift past its width is poison, None. A
        buffer's word is what the sequence writes there (``_written``), else,
        where nothing but loads uses the buffer, its integer initial value (a
        core's own constant, as ProjectionGEMM's column).

        Args:
            value: The value.
            written: The words the sequence writes to a buffer.
            words: The scratchpad parameters' words, by symbol.
            env: The loops' indices and carried values it may read: each and
                its value at this entry, None where not known.
            missing: Where each op the analysis does not evaluate, or whose
                result is poison, is noted with why.
        """
        # The values' own identity: an arith value's == builds a comparison.
        given = [i for index, i in env if ir.Value.__eq__(index, value) is True]
        if given:
            return given[0]
        owner = value.owner
        if not isinstance(owner, ir.OpView):
            return None  # a block argument: another loop's index
        operation = owner.operation
        name = operation.name
        out = _bits(operation.results[0].type) if len(operation.results) == 1 else None
        if name == "arith.constant":
            attribute = operation.attributes["value"]
            # An i1 true is all its one bit set: -1, read signed.
            if isinstance(attribute, ir.BoolAttr):
                return -1 if attribute.value else 0
            if not isinstance(attribute, ir.IntegerAttr):
                return None
            return _wrapped(attribute.value, out)
        if name == "aiex.read_scratchpad_parameter":
            word = words.get(
                ir.FlatSymbolRefAttr(operation.attributes["parameter"]).value
            )
            return None if word is None else _wrapped(word, out)
        if name == "memref.load":
            buffer = operation.operands[0].owner
            # An unnamed buffer holds no word the sequence writes.
            if (
                not isinstance(buffer, ir.OpView)
                or buffer.operation.name != "aie.buffer"
                or "sym_name" not in buffer.operation.attributes
            ):
                return None
            index = [
                Derivation._word(v, written, words, env, missing)
                for v in operation.operands[1:]
            ]
            if len(index) != 1 or index[0] is None:
                return None
            attributes = buffer.operation.attributes
            sym = ir.StringAttr(attributes["sym_name"]).value
            held = (
                attributes["initial_value"] if "initial_value" in attributes else None
            )
            if (sym, index[0]) in written or (sym, None) in written:
                word = written.get((sym, index[0]))
            elif isinstance(held, ir.DenseIntElementsAttr) and 0 <= index[0] < len(
                held
            ):
                word = int(held[index[0]])
            else:
                word = None
            return None if word is None else _wrapped(word, out)
        args = [
            Derivation._word(v, written, words, env, missing)
            for v in operation.operands
        ]
        if None in args:
            return None
        widths = [_bits(v.type) for v in operation.operands]
        # Each operand's bits read unsigned, as an unsigned op reads them.
        bits = [_wrapped(a, w, signed=False) for a, w in zip(args, widths)]
        if name in ("arith.index_cast", "arith.extsi", "arith.trunci"):
            result = args[0]
        elif name in ("arith.index_castui", "arith.extui"):
            result = bits[0]
        elif name == "arith.addi":
            result = args[0] + args[1]
        elif name == "arith.subi":
            result = args[0] - args[1]
        elif name == "arith.muli":
            result = args[0] * args[1]
        elif name in (
            "arith.divsi",
            "arith.divui",
            "arith.ceildivsi",
            "arith.ceildivui",
            "arith.floordivsi",
            "arith.remsi",
            "arith.remui",
        ) and (
            args[1] == 0
            # The least signed word over -1 overflows.
            or name.endswith("si")
            and args[1] == -1
            and args[0] == -(1 << (widths[0] - 1))
        ):
            if missing is not None:
                why = (
                    "a division by zero"
                    if args[1] == 0
                    else "a signed division overflow"
                )
                missing.append(f"{name}, {why}")
            return None
        elif name == "arith.divsi":
            quotient = abs(args[0]) // abs(args[1])
            result = quotient if (args[0] < 0) == (args[1] < 0) else -quotient
        elif name == "arith.divui":
            result = bits[0] // bits[1]
        elif name == "arith.ceildivsi":
            result = -(-args[0] // args[1])
        elif name == "arith.ceildivui":
            result = -(-bits[0] // bits[1])
        elif name == "arith.floordivsi":
            result = args[0] // args[1]
        elif name == "arith.remsi":
            remainder = abs(args[0]) % abs(args[1])
            result = -remainder if args[0] < 0 else remainder
        elif name == "arith.remui":
            result = bits[0] % bits[1]
        elif name in ("arith.minsi", "arith.maxsi"):
            result = (min if name.startswith("arith.min") else max)(args)
        elif name in ("arith.minui", "arith.maxui"):
            result = (min if name.startswith("arith.min") else max)(bits)
        elif name in ("arith.shli", "arith.shrsi", "arith.shrui"):
            if bits[1] >= widths[0]:
                if missing is not None:
                    missing.append(f"{name}, a shift past its width")
                return None
            result = (
                args[0] << bits[1]
                if name == "arith.shli"
                else args[0] >> bits[1] if name == "arith.shrsi" else bits[0] >> bits[1]
            )
        elif name == "arith.andi":
            result = args[0] & args[1]
        elif name == "arith.ori":
            result = args[0] | args[1]
        elif name == "arith.xori":
            result = args[0] ^ args[1]
        elif name == "arith.select":
            result = args[1] if args[0] else args[2]
        elif name == "arith.cmpi":
            predicate = ir.IntegerAttr(operation.attributes["predicate"]).value
            # arith's CmpIPredicate: eq, ne, slt, sle, sgt, sge, then ult,
            # ule, ugt, uge, which read the bits unsigned.
            a, b = bits if predicate >= 6 else args
            held = (a == b, a != b, a < b, a <= b, a > b, a >= b)[
                predicate if predicate < 6 else predicate - 4
            ]
            # i1's true, all its one bit set, reads -1 signed.
            result = -1 if held else 0
        else:
            if missing is not None:
                missing.append(f"{name}, which the analysis does not evaluate")
            return None
        return _wrapped(result, out)

    def _through_links(self, links: Sequence[ObjectFifoLink]) -> None:
        """Carry the objects a call moves across ``links``, from the fifos that know them to those that do not."""
        changed = True
        while changed:
            changed = False
            for link in links:
                srcs = [h.object_fifo for h in link.srcs]
                dsts = [h.object_fifo for h in link.dsts]
                if link.mode == ObjectFifoLinkMode.Time:
                    for side, other in ((dsts, srcs), (srcs, dsts)):
                        known = [self.objects[f] for f in other if f in self.objects]
                        if len(known) != len(other):
                            continue
                        each = known[0] // len(side) if len(other) == 1 else sum(known)
                        for f in side:
                            if f not in self.objects:
                                self.objects[f] = each
                                changed = True
                    continue
                one, many, shares = self._shares(link)
                if one in self.objects:
                    for f, share in zip(many, shares, strict=True):
                        moved = self.objects[one] * share
                        if f not in self.objects and not moved % math.prod(f.shape):
                            self.objects[f] = moved // math.prod(f.shape)
                            changed = True
                    continue
                for f, share in zip(many, shares, strict=True):
                    moved = self.objects.get(f, 0) * math.prod(f.shape)
                    if moved and not moved % share:
                        self.objects[one] = moved // share
                        changed = True
                        break

    @staticmethod
    def _shares(
        link: ObjectFifoLink,
    ) -> tuple[ObjectFifo, list[ObjectFifo], list[int]]:
        """Return a space link's one side, its many side, and the elements of each of the one side's objects each of the many takes.

        A join's sources, or a split's destinations, each take the share
        from its offset to the next (else its own object); a forward's one
        side is its larger end, whose object the other's take whole. A
        forward walking the stream of its input's objects (its ``to_stream``'s
        tensor several of them) sends each walk's outer count of its own
        objects a tensor of them, whatever part of each it moves.
        """
        srcs = [h.object_fifo for h in link.srcs]
        dsts = [h.object_fifo for h in link.dsts]
        if len(srcs) == len(dsts) == 1:
            walk, taken = dsts[0].to_stream, math.prod(srcs[0].shape)
            if walk is not None and math.prod(walk.tensor_dims) > taken:
                walked = math.prod(walk.tensor_dims) // taken
                return (
                    srcs[0],
                    dsts,
                    [math.prod(dsts[0].shape) * walk.sizes[0] // walked],
                )
            one, other = sorted((srcs[0], dsts[0]), key=lambda f: -math.prod(f.shape))
            return one, [other], [math.prod(one.shape)]
        one, many, offsets = (
            (dsts[0], srcs, link.src_offsets)
            if len(srcs) > 1
            else (srcs[0], dsts, link.dst_offsets)
        )
        if not offsets:
            return one, many, [math.prod(f.shape) for f in many]
        ends = sorted([*offsets, math.prod(one.shape)])
        return one, many, [min(e for e in ends if e > at) - at for at in offsets]

    def _trips(self, core: Scope) -> dict[int, int | tuple[int, ...]]:
        """Return each loop of ``core``'s trip count, by ``id`` of its scope, solved from the objects its fifos move.

        Each fifo whose objects a call moves is known gives one equation: its
        releases' counts, each times the runs of the loops it sits in, add
        to those objects. A loop with every bound an ``int`` is fixed, and so
        is one its program reads (``_read_trips``), one count an entry where
        its entries differ, whose runs are their sum; the rest are solved
        together, outermost first, each trying the values every equation it
        is in admits, so a loop no fifo is released in directly (GEMV's
        batches around its head tiles and rows) is still settled.

        Raises:
            NotImplementedError: A run-time branch or ``forever_``, or loops
                no assignment, or more than one, settles.
        """
        loops: list[Scope] = []
        releases: list[tuple[Access, tuple[Scope, ...]]] = []
        stack: list[tuple[Scope, tuple[Scope, ...]]] = [(core, ())]
        while stack:
            scope, outer = stack.pop()
            for node in reversed(scope.body):
                if isinstance(node, Scope):
                    if node.kind != "for":
                        where = (
                            f"{node.site.filename}:{node.site.line}"
                            if node.site
                            else "a core"
                        )
                        raise NotImplementedError(
                            f"a {node.kind} scope in a core (at {where}) is "
                            f"not modelled yet"
                        )
                    loops.append(node)
                    stack.append((node, outer + (node,)))
                elif node.kind == "release":
                    releases.append((node, outer))
        fixed = {
            id(loop): (
                len(range(*loop.owner))
                if loop.owner and all(isinstance(b, int) for b in loop.owner)
                else self.read[id(loop)]
            )
            for loop in loops
            if (loop.owner and all(isinstance(b, int) for b in loop.owner))
            or id(loop) in self.read
        }
        equations: list[tuple[int, list[tuple[int, tuple[int, ...]]]]] = [
            (
                self.objects[fifo],
                [
                    (a.count, tuple(id(s) for s in o))
                    for a, o in releases
                    if a.fifo is fifo
                ],
            )
            for fifo in {a.fifo for a, _ in releases}
            if fifo in self.objects
        ]
        free = [id(loop) for loop in loops if id(loop) not in fixed]

        def runs(path: Sequence[int], trips: Mapping[int, Any]) -> int:
            """Return how often the innermost loop of ``path`` runs its body: a loop read an entry at a time runs the sum of its entries'."""
            count = 1
            for s in path:
                t = trips[s]
                count = sum(t) if isinstance(t, tuple) else count * t
            return count

        found: list[dict[int, Any]] = []
        assigned: list[dict[int, Any]] = [dict(fixed)]
        while assigned and len(found) < 2:
            trips = assigned.pop()
            settled = [
                sum(c * runs(path, trips) for c, path in terms) == objects
                for objects, terms in equations
                if all(s in trips for _, path in terms for s in path)
            ]
            if not all(settled):
                continue
            unset = [s for s in free if s not in trips]
            if not unset:
                found.append(trips)
                continue
            loop = unset[0]
            values = None
            for objects, terms in equations:
                if {s for _, path in terms for s in path if s not in trips} != {loop}:
                    continue
                known = sum(
                    c * runs(path, trips) for c, path in terms if loop not in path
                )
                per = sum(
                    c * runs([s for s in path if s != loop], trips)
                    for c, path in terms
                    if loop in path
                )
                left = objects - known
                values = [left // per] if left > 0 and left % per == 0 else []
                break
            if values is None:
                bound = max((objects for objects, _ in equations), default=0)
                values = range(bound, 0, -1)
            assigned += [{**trips, loop: v} for v in values]
        if len(found) != 1:
            where = (
                f"{loops[0].site.filename}:{loops[0].site.line}"
                if loops and loops[0].site
                else "a core"
            )
            raise NotImplementedError(
                f"no fifo's objects settle the loop at {where}"
                if not found
                else f"the objects a call moves settle the loops at {where} more "
                f"than one way"
            )
        return found[0]

    def _all_trips(self) -> dict[int, dict[int, int | tuple[int, ...]]]:
        """Return every core's loop trip counts (``_trips``), by ``id`` of its scope.

        A core whose fifos no fill, drain or link settles waits on others: once
        a core's loops settle, the objects it releases on a fifo no transfer
        knows are what a call moves on it, so a core whose loops read it (a
        spliced stage reading its producer's tile) settles in turn.

        Raises:
            NotImplementedError: A core no other's objects settle (``_trips``).
        """
        cores = [core for _, recorded in self.recorded for core in recorded.cores]
        solved: dict[int, dict[int, int]] = {}
        while True:
            waiting: NotImplementedError | None = None
            settled = False
            for core in cores:
                if id(core) in solved:
                    continue
                try:
                    trips = self._trips(core)
                except NotImplementedError as e:
                    waiting = waiting or e
                    continue
                solved[id(core)] = trips
                settled = True
                released: dict[tuple[ObjectFifo, bool], int] = {}
                for a in self._events(core.body, trips):
                    if a.kind == "release":
                        key = (a.fifo, a.port == ObjectFifoPort.Produce)
                        released[key] = released.get(key, 0) + a.count
                for (fifo, produced), objects in released.items():
                    if fifo not in self.objects and (
                        produced or (fifo, True) not in released
                    ):
                        self.objects[fifo] = objects
            if waiting is None:
                return solved
            if not settled:
                raise waiting
            self._through_links(self.links)

    def _events(
        self,
        body: Sequence[Access | Scope],
        trips: Mapping[int, int | tuple[int, ...]],
        entered: dict[int, int] | None = None,
        alike: dict[int, bool] | None = None,
    ) -> list[Access]:
        """Return ``body``'s accesses in program order, each loop unrolled ``trips`` times.

        A loop read an entry at a time (``_read_trips``) runs its next
        entry's count each time it is entered (``entered``, by ``id`` of its
        scope); a loop every loop in which runs alike (``alike``, by ``id``
        of its scope, found once) repeats its body's accesses.
        """
        entered = {} if entered is None else entered
        alike = {} if alike is None else alike
        out: list[Access] = []
        for node in body:
            if not isinstance(node, Scope):
                out.append(node)
                continue
            t = trips[id(node)]
            if id(node) not in alike:
                nested = [n for n in node.body if isinstance(n, Scope)]
                same = True
                while nested and same:
                    inner = nested.pop()
                    same = not isinstance(trips[id(inner)], tuple)
                    nested += [n for n in inner.body if isinstance(n, Scope)]
                alike[id(node)] = same
            if isinstance(t, int) and alike[id(node)]:
                out += self._events(node.body, trips, entered, alike) * t
                continue
            if isinstance(t, tuple):
                k = entered.get(id(node), 0)
                entered[id(node)] = k + 1
                t = t[k]
            for _ in range(t):
                out += self._events(node.body, trips, entered, alike)
        return out

    def _link_events(
        self, link: ObjectFifoLink
    ) -> list[tuple[ObjectFifo, bool, bool, int]]:
        """Return a memtile link's accesses over a call: an object read from its sources and written to its destinations at a time."""
        srcs = [h.object_fifo for h in link.srcs]
        dsts = [h.object_fifo for h in link.dsts]
        time = link.mode == ObjectFifoLinkMode.Time
        unsettled = [f.name for f in srcs + dsts if f not in self.objects]
        if unsettled:
            raise NotImplementedError(
                f"a link of {', '.join(unsettled)}, whose objects a call moves no "
                f"fill, drain or other link settles, is not modelled yet"
            )
        events: list[tuple[ObjectFifo, bool, bool, int]] = []
        if time and len(srcs) == 1:
            for k in range(self.objects[srcs[0]]):
                dst = dsts[k % len(dsts)]
                events += [(srcs[0], False, True, 1), (dst, True, True, 1)]
                events += [(srcs[0], False, False, 1), (dst, True, False, 1)]
        elif time:
            for k in range(self.objects[dsts[0]]):
                src = srcs[k % len(srcs)]
                events += [(src, False, True, 1), (dsts[0], True, True, 1)]
                events += [(src, False, False, 1), (dsts[0], True, False, 1)]
        else:
            # A firing an object of the one side, each other fifo its share.
            one, many, shares = self._shares(link)
            counts = {one: 1}
            for f, share in zip(many, shares, strict=True):
                if share % math.prod(f.shape):
                    raise NotImplementedError(
                        f"a link moving part of an object of {f.name} at a time "
                        f"is not modelled yet"
                    )
                counts[f] = share // math.prod(f.shape)
            written = one in dsts
            for _ in range(self.objects[one]):
                if all(n == 1 for n in counts.values()):
                    events += [(f, False, True, 1) for f in srcs]
                    events += [(f, True, True, 1) for f in dsts]
                    events += [(f, False, False, 1) for f in srcs]
                    events += [(f, True, False, 1) for f in dsts]
                    continue
                # The DMA moves the share's objects one at a time, into or
                # out of the one object it holds.
                events.append((one, written, True, 1))
                for f in many:
                    for _ in range(counts[f]):
                        events += [
                            (f, not written, True, 1),
                            (f, not written, False, 1),
                        ]
                events.append((one, written, False, 1))
        return events

    def _channel(
        self,
        built: tuple,
        edge: Edge,
        writing: int,
        reading: int,
        phase: int,
        producer_side: bool,
    ) -> int:
        """Add a channel from actor ``writing`` to ``reading``, and return it.

        A channel on the producer's side is the edge's own depth, objects in
        flight from its producer; a memtile's storage and its channels out
        are part of the restaging, not the edge's depth.
        """
        channels, edge_channels = built[1], built[4]
        channels.append(Channel(writing, reading, phase=phase))
        if producer_side:
            edge_channels.setdefault(edge, []).append(len(channels) - 1)
        return len(channels) - 1

    @functools.cached_property
    def slices(self) -> tuple[tuple[int, str, int], ...]:
        """Each on-chip edge's ``(consumer, input, at)`` whose consumer reads a slice of its producer's output.

        The slice starts at the producer's element ``at`` (``Fusion.slices``).

        Raises:
            ValueError: A consumer reads from inside one of its producer's
                elements, or past what its producer makes.
        """
        found = []
        for edge, p, c in self.wired:
            made, read = self.refs[p][edge.output], self.refs[c][edge.input]
            if edge.kind is EdgeKind.DDR or (read.start, read.nbytes) == (
                made.start,
                made.nbytes,
            ):
                continue
            (source,) = [b for b in self.ops[p].buffers if b.name == edge.output]
            (sink,) = [b for b in self.ops[c].buffers if b.name == edge.input]
            at, skew = divmod(read.start - made.start, bfp.itemsize(source.dtype))
            if skew or at < 0 or at + sink.elements > source.elements:
                raise Unschedulable(
                    f"{edge}: {sink.name} reads {read}, which is not a run of "
                    f"whole elements of what {source.name} makes, {made}"
                )
            found.append((c, edge.input, at))
        return tuple(found)

    def _streams(self, operand: Any, whole: bool = False) -> list[np.ndarray]:
        """Return each of ``operand``'s lanes' elements this call, in the order the lane moves them.

        A lane its sequence moves in several transfers moves each in turn. A
        lane a per-call length shortens moves the first of its walk's
        elements, its objects this call's worth; ``whole`` takes every
        lane's walk whole.

        Raises:
            NotImplementedError: A lane's per-call length shortens a transfer
                other than its last.
        """
        transfers = operand.transfers(self.device)
        streams = []
        for lane, handle in enumerate(operand.lane_handles):
            own = [(tap, length) for k, tap, length, _ in transfers if k == lane]
            key = (operand.elements, tuple(repr(tap) for tap, _ in own))
            if key not in self.walks:
                index = np.arange(operand.elements)
                walk = np.concatenate([tap.gather(index) for tap, _ in own])
                # Shared by every analysis given the same walks: never written.
                walk.flags.writeable = False
                self.walks[key] = walk
            stream = self.walks[key]
            # A buffer its own sequence reads whole again a call moves its walk
            # once a read.
            reads = operand.op.rereads(operand.name)
            if (
                reads > 1
                and isinstance(handle, ObjectFifoHandle)
                and self.objects.get(handle.object_fifo, 0)
                * math.prod(handle.object_fifo.shape)
                == reads * len(stream)
            ):
                stream = np.tile(stream, reads)
            # A lane pinned to a shim channel or a route moves its walk whole.
            if whole or not isinstance(handle, ObjectFifoHandle):
                streams.append(stream)
                continue
            fifo = handle.object_fifo
            objects = self.objects.get(fifo)
            if objects is None or objects * math.prod(fifo.shape) >= len(stream):
                streams.append(stream)
                continue
            if any(length is not None for _, length in own[:-1]):
                raise NotImplementedError(
                    f"{type(operand.op).__name__}.{operand.name}'s lane {lane} "
                    f"moves {len(own)} transfers a per-call length shortens; "
                    f"which of them it shortens is not modelled yet"
                )
            streams.append(stream[: objects * math.prod(fifo.shape)])
        return streams

    def pairs(
        self, edge: Edge, producer: int, consumer: int
    ) -> list[tuple[ObjectFifo, ObjectFifo]]:
        """Return each lane of ``edge``'s producer and the consumer lane whose core joins its writer's, the two steps on one worker.

        Lane for lane where their counts match; else the consumer lane whose
        first element is the producer lane's first, the rest of the
        consumer's lanes on cores of their own (as ``Staging`` pairs a
        restage's lanes held in L1).

        Args:
            edge: The edge.
            producer: Its producer's step.
            consumer: Its consumer's step.
        """
        ins = self.lanes[consumer].get(edge.input, [])
        outs = self.per_core.get(
            (producer, edge.output), self.lanes[producer].get(edge.output, [])
        )
        if len(outs) == len(ins):
            return list(zip(outs, ins))
        outs, produced = self._made(producer, edge.output)
        (sink,) = [
            b for b in self.recorded[consumer][0].op.buffers if b.name == edge.input
        ]
        starts = {int(stream[0]): k for k, stream in enumerate(produced)}
        return [
            (outs[starts[int(stream[0])]], ins[j])
            for j, stream in enumerate(self._streams(sink))
            if int(stream[0]) in starts
        ]

    def _made(
        self, step: int, name: str, whole: bool = False
    ) -> tuple[list[ObjectFifo], list[np.ndarray]]:
        """Return the fifos step ``step``'s output ``name`` moves on, and each one's elements this call in order (``_streams``).

        An output its build joins from its cores' own fifos, its readers
        restaging them on their cores, moves on those, each its slot of a
        lane's objects (``Join.core_streams``).

        Raises:
            NotImplementedError: The output's cores are a spliced step's.
        """
        made = next(b for b in self.recorded[step][0].op.buffers if b.name == name)
        streams = self._streams(made, whole)
        if (step, name) not in self.per_core:
            return self.lanes[step].get(name, []), streams
        if made.join is None:
            raise NotImplementedError(
                f"{type(made.op).__name__}.{name}: a spliced step's output read "
                f"on its lanes is not built yet"
            )
        return self.per_core[(step, name)], made.join.core_streams(
            streams, math.prod(made.obj_shape)
        )

    def _restaged(
        self,
        edge: Edge,
        sizes: tuple[int, int],
        streams: tuple[list[np.ndarray], list[np.ndarray]],
        lanes: tuple[list[ObjectFifo], list[ObjectFifo]],
        phases: tuple[int, int],
        built: tuple,
        ends: tuple[dict[ObjectFifo, int], dict[ObjectFifo, list[int]]],
    ) -> HandOff:
        """Model ``edge``'s memtile restaging, and return its hand-off.

        Each element is in one producer lane's object and one consumer lane's
        object. A memtile takes each producer lane's objects once, an ingest
        actor a lane, passing each object on to the consumer lanes whose
        elements it holds; an emit actor a consumer lane, for each object it
        writes, holds the objects passed to it that hold its elements (in
        order, so every one up to the last it needs), writes the object, and
        frees what no later object of its lane needs. A consumer reading part
        of the producer's elements (a slice) is passed only the objects that
        hold it. A memtile must do that much for any restaging; IRON's
        ``Staging`` plans the joins, splits and joins split again among them,
        and whether IRON builds one is a capability of its own. The
        producer's channels into the memtile are the edge's depth.

        ``phases`` are the producer's and the consumer's. The memtile's links
        run from the start, no sequence issuing them, so it takes what the
        producer writes in the producer's phase; only its channels into the
        consumer's cores wait for the consumer's.

        Raises:
            NotImplementedError: The producer's lanes move an element more
                than once.
        """
        programs, _, writes, reads, _ = built
        made_in, phase = phases
        writer, readers = ends
        produce, consume = sizes
        produced, consumed = streams
        outs, ins = lanes
        moved = np.concatenate(produced)
        again = len(moved) - np.count_nonzero(np.bincount(moved))
        if again:
            raise NotImplementedError(
                f"{edge}: its producer's lanes move {len(moved)} elements, "
                f"{again} of them again; restaging "
                f"an element written twice is not modelled yet"
            )
        read = np.concatenate([*consumed, moved])
        lane_of = np.full(int(read.max(initial=-1)) + 1, -1, dtype=np.int64)
        obj_of = np.empty_like(lane_of)
        for lane, stream in enumerate(produced):
            lane_of[stream] = lane
            obj_of[stream] = np.arange(len(stream)) // produce
        unwritten = sum(int((lane_of[stream] < 0).sum()) for stream in consumed)
        if unwritten:
            raise NotImplementedError(
                f"{edge}: its consumer's lanes read {unwritten} elements its "
                f"producer's lanes do not move this call; restaging a read past "
                f"what its producer writes is not modelled yet"
            )
        # Per consumer lane, per producer lane, the producer objects it takes, in
        # order: marked, not sorted, as a lane's millions of elements take seconds.
        taken: list[dict[int, np.ndarray]] = []
        for stream in consumed:
            from_lane, objects = lane_of[stream], obj_of[stream]
            taken.append({})
            for lane in np.flatnonzero(np.bincount(from_lane)).tolist():
                objs = objects[from_lane == lane]
                marked = np.zeros(int(objs.max()) + 1, dtype=bool)
                marked[objs] = True
                taken[-1][lane] = np.flatnonzero(marked)
        for lane, out in enumerate(outs):
            ingest = len(programs)
            to = [j for j, t in enumerate(taken) if lane in t]
            passed = {j: set(taken[j][lane].tolist()) for j in to}
            events: list[tuple[Any, bool, bool, int]] = []
            for k in range(len(produced[lane]) // produce):
                gets = [j for j in to if k in passed[j]]
                events.append((out, False, True, 1))
                events += [((edge, lane, j), True, True, 1) for j in gets]
                events.append((out, False, False, 1))
                events += [((edge, lane, j), True, False, 1) for j in gets]
            programs.append(events)
            e = self._channel(built, edge, writer[out], ingest, made_in, True)
            writes.setdefault(out, []).append(e)
            reads[(out, ingest)] = e
        ingests = {lane: len(programs) - len(outs) + lane for lane in range(len(outs))}
        for j, stream in enumerate(consumed):
            emit = len(programs)
            objects = stream.reshape(-1, consume)
            from_lane, objs_at = lane_of[objects], obj_of[objects]
            # Per object, by producer lane in order, the rank among the lane's
            # objects taken of the last and of the first that holds its elements.
            needs: list[dict[int, int]] = [{} for _ in objects]
            firsts: list[dict[int, int]] = [{} for _ in objects]
            for lane, objs in taken[j].items():
                holds = from_lane == lane
                at = np.flatnonzero(holds.any(axis=1))
                last = np.where(holds, objs_at, -1).max(axis=1)[at]
                first = np.where(holds, objs_at, len(lane_of)).min(axis=1)[at]
                for k, hi, lo in zip(
                    at.tolist(),
                    np.searchsorted(objs, last).tolist(),
                    np.searchsorted(objs, first).tolist(),
                ):
                    needs[k][lane] = hi
                    firsts[k][lane] = lo
            later: list[dict[int, int]] = [{} for _ in needs]
            for k in range(len(needs) - 2, -1, -1):
                later[k] = dict(later[k + 1])
                for lane, first in firsts[k + 1].items():
                    later[k][lane] = min(later[k].get(lane, first), first)
            released = dict.fromkeys(taken[j], 0)
            held_to = dict.fromkeys(taken[j], -1)
            events = []
            for k, need in enumerate(needs):
                for lane, last in need.items():
                    held_to[lane] = max(held_to[lane], last)
                    count = held_to[lane] + 1 - released[lane]
                    events.append(((edge, lane, j), False, True, count))
                events.append(((edge, "emit", j), True, True, 1))
                for lane in need:
                    keep = later[k].get(lane, held_to[lane] + 1)
                    if keep > released[lane]:
                        count = keep - released[lane]
                        events.append(((edge, lane, j), False, False, count))
                        released[lane] = keep
                events.append(((edge, "emit", j), True, False, 1))
            programs.append(events)
            for lane in taken[j]:
                e = self._channel(built, edge, ingests[lane], emit, made_in, False)
                writes.setdefault((edge, lane, j), []).append(e)
                reads[((edge, lane, j), emit)] = e
            for reader in readers[ins[j]]:
                e = self._channel(built, edge, emit, reader, phase, False)
                writes.setdefault((edge, "emit", j), []).append(e)
                reads[(ins[j], reader)] = e
        read = np.zeros(len(lane_of), dtype=bool)
        for stream in consumed:
            read[stream] = True
        if not read.all():
            return HandOff.SLICES
        fed = [set(t) for t in taken]
        feeds = [sum(lane in f for f in fed) for lane in range(len(produced))]
        if all(len(f) == 1 for f in fed) and all(n == 1 for n in feeds):
            in_order = len(produced) == len(consumed) and all(
                np.array_equal(a, b) for a, b in zip(produced, consumed)
            )
            return HandOff.EQUAL if in_order else HandOff.LAYOUT
        if all(n == 1 for n in feeds):
            return HandOff.JOIN
        if all(len(f) == 1 for f in fed):
            return HandOff.SPLIT
        return HandOff.RATIO

    def analysis(self) -> Analysis:
        """Return what the call's actors and channels say about the region's edges.

        Raises:
            NotImplementedError: What the analysis does not model yet (see the class).
        """
        programs: list[list[tuple[ObjectFifo, bool, bool, int]]] = []
        actor_kernels: list[tuple[ExternalFunction, ...]] = []
        # Per actor, for each access, the kernels one of which comes before it,
        # the scalars each takes there, and the actor whose core makes it,
        # before steps on one core join.
        fires: list[list[tuple[int, ...]]] = []
        # Per actor, for each access, the kernel calls its core makes since
        # the access before, each its kernel and scalars, where its program
        # is read (None otherwise); and each kernel's scalars as its operator
        # passes them.
        calls_at: list[list[tuple[tuple[int, tuple], ...] | None]] = []
        given_of: list[dict[int, tuple]] = []
        made_by: list[list[int]] = []
        repetition: dict[int, int] = {}
        # Per actor, the step whose core it is; None for a link.
        actor_step: list[int | None] = []
        # Per core or link, the step it is of.
        of_step: list[int] = []
        solved = self._all_trips()
        actor_of: dict[int, int] = {}
        for i, (array, recorded) in enumerate(self.recorded):
            given = array.op.scalars() if isinstance(array.op, Elementwise) else ()
            for k, core in enumerate(recorded.cores):
                trips = solved[id(core)]
                actor_of[id(core.owner)] = len(programs)
                actor_step.append(i)
                of_step.append(i)
                kernels = tuple(
                    f for f in core.owner.fn_args if isinstance(f, ExternalFunction)
                )
                actor_kernels.append(kernels)
                events = self._events(core.body, trips)
                programs.append(
                    [
                        (
                            a.fifo,
                            a.port == ObjectFifoPort.Produce,
                            a.kind == "acquire",
                            a.count,
                        )
                        for a in events
                    ]
                )
                fires.append([tuple(range(len(kernels)))] * len(programs[-1]))
                given_of.append(dict.fromkeys(range(len(kernels)), given))
                # A call's scalars: those its contract leaves unbound, read off
                # its words, else as its operator passes them.
                unbound = []
                for kernel in kernels:
                    types = kernel.arg_types()
                    bound = dict(kernel.contract.parameter_bindings)
                    unbound.append(
                        [
                            n
                            for n, r in enumerate(kernel.contract.roles)
                            if r is Param
                            and get_origin(types[n]) is not np.ndarray
                            and n not in bound
                        ]
                    )
                called = self.called.get(id(core))
                which = {kernel.name: n for n, kernel in enumerate(kernels)}
                at: list[tuple[tuple[int, tuple], ...] | None] = []
                for span in (
                    called
                    if called is not None and len(called) == len(events)
                    else [None] * len(events)
                ):
                    if span is None:
                        at.append(None)
                        continue
                    made = []
                    for callee, operands in span:
                        if callee not in which:
                            continue
                        kernel, free = kernels[which[callee]], unbound[which[callee]]
                        read = (
                            tuple(operands[n] for n in free)
                            if len(operands) == len(kernel.arg_types())
                            else None
                        )
                        made.append(
                            (
                                which[callee],
                                given if read is None or None in read else read,
                            )
                        )
                    at.append(tuple(made))
                calls_at.append(at)
                made_by.append([len(programs) - 1] * len(programs[-1]))
                if k == 0:
                    outermost = [s for s in core.body if isinstance(s, Scope)]
                    repetition[i] = trips[id(outermost[0])] if outermost else 1
            for link in recorded.links:
                actor_kernels.append(())
                actor_step.append(None)
                of_step.append(i)
                programs.append(self._link_events(link))
                fires.append([()] * len(programs[-1]))
                calls_at.append([()] * len(programs[-1]))
                given_of.append({})
                made_by.append([len(programs) - 1] * len(programs[-1]))
        writer: dict[ObjectFifo, int] = {}
        readers: dict[ObjectFifo, list[int]] = {}
        # Each fifo's step, before steps on one worker share an actor.
        step_of: dict[ObjectFifo, int] = {}
        for actor, program in enumerate(programs):
            for fifo, producer, _, _ in program:
                step_of.setdefault(fifo, of_step[actor])
                if producer:
                    writer[fifo] = actor
                elif actor not in readers.setdefault(fifo, []):
                    readers[fifo].append(actor)
        # Steps on one worker: a lane's producer core and its reader are one
        # actor, running their programs in the worker's firing order. Where
        # the lanes differ, a reader joins the producer lane whose first
        # element its own first is (``Staging.pairs``); the rest run alone,
        # restaged as a memtile would. A lane several cores read joins its
        # producer's core to the first of them; the rest read it apart.
        # An end streaming on no fifo of its own meets no lane, on one worker
        # or apart.
        for edge, p, c in self.wired:
            if edge in self.spliced or edge.kind is EdgeKind.DDR:
                continue
            unstreamed = [
                b.name
                for s, name in ((p, edge.output), (c, edge.input))
                for b in self.recorded[s][0].op.buffers
                if b.name == name
                and (
                    not b.streamed
                    or not all(isinstance(h, ObjectFifoHandle) for h in b.lane_handles)
                )
            ]
            if unstreamed:
                raise EdgeWaits(
                    f"{edge}: {unstreamed[0]} streams on no fifo of its own (it "
                    f"rides another's, is held whole, or moves on shim channels "
                    f"or a route); an edge with it is not modelled yet",
                    edge,
                    type(self.ops[c]),
                )
        lead: dict[int, int] = {}
        # A step spliced into its producer's cores: each core and its stage.
        for cores in self.spliced.values():
            for writing, stage, _ in cores:
                lead[actor_of[id(stage)]] = actor_of[id(writing)]
        for group in self.region.workers:
            for edge, p, c in self.wired:
                # A carry across calls joins no actors within the call, nor
                # does a step dissolved into its neighbour's DMA.
                if (
                    p not in group
                    or c not in group
                    or edge in self.spliced
                    or edge in self.read_through
                    or edge.across_calls
                ):
                    continue
                outs, produced = self._made(p, edge.output)
                ins = self.lanes[c].get(edge.input, [])
                # A call the reader's cores run none of (bounded at 0) joins
                # nothing: they read none of what the edge moves.
                cores = [a for a, s in enumerate(actor_step) if s == c]
                if cores and not any(programs[a] for a in cores):
                    continue
                if (
                    any(not readers.get(f) for f in ins)
                    or any(actor_step[writer[f]] is None for f in outs)
                    or any(actor_step[readers[f][0]] is None for f in ins)
                ):
                    raise EdgeWaits(
                        f"{edge}: steps on one core whose lanes do not pair one "
                        f"core to one core are not modelled yet",
                        edge,
                        type(self.ops[c]),
                    )
                for out, inp in self.pairs(edge, p, c):
                    first = writer[out]
                    while first in lead:
                        first = lead[first]
                    lead[readers[inp][0]] = first
        joined: dict[int, list[int]] = {}
        for actor in sorted(lead):
            first = actor
            while first in lead:
                first = lead[first]
            joined.setdefault(first, [first]).append(actor)
        firing = {s: k for group in self.region.workers for k, s in enumerate(group)}
        for first, members in joined.items():
            ordered = sorted(members, key=lambda a: firing[actor_step[a]])
            programs[first] = [event for a in ordered for event in programs[a]]
            offsets = list(
                itertools.accumulate(
                    (len(actor_kernels[a]) for a in ordered), initial=0
                )
            )
            fires[first] = [
                tuple(k + at for k in ks)
                for a, at in zip(ordered, offsets)
                for ks in fires[a]
            ]
            made_by[first] = [m for a in ordered for m in made_by[a]]
            calls_at[first] = [
                None if span is None else tuple((k + at, sc) for k, sc in span)
                for a, at in zip(ordered, offsets)
                for span in calls_at[a]
            ]
            given_of[first] = {
                k + at: sc
                for a, at in zip(ordered, offsets)
                for k, sc in given_of[a].items()
            }
            actor_kernels[first] = tuple(f for a in ordered for f in actor_kernels[a])
            for a in members:
                if a != first:
                    programs[a] = []
                    fires[a] = []
                    calls_at[a] = []
                    given_of[a] = {}
                    made_by[a] = []
                    actor_kernels[a] = ()
        if lead:
            writer, readers = {}, {}
            for actor, program in enumerate(programs):
                for fifo, producer, _, _ in program:
                    if producer:
                        writer[fifo] = actor
                    elif actor not in readers.setdefault(fifo, []):
                        readers[fifo].append(actor)
        # A lane no core touches in a call bounded at 0 has an end of no
        # accesses there, so what the other end moves shows unbalanced.
        for edge, p, c in self.wired:
            for fifo in self.lanes[p].get(edge.output, []):
                if fifo not in writer and self.objects.get(fifo) == 0:
                    writer[fifo] = len(programs)
                    programs.append([])
            for fifo in self.lanes[c].get(edge.input, []):
                if not readers.get(fifo) and self.objects.get(fifo) == 0:
                    readers[fifo] = [len(programs)]
                    programs.append([])
        channels: list[Channel] = []
        fixed: dict[int, int] = {}
        writes: dict[ObjectFifo, list[int]] = {}
        reads: dict[tuple[ObjectFifo, int], int] = {}
        edge_channels: dict[Edge, list[int]] = {}
        hand_off: dict[Edge, HandOff] = {}
        feeds = Counter((p, edge.output) for edge, p, _ in self.wired)
        slice_at = {(c, name): at for c, name, at in self.slices}
        # Per actor the host runs, the fifo it fills or drains.
        hosted: dict[int, ObjectFifo] = {}
        # One phase source for channels and actors: the composer's grouping,
        # else the chosen phases, whose period then waits (Flow.period).
        try:
            grouped = self._step_phases()
            contradicts = None
        except ValueError as e:  # its demands put it in no phases
            grouped, contradicts = None, str(e)
        phases = self.region.phases
        position = {s: i for i, s in enumerate(self.match)}
        waits = [
            (position[a], position[b])
            for a, b in self.recording.memory_waits(self.match, self.region.edges)
        ]
        chosen = grouped if grouped is not None else self.region.step_phases(waits)
        uncarried = [
            f"{edge} carries {self.refs[p][edge.output].root} into the next call "
            f"through host memory, but the recording carries no such buffer: the "
            f"first call has no initial value to read"
            for edge, p, _ in self.wired
            if edge.kind is EdgeKind.DDR
            and edge.across_calls
            and self.refs[p][edge.output].root not in self.carried
        ]
        for n, (edge, p, c) in enumerate(self.wired):
            phase = grouped[c] if grouped is not None else phases[n] if phases else 0
            if edge in self.read_through:
                # The neighbour's lanes run to or from the host, at the edge's
                # depth: a host actor at the far end of each, in its phase.
                out = self.read_through[edge] == c
                near = p if out else c
                if grouped is not None:
                    phase = grouped[near]
                for fifo in self.lanes[near][edge.output if out else edge.input]:
                    # A lane no core writes this call moves nothing to the host.
                    if out and fifo not in writer:
                        continue
                    host = len(programs)
                    programs.append(
                        [
                            (fifo, not out, acquire, 1)
                            for _ in range(self.objects[fifo])
                            for acquire in (True, False)
                        ]
                    )
                    hosted[host] = fifo
                    if out:
                        ends = [(writer[fifo], host)]
                        readers[fifo] = [host]
                    else:
                        ends = [(host, actor) for actor in readers.get(fifo, [])]
                        writer[fifo] = host
                    for writing, reading in ends:
                        channels.append(Channel(writing, reading, phase=phase))
                        e = len(channels) - 1
                        writes.setdefault(fifo, []).append(e)
                        reads[(fifo, reading)] = e
                        edge_channels.setdefault(edge, []).append(e)
                hand_off[edge] = HandOff.EQUAL
                continue
            # Spliced, a core's tile stays on the core: its stage reads it.
            # A cascade into or out of such cores runs core to core.
            if edge in self.spliced or (
                edge.kind is EdgeKind.CASCADE
                and (
                    (p, edge.output) in self.per_core
                    or (c, edge.input) in self.per_core
                )
            ):
                if edge in self.spliced:
                    pairs = [(core, core) for _, _, core in self.spliced[edge]]
                else:
                    sends = self.per_core.get((p, edge.output))
                    arrives = self.per_core.get((c, edge.input))
                    if sends is None or arrives is None or len(sends) != len(arrives):
                        raise EdgeWaits(
                            f"{edge}: a cascade between a step's lanes and another's "
                            f"cores, or between cores that do not pair one to one, is "
                            f"not built yet",
                            edge,
                            type(self.ops[c]),
                        )
                    pairs = list(zip(sends, arrives))
                    for sent, arriving in pairs:
                        if sent.obj_type != arriving.obj_type:
                            raise EdgeWaits(
                                f"{edge}: a cascade from a core's {sent.obj_type} into "
                                f"a core's {arriving.obj_type} is not built yet",
                                edge,
                                type(self.ops[c]),
                            )
                for sent, arriving in pairs:
                    for actor in readers.get(arriving, []):
                        channels.append(Channel(writer[sent], actor, phase=phase))
                        e = len(channels) - 1
                        writes.setdefault(sent, []).append(e)
                        reads[(arriving, actor)] = e
                        edge_channels.setdefault(edge, []).append(e)
                hand_off[edge] = HandOff.EQUAL
                continue
            # Its cores' own fifos are read restaged on its readers' cores.
            if (p, edge.output) in self.per_core and not (
                edge.kind is EdgeKind.STREAM
                and any({p, c} <= set(g) for g in self.region.workers)
            ):
                raise EdgeWaits(
                    f"{edge}: an output its build joins from its cores' own fifos, "
                    f"read on its lanes, is not built yet",
                    edge,
                    type(self.ops[c]),
                )
            if edge.kind is EdgeKind.DDR:
                for inp in self.lanes[c].get(edge.input, []):
                    if inp not in self.objects or not readers.get(inp):
                        raise EdgeWaits(
                            f"{edge}: a DDR edge into {inp.name}, whose objects a "
                            f"call moves or whose reader the build does not settle, "
                            f"is not modelled yet",
                            edge,
                            type(self.ops[c]),
                        )
                    source = len(programs)
                    programs.append(
                        [
                            (inp, True, acquire, 1)
                            for _ in range(self.objects[inp])
                            for acquire in (True, False)
                        ]
                    )
                    writer[inp] = source
                    hosted[source] = inp
                    for actor in readers[inp]:
                        channels.append(Channel(source, actor, phase=phase))
                        e = len(channels) - 1
                        writes.setdefault(inp, []).append(e)
                        reads[(inp, actor)] = e
                        edge_channels.setdefault(edge, []).append(e)
                continue
            outs = self.lanes[p].get(edge.output, [])
            ins = self.lanes[c].get(edge.input, [])
            sizes = (
                self.obj_elements[p].get(edge.output),
                self.obj_elements[c].get(edge.input),
            )
            made = self.refs[p][edge.output]
            source = next(
                b for b in self.recorded[p][0].op.buffers if b.name == edge.output
            )
            sink = next(
                b for b in self.recorded[c][0].op.buffers if b.name == edge.input
            )
            # A reader of part of what its producer makes (a slice) takes the
            # producer's elements from ``at`` on.
            at = slice_at.get((c, edge.input), 0)
            sliced = (c, edge.input) in slice_at
            if source.dtype != sink.dtype or (
                not sliced and source.elements != sink.elements
            ):
                raise Unschedulable(
                    f"{edge}: {source.name}'s {source.elements} elements of "
                    f"{np.dtype(source.dtype).name} and {sink.name}'s "
                    f"{sink.elements} of {np.dtype(sink.dtype).name}"
                    + (f" from its element {at}" if sliced else "")
                    + " are not one buffer"
                )
            # More objects than its own buffer holds (another input riding its
            # fifos, or the buffer read again); a call bounded short of it
            # moves fewer.
            moved = (
                sum(self.objects[f] for f in ins)
                if all(f in self.objects for f in ins)
                else None
            )
            # Read whole again a call, it takes its producer run once a read.
            again = self.ops[c].rereads(edge.input)
            made_lanes = self.lanes[p].get(edge.output, [])
            passed = (
                sum(self.objects[f] for f in made_lanes)
                if made_lanes and all(f in self.objects for f in made_lanes)
                else None
            )
            if (
                sizes[1] is not None
                and moved is not None
                and moved > sink.elements // sizes[1]
                and not (
                    again > 1
                    and moved * sizes[1] == again * sink.elements
                    and passed is not None
                    and sizes[0] is not None
                    and passed * sizes[0] == moved * sizes[1]
                )
            ):
                riders = [
                    b.name
                    for b in self.recorded[c][0].op.buffers
                    if b.fills and not b.streamed
                ]
                why = (
                    f"{sink.name}'s fifos carry {riders[0]}'s objects too (it "
                    f"rides them); an edge into it is not modelled yet"
                    if riders
                    else f"{sink.name} is read {moved * sizes[1] / sink.elements:g} "
                    f"times a call, each read the whole buffer; an edge into it, "
                    f"its producer run once a read, is not built yet"
                )
                raise EdgeWaits(f"{edge}: {why}", edge, type(self.ops[c]))
            if any(not readers.get(f) for f in ins):
                raise EdgeWaits(
                    f"{edge}: no core of {type(self.ops[c]).__name__} reads "
                    f"{sink.name}'s lanes; an edge into it is not modelled yet",
                    edge,
                    type(self.ops[c]),
                )
            outs, produced = self._made(p, edge.output)
            consumed = self._streams(sink)
            # Ends moving other counts this call: their walks whole, the
            # mismatch the balance's to show.
            if sum(map(len, produced)) != sum(map(len, consumed)):
                outs, produced = self._made(p, edge.output, whole=True)
                consumed = self._streams(sink, whole=True)
            consumed = [lane + at for lane in consumed]
            if (p, edge.output) in self.per_core:
                sizes = (math.prod(outs[0].shape), sizes[1])
            if (
                sliced
                or len(outs) != len(ins)
                or sizes[0] != sizes[1]
                or not all(np.array_equal(a, b) for a, b in zip(produced, consumed))
            ):
                hand_off[edge] = self._restaged(
                    edge,
                    (sizes[0], sizes[1]),
                    (produced, consumed),
                    (outs, ins),
                    (chosen[p] if chosen else 0, phase),
                    (programs, channels, writes, reads, edge_channels),
                    (writer, readers),
                )
                continue
            shared = feeds[(p, edge.output)] > 1 or any(
                len(readers.get(inp, [])) > 1 for inp in ins
            )
            hand_off[edge] = HandOff.BROADCAST if shared else HandOff.EQUAL
            carried = made.root in self.carried
            for out, inp in zip(outs, ins):
                for actor in readers[inp]:
                    channels.append(
                        Channel(
                            writer[out],
                            actor,
                            initial=self.objects[inp] if carried else 0,
                            phase=phase,
                            floor=out.prod().depth,
                        )
                    )
                    e = len(channels) - 1
                    writes.setdefault(out, []).append(e)
                    reads[(inp, actor)] = e
                    edge_channels.setdefault(edge, []).append(e)
        # A buffer its readers read once a phase, as the composer groups them
        # (inflows): one host stream a lane of its first reader's there,
        # written to that reader and to each other one at once, as one
        # broadcast; a reader whose lanes differ takes it restaged. A reader
        # lagging holds the stream back from every other.
        shared: dict[tuple[int, str], list[Inflow]] = {}
        for s, into, inflow in self.region.shared_reads(waits):
            shared.setdefault((s, into), []).append(inflow)
        for (s, into), rest in shared.items():
            first = Inflow(rest[0].buffer, s, into)
            sources = self.lanes[s].get(first.input, [])
            source = next(
                b for b in self.recorded[s][0].op.buffers if b.name == first.input
            )
            if (
                not sources
                or any(f not in self.objects or not readers.get(f) for f in sources)
                or any(f in writer for f in sources)
            ):
                raise NotImplementedError(
                    f"{first}: an inflow into {source.name}, whose objects a call "
                    f"moves, which an edge feeds or whose reader the build does "
                    f"not settle, is not modelled yet"
                )
            phase = chosen[s] if chosen else 0
            for lane, fifo in enumerate(sources):
                actor = len(programs)
                programs.append(
                    [
                        (fifo, True, acquire, 1)
                        for _ in range(self.objects[fifo])
                        for acquire in (True, False)
                    ]
                )
                writer[fifo] = actor
                hosted[actor] = fifo
                for reader in readers[fifo]:
                    channels.append(Channel(actor, reader, phase=phase))
                    e = len(channels) - 1
                    writes.setdefault(fifo, []).append(e)
                    reads[(fifo, reader)] = e
                    if fifo.depth is not None:
                        fixed[e] = fifo.depth
            for inflow in rest:
                c = inflow.consumer
                ins = self.lanes[c].get(inflow.input, [])
                sink = next(
                    b for b in self.recorded[c][0].op.buffers if b.name == inflow.input
                )
                if any(not readers.get(f) for f in ins):
                    raise NotImplementedError(
                        f"{inflow}: no core of {type(self.ops[c]).__name__} reads "
                        f"{sink.name}'s lanes; an inflow into it is not modelled yet"
                    )
                produced, consumed = self._streams(source), self._streams(sink)
                sizes = (
                    self.obj_elements[s].get(first.input),
                    self.obj_elements[c].get(inflow.input),
                )
                if (
                    len(sources) != len(ins)
                    or sizes[0] != sizes[1]
                    or not all(np.array_equal(a, b) for a, b in zip(produced, consumed))
                ):
                    hand_off[inflow] = self._restaged(
                        inflow,
                        (sizes[0], sizes[1]),
                        (produced, consumed),
                        (sources, ins),
                        # Its reader takes the fill in the fill's phase.
                        (phase, phase),
                        (programs, channels, writes, reads, edge_channels),
                        (writer, readers),
                    )
                    continue
                hand_off[inflow] = HandOff.BROADCAST
                for fifo, inp in zip(sources, ins):
                    for reader in readers[inp]:
                        channels.append(Channel(writer[fifo], reader, phase=phase))
                        e = len(channels) - 1
                        writes[fifo].append(e)
                        reads[(inp, reader)] = e
                        edge_channels.setdefault(inflow, []).append(e)
        # Where the composer does not group the phases, a host stream's phase
        # is not known: its lanes stay unbounded, and the period waits. Rates
        # or none, a phase ends only once its host streams do.
        if grouped is not None and (self.rates is not None or any(grouped)):
            # The region's own host transfers: a fill into a fifo no edge
            # feeds, a drain from one no edge reads.
            for i, (_, recorded) in enumerate(self.recorded):
                for transfer in recorded.transfers:
                    fifo = transfer.fifo
                    if transfer.kind == "fill":
                        taken = fifo in writer or not readers.get(fifo)
                        taken = taken or any((fifo, a) in reads for a in readers[fifo])
                    else:
                        taken = (
                            fifo not in writer or fifo in writes or readers.get(fifo)
                        )
                    if taken or fifo not in self.objects:
                        continue
                    hosted[len(programs)] = fifo
                    # A fifo only host streams touch is the transferring step's.
                    step_of.setdefault(fifo, i)
                    if transfer.kind == "fill":
                        writer[fifo] = len(programs)
                    else:
                        readers[fifo] = [len(programs)]
                    programs.append(
                        [
                            (fifo, transfer.kind == "fill", acquire, 1)
                            for _ in range(self.objects[fifo])
                            for acquire in (True, False)
                        ]
                    )
        for fifo in writer.keys() & readers.keys():
            if fifo in writes or any((fifo, a) in reads for a in readers[fifo]):
                continue
            for actor in readers[fifo]:
                # A step's own fifo, or a host stream into or out of it, runs
                # in the step's phase, as the region's edges into it do.
                channels.append(
                    Channel(
                        writer[fifo],
                        actor,
                        phase=chosen[step_of[fifo]] if chosen else 0,
                    )
                )
                e = len(channels) - 1
                writes.setdefault(fifo, []).append(e)
                reads[(fifo, actor)] = e
                if fifo.depth is not None:
                    fixed[e] = fifo.depth
        actor_kernels += [()] * (len(programs) - len(actor_kernels))
        fires += [[()] * len(p) for p in programs[len(fires) :]]
        calls_at += [[()] * len(p) for p in programs[len(calls_at) :]]
        given_of += [{}] * (len(programs) - len(given_of))
        made_by += [[a] * len(programs[a]) for a in range(len(made_by), len(programs))]
        events: list[list[Event]] = []
        # Per actor, the core or link each expanded event is of.
        makers: list[list[int]] = []
        work: list[list[int]] = []
        fired: list[list[tuple[int, ...]]] = []
        priced: list[list[tuple[tuple[int, tuple], ...] | None]] = []
        for actor, program in enumerate(programs):
            expanded: list[Event] = []
            # By the core that makes them, the outputs it releases and the
            # inputs it frees.
            outputs: dict[int, list[int]] = {}
            inputs: dict[int, list[int]] = {}
            follows: list[tuple[int, ...]] = []
            by: list[int] = []
            # Per expanded event, the access it is of.
            origin: list[int] = []
            for n, ((fifo, producer, acquire, count), ks, maker) in enumerate(
                zip(program, fires[actor], made_by[actor], strict=True)
            ):
                ends = (
                    writes.get(fifo, [])
                    if producer
                    else [reads[(fifo, actor)]] if (fifo, actor) in reads else []
                )
                if ends and not acquire:
                    (outputs if producer else inputs).setdefault(maker, []).append(
                        len(expanded)
                    )
                expanded += [Event(e, producer, acquire, count) for e in ends]
                follows += [ks] * len(ends)
                by += [maker] * len(ends)
                origin += [n] * len(ends)
            events.append(expanded)
            makers.append(by)
            work.append(
                sorted(
                    i
                    for maker in dict.fromkeys(made_by[actor])
                    for i in outputs.get(maker) or inputs.get(maker, [])
                )
            )
            fired.append([follows[i] for i in work[-1]])
            # Each access of its work is priced the calls since the one before;
            # a program not read, one call of the kernel its member calls (None
            # for several, in an order its accesses do not record).
            priced.append(
                [
                    (
                        made
                        if made is not None
                        else (
                            None
                            if len(follows[i]) > 1
                            else tuple((k, given_of[actor][k]) for k in follows[i])
                        )
                    )
                    for i, made in zip(
                        work[-1],
                        _priced(calls_at[actor], [origin[i] for i in work[-1]]),
                        strict=True,
                    )
                ]
            )
        flow = Flow(
            channels,
            events,
            self._actor_phases(grouped, of_step, channels, events, hosted, makers),
        )
        why = flow.balance()
        depths, deadlock = flow.minimum_depths(fixed)
        tokens = {}
        for edge, es in edge_channels.items():
            written = tuple(
                ev.count
                for ev in flow.programs[flow.channels[es[0]].producer]
                if ev.channel == es[0] and ev.producer and not ev.acquire
            )
            read = tuple(
                ev.count
                for ev in flow.programs[flow.channels[es[0]].consumer]
                if ev.channel == es[0] and not ev.producer and not ev.acquire
            )
            tokens[edge] = (
                written[:1] if len(set(written)) == 1 else written,
                read[:1] if len(set(read)) == 1 else read,
            )
        return Analysis(
            tokens=tokens,
            hand_off=hand_off,
            dtype={
                edge: np.dtype(
                    next(
                        b.dtype
                        for b in self.recorded[p][0].op.buffers
                        if b.name == edge.output
                    )
                ).name
                for edge, p, _ in self.wired
            },
            initial={
                edge: flow.channels[es[0]].initial for edge, es in edge_channels.items()
            },
            consistent=why is None,
            repetition=repetition,
            min_depth={
                edge: max(depths[e] for e in es)
                for edge, es in edge_channels.items()
                if depths
            },
            why=why or contradicts or deadlock or next(iter(uncarried), None),
            flow=flow,
            channels=edge_channels,
            fixed=fixed,
            kernels=actor_kernels,
            calls=priced,
            work=work,
            fired=fired,
            transfers={
                a: math.prod(f.shape) * np.dtype(f.dtype).itemsize
                for a, f in hosted.items()
                if self.rates is not None
            },
            rates=self.rates,
            device=self.device.name,
        )


def _priced(
    spans: Sequence[tuple[tuple[int, tuple], ...] | None], work: Sequence[int]
) -> list[tuple[tuple[int, tuple], ...] | None]:
    """Return, for each access of a program's work, the kernel calls priced before it: those since the one before, and the last's those after it too.

    Args:
        spans: Per access of the program, the calls since the access before,
            each its kernel and scalars; None where the program is not read.
        work: The accesses of its work, indices into ``spans``, in order.

    Returns:
        Per access of ``work``, its calls, or None where a span among them is
        not read.
    """
    priced: list[tuple[tuple[int, tuple], ...] | None] = []
    bounds = [-1, *work[:-1], len(spans) - 1] if work else []
    for k, at in enumerate(work):
        end = at if k < len(work) - 1 else bounds[-1]
        between = spans[bounds[k] + 1 : end + 1]
        priced.append(
            None
            if any(span is None for span in between)
            else tuple(call for span in between for call in span)
        )
    return priced


# Each region's least depths over the values its image serves, by what decides
# them (``least_depths``): composed anew for each build, they are the analysis at
# every balance point.
_LEASTS: dict[Hashable, dict[Edge, int]] = {}


def least_depths(
    region: Region,
    recording: Recording,
    device: Device,
    match: Sequence[int] | None = None,
) -> dict[Edge, int]:
    """Return each of ``region``'s edges' least depth over every value of ``recording`` it is built for: one image serves every call.

    The analysis at every point of the grid of the balance points
    (``Derivation.balanced_at``) of the values the steps of one dataflow read
    (joined by edges, shared cores or a host stream several read), the
    others at their tops; each edge at the most any asks. Then, a value alone (the
    others at their tops), on each class ``r + kL`` of its period past where
    it settles (``Derivation.settling``): an edge's least is read at the
    class's first two values and at its middle and last ones, and where those
    are not one polynomial of degree two in ``k``, or it peaks between them,
    at every value of the class. Kept a process by what decides it
    (``_LEASTS``).

    Args:
        region: The region.
        recording: The recording it is built in.
        device: The device it is built for.
        match: The match built (``Recording.occurrences``); None for its first.

    Raises:
        NotImplementedError: What the analysis does not model at one of
            them, or more than ``BALANCED_POINTS`` analyses to take.
        ValueError: A per-call value no limit of the recording bounds
            (``Derivation``).
    """
    matches = recording.occurrences(Entry(region)) if match is None else (tuple(match),)
    key = None
    if matches:
        steps = [recording.steps[s] for s in matches[0]]
        bound = [
            (k, b)
            for k, step in enumerate(steps)
            for b in recording.bindings
            if b.op is step.op
        ]
        readers, _ = recording.users()
        # An output read past the region drains to the host too, as the
        # profile's other steps decide.
        kept = tuple(
            (k, b.name)
            for k, step in enumerate(steps)
            for b, h in zip(step.op.buffers, step.slots)
            if b.drains
            and (
                set(readers.get(h.ref().root, ())) - set(matches[0])
                or h.ref().root in recording.held
            )
        )
        key = (
            repr(region),
            tuple(step.op.design_key() for step in steps),
            tuple(sorted((k, b.member.name, repr(b.expression)) for k, b in bound)),
            tuple(
                (name, recording.value_range(name))
                for name in sorted({b.expression.value.name for _, b in bound})
            ),
            kept,
            device.resolve().name,
        )
        if key in _LEASTS:
            return dict(_LEASTS[key])
    # Its members built alone once for every analysis it takes.
    designs = Designs()
    walks: dict[tuple, np.ndarray] = {}
    derivation = Derivation(
        region, recording, device, match=match, designs=designs, walks=walks
    )
    tops = dict(derivation.values)
    seen: dict[tuple, dict[Edge, int]] = {}
    # The steps one dataflow joins (edges, shared cores, one host stream read
    # by several), whose values may interact; apart, they do not.
    readers: dict[str, set[int]] = {}
    for inflow in region.inflows:
        readers.setdefault(inflow.buffer, set()).add(inflow.consumer)
    parts = [{k} for k in range(len(derivation.match))]
    for group in [
        *({e.producer, e.consumer} for e in region.edges),
        *(set(g) for g in region.workers),
        *readers.values(),
    ]:
        joined = set(group).union(*(p for p in parts if p & group))
        parts = [p for p in parts if not p & group] + [joined]
    reads = {
        frozenset(steps): {
            b.expression.value.name
            for b in recording.bindings
            for k in steps
            if b.op is recording.steps[derivation.match[k]].op
        }
        for steps in parts
    }
    least: dict[Edge, int] = {}
    axes = []
    # Values whose runs of one analysis are read off their words.
    segmented: set[str] = set()
    for names in reads.values():
        grid = []
        for name in sorted(names):
            admitted = recording.value_range(name)
            if admitted is None:
                continue
            points = derivation.segments(name, *admitted)
            if points is not None:
                segmented.add(name)
                grid.append((name, *admitted, points))
                continue
            points = derivation.balanced_at(name, *admitted)
            if points is None:
                raise NotImplementedError(
                    f"holding {region}'s least depths over {name} in "
                    f"{list(admitted)} takes more than {BALANCED_POINTS} analyses"
                )
            grid.append((name, *admitted, points))
        if math.prod(len(points) for *_, points in grid) > BALANCED_POINTS:
            raise NotImplementedError(
                f"holding {region}'s least depths over the grid of "
                f"{[name for name, *_ in grid]}' balance points takes more than "
                f"{BALANCED_POINTS} analyses"
            )
        for at in itertools.product(*(points for *_, points in grid)):
            values = {**tops, **{name: v for (name, *_), v in zip(grid, at)}}
            for edge, depth in _least_at(
                region,
                recording,
                device,
                derivation.match,
                values,
                seen,
                designs,
                walks,
            ).items():
                least[edge] = max(least.get(edge, 0), depth)
        axes += grid
    # A class's least is held to a polynomial of degree two in k, and a value
    # of one dataflow's grid is read on it with the others at their tops.
    for name, lo, hi, _ in axes:
        if name in segmented:
            continue  # every run was read
        first, period = derivation.settling(name, lo, hi)
        size = hi - first + 1
        if 3 * period >= size:
            continue  # every value was a balance point
        # Offsets of the class's first, second, middle and last values.
        middle = size // 2 // period * period
        last = (size - period) // period * period
        for r in range(period):
            samples = [
                _least_at(
                    region,
                    recording,
                    device,
                    derivation.match,
                    {**tops, name: first + r + k},
                    seen,
                    designs,
                    walks,
                )
                for k in (0, period, middle, last)
            ]
            held = _class_least(middle // period, last // period, samples)
            if held is not None:
                for edge, depth in held.items():
                    least[edge] = max(least.get(edge, 0), depth)
                continue
            every = range(first + r, hi + 1, period)
            if len(every) > BALANCED_POINTS:
                raise NotImplementedError(
                    f"{region}'s least depths over {name} peak between its "
                    f"balance points on the class {first + r} + k * {period}; "
                    f"reading every value of it takes more than "
                    f"{BALANCED_POINTS} analyses"
                )
            for v in every:
                values = {**tops, name: v}
                for edge, depth in _least_at(
                    region,
                    recording,
                    device,
                    derivation.match,
                    values,
                    seen,
                    designs,
                    walks,
                ).items():
                    least[edge] = max(least.get(edge, 0), depth)
    if key is not None:
        _LEASTS[key] = dict(least)
    return least


def _least_at(
    region: Region,
    recording: Recording,
    device: Device,
    match: Sequence[int],
    values: Mapping[str, int],
    seen: dict[tuple, dict[Edge, int]],
    designs: Designs,
    walks: dict[tuple, np.ndarray],
) -> dict[Edge, int]:
    """Return ``region``'s least depths at ``match`` and ``values``, once a ``least_depths`` (``seen``), builds and walks shared (``designs``, ``walks``)."""
    point = tuple(sorted(values.items()))
    if point not in seen:
        seen[point] = (
            Derivation(
                region,
                recording,
                device,
                values,
                match=match,
                designs=designs,
                walks=walks,
            )
            .analysis()
            .min_depth
        )
    return seen[point]


def _class_least(
    middle: int, last: int, samples: Sequence[Mapping[Edge, int]]
) -> dict[Edge, int] | None:
    """Return each edge's most over a class's least read at ``k`` = 0, 1, ``middle`` and ``last``; None where every value of the class must be read.

    Every value is read where an edge's four reads are no polynomial of
    degree two in ``k`` (its counts', ``Derivation.settling``), or one
    peaking between them above them all.
    """
    most: dict[Edge, int] = {}
    for edge in set().union(*samples):
        d0, d1, dm, dz = (Fraction(read.get(edge, 0)) for read in samples)
        # Newton's form through (0, d0), (1, d1), (last, dz).
        b = d1 - d0
        a = ((dz - d0) / last - b) / (last - 1)
        if a * middle * (middle - 1) + b * middle + d0 != dm:
            return None
        vertex = Fraction(1, 2) - b / (2 * a) if a < 0 else None
        if (
            vertex is not None
            and 0 < vertex < last
            and max(
                a * k * (k - 1) + b * k + d0
                for k in (math.floor(vertex), math.ceil(vertex))
            )
            > max(d0, d1, dm, dz)
        ):
            return None
        most[edge] = int(max(d0, d1, dm, dz))
    return most


def analyze(
    region: Region,
    recording: Recording,
    device: Device,
    values: Mapping[str, int] | None = None,
    rates: Mapping[int, float] | None = None,
) -> Analysis:
    """Analyze ``region`` of ``recording`` on ``device``, the device every operator is built for, for one call at ``values``.

    Args:
        region: The composed region.
        recording: The recording its steps are matched in.
        device: The device.
        values: The call's per-call values, by name; one it leaves out is
            the largest the recording's limits admit (``Derivation``).
        rates: The device's measured DDR rates (``Analysis.rates``).

    Raises:
        NotImplementedError: What the analysis does not model yet
            (``Derivation``).
        ValueError: The region matches none of the recording's steps, or a
            per-call value the call leaves out is bounded nowhere.
    """
    return Derivation(region, recording, device, values, rates).analysis()
