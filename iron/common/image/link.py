# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""The image an operator sequence builds: one full ELF, or a chain of xclbins.

Both compile through mlir-aie's ``CompilableDesign``, which owns the cache:
it keys on what the text is a function of, locks across processes and
validates the kernels' depfiles, and the image lands in its entry.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import aie.utils as aie_utils
from aie import ir
from aie.iron import CompileTime
from aie.utils.compile.jit.compilabledesign import CompilableDesign
from aie.utils.npukernel import NPUKernel

from ..declare import Operator
from ..design import OperatorDesign
from .artifacts import Design
from .callable import FullELFCallable, PerStepCallable
from .compose import Composition
from .order import array_key
from .packaging import require_device


class FullELF:
    """The full ELF: every design composed into one module (NPU2 only).

    Args:
        reconfigure: Configure the array at every call, even for one design.
        commands: The steps that each start a command after the first.
        shared_words: Design symbol -> the scratchpad word it shares.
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
    ):
        self.reconfigure = reconfigure
        self.commands = tuple(commands)
        self.shared_words = dict(shared_words or {})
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
                *(
                    [
                        "--load-pdi-to-ctrl-pkt",
                        "--reconfig-teardown=true",
                        "--ctrlpkt-optimize=true",
                        "--ctrlpkt-multicast-span=0",
                    ]
                    if composition.control_packets
                    else []
                ),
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
    shipped image), as ``kernel``.
    """

    design: CompilableDesign
    configuration: CompilableDesign | None
    name: str
    kernel: NPUKernel


class PerStep:
    """An xclbin and stream per design, each linked onto the previous.

    Via ``CompilableDesign.chain``, ``image`` the last link; a design on
    another operator's ``configuration``, or a shipped image, runs that
    xclbin unlinked.
    """

    def __init__(self, check: bool = False):
        self.check = check
        self.image: Path | None = None
        self.links: dict[int, Link] = {}

    @staticmethod
    def in_arena(scratch: list[str], residents: Mapping[str, object]) -> list[str]:
        """Return the scratch buffers the arena holds: only the residents.

        The rest live in this image's own pool (``PerStepCallable``).
        """
        return [r for r in scratch if r in residents]

    def link(self, seq) -> Path:
        """Build the chain once and return the last link.

        Or the last design's own image where none is linked.
        """
        if self.image is not None:
            return self.image
        # One kernel instance per design, not per operator: operators
        # reporting one design_key generate one module, so they link one
        # xclbin and run one instruction stream.
        designs, design_of = seq.unique_designs()
        configs = [
            op.xclbin_operator() if op.external is None else None for op in designs
        ]
        # Designs over one array differ in their streams only: the first links
        # its xclbin, the rest run their own stream on that kernel.
        arrays: dict[object, Operator] = {}
        shares: dict[int, Operator] = {}
        for op, config in zip(designs, configs):
            key = array_key(op) if config is op else None
            if key is not None:
                owner = arrays.setdefault(key, op)
                if owner is not op:
                    shares[id(op)] = owner
        chained = [
            op
            for op, config in zip(designs, configs)
            if config is op and id(op) not in shares
        ]
        # The key reads the current device: bound first, keys before and after agree.
        aie_utils.ensure_current_device()
        built = CompilableDesign.chain(
            [OperatorDesign(op, full_elf=False).compilable() for op in chained],
            seq.name,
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

        ops = dict(zip(map(id, chained), built))
        links: dict[int, Link] = {}
        for i, (op, config) in enumerate(zip(designs, configs)):
            if config is None:
                own = OperatorDesign(op, full_elf=False).compile(insts_only=True)
                own_entry = own.get_cache_entry()
                assert own_entry is not None, "compile() built it"
                shipped = op.external.with_instructions(own_entry.insts)
                links[i] = Link(own, None, op.name, shipped)
            elif id(op) in shares:
                shared, image, label = ops[id(shares[id(op)])]
                # A full build: a stream generated per call needs its library.
                own = OperatorDesign(op, full_elf=False).compile(
                    insts_only=not op.values
                )
                name = label if named else "MLIR_AIE"
                links[i] = Link(own, shared, name, kernel(image, own, name))
            elif config is op:
                links[i] = linked(*ops[id(op)], op.name)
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
            self.links[id(op)] = links[design_of[id(op)]]
        last = built[-1][1] if built else list(links.values())[-1].kernel.xclbin_path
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
