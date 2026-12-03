# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Recording a graph: the handles it threads and the steps it records."""

from __future__ import annotations

import bisect
import copy
import dataclasses
import hashlib
import heapq
import itertools
import logging
import math
import re
from collections import Counter
from collections.abc import (
    Callable,
    Collection,
    Hashable,
    Iterable,
    Iterator,
    Mapping,
    Sequence,
)
from typing import TYPE_CHECKING, Any

import numpy as np
from aie.dialects.aie import WireBundle, get_target_model
from aie.helpers.taplib import Affine, PerCall, TensorAccessPattern
from aie.iron import In, InOut, Out
from aie.iron.device import Device
from aie.utils import bfp
from aie.utils.compile.jit.params import OperatorParam
from aie.utils.verify import Tolerance, compare
from ml_dtypes import bfloat16

from ..declare import Operator, Value
from ..declare.composition import (
    Configuration,
    Entry,
    Member,
    Region,
    Scope,
    StateLayout,
    Unschedulable,
)
from ..declare.operand import axis_of, concrete, lane_streams
from ..declare.operator import graph_recorder
from ..declare.profile import Profile, Version
from ..design import OperatorDesign
from ..design.design import BuiltArray
from ..image.packaging import Kind, Plan
from ..image.step import BufferRef, Edge, SequenceStep
from ..testing import draws
from .coded import CodedWeight, encode_all
from .handle import (
    Buffer,
    Dense,
    Gather,
    Handle,
    State,
    Strided,
    Weight,
    _count,
    _Param,
    _rescale_bounds,
    is_operand,
)

if TYPE_CHECKING:
    # compiled imports this module.
    from .compiled import Graph

logger = logging.getLogger(__name__)


@dataclasses.dataclass
class Step:
    op: Operator
    slots: list  # one handle per declared buffer
    inputs: list
    outputs: list
    # The ids a per-call gather takes, on both its steps: the reference
    # gathers by them where the table is read, and skips the step that
    # writes the table's words.
    gather: Handle | None = None
    # A part of a step split by fission (``Recording.fissioned``): the
    # operator that step ran, and the part's share of its work.
    whole: Operator | None = None
    part: tuple[str, int, int] | None = None

    def refs(self) -> tuple[BufferRef, ...]:
        """Where each declared buffer of the step is."""
        return tuple(h.ref() for h in self.slots)

    def roots(self) -> tuple[list[str], list[str]]:
        """Return the buffer roots this step fills and those it drains, a root once per buffer naming it."""
        return SequenceStep(self.op, self.refs()).roots()

    def conflicts(self, other: Step, apart: Collection[tuple[str, str]] = ()) -> bool:
        """Whether one of the two steps writes bytes the other reads or writes, but for ``apart``'s pairs of their buffer names (``SequenceStep.conflicts``)."""
        return SequenceStep(self.op, self.refs()).conflicts(
            SequenceStep(other.op, other.refs()), apart
        )


@dataclasses.dataclass(frozen=True)
class HostStep:
    """``fn(*reads, *writes)`` on the host before step ``at``.

    Each read is as the device left it, cut to its bounds; each write is
    a part of a state no step writes, holding what ``fn`` last wrote there.
    """

    at: int
    fn: Callable[..., None]
    reads: tuple[Handle, ...]
    writes: tuple[Handle, ...]


@dataclasses.dataclass(frozen=True)
class Encoder:
    """How the host turns an input into the ``words`` the device reads.

    From ``buffer``'s device address: ``encode(input, address, valid)``,
    with ``valid`` the call's ``bound`` on the input's rows, or None.
    """

    buffer: str
    encode: Callable[[np.ndarray, int, int | None], np.ndarray]
    bound: Affine | None = None
    words: int = 0

    def __call__(
        self, tensor: np.ndarray, address: int, values: Mapping[str, int]
    ) -> np.ndarray:
        valid = None if self.bound is None else self.bound.evaluate(values)
        return self.encode(tensor, address, valid)


@dataclasses.dataclass(frozen=True)
class Binding:
    """A graph value bound to one operator's value member.

    Written per call as ``expression``.
    """

    op: Operator
    member: Value
    expression: Affine

    @property
    def symbol(self) -> str:
        return self.member.symbol


@dataclasses.dataclass(frozen=True)
class Limit:
    """A per-call ``expression``, plus ``plus`` where given (a second value's).

    A view of ``view`` holds it in ``[lo, hi)``.
    """

    expression: Affine
    lo: int
    hi: int
    view: str
    plus: Affine | None = None

    def evaluate(self, values: Mapping[str, int]) -> int:
        at = self.expression.evaluate(values)
        return at if self.plus is None else at + self.plus.evaluate(values)

    def __str__(self) -> str:
        return str(self.expression) + ("" if self.plus is None else f" + {self.plus}")


def _take_views(cls, operands, kwargs, values):
    """Hand each view operand's pattern to the operator (``cls.accept_views``).

    Stand its parent in. Where the operator copies views
    (``cls.copies_views``), every leading operand is a pattern, a bound on
    one view bounds the others alike, and a source with a per-call repeat
    or length (``Handle.at``) takes them itself; else an operand that is no
    view stays as given.

    Raises:
        NotImplementedError: A view the operator does not copy is bounded,
            repeated or moved per call.
    """
    given = operands[: len(cls.accept_views)]
    held = next((h for h in given if h.valid), None) if cls.copies_views else None
    if held is not None and len(held.valid) == 1:
        ((axis, count),) = held.valid.items()
        for i, (param, _) in enumerate(cls.accept_views):
            if i < len(given) and given[i].valid:
                continue
            if i >= len(given):
                kwargs.setdefault(param, TensorAccessPattern.full(held.shape))
            elif given[i].shape != held.shape:
                raise ValueError(
                    f"{given[i]!r} is every row of a {given[i].shape} view while "
                    f"{held!r} moves {count} on axis {axis}; bound it alike"
                )
            kwargs.setdefault(f"{param}_bound", axis)
            values[f"{param}_valid"] = count
    out = []
    for i, h in enumerate(operands):
        view = h.layout if isinstance(h.layout, Strided) else None
        if i >= len(cls.accept_views):
            if view is not None:
                raise TypeError(
                    f"{cls.__name__} takes a contiguous operand at position {i}, "
                    f"not the view {h!r}; Copy takes views"
                )
            out.append(h)
            continue
        param, offset_member = cls.accept_views[i]
        if not cls.copies_views:
            # The view stays the operand, its pattern the operator's to walk
            # its buffer by (``Operand.view``).
            if view is not None:
                if (
                    h.valid
                    or not isinstance(view.tap, TensorAccessPattern)
                    or view.repeat is not None
                    or view.length is not None
                    or view.offset is not None
                ):
                    raise NotImplementedError(
                        f"{cls.__name__} reading {h!r}, a view bounded, repeated, "
                        f"of several walks or moved per call, is not built yet: "
                        f"only a copy takes one"
                    )
                kwargs.setdefault(param, view.tap)
            out.append(h)
            continue
        tap = TensorAccessPattern.full(h.shape or (1,)) if view is None else view.tap
        offset = None if view is None else view.offset
        if (
            offset is not None
            and isinstance(tap, TensorAccessPattern)
            and isinstance(tap.offset, (int, np.integer))
            and tap.offset
        ):
            # Moved per call, so views a fixed offset apart share one design.
            offset = offset + int(tap.offset)
            tap = TensorAccessPattern(tap.tensor_dims, 0, tap.sizes, tap.strides)
        kwargs.setdefault(param, tap)
        if view is not None and (view.repeat is not None or view.length is not None):
            if i:
                raise ValueError(f"{h!r}: a per-call repeat or length is a source's")
            if view.length is not None:
                kwargs.setdefault(f"{param}_bound", 1)
                values[f"{param}_valid"] = view.length
            if view.repeat is not None:
                kwargs.setdefault(f"{param}_repeat", True)
                for k, r in enumerate(view.repeat):
                    values[f"{param}_repeats{k}"] = r - 1
        elif h.valid:
            (axis, count), *more = h.valid.items()
            if more:
                raise ValueError(f"{h!r}: a copy takes one bounded axis")
            kwargs.setdefault(f"{param}_bound", axis)
            values[f"{param}_valid"] = count
        if view is None:
            out.append(dataclasses.replace(h, valid={}))
            continue
        if offset is not None:
            values[offset_member] = offset
        # What the pattern walks: the whole buffer, in the pattern's shape.
        walked = view.tap[0] if isinstance(view.tap, tuple) else view.tap
        out.append(Handle(h.buffer, concrete(walked.tensor_dims, walked), h.dtype))
    return out


# Call ``j``'s inputs, outputs and per-call values in a version running several
# calls in one command (``Recording.repeated``).
CALL_SUFFIX = "__call{}"
# What call ``j`` of such a version carries into call ``j + 1``.
CARRY_SUFFIX = "__carry{}"
# What a step run again (``Recording.recomputed``) writes for its reader ``r``.
AGAIN_SUFFIX = "__again{}"
# What part ``k`` of step ``s`` split by fission (``Recording.fissioned``)
# reads gathered or writes as a partial, and the running sum after it.
PART_SUFFIX = "__part{}_{}"
SUM_SUFFIX = "__sum{}_{}"


@dataclasses.dataclass(frozen=True)
class _CallNames:
    """What one call of a repeated version names its own (``Recording.repeated``).

    Attributes:
        buffers: Its own buffer for each of the version's own, by name.
        values: Its own per-call value for each of the version's, by name.
    """

    buffers: dict[str, Buffer]
    values: dict[str, PerCall]

    def expression(self, e: Affine | None) -> Affine | None:
        """Return ``e`` over this call's own value; None for None."""
        return (
            None
            if e is None
            else dataclasses.replace(e, value=self.values[e.value.name])
        )

    def handle(self, h: Handle) -> Handle:
        """Return ``h`` on this call's own buffer, where it has one, its bounds over its own values."""
        return dataclasses.replace(
            h,
            buffer=self.buffers.get(h.buffer.name, h.buffer),
            valid={axis: self.expression(n) for axis, n in h.valid.items()},
        )


@dataclasses.dataclass(frozen=True)
class _Stacking:
    """What a merged version stacks along the leading axis, ``calls`` calls' at once (``Recording.merged``).

    Attributes:
        buffers: Each stacked buffer, by name, at its stacked shape.
        calls: The calls stacked.
    """

    buffers: dict[str, Buffer]
    calls: int

    def handle(self, h: Handle) -> Handle:
        """Return ``h`` on its stacked buffer, whole, where it has one."""
        stacked = self.buffers.get(h.buffer.name)
        if stacked is None:
            return h
        return dataclasses.replace(h, buffer=stacked, shape=stacked.shape)


@dataclasses.dataclass(frozen=True)
class _Placing:
    """Where one call of a graph recorded at another capacity finds its buffers in the version it runs as (``Recording._over``).

    Attributes:
        held: The version's input and returned output buffers, by name.
        moved: Those the call holds at another shape, each a run of it.
        runs: Each moved buffer's run, in bytes.
        buffers: The call's own intermediates, by its recording's names.
        call: Which run of each moved buffer the call takes.
    """

    held: dict[str, Buffer]
    moved: frozenset[str]
    runs: dict[str, int]
    buffers: dict[str, Buffer]
    call: int

    def handle(self, h: Handle) -> Handle:
        """Return ``h`` on the version's buffer, a moved one's run as a contiguous part of it, or on the call's own.

        Raises:
            NotImplementedError: ``h`` views a moved buffer other than as a
                contiguous run.
        """
        n = h.buffer.name
        if n not in self.held:
            return dataclasses.replace(h, buffer=self.buffers.get(n, h.buffer))
        if n not in self.moved:
            return dataclasses.replace(h, buffer=self.held[n])
        if not isinstance(h.layout, Dense):
            raise NotImplementedError(
                f"recorded at another capacity, {h!r} views {n} other than as a "
                f"contiguous run, which is not built yet"
            )
        start = (self.call * self.runs[n]) // bfp.itemsize(h.dtype)
        return dataclasses.replace(
            h, buffer=self.held[n], layout=Dense(start + (h.layout.offset or 0))
        )


def _rematched(
    part: Configuration | Region | Member, ops: Iterator[Operator]
) -> Configuration | Region | Member:
    """Return ``part`` with each step it names, depth-first, naming the next of ``ops`` by the same dims.

    Each member keeps the dims it names, each taken from its operator
    (``Profile.dims``); its tunables, where and how it runs are its own.
    """
    if isinstance(part, Member):
        op = next(ops)
        dims = Profile.dims(type(op), vars(op))
        return dataclasses.replace(
            part, dims={k: dims.get(k, v) for k, v in part.dims.items()}
        )
    return dataclasses.replace(
        part, parts=tuple(_rematched(sub, ops) for sub in part.parts)
    )


# Each operator's split verdict (``rows_apart``), by its parameters, dimension and shares.
_APART: dict[str, str | None] = {}

# Each laid-out walk's stride between positions, and whether it moves every
# position whole by it (``Recording.laid``), by the walk and its positions:
# each layer's state laid out alike is one arrangement.
_POSITION_STRIDES: dict[tuple, tuple[int, bool]] = {}


def rows_apart(
    op: Operator, dimension: str, shares: Sequence[tuple[int, int]]
) -> str | None:
    """Return why ``op``'s rows along ``dimension``, run apart in ``shares``, do not compute what they do together, or None where they do.

    As its reference says, on its own test draw: each share's operator on
    its share of each input sized by ``dimension`` (each other whole) holds
    its share of every output to the whole's, within two bf16 ulps (a
    float32 output within float32's own slack, an integer one exactly) of
    the largest output: as tight as a changed summation order allows. A row
    reading others (a causal window) or a per-call value placing it along
    the dimension (attention's queries along the keys) fails so, without a
    build; so does a draw or a reference that refuses the operator or a
    share of it.
    """
    key = repr(
        (
            type(op),
            dimension,
            tuple(shares),
            [vars(op)[n] for n in op.declaration.params],
        )
    )
    if key in _APART:
        return _APART[key]
    name = type(op).__name__
    why = None
    try:
        spec = {} if op.test is None or op.test.draw is None else op.test.draw(op)
        inputs = draws(op, **spec)
        whole = op._call_reference(inputs)
        for lo, hi in shares:
            try:
                part = op.replace(**{dimension: hi - lo})
            except ValueError as e:
                why = f"rows {lo} to {hi} make no {name}: {e}"
                break
            taken = {
                b.name: (
                    inputs[b.name]
                    if (axis := axis_of(b.dims, dimension, op)) is None
                    else np.take(
                        np.reshape(inputs[b.name], b.shape), range(lo, hi), axis=axis
                    ).reshape(made.host_shape)
                )
                for b, made in zip(op.inputs, part.inputs)
            }
            try:
                got = part._call_reference(taken)
            except (IndexError, ValueError) as e:  # a pattern of the whole's, say
                why = f"rows {lo} to {hi} apart are no {name} of them: {e}"
                break
            for b, made in zip(op.outputs, part.outputs):
                axis = axis_of(b.dims, dimension, op)
                expected = np.take(
                    np.reshape(whole[b.name], b.shape), range(lo, hi), axis=axis
                )
                dtype = np.dtype(made.host_dtype)
                scale = float(np.max(np.abs(expected), initial=0.0))
                tight = (
                    Tolerance.bf16_ulps(2, atol=scale * 2.0**-7)
                    if dtype == np.dtype(bfloat16)
                    else (
                        Tolerance.relative(1e-5, atol=scale * 1e-6)
                        if dtype.kind == "f"
                        else Tolerance.exact()
                    )
                )
                verdict = compare(np.reshape(got[b.name], made.shape), expected, tight)
                if not verdict:
                    why = (
                        f"rows {lo} to {hi} apart compute other {b.name} than "
                        f"together ({verdict.detail}): a row reads another, or a "
                        f"per-call value places it"
                    )
                    break
            if why is not None:
                break
    except (IndexError, NotImplementedError, ValueError) as e:
        why = f"its reference refuses its rows apart or together: {e}"
        logger.info("%s along %s: %s", name, dimension, why)
    _APART[key] = why
    return why


def _binding(op: Operator, name: str, value: PerCall | Affine) -> Binding:
    """Return ``op``'s per-call value ``name`` bound to ``value``, as the recorder binds it.

    An offset may floor; an extent's derived words take a linear or clamped
    expression (``_count``).
    """
    if isinstance(value, PerCall) or op.value(name).bounds is not None:
        value = _count(value)
    return Binding(op, op.value(name), value)


def _unsplit(
    part: Configuration | Region | Member,
) -> tuple[Configuration | Region | Member, list[tuple[int, list[Member]]]]:
    """Return ``part`` with each run of members splitting one step by fission one member naming the step whole, and each run's index in it and its members.

    A run is sibling members of one class, dims and dimension, each part
    starting where the one before ends (``Member.part``). An edge or an
    inflow follows its steps, one between two parts of a run goes, and so do
    workers and phases: the result is matched, not built.
    """
    if isinstance(part, Member):
        return part, []
    groups: list[list[Member | Region | Configuration]] = []
    for sub in part.parts:
        last = groups[-1][-1] if groups else None
        if (
            isinstance(sub, Member)
            and sub.part is not None
            and isinstance(last, Member)
            and last.part is not None
            and (last.cls, last.dims, last.part[0], last.part[2])
            == (sub.cls, sub.dims, sub.part[0], sub.part[1])
        ):
            groups[-1].append(sub)
        else:
            groups.append([sub])
    to: dict[int, int] = {}
    runs: list[tuple[int, list[Member]]] = []
    parts: list[Member | Region | Configuration] = []
    old = new = 0
    for group in groups:
        first = group[0]
        if isinstance(first, Member) and first.part is not None:
            to.update((old + k, new) for k in range(len(group)))
            runs.append((new, list(group)))
            parts.append(dataclasses.replace(first, part=None))
            old, new = old + len(group), new + 1
            continue
        inner, nested = _unsplit(first)
        size = len(first.steps())
        to.update((old + k, new + k) for k in range(size))
        runs += [(new + at, members) for at, members in nested]
        parts.append(inner)
        old, new = old + size, new + len(inner.steps())
    if isinstance(part, Configuration):
        return dataclasses.replace(part, parts=tuple(parts)), runs
    return (
        Region(
            tuple(parts),
            tuple(
                dataclasses.replace(e, producer=to[e.producer], consumer=to[e.consumer])
                for e in part.edges
                if e.producer == e.consumer or to[e.producer] != to[e.consumer]
            ),
            tuple(
                dataclasses.replace(i, consumer=to[i.consumer]) for i in part.inflows
            ),
        ),
        runs,
    )


def _match_shape(part: Region | Member) -> tuple:
    """Return what ``occurrences`` matches ``part`` by: its class and dims per member, in its nesting shape, not its tunables.

    Two parts of this shape have the same candidate recorded steps
    (``Recording.occurrences``'s ``fits``), so swapping them is only ever
    ruled out by their wiring, not by a tunable an entry sets rather than
    matches.
    """
    if isinstance(part, Member):
        return (part.cls, tuple(sorted(part.dims.items())), part.part)
    return (Region, tuple(_match_shape(p) for p in part.parts))


def _in_recorded_order(
    part: Configuration | Region | Member,
    wiring: tuple[Counter, Counter],
    first: int = 0,
) -> list[tuple[int, int]]:
    """Return the pairs of ``part``'s steps, by depth-first index from ``first``, a match runs the first of before the second.

    A configuration's steps all in recorded order. A region's parts in any
    order its edges allow, but for two alike parts that swapping maps the
    root's ``wiring`` onto itself (each edge and inflow by its steps'
    depth-first indices, its own local ones cleared, counted): the one
    listed first runs first, so a match and its swap are one match.
    """
    if isinstance(part, Member):
        return []
    if isinstance(part, Configuration):
        count = len(part.steps())
        return [(s, s + 1) for s in range(first, first + count - 1)]
    pairs: list[tuple[int, int]] = []
    starts = []
    at = first
    for sub in part.parts:
        pairs += _in_recorded_order(sub, wiring, at)
        starts.append(at)
        at += len(sub.steps())
    edges, inflows = wiring
    shapes = [_match_shape(p) for p in part.parts]
    for (i, a), (j, b) in itertools.combinations(enumerate(part.parts), 2):
        if shapes[i] != shapes[j]:
            continue
        size = len(a.steps())
        swap = {starts[i] + k: starts[j] + k for k in range(size)}
        swap |= {v: k for k, v in swap.items()}
        swapped = Counter(
            {(e, swap.get(p, p), swap.get(c, c)): n for (e, p, c), n in edges.items()}
        )
        fed = Counter({(f, swap.get(c, c)): n for (f, c), n in inflows.items()})
        if swapped == edges and fed == inflows:
            pairs.append((starts[i], starts[j]))
    return pairs


def _nested(
    part: Configuration | Region | Member, match: Sequence[int], first: int = 0
) -> int | frozenset:
    """Return the steps ``match`` puts ``part``'s on, from depth-first index ``first``: a member's step, a region's or configuration's parts' as a set."""
    if isinstance(part, Member):
        return match[first]
    nested = []
    at = first
    for sub in part.parts:
        nested.append(_nested(sub, match, at))
        at += len(sub.steps())
    return frozenset(nested)


@dataclasses.dataclass
class _Matcher:
    """Places an entry's steps on recorded steps, every way ``Recording.occurrences`` admits.

    Attributes:
        fits: Each entry step's candidate recorded steps, ascending.
        edges: Each edge as ``(producer, output, consumer, input)``, entry
            step indices and operand names.
        inflows: Each inflow as ``(buffer, consumer, input)``.
        names: Each recorded step's buffer root by operand name.
        before: Each pair of entry steps whose first runs before the second
            in recorded order (``_in_recorded_order``).
        places: Each recorded step's place in recorded order
            (``Recording.places``).
    """

    fits: list[list[int]]
    edges: list[tuple[int, str, int, str]]
    inflows: list[tuple[str, int, str]]
    names: list[dict[str, str]]
    before: list[tuple[int, int]]
    places: Sequence[int]
    # Each entry step's fits by the root one of its operands names, built
    # as an edge first asks for it.
    _by_root: dict[tuple[int, str], dict[str, list[int]]] = dataclasses.field(
        default_factory=dict
    )
    # The entry steps ``before`` runs each one after, and before, transitively.
    _earlier: list[set[int]] = dataclasses.field(init=False)
    _later: list[set[int]] = dataclasses.field(init=False)

    def __post_init__(self) -> None:
        count = len(self.fits)
        self._earlier = [set() for _ in range(count)]
        self._later = [set() for _ in range(count)]
        # Every pair runs from a lower depth-first index to a higher one.
        for a, b in sorted(self.before, key=lambda pair: pair[1]):
            self._earlier[b] |= self._earlier[a] | {a}
        for a, b in sorted(self.before, key=lambda pair: -pair[0]):
            self._later[a] |= self._later[b] | {b}

    def matches(self) -> list[tuple[int, ...]]:
        """Return every match, in ascending (lexicographic) order of its steps' places.

        A match puts each entry step on one of its fits, a step apiece, in
        the recorded order ``before`` names, each edge's producer writing
        through its output the root its consumer reads through its input,
        and each inflow's consumer reading its buffer. Steps are placed
        joined to one already placed where one is (each then looked up by
        the buffer the edge names), else the one with the fewest fits, so
        an edge prunes as soon as its first end is placed. An entry of no
        steps matches nothing.
        """
        count = len(self.fits)
        if not count:
            return []
        joined = [set() for _ in range(count)]
        for p, _, c, _ in self.edges:
            joined[p].add(c)
            joined[c].add(p)
        order: list[int] = []
        while len(order) < count:
            free = [i for i in range(count) if i not in order]
            near = [i for i in free if joined[i] & set(order)]
            order.append(min(near or free, key=lambda i: (len(self.fits[i]), i)))
        placed: dict[int, int] = {}
        found: list[tuple[int, ...]] = []
        levels = [iter(self.candidates(order[0], placed))]
        while levels:
            k = len(levels) - 1
            placed.pop(order[k], None)
            s = next(levels[k], None)
            if s is None:
                levels.pop()
                continue
            placed[order[k]] = s
            if k + 1 == count:
                found.append(tuple(placed[i] for i in range(count)))
            else:
                levels.append(iter(self.candidates(order[k + 1], placed)))
        return sorted(found, key=lambda match: [self.places[s] for s in match])

    def candidates(self, i: int, placed: Mapping[int, int]) -> list[int]:
        """Return the steps entry step ``i`` may take beside those ``placed``.

        In the recorded order ``before`` names with them and none of
        theirs, each edge to a placed step (or a self-loop) joined, each of
        its inflows read.
        """
        pool = self.fits[i]
        for p, output, c, input in self.edges:
            if c == i and p in placed:
                root = self.names[placed[p]].get(output)
                pool = [] if root is None else self._rooted(i, input).get(root, [])
                break
            if p == i and c in placed:
                root = self.names[placed[c]].get(input)
                pool = [] if root is None else self._rooted(i, output).get(root, [])
                break
        lo = max(
            (self.places[s] for j, s in placed.items() if j in self._earlier[i]),
            default=-1,
        )
        hi = min(
            (self.places[s] for j, s in placed.items() if j in self._later[i]),
            default=len(self.names),
        )
        taken = set(placed.values())
        at = dict(placed)
        kept = []
        for s in pool:
            if not lo < self.places[s] < hi or s in taken:
                continue
            at[i] = s
            if all(
                self.names[at[p]].get(output) is not None
                and self.names[at[p]].get(output) == self.names[at[c]].get(input)
                for p, output, c, input in self.edges
                if i in (p, c) and p in at and c in at
            ) and all(
                self.names[s].get(input) == buffer
                for buffer, c, input in self.inflows
                if c == i
            ):
                kept.append(s)
        return kept

    def _rooted(self, i: int, operand: str) -> dict[str, list[int]]:
        """Return entry step ``i``'s fits by the root they name through ``operand``, ascending."""
        key = (i, operand)
        if key not in self._by_root:
            rooted: dict[str, list[int]] = {}
            for s in self.fits[i]:
                root = self.names[s].get(operand)
                if root is not None:
                    rooted.setdefault(root, []).append(s)
            self._by_root[key] = rooted
        return self._by_root[key]


class NotLegalAtCapacity(Unschedulable):
    """The graph recorded at another capacity refuses it, or a variant's entry matches none of its steps there.

    Raised by ``Recording.recorded_at`` and ``Recording.selected``.
    """


def version_key(inputs: Mapping[str, tuple[tuple[int, ...], Any]]) -> Version:
    """Return the key of a graph's version for ``inputs`` (each input's shape and dtype, by name, in the order its body takes them)."""
    return tuple(
        (name, tuple(int(n) for n in shape), bfp.dtype_name(dtype))
        for name, (shape, dtype) in inputs.items()
    )


def kept_on_chip(
    op: Operator,
    names: Mapping[str, str],
    pins: Mapping[str, tuple[int, ...]] | None = None,
) -> Operator:
    """Return ``op`` with each input ``names`` maps to the buffer it reads sent from a memtile, as that buffer's fill left it there.

    Kept so (``Operator.resident``), each lane's elements a call as ``op``'s own sequence sends them
    (``lane_streams``), kept by a symbol the buffer names, each lane on the
    memtile of the column ``pins`` gives the buffer (``pinned``), else on
    one the placer chooses. Run under the device ``op`` resolves for.

    Raises:
        NotImplementedError: ``op``'s sequence sends another buffer on such
            an input's lanes, or places, sizes or repeats it per call.
    """
    streams: dict[str, list[tuple[int, str, TensorAccessPattern, bool]]]
    streams = {name: [] for name in names}
    token = lane_streams.set(streams)
    try:
        BuiltArray(OperatorDesign(op.resolved())).program().resolve_program()
    finally:
        lane_streams.reset(token)
    resident = []
    for name, root in names.items():
        counts: dict[int, int] = {}
        for lane, source, tap, per_call in streams[name]:
            if source != name or per_call:
                raise NotImplementedError(
                    f"keeping {root} resident on chip, which "
                    f"{type(op).__name__}.{name} reads, is not built yet: "
                    + (
                        f"its lanes also carry {source}"
                        if source != name
                        else "a per-call value places, sizes or repeats it"
                    )
                )
            counts[lane] = counts.get(lane, 0) + math.prod(concrete(tap.sizes, tap))
        # Its name spelled as a symbol may meet another's (a.b, a_b): the
        # digest of the name itself keeps each buffer's apart.
        spelled = re.sub(r"\W", "_", root)
        digest = hashlib.sha256(root.encode()).hexdigest()[:8]
        resident.append(
            (
                name,
                f"kept_{spelled}_{digest}",
                tuple(counts[k] for k in sorted(counts)),
                (pins or {}).get(root, ()),
            )
        )
    return op.replace(resident=tuple(resident)).resolved()


class NoMemtileHolds(ValueError):
    """No assignment of the lanes kept on chip to memtiles holds them all."""


# settleResidents aligns each resident to a core's widest vector access: 64
# bytes on npu2, 32 on npu1; the target model's binding does not say which.
RESIDENT_ALIGN = 64

# The steps `pinned` searches for a spread, then best fit, before it waits.
_SPREAD_STEPS, _FIT_STEPS = 5_000, 20_000


def pinned(
    lanes: Mapping[str, Sequence[int]],
    device: Device,
    together: Sequence[Collection[str]] = (),
) -> dict[str, tuple[int, ...]]:
    """Return the memtile column each lane of each kept buffer is pinned to, by buffer.

    ``lanes`` gives each buffer's lanes' bytes, and ``together`` the
    buffers each configuration reading them reads at once. A memtile holds
    its bytes, each lane at its size aligned as mlir-aie places a resident,
    and as many lanes one configuration reads as it has DMA channels
    sending (the fill streams a memtile's lanes in turn on one). An exact
    search: the lanes largest first, each on the memtile with the most room,
    its own column (``k mod`` columns) first of a tie, backtracking where
    the rest do not fit, so lanes spread one to a column and share a
    memtile only where they must; past a few thousand steps (near full),
    best fit, which finds a tight assignment sooner. A branch is cut where
    the rest pass the bytes free, the lanes every memtile could still take
    (smallest first), or the channels a configuration's lanes have left; a
    state that failed is not tried again, and a buffer's interchangeable
    lanes are searched in one order of columns, each then given its own
    column where it can.

    Raises:
        NoMemtileHolds: No assignment holds every lane.
        NotImplementedError: The search runs past its steps without an answer.
    """
    model = get_target_model(device.resolve())
    row = next(r for r in range(model.rows()) if model.is_mem_tile(0, r))
    capacity = model.get_mem_tile_size()
    sending = model.get_num_source_switchbox_connections(0, row, WireBundle.DMA)
    order = sorted(
        (
            (-(-n // RESIDENT_ALIGN) * RESIDENT_ALIGN, root, k)
            for root in lanes
            for k, n in enumerate(lanes[root])
        ),
        key=lambda lane: (-lane[0], lane[1], lane[2]),
    )
    groups = {
        root: [g for g, members in enumerate(together) if root in members]
        for root in lanes
    }
    # Each lane's run, the lanes of one buffer and size: its first lane and length.
    firsts: list[int] = []
    for i, (n, root, _) in enumerate(order):
        firsts.append(firsts[-1] if i and order[i - 1][:2] == (n, root) else i)
    runs = [(first, firsts.count(first)) for first in firsts]
    # The bytes of the rest's smallest lanes, by lanes taken, from each lane on.
    smallest = [
        list(itertools.accumulate(n for n, _, _ in reversed(order[i:])))
        for i in range(len(order))
    ]
    # Each configuration's lanes, from each lane on.
    left = [
        [sum(root in members for _, root, _ in order[i:]) for members in together]
        for i in range(len(order))
    ]
    free = [capacity] * device.cols
    read = [[0] * len(together) for _ in range(device.cols)]
    column: dict[tuple[str, int], int] = {}
    failed: set[tuple] = set()
    # Steps left in this pass of the search.
    left_steps = [0]

    def place(i: int, spread: bool) -> bool | None:
        """Pin lanes ``i`` on: True where they fit, False where none can, None out of steps."""
        if i == len(order):
            return True
        left_steps[0] -= 1
        if left_steps[0] < 0:
            return None
        n, root, k = order[i]
        # A buffer's lanes of one size are interchangeable: each takes a column
        # at or after the one before, so one of their orders is searched.
        first, length = runs[i]
        run = first < i
        low = column[root, order[i - 1][2]] if run else 0
        states = [(free[c], tuple(read[c])) for c in range(len(free))]
        state = (i, tuple(sorted(states)), tuple(sorted(states[low:])) if run else ())
        if (
            state in failed
            or smallest[i][-1] > sum(f for f in free if f >= order[-1][0])
            or sum(bisect.bisect_right(smallest[i], f) for f in free) < len(order) - i
            or any(
                left[i][g] > sum(sending - counts[g] for counts in read)
                for g in range(len(together))
            )
        ):
            return False
        target = -1
        if not spread:
            # Best fit, the lowest column of a tie, so a state tried stands for
            # every later column in it.
            candidates = sorted(range(low, len(free)), key=lambda c: (free[c], c))
        elif run:
            # As the run would spread from its first lane's column on; else
            # the most room, the lowest column of a tie.
            start = column[root, order[first][2]]
            ahead = len(free) - start
            target = sorted(start + x % ahead for x in range(length))[i - first]
            candidates = [target] + sorted(
                (c for c in range(low, len(free)) if c != target),
                key=lambda c: (-free[c], c),
            )
        else:
            if length > 1:
                target = k % len(free)
            candidates = sorted(
                range(len(free)), key=lambda c: (-free[c], c != k % len(free), c)
            )
        tried = set()
        for c in candidates:
            if free[c] < n or any(read[c][g] == sending for g in groups[root]):
                continue
            # A state's lowest column stands for its later ones, which leave a
            # run's later lanes fewer; a target, tried out of order, for none.
            if c != target:
                if (free[c], tuple(read[c])) in tried:
                    continue
                tried.add((free[c], tuple(read[c])))
            free[c] -= n
            for g in groups[root]:
                read[c][g] += 1
            column[root, k] = c
            found = place(i + 1, spread)
            if found:
                return True
            free[c] += n
            for g in groups[root]:
                read[c][g] -= 1
            if found is None:
                return None
        failed.add(state)
        return False

    # Spread first; near full, where a spread is hard to find, best fit.
    for spread, steps in ((True, _SPREAD_STEPS), (False, _FIT_STEPS)):
        left_steps[0] = steps
        found = place(0, spread)
        if found is not None:
            break
    if found is None:
        raise NotImplementedError(
            f"keeping {', '.join(sorted(lanes))} on chip: pinning their "
            f"{len(order)} lanes ({sum(n for n, _, _ in order)} bytes aligned) on "
            f"{device.cols} memtiles takes past {_SPREAD_STEPS + _FIT_STEPS} steps "
            f"of the search, which is not searched further yet"
        )
    if not found:
        raise NoMemtileHolds(
            f"keeping {', '.join(sorted(lanes))} on chip: no memtile assignment "
            f"holds their {len(order)} lanes ({sum(n for n, _, _ in order)} bytes "
            f"aligned, the largest {order[0][0] if order else 0}) on {device.cols} "
            f"memtiles of {capacity} bytes, each sending {sending} lanes a "
            f"configuration reads"
        )
    # Each run's columns go back to its lanes, each on its own column first.
    for root in lanes:
        by_size: dict[int, list[int]] = {}
        for k, n in enumerate(lanes[root]):
            by_size.setdefault(-(-n // RESIDENT_ALIGN), []).append(k)
        for ks in by_size.values():
            spare = sorted(column[root, k] for k in ks)
            on_own = set()
            for k in ks:
                if k % device.cols in spare:
                    spare.remove(k % device.cols)
                    on_own.add(k)
            for k in ks:
                column[root, k] = k % device.cols if k in on_own else spare.pop(0)
    return {
        root: tuple(column[root, k] for k in range(len(lanes[root]))) for root in lanes
    }


@dataclasses.dataclass
class Recording:
    """What recording a graph for given shapes produced.

    ``weights`` and ``states`` hold the objects whose ``id`` keys them,
    so no key is reused; ``carry`` is each carried value's next, a
    handle there an output too.
    """

    name: str
    steps: list[Step]
    inputs: list[Handle]
    outputs: list[Handle]  # returned, then carried handles not returned
    # buffer name -> nbytes, for weights, states and slice parents
    pinned: dict[str, int] = dataclasses.field(default_factory=dict)
    values: list[PerCall] = dataclasses.field(default_factory=list)
    weights: dict[Hashable, tuple[object, Handle]] = dataclasses.field(
        default_factory=dict, repr=False
    )
    states: dict[int, tuple[State, Handle]] = dataclasses.field(default_factory=dict)
    bindings: list[Binding] = dataclasses.field(default_factory=list)
    returned: list[Handle] = dataclasses.field(default_factory=list)
    carry: dict[str, Handle | Affine] = dataclasses.field(default_factory=dict)
    feedback: list[str] = dataclasses.field(default_factory=list)
    # An input the device reads as words the host encodes from it and a
    # buffer's device address (a gather's ids): a table's after another's,
    # each gathered from by the same input.
    encoders: dict[str, list[Encoder]] = dataclasses.field(default_factory=dict)
    # Per-call values the graph fills in itself rather than the caller, from
    # a buffer's device address (for a gather by ids the device made). Each
    # value's name maps to the buffer, a function from its address to words
    # by name, and the name of the word that is the value.
    addresses: dict[str, tuple[str, Callable[[int], dict], str]] = dataclasses.field(
        default_factory=dict
    )
    limits: list[Limit] = dataclasses.field(default_factory=list)
    # Run between the steps, each ending a full ELF's command (``on_host``).
    host: list[HostStep] = dataclasses.field(default_factory=list)
    # Each state laid out other than as recorded, by root: its layout and
    # shape, which the host's reads and writes of it go through.
    laid_out: dict[str, tuple[StateLayout, tuple[int, ...]]] = dataclasses.field(
        default_factory=dict
    )
    # Each weight a coded read was given but which is read plain, and why.
    read_plain: dict[str, str] = dataclasses.field(default_factory=dict)
    # A derived version running this many calls of another in one command, back
    # to back (``repeated``) or stacked into one call (``merged``, ``stacked``),
    # and that version's key.
    calls: int = 1
    derived_from: Version | None = None
    stacked: bool = False
    # Each step's place in recorded order, where ``ordered`` moved steps out
    # of it; empty where they run as recorded.
    recorded_order: tuple[int, ...] = ()
    # The graph that recorded it, which records it again at other shapes
    # (``recorded_at``); None for one built of steps. Never part of a key.
    graph: Graph | None = dataclasses.field(default=None, compare=False, repr=False)
    # ``dependences``' last answer, by the steps it was asked of. A step
    # ``_read_plain`` rewrites in place keeps it: only its weights' reads move.
    _dependences: tuple[tuple[Step, ...], frozenset[tuple[int, int]]] | None = (
        dataclasses.field(default=None, init=False, compare=False, repr=False)
    )

    @property
    def version(self) -> Version:
        """The key of the graph version this recording compiles to, a derived version's own."""
        if self.derived_from is not None:
            return self.derived_from
        return version_key({h.name: (h.shape, h.dtype) for h in self.inputs})

    def places(self, steps: Iterable[int]) -> tuple[int, ...]:
        """Return each of ``steps``' place in recorded order: where it was recorded, before ``ordered`` moved it.

        An entry's steps match in recorded order (``occurrences``), and a
        match's steps follow it there (``Region.flattened``).
        """
        if not self.recorded_order:
            return tuple(steps)
        return tuple(self.recorded_order[s] for s in steps)

    def repeated(self, calls: int) -> Recording:
        """Return the derived version running ``calls`` of this one's calls back to back, one command.

        Call ``j``'s inputs, returned outputs, intermediates and per-call
        values are its own, each named with the suffix
        ``CALL_SUFFIX.format(j)``: each binding's word is written once a call,
        the IRON-side layout of a slot set per call that mlir-aie's scratchpad
        management replaces (PLAN step 2), and each call's regions compose as
        one call's do, where an intermediate the next call writes again would
        read, to a region, as read past it. Everything else (weights, states,
        the buffers carried to the next call) is one buffer every call uses in
        turn, so what one call carries the next reads on the device; but a
        carried buffer one step writes whole is a buffer a link (each call's
        reads up to that step one, its write and the reads after it the
        next), the first the carried buffer, the last too, so each call's
        carry into the next is a buffer between two steps.

        Raises:
            NotImplementedError: It carries values (their next a call's
                Emit, between commands), runs a host step, gathers by ids, or
                encodes an input from an address.
        """
        unbuilt = [
            what
            for what, kept in (
                ("carried values", self.carry),
                ("a host step", self.host),
                ("an input encoded from an address", self.encoders or self.addresses),
                (
                    "a gather",
                    any(
                        isinstance(h.layout, Gather) or s.gather is not None
                        for s in self.steps
                        for h in s.slots
                    ),
                ),
            )
            if kept
        ]
        if unbuilt:
            raise NotImplementedError(
                f"{self.name}: {calls} calls in one command of a version with "
                f"{unbuilt[0]} are not built yet"
            )
        kept = set(self.feedback) | {h.ref().root for _, h in self.states.values()}
        own = {
            h.buffer.name: h.buffer
            for h in (
                *self.inputs,
                *self.returned,
                *(h for s in self.steps for h in s.slots if h.role == "intermediate"),
            )
            if h.buffer.name not in kept
        }
        steps: list[Step] = []
        inputs: list[Handle] = []
        returned: list[Handle] = []
        values: list[PerCall] = []
        bindings: list[Binding] = []
        limits: list[Limit] = []
        writes: dict[str, list[tuple[int, Handle, bool]]] = {}
        for i, step in enumerate(self.steps):
            for h, b in zip(step.slots, step.op.buffers):
                if b.drains:
                    writes.setdefault(h.buffer.name, []).append((i, h, b.fills))
        chained = {
            name: ws[0][0]
            for name, ws in writes.items()
            if name in self.feedback
            and len(ws) == 1
            and not ws[0][2]
            and ws[0][1].layout == Dense()
            and ws[0][1].shape == ws[0][1].buffer.shape
            and not ws[0][1].valid
        }
        links = {
            name: [
                (
                    writes[name][0][1].buffer
                    if k in (0, calls)
                    else Buffer(
                        name + CARRY_SUFFIX.format(k),
                        "intermediate",
                        writes[name][0][1].buffer.shape,
                        writes[name][0][1].buffer.dtype,
                    )
                )
                for k in range(calls + 1)
            ]
            for name in chained
        }
        for j in range(calls):
            suffix = CALL_SUFFIX.format(j)
            call = _CallNames(
                {
                    name: Buffer(name + suffix, b.role, b.shape, b.dtype)
                    for name, b in own.items()
                },
                {},
            )
            for v in self.values:
                copied = copy.copy(v)
                copied.name = v.name + suffix
                call.values[v.name] = copied
            values += call.values.values()
            ops: dict[int, Operator] = {}
            for i, step in enumerate(self.steps):
                op = step.op
                if op.bound_values and id(op) not in ops:
                    ops[id(op)] = op.replace(
                        bound_values={
                            name: call.expression(e)
                            for name, e in op.bound_values.items()
                        }
                    )
                # A carry's link this step reads, and the one it writes.
                read = {name: links[name][j + (i > at)] for name, at in chained.items()}
                wrote = {name: links[name][j + 1] for name in chained}
                steps.append(
                    Step(
                        ops.get(id(op), op),
                        [
                            dataclasses.replace(
                                call.handle(h),
                                buffer=(wrote if b.drains else read).get(
                                    h.buffer.name, call.handle(h).buffer
                                ),
                            )
                            for h, b in zip(step.slots, op.buffers)
                        ],
                        [
                            dataclasses.replace(
                                call.handle(h),
                                buffer=read.get(h.buffer.name, call.handle(h).buffer),
                            )
                            for h in step.inputs
                        ],
                        [
                            dataclasses.replace(
                                call.handle(h),
                                buffer=wrote.get(h.buffer.name, call.handle(h).buffer),
                            )
                            for h in step.outputs
                        ],
                    )
                )
            inputs += [call.handle(h) for h in self.inputs]
            returned += [call.handle(h) for h in self.returned]
            for b in self.bindings:
                op = ops.get(id(b.op), b.op)
                expression = call.expression(b.expression)
                assert expression is not None, "a binding writes an expression"
                bindings.append(Binding(op, op.value(b.member.name), expression))
            limits += [
                dataclasses.replace(
                    limit,
                    expression=call.expression(limit.expression),
                    plus=call.expression(limit.plus),
                )
                for limit in self.limits
            ]
        carried = [h for h in self.outputs if h.buffer.name in kept]
        pinned = dict(self.pinned)
        for name in own.keys() & self.pinned.keys():
            del pinned[name]
            pinned.update(
                (name + CALL_SUFFIX.format(j), self.pinned[name]) for j in range(calls)
            )
        return dataclasses.replace(
            self,
            name=f"{self.name}_x{calls}",
            pinned=pinned,
            steps=steps,
            inputs=inputs,
            outputs=[*returned, *carried],
            values=values,
            bindings=bindings,
            returned=returned,
            limits=limits,
            calls=calls,
            derived_from=self.version,
            recorded_order=tuple(
                j * len(self.steps) + p
                for j in range(calls)
                for p in self.recorded_order
            ),
        )

    def scheduled(self, profile: Profile) -> Recording:
        """Return the version ``profile``'s schedules for this one build: its calls back to back, merged, split, or this one.

        Back to back (``repeated``) or merged (``merged``) in the order
        ``profile``'s regions take (``ordered``); each split in two
        (``split``).

        Raises:
            Unschedulable: ``ordered`` or ``split`` refuses it.
            NotImplementedError: A schedule names a derived version other than
                calls merged into one or split, both merges or splits calls
                and runs several a command, or merges or splits calls under
                an entry naming their steps; or ``repeated``, ``merged`` or
                ``split`` does not build it.
        """
        schedules = [s for s in profile.schedules() if s.version == self.version]
        per = max((s.calls_per_command for s in schedules), default=1)
        merged = max((s.merged_calls for s in schedules), default=1)
        split = max((s.split_calls for s in schedules), default=1)
        derived = [
            s.size
            for s in schedules
            if s.size and s.merged_calls == 1 and s.split_calls == 1
        ]
        if derived:
            raise NotImplementedError(
                f"{self.name}: the derived version {derived[0]!r}, other than calls "
                f"merged into one or split, is not built yet"
            )
        if (per > 1 or split > 1) and merged > 1 or per > 1 and split > 1:
            raise NotImplementedError(
                f"{self.name}: several merged or split calls a command, or calls "
                f"both merged and split, are not built yet"
            )
        if (merged > 1 or split > 1) and any(
            self.occurrences(e) for e in profile.entries()
        ):
            how = ("merged", "merge") if merged > 1 else ("split", "split")
            raise NotImplementedError(
                f"{self.name}: calls {how[0]} under an entry naming its steps are "
                f"not built yet: an entry names a step's shape, which a {how[1]} "
                f"changes"
            )
        if split > 1:
            return self.split(split)
        recording = self.ordered(profile)
        if per > 1:
            return recording.repeated(per)
        if merged > 1:
            return recording.merged(merged)
        return recording

    def reads_only_written(self, roots: Collection[str]) -> set[str]:
        """Return those buffers of ``roots`` each step reading reads only bytes the steps before it wrote, in step order.

        One pass over the steps, each root's written bytes kept as disjoint
        runs in order.
        """
        # Per root, the starts and ends of the runs of bytes written so far.
        written: dict[str, tuple[list[int], list[int]]] = {r: ([], []) for r in roots}
        unwritten: set[str] = set()
        for step in self.steps:
            named = list(zip(step.refs(), step.op.buffers, strict=True))
            for ref, b in named:
                if not b.fills or ref.root not in written or ref.root in unwritten:
                    continue
                starts, ends = written[ref.root]
                start, end = ref.start, ref.start + (ref.nbytes or b.nbytes)
                at = bisect.bisect_right(starts, start) - 1
                if start < end and (at < 0 or ends[at] < end):
                    unwritten.add(ref.root)
            for ref, b in named:
                if not b.drains or ref.root not in written:
                    continue
                starts, ends = written[ref.root]
                lo, hi = ref.start, ref.start + (ref.nbytes or b.nbytes)
                # Merge the run with those it overlaps or touches.
                first = bisect.bisect_left(ends, lo)
                last = bisect.bisect_right(starts, hi)
                if first < last:
                    lo, hi = min(lo, starts[first]), max(hi, ends[last - 1])
                starts[first:last], ends[first:last] = [lo], [hi]
        return set(written) - unwritten

    def recorded_at(self, shapes: Mapping[str, tuple[int, ...]]) -> Recording:
        """Return its graph recorded again, each input at its shape in ``shapes`` and the rest at their own.

        The graph must still record this recording at its own shapes: the
        same steps (``design_key``), the same weights (one object, or equal
        contents for one its body makes) and the same states. Its steps take
        the profile's entries for this version, whose part it records.

        Raises:
            Unschedulable: It was built of steps rather than recorded from a
                graph, or is a derived version: nothing records it again.
            ValueError: Its graph has changed since (its profile, a param, a
                coded weight).
            NotLegalAtCapacity: The graph refuses ``shapes`` as it records
                them (a body or an operator refusing the size).
            NotImplementedError: It reads a coded weight, or one coding
                refused, which coding rewrites the recording for.
        """
        if self.graph is None or self.derived_from is not None:
            raise Unschedulable(
                f"{self.name}: only a graph's own recording is recorded again at "
                f"other shapes; this one is "
                + ("built of steps" if self.graph is None else "a derived version")
            )
        if self.read_plain or any(
            isinstance(w, CodedWeight) for w, _ in self.weights.values()
        ):
            raise NotImplementedError(
                f"{self.name}: recorded again at another capacity, a version "
                f"with a coded weight is not built yet"
            )
        again = self.graph.record(
            **{h.name: (tuple(h.shape), h.dtype) for h in self.inputs}
        )
        weights, kept = (
            {h.name: w for w, h in r.weights.values()} for r in (again, self)
        )
        if (
            [s.op.design_key() for s in again.steps]
            != [s.op.design_key() for s in self.steps]
            or weights.keys() != kept.keys()
            or again.states.keys() != self.states.keys()
            or not all(
                w is k
                or isinstance(w, np.ndarray)
                and isinstance(k, np.ndarray)
                and np.array_equal(w, k)
                for w, k in ((w, kept[n]) for n, w in weights.items())
            )
        ):
            raise ValueError(
                f"{self.name}: its graph has changed since it was recorded (its "
                f"profile, a param or a coded weight), so at other shapes it "
                f"would record another design"
            )
        try:
            return self.graph.record(
                self.version,
                **{
                    h.name: (tuple(shapes.get(h.name, h.shape)), h.dtype)
                    for h in self.inputs
                },
            )
        except (ValueError, IndexError) as e:
            raise NotLegalAtCapacity(
                f"{self.name} at {dict(shapes)} is not legal at that capacity: {e}"
            ) from e

    def at_capacity(self, bounds: Mapping[str, int]) -> Recording:
        """Return this version as a call whose per-call values reach at most ``bounds`` runs it, recorded at that capacity.

        Its graph recorded again with fewer leading rows of each input a
        bounded value bounds (``recorded_at``), over the leading rows of this
        version's buffers (``_over``).

        Each input a value in ``bounds`` bounds on the leading axis of a whole
        view of it (``x[:rows]``, or a reshape of ``x`` so bounded) holds the
        rows its count needs at the bound; an input none bounds keeps its
        shape. Where no input's shape changes, this recording.

        Raises:
            ValueError: A bound needs more rows than an input holds.
            NotImplementedError: A value bounds no input, or bounds one other
                than by a linear count on the leading axis of a whole view; a
                step reads an input it shrinks other than through a bound by a
                value in ``bounds``; or ``_over`` does not build it.
        """
        rows: dict[str, int] = {}
        for value, bound in bounds.items():
            bounded = [
                (h, axis, count)
                for step in self.steps
                for h in step.slots
                for axis, count in h.valid.items()
                if h.role == "input" and count.value.name == value
            ]
            if not bounded:
                raise NotImplementedError(
                    f"{self.name}: a design at the capacity of {value} <= {bound}, "
                    f"which bounds no input's rows, is not built yet"
                )
            for h, axis, count in bounded:
                if (
                    axis
                    or h.layout != Dense()
                    or not count.linear
                    or count.scale < 1
                    or bfp.dtype_name(h.dtype) != bfp.dtype_name(h.buffer.dtype)
                ):
                    raise NotImplementedError(
                        f"{self.name}: a design at the capacity of {value} <= "
                        f"{bound}, which bounds {h!r} other than on the leading "
                        f"rows of a whole view, is not built yet"
                    )
                held = h.buffer.shape
                elements = count.evaluate({value: bound}) * math.prod(h.shape[1:])
                need = -(-elements // math.prod(held[1:]))
                if need > held[0]:
                    raise ValueError(
                        f"{self.name}: {value} <= {bound} needs {need} rows of "
                        f"{h.name}, which holds {held[0]}"
                    )
                rows[h.name] = max(rows.get(h.name, 0), need)
        inputs = {h.name: h.shape for h in self.inputs}
        shapes = {n: (r, *inputs[n][1:]) for n, r in rows.items() if r != inputs[n][0]}
        if not shapes:
            return self
        unbounded = [
            h
            for step in self.steps
            for h in (*step.slots, *([step.gather] if step.gather else []))
            if h.name in shapes
            and not (0 in h.valid and h.valid[0].value.name in bounds)
        ]
        if unbounded:
            raise NotImplementedError(
                f"{self.name}: a design at the capacity of {dict(bounds)} is not "
                f"built where a step reads {unbounded[0]!r} other than through a "
                f"bound one of them sets: its rows past the capacity would go "
                f"unread"
            )
        return self._over(
            self.recorded_at(shapes),
            1,
            f"{self.name}_at_" + "_".join(f"{n}{b}" for n, b in bounds.items()),
        )

    def split(self, calls: int) -> Recording:
        """Return the derived version running one call of this one as ``calls`` calls back to back, in one command.

        Each a call of its graph recorded at ``1/calls`` of every input's
        leading rows (``recorded_at``), call ``j`` over the ``j``-th run of
        each input and returned output (``_over``). That a call's rows are
        independent of each other is not checked here: ``check`` holds the
        split bit-identical to its base.

        Raises:
            Unschedulable: An input's leading rows do not divide into
                ``calls``, or ``recorded_at`` refuses the part.
            NotImplementedError: ``_over`` does not build it.
        """
        uneven = [h.name for h in self.inputs if not h.shape or h.shape[0] % calls]
        if uneven:
            raise Unschedulable(
                f"{self.name}: {uneven[0]}'s leading rows do not divide into "
                f"{calls} calls"
            )
        return self._over(
            self.recorded_at(
                {h.name: (h.shape[0] // calls, *h.shape[1:]) for h in self.inputs}
            ),
            calls,
            f"{self.name}_split{calls}",
        )

    def _over(self, part: Recording, calls: int, name: str) -> Recording:
        """Return ``calls`` calls of ``part``, its graph recorded at other shapes, back to back as one call of this version over its buffers.

        Call ``j`` takes the ``j``-th of ``calls`` equal leading runs of each
        input and returned output ``part`` holds at another shape, which a
        step then names in part (``pinned`` sizes it whole); past one call,
        each call's intermediates are its own (``CALL_SUFFIX``). Its steps,
        weights, states, per-call values and limits are ``part``'s; its
        inputs, outputs and version this one's.

        Raises:
            NotImplementedError: It carries values or buffers, runs a host
                step or encodes an input from an address; past one call, it
                holds state, takes per-call values or gathers; or ``part``
                holds an input or output other than as fewer leading rows, or
                a step views one other than as a contiguous run.
        """
        unbuilt = [
            what
            for what, kept in (
                ("carried values", self.carry or part.carry),
                ("carried buffers", self.feedback or part.feedback),
                ("a host step", self.host or part.host),
                (
                    "an input encoded from an address",
                    self.encoders or self.addresses or part.encoders or part.addresses,
                ),
                (
                    "a coded weight",
                    any(isinstance(w, CodedWeight) for w, _ in part.weights.values()),
                ),
                ("state, run as several calls", calls > 1 and part.states),
                ("per-call values, run as several calls", calls > 1 and part.values),
                (
                    "a gather, run as several calls",
                    calls > 1 and any(s.gather is not None for s in part.steps),
                ),
            )
            if kept
        ]
        if unbuilt:
            raise NotImplementedError(
                f"{self.name}: recorded at another capacity, a version with "
                f"{unbuilt[0]} is not built yet"
            )
        held = {h.name: h.buffer for h in (*self.inputs, *self.returned)}
        sizes = {h.name: h.buffer for h in (*part.inputs, *part.returned)}
        for n, b in sizes.items():
            whole = held[n]
            leading = bool(b.shape) and b.shape[1:] == whole.shape[1:]
            if not (
                leading and b.shape[0] * calls == whole.shape[0]
                if calls > 1
                else b.shape == whole.shape or leading and b.shape[0] <= whole.shape[0]
            ):
                raise NotImplementedError(
                    f"{self.name}: {n} at {b.shape} is not {calls} run(s) of the "
                    f"leading rows of its {whole.shape}, which is not built yet"
                )
        moved = frozenset(
            n for n, b in sizes.items() if calls > 1 or b.shape != held[n].shape
        )
        own = {
            h.buffer.name: h.buffer
            for s in part.steps
            for h in s.slots
            if h.role == "intermediate"
        }
        steps: list[Step] = []
        pinned = {n: nbytes for n, nbytes in part.pinned.items() if n not in own}
        for j in range(calls):
            suffix = CALL_SUFFIX.format(j) if calls > 1 else ""
            placing = _Placing(
                held,
                moved,
                {n: sizes[n].nbytes for n in moved},
                {
                    n: Buffer(n + suffix, b.role, b.shape, b.dtype)
                    for n, b in own.items()
                },
                j,
            )
            pinned.update(
                (n + suffix, nbytes) for n, nbytes in part.pinned.items() if n in own
            )
            steps += [
                dataclasses.replace(
                    step,
                    slots=[placing.handle(h) for h in step.slots],
                    inputs=[placing.handle(h) for h in step.inputs],
                    outputs=[placing.handle(h) for h in step.outputs],
                    gather=None if step.gather is None else placing.handle(step.gather),
                )
                for step in part.steps
            ]
        pinned.update((n, held[n].nbytes) for n in moved)
        return dataclasses.replace(
            self,
            name=name,
            steps=steps,
            pinned=pinned,
            values=part.values,
            weights=part.weights,
            states=part.states,
            bindings=part.bindings,
            limits=part.limits,
            read_plain=part.read_plain,
            derived_from=self.version,
        )

    def ranges_at(
        self, profile: Profile, values: Mapping[str, int]
    ) -> tuple[tuple[tuple[tuple[int, int], ...], Entry], ...]:
        """Return the range holding ``values``, and its entry, of each set of ``profile``'s variants over values this version takes.

        In ``profile``'s order: what selects a call's design, so two points
        with equal ranges run on one design.

        Raises:
            ValueError: No range of a set holds ``values``.
            NotImplementedError: ``values`` does not give a value a set of
                variants is over.
        """
        names = {v.name for v in self.values}
        held = []
        for variants in profile.for_version(self.version).variants():
            if not set(variants.values) <= names:
                continue
            missing = [n for n in variants.values if n not in values]
            if missing:
                raise NotImplementedError(
                    f"{self.name}: selecting a variant for a call that does not "
                    f"give {missing[0]} is not built yet"
                )
            holding = [
                (box, entry)
                for box, entry in variants.ranges
                if all(
                    lo <= values[n] <= hi
                    for n, (lo, hi) in zip(variants.values, box, strict=True)
                )
            ]
            if not holding:
                raise ValueError(
                    f"{self.name}: no range over {', '.join(variants.values)} holds "
                    f"{[values[n] for n in variants.values]}"
                )
            held.append(holding[0])
        return tuple(held)

    def selected(
        self,
        profile: Profile,
        values: Mapping[str, int],
        points: Sequence[Mapping[str, int]] = (),
    ) -> tuple[Recording, Profile]:
        """Return how ``profile`` runs a call of this version at ``values``: each set of its variants' design at its range.

        The design of the range holding ``values`` (``ranges_at``), for each
        set of variants over values this version takes: this version at
        those ranges' capacity (``at_capacity``, each value at its range's
        top), and ``profile`` with its variants replaced by those ranges'
        entries, each value it binds at compile time fixed at its range's one
        number (``fixed``; at 0, its steps idle, read per call); an entry rooted at a step gives that step's tunables as a
        tunable entry does (``Profile.add``). A composition entry of
        ``profile`` that matches this recording's steps and not those at the
        capacity names the same steps there (each member's dims taken from
        its step at the capacity), so a design per range keeps what the
        profile composes. With no variants, this recording and a copy of
        ``profile``. Each of ``points``, the values
        the one build is run at too, must select the same ranges.

        Raises:
            ValueError: No range holds ``values``.
            NotLegalAtCapacity: A range's entry matches no step at its
                capacity: its design is not legal there.
            NotImplementedError: ``values`` does not give a value the
                variants are over, or a point selects other ranges (one build
                runs one design; a caller splits a call by its points'
                ranges), a range's entry rooted at a step is scoped, runs on
                the host or is split by fission, or ``at_capacity`` does not
                build its capacity.
        """
        profile = profile.for_version(self.version)
        chosen = profile.copy()
        for variants in profile.variants():
            chosen.remove_variants(variants)
        held = self.ranges_at(profile, values)
        outside = [p for p in points if self.ranges_at(profile, p) != held]
        if outside:
            raise NotImplementedError(
                f"{self.name}: one build whose points span more than one range "
                f"({[box for box, _ in held]} and "
                f"{[box for box, _ in self.ranges_at(profile, outside[0])]}) is not "
                f"built: each point selects its own design"
            )
        names = {v.name for v in self.values}
        sets = [v for v in profile.variants() if set(v.values) <= names]
        bounds = {
            n: hi
            for variants, (box, _) in zip(sets, held, strict=True)
            for n, (_, hi) in zip(variants.values, box, strict=True)
        }
        # A value bound at compile time takes one number a design (fit holds
        # its ranges to one). At 0 a call runs none of the steps it bounds
        # (``Plan.idle``): that design is this version, the value read per call.
        compiled = [
            b for b in profile.bindings() if b.how == "compile" and b.value in names
        ]
        fixed: dict[str, int] = {}
        for binding in compiled:
            chosen.remove_binding(binding)
            if binding.value in bounds:
                at = bounds[binding.value]
            else:
                span = self.value_range(binding.value)
                if span is None or span[0] != span[1]:
                    raise NotImplementedError(
                        f"{self.name}: {binding.value} is bound at compile time but "
                        f"takes more than one value, which one design does not fix"
                    )
                at = span[1]
            if at == 0:
                bounds.pop(binding.value, None)
            else:
                fixed[binding.value] = at
        recording = self.at_capacity(bounds) if bounds else self
        if fixed:
            recording = recording.fixed(fixed)
        if recording is not self:
            for entry in profile.entries():
                found = self.occurrences(entry)
                if not found or recording.occurrences(entry):
                    continue
                moved: list[Entry] = []
                root = entry.root
                if isinstance(root, Configuration) and root.by_shape:
                    root = root.present(self.runs(entry))
                for match in found:
                    named = dataclasses.replace(
                        entry,
                        root=_rematched(
                            root, iter(recording.steps[i].op for i in match)
                        ),
                    )
                    if named not in moved:
                        moved.append(named)
                chosen.replace_entry(entry, moved[0])
                for other in moved[1:]:
                    chosen.add_entry(other)
        for _, entry in held:
            if not recording.occurrences(entry):
                raise NotLegalAtCapacity(
                    f"{recording.name}: {entry.root} matches no step at its range's "
                    f"capacity, so its design is not legal there"
                )
            root = entry.root
            if not isinstance(root, Member):
                chosen.add_entry(entry)
                continue
            if entry.scope != Scope() or root.runs_on != "npu" or root.part:
                raise NotImplementedError(
                    f"{recording.name}: a variant's entry rooted at a step that is "
                    f"scoped, runs on the host or is split by fission is not built "
                    f"yet"
                )
            if root.tunables:
                chosen.add(root.cls, **root.dims, **root.tunables)
        return recording, chosen

    def laid(self, layouts: Sequence[StateLayout]) -> Recording:
        """Return this recording with each of its states ``layouts`` reorders laid out so.

        Every step walking it walks it so laid out (``Operator.relaid``), the
        host's reads and writes going through it (``laid_out``).

        A step may walk the state at a place a per-call value moves
        (``accept_views``' offsets: a row written at a call's position): the
        layout must move each position as a whole, by one stride, and the
        place by whole positions, which the word the host writes per call is
        then rescaled to. Run under the device the steps resolve for.

        Raises:
            NotImplementedError: A step walks part of a state so laid out
                fixed at a place other than its start, or at a per-call place
                the layout does not move by whole positions.
        """
        shapes = {h.name: h.shape for _, h in self.states.values()}
        laid = {
            # Where it applies is the profile's to decide, not the design's.
            layout.buffer: dataclasses.replace(layout, versions=None)
            for layout in layouts
            if layout.buffer in shapes and not layout.kept(shapes[layout.buffer])
        }
        if not laid:
            return self
        steps = list(self.steps)
        replaced: dict[int, Operator] = {}
        moved: dict[int, dict[str, Affine]] = {}
        for i, step in enumerate(self.steps):
            op = step.op
            touching = [
                (ref, b) for ref, b in zip(step.refs(), op.buffers) if ref.root in laid
            ]
            if not touching:
                continue
            part = [
                b.name for ref, b in touching if ref.start or ref.nbytes is not None
            ]
            if part:
                raise NotImplementedError(
                    f"{self.name}: {type(op).__name__}.{part[0]} walks a fixed part "
                    f"of a state laid out otherwise, which is not built yet"
                )
            if id(op) not in replaced:
                offsets = {
                    b.name: member
                    for b, (_, member) in zip(op.buffers, type(op).accept_views)
                }
                rescaled = dict(op.bound_values)
                for ref, b in touching:
                    member = offsets.get(b.name)
                    e = rescaled.get(member or "")
                    if member is None or e is None:
                        continue
                    shape = shapes[ref.root]
                    positions = shape[0] if len(shape) > 1 else 1
                    elements = math.prod(shape) // positions
                    walk = (laid[ref.root].walk(shape), positions)
                    if walk not in _POSITION_STRIDES:
                        place = np.empty(math.prod(shape), dtype=np.int64)
                        place[laid[ref.root].arrangement(shape)] = np.arange(place.size)
                        grid = place.reshape(positions, elements)
                        stride = int(grid[1, 0] - grid[0, 0]) if positions > 1 else 0
                        _POSITION_STRIDES[walk] = (
                            stride,
                            bool(
                                (
                                    grid
                                    == grid[:1] + stride * np.arange(positions)[:, None]
                                ).all()
                            ),
                        )
                    stride, whole = _POSITION_STRIDES[walk]
                    scale, bias = e.scale * e.mul, e.bias * e.mul + e.add + e.post
                    if not e.linear or scale % elements or bias % elements or not whole:
                        raise NotImplementedError(
                            f"{self.name}: {type(op).__name__}.{b.name} walks "
                            f"{laid[ref.root]} at a place {e.value.name} moves other "
                            f"than by whole positions one stride apart, which is not "
                            f"built yet"
                        )
                    rescaled[member] = Affine(
                        e.value,
                        scale // elements * stride,
                        bias // elements * stride,
                    )
                moved[id(op)] = {
                    n: a
                    for n, a in rescaled.items()
                    if a is not None and a is not op.bound_values[n]
                }
                replaced[id(op)] = op.replace(
                    bound_values=rescaled,
                    relaid=tuple(
                        (b.name, laid[ref.root], shapes[ref.root])
                        for ref, b in touching
                    ),
                ).resolved()
            steps[i] = dataclasses.replace(step, op=replaced[id(op)])
        bindings = []
        for b in self.bindings:
            new = replaced.get(id(b.op))
            if new is None:
                bindings.append(b)
                continue
            expression = moved[id(b.op)].get(b.member.name, b.expression)
            bindings.append(
                dataclasses.replace(
                    b, op=new, member=new.value(b.member.name), expression=expression
                )
            )
        return dataclasses.replace(
            self,
            steps=steps,
            bindings=bindings,
            laid_out={root: (layout, shapes[root]) for root, layout in laid.items()},
        )

    def resided(self, profile: Profile) -> Recording:
        """Return this recording with each buffer a configuration keeps on chip read from there by that configuration's steps.

        Each such step's inputs reading it (``Configuration.resident``) are
        sent from memtiles (``kept_on_chip``). Run under the device the steps resolve for.

        Raises:
            NotImplementedError: A step writes a buffer kept on chip, two
                designs reading it take other lanes, or ``kept_on_chip``
                refuses a step reading it.
            NoMemtileHolds: No assignment of the lanes to memtiles holds
                them all (``pinned``).
        """
        kept: dict[int, set[str]] = {}
        together: list[set[str]] = []
        for entry in profile.entries():
            root = entry.root
            if isinstance(root, Configuration) and root.resident:
                for match in self.occurrences(entry):
                    together.append(set(root.resident))
                    every = self.runs(entry) if root.by_shape else [match]
                    for s in (s for steps in every for s in steps):
                        kept.setdefault(s, set()).update(root.resident)
        if not kept:
            return self
        _, writers = self.users()
        written = sorted(set(writers).intersection(*kept.values()))
        if written:
            raise NotImplementedError(
                f"{self.name}: keeping {written[0]}, which step "
                f"{writers[written[0]][0]} writes, resident on chip across "
                f"configurations is not built yet"
            )
        steps = list(self.steps)
        reading: dict[int, tuple[dict[str, str], Operator]] = {}
        lanes: dict[str, tuple[int, ...]] = {}
        nbytes: dict[str, list[int]] = {}
        for s, roots in sorted(kept.items()):
            op = steps[s].op
            names = {
                b.name: ref.root
                for ref, b in zip(steps[s].refs(), op.buffers)
                if ref.root in roots
            }
            if not names:
                continue
            unpinned = kept_on_chip(op, names)
            reading[s] = names, unpinned
            items = {b.name: bfp.itemsize(b.dtype) for b in op.buffers}
            for (name, _, each, _), root in zip(
                unpinned.resident, names.values(), strict=True
            ):
                if lanes.setdefault(root, each) != each:
                    raise NotImplementedError(
                        f"{self.name}: keeping {root} resident on chip for designs "
                        f"that read it in other lanes ({lanes[root]} and {each} "
                        f"elements) is not built yet"
                    )
                nbytes[root] = [n * items[name] for n in each]
        # One memtile for each lane, for every design reading it and the fill alike.
        pins: dict[str, tuple[int, ...]] = {}
        if reading:
            dev = steps[min(reading)].op.dev
            assert dev is not None, "a step reading a kept buffer is resolved"
            pins = pinned(nbytes, dev, together)
        rebuilt: dict[int, list[Operator]] = {}
        for s, (names, unpinned) in reading.items():
            new = unpinned.replace(
                resident=tuple(
                    (name, symbol, each, pins[root])
                    for (name, symbol, each, _), root in zip(
                        unpinned.resident, names.values(), strict=True
                    )
                )
            ).resolved()
            rebuilt.setdefault(id(steps[s].op), []).append(new)
            steps[s] = dataclasses.replace(steps[s], op=new)
        recording = dataclasses.replace(self, steps=steps)
        recording.rebind(rebuilt)
        return recording

    def fixed(self, values: Mapping[str, int]) -> Recording:
        """Return this recording with each per-call value in ``values`` fixed at its number: each extent it bounds taken whole, reading no word for it.

        This version at its capacity there (``at_capacity``), so each
        operator an extent of which a value bounds is built for that extent
        alone: a design per value, the value a compile-time constant.

        Raises:
            NotImplementedError: An operator reads a value other than as an
                extent its capacity holds whole (a word its cores or an
                offset read), which a design per value does not fix yet.
        """
        steps = list(self.steps)
        replaced: dict[int, Operator] = {}
        for i, step in enumerate(self.steps):
            op = step.op
            reading = {
                name: e
                for name, e in op.bound_values.items()
                if e is not None and e.value.name in values
            }
            if not reading:
                continue
            if id(op) not in replaced:
                extents = {
                    m.name: m.bounds.name
                    for m in op.declaration.per_calls
                    if m.bounds is not None
                }
                for name, e in reading.items():
                    whole = vars(op).get(extents.get(name, ""))
                    if name not in extents or whole != e.evaluate(values):
                        raise NotImplementedError(
                            f"{self.name}: {type(op).__name__}.{name} reads "
                            f"{e.value.name} other than as an extent its capacity "
                            f"holds whole; fixing it at {values[e.value.name]} is "
                            f"not built yet"
                        )
                replaced[id(op)] = op.replace(
                    bound_values={
                        n: e for n, e in op.bound_values.items() if n not in reading
                    }
                ).resolved()
            steps[i] = dataclasses.replace(step, op=replaced[id(op)])
        if not replaced:
            return self
        bindings = []
        for b in self.bindings:
            new = replaced.get(id(b.op))
            if new is None:
                bindings.append(b)
            elif b.member.name in new.bound_values:
                bindings.append(
                    dataclasses.replace(b, op=new, member=new.value(b.member.name))
                )
        return dataclasses.replace(self, steps=steps, bindings=bindings)

    def recomputed(self, again: Sequence[int]) -> Recording:
        """Return this recording with each step of ``again`` run again right before each step reading what it writes, instead of its output held until then.

        Each copy writes buffers of its own (``AGAIN_SUFFIX``), which its
        reader then reads; the step itself runs only where a buffer it writes
        is held (an output, a state) or a host step reads it. A step run
        again reads only what no step of the call writes, nor a host step
        after it, so each copy computes what it did. A host step keeps its
        place among the steps: before the copies run for the step it ran
        before.

        Raises:
            Unschedulable: A step of ``again`` is not one of its steps, reads a
                buffer a step of the call or a host step after it writes,
                writes one in part, or is read in part.
        """
        readers, writers = self.users()
        held = self.held
        steps = list(self.steps)
        copies: dict[int, list[Step]] = {}
        dropped: set[int] = set()
        for s in sorted(set(again)):
            if not 0 <= s < len(steps):
                raise Unschedulable(
                    f"{self.name}: it runs step {s} again; it has {len(steps)} steps"
                )
            step = self.steps[s]
            reads, writes = step.roots()
            # A host step before it wrote what it read before each copy too.
            after = {w.ref().root for h in self.host if h.at > s for w in h.writes}
            written = [r for r in reads if set(writers.get(r, [])) - {-1} or r in after]
            if written:
                raise Unschedulable(
                    f"{self.name}: step {s} ({type(step.op).__name__}) reads "
                    f"{written[0]}, which a step of the call or a host step after "
                    f"it writes, so run again it may compute something else"
                )
            if any(h.ref().nbytes is not None for h in step.outputs):
                raise Unschedulable(
                    f"{self.name}: step {s} ({type(step.op).__name__}) writes "
                    f"part of a buffer; a step run again writes whole buffers "
                    f"of its own"
                )
            for r in sorted({r for root in writes for r in readers.get(root, [])}):
                if r <= s:
                    continue
                reader = steps[r]
                own = {
                    h.ref().root: Buffer(
                        h.ref().root + AGAIN_SUFFIX.format(r),
                        "intermediate",
                        h.buffer.shape,
                        h.buffer.dtype,
                    )
                    for h in step.outputs
                }
                if any(
                    h.ref().root in own and h.ref().nbytes is not None
                    for h in reader.slots
                ):
                    raise Unschedulable(
                        f"{self.name}: step {r} ({type(reader.op).__name__}) "
                        f"reads part of what step {s} writes; a step run again "
                        f"is read whole"
                    )
                # Each handle on a buffer the copy writes, on the copy's own.
                copies.setdefault(r, []).append(
                    dataclasses.replace(
                        step,
                        slots=[
                            (
                                dataclasses.replace(h, buffer=own[h.ref().root])
                                if h.ref().root in own
                                else h
                            )
                            for h in step.slots
                        ],
                        outputs=[
                            dataclasses.replace(h, buffer=own[h.ref().root])
                            for h in step.outputs
                        ],
                    )
                )
                steps[r] = dataclasses.replace(
                    reader,
                    slots=[
                        (
                            dataclasses.replace(h, buffer=own[h.ref().root])
                            if h.ref().root in own
                            else h
                        )
                        for h in reader.slots
                    ],
                    inputs=[
                        (
                            dataclasses.replace(h, buffer=own[h.ref().root])
                            if h.ref().root in own
                            else h
                        )
                        for h in reader.inputs
                    ],
                )
            if not set(writes) & held and not any(
                -1 in readers.get(root, []) for root in writes
            ):
                dropped.add(s)
        groups = [
            [*copies.get(r, ()), *(() if r in dropped else (step,))]
            for r, step in enumerate(steps)
        ]
        # Where each step's group starts: a host step stays before its own.
        start = list(itertools.accumulate((len(g) for g in groups), initial=0))
        return dataclasses.replace(
            self,
            steps=[t for group in groups for t in group],
            host=[dataclasses.replace(h, at=start[h.at]) for h in self.host],
        )

    def fissioned(self, profile: Profile) -> Recording:
        """Return this recording with each step an entry splits by fission run as its parts.

        A run of an entry's sibling members of one step's shape, each a part
        of its work along one dimension (``Member.part``), together all of
        it in order, splits each step its entry matches with the run named
        whole (``_unsplit``); the first entry naming a step wins. Each part
        runs the step's operator over its share of the dimension and that
        share of each buffer the dimension sizes: in place where the share
        is a contiguous run, else an input gathered by a ``Copy`` into a
        buffer of its own (``PART_SUFFIX``) and an output written to one and
        scattered by a ``Copy`` after the part. Where the dimension sizes no
        output, a sum, each part writes a partial of its own, in float32
        where its operator declares an ``output_dtype``, and
        ``ElementwiseAdd``s sum them in part order (``SUM_SUFFIX``), a
        ``Convert`` rounding a float32 sum once into the output. A part
        names the step it is a part of and its share (``Step.whole``,
        ``Step.part``), which a member naming that part matches. A buffer
        the parts name only in part is pinned at its whole size. A host step
        keeps its place among the steps: before the steps the step it ran
        before is split into. A step
        bounded per call keeps its bounds in each part, one bounding the
        split dimension clamped to the part's share (``Affine.clamp``), and
        a sum of its bounded output adds the valid rows alone.

        Raises:
            Unschedulable: A run's parts do not reach its dimension's extent,
                its operator has no such dimension or it sizes none of its
                buffers, a part makes no operator or takes another share of a
                buffer than its operator declares, one output takes a share of
                the dimension and another none, a sum's step finishes its
                output, a split step gathers, or its rows apart compute other
                than together (``rows_apart``).
            NotImplementedError: A bounded output a split step sums is
                bounded past its leading axis, a part's share of a
                bound is one count whatever the call, it splits a coded
                operand, or a bounded view in another shape than its own.
        """
        split: dict[int, list[Member]] = {}
        for entry in profile.entries():
            root, runs = _unsplit(entry.root)
            if not runs:
                continue
            for match in self.occurrences(Entry(root, entry.scope)):
                for at, members in runs:
                    split.setdefault(match[at], members)
        if not split:
            return self
        # The operators import this module.
        from ...operators import Convert, Copy, ElementwiseAdd

        steps: list[Step] = []
        bindings: list[Binding] = []
        # A buffer the parts name only in part is sized whole.
        pinned = dict(self.pinned)
        # Where each step's steps start: a host step stays before its own.
        start: list[int] = []
        for s, step in enumerate(self.steps):
            start.append(len(steps))
            if s not in split:
                steps.append(step)
                continue
            op = step.op
            name = type(op).__name__
            dimension = split[s][0].part[0]
            if dimension not in op.declaration.params or (
                op.declaration.params[dimension].tunable
            ):
                raise Unschedulable(
                    f"{self.name}: step {s} ({name}) has no dimension "
                    f"{dimension!r} to split"
                )
            shares = [m.part[1:] for m in split[s]]
            extent = vars(op)[dimension]
            if shares[0][0] != 0 or shares[-1][1] != extent:
                raise Unschedulable(
                    f"{self.name}: step {s} ({name})'s parts cover {dimension} "
                    f"{shares[0][0]} to {shares[-1][1]} of its {extent}; fission "
                    f"splits all of it"
                )
            if step.gather is not None:
                raise Unschedulable(
                    f"{self.name}: step {s} ({name}) gathers, all DMA, which its "
                    f"feeds already spread over shim pairs: split, it gains nothing"
                )
            if all(axis_of(b.dims, dimension, op) is None for b in op.buffers):
                raise Unschedulable(
                    f"{self.name}: step {s} ({name})'s {dimension} sizes none of its "
                    f"buffers: no part takes a share of its work"
                )
            bound = [b for b in self.bindings if b.op is op]
            outputs = [b for b in op.buffers if b.drains]
            unsized = [
                b.name for b in outputs if axis_of(b.dims, dimension, op) is None
            ]
            if unsized and len(unsized) < len(outputs):
                raise Unschedulable(
                    f"{self.name}: step {s} ({name})'s {unsized[0]} takes no share of "
                    f"{dimension}, which its other outputs do: each part would write "
                    f"all of it"
                )
            summed = bool(unsized)
            if summed and "finish" in op.declaration.params and vars(op)["finish"]:
                raise Unschedulable(
                    f"{self.name}: step {s} ({name}) finishes each output it writes; "
                    f"a sum of its parts, each finished, is not it finished"
                )
            coded = [
                b.name
                for b in op.buffers
                if b.coded and axis_of(b.dims, dimension, op) is not None
            ]
            if coded:
                raise NotImplementedError(
                    f"{self.name}: splitting step {s} ({name})'s coded {coded[0]} "
                    f"along {dimension} by fission is not built yet: its coded "
                    f"rows are bytes, not its elements"
                )
            apart = None if summed else rows_apart(op, dimension, shares)
            if apart is not None:
                raise Unschedulable(f"{self.name}: step {s} ({name})'s {apart}")
            partial = (
                {"output_dtype": np.float32}
                if summed and "output_dtype" in op.declaration.params
                else {}
            )
            partials: dict[str, list[Handle]] = {}
            for k, (lo, hi) in enumerate(shares):
                try:
                    part = op.replace(**{dimension: hi - lo}, **partial)
                except ValueError as e:
                    raise Unschedulable(
                        f"{self.name}: step {s}'s part {dimension}[{lo}:{hi}] makes "
                        f"no {name}: {e}"
                    ) from e
                # A per-call value bounding the split dimension counts the
                # part's share of it; every other is the step's own.
                for b in bound:
                    expression = b.expression
                    if (
                        b.member.bounds is not None
                        and b.member.bounds.name == dimension
                    ):
                        expression = (expression - lo).clamp(0, hi - lo)
                    if not isinstance(expression, Affine):
                        raise NotImplementedError(
                            f"{self.name}: step {s}'s part {dimension}[{lo}:{hi}] "
                            f"bound to {expression} whatever the call, a constant "
                            f"count, is not built yet"
                        )
                    binding = _binding(part, b.member.name, expression)
                    part.use_value(b.member.name, binding.expression)
                    bindings.append(binding)
                slots: list[Handle] = []
                scatters: list[Step] = []
                for b, made, h in zip(op.buffers, part.buffers, step.slots):
                    axis = axis_of(b.dims, dimension, op)
                    if axis is None and b.drains:
                        fresh = dataclasses.replace(
                            Handle.whole(
                                made.shape,
                                made.dtype,
                                h.ref().root + PART_SUFFIX.format(s, k),
                                "intermediate",
                            ),
                            valid=dict(h.valid),
                        )
                        partials.setdefault(b.name, []).append(fresh)
                        slots.append(fresh)
                        continue
                    if axis is None:
                        slots.append(h)
                        continue
                    # Its share as the operator walks it: in the buffer's own
                    # shape, whatever shape the graph handed it in.
                    whole = dataclasses.replace(h, valid={})
                    if h.elements != math.prod(b.shape):
                        raise NotImplementedError(
                            f"{self.name}: splitting step {s} ({name})'s "
                            f"{b.name}, a view of a wider buffer, by fission is "
                            f"not built yet"
                        )
                    if h.shape != tuple(b.shape):
                        if h.valid:
                            raise NotImplementedError(
                                f"{self.name}: splitting step {s} ({name})'s "
                                f"{b.name}, bounded per call in a shape other than "
                                f"its own, by fission is not built yet"
                            )
                        whole = whole.reshape(*b.shape)
                    # Bounded on the split axis, the part's share of the bound.
                    valid = {
                        a: (n - lo).clamp(0, hi - lo) if a == axis else n
                        for a, n in h.valid.items()
                    }
                    view = dataclasses.replace(
                        whole[(slice(None),) * axis + (slice(lo, hi),)], valid=valid
                    )
                    if view.elements != made.elements:
                        raise Unschedulable(
                            f"{self.name}: step {s}'s part {dimension}[{lo}:{hi}] "
                            f"takes {view.elements} elements of {b.name}; its "
                            f"{type(part).__name__} declares {made.elements}"
                        )
                    if isinstance(view.layout, Dense):
                        pinned.setdefault(view.name, view.buffer.nbytes)
                        slots.append(view)
                        continue
                    # Its share is no contiguous run: an input gathered by a
                    # Copy into a buffer of its own, an output written to one
                    # and scattered by a Copy, as the recorder writes a view.
                    own = dataclasses.replace(
                        Handle.whole(
                            view.shape,
                            view.dtype,
                            h.ref().root + PART_SUFFIX.format(s, k),
                            "intermediate",
                        ),
                        valid=valid,
                    )
                    kwargs: dict[str, Any] = {}
                    values: dict[str, Any] = {}
                    moved = _take_views(
                        Copy, [own, view] if b.drains else [view, own], kwargs, values
                    )
                    mover = Copy(
                        **{
                            **kwargs,
                            **Copy.declaration.infer(
                                {"x": moved[0].shape}, [moved[1].shape], **kwargs
                            ),
                        }
                    )
                    for value, expression in values.items():
                        binding = _binding(mover, value, expression)
                        mover.use_value(value, binding.expression)
                        bindings.append(binding)
                    copy = Step(mover, moved, moved[:1], moved[1:])
                    (scatters if b.drains else steps).append(copy)
                    slots.append(own)
                steps.append(
                    Step(
                        part,
                        slots,
                        [x for x, b in zip(slots, part.buffers) if b.fills],
                        [x for x, b in zip(slots, part.buffers) if b.drains],
                        whole=op,
                        part=(dimension, lo, hi),
                    )
                )
                steps += scatters
            for b, h in zip(op.buffers, step.slots):
                if b.name not in partials:
                    continue
                # A sum of a bound output adds its valid leading rows alone.
                if len(h.valid) > 1 or any(a for a in h.valid):
                    raise NotImplementedError(
                        f"{self.name}: summing step {s}'s parts of {b.name}, "
                        f"bounded but on its leading axis, is not built yet"
                    )
                count = next(
                    (n * (h.elements // h.shape[0]) for n in h.valid.values()), None
                )
                running, *rest = partials[b.name]
                adds: list[Operator] = []
                for k, other in enumerate(rest, start=1):
                    out = (
                        h
                        if k == len(rest) and running.dtype == h.dtype
                        else Handle.whole(
                            (running.elements,),
                            running.dtype,
                            h.ref().root + SUM_SUFFIX.format(s, k),
                            "intermediate",
                        )
                    )
                    adds.append(
                        ElementwiseAdd(size=running.elements, dtype=running.dtype)
                    )
                    steps.append(Step(adds[-1], [running, other, out], [], []))
                    running = out
                if running is not h:
                    adds.append(Convert(size=running.elements))
                    steps.append(Step(adds[-1], [running, h], [], []))
                for at, adder in enumerate(adds, start=len(steps) - len(adds)):
                    flat = [
                        dataclasses.replace(
                            dataclasses.replace(x, valid={}).reshape(x.elements),
                            valid={} if count is None else {0: count},
                        )
                        for x in steps[at].slots
                    ]
                    steps[at] = Step(
                        adder,
                        flat,
                        [x for x, c in zip(flat, adder.buffers) if c.fills],
                        [x for x, c in zip(flat, adder.buffers) if c.drains],
                    )
                    if count is not None:
                        binding = _binding(adder, "valid", count)
                        adder.use_value("valid", binding.expression)
                        bindings.append(binding)
        start.append(len(steps))
        running = {id(step.op) for step in steps}
        return dataclasses.replace(
            self,
            steps=steps,
            pinned=pinned,
            bindings=[b for b in self.bindings if id(b.op) in running] + bindings,
            host=[dataclasses.replace(h, at=start[h.at]) for h in self.host],
        )

    def parts(self, profile: Profile) -> list[tuple[tuple[int, ...], tuple[int, ...]]]:
        """Return each top-level part ``profile``'s entries run here, the parts a schedule's order names: the steps of the match it is a part of, and its own.

        Each entry in turn, at each match no entry before it took a step of,
        as the composer builds them: an entry of one step one part, each
        other one each of its root's parts, depth-first; a configuration
        naming designs (``Configuration.by_shape``) each step part's every
        run (``runs``), none for a part whose shape runs nowhere here.
        """
        found: list[tuple[tuple[int, ...], tuple[int, ...]]] = []
        taken: set[int] = set()
        for entry in profile.entries():
            root = entry.root
            for match in self.occurrences(entry):
                if isinstance(root, Configuration) and root.by_shape:
                    # Each step part is every run of its shape.
                    runs = self.runs(entry)
                    match = tuple(s for run in runs for s in run)
                    if taken & set(match):
                        continue
                    taken.update(match)
                    found += [(match, run) for run in runs if run]
                    continue
                if taken & set(match):
                    continue
                taken.update(match)
                at = 0
                for part in (root,) if isinstance(root, Member) else root.parts:
                    found.append((match, match[at : at + len(part.steps())]))
                    at += len(part.steps())
        return found

    def ordered(self, profile: Profile, gather: bool = True) -> Recording:
        """Return this recording as ``profile``'s schedule orders it, each region the composer builds running its steps together.

        First each step its schedule recomputes (by a buffer it writes) is run
        again where it is read (``recomputed``), and each step an entry splits
        by fission run
        as its parts (``fissioned``). The regions are then the composer's matches
        of ``profile``'s region
        entries: each entry's in turn, each but those overlapping one before
        it, those an order can gather (``gatherable``); and the steps of the
        configurations run at once under each id, the composer's one pack.
        Each is contracted to one node of the steps' dependences, and each
        pair of top-level parts the schedule orders (``parts``) one before
        the other, unless one region runs both at once. The nodes
        run in topological order, earliest recorded first, and each region's
        steps in recorded order, or, where it chooses phases, in its phases'
        order (the composer runs a phase's sequence after the one before),
        unless a dependence among them runs back: so steps move only where a
        region or the schedule needs them to. A match no order gathers stays as it is,
        its steps run apart (the composer's and ``fit``'s choice too). Each step keeps its
        place in recorded order (``places``), where entries match as they do
        here.

        Args:
            profile: The profile whose schedule and entries order it.
            gather: Whether its regions' steps are gathered; False returns
                its steps run again and split, each at its recorded place,
                where entries match the steps they do gathered.

        Raises:
            Unschedulable: Two regions each depend on the other through their
                steps, so their contraction is cyclic and no order runs each
                one's steps together; or so do two parts of a region (a
                region's parts, contracted, are a partial order); the
                schedule runs a part before one whose output it reads, or
                names a part the entries do not; it runs again the writer of
                a buffer no step writes; or ``recomputed`` refuses a step it
                runs again, or ``fissioned`` a split.
            NotImplementedError: ``fissioned`` does not build a split yet.
        """
        schedules = [s for s in profile.schedules() if s.version == self.version]
        named = {root for schedule in schedules for root in schedule.recompute}
        again = sorted(
            s for s, step in enumerate(self.steps) if named & set(step.roots()[1])
        )
        unwritten = named - {root for s in again for root in self.steps[s].roots()[1]}
        if unwritten:
            raise Unschedulable(
                f"{self.name}: its schedule runs again the step writing "
                f"{sorted(unwritten)[0]}, which no step writes"
            )
        recording = (self.recomputed(again) if again else self).fissioned(profile)
        if not gather:
            return recording
        return recording._gathered(
            profile, [pair for schedule in schedules for pair in schedule.order]
        )

    def _gathered(
        self, profile: Profile, before: Sequence[tuple[int, int]]
    ) -> Recording:
        """Return this recording reordered as ``ordered`` says, ``before`` the pairs of parts its schedule orders.

        Raises:
            Unschedulable: As ``ordered`` says.
        """
        parts = [steps for _, steps in self.parts(profile)] if before else []
        for a, b in before:
            if not 0 <= min(a, b) <= max(a, b) < len(parts):
                raise Unschedulable(
                    f"{self.name}: its schedule orders part {max(a, b)}; its "
                    f"entries name {len(parts)} parts"
                )
        if before:
            succeeding: dict[int, set[int]] = {}
            for i, j in self.dependences():
                succeeding.setdefault(i, set()).add(j)
            for a, b in before:
                reached, frontier = set(parts[b]), list(parts[b])
                while frontier:
                    for j in succeeding.get(frontier.pop(), ()):
                        if j not in reached:
                            reached.add(j)
                            frontier.append(j)
                reads = sorted(reached & set(parts[a]))
                if reads:
                    raise Unschedulable(
                        f"{self.name}: its schedule runs part {a} (step "
                        f"{reads[0]}, {type(self.steps[reads[0]].op).__name__}) "
                        f"before part {b}, whose output it reads"
                    )
        regions: list[tuple[int, ...]] = []
        # A region's steps in its chosen phases' order, where that moves them.
        phased: dict[tuple[int, ...], tuple[int, ...]] = {}
        taken: set[int] = set()
        at_once: dict[int, set[int]] = {}
        dependences: set[tuple[int, int]] | None = None
        for entry in profile.entries():
            root = entry.root
            if isinstance(root, Configuration) and root.concurrent is not None:
                for match in self.occurrences(entry):
                    at_once.setdefault(root.concurrent, set()).update(match)
            if not isinstance(root, Region):
                continue
            for match in self.occurrences(entry):
                if taken & set(match):
                    continue
                # One no order gathers runs apart and takes none of its steps
                # from a later match, as the composer and fit read it.
                if len(match) > 1 and not self.gatherable(sorted(match)):
                    continue
                taken.update(match)
                for region, first in root.nested():
                    if len(region.parts) < 2 or all(
                        isinstance(p, Member) for p in region.parts
                    ):
                        continue
                    if dependences is None:
                        dependences = self.dependences()
                    part_of: dict[int, int] = {}
                    at = first
                    for k, part in enumerate(region.parts):
                        part_of.update(
                            (match[at + i], k) for i in range(len(part.steps()))
                        )
                        at += len(part.steps())
                    after = {
                        (part_of[i], part_of[j])
                        for i, j in dependences
                        if i in part_of and j in part_of and part_of[i] != part_of[j]
                    }
                    # Kahn's order over the parts: what it cannot place is on a cycle.
                    stuck = set(range(len(region.parts)))
                    while free := [
                        k for k in stuck if not any((o, k) in after for o in stuck)
                    ]:
                        stuck -= set(free)
                    if stuck:
                        spans = [
                            tuple(sorted(s for s, k in part_of.items() if k == n))
                            for n in sorted(stuck)[:2]
                        ]
                        raise Unschedulable(
                            f"{self.name}: the regions over steps {spans[0]} and "
                            f"{spans[1]} each depend on the other: their "
                            f"contraction is cyclic, so no order runs each one's "
                            f"steps together"
                        )
                places = self.places(match)
                flat = root.flattened(places)
                place = dict(zip(match, places, strict=True))
                match = tuple(sorted(match))
                # The flat region's steps in its index order: the match by place.
                by_place = sorted(match, key=place.__getitem__)
                index = {s: k for k, s in enumerate(by_place)}
                chosen = flat.step_phases(
                    (index[a], index[b])
                    for a, b in self.memory_waits(by_place, flat.edges)
                )
                if len(match) > 1:
                    regions.append(match)
                if chosen is None:
                    continue
                # Its chosen phases' sequences run in step order: its steps
                # in phase order, where no dependence among them runs back.
                if dependences is None:
                    dependences = self.dependences()
                phase = dict(zip(by_place, chosen, strict=True))
                if all(
                    phase[i] <= phase[j]
                    for i, j in dependences
                    if i in phase and j in phase
                ):
                    phased[match] = tuple(
                        sorted(match, key=lambda s: (phase[s], place[s]))
                    )
        # Configurations run at once are the composer's one pack.
        for together in at_once.values():
            steps = tuple(sorted(together))
            if len(steps) > 1 and not taken & together and self.gatherable(steps):
                regions.append(steps)
        if not before and all(
            r == tuple(range(r[0], r[-1] + 1)) and phased.get(r, r) == r
            for r in regions
        ):
            return self
        node = list(range(len(self.steps)))
        members: dict[int, tuple[int, ...]] = {s: (s,) for s in node}
        for steps in regions:
            for s in steps:
                node[s] = steps[0]
            members[steps[0]] = phased.get(steps, steps)
            for s in steps[1:]:
                del members[s]
        ordering = [(i, j) for a, b in before for i in parts[a] for j in parts[b]]
        contraction = [(node[i], node[j]) for i, j in [*self.dependences(), *ordering]]
        # A host step is a node every step before it runs before and every
        # step after it after: no step moves past one.
        barrier = {len(self.steps) + k: h.at for k, h in enumerate(self.host)}
        crossing = [
            (node[i], n) if i < at else (n, node[i])
            for n, at in barrier.items()
            for i in range(len(self.steps))
        ]
        # Kahn's order, first over the steps alone (a cyclic contraction),
        # then with the host steps among them.
        passes = [(contraction, members)]
        if barrier:
            passes.append(
                (contraction + crossing, {**members, **dict.fromkeys(barrier, ())})
            )
        for edges, nodes in passes:
            after: dict[int, set[int]] = {n: set() for n in nodes}
            needs = dict.fromkeys(nodes, 0)
            for a, b in edges:
                if a != b and b not in after[a]:
                    after[a].add(b)
                    needs[b] += 1
            ready = [n for n, k in needs.items() if k == 0]
            heapq.heapify(ready)
            order: list[int] = []
            host_at: dict[int, int] = {}
            while ready:
                n = heapq.heappop(ready)
                if n in barrier:
                    host_at[n] = len(order)
                order += nodes[n]
                for m in after[n]:
                    needs[m] -= 1
                    if needs[m] == 0:
                        heapq.heappush(ready, m)
            if len(order) < len(self.steps) and edges is contraction:
                stuck = [nodes[n] for n, k in needs.items() if k and len(nodes[n]) > 1]
                raise Unschedulable(
                    f"{self.name}: the regions over steps {stuck[0]} and "
                    f"{stuck[-1]} each depend on the other: their contraction is "
                    f"cyclic, so no order runs each one's steps together"
                )
            if len(order) < len(self.steps):
                raise Unschedulable(
                    f"{self.name}: its schedule runs a part past a host step, "
                    f"which no step moves past"
                )
        if order == list(range(len(self.steps))):
            return self
        return dataclasses.replace(
            self,
            steps=[self.steps[s] for s in order],
            host=[
                dataclasses.replace(h, at=host_at[len(self.steps) + k])
                for k, h in enumerate(self.host)
            ],
            recorded_order=self.places(order),
        )

    def spanned(self, entry: Entry) -> tuple[Region, tuple[int, ...]] | None:
        """Return the region one command of this repeated version runs for ``entry``, and its steps, where ``entry`` carries a value across calls.

        Each call's first match of ``entry`` but for its edges across calls,
        in turn, as one region (``Region.repeated``): each such edge runs from
        a call's producer into the next call's consumer, the carry's link
        between them (``repeated``). None where this runs one call a command,
        merged ones, or ``entry`` carries nothing across calls.

        Raises:
            Unschedulable: A call's producer does not write what the next
                call's consumer reads: a carry across calls is a buffer the
                recording carries, read where it was written.
            NotImplementedError: A call holds no match of ``entry``.
        """
        root = entry.root
        if (
            self.calls == 1
            or self.stacked
            or not isinstance(root, Region)
            or not any(e.across_calls for e in root.edges)
        ):
            return None
        within = Entry(
            dataclasses.replace(
                root,
                edges=tuple(e for e in root.edges if not e.across_calls),
                phases=None,
            ),
            entry.scope,
        )
        n = len(self.steps) // self.calls
        found = self.occurrences(within)
        matches = []
        for j in range(self.calls):
            mine = [m for m in found if j * n <= min(m) and max(m) < (j + 1) * n]
            if not mine:
                raise NotImplementedError(
                    f"{self.name}: call {j} holds no match of {entry}: carrying "
                    f"across some calls of a command only is not built yet"
                )
            matches.append(mine[0])
        for e in root.edges:
            if not e.across_calls:
                continue
            for made, reads in itertools.pairwise(matches):
                wrote, read = (
                    {
                        ref.root
                        for ref, b in zip(step.refs(), step.op.buffers)
                        if b.name == name
                    }
                    for step, name in (
                        (self.steps[made[e.producer]], e.output),
                        (self.steps[reads[e.consumer]], e.input),
                    )
                )
                if wrote != read:
                    raise Unschedulable(
                        f"{e} carries {sorted(wrote)} into the next call, which "
                        f"reads {sorted(read)}: a carry across calls is a buffer "
                        f"the recording carries, read where it was written"
                    )
        return root.repeated(self.calls), tuple(s for m in matches for s in m)

    def merged(self, calls: int) -> Recording:
        """Return the derived version running ``calls`` of this one's calls as one call, each step over the calls' data at once (``Operator.merged``).

        Every buffer a step reads or writes but a weight is the calls' stacked
        along its leading axis, inputs and returned outputs included, which
        ``CarriedLoop.calls`` stacks and splits; a weight stays one, which
        every call reads.

        Raises:
            NotImplementedError: It carries values, buffers or state, takes
                per-call values, runs a host step or encodes an input from an
                address; a step reads or writes part of a buffer that is not
                a weight (a slice, a stride, a gather); or a step's operator
                does not merge calls.
        """
        unbuilt = [
            what
            for what, kept in (
                ("carried values", self.carry),
                ("carried buffers or state", self.feedback or self.states),
                ("per-call values", self.values or self.bindings),
                ("a host step", self.host),
                ("an input encoded from an address", self.encoders or self.addresses),
            )
            if kept
        ]
        if unbuilt:
            raise NotImplementedError(
                f"{self.name}: {calls} calls merged into one of a version with "
                f"{unbuilt[0]} are not built yet"
            )
        weights = {h.buffer.name for _, h in self.weights.values()}
        buffers: dict[str, Buffer] = {}
        for i, step in enumerate(self.steps):
            for h in step.slots:
                if h.buffer.name in weights:
                    continue
                if h.layout != Dense() or h.shape != h.buffer.shape or not h.shape:
                    raise NotImplementedError(
                        f"{self.name}: {calls} calls merged into one, where step "
                        f"{i} ({type(step.op).__name__}) reads or writes part of "
                        f"{h.buffer.name}, are not built yet"
                    )
                b = h.buffer
                buffers[b.name] = dataclasses.replace(
                    b, shape=(calls * b.shape[0], *b.shape[1:])
                )
        stacking = _Stacking(buffers, calls)
        ops: dict[int, Operator] = {}
        steps = []
        for step in self.steps:
            if id(step.op) not in ops:
                kept = frozenset(
                    b.name
                    for b, h in zip(step.op.buffers, step.slots)
                    if h.buffer.name in weights
                )
                ops[id(step.op)] = step.op.merged(calls, kept)
            op = ops[id(step.op)]
            # Each stacked buffer in the merged operator's own shape.
            shaped = {
                id(h): (
                    stacking.handle(h).reshape(tuple(b.shape))
                    if h.buffer.name in buffers and tuple(b.shape) != h.shape
                    else stacking.handle(h)
                )
                for b, h in zip(op.buffers, step.slots)
            }
            steps.append(
                dataclasses.replace(
                    step,
                    op=op,
                    slots=[shaped[id(h)] for h in step.slots],
                    inputs=[shaped.get(id(h), stacking.handle(h)) for h in step.inputs],
                    outputs=[
                        shaped.get(id(h), stacking.handle(h)) for h in step.outputs
                    ],
                )
            )
        return dataclasses.replace(
            self,
            name=f"{self.name}_merged{calls}",
            pinned={
                n: nbytes * calls if n in buffers else nbytes
                for n, nbytes in self.pinned.items()
            },
            steps=steps,
            inputs=[stacking.handle(h) for h in self.inputs],
            outputs=[stacking.handle(h) for h in self.outputs],
            returned=[stacking.handle(h) for h in self.returned],
            calls=calls,
            derived_from=self.version,
            stacked=True,
        )

    def substituted(
        self, profile: Profile, among: Collection[int] | None = None
    ) -> Recording:
        """Return this recording with each step ``profile`` substitutes run as its graph, in its place (``Operator.equivalent``).

        A step is substituted where its class is a ``Substitution``'s
        member's and its dims are named there, by the first such. The graph
        is recorded on the step's own handles and writes its results into the
        step's outputs, so every buffer but the graph's own intermediates is
        as recorded; its weights join the recording's, its operators take
        the per-call bounds its handles carry, and its steps the step's place
        in recorded order (``places``), in their own order there. Where no
        step is substituted, this recording.

        Args:
            profile: The profile whose substitutions run.
            among: The steps, by index, that may be substituted: those a
                recording a profile substituted already kept as recorded;
                None for every one.

        Raises:
            ValueError: A step's operator declares no such graph, or refuses
                to record it on the step's handles.
            NotImplementedError: A substituted step reads a per-call value
                its graph does not take, or the graph records it other than
                through its operators' bounds.
        """
        chosen = profile.for_version(self.version).substitutions()
        if not chosen:
            return self
        taken = {h.ref().root for step in self.steps for h in step.slots}
        taken |= {h.name for h in (*self.inputs, *self.outputs, *self.returned)}
        taken |= set(self.residents)
        recorder = Recorder(self.name, inputs=taken)
        steps: list[Step] = []
        at: list[int] = []
        # Each step's place in recorded order: a graph's steps the place of
        # the step they replace, in their own order there.
        places: list[tuple[int, int]] = []
        running: dict[int, list[Operator]] = {}
        pinned = dict(self.pinned)
        with recorder:
            for k, (place, step) in enumerate(
                zip(self.places(range(len(self.steps))), self.steps)
            ):
                at.append(len(steps))
                op = step.op
                dims = Profile.dims(type(op), vars(op))
                by = next(
                    (
                        s.by
                        for s in chosen
                        if isinstance(op, s.member.cls)
                        and Profile.matches(s.member.dims, dims)
                    ),
                    None,
                )
                if among is not None and k not in among:
                    by = None
                if by is None:
                    steps.append(step)
                    places.append((place, 0))
                    continue
                first = len(recorder.steps)
                try:
                    op.equivalent(
                        by, {b.name: h for b, h in zip(op.buffers, step.slots)}
                    )
                except TypeError as e:
                    raise NotImplementedError(
                        f"{self.name}: {type(op).__name__} as {by!r} on its "
                        f"handles is not built yet: {e}"
                    ) from e
                made = recorder.steps[first:]
                steps += made
                places += [(place, k) for k in range(len(made))]
                running.setdefault(id(op), []).extend(s.op for s in made)
                # A buffer the step named whole that its graph names only in
                # part (a window of it) takes its size from here.
                whole = {
                    h.ref().root
                    for s in made
                    for h in s.slots
                    if h.ref().nbytes is None
                }
                for h in step.slots:
                    if h.buffer.name not in whole:
                        pinned.setdefault(h.buffer.name, h.buffer.nbytes)
        kept = [b for b in self.bindings if id(b.op) not in running]
        for b in self.bindings:
            taking = [
                c
                for c in recorder.bindings
                if any(c.op is new for new in running.get(id(b.op), ()))
            ]
            if id(b.op) in running and not any(
                c.expression == b.expression for c in taking
            ):
                raise NotImplementedError(
                    f"{self.name}: {type(b.op).__name__} reads {b.member.name} = "
                    f"{b.expression}, which the graph it runs as does not take: "
                    f"substituting it is not built yet"
                )
        if recorder.states or recorder.encoders or recorder.addresses or recorder.host:
            raise NotImplementedError(
                f"{self.name}: a graph substituted for a step holding state, "
                f"gathering by ids or running on the host is not built yet"
            )
        rank = {p: k for k, p in enumerate(sorted(places))}
        return dataclasses.replace(
            self,
            steps=steps,
            weights={**self.weights, **recorder.weights},
            bindings=kept + recorder.bindings,
            limits=self.limits + recorder.limits,
            pinned=pinned,
            host=[
                dataclasses.replace(h, at=at[h.at] if h.at < len(at) else len(steps))
                for h in self.host
            ],
            recorded_order=(
                tuple(rank[p] for p in places) if self.recorded_order else ()
            ),
            graph=None,
        )

    def occurrences(self, entry: Entry) -> tuple[tuple[int, ...], ...]:
        """Return each match of ``entry`` in this recording: the step each of its steps is, depth-first.

        A match puts the entry's steps (a configuration's in recorded
        order, each step's place before ``ordered`` moved it, ``places``; a
        region's parts in any order its edges allow, whatever order the
        profile lists them in, alike parts that swap onto each other as
        listed) on steps of their classes whose dims they name (their tunables are what the entry sets,
        not what it matches); each edge's producer writes, through its output,
        the buffer its consumer reads through its input; and each inflow's
        consumer reads the inflow's buffer. Overlapping matches are each
        returned. ``entry.scope`` keeps those of its versions and the runs of
        its shape it names; its device part is the build's to apply
        (``Profile.for_part``).

        A configuration that names designs (``Configuration.by_shape``) has
        one match, a run of its own for each step whose shape runs here: its
        earliest free run, else one an earlier step gives up for another of
        its runs (a step to a run each, where any assignment gives one); a
        step no assignment frees a run for takes its first, which ``fit``
        refuses by name. Its configuration is then
        ``Configuration.present``; ``runs`` gives the rest.

        Raises:
            ValueError: A step's dims name one of its class's tunables, or
                an edge or an inflow names an operand its step's class does
                not have.
        """
        members = entry.root.steps()
        for m in members:
            named = sorted(m.dims.keys() & set(m.cls.declaration.tunables))
            if named:
                raise ValueError(
                    f"{m.cls.__name__}'s dims name its tunables {named}; an "
                    f"entry sets those in tunables"
                )
        if not entry.scope.applies(self.version):
            return ()
        if isinstance(entry.root, Configuration) and entry.root.by_shape:
            # Each step on a run of its own, as an ordered match puts two
            # steps of one shape on two runs: a bipartite matching, each step
            # in turn taking its earliest free run, else the end of the
            # shortest path of steps each giving up its run for another.
            runs = [r for r in self.runs(entry) if r]
            assigned: dict[int, int] = {}
            owner: dict[int, int] = {}
            for k in range(len(runs)):
                came: dict[int, int] = {}
                frontier, free = [k], None
                while frontier and free is None:
                    later = []
                    for j in frontier:
                        for r in runs[j]:
                            if r in came:
                                continue
                            came[r] = j
                            if r not in owner:
                                free = r
                                break
                            later.append(owner[r])
                        if free is not None:
                            break
                    frontier = later
                while free is not None:
                    j = came[free]
                    given_up = assigned.get(j)
                    assigned[j], owner[free] = free, j
                    free = None if j == k else given_up
            match = tuple(assigned.get(k, run[0]) for k, run in enumerate(runs))
            return (match,) if match else ()
        fits = self._fitting(members)
        wired, fed = entry.root.wiring()
        edges = [(p, e.output, c, e.input) for e, p, c in wired]
        inflows = [(i.buffer, c, i.input) for i, c in fed]
        names = [
            {b.name: ref.root for ref, b in zip(step.refs(), step.op.buffers)}
            for step in self.steps
        ]
        for producer, output, consumer, input in edges:
            for i, name in ((producer, output), (consumer, input)):
                if fits[i] and not any(name in names[s] for s in fits[i]):
                    raise ValueError(
                        f"{members[i].cls.__name__} has no operand {name!r}"
                    )
        shape = (
            Counter(
                (dataclasses.replace(e, producer=0, consumer=0), p, c)
                for e, p, c in wired
            ),
            Counter((dataclasses.replace(i, consumer=0), c) for i, c in fed),
        )
        # One match per steps, nesting and what each edge and inflow joins,
        # the first in recorded order: a region's parts listed in another
        # order match the same, and alike ones swapped are no other match.
        found = []
        seen = set()
        for match in _Matcher(
            fits,
            edges,
            inflows,
            names,
            _in_recorded_order(entry.root, shape),
            self.places(range(len(self.steps))),
        ).matches():
            key = (
                _nested(entry.root, match),
                frozenset(
                    Counter((match[p], o, match[c], i) for p, o, c, i in edges).items()
                ),
                frozenset(Counter((b, match[c], i) for b, c, i in inflows).items()),
            )
            if key not in seen:
                seen.add(key)
                found.append(match)
        if entry.scope.occurrences is None:
            return tuple(found)
        return tuple(found[k] for k in entry.scope.occurrences if k < len(found))

    def holds(self, entry: Entry, match: Sequence[int]) -> bool:
        """Return whether ``match`` puts ``entry``'s steps, depth-first, on steps of their shapes, as ``occurrences`` matches it, its recorded order aside.

        Each step distinct, of its member's class and dims (``_fitting``),
        each edge's producer writing through its output the buffer its
        consumer reads through its input, and each inflow's consumer
        reading its buffer; found without enumerating the entry's matches.
        """
        members = entry.root.steps()
        if len(match) != len(members) or len(set(match)) != len(match):
            return False
        fits = self._fitting(members)
        if any(s not in fit for s, fit in zip(match, fits, strict=True)):
            return False
        names = [
            {b.name: ref.root for ref, b in zip(step.refs(), step.op.buffers)}
            for step in self.steps
        ]
        wired, fed = entry.root.wiring()
        return all(
            names[match[p]].get(e.output) is not None
            and names[match[p]].get(e.output) == names[match[c]].get(e.input)
            for e, p, c in wired
        ) and all(names[match[c]].get(i.input) == i.buffer for i, c in fed)

    def _fitting(self, members: Sequence[Member]) -> list[list[int]]:
        """Return the steps each of ``members`` may be: of its class, its dims named, ascending.

        A part of a step split by fission is matched by the step it is a
        part of, and only by a member naming that part.
        """
        whole = [step.op if step.whole is None else step.whole for step in self.steps]
        return [
            [
                s
                for s, step in enumerate(self.steps)
                if step.part == m.part
                and isinstance(whole[s], m.cls)
                and Profile.matches(
                    m.dims, Profile.dims(type(whole[s]), vars(whole[s]))
                )
            ]
            for m in members
        ]

    def runs(self, entry: Entry) -> tuple[tuple[int, ...], ...]:
        """Return the steps each of ``entry``'s steps runs as here, depth-first, at every match (``occurrences``); empty where it matches none.

        A configuration that names designs (``Configuration.by_shape``)
        loads every run of each step's shape, in any order: every step of
        its class whose dims it names; ``entry.scope``'s runs keep those of
        each, by index. A step whose shape runs nowhere here loads none; the
        configuration matches none where none of its steps runs.
        """
        root = entry.root
        if not (isinstance(root, Configuration) and root.by_shape):
            found = self.occurrences(entry)
            return (
                tuple(
                    tuple(dict.fromkeys(match[k] for match in found))
                    for k in range(len(root.steps()))
                )
                if found
                else ()
            )
        if not entry.scope.applies(self.version):
            return ()
        kept = entry.scope.occurrences
        runs = tuple(
            tuple(f if kept is None else (f[k] for k in kept if k < len(f)))
            for f in self._fitting(root.steps())
        )
        return runs if any(runs) else ()

    @property
    def reads(self) -> set[str]:
        """The per-call values a call of this version must give.

        Its carried ones and those its steps, bounds, host encodings and
        carry read, not a gather's table address, which the image writes
        itself.
        """
        expressions = [
            *(b.expression for b in self.bindings),
            *(limit.expression for limit in self.limits),
            *(limit.plus for limit in self.limits if limit.plus is not None),
            *(e for e in self.carry.values() if isinstance(e, Affine)),
            *(
                e.bound
                for held in self.encoders.values()
                for e in held
                if e.bound is not None
            ),
            *(n for s in self.host for h in s.reads for n in h.valid.values()),
        ]
        declared = {v.name for v in self.values}
        carried = {v.name for v in self.values if v.marker is Kind.CARRIED}
        return ({e.value.name for e in expressions} & declared) | carried

    @classmethod
    def of_steps(
        cls,
        name: str,
        steps: Iterable[SequenceStep],
        inputs: Iterable[str],
        outputs: Iterable[str],
        pinned: Mapping[str, int] | None = None,
        feedback: Iterable[str] = (),
    ) -> Recording:
        """Build a graph of ``steps`` over buffers known by name.

        A buffer some step names whole takes that step's declared shape and
        type (a block float's, its bytes), and each other step naming it whole
        sees it in its own shape (``Handle.reshape``); one named only in part
        is bytes, as many as ``pinned`` gives it. The host writes ``inputs``
        and reads ``outputs``, and
        ``pinned`` sizes a buffer a step names only in part or holds at a
        size of its own; what it reads is what a call returns.
        """
        pinned = dict(pinned or {})
        steps = list(steps)
        typed: dict[str, tuple[tuple[int, ...], Any]] = {}
        for step in steps:
            for ref, b in zip(step.buffers, step.op.buffers, strict=True):
                if ref.nbytes is None:
                    typed.setdefault(
                        ref.root,
                        (
                            ((b.nbytes,), np.uint8)
                            if bfp.is_bfp(b.dtype)
                            else (b.shape, b.dtype)
                        ),
                    )
        roots: dict[str, Handle] = {}
        recording = []
        for step in steps:
            slots = []
            for ref, b in zip(step.buffers, step.op.buffers, strict=True):
                root = roots.setdefault(
                    ref.root,
                    Handle.whole(
                        *typed.get(ref.root, ((pinned.get(ref.root, 0),), np.uint8)),
                        ref.root,
                        "intermediate",
                    ),
                )
                if ref.nbytes is None:
                    shape = (b.nbytes,) if bfp.is_bfp(b.dtype) else tuple(b.shape)
                    seen = shape != root.shape and math.prod(shape) == root.elements
                    slots.append(root.reshape(shape) if seen else root)
                    continue
                slots.append(
                    Handle(root.buffer, (ref.nbytes,), np.uint8, {}, Dense(ref.start))
                )
            declared = list(zip(slots, step.op.buffers))
            recording.append(
                Step(
                    step.op,
                    slots,
                    [h for h, b in declared if b.fills],
                    [h for h, b in declared if b.drains],
                )
            )
        returned = [
            Handle.whole(*typed.get(n, ((pinned.get(n, 0),), np.uint8)), n, "output")
            for n in outputs
        ]
        return cls(
            name,
            recording,
            [
                Handle.whole(*typed.get(n, ((pinned.get(n, 0),), np.uint8)), n, "input")
                for n in inputs
            ],
            returned,
            pinned,
            feedback=list(feedback),
            returned=list(returned),
        )

    @classmethod
    def of_step(cls, op: Operator) -> Recording:
        """Build a recording of ``op`` alone, over its own buffers by their declared names.

        The host writes what it reads and reads what it only writes.
        """
        return cls.of_steps(
            op.name,
            [SequenceStep(op, tuple(BufferRef(b.name) for b in op.buffers))],
            [b.name for b in op.buffers if b.fills],
            [b.name for b in op.buffers if b.drains and not b.fills],
        )

    @property
    def residents(self) -> dict[str, Hashable]:
        """Buffer name -> storage key of every weight and state.

        The same in every recording so each version addresses one copy.
        """
        found: dict[str, Hashable] = {
            h.name: key for key, (_, h) in self.weights.items()
        }
        found.update((h.name, key) for key, (_, h) in self.states.items())
        return found

    @property
    def held(self) -> set[str]:
        """The buffer roots the host or a later call holds: outputs, feedback, pinned and resident buffers."""
        return (
            {h.name for h in self.outputs}
            | set(self.feedback)
            | set(self.pinned)
            | set(self.residents)
        )

    def carried(self) -> list[tuple[str, int]]:
        """Return each buffer root a step writes that outlasts the call, and the first step writing it.

        Feedback, states, inputs, residents and pinned buffers, but a
        returned output each step reads only where this call already wrote
        it: the host's after each call, though pinned as written in parts.
        """
        readers, writers = self.users()
        handed = self.reads_only_written(
            {
                root
                for root in {h.ref().root for h in self.returned}
                if -1 not in writers.get(root, [-1]) + readers.get(root, [])
            }
        )
        persist = (
            set(self.feedback)
            | {h.ref().root for _, h in self.states.values()}
            | {h.ref().root for h in self.inputs}
            | set(self.pinned) - handed
            | set(self.residents)
        )
        return [
            (root, w)
            for root, ws in writers.items()
            if root in persist
            for w in sorted(set(ws) - {-1})[:1]
        ]

    def users(self) -> tuple[dict[str, list[int]], dict[str, list[int]]]:
        """Return the steps reading and writing each buffer root, a host step's index -1.

        In step order, a step once per buffer it names the root with.
        """
        readers: dict[str, list[int]] = {}
        writers: dict[str, list[int]] = {}
        for i, step in enumerate(self.steps):
            reads, writes = step.roots()
            for root in reads:
                readers.setdefault(root, []).append(i)
            for root in writes:
                writers.setdefault(root, []).append(i)
        for host_step in self.host:
            for h in host_step.reads:
                readers.setdefault(h.ref().root, []).append(-1)
            for h in host_step.writes:
                writers.setdefault(h.ref().root, []).append(-1)
        return readers, writers

    def memory_waits(
        self, match: Sequence[int], edges: Sequence[Edge]
    ) -> tuple[tuple[int, int], ...]:
        """Each pair of a region's steps that depend through host memory with no edge between them.

        Two steps depend where one writes bytes of a host buffer the other
        reads or writes too (``Step.conflicts``), but for the buffers an
        edge of the region joining them carries on chip: there the later in
        recorded order runs a phase after the earlier (``Fusion.waits``), so a
        reader sees the write landed and a writer does not overwrite what is
        still to be read. An edge orders only its own buffer: its consumer
        overwriting another the producer reads (in place) waits all the same.

        Args:
            match: The region's steps, as indices into ``steps``.
            edges: The region's edges, indexing ``match``.

        Returns:
            Each such pair ``(earlier, later)``, as indices into ``steps``.
        """
        carried: dict[tuple[int, int], set[tuple[str, str]]] = {}
        for e in edges:
            carried.setdefault((match[e.producer], match[e.consumer]), set()).add(
                (e.output, e.input)
            )
        return tuple(
            (a, b)
            for a, b in itertools.combinations(sorted(match), 2)
            if self.steps[a].conflicts(self.steps[b], carried.get((a, b), ()))
        )

    def dependences(self) -> set[tuple[int, int]]:
        """Index pairs ``(i, j)``, ``i < j``, whose steps are not independent: one writes bytes of a buffer the other reads or writes (``Step.conflicts``).

        Worked out once for the steps it holds: every pair's conflicts, which
        each ``gatherable`` asks of.
        """
        if (
            self._dependences is None
            or len(self._dependences[0]) != len(self.steps)
            or any(a is not b for a, b in zip(self._dependences[0], self.steps))
        ):
            uses = [step.roots() for step in self.steps]
            writes = [set(w) for _, w in uses]
            touched = [set(r) | set(w) for r, w in uses]
            self._dependences = (
                tuple(self.steps),
                frozenset(
                    (i, j)
                    for i in range(len(self.steps))
                    for j in range(i + 1, len(self.steps))
                    if (writes[i] & touched[j] or writes[j] & touched[i])
                    and self.steps[i].conflicts(self.steps[j])
                ),
            )
        return set(self._dependences[1])

    def gatherable(self, steps: Sequence[int]) -> bool:
        """Whether an order keeping every dependence (``dependences``) runs ``steps`` together.

        Their set is convex, no step outside it depending on one of them and
        having one depend on it, and no host step runs among them.
        """
        lo, hi = steps[0], steps[-1]
        if self.crosses_host(lo, hi):
            return False
        if list(steps) == list(range(lo, hi + 1)):
            return True
        inside = set(steps)
        preds: dict[int, set[int]] = {}
        succs: dict[int, set[int]] = {}
        for i, j in self.dependences():
            if lo <= i and j <= hi:
                preds.setdefault(j, set()).add(i)
                succs.setdefault(i, set()).add(j)
        ancestors: set[int] = set()
        descendants: set[int] = set()
        for found, links in ((ancestors, preds), (descendants, succs)):
            frontier = list(steps)
            while frontier:
                for nxt in links.get(frontier.pop(), set()) - inside - found:
                    found.add(nxt)
                    frontier.append(nxt)
        return not ancestors & descendants

    def crosses_host(self, lo: int, hi: int) -> bool:
        """Whether a host step runs between steps ``lo`` and ``hi`` (inclusive).

        Host code the model's own graph runs between two device dispatches, which neither
        packing concurrently nor merging back to back nor folding may skip past.
        """
        return any(lo < s.at <= hi for s in self.host)

    def value_range(self, name: str) -> tuple[int, int] | None:
        """Return the least and the largest per-call value ``name`` every limit on it alone admits, or None where no limit bounds it.

        Raises:
            ValueError: The limits on it admit no value.
        """
        on = [
            limit
            for limit in self.limits
            if limit.plus is None
            and limit.expression.value.name == name
            and limit.expression.linear
            and limit.expression.scale > 0
        ]
        if not on:
            return None
        least = max(
            -(-(limit.lo - limit.expression.bias) // limit.expression.scale)
            for limit in on
        )
        most = min(
            (limit.hi - 1 - limit.expression.bias) // limit.expression.scale
            for limit in on
        )
        if least > most or not all(
            limit.lo <= limit.evaluate({name: at}) < limit.hi
            for limit in on
            for at in (least, most)
        ):
            raise ValueError(f"{self.name}: the limits on {name} admit no value")
        return least, most

    def check_limits(self, values: Mapping[str, int]) -> None:
        """Raise ``IndexError`` if ``values`` index or bound a view outside it."""
        for limit in self.limits:
            at = limit.evaluate(values)
            if not limit.lo <= at < limit.hi:
                raise IndexError(
                    f"{self.name}: {limit} is {at}, outside "
                    f"[{limit.lo}, {limit.hi}) for {limit.view}"
                )

    def rebind(self, replaced: Mapping[int, Sequence[Operator]]) -> None:
        """Bind each per-call value of an operator ``replaced`` names (by ``id``) to each of its replacements too.

        Run once ``steps`` hold the replacements: a replaced operator keeps its own
        bindings only while a step still runs it (one instance called at several
        steps, only some of them replaced).
        """
        running = {id(s.op) for s in self.steps}
        bindings = []
        for b in self.bindings:
            if id(b.op) in running or id(b.op) not in replaced:
                bindings.append(b)
            bindings += [
                dataclasses.replace(b, op=new, member=new.value(b.member.name))
                for new in replaced.get(id(b.op), ())
            ]
        self.bindings = bindings

    def reference(
        self, tensors: Mapping[str, np.ndarray], values: Mapping[str, int]
    ) -> tuple[list[np.ndarray], dict[str, int]]:
        """Run each step's ``reference()`` on host buffers.

        Return the returned outputs, cut to their bounds, and each
        carried value's next. A state's buffer is its ``host`` array,
        kept from call to call.

        Raises:
            IndexError: ``values`` index or bound a view outside it.
        """
        self.check_limits(values)
        buffers: dict[str, np.ndarray] = {}

        def store(name: str, array) -> None:
            buffers[name] = np.ascontiguousarray(array).reshape(-1).view(np.uint8)

        for h in self.inputs:
            store(h.name, tensors[h.name])
        # A coded weight's readers read the weight it codes, as their reference does.
        logical: dict[str, np.ndarray] = {}
        for array, h in self.weights.values():
            if isinstance(array, CodedWeight):
                logical[h.name] = np.asarray(array.array)
            else:
                store(h.name, array)
        for state, h in self.states.values():
            if state.host is None:
                state.host = np.zeros(state.shape, state.dtype)
            store(h.name, state.host)

        def view(h: Handle) -> np.ndarray:
            ref = h.ref()
            if ref.root not in buffers:
                buffers[ref.root] = np.zeros(h.buffer.nbytes, np.uint8)
            if isinstance(h.layout, Strided):
                # A view a step reads (``Operand.view``): its walk of the buffer.
                whole = buffers[ref.root].view(h.dtype)
                walked = h.layout.tap.gather(np.arange(whole.size))
                return whole[walked].reshape(h.shape)
            raw = buffers[ref.root][ref.start : ref.start + h.nbytes]
            return raw if bfp.is_bfp(h.dtype) else raw.view(h.dtype).reshape(h.shape)

        bound: dict[int, list[Binding]] = {}
        for b in self.bindings:
            bound.setdefault(id(b.op), []).append(b)
        kept = {h.ref().root for h in (*self.inputs, *self.returned)}
        kept |= {
            h.ref().root for _, h in (*self.weights.values(), *self.states.values())
        }
        kept |= {n.ref().root for n in self.carry.values() if not isinstance(n, Affine)}
        last: dict[str, int] = {}
        for i, step in enumerate(self.steps):
            gather = [] if step.gather is None else [step.gather]
            for h in (*step.slots, *step.inputs, *step.outputs, *gather):
                last[h.ref().root] = i
        host: dict[int, list[HostStep]] = {}
        for s in self.host:
            host.setdefault(s.at, []).append(s)
            for h in (*s.reads, *s.writes):
                last[h.ref().root] = max(last.get(h.ref().root, s.at), s.at)
        # Each intermediate is dropped before the first step past its last reader,
        # so the host holds about one layer's at a time, as the device does.
        dead: dict[int, list[str]] = {}
        for root, i in last.items():
            if root not in kept:
                dead.setdefault(i + 1, []).append(root)
        for i, step in enumerate([*self.steps, None]):
            for root in dead.get(i, ()):
                buffers.pop(root, None)
            for s in host.get(i, ()):
                s.fn(
                    *(view(h)[h.valid_index(values)] for h in s.reads),
                    *(view(h) for h in s.writes),
                )
            if step is None:
                break
            if step.gather is not None:
                if step.inputs[0] is not step.gather:
                    _gather_reference(
                        step, view(step.gather)[step.gather.valid_index(values)], view
                    )
                continue
            op = step.op
            given = {
                b.member.name: b.expression.evaluate(values)
                for b in bound.get(id(op), ())
            }
            extents = {n: given[n] for n in op.bound_extents}
            if extents:
                # Each extent reads as this call's in the reference.
                op = op._at_extents(**extents)
            declared = list(zip(op.buffers, step.slots))
            if any(isinstance(h.layout, Strided) for b, h in declared if b.drains):
                raise NotImplementedError(
                    f"{self.name}: step {type(op).__name__} writes a view, which "
                    f"only a copy's walk does"
                )
            # Coded rows the host writes are read as the weight they code.
            inputs = {
                b.name: (
                    logical[h.name]
                    if h.name in logical
                    else b.logical_form(view(h)) if b.coded else view(h)
                )
                for b, h in declared
                if b.fills
            }
            outputs = {b.name: view(h) for b, h in declared if not b.fills}
            results = op._call_reference(inputs, outputs, given)
            for b, h in declared:
                if not b.drains:
                    continue
                target = outputs[b.name] if b.name in outputs else inputs[b.name]
                if results[b.name] is not target:
                    rows = h.valid_index(values)
                    result = np.asarray(results[b.name]).reshape(target.shape)
                    target[rows] = result[rows]
        returned = [view(h)[h.valid_index(values)] for h in self.returned]
        carry = {
            name: (
                nxt.evaluate(values)
                if isinstance(nxt, Affine)
                else int(view(nxt).reshape(-1)[0])
            )
            for name, nxt in self.carry.items()
        }
        return returned, carry

    def code_weights(self) -> None:
        """Encode every coded weight, a thread each, falling a refused one back to reading it plain.

        What a compile runs; a reference, which reads the weights themselves, does
        not. A weight with a row past its capacity is read plain instead, with a
        warning: a profile keyed by shape may meet a checkpoint whose weights its
        capacity does not hold.

        Raises:
            ValueError: A refused weight's reader has no coded flag to clear.
        """
        refused = encode_all(
            w for w, _ in self.weights.values() if isinstance(w, CodedWeight)
        )
        for key, (weight, h) in list(self.weights.items()):
            if isinstance(weight, CodedWeight) and weight in refused:
                logger.warning(
                    "%s: %s is read plain: %s", self.name, weight.name, refused[weight]
                )
                self.read_plain[weight.name] = str(refused[weight])
                self._read_plain(key, str(refused[weight]))
        read = {
            h.ref().root
            for step in self.steps
            for h in (*step.slots, *step.inputs, *step.outputs)
        }
        read |= {h.ref().root for s in self.host for h in (*s.reads, *s.writes)}
        coded_from = {k[0] for k in self.weights if isinstance(k, tuple)}
        unread = {
            key: h.name
            for key, (_, h) in self.weights.items()
            if key in coded_from and h.name not in read
        }
        for key, name in unread.items():
            del self.weights[key]
            del self.pinned[name]

    def coded_report(self) -> list[str]:
        """Return a line per weight read as coded rows, and per weight a coded read was given but which is read plain, with why."""
        lines = []
        for weight, h in self.weights.values():
            if isinstance(weight, CodedWeight):
                origin = "from the cache" if weight.from_cache else "encoded"
                lines.append(
                    f"{weight.name}: coded rows {h.shape} uint8 ({origin}), "
                    f"{weight.array.nbytes - h.nbytes} bytes fewer"
                )
        lines += [f"{name}: read plain: {why}" for name, why in self.read_plain.items()]
        return lines

    def report(self, plan: Plan, name: str) -> str:
        """Return ``plan``'s report for this recording as ``name``, then its ``coded_report``."""
        return "\n".join(
            [plan.report(name)] + [f"  {line}" for line in self.coded_report()]
        )

    def declared_coded(self, derived: Handle) -> list[Operator]:
        """Return each step's operator that reads the coded weight ``derived`` coded by declaration, with no flag to read it plain."""
        return [
            step.op
            for step in self.steps
            if any(
                h is derived and not isinstance(b.declared_coded, OperatorParam)
                for b, h in zip(step.op.buffers, step.slots)
            )
        ]

    def _read_plain(self, key, why: str) -> None:
        """Point every reader of the coded weight ``key`` back at the weight it codes, each reader rebuilt with its operand's coded flag cleared.

        Raises:
            ValueError: A reader reads it coded by declaration (``declared_coded``),
                with ``why`` it is read plain.
        """
        derived = self.weights.pop(key)[1]
        self.pinned.pop(derived.name, None)
        plain = self.weights[key[0]][1]
        declared = self.declared_coded(derived)
        if declared:
            raise ValueError(
                f"{self.name}: {type(declared[0]).__name__} reads {plain.name} coded "
                f"by declaration, with no flag to read it plain: {why}"
            )
        rebuilt: dict[int, Operator] = {}
        for step in self.steps:
            if not any(h is derived for h in step.slots):
                continue
            op = step.op
            if id(op) not in rebuilt:
                names = {
                    b.declared_coded.name
                    for b, h in zip(op.buffers, step.slots)
                    if h is derived
                }
                rebuilt[id(op)] = op.replace(**dict.fromkeys(names, False))
            step.op = rebuilt[id(op)]
            step.slots = [plain if h is derived else h for h in step.slots]
            step.inputs = [plain if h is derived else h for h in step.inputs]
        self.rebind({k: [op] for k, op in rebuilt.items()})

    @property
    def operators(self) -> list:
        seen = {}
        for s in self.steps:
            seen.setdefault(id(s.op), s.op)
        return list(seen.values())

    @property
    def arrays(self) -> list:
        seen = {}
        for op in self.operators:
            seen.setdefault(op.array_key(), op)
        return list(seen.values())


def _gather_reference(step: Step, ids: np.ndarray, view) -> None:
    """Run a per-call gather's step on the host.

    Writes the table's rows ``ids`` names, each clipped to the table
    where the device made them.
    """
    table, out = (view(h) for h in (step.inputs[0], step.outputs[0]))
    table = table.reshape(table.shape[0], -1)
    rows = ids.astype(np.int64)
    assert step.gather is not None, "a gather's step"
    if step.gather.role != "input":
        rows = np.clip(rows, -len(table), len(table) - 1)
    out.reshape(-1, table.shape[1])[: len(rows)] = table[rows]


class Recorder:
    """Records operator calls on handles while a graph's body runs.

    Each step it constructs takes ``profile``'s entries for graph version
    ``version`` (``Profile.make``).
    """

    def __init__(
        self,
        name: str,
        profile: Profile | None = None,
        held: Mapping[int, tuple[str, object]] | None = None,
        inputs: Iterable[str] = (),
        coded: dict[Hashable, CodedWeight] | None = None,
        version: Version | None = None,
    ) -> None:
        self.name = name
        self.profile = profile
        self.version = version
        # The graph's coded weights, shared by its versions, so each is
        # encoded once.
        self.coded = {} if coded is None else coded
        held = held or {}
        self._held_arrays = [
            x.array if isinstance(x, Weight) else x
            for _, x in held.values()
            if isinstance(x, (Weight, np.ndarray))
        ]
        self.steps: list[Step] = []
        self.weights: dict[Hashable, tuple[object, Handle]] = {}
        self.states: dict[int, tuple[State, Handle]] = {}
        self.bindings: list[Binding] = []
        self.limits: list[Limit] = []
        self._bound: dict[int, dict] = {}
        self.encoders: dict[str, list[Encoder]] = {}
        # Each encoded input's first control words, whole until a second
        # table's follow them.
        self._controls: dict[str, Handle] = {}
        self.addresses: dict[str, tuple[str, Callable, str]] = {}
        self.host: list[HostStep] = []
        self._counter = itertools.count()
        self._constants: dict[tuple, np.ndarray] = {}
        self._names: dict[int, str] = {}
        for key, (path, x) in held.items():
            self._names.setdefault(key, path)
            if isinstance(x, Weight):
                self._names.setdefault(id(x.array), path)
        self._taken = {*self._names.values(), *inputs}

    def fresh(self, name: str) -> str:
        """Return a buffer name no buffer of the graph has.

        ``name``, or the first of ``name_1``, ``name_2``, ...; a name the
        recorder makes up never aliases one it was given.
        """
        candidates = (f"{name}_{k}" for k in itertools.count(1))
        free = next(
            n for n in itertools.chain([name], candidates) if n not in self._taken
        )
        self._taken.add(free)
        return free

    def constant(self, value, width: int, dtype) -> np.ndarray:
        """Return a row of ``width`` ``value``s in ``dtype``.

        One array, so one weight buffer, per number, width and dtype.
        """
        key = (float(value), width, bfp.dtype_name(dtype))
        if key not in self._constants:
            self._constants[key] = np.full(width, value, dtype)
        return self._constants[key]

    def __enter__(self):
        self._token = graph_recorder.set(self)
        return self

    def __exit__(self, *exc):
        graph_recorder.reset(self._token)

    def operand(self, x) -> Handle:
        if isinstance(x, Handle):
            if isinstance(x.layout, Strided) and x.layout.window is not None:
                # A run from a per-call start taken whole ends inside its axis.
                _, start, width, n = x.layout.window
                end = start + width
                assert isinstance(end, Affine), "a per-call start"
                self.limit(end, 0, n + 1, x)
            return x
        if isinstance(x, State):
            key = id(x)
            if key not in self.states:
                x.name = (
                    x.name
                    or self._names.get(key)
                    or self.fresh(f"state{len(self.states)}")
                )
                self._taken.add(x.name)
                self.states[key] = (x, Handle.whole(x.shape, x.dtype, x.name, "state"))
            return self.states[key][1]
        if is_operand(x):
            array = x.array if isinstance(x, Weight) else x
            key = id(array)
            if key not in self.weights:
                name = self._names.get(id(x)) or self._names.get(key)
                if name is None and isinstance(array, np.ndarray):
                    view = self._held_view(array)
                    if view is not None:
                        return view
                name = name or self.fresh(f"w{len(self.weights)}")
                self.weights[key] = (
                    array,
                    Handle.whole(
                        array.shape, np.dtype(array.dtype).type, name, "weight"
                    ),
                )
            return self.weights[key][1]
        raise TypeError(f"{x!r} is not a graph handle, a state, or a tensor")

    def _held_view(self, x: np.ndarray) -> Handle | None:
        """``x``, a numpy view of a held array, as a view of its buffer, or None."""
        if not x.size or any(s < 0 for s in x.strides):
            return None
        address = x.__array_interface__["data"][0]
        for held in self._held_arrays:
            base = held.__array_interface__["data"][0]
            offset, misaligned = divmod(address - base, x.itemsize)
            if (
                held.dtype != x.dtype
                or not held.flags.c_contiguous
                or misaligned
                or not 0 <= offset < held.size
                or any(s % x.itemsize for s in x.strides)
            ):
                continue
            strides = [
                s // x.itemsize if n > 1 else 0 for s, n in zip(x.strides, x.shape)
            ]
            if offset + sum((n - 1) * s for n, s in zip(x.shape, strides)) >= held.size:
                continue
            if not offset and x.size == held.size and x.flags.c_contiguous:
                # All of the buffer, as a reshape: the buffer itself, which a gather reads.
                return self.operand(held).reshape(x.shape)
            tap = TensorAccessPattern(held.shape, offset, list(x.shape), strides)
            return self.operand(held).at(tap, x.shape)
        return None

    def overwrites(self, given) -> str | None:
        """Return what an output a call gives would write over that no call may.

        ``"weight"`` or ``"input"``, through any view of it, else None.
        """
        if isinstance(given, State):
            return None
        if not isinstance(given, Handle):
            return "weight"
        return given.role if given.role in ("weight", "input") else None

    def check_outputs(self, cls, outputs) -> None:
        """Raise ``TypeError`` for a given output that is a weight, an input, or a view of one.

        As a weight passed where an optional input was meant.
        """
        for given in outputs:
            kind = self.overwrites(given)
            if kind is None:
                continue
            keywords = [
                f"{m.name}="
                for m in cls.declaration.operands
                if m.fills and m.when is not None
            ]
            hint = f"; an optional input is given by keyword ({', '.join(keywords)})"
            raise TypeError(
                f"{cls.__name__}: the output given, {list(given.shape)}, is a "
                f"graph {kind} or a view of one, which a call does not write over"
                f"{hint if keywords else ''}"
            )

    def call(self, target, args, kwargs):
        """Record ``target(*args, **kwargs)``: inputs then optional outputs.

        Keywords give optional inputs, per-call value handles or, for a
        class, construction; a refusal re-raises naming the graph,
        operator and operands.
        """
        try:
            return self._call(target, args, kwargs)
        except (TypeError, ValueError, IndexError) as e:
            cls = target if isinstance(target, type) else type(target)
            given = ", ".join(self._describe(a) for a in args)
            e.args = (f"{self.name}: {cls.__name__}({given}): {e}", *e.args[1:])
            raise

    def _describe(self, x) -> str:
        """Describe ``x`` in the body's terms.

        A handle's buffer, a held tensor's path, else its kind and shape.
        """
        if isinstance(x, Handle):
            return str(x.ref())
        if isinstance(x, State) and x.name:
            return x.name
        array = x.array if isinstance(x, Weight) else x
        name = self._names.get(id(x)) or self._names.get(id(array))
        kind = "ndarray" if isinstance(x, np.ndarray) else type(x).__name__
        return name or f"{kind} {list(x.shape) if is_operand(x) else []}"

    def _call(self, target, args, kwargs):
        cls = target if isinstance(target, type) else type(target)
        inputs, outputs, kwargs = cls.call_operands(args, kwargs)
        self.check_outputs(cls, outputs)
        names = list(inputs)
        operands = [self.operand(a) for a in [*inputs.values(), *outputs]]
        values = {
            k: kwargs.pop(k)
            for k in list(kwargs)
            if isinstance(kwargs[k], (PerCall, Affine))
        }
        if any(isinstance(h.layout, Gather) for h in operands):
            return self._gather(target, operands, kwargs or values)
        called = operands
        if isinstance(target, type):
            own = self._split_values(cls, values)
            operands = _take_views(cls, operands, kwargs, own)
            op = self._construct(
                cls,
                dict(zip(names, operands)),
                operands[len(names) :],
                kwargs,
            )
        else:
            op = target
            own = self._split_values(type(op), values)
            operands = _take_views(type(op), operands, {}, own)
            if kwargs or values:
                raise TypeError(
                    f"{type(op).__name__} instance called with unexpected keyword "
                    f"arguments {sorted(kwargs) + sorted(values)}"
                )
            params = type(op).declaration.params
            type(op).declaration.infer(
                {name: h.shape for name, h in zip(names, operands)},
                [h.shape for h in operands[len(names) :]],
                **{n: vars(op)[n] for n in params if vars(op)[n] is not None},
            )
        if values:
            raise TypeError(
                f"{type(op).__name__} has no per-call value {sorted(values)}"
            )
        for name, value in own.items():
            self._bind(op, name, value)
        return self._record(op, operands, called)

    def _gather(self, target, operands: list[Handle], extra) -> Handle:
        """Record ``Copy(table[ids])`` with per-call ``ids`` as a ``Gather``.

        The host encodes an input's ids into control words each call, and
        a word source writes device-made ids into the template.
        """
        from iron.operators.copy import Copy  # a cycle
        from iron.operators.copy import Gather as GatherRows

        view = operands[0]
        assert isinstance(view.layout, Gather), "a gather"
        ids, row = view.layout.rows, math.prod(view.shape[1:])
        rows = view.buffer.nbytes // (row * bfp.itemsize(view.dtype))
        table = Handle(view.buffer, (rows, *view.shape[1:]), view.dtype)
        if target is not Copy or len(operands) != 1 or extra:
            raise TypeError(
                f"{view!r} takes the rows the input {ids.name!r} names each "
                f"call; only a Copy of it alone does, Copy(table[ids])"
            )
        given: dict[str, Any] = dict(
            rows=ids.shape[0],
            table_rows=table.shape[0],
            row=row,
            dtype=table.dtype,
        )
        if self.profile is None:
            op = GatherRows(**given)
        else:
            op = self.profile.make(GatherRows, version=self.version, **given)
        bound = ids.valid.get(0)
        if bound is not None:
            self._bind(op, "valid_rows", bound)
        if ids.role == "input":
            held = self.encoders.setdefault(ids.name, [])
            if any(e.buffer == table.name for e in held):
                raise ValueError(
                    f"the input {ids.name!r} gathers from {table.name!r} once"
                )
            # Each table's words follow the last's in the input's buffer, each
            # then a part of it, the first's too.
            start = sum(e.words for e in held)
            control = Handle.whole((start + op.words,), np.uint32, ids.name, "input")
            if not held:
                self._controls[ids.name] = control
            else:
                control = control[start:]
            if len(held) == 1:
                first = self._controls[ids.name]
                part = first[:]
                for step in self.steps:
                    step.slots = [part if h is first else h for h in step.slots]
                    step.inputs = [part if h is first else h for h in step.inputs]
            held.append(Encoder(table.name, op.control_words, bound, op.words))
        else:
            source = op.word_source()
            template = op.template[0]
            self._names[id(template)] = self.fresh(f"{table.name}_gather")
            control = self.operand(template)
            for member in ("base_lo", "base_hi"):
                name = next(
                    (
                        n
                        for n, (buffer, _, m) in self.addresses.items()
                        if (buffer, m) == (table.name, member)
                    ),
                    f"address{len(self.addresses) // 2}_{member}",
                )
                self.addresses[name] = (table.name, source.address_words, member)
                self._bind(source, member, PerCall(name, Kind.SCRATCHPAD, np.int32))
            self._record(source, [ids, control])
            self.steps[-1].gather = ids
        out = self._record(op, [table, control])
        assert isinstance(out, Handle), "one output"
        self.steps[-1].gather = ids
        return out if out.shape == view.shape else out.reshape(view.shape)

    def on_host(self, fn: Callable[..., None], reads, writes) -> None:
        """Record ``fn`` to run on the host before the next step (``HostStep``).

        Each read is contiguous and each write a contiguous part of a state.
        """
        reads = tuple(self.operand(x) for x in reads)
        writes = tuple(self.operand(x) for x in writes)
        for h in reads:
            if not isinstance(h.layout, Dense):
                raise TypeError(f"on_host reads contiguous handles, not {h!r}")
        for h in writes:
            if h.role != "state" or not isinstance(h.layout, Dense) or h.valid:
                raise TypeError(f"on_host writes contiguous parts of states, not {h!r}")
        self.host.append(HostStep(len(self.steps), fn, reads, writes))

    @staticmethod
    def _split_values(op_cls, kwargs) -> dict:
        values = {m.name for m in op_cls.declaration.per_calls}
        return {k: kwargs.pop(k) for k in list(kwargs) if k in values}

    def _construct(self, cls, inputs, outputs, kwargs) -> Operator:
        inferred = cls.declaration.infer(
            {name: h.shape for name, h in inputs.items()},
            [h.shape for h in outputs],
            **kwargs,
        )
        given = {**kwargs, **inferred}
        if self.profile is not None:
            return self.profile.make(cls, version=self.version, **given)
        pinned = frozenset(
            name
            for name, value in given.items()
            if name in cls.declaration.tunables and value is not None
        )
        return cls(**given, pinned=pinned)

    def _output_bounds(self, op, buffer, rank: int) -> dict:
        bounds = {}
        for binding in self.bindings:
            if binding.op is not op or binding.member.bounds is None:
                continue
            axis = buffer.extent_axis(binding.member)
            if axis is not None:
                bounds[axis] = binding.expression
        return bounds

    def _bind(self, op, name, value) -> None:
        if not isinstance(value, (PerCall, Affine)):
            raise TypeError(
                f"{type(op).__name__}.{name} takes a per-call value handle (a "
                f"keyword-only parameter of the graph's body), got {value!r}"
            )
        binding = _binding(op, name, value)
        bound = self._bound.setdefault(id(op), {})
        if name in bound and bound[name] != binding.expression:
            raise ValueError(
                f"{type(op).__name__}.{name} is bound to {bound[name]} at an "
                f"earlier call site and to {binding.expression} here; one instance "
                f"has one value, bind one expression at every site or use two "
                f"instances"
            )
        if name not in bound:
            op.use_value(name, binding.expression)
            bound[name] = binding.expression
            self.bindings.append(binding)

    def _record(self, op, operands, called=None):
        """Record ``op`` on ``operands``.

        ``called`` are the operands as the call gave them, a view where
        ``operands`` holds its buffer.
        """
        called = operands if called is None else called
        buffers = op.buffers
        ins = [b for b in buffers if b.fills]
        outs = [b for b in buffers if b.role is Out]
        operands = [
            self._coded_weight(op, b, h) if b.coded else h
            for h, b in zip(operands, ins)
        ] + list(operands[len(ins) :])
        given_outs = operands[len(ins) :]
        for h, b in zip(operands, ins + outs):
            shape = tuple(b.shape)
            if bfp.dtype_name(h.dtype) != bfp.dtype_name(b.dtype):
                raise TypeError(
                    f"{type(op).__name__}.{b.name} is {bfp.dtype_name(b.dtype)}; "
                    f"operand {h!r} is {bfp.dtype_name(h.dtype)}"
                )
            given = h.valid if len(h.shape) == len(shape) else _rescale_bounds(h, shape)
            for axis, count in given.items():
                extent = next(
                    (
                        m
                        for m in type(op).declaration.per_calls
                        if m.bounds is not None and b.extent_axis(m) == axis
                    ),
                    None,
                )
                if extent is None:
                    raise TypeError(
                        f"{type(op).__name__}.{b.name} cannot be bounded per call on "
                        f"axis {axis} ({count}): it declares no per_call(bounds=) for the "
                        f"field sizing it"
                    )
                self._bind(op, extent.name, count)
        slots, outputs, it, given = [], [], iter(operands[: len(ins)]), iter(given_outs)
        for b in buffers:
            if b.role is In:
                slots.append(next(it))
            elif b.role is InOut:
                h = next(it)
                slots.append(h)
                outputs.append(h)
            elif given_outs:
                slots.append(next(given))
            else:
                shape = b.shape
                # An Out(like=x) has x's shape and bounds as the call gave
                # x: (rows, cols) stays (rows, cols) through SiLU.
                bounds: dict = {}
                if b.like is not None:
                    like = called[[i.name for i in ins].index(b.like.name)]
                    shape, bounds = like.shape, dict(like.valid)
                # A copy of a view has the view's; like= gives the buffer's dims.
                elif type(op).copies_views and called[0].elements == b.elements:
                    shape, bounds = called[0].shape, dict(called[0].valid)
                if not bounds:
                    bounds = self._output_bounds(op, b, len(shape))
                name = self.fresh(f"{type(op).__name__.lower()}{next(self._counter)}")
                h = Handle.whole(shape, b.dtype, name, "intermediate")
                h = dataclasses.replace(h, valid=bounds)
                slots.append(h)
                outputs.append(h)
        self.steps.append(
            Step(op, slots, operands[: len(ins)], outputs + list(given_outs))
        )
        if not outputs:
            return None
        return outputs[0] if len(outputs) == 1 else tuple(outputs)

    def _coded_weight(self, op, b, h: Handle) -> Handle:
        """Return the derived weight a coded input ``b`` of ``op`` reads in place of ``h``.

        The weight's coded rows, one buffer for every coded read of it at one capacity.

        Raises:
            TypeError: ``h`` is not a whole weight of ``b``'s logical shape.
        """
        source = next(
            ((key, array) for key, (array, w) in self.weights.items() if w is h),
            None,
        )
        # A leading unit dimension (one matrix, one batch) is the weight's alone.
        if (
            source is None
            or h.layout != Dense()
            or h.elements != math.prod(b.logical_shape)
            or h.shape[-1] != b.logical_shape[-1]
        ):
            raise TypeError(
                f"{type(op).__name__}.{b.name} streams a weight as coded rows; "
                f"{h!r} is not a whole weight of shape {b.logical_shape}"
            )
        key, array = source
        assert isinstance(array, np.ndarray), "a weight holds its array"
        derived = (key, "coded", b.capacity)
        if derived not in self.weights:
            read_from = array.source if isinstance(array, _Param) else None
            weight = self.coded.setdefault(
                derived, CodedWeight(array, h.name, b.capacity, read_from)
            )
            self.weights[derived] = (
                weight,
                Handle.whole(weight.shape, np.uint8, f"{h.name}.coded", "weight"),
            )
        return self.weights[derived][1]

    def finish(
        self,
        inputs,
        outputs,
        values,
        carry: Mapping[str, Handle | Affine] | None = None,
        graph: Graph | None = None,
    ) -> Recording:
        """Return the recorded graph.

        ``carry`` is the next value of each carried value, whose handles
        are outputs too; ``graph`` is the graph recorded, kept to record it
        again at other shapes.
        """
        next_values = dict(carry or {})
        returned = list(outputs)
        outputs = returned + [
            h
            for h in next_values.values()
            if isinstance(h, Handle) and not any(h is o for o in returned)
        ]
        pinned = {}
        for _, h in self.weights.values():
            pinned[h.name] = h.nbytes
        for name, held in self.encoders.items():
            if len(held) > 1:
                pinned[name] = sum(e.words for e in held) * np.dtype(np.uint32).itemsize
        for _, h in self.states.values():
            pinned[h.name] = h.nbytes
        # A slice's parent needs an explicit size: no step may name it whole.
        for step in self.steps:
            for h in step.inputs + step.outputs:
                if h.layout != Dense():
                    pinned.setdefault(h.name, h.buffer.nbytes)
        # A host write's bytes are the last the host wrote there.
        written = {h.name for step in self.steps for h in step.outputs}
        for s in self.host:
            for h in s.writes:
                if h.name in written:
                    raise ValueError(
                        f"{self.name}: on_host writes {h!r}, which a step writes too"
                    )
        return Recording(
            self.name,
            self.steps,
            inputs,
            outputs,
            pinned,
            values=values,
            weights=self.weights,
            states=self.states,
            bindings=self.bindings,
            returned=returned,
            carry=next_values,
            encoders=self.encoders,
            addresses=self.addresses,
            limits=self.limits,
            host=self.host,
            graph=graph,
        )

    def limit(
        self,
        expression: Affine,
        lo: int,
        hi: int,
        view: Handle,
        plus: Affine | None = None,
    ) -> None:
        """Record that a call's ``expression``, plus ``plus`` where given, must lie in ``[lo, hi)``.

        For ``view``, which it indexes or bounds.
        """
        self.limits.append(Limit(expression, lo, hi, repr(view), plus))
