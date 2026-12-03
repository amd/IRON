# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Generating and compiling the MLIR module for one declared operator."""

from __future__ import annotations

import dataclasses
import functools
import hashlib
import inspect
import math
import re
from collections.abc import Collection, Hashable, Mapping, Sequence
from typing import Any

import aie.utils as aie_utils
from aie import ir
from aie.dialects.aie import CoreOp, DeviceOp
from aie.iron import (
    CompileTime,
    DeviceConfiguration,
    DispatchTime,
    Flow,
    Lock,
    ObjectFifo,
    PacketFlow,
    Program,
    ScratchpadParameter,
    Worker,
)
from aie.iron.device import Device
from aie.utils.compile.jit.compilabledesign import CompilableDesign

from ..declare import Built, Operator
from ..declare.operand import Operand
from .runtime import MergedRuntime, OperatorRuntime, OtherPhase, SplicedRuntime


class OperatorDesign:
    """One operator's design (``module``, or ``Operator.exported_design``).

    ``CompilableDesign`` compiles and caches it; ``identity`` adds to the
    cache key the fields the operator's repr leaves out.
    """

    # An object address in the key would re-key the cache every process.
    _ADDRESS = re.compile(r"0x[0-9a-f]{6,}")

    def __init__(self, op: Operator, full_elf: bool = True):
        if op.reference_only:
            raise TypeError(f"{type(op).__name__} is reference-only: it has no kernel")
        # Keyed by what it builds: a replaced copy of a resolved operator
        # resolves afresh, and may resolve to other tunables than it holds.
        op = self.op = op.resolved(op.dev)
        self.full_elf = full_elf
        P = inspect.Parameter
        build = op.exported_design()
        if build is None:
            build = self.module
            params = [
                P(
                    v.symbol,
                    P.KEYWORD_ONLY,
                    annotation=DispatchTime[v.dtype],
                )
                for v in op.values
                if not full_elf
            ]
        else:
            params = list(inspect.signature(build).parameters.values())
        self.build = build

        def generator(
            op: CompileTime[Operator],
            identity: CompileTime[str],
            **kwargs,
        ):
            return build(**kwargs)

        keys = [
            P("op", P.KEYWORD_ONLY, annotation=CompileTime[Operator]),
            P("identity", P.KEYWORD_ONLY, annotation=CompileTime[str]),
        ]
        setattr(generator, "__signature__", inspect.Signature([*params, *keys]))
        self.generator = generator

    def module(self, **dispatch):
        """Return the operator's MLIR module on the bound device.

        On an xclbin, which has no parameter scratchpad, ``dispatch`` is each
        per-call value's scalar by symbol.
        """
        array = BuiltArray(self, dispatch=dispatch)
        prog = array.program()
        if array.traced:
            assert (
                array.op.trace is not None
            ), "traced is non-empty only when op.trace is set"
            prog.enable_trace(array.op.trace.trace_size, workers=array.traced)
        return prog.resolve_program()

    @functools.cached_property
    def identity(self) -> str:
        """What the module is built from, sources aside."""
        # Part of every compile-cache key: a new spelling rebuilds every design.
        image = "elf" if self.full_elf else "xclbin"
        text = repr((self.op.design_key(), image))
        if self._ADDRESS.search(text):
            raise ValueError(
                f"{type(self.op).__name__}'s design key {text!r} embeds an object "
                f"address, which would give it a new compile-cache key in every "
                f"process; give the field a stable repr"
            )
        return hashlib.sha256(text.encode()).hexdigest()[:24]

    @property
    def name(self) -> str:
        """The design's device symbol in a full ELF, stable across source edits."""
        return f"{type(self.op).__name__}_{self.identity[:8]}"

    def compilable(self, **options) -> CompilableDesign:
        """Return the ``CompilableDesign`` given ``options``.

        The operator's ``aiecc_flags`` are added to theirs.
        """
        flags = [*options.pop("aiecc_flags", ()), *self.op.aiecc_flags]
        return CompilableDesign(
            self.generator,
            compile_kwargs={"op": self.op, "identity": self.identity},
            aiecc_flags=flags,
            **options,
        )

    def compile(
        self, image: CompilableDesign | None = None, **options
    ) -> CompilableDesign:
        """Compile the design, or find it in the cache.

        ``image``, for an insts_only stream, is the design it runs on: the
        compile fails, naming each resource laid out otherwise than there,
        rather than run against it.
        """
        # The key reads the current device: bound first, keys before and after agree.
        aie_utils.ensure_current_device()
        design = self.compilable(**options)
        design.compile(image=image)
        return design


def _parameters(
    op: Operator,
    full_elf: bool,
    words: Mapping[str, str],
    dispatch: Mapping[str, object],
) -> None:
    """Give each of ``op``'s per-call values its device parameter: its scratchpad word on a full ELF, else its dispatch-time scalar.

    Raises:
        ValueError: A full ELF is asked to carry a ``DispatchTime`` value, or
            an xclbin is given no scalar for a value.
    """
    for value in op.values:
        if full_elf and not value.dispatch:
            value.param = ScratchpadParameter(
                words.get(value.symbol, value.symbol),
                value.dtype,
            )
        elif full_elf:
            raise ValueError(
                f"{type(op).__name__}.{value.name} is a DispatchTime value, "
                f"which a full ELF cannot carry (its stream is fixed at build "
                f"time); compile with full_elf=False"
            )
        elif value.symbol not in dispatch:
            raise ValueError(
                f"{type(op).__name__}.{value.name}: no dispatch parameter "
                f"{value.symbol!r} was handed to the build"
            )
        else:
            value.param = dispatch[value.symbol]


class BuiltArray:
    """One design's array, built on a resolved copy of its operator (``op``).

    Its operands' lanes are bound. Designs of one array (``identities``)
    build it once, each running its own sequence over it (``runtime``).

    Args:
        words: On a full ELF, design symbol -> the scratchpad word it shares
            with others that always hold the same number.
        dispatch: On an xclbin, each per-call value's dispatch-time scalar,
            by device symbol.
        fed: Input name -> the built output, or a fifo, it is fed on-chip
            (``Operand.feed``).
        staged: A fed input whose lanes do not meet its source's is staged
            through memtiles rather than refused.
        held: Fed inputs whose restage is held in L1 (``Operand.feed``).
        later: Fed inputs read a phase after their source writes them, whose
            restage through memtiles holds a call (``Operand.feed``).
        depths: Operand name -> the depth a composition chose for an edge's
            reading end (``Operand.chosen_depth``): a fed input's own end,
            the end an output's lanes bind for their first on-chip reader, or
            an unfed input's fifos (the cascade fills it, or the host a DDR
            edge's).
        leasts: Operand name -> the least depth the analysis derives for an
            edge's reading end where none is chosen (``Operand.least_depth``).
        packeted: Operand names whose host fills, or a held restage's
            pieces, ride packet flows (``Operand.packeted``).
        spread: Operand name -> each lane's shim column and sending channel,
            where its fills over packets are spread apart (``Operand.spread``).
        shared: Operand names whose ends on their cores share a channel
            there with other fifos': a host fill's or drain's, each lane's
            pool a call's objects deep (``Operand.shared_depths``); a
            restage held in L1's, the pieces leaving their source lanes'
            cores (``Operand.shared_pieces``).
        splices: Output names a composition splices a stage into, where
            their build joins their cores' fifos (``Operand.splices``).
        restaged_by: Output name -> the input whose restage held in L1
            reads its cores' fifos instead of a stage (``Operand.restaged_by``).
        joined_drains: Output name -> the lanes each host lane joins in a
            memtile (``Operand.drain_join``).
        joined_fills: Input name -> the lanes each host lane splits into in a
            memtile (``Operand.fill_join``).
        delivers: Output name -> the object type its first on-chip reader
            takes, either a whole number of the other (``Operand.delivers``).
        out_of_order: Output name -> the lanes riding out-of-order packet
            flows into a held restage's join (``Operand.out_of_order_lanes``).
        rearmed: Output names whose out-of-order lanes reach only joins with
            no core of their own, re-armed every call (``Operand.rearmed``).
        drain_depths: Output name -> the depth its lanes' fifos take where
            the host drains them at a dissolved edge's chosen depth
            (``Operand.drain_depth``).
        walked: Output name -> the walk its on-chip readers take of its
            stream into their objects (``Operand.walked``).
        passes: Output name -> the objects each lane moves in a call, which
            a stage spliced into its cores holds whole (``Operand.pass_objects``).
        pooled: Input names whose lanes land in a memtile pool a call deep
            (``Operand.pooled``), each lane's call's objects.

    Raises:
        ValueError: A full ELF is asked to carry a ``DispatchTime`` value, an
            xclbin is given no scalar for a value, a trace would reuse an
            output a full ELF consolidates, or ``Operand.feed`` refuses.
        NotImplementedError: A chosen depth names an output, or an unfed
            input, whose build binds its lanes itself, not through
            ``Operand.fifos``, or ``Operand.feed`` does not build a restage
            held in L1.
    """

    def __init__(
        self,
        design: OperatorDesign,
        words: Mapping[str, str] | None = None,
        dispatch: Mapping[str, object] | None = None,
        fed: Mapping[str, Operand | ObjectFifo] | None = None,
        staged: bool = False,
        held: Collection[str] = (),
        later: Collection[str] = (),
        depths: Mapping[str, int] | None = None,
        leasts: Mapping[str, int] | None = None,
        packeted: Collection[str] = (),
        spread: Mapping[str, Sequence[tuple[int, int]]] | None = None,
        shared: Collection[str] = (),
        splices: Collection[str] = (),
        restaged_by: Mapping[str, Operand] | None = None,
        joined_drains: Mapping[str, int] | None = None,
        joined_fills: Mapping[str, int] | None = None,
        delivers: Mapping[str, Any] | None = None,
        out_of_order: Mapping[str, Collection[int]] | None = None,
        rearmed: Collection[str] = (),
        drain_depths: Mapping[str, int] | None = None,
        walked: Mapping[str, Any] | None = None,
        passes: Mapping[str, int] | None = None,
        pooled: Collection[str] = (),
    ):
        words = words or {}
        dispatch = dispatch or {}
        fed = fed or {}
        self._words, self._dispatch = words, dispatch
        op = design.op.copy()  # a build binds streams
        # Before build(), which may hand a core-read value to a worker.
        _parameters(op, design.full_elf, words, dispatch)
        view = op.layout()
        resident = {
            name: (symbol, counts, columns)
            for name, symbol, counts, columns in op.resident
        }
        # feed() reads host shapes, which the layout view does not carry.
        operands = {b.name: b for b in op.buffers}
        for name, source in fed.items():
            # A restage held in L1 holds its rounds at the edge's chosen depth.
            operands[name].chosen_depth = (depths or {}).get(name)
            operands[name].least_depth = (leasts or {}).get(name)
            operands[name].packeted = name in packeted
            operands[name].shared_pieces = name in shared and name in held
            operands[name].feed(
                source, staged=staged, held=name in held, later=name in later
            )
        for mine, built in zip(op.buffers, view.buffers):
            built.fed_from, built.staged, built.restage = (
                mine.fed_from,
                mine.staged,
                mine.restage,
            )
            built.chosen_depth = (depths or {}).get(mine.name)
            built.least_depth = (leasts or {}).get(mine.name)
            mine.packeted = built.packeted = mine.name in packeted
            if mine.name in pooled:
                moved = mine.moved_per_lane(op.dev)
                per_object = math.prod(mine.obj_shape)
                mine.pooled = built.pooled = [
                    max(-(-moved.get(lane, 0) // per_object), 1)
                    for lane in range(mine.lanes)
                ]
            lanes = (spread or {}).get(mine.name)
            mine.spread = built.spread = None if lanes is None else list(lanes)
            if mine.name in shared and mine.name not in held:
                moved = mine.moved_per_lane(op.dev)
                per_object = math.prod(mine.obj_shape)
                mine.shared_depths = built.shared_depths = [
                    -(-moved.get(lane, 0) // per_object) for lane in range(mine.lanes)
                ]
            built.splices = mine.name in splices
            built.restaged_by = (restaged_by or {}).get(mine.name)
            built.as_host = mine
            mine.drain_join = built.drain_join = (joined_drains or {}).get(mine.name, 1)
            mine.fill_join = built.fill_join = (joined_fills or {}).get(mine.name, 1)
            mine.delivers = built.delivers = (delivers or {}).get(mine.name)
            mine.out_of_order_lanes = built.out_of_order_lanes = frozenset(
                (out_of_order or {}).get(mine.name, ())
            )
            mine.rearmed = built.rearmed = mine.name in rearmed
            built.drain_depth = (drain_depths or {}).get(mine.name)
            mine.walked = built.walked = (walked or {}).get(mine.name)
            mine.pass_objects = built.pass_objects = (passes or {}).get(mine.name)
            mine.resident = built.resident = resident.get(mine.name)
        self.built = view.build()
        for mine, built in zip(op.buffers, view.buffers):
            chosen = built.chosen_depth
            if (
                built.drains
                and chosen is not None
                and (
                    not built.lane_fifos
                    or (
                        any(
                            (f.depth or 0) < chosen
                            for fifos in built.core_fifos
                            for f in fifos
                        )
                        if built.splices and built.join is not None
                        # A delivered stream's depth is its producer's end's.
                        else (
                            any(f.depth != chosen for f in built.lane_fifos)
                            if built.delivers is not None
                            else any(h.depth != chosen for h in built.lane_handles)
                        )
                    )
                )
            ):
                raise NotImplementedError(
                    f"{type(op).__name__}.{mine.name} read at a chosen depth of "
                    f"{built.chosen_depth} is not built yet: its build makes its "
                    f"fifos itself"
                )
            if (
                built.fills
                and built.fed_from is None
                and built.chosen_depth is not None
                and (
                    not built.lane_fifos
                    or any(f.depth != built.chosen_depth for f in built.lane_fifos)
                )
            ):
                raise NotImplementedError(
                    f"{type(op).__name__}.{mine.name} filled at a chosen depth of "
                    f"{built.chosen_depth} is not built yet: its build makes its "
                    f"fifos itself"
                )
        for mine, built in zip(op.buffers, view.buffers):
            mine.lane_handles = built.lane_handles
            mine.lane_fifos = built.lane_fifos
            mine.splices, mine.join = built.splices, built.join
            mine.core_fifos = built.core_fifos
            mine.formed, mine.readers = built.formed, built.readers
        self.design = design
        self.op = op
        self.workers = [w for w in self.built.objects if isinstance(w, Worker)]
        self.traced: list[Worker] = []
        if op.trace is not None:
            if op.trace.reuse_output_buffer:
                raise ValueError(
                    f"{type(op).__name__}: its trace takes a buffer of its own "
                    f"(reuse_output_buffer=False), since a full ELF consolidates "
                    f"its outputs and an xclbin's build is traced the same way"
                )
            self.traced = [w for w in self.workers if w.trace is not None]
            self.traced = self.traced or self.workers[:1]

    def program(self) -> Program:
        """Return this array alone with its operator's own sequence."""
        return Program(
            self.op.array_device(),
            OperatorRuntime(self.op, self.built),
            workers=self.workers,
        )

    @functools.cached_property
    def reads(self) -> frozenset[str]:
        """Return the scratchpad words this design's cores read.

        Beside its ``array_key``, all its array depends on. Read off the design built
        anew and resolved alone, since a core reads a word through the parameter its
        function closes over. An xclbin has no scratchpad: its values are dispatch-time
        scalars, which resolving it alone would bind, leaving none for its own sequence.
        """
        if not self.design.full_elf:
            return frozenset()
        alone = BuiltArray(self.design, self._words, self._dispatch)
        module = alone.program().resolve_program()
        words: set[str] = set()

        # aie.ir re-exports MLIR's compiled bindings with a wildcard import,
        # which pyright's stub does not see through.
        def read(
            op: ir.Operation,
        ) -> ir.WalkResult:
            if op.name == "aiex.read_scratchpad_parameter":
                words.add(ir.FlatSymbolRefAttr(op.attributes["parameter"]).value)
            return ir.WalkResult.ADVANCE

        for device in module.body.operations:
            if isinstance(device, DeviceOp):
                for op in device.body_region.blocks[0].operations:
                    if isinstance(op, CoreOp):
                        op.operation.walk(read)
        return frozenset(words)

    def runtime(self, other: BuiltArray, name: str | None) -> OperatorRuntime:
        """``other``'s runtime sequence over this array, named ``name``.

        Raises:
            ValueError: ``other`` is another array.
        """
        if other is self:
            return OperatorRuntime(self.op, self.built, name=name)
        if other.op.array_key() != self.op.array_key():
            raise ValueError(
                f"{type(other.op).__name__} builds another array than "
                f"{type(self.op).__name__}; its sequence cannot run over this one"
            )
        op = other.op
        for mine, theirs in zip(op.buffers, self.op.buffers):
            mine.lane_handles = theirs.lane_handles
        # A sequence fills only flows it registers, which the configuration
        # keeps once; tile DMAs and shim channels are the owner's to declare.
        # It writes the owner's runtime parameters, and reads what else the
        # owner's build kept.
        reached = (Flow, PacketFlow, Lock)
        return OperatorRuntime(
            op,
            dataclasses.replace(
                self.built,
                objects=[b for b in self.built.objects if isinstance(b, reached)],
            ),
            name=name,
        )


class SplicedArray(BuiltArray):
    """A step whose kernel a composition splices into another's cores, as the array its sequence runs over.

    It builds nothing of its own: its stage runs on the producer's cores,
    and each of its host operands moves along the producer's output's lanes
    (``Operand.along``), the input the producer feeds on-chip, and any other
    on the cascade, core to core.

    Args:
        design: The step's design.
        source: The producer's output, spliced (``Operand.splices``).
        input: The step's input ``source`` feeds.
        hosts: Each host operand's lane ends, by name: the fifos the stage's
            other inputs read, or ``source``'s own, which carry its output;
            an operand it does not name is on the cascade.
        stages: Each core's stage, whose runtime parameters its sequence
            writes.
    """

    def __init__(
        self,
        design: OperatorDesign,
        source: Operand,
        input: str,
        hosts: Mapping[str, list],
        stages: Sequence[BuiltArray],
    ):
        self._words, self._dispatch = {}, {}
        op = design.op.copy()
        for b in op.buffers:
            if b.name == input:
                b.fed_from = source
            elif b.name in hosts:
                b.along = source
                b.lane_handles = list(hosts[b.name])
            else:
                b.cascade = source
        self.built = Built([])
        self.design = design
        self.op = op
        self.workers = []
        self.traced = []
        self.stages = list(stages)

    def runtime(self, other: BuiltArray, name: str | None) -> OperatorRuntime:
        """Its own sequence, named ``name``: each stage's parameters, then its host transfers.

        Raises:
            ValueError: ``other`` is another array.
        """
        if other is not self:
            raise ValueError(
                f"{type(other.op).__name__}'s sequence cannot run over a spliced "
                f"{type(self.op).__name__}'s array"
            )
        return SplicedRuntime(
            self.op,
            self.built,
            [OperatorRuntime(s.op, s.built) for s in self.stages],
            name=name,
        )


class DissolvedArray(BuiltArray):
    """A step that passes through, dissolved into its neighbour's DMA (``Fusion.dissolved``).

    It builds nothing and runs no sequence: each of its operands is
    ``dissolved``, the neighbour's transfer moving the step's other buffer,
    at the per-call offset its own value gives where it has one. On an
    xclbin its values take no parameter: no sequence of its own would bind
    one, and an offset its neighbour reads is refused there
    (``DISSOLVED_PER_CALL_ON_XCLBIN``).

    Args:
        design: The step's design.
        words: On a full ELF, design symbol -> the scratchpad word it shares.
    """

    def __init__(self, design: OperatorDesign, words: Mapping[str, str] | None = None):
        self._words, self._dispatch = words or {}, {}
        op = design.op.copy()
        if design.full_elf:
            _parameters(op, design.full_elf, self._words, self._dispatch)
        for b in op.buffers:
            b.dissolved = True
        self.built = Built([])
        self.design = design
        self.op = op
        self.workers = []
        self.traced = []

    def runtime(self, other: BuiltArray, name: str | None) -> OperatorRuntime:
        """Raise: a dissolved step runs no sequence of its own.

        Raises:
            ValueError: Always; its neighbour's sequence moves its buffer.
        """
        raise ValueError(
            f"a {type(self.op).__name__} dissolved into its neighbour's DMA runs no "
            f"sequence of its own"
        )


def identities(arrays: Mapping[str, BuiltArray]) -> dict[str, Hashable]:
    """Return what each of ``arrays`` is, equal where two are one array.

    Its ``array_key``, and where another shares that, the words its cores
    read (``BuiltArray.reads``).
    """
    keys = [a.op.array_key() for a in arrays.values()]
    return {
        name: key if keys.count(key) == 1 else (key, array.reads)
        for (name, array), key in zip(arrays.items(), keys)
    }


def phase_sequence(phase: int) -> str:
    """Return the sequence a phased fusion runs its ``phase``-th phase in (``configuration``)."""
    return "sequence" if phase == 0 else f"sequence_{phase}"


def configuration(
    name: str,
    arrays: Mapping[str, BuiltArray],
    steps: Sequence[str] = (),
    fuse: bool = False,
    phases: Sequence[Sequence[str]] = (),
    burst: int | None = None,
    transfer_bytes: int | None = None,
    device: Device | None = None,
    tenants: Mapping[str, Mapping[str, BuiltArray]] | None = None,
    chunks: int = 1,
    in_flight: int | None = None,
    hoisted: Mapping[str, Collection[str]] | None = None,
) -> DeviceConfiguration:
    """Build ``arrays`` as one device configuration ``name``.

    One array per identity, on ``device`` (where None, the device they are
    bound to; one array alone, the part of it it takes), and each entry's
    sequence over it, ``sequence`` if it is alone, else named for its key. Given ``steps`` (keys of ``arrays``), one
    ``sequence`` runs theirs in order, back to back (``MergedRuntime.merge``), or,
    ``fuse``, in one task group (``MergedRuntime.fuse``), each step on an array of its
    own; with ``phases`` (``steps`` split, each phase's in step order, a later
    phase's steps possibly before an earlier one's: each reader runs in its
    producer's phase or later), one fused sequence per phase,
    ``sequence`` then ``sequence_<k>``, which a caller runs in turn: no shim end is in
    flight in two of them, so the phases take the shim's channels in turn. Each
    takes every step's host buffers, running its own steps (``OtherPhase``). A key of
    ``arrays`` outside ``steps`` takes its own sequence beside them, named for its key,
    identity-shared with another such key the same way as when no ``steps`` are given.
    ``burst`` is the shim DMA burst length, in bytes, the steps' host
    transfers take, fused or merged, ``transfer_bytes`` the bytes each of
    their shim tasks moves, ``chunks`` the tasks each is cut into, and
    ``in_flight`` the tasks kept in flight a channel; None (1 chunk) leaves
    each operator's own. ``hoisted`` names, by step key, inputs whose fills
    run in the phase before the step's: that phase's sequence issues and
    awaits them, the step's own skips them (``Fusion.hoisted``). Each of
    ``tenants`` (by name, arrays by ``steps``' keys, each its namesake's array)
    runs its own steps' sequences over these arrays, as ``steps`` do, each
    named for it (``<name>_sequence``, ``<name>_sequence_<k>``).

    Raises:
        ValueError: The arrays are built for different devices, traced with
            different trace sizes, ``fuse`` is given no ``steps``, or ``phases``
            do not split ``steps``, each in step order, or are given without
            ``fuse``, a tenant's array is another than its namesake's, or a
            hoisted step has no phase before its own.
    """
    if fuse and not steps:
        raise ValueError("fuse needs steps to fuse")
    if phases and (
        not fuse
        or sorted(k for phase in phases for k in phase) != sorted(steps)
        or any(list(phase) != [k for k in steps if k in phase] for phase in phases)
    ):
        raise ValueError(
            f"phases {phases} do not split the fused steps {steps}, each phase's "
            f"in step order"
        )
    independent = [key for key in arrays if key not in steps]
    # Fused steps issue at once, so each keeps its own array: on one, a later
    # step's preamble would rewrite words an earlier step's core has not read yet.
    # A key outside them shares identity with another such key, as if alone.
    of = (
        {key: id(arrays[key]) for key in steps}
        | identities({key: arrays[key] for key in independent})
        if fuse
        else identities(arrays)
    )
    owners: dict[Hashable, BuiltArray] = {}
    for key, array in arrays.items():
        owners.setdefault(of[key], array)
    # A spliced step builds nothing: it runs on its producer's cores.
    built = [a for a in owners.values() if not isinstance(a, SplicedArray)]
    # An array alone takes its own part of the device (npu1's GEMM, on as few
    # columns as it spans); arrays loaded together take the device they are
    # bound to, a part of it holding only the one.
    kinds = {type(a.op.dev).__name__ for a in built}
    if len(kinds) != 1:
        raise ValueError(f"{list(arrays)} are built for different devices {kinds}")
    if device is None:
        device = built[0].op.array_device() if len(built) == 1 else built[0].op.dev
    traced = [owner for owner in owners.values() if owner.traced]
    sizes = set()
    for owner in traced:
        assert (
            owner.op.trace is not None
        ), "traced is non-empty only when op.trace is set"
        sizes.add(owner.op.trace.trace_size)
    if len(sizes) > 1:
        raise ValueError(
            f"{name}: its traced arrays ask for trace sizes {sorted(sizes)}; one "
            f"configuration has one trace buffer, so give them one size"
        )
    merge = (
        functools.partial(
            MergedRuntime.fuse,
            await_fills=bool(phases),
            burst_length=0 if burst is None else burst,
            transfer_bytes=0 if transfer_bytes is None else transfer_bytes,
            transfer_chunks=chunks,
            transfers_in_flight=in_flight or 0,
        )
        if fuse
        else MergedRuntime.merge
    )
    # A phase's sequence takes the other phases' steps' buffers too: the phases
    # take one argument list, as an xclbin's entries do.
    hoisted = hoisted or {}
    phase_of = {k: p for p, phase in enumerate(phases) for k in phase}
    early = [k for k in hoisted if phase_of.get(k, 0) == 0]
    if early:
        raise ValueError(
            f"{name}: step {early[0]} hoists fills, but no phase runs before its own"
        )
    runtimes: list[OperatorRuntime | MergedRuntime] = []
    hosted: list[OperatorRuntime | MergedRuntime] = []
    for tenant, own in [(None, arrays), *(tenants or {}).items()]:
        for p, phase in enumerate(phases or ((steps,) if steps else ())):
            members: list[OperatorRuntime | OtherPhase] = []
            for k in steps:
                if k in phase or (k in hoisted and phase_of[k] == p + 1):
                    runtime = owners[of[k]].runtime(own[k], None)
                    if k in phase:
                        runtime.skipped = frozenset(hoisted.get(k, ()))
                    else:
                        runtime.only = frozenset(hoisted[k])
                    members.append(runtime)
                else:
                    members.append(OtherPhase(own[k].op))
            if not fuse:
                # A merge runs its members' own sequences back to back.
                for runtime in members:
                    if not isinstance(runtime, OperatorRuntime):
                        continue
                    if burst is not None:
                        runtime.burst_length = burst
                    if transfer_bytes is not None:
                        runtime.transfer_bytes = transfer_bytes
                    if chunks != 1:
                        runtime.transfer_chunks = chunks
                    if in_flight is not None:
                        runtime.transfers_in_flight = in_flight
            if tenant is None:
                runtimes.append(merge(members, phase_sequence(p)))
            else:
                hosted.append(merge(members, f"{tenant}_{phase_sequence(p)}"))
    runtimes += [
        owners[of[key]].runtime(
            arrays[key], "sequence" if not steps and len(arrays) == 1 else key
        )
        for key in independent
    ]
    runtimes += hosted
    configured = DeviceConfiguration(
        name,
        device,
        workers=[w for owner in owners.values() for w in owner.workers],
        runtimes=runtimes,
    )
    if traced:
        configured.enable_trace(
            sizes.pop(),
            workers=[w for owner in traced for w in owner.traced],
        )
    return configured
