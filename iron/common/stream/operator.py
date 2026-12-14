# SPDX-FileCopyrightText: Copyright (C) 2026 KU Leuven (MICAS). All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""``StreamOperator``: one fused group of a workload stream-dse solves, as an operator."""

from __future__ import annotations

from importlib.util import find_spec
from typing import TYPE_CHECKING, Any, Callable, Sequence

import aie.utils as aie_utils
from aie import ir
from aie.utils.compile.jit.operator import Unresolvable
from aie.utils.compile.utils import resolve_target_arch

from ..declare import Operator

if TYPE_CHECKING:
    from aie.iron.device import Device

    from ..testing import Case
    from .mapping import StreamMapping
    from .runner import Solution
    from .workload import StreamWorkload

# The modules the optional stack is imported as, and what installs each:
# stream-setup-aie adds the AIE dialects stream-dse's kernels import.
REQUIREMENTS = {
    "stream": "requirements_stream.txt",
    "torch": "requirements_stream.txt",
    "onnxscript": "requirements_stream.txt",
    "xdsl_aie": "stream-setup-aie",
    "snaxc": "stream-setup-aie",
}
# Solutions this process has read, by their solve's digest.
_solutions: dict[str, Solution] = {}


def missing() -> list[str]:
    """Return the modules of the optional stack that are not installed."""
    return [name for name in REQUIREMENTS if find_spec(name) is None]


def installed(*cases: Case) -> Callable[[type, Device], tuple[Case, ...]]:
    """Return ``cases`` as a test's where the optional stack is installed, else none.

    The suite of a host without the stack then has no case of the operator,
    as it has no kernel of it to build.
    """
    return lambda cls, dev: () if missing() else cases


class StreamOperator(Operator):
    """One fused group of the design stream-dse generates for a workload.

    A subclass declares its parameters and operands as any operator does,
    its operands in the order of the group's runtime sequence
    (``StreamWorkload.group_arguments``: its inputs then its outputs, as its
    layers use them). It gives the workload (``workload``), the mappings
    stream-dse chooses between (``candidates``) and which group it is
    (``layers``). Every operator of one workload and candidate list shares
    one solve, cached on disk (``runner.solve``), and builds its group's
    design (``exported_design``): stream-dse's MLIR, with the kernels it
    calls.
    """

    def workload(self) -> StreamWorkload:
        """Return the exported workload this operator's group is a part of."""
        raise NotImplementedError(
            f"{type(self).__name__}.workload() is not implemented"
        )

    def candidates(self) -> Sequence[StreamMapping]:
        """Return the mappings stream-dse chooses between."""
        raise NotImplementedError(
            f"{type(self).__name__}.candidates() is not implemented"
        )

    def layers(self) -> tuple[str, ...]:
        """Return the workload layers of this operator's fused group."""
        raise NotImplementedError(f"{type(self).__name__}.layers() is not implemented")

    def library(self):
        """Return the ``KernelLibrary`` the solve prices and binds kernels by."""
        from .kernel_library import load_library

        return load_library(resolve_target_arch(self.dev))

    def solve_key(self) -> tuple[str, Any]:
        """Return what names the solve, and what beside its candidates it is a function of.

        Operators whose keys are equal are groups of one design: a subclass
        leaves out the parameters that only pick its group.
        """
        cls, own = super().design_key()
        return cls.__name__, own

    def resolve(self, dev):
        """Refuse a host without the optional stack, or a device stream-dse does not describe."""
        from .hardware import accelerator

        absent = missing()
        if absent:
            installers = dict.fromkeys(REQUIREMENTS[name] for name in absent)
            raise Unresolvable(
                f"{type(self).__name__}: {', '.join(absent)} not installed "
                f"({', '.join(installers)})"
            )
        accelerator(dev)
        return self.replace()

    def _solve_digest(self) -> str:
        from .runner import solve_digest

        if self.dev is None:
            raise Unresolvable(
                f"{type(self).__name__}: stream-dse solves for a device; none is bound"
            )
        _, key = self.solve_key()
        return solve_digest(
            key, self.workload(), self.candidates(), self.dev, self.library()
        )

    def solution(self) -> Solution:
        """Return stream-dse's design of the workload, solving it on the first call."""
        from .runner import solve

        digest = self._solve_digest()
        held = _solutions.get(digest)
        if held is None or not held.saved():
            name, key = self.solve_key()
            dev = self.dev
            # stream-dse's factories bind the device they build for.
            with aie_utils.set_current_device(dev):
                _solutions[digest] = solve(
                    name, key, self.workload(), self.candidates(), dev, self.library()
                )
        return _solutions[digest]

    def group(self) -> int:
        """Return this operator's group in the solution.

        Raises:
            Unresolvable: stream-dse chose a partition without this group.
        """
        layers = tuple(self.layers())
        groups = self.solution().groups
        if layers not in groups:
            raise Unresolvable(
                f"{type(self).__name__}: stream-dse fused the layers as {list(groups)}, "
                f"none of which is {list(layers)}"
            )
        return groups.index(layers)

    def design_key(self):
        """Add the solve's digest to the identity.

        It covers everything the generated design is a function of: the
        workload's graph, the candidates, the solve options, the kernel
        library, stream-dse's version, the installs of its AIE dialects and
        the sources mlir-aie compiles the kernels from.
        """
        cls, own = super().design_key()
        return cls, (*own, ("stream", self._solve_digest()))

    def exported_design(self):
        return self._design

    def _design(self):
        """Return the group's MLIR module, its kernels registered for the build.

        Raises:
            ValueError: The declared operands are not the group's arguments.
        """
        from stream.compiler.kernels.binding import (  # pyright: ignore[reportMissingImports]
            load_bindings,
        )

        workload = self.workload()
        inputs, outputs = workload.group_arguments(self.layers())
        expected = [workload.shapes[name] for name in (*inputs, *outputs)]
        declared = [tuple(b.shape) for b in self.buffers]
        if declared != expected:
            raise ValueError(
                f"{type(self).__name__} declares operands {declared}; its group "
                f"takes {list(zip((*inputs, *outputs), expected))}"
            )
        codegen = self.solution().codegen(self.group())
        # Each binding constructs its ExternalFunction, which registers it with
        # this build; stream-dse's factories bind the device they build for.
        with aie_utils.set_current_device(self.dev):
            load_bindings(codegen / "kernels.json")
        with ir.Context(), ir.Location.unknown():
            return ir.Module.parse((codegen / "final.mlir").read_text())
