# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""The image an operator sequence builds: one full ELF, or a chain of xclbins.

Both compile through mlir-aie's ``CompilableDesign``, which owns the cache:
it keys on what the text is a function of, locks across processes and
validates the kernels' depfiles, and the image lands in its entry.
"""

import functools
import hashlib
import inspect
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path

import aie.utils as aie_utils
from aie import ir
from aie.iron import CompileTime, DispatchTime, Program
from aie.utils.compile.jit.compilabledesign import CompilableDesign
from aie.utils.npukernel import NPUKernel

from ..declare import Operator
from ..declare.composition import Switch
from ..design import OperatorDesign
from .artifacts import Design
from .callable import FullELFCallable, PerStepCallable
from .compose import (
    ANNEALED,
    DISSOLVED_PER_CALL_ON_XCLBIN,
    Composition,
    Packing,
    fused_configuration,
    phases,
    placer_and_transport,
    run_placement,
)
from .packaging import require_device
from .step import Fusion


class FullELF:
    """The full ELF: every design composed into one module (NPU2 only).

    Args:
        reconfigure: Configure the array at every call, even for one design.
        commands: The steps that each start a command after the first.
        shared_words: Design symbol -> the scratchpad word it shares.
        packing: Designs configured as one device, whose steps run without
            reconfiguring between them.
        teardown: Undo each configuration once its steps are done, in place
            of resetting the array before the next (aiecc's
            ``--reconfig-teardown``); only where loads are expanded or
            streamed as control packets.
        switch: How each configuration is entered (``Plan.switch``).
    """

    # --get-scratchpad-parameters emits the parameter table the host writes
    # through. Without it the ELF is not the same program.
    FLAGS = ("--get-scratchpad-parameters",)
    # Only when tracing: the trace parser reads the lowered module for the
    # buffer layout and each design's traced tiles and events.
    TRACE_FLAG = "--get-input-with-addresses"

    def __init__(
        self,
        reconfigure: bool = False,
        commands: Sequence[int] = (),
        shared_words: Mapping[str, str] | None = None,
        packing: Packing = Packing(),
        teardown: bool = False,
        switch: Switch | None = None,
    ):
        self.reconfigure = reconfigure
        self.switch = switch
        self.commands = tuple(commands)
        self.shared_words = dict(shared_words or {})
        self.packing = packing
        self.teardown = teardown
        self.composition: Composition | None = None
        self.design: CompilableDesign | None = None

    @staticmethod
    def in_arena(scratch: list[str], residents: Mapping[str, object]) -> list[str]:
        """Return the scratch buffers an arena holds: all of them, one argument."""
        return scratch

    def link(self, seq) -> Path:
        """Build the ELF once and return its path.

        Keyed on ``Composition.identity``, a cache hit composes nothing.
        """
        design = self.design
        if design is None:
            dev = require_device()
            if not dev.can_dispatch_full_elf:
                raise RuntimeError(
                    f"{dev.name} ({dev.arch}) does not dispatch a full ELF"
                )
            composition = self.composition = Composition(seq)
            flags = [
                *self.FLAGS,
                *([self.TRACE_FLAG] if seq.traced else []),
            ]

            # The cache follows the modules a generator reaches, not the state
            # of what it closes over, so the identity is one. (aie.ir re-exports
            # MLIR's compiled bindings with a wildcard import, which pyright's
            # stub does not see through.)
            def generator(
                key: CompileTime[str],
            ) -> ir.Module:
                return ir.Module.parse(composition.text())

            design = CompilableDesign(
                generator,
                compile_kwargs={"key": composition.identity},
                full_elf=True,
                aiecc_flags=list(
                    dict.fromkeys(
                        [
                            *flags,
                            *(
                                f
                                for op in seq.unique_operators()
                                for f in op.aiecc_flags
                            ),
                        ]
                    )
                ),
            )
            design.compile()
            self.design = design
        entry = design.get_cache_entry()
        assert entry is not None and entry.elf is not None, "compile() built it"
        return Path(entry.elf)

    def record(self, designs: list[Operator], sharing: list[tuple[str, ...]]):
        """Return the designs' records, the ELF's cache entry, and no one stream."""
        assert self.design is not None, "link() built the image"
        records = tuple(
            Design(name=f"op{i}_{type(op).__name__}", operators=sharing[i])
            for i, op in enumerate(designs)
        )
        return records, self.design.get_cache_entry(), None

    def callable(self, seq, arena) -> FullELFCallable:
        return FullELFCallable(seq, arena=arena)


@dataclass(frozen=True)
class Link:
    """Where one design of an xclbin chain runs.

    Its own ``design``'s stream on ``configuration``'s xclbin (None on a
    shipped image), as ``kernel``; a phased fusion's later phases as
    ``phases``, each run once the one before it is done.
    """

    design: CompilableDesign
    configuration: CompilableDesign | None
    name: str
    kernel: NPUKernel
    # A fused design's dispatch parameter -> the per-call symbol the host
    # writes it under; any other parameter is its symbol.
    symbols: Mapping[str, str] = field(default_factory=dict)
    phases: tuple[NPUKernel, ...] = ()


class FusedDesign:
    """A fusion's steps as one design (``fused_configuration``).

    Each member's array, fed where an edge feeds it on-chip, and one sequence, compiled
    as one xclbin, dispatched once with every member's per-call values as dispatch-time
    scalars, each member's its own (``symbols``) where two members of one design share a
    symbol. A phased fusion's sequences, a phase each, are the xclbin's entries, each
    its own instruction stream (or, with per-call values, its own dispatch library),
    dispatched in turn (``Link.phases``).

    Raises:
        ValueError: A member ships its xclbin or is exported by another tool.
    """

    def __init__(self, fusion: Fusion, ops: Sequence[Operator]):
        # A member that runs another configuration's xclbin alone builds its
        # own array here, as a full ELF builds it.
        foreign = [
            op
            for op in ops
            if op.external is not None or op.exported_design() is not None
        ]
        if foreign:
            raise ValueError(
                f"{fusion.kind.value} fusion: "
                f"{[type(op).__name__ for op in foreign]} ships its xclbin or is "
                f"exported by another tool, which a fusion cannot build into one"
            )
        members = dict(zip(fusion.steps, ops, strict=True))
        for e, j in fusion.read_through(ops).items():
            neighbour, name = (
                (e.producer, e.output) if j == e.consumer else (e.consumer, e.input)
            )
            (moved,) = [b for b in members[neighbour].buffers if b.name == name]
            through = members[j].moved_through(moved)
            if through is not None and through[1] is not None:
                raise NotImplementedError(f"{e}: {DISSOLVED_PER_CALL_ON_XCLBIN}")
        self.fusion = fusion
        self.designs = [OperatorDesign(op, full_elf=False) for op in ops]
        # A dispatch parameter is bound by one runtime, so each member takes its
        # own, named by its place in the fusion, written from the shared symbol.
        # A dissolved member runs no sequence to bind one: it takes none.
        dissolved = set(fusion.dissolved(ops).values())
        self.symbols: dict[str, str] = {}
        dtypes: dict[str, object] = {}
        for pos, (step, design) in enumerate(zip(fusion.steps, self.designs)):
            if step in dissolved:
                continue
            for v in design.op.values:
                self.symbols[f"{v.symbol}_{pos}"] = v.symbol
                dtypes[f"{v.symbol}_{pos}"] = v.dtype
        P = inspect.Parameter
        params = [
            P(name, P.KEYWORD_ONLY, annotation=DispatchTime[dtype])
            for name, dtype in dtypes.items()
        ]
        keys = [
            P("ops", P.KEYWORD_ONLY, annotation=CompileTime[tuple]),
            P("identity", P.KEYWORD_ONLY, annotation=CompileTime[str]),
        ]

        def generator(ops: CompileTime[tuple], identity: CompileTime[str], **kwargs):
            return self.module(**kwargs)

        setattr(generator, "__signature__", inspect.Signature([*params, *keys]))
        self.generator = generator

    def module(self, **dispatch):
        """Return the fused module.

        Each member's array, in fusion order, wired by its edges, as one device
        configuration and sequence (``fused_configuration``).

        """
        # Placed as fit and ``packing.merges`` place it, by its arrays and shim
        # ends: an xclbin's dispatch parameters do not compose there.
        placer, fusion, _ = placer_and_transport(
            self.fusion, [OperatorDesign(d.op) for d in self.designs]
        )
        configured, _ = fused_configuration(
            self.name,
            fusion,
            self.designs,
            dispatch=[
                {
                    v.symbol: dispatch[f"{v.symbol}_{pos}"]
                    for v in design.op.values
                    if f"{v.symbol}_{pos}" in self.symbols
                }
                for pos, design in enumerate(self.designs)
            ],
        )
        # A phase each, which the host dispatches in turn.
        module = Program.compose(
            [configured], entry=list(configured.runtimes)
        ).resolve_program()
        # aiecc places with its default placer, which keeps a placed tile.
        if placer == ANNEALED:
            outcome, left = run_placement(
                str(module), f"builtin.module(aie-place-tiles{{placer={ANNEALED}}})"
            )
            if outcome != "fits":
                raise RuntimeError(
                    f"{self.name}: the annealing placer, which placed it before, "
                    f"does not now ({outcome}): {left}"
                )
            module = ir.Module.parse(left, module.context)
        return module

    @functools.cached_property
    def identity(self) -> str:
        """The digest this design's compile is keyed on, beside its members' operators.

        Its kind, each member's own identity, its edges' ends and depths, its
        kept outputs, and that it builds an xclbin: distinct from any
        standalone design's.
        """
        text = repr(
            (
                self.fusion.kind.value,
                tuple(d.identity for d in self.designs),
                tuple(
                    (e.producer, e.output, e.consumer, e.input, e.depth)
                    for e in self.fusion.edges
                ),
                self.fusion.kept,
                "xclbin",
            )
        )
        return hashlib.sha256(text.encode()).hexdigest()[:24]

    @property
    def name(self) -> str:
        """The fusion's device symbol, content-named like a full ELF's (``Fusion.name``), so a recurring fusion hits the cache."""
        return self.fusion.name([d.name for d in self.designs])

    def compilable(self, **options) -> CompilableDesign:
        flags = [
            *options.pop("aiecc_flags", ()),
            *dict.fromkeys(f for d in self.designs for f in d.op.aiecc_flags),
        ]
        return CompilableDesign(
            self.generator,
            compile_kwargs={
                "ops": tuple(d.op for d in self.designs),
                "identity": self.identity,
            },
            aiecc_flags=flags,
            **options,
        )


class PerStep:
    """An xclbin and stream per design, each linked onto the previous (``CompilableDesign.chain``).

    ``image`` the last link; a design on another operator's ``configuration``, or a
    shipped image, runs that xclbin unlinked. A fusion's steps link as one
    ``FusedDesign``, dispatched together.
    """

    def __init__(self, check: bool = False):
        self.check = check
        self.image: Path | None = None
        # By operator identity, for record(): a unique design's own Link, the
        # fused one only where every use of it is fused.
        self.links: dict[int, Link] = {}
        # By step index, for PerStepCallable: the same operator identity can
        # be a fusion's member at one step and its own design at another, so
        # dispatch keys on the step, not the operator.
        self.step_links: dict[int, Link] = {}

    @staticmethod
    def in_arena(scratch: list[str], residents: Mapping[str, object]) -> list[str]:
        """Return the scratch buffers the arena holds: only the residents.

        The rest live in this image's own pool (``PerStepCallable``).
        """
        return [r for r in scratch if r in residents]

    def link(self, seq) -> Path:
        """Build the chain once and return the last link.

        Or the last design's own image where none is linked; a fusion's steps take their
        place in the chain as one ``FusedDesign``.
        """
        if self.image is not None:
            return self.image
        # One kernel instance per design, not per operator: operators
        # reporting one design_key generate one module, so they link one
        # xclbin and run one instruction stream. seq.unique_designs() does
        # not know about fusions, so a fused member's design may also be
        # shared with a plain (unfused) use elsewhere; plain_idx tracks
        # which unique designs have one.
        designs, design_of = seq.unique_designs()
        configs = [
            op.xclbin_operator() if op.external is None else None for op in designs
        ]
        dispatches = list(Fusion.dispatches(seq.fusions, len(seq.steps)))
        chain_items: list[Operator | Fusion] = []
        plain_idx: dict[int, int] = {}
        for i, fusion in dispatches:
            if fusion is not None:
                chain_items.append(fusion)
                continue
            idx = design_of[id(seq.steps[i].op)]
            if configs[idx] is not designs[idx] or idx in plain_idx:
                continue
            plain_idx[idx] = len(chain_items)
            chain_items.append(designs[idx])
        # The key reads the current device: bound first, keys before and after agree.
        device = aie_utils.ensure_current_device()
        assert device is not None, "an image links for a bound device"
        fused_designs: dict[int, FusedDesign] = {}

        def compilable(item: Operator | Fusion) -> CompilableDesign:
            if isinstance(item, Fusion):
                design = fused_designs[id(item)] = FusedDesign(
                    item, [seq.steps[j].op for j in item.steps]
                )
                return design.compilable()
            return OperatorDesign(item, full_elf=False).compilable()

        built = CompilableDesign.chain(
            [compilable(item) for item in chain_items], seq.name
        )
        # One design alone is the xclbin the operator compiled alone builds.
        named = len(built) > 1

        def kernel(xclbin, design, name="MLIR_AIE") -> NPUKernel:
            entry = design.get_cache_entry()
            assert entry is not None, "link() compiled it"
            return NPUKernel(
                xclbin,
                entry.insts,
                kernel_name=name,
                dispatch_params=design.dispatch_params,
                dispatch_lib_path=design.get_dispatch_lib_path(),
            )

        def linked(design, image, label, name) -> Link:
            return Link(
                design, design, label if named else name, kernel(image, design, label)
            )

        chained = dict(zip(map(id, chain_items), built))
        links: dict[int, Link] = {}
        for i, (op, config) in enumerate(zip(designs, configs)):
            if config is None:
                own = OperatorDesign(op, full_elf=False).compile(insts_only=True)
                own_entry = own.get_cache_entry()
                assert own_entry is not None, "compile() built it"
                shipped = op.external.with_instructions(own_entry.insts)
                links[i] = Link(own, None, op.name, shipped)
            elif config is op:
                if i not in plain_idx:
                    continue  # every use of this design is a fusion member
                links[i] = linked(*chained[id(op)], op.name)
            else:
                image = OperatorDesign(config, full_elf=False).compile()
                # On an xclbin a per-call value is a dispatch-time scalar: the
                # stream is generated per call, by a library only a full build has.
                own = OperatorDesign(op, full_elf=False).compile(
                    image=None if op.values else image, insts_only=not op.values
                )
                image_entry = image.get_cache_entry()
                assert image_entry is not None, "compile() built it"
                xclbin = image_entry.xclbin
                links[i] = Link(own, image, config.name, kernel(xclbin, own))
        for op in seq.unique_operators():
            i = design_of[id(op)]
            if i in links:
                self.links[id(op)] = links[i]
        for i, fusion in dispatches:
            if fusion is None:
                idx = design_of[id(seq.steps[i].op)]
                if idx in links:
                    self.step_links[i] = links[idx]
                continue
            design = fused_designs[id(fusion)]
            compiled, image, label = chained[id(fusion)]
            dispatched = bool(compiled.dispatch_params)
            if fusion.phased:
                # The later phases come from the build's manifest, which reads
                # as no entries where it is missing or unreadable, as for one.
                ops = {j: d.op for j, d in zip(fusion.steps, design.designs)}
                count = len(set(phases(fusion, ops).values()))
                if len(compiled.entries) != (count if count > 1 else 0):
                    raise RuntimeError(
                        f"{design.name}: a phased fusion of {count} phases, but its "
                        f"build records {len(compiled.entries)} entries "
                        f"{list(compiled.entries)}; its later phases would not run"
                    )
            base = replace(
                linked(compiled, image, label, design.name),
                symbols=design.symbols,
                # Its later phases, the entries the build recorded past the first:
                # a stream each, or a dispatch library generating it per call.
                phases=tuple(
                    NPUKernel(
                        image,
                        None if dispatched else compiled.entry_insts_path(phase),
                        kernel_name=label,
                        dispatch_params=compiled.dispatch_params,
                        dispatch_lib_path=(
                            compiled.entry_dispatch_lib_path(phase)
                            if dispatched
                            else None
                        ),
                    )
                    for phase in (compiled.entries[1:] if fusion.phased else ())
                ),
            )
            self.step_links[i] = base
            for j in fusion.steps:
                # A member with a plain use too keeps that link; one only
                # fused reports the fused xclbin under its own name.
                self.links.setdefault(
                    id(seq.steps[j].op), replace(base, name=seq.steps[j].op.name)
                )
        last = (
            built[-1][1] if built else list(self.links.values())[-1].kernel.xclbin_path
        )
        assert last is not None, "every link's kernel has an xclbin by now"
        self.image = Path(last)
        return self.image

    def record(self, designs: list[Operator], sharing: list[tuple[str, ...]]):
        """Return the designs' records and the first design's cache entry.

        Also its stream where it is the only one.
        """
        links = [self.links[id(op)] for op in designs]
        records = []
        for i, link in enumerate(links):
            owner = link.design if link.configuration is None else link.configuration
            owner_entry = owner.get_cache_entry()
            design_entry = link.design.get_cache_entry()
            assert owner_entry is not None, "link() compiled it"
            assert design_entry is not None, "link() compiled it"
            xclbin_path = link.kernel.xclbin_path
            assert xclbin_path is not None, "every link's kernel has an xclbin by now"
            records.append(
                Design(
                    name=link.name,
                    operators=sharing[i],
                    entry=owner_entry,
                    image=Path(xclbin_path),
                    insts=design_entry.insts,
                )
            )
        entry = links[0].design.get_cache_entry()
        assert entry is not None, "link() compiled it"
        return tuple(records), entry, entry.insts if len(links) == 1 else None

    def callable(self, seq, arena) -> PerStepCallable:
        return PerStepCallable(seq, check=self.check, arena=arena)
