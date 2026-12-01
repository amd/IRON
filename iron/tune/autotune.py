# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Choosing each operator's tunables by timing them, written as a profile.

``autotune`` takes the calls a model runs (``Timed``), finds each operator
shape in them, times every setting of its tunables
(``Operator.domains``) the placer takes against the setting it was recorded
at, and returns a ``Profile`` naming the fastest for each shape.
"""

from __future__ import annotations

import contextlib
import dataclasses
import hashlib
import itertools
import json
import logging
import math
import time
import urllib.request
from collections.abc import Callable, Hashable, Mapping, Sequence
from pathlib import Path
from types import FunctionType
from typing import Any

import numpy as np
from aie.iron.device import Device
from aie.utils.compile import NPU_CACHE_HOME

from iron.common.declare import Operator, Profile
from iron.common.declare.operator import coding_tunables
from iron.common.declare.profile import Version
from iron.common.design import OperatorDesign
from iron.common.graph.compiled import apply_profile
from iron.common.graph.record import Recording
from iron.common.image.compose import Packing, fits
from iron.common.image.step import Fusion
from iron.operators.gemm import GEMM

from .failures import Kind, Ledger, device_timeout, first_error
from .measure import (
    CONTEXTS,
    Cache,
    NpuLock,
    Standalone,
    Timing,
    judge,
    measure,
    time_kernels,
    write,
)

logger = logging.getLogger(__name__)

# Standard errors a setting's step must beat the recorded one's by to be taken.
CONFIDENCE = 2.0

# A shape is searched where a search could remove this share of a version
# (``Survey.shares``).
SHAPE_SHARE = 0.02

FIT_CACHE = Path(NPU_CACHE_HOME) / "iron" / "fits"

# The fastest a core's clock may run, over the one the runtime read
# (core_mhz), so a faster power mode's best setting is not skipped.
CLOCK_HEADROOM = 1.25

KERNEL_CHECKS = "https://xilinx.github.io/mlir-aie/kernel-checks/{npu}/latest.json"


def kernel_cycles(dev, log: Callable[[str], None] = print) -> dict[str, int]:
    """Return each kernel's cycles per call as mlir-aie's nightly last timed it.

    On ``dev``'s NPU, by ``ExternalFunction.recipe_key``; empty where they
    cannot be read.
    """
    url = KERNEL_CHECKS.format(npu=dev.name)
    try:
        with urllib.request.urlopen(url, timeout=30) as response:
            latest = json.load(response)
    except (OSError, ValueError) as e:
        log(f"no kernel timings from {url}: {e}")
        return {}
    if latest.get("schema") != 1:
        log(f"no kernel timings from {url}: schema {latest.get('schema')}, not 1")
        return {}
    rows = latest.get("rows", {})
    return {
        key: rows[case]["cycles"]["value"]
        for case, key in latest.get("builds", {}).items()
        if "cycles" in rows.get(case, {})
    }


def least_us(
    op: GEMM, values: Mapping[str, int], cycles, core_mhz: float
) -> float | None:
    """Return a step time ``op`` cannot beat at per-call ``values``.

    Its busiest core's matmul calls at ``cycles`` per call, at ``core_mhz``.
    None where ``cycles`` does not hold its matmul.
    """
    per_call = cycles.get(op.layout().matmul().recipe_key)
    if per_call is None:
        return None
    return op.matmul_calls(values) * per_call / (core_mhz * CLOCK_HEADROOM)


@dataclasses.dataclass(frozen=True)
class Point:
    """A share of a graph's calls, run at one set of its per-call values.

    Attributes:
        weight: The share; a call's points' weights sum to 1.
        values: The graph's per-call values there, by name.
    """

    weight: float
    values: Mapping[str, int]


@dataclasses.dataclass(frozen=True)
class Timed:
    """One call of a recorded graph, as its operators are timed in.

    The graph's per-call values, and what any buffer whose contents a step's time
    follows holds, by graph buffer name. ``points`` are the values its calls run at,
    where they differ from call to call, shortest first: an operator whose work they
    change is timed at each (``op_points``). ``varying`` is, by ``Shape.key`` of a
    resolved operator, the dimensions a host sizes (a model's fitted context), which a
    profile naming the shape leaves out. ``versions`` is every version of the graph (``Recording.version``), a
    tune's calls or not; empty where only the recording's own is known.
    """

    recording: Recording
    values: Mapping[str, int] = dataclasses.field(default_factory=dict)
    contents: Mapping[str, np.ndarray] = dataclasses.field(default_factory=dict)
    points: Sequence[Point] = ()
    varying: Mapping[Hashable, frozenset[str]] = dataclasses.field(default_factory=dict)
    versions: frozenset[Version] = frozenset()

    def op_values(
        self, op: Operator, values: Mapping[str, int] | None = None
    ) -> dict[str, int]:
        """Return the per-call values ``op`` is written in this call, ``values`` (a point's) over the graph's own, by member name.

        A point need only give what it moves from the call's, not every value an op's
        binding might read.
        """
        # A table's address the graph fills in; a word step alone reads none.
        values = {
            **dict.fromkeys(self.recording.addresses, 0),
            **self.values,
            **(values or {}),
        }
        return {
            b.member.name: b.expression.evaluate(values)
            for b in self.recording.bindings
            if b.op is op
        }

    def under(self, profile: Profile, dev) -> tuple[Timed, tuple[Fusion, ...], Packing]:
        """Return this call as ``profile`` builds it on ``dev`` (``apply_profile``), with its fusions and packing.

        The steps a fusion or packing rebuilds are new operators, bound in the built
        recording alone: their values and inputs are read from the returned call.
        """
        recording, fused, packing = apply_profile(self.recording, profile, dev)
        return dataclasses.replace(self, recording=recording), fused, packing

    def shortest(self) -> Timed:
        """Return this call at its shortest point alone, weighing all of it: the one whose values sum least, the first of equals.

        Where an end-to-end check decides: a packing's or a fold's gain is a fixed cost
        per call, which the shortest point shows as well as every point does.
        """
        if not self.points:
            return dataclasses.replace(self, points=[])
        least = min(
            self.points, key=lambda p: sum({**self.values, **p.values}.values())
        )
        return dataclasses.replace(self, points=[Point(1.0, least.values)])

    def timed_points(self) -> list[tuple[float, dict[str, int]]]:
        """Return where the whole call is timed, as ``(weight, values)`` pairs.

        Each point's values over the call's own; with no points, the call's own.
        """
        return [(p.weight, {**self.values, **p.values}) for p in self.points] or [
            (1.0, dict(self.values))
        ]

    def op_points(self, op: Operator) -> list[tuple[float, dict[str, int]]]:
        """Return where ``op`` is timed, as ``(weight, values)`` pairs.

        Points that give ``op``'s bound extents the same values are merged:
        their weights are summed, and the first one's per-call values are
        kept. When every point gives them the same values, as when ``op``
        has no bound extent, that is a single pair; with no points, the
        call's own values.
        """
        out: dict[tuple, tuple[float, dict[str, int]]] = {}
        for point in self.points:
            values = self.op_values(op, point.values)
            label = tuple(values[e] for e in sorted(op.bound_extents))
            weight, first = out.get(label, (0.0, values))
            out[label] = (weight + point.weight, first)
        return list(out.values()) or [(1.0, self.op_values(op))]

    def op_inputs(self, op: Operator) -> dict[str, np.ndarray]:
        """Return what ``op``'s buffers hold in this call, by ``op``'s buffer name."""
        return {
            buf.name: self.contents[ref.root]
            for step in self.recording.steps
            if step.op is op
            for buf, ref in zip(op.buffers, step.refs())
            if ref.nbytes is None and ref.root in self.contents
        }


def settings(
    op: Operator, dev: Device, pinned: frozenset[str] = frozenset()
) -> list[dict[str, Any]]:
    """Return ``op``'s tunables as resolved for ``dev``, then every other combination.

    Every other combination of their ``Operator.domains`` it resolves at
    and whose derived transfers fit their descriptors, each design once.

    Args:
        op: The operator whose tunables are searched.
        dev: The device each combination is resolved for.
        pinned: Tunables another operator of its shape pins, held at the
            value ``op`` resolves them to.
    """
    if pinned - op.pinned:
        resolved = op.resolved(dev)
        op = op.replace(
            pinned=op.pinned | pinned,
            **{name: vars(resolved)[name] for name in pinned - op.pinned},
        )
    resolved = op.resolved(dev)
    domains = resolved._domains(dev)
    default = {name: vars(resolved)[name] for name in domains}
    out = {_identity(resolved, dev): default}
    dropped = 0
    for combo in itertools.product(*domains.values()):
        tunables = dict(zip(domains, combo))
        if tunables == default:
            continue
        try:
            moved = op._with_tunables(**tunables).resolved(dev)
            if not moved.has_sequence_override():
                for buf in moved.buffers:
                    buf.transfers(dev)
        except (ValueError, NotImplementedError) as e:
            # Unresolvable, incompatible, untransferable or not built here.
            logger.debug("%s at %s dropped: %s", type(op).__name__, tunables, e)
            dropped += 1
            continue
        out.setdefault(_identity(moved, dev), tunables)
    if dropped:
        logger.info(
            "%s: %d of %d settings dropped",
            type(op).__name__,
            dropped,
            math.prod(len(d) for d in domains.values()),
        )
    return list(out.values())


def _identity(op: Operator, dev) -> str:
    return OperatorDesign(op.resolved(dev)).identity


def refusal(op: Operator) -> str | None:
    """Return why the placer refuses ``op`` alone on a device, or None if it fits.

    Kept under ``FIT_CACHE``, keyed on its recipe and its build environment
    (the device and the tools), so a placer fix is seen.
    """
    design = OperatorDesign(op.resolved())
    compilable = design.compilable()
    key = compilable.recipe_hash + compilable.artifact_hash
    record = FIT_CACHE / hashlib.sha256(key.encode()).hexdigest()[:24]
    if record.exists():
        verdict = record.read_text()
    else:
        diagnostic = fits({design.identity: design})
        verdict = "fits" if diagnostic is None else f"refused: {diagnostic}"
        write(record, verdict)
    return None if verdict == "fits" else verdict.removeprefix("refused: ")


def line(found: Sequence[dict[str, Any]], through: dict[str, Any], name: str):
    """Return the settings of ``found`` a coordinate descent tries for tunable ``name``.

    From ``through``: at each of its values, the setting that differs from
    ``through`` in the fewest other tunables, the first in ``found`` on a
    tie. Where tunables are coupled, a value is reached by moving the
    others with it.
    """
    at: dict[Hashable, list[dict[str, Any]]] = {}
    for s in found:
        at.setdefault(s[name], []).append(s)
    return [
        min(ss, key=lambda s: sum(s[n] != through[n] for n in s)) for ss in at.values()
    ]


@dataclasses.dataclass(frozen=True)
class Trial:
    """One setting of a shape, timed against the setting it was recorded at.

    Attributes:
        tunables: The setting.
        delta_us: How much longer its steps take, summed over the shape's
            operators and weighted over their points; negative is faster.
        noise_us: The standard error of `delta_us`; None from one round.
        refused: Why it may not replace the recorded setting, or None.
    """

    tunables: dict[str, Any]
    delta_us: float
    noise_us: float | None
    refused: str | None = None

    @property
    def gains(self) -> bool:
        """It may be taken: admitted, and faster beyond the noise."""
        return (
            self.refused is None
            and self.noise_us is not None
            and self.delta_us < -CONFIDENCE * self.noise_us
        )


class Shape:
    """The operators of the calls one profile entry covers.

    One class at one set of dimensions (``Profile.dims``).
    """

    def __init__(self, op: Operator):
        self.cls = type(op)
        given = {n: vars(op)[n] for n in op.declaration.params}
        self.dims = Profile.dims(self.cls, given)
        self.given = op.given
        # Each operator, where it is timed (``Timed.op_points``) and what its
        # inputs hold (``Timed.op_inputs``).
        self.members: list[
            tuple[Operator, list[tuple[float, dict[str, int]]], dict[str, np.ndarray]]
        ] = []
        # Tunables any of its operators' calls give: none of them moves.
        self.pinned: frozenset[str] = frozenset()

    @property
    def key(self) -> Hashable:
        return (self.cls, tuple(self.dims.items()))

    def named(
        self, covering: Sequence[Mapping[str, Any]], derived: bool = False
    ) -> dict[str, Any]:
        """Return the dimensions its entry names.

        Those off their field's default, and every one an entry ``covering`` it names,
        so it outranks them.

        Args:
            covering: The dimensions each entry covering this shape names.
            derived: Name the dimensions its operators derive too; a call
                leaving one to its operator gives it no value an entry
                naming it matches (``Profile.dims``).
        """
        defaults = Profile.dims(self.cls, {})
        names = {n for matched in covering for n in matched}
        params = self.cls.declaration.params
        return {
            k: v
            for k, v in self.dims.items()
            if k in names
            or (k not in defaults or v != defaults[k])
            and (
                derived
                or params[k].derive is None
                and not isinstance(params[k].default, FunctionType)
            )
        }

    def entry(
        self,
        covering: Sequence[Mapping[str, Any]],
        drop: frozenset[str],
        resolved: Sequence[Operator],
    ) -> dict[str, Any]:
        """Return the dimensions a tunable entry for it names.

        ``named``'s less ``drop`` (those a host sizes); where that names another shape
        of ``resolved`` too, the derived ones its calls gave as well, and then ``drop``'s;
        and where those still do, each a call constructs it with at its default too
        (a GEMV's ``num_batches`` of one beside one of two), less ``drop``, then with
        it; each JSON can hold (``_json_safe``).
        """
        plain = self.named(covering)
        every = self.named(covering, derived=True)
        params = self.cls.declaration.params
        # Every dimension a call constructs it with, a default one too.
        constructed = {
            n: v
            for n, v in self.dims.items()
            if n in every
            or n in self.given
            or params[n].derive is None
            and not isinstance(params[n].default, FunctionType)
        }
        for kept in (
            {n: v for n, v in plain.items() if n not in drop},
            {
                n: v
                for n, v in every.items()
                if (n in plain or n in self.given) and n not in drop
            },
            every,
            {n: v for n, v in constructed.items() if n not in drop},
            constructed,
        ):
            if not any(
                isinstance(r, self.cls)
                and Shape(r).key != self.key
                and Profile.matches(kept, Profile.dims(type(r), vars(r)))
                for r in resolved
            ):
                break
        return _json_safe(kept)

    def __str__(self) -> str:
        dims = " ".join(f"{k}={v}" for k, v in self.named(()).items())
        return f"{self.cls.__name__} {dims}".strip()


def shapes(calls: Sequence[Timed], dev) -> list[Shape]:
    """Return the shapes of ``calls``' operators that have a tunable to search.

    In the order the calls first run them, each operator design once.
    """
    found: dict[Hashable, Shape] = {}
    seen: set[str] = set()
    for call in calls:
        for step in call.recording.steps:
            op = step.op
            shape = Shape(op)
            shape = found.setdefault(shape.key, shape)
            # Coding is decided per array before the search (plan.coded_seed).
            shape.pinned |= op.pinned | coding_tunables(type(op))
            identity = _identity(op, dev)
            if identity not in seen:
                seen.add(identity)
                shape.members.append((op, call.op_points(op), call.op_inputs(op)))
    return [s for s in found.values() if s.members[0][0].resolved(dev)._domains(dev)]


def time_shape(
    shape: Shape,
    dev,
    *,
    full_elf: bool,
    timing: Timing = Timing(),
    repeats: int = 9,
    cache: Cache | None = None,
    remeasure: bool = False,
    cycles: Mapping[str, int] | None = None,
    core_mhz: float | None = None,
    log: Callable[[str], None] = print,
    lock: NpuLock | None = None,
    ledger: Ledger | None = None,
    raise_hang: bool = False,
    deadline: float | None = None,
    timed: Sequence[Trial] = (),
) -> list[Trial]:
    """Each setting of ``shape`` timed, the recorded one first.

    Every setting its operators share and the placer takes: tunables couple
    (MHA's pipelines with its query block), so one at a time would stop at a
    local best. A setting whose ``least_us`` at ``cycles`` and ``core_mhz``
    is no faster than the fastest taken so far is not timed. None where its operators
    share no setting (each held to its own pinned ones): it stays as recorded. Each
    dispatch is under ``lock`` where given; a batch that hangs the device is refused,
    and recorded in ``ledger`` where given. With ``raise_hang``, as a search
    times a shape, its timeout is raised once recorded: the device stays hung
    until the process ends. With ``deadline`` (a ``time.perf_counter()``), no
    batch but the first begins past it, so only the settings timed by then
    are returned; ``timed``, what an earlier call returned, is not timed
    again, so each call times settings it had not.
    """
    found = settings(shape.members[0][0], dev, shape.pinned)
    for op, _, _ in shape.members[1:]:
        own = settings(op, dev, shape.pinned)
        found = [s for s in found if s in own]
    if not found:
        named = [
            f"{type(op).__name__}({', '.join(f'{n}={vars(op)[n]}' for n in sorted(op.given))})"
            for op, _, _ in shape.members
        ]
        log(f"    no setting {', '.join(named)} all take; left as recorded")
        return []
    found = [found[0]] + [
        s
        for s in found[1:]
        if all(refusal(op._with_tunables(**s)) is None for op, _, _ in shape.members)
    ]
    if len(found) == 1:
        return [Trial(found[0], 0.0, 0.0)]
    tried: dict[tuple, Trial] = {_frozen(t.tunables): t for t in timed}
    least: dict[tuple, float | None] = {}
    if cycles is not None and core_mhz and issubclass(shape.cls, GEMM):
        kernels = {
            fn.recipe_key: fn
            for s in found[1:]
            for op, _, _ in shape.members
            if isinstance(moved := op._with_tunables(**s).resolved(dev), GEMM)
            for fn in [moved.layout().matmul()]
        }
        cycles = {
            **cycles,
            **time_kernels(
                (fn for key, fn in kernels.items() if key not in cycles),
                cache,
                log,
                lock,
            ),
        }
        least = {_frozen(s): _least(shape, s, cycles, core_mhz, dev) for s in found[1:]}
    recorded_us: float | None = None

    def slower(s: dict[str, Any]) -> bool:
        bound = least.get(_frozen(s))
        if bound is None or recorded_us is None:
            return False
        best = min((t.delta_us for t in tried.values() if t.gains), default=0.0)
        return bound >= recorded_us + best

    def run(batch: list[dict[str, Any]]) -> None:
        nonlocal recorded_us
        todo = [found[0]] + [
            s
            for s in batch
            if s is not found[0] and _frozen(s) not in tried and not slower(s)
        ]
        if skipped := sum(1 for s in batch if slower(s) and _frozen(s) not in tried):
            log(f"    {skipped} slower by their kernel alone, not timed")
        trials, recorded_us = _time(
            shape,
            todo,
            full_elf,
            timing,
            repeats,
            cache,
            remeasure,
            log,
            lock,
            dev,
            ledger,
            raise_hang,
        )
        for s, t in zip(todo, trials):
            tried[_frozen(s)] = t

    if any(b is not None for b in least.values()):
        run([])  # the recorded setting's own time, which a bound is held to
        # Least bound first, two of measure's batches at a time, so each batch
        # holds the rest to the best found so far.
        ordered = sorted(
            (s for s in found[1:] if _frozen(s) not in tried),
            key=lambda s: (least.get(_frozen(s)) is None, least.get(_frozen(s)) or 0.0),
        )
        step = 2 * (CONTEXTS // 2 - 1)
        for begin in range(0, len(ordered), step):
            if begin and deadline is not None and time.perf_counter() > deadline:
                break
            run(ordered[begin : begin + step])
    elif deadline is None:
        run(found)
    else:
        pending = [s for s in found[1:] if _frozen(s) not in tried]
        step = 2 * (CONTEXTS // 2 - 1)
        for begin in range(0, len(pending), step):
            if begin and time.perf_counter() > deadline:
                break
            run(pending[begin : begin + step])
    return [tried[_frozen(s)] for s in found if _frozen(s) in tried]


def _frozen(tunables: Mapping[str, Any]) -> tuple:
    return tuple(tunables.items())


def _least(
    shape: Shape, s: dict[str, Any], cycles, core_mhz: float, dev
) -> float | None:
    """``least_us`` of ``shape`` at setting ``s``, weighted as ``_time`` weighs steps.

    Over ``shape``'s operators; None where any is unknown.
    """
    total = 0.0
    for op, points, _ in shape.members:
        moved = op._with_tunables(**s).resolved(dev)
        assert isinstance(moved, GEMM), "called only where shape.cls is a GEMM"
        for weight, values in points:
            bound = least_us(moved, values, cycles, core_mhz)
            if bound is None:
                return None
            total += weight * bound
    return total


def _time(
    shape: Shape,
    found: list[dict[str, Any]],
    full_elf: bool,
    timing: Timing,
    repeats: int,
    cache: Cache | None,
    remeasure: bool,
    log: Callable[[str], None],
    lock: NpuLock | None,
    dev: Device,
    ledger: Ledger | None,
    raise_hang: bool,
) -> tuple[list[Trial], float]:
    """``found``'s settings timed and judged, and the recorded one's weighted step time.

    Timed and judged at each point of each of ``shape``'s operators, the
    recorded one first; one that does not build is refused, and every one where the
    batch hangs the device, recorded in ``ledger`` where given; with
    ``raise_hang`` the timeout is raised once recorded.
    """
    try:
        return _time_batch(
            shape, found, full_elf, timing, repeats, cache, remeasure, log, lock
        )
    except Exception as e:
        if not device_timeout(e):
            raise
        refused = refused_hang(e, shape, found, dev, ledger, log)
        if raise_hang:
            raise
        return refused, 0.0


def refused_hang(
    e: Exception,
    shape: Shape,
    found: list[dict[str, Any]],
    dev: Device,
    ledger: Ledger | None,
    log: Callable[[str], None],
) -> list[Trial]:
    """Return ``found``'s trials once their batch hung the device (``e``): every setting but the recorded one refused.

    Which one hung is unknown, so none is taken. Logged, and recorded in ``ledger``
    where given.
    """
    log(f"    refused, {Kind.HANG.value}: {first_error(str(e))}")
    if ledger is not None:
        batch = json.dumps(found[1:], default=str)
        ledger.record(
            Kind.HANG, dev.name, str(e), f"autotune {shape}, a batch of {batch}"
        )
    return [
        Trial(s, 0.0, 0.0, None if i == 0 else Kind.HANG.value)
        for i, s in enumerate(found)
    ]


def _time_batch(
    shape: Shape,
    found: list[dict[str, Any]],
    full_elf: bool,
    timing: Timing,
    repeats: int,
    cache: Cache | None,
    remeasure: bool,
    log: Callable[[str], None],
    lock: NpuLock | None,
) -> tuple[list[Trial], float]:
    """``_time`` where the device completes every command."""
    recorded_us = 0.0
    deltas = [0.0] * len(found)
    variances: list[float | None] = [0.0] * len(found)
    refused: list[str | None] = [None] * len(found)
    for op, points, inputs in shape.members:
        ops = [op._with_tunables(**s).resolved() for s in found]
        for weight, values in points:
            ran = measure(
                ops,
                full_elf=full_elf,
                timing=timing,
                repeats=repeats,
                values=values,
                inputs=inputs,
                cache=cache,
                remeasure=remeasure,
                log=log,
                lock=lock,
            )
            default = ran[0]
            recorded_us += weight * default.t_step_us
            for i in range(1, len(found)):
                if i not in ran:
                    refused[i] = refused[i] or "does not build"
                    continue
                delta, noise = ran[i].against_default(default)
                deltas[i] += weight * delta
                variance = variances[i]
                variances[i] = (
                    None
                    if variance is None or noise is None
                    else variance + (weight * noise) ** 2
                )
                if refused[i] is None and ran[i].output != default.output:
                    refused[i] = _judged(ops[0], ops[i], values, inputs, full_elf, lock)
    return [
        Trial(s, d, 0.0 if i == 0 else (None if v is None else math.sqrt(v)), r)
        for i, (s, d, v, r) in enumerate(zip(found, deltas, variances, refused))
    ], recorded_us


def _judged(
    default: Operator,
    op: Operator,
    values: Mapping[str, int],
    inputs: Mapping[str, np.ndarray],
    full_elf: bool,
    lock: NpuLock | None,
) -> str | None:
    """``judge`` on one run of ``op`` at ``values`` on ``inputs``, under ``lock`` where given."""
    run = Standalone(
        f"judge_{_identity(op, op.dev)}",
        [op],
        # Operator is hashable by identity at runtime (object.__hash__); pyright
        # infers __hash__ = None from jit.Operator's dataclass_transform defaults.
        values={op: values},
        inputs={op: inputs},
        full_elf=full_elf,
    )
    with lock or contextlib.nullcontext():
        run.digest()
        verdict = judge(default, op, run.inputs(), run.written(), values)
        del run
    return verdict


def _json_safe(dims: Mapping[str, Any]) -> dict[str, Any]:
    """Return ``dims`` (a ``Shape.named`` result) without values JSON cannot round-trip.

    An access pattern it cannot serialize at all, and a tuple it gives back a list: a
    profile entry still names what it can of a step whose shape is not wholly
    representable.
    """
    out = {}
    for k, v in dims.items():
        try:
            same = json.loads(json.dumps(v)) == v
        except TypeError:
            continue
        if same:
            out[k] = v
    return out


def replacing(
    profile: Profile | None, found: Sequence[Shape]
) -> tuple[dict[Hashable, list[Mapping[str, Any]]], dict[Hashable, dict[str, Any]]]:
    """Return what of ``profile`` covers each of ``found``'s shapes and what it gives.

    By shape key: what covers it (``covering``, for ``Shape.named``) and what it
    already gives (``held``, kept where a new entry for it does not move it, as GEMM's
    ``tile_k`` below ``HIGHEST``), what a shape's own new entry is written from
    (``autotune``, the coded seed's ``coded``).
    """
    covering: dict[Hashable, list[Mapping[str, Any]]] = {s.key: [] for s in found}
    held: dict[Hashable, dict[str, Any]] = {s.key: {} for s in found}
    for cls, matched, tunables, _ in profile or ():
        for s in found:
            if issubclass(s.cls, cls) and Profile.matches(matched, s.dims):
                covering[s.key].append(matched)
                held[s.key].update(tunables)
    return covering, held


def merged(
    profile: Profile | None,
    new: Sequence[tuple[type, Mapping[str, Any], Mapping[str, Any]]],
) -> Profile:
    """Return ``profile``'s entries with ``new``'s (class, dimensions, tunables) added.

    Each replacing one that names exactly its dimensions (equal ranks would be
    ambiguous): an entry a new one only outranks is kept, so a shape it matches that the
    new ones' search did not see (another version's, under ``--versions``) keeps what it
    gave.
    """
    out = Profile()
    for cls, matched, tunables, scope in profile or ():
        if not any(
            cls is c and matched.keys() == d.keys() and Profile.matches(matched, d)
            for c, d, _ in new
        ):
            out.add(cls, scope, **matched, **tunables)
    for cls, dims, tunables in new:
        out.add(cls, **dims, **tunables)
    return out


def autotune(
    calls: Sequence[Timed],
    dev: Device,
    profile: Profile | None = None,
    *,
    full_elf: bool,
    timing: Timing = Timing(),
    repeats: int = 9,
    cache: Cache | None = None,
    remeasure: bool = False,
    cycles: Mapping[str, int] | None = None,
    core_mhz: float | None = None,
    shares: Mapping[Hashable, float] | None = None,
    log: Callable[[str], None] = print,
    lock: NpuLock | None = None,
    ledger: Ledger | None = None,
) -> Profile:
    """Return ``profile`` with an entry for each shape of ``calls`` (``shapes``) naming the fastest setting taken (``time_shape``).

    The recorded one where none gains, named without the dimensions a host sizes
    (``Timed.varying``) wherever that still names only its own shape (``Shape.entry``),
    merged into its other entries (``merged``). With ``shares``, only the shapes a
    search could remove ``SHAPE_SHARE`` of a version from are searched, the costliest
    first.

    Args:
        dev: The device the calls' operators are timed on.
        profile: The profile the calls were recorded under, whose other entries are
            kept.
        timing: How each setting's steps are timed.
        repeats: Steps in each long run a step's time is taken from.
        log: Where progress and the gains found are logged.
        calls: The calls whose graphs were recorded under ``profile``.
        full_elf: How the calls' graphs are packaged.
        cache: Where each time is kept across runs (``Cache.here()``).
        remeasure: Time again what ``cache`` holds.
        cycles: Kernel cycles per call by recipe key (``kernel_cycles``).
        core_mhz: The cores' clock the runtime reads (``core_mhz``), which
            ``cycles`` are timed at; None times every setting.
        shares: Each shape's largest share of a version's time, by
            ``Shape.key`` (``Survey.shares``).
        lock: Held around each measurement; none taken where None.
        ledger: Where a batch that hangs the device is recorded, or None.
    """
    found = shapes(calls, dev)
    if shares is not None:
        weighed = [s for s in found if shares.get(s.key, 0.0) >= SHAPE_SHARE]
        log(
            f"{len(found) - len(weighed)} of {len(found)} shapes could remove "
            f"under {SHAPE_SHARE:.0%} of every version: not searched"
        )
        found = sorted(weighed, key=lambda s: -shares[s.key])
    covering, held = replacing(profile, found)
    new: list[tuple[type, dict[str, Any], dict[str, Any]]] = []
    varying: dict[Hashable, frozenset[str]] = {}
    for call in calls:
        for key, names in call.varying.items():
            varying[key] = varying.get(key, frozenset()) | names
    resolved = [s.op.resolved(dev) for call in calls for s in call.recording.steps]
    for i, shape in enumerate(found):
        log(f"[{i + 1}/{len(found)}] {shape}")
        tried = time_shape(
            shape,
            dev,
            full_elf=full_elf,
            timing=timing,
            repeats=repeats,
            cache=cache,
            remeasure=remeasure,
            cycles=cycles,
            core_mhz=core_mhz,
            log=log,
            lock=lock,
            ledger=ledger,
        )
        if not tried:
            continue
        gains = [t for t in tried if t.gains]
        best = min(gains, key=lambda t: t.delta_us, default=tried[0])
        if gains:
            log(f"    {best.tunables}: {best.delta_us:+.1f} ± {best.noise_us:.1f} us")
        kept = shape.entry(
            covering[shape.key], varying.get(shape.key, frozenset()), resolved
        )
        new.append((shape.cls, kept, {**held[shape.key], **best.tunables}))
    return merged(profile, new)
