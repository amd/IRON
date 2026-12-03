# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""How a recorded graph is packaged: one full ELF, or an xclbin per step.

``full_elf=None`` picks a full ELF unless NPU1 or ``check`` forces an xclbin per
step. A full ELF is one command unless a host step runs between steps or the
words a command reads would pass ``SCRATCHPAD_WORDS`` (``Plan.commands``).
"""

from __future__ import annotations

import dataclasses
import enum
import os
from collections.abc import Sequence

import aie.utils as aie_utils

from ..declare.composition import Switch
from .step import Fusion

# The command processor's state table: each word a command reads takes an entry.
SCRATCHPAD_WORDS = 32


class Kind(enum.Enum):
    """How a graph's per-call value reaches the device: its annotation's marker."""

    SCRATCHPAD = "iron.scratchpad"
    CARRIED = "iron.carried"


@dataclasses.dataclass
class Plan:
    """What ``compile`` decided, and why."""

    full_elf: bool
    reasons: list
    values: list  # (name, kind, lowering)
    # The steps starting each command after the first, queued back to back.
    commands: tuple[int, ...] = ()
    # A full ELF undoes each configuration once its steps are done, in place
    # of resetting the array before the next (aiecc's --reconfig-teardown).
    teardown: bool = False
    # How a full ELF enters each configuration: None (or CHANGED_CORES, which
    # its teardown builds) expands each load into writes, RELOAD leaves each
    # PDI to the firmware, CONTROL_PACKETS streams it as control packets.
    switch: Switch | None = None

    def idle(
        self, steps, values, starts: Sequence[int] | None = None
    ) -> frozenset[int]:
        """Return the commands a call with ``values`` leaves without work.

        Each of their ``steps`` bounded to nothing, so the call need not
        start them: an extent at 0 or below bounds an axis of every output
        it drains. A bound on a reduction alone (GEMM's ``valid_k``) still
        writes each output, zeros at 0, so its step runs.

        Args:
            steps: The recording's steps.
            values: The call's per-call values, by name.
            starts: The step each command starts at, the first's included: an
                xclbin per step's dispatches. This plan's commands where None.
        """
        edges = (*((0, *self.commands) if starts is None else starts), len(steps))
        idle = set()
        for k in range(len(edges) - 1):
            for s in steps[edges[k] : edges[k + 1]]:
                zero = [
                    name
                    for name, b in s.op.bound_extents.items()
                    if b is not None and b.evaluate(values) <= 0
                ]
                if not zero or not all(
                    any(buf.extent_axis(s.op.value(name)) is not None for name in zero)
                    for buf in s.op.buffers
                    if buf.drains
                ):
                    break
            else:
                idle.add(k)
        return frozenset(idle)

    def report(self, name: str) -> str:
        image = "one full ELF" if self.full_elf else "an xclbin per step"
        if self.commands:
            image += f" in {len(self.commands) + 1} commands"
        lines = [f"{name}: {image}"]
        lines += [f"  {r}" for r in self.reasons]
        for vname, kind, lowering in self.values:
            lines.append(f"  {vname}: {kind}; {lowering}")
        return "\n".join(lines)


def attached_part() -> str | None:
    """Return the attached NPU's part as a ``Scope`` names it, None where no NPU runtime reads one.

    The runtime's model name less its ``NPU`` prefix, lower-case, its words
    joined by hyphens: ``"NPU Strix Halo"`` is ``"strix-halo"``.
    """
    runtime = aie_utils.DefaultNPURuntime
    name = None if runtime is None else runtime.device_name()
    if not name:
        return None
    return "-".join(name.removeprefix("NPU ").lower().split())


def require_device():
    """Return the current device, bound if the runtime found one; ``RuntimeError`` if none."""
    dev = aie_utils.ensure_current_device()
    if dev is None:
        runtime = os.environ.get("NPU_RUNTIME")
        setting = f"NPU_RUNTIME={runtime}" if runtime else "NPU_RUNTIME unset"
        raise RuntimeError(
            f"no NPU found ({setting}; is the driver loaded? see `xrt-smi "
            f"examine`); to compile without one, pass dev=NPU2() "
            f"(aie.iron.device) or bind one with aie.utils.set_current_device"
        )
    return dev


def plan(
    dev,
    recording,
    full_elf: bool | None = None,
    check: bool = False,
    step_words: list[frozenset[str]] | None = None,
    fusions: Sequence[Fusion] = (),
    teardown: bool = False,
    switch: Switch | None = None,
) -> Plan:
    """Derive the packaging for ``recording`` on ``dev``, refusing a shipped image.

    ``full_elf=True`` where the device or ``check`` forbids it, or a step reading over
    ``SCRATCHPAD_WORDS`` (``step_words``, each step's by its shared symbol). A command
    never starts within the span of one of ``fusions``: its members are one call.
    ``teardown`` undoes each configuration of a full ELF once its steps are done,
    rather than resetting the array before the next; refused for an xclbin per step,
    as is a step reading a buffer kept on chip (``Operator.resident``). ``switch``
    is how a full ELF enters each configuration (``Plan.switch``): a firmware
    reload is refused beside a teardown, which undoes configurations the
    firmware would reset, and control packets for an xclbin per step, which
    loads none.
    """
    shipped = [op for op in recording.operators if op.external is not None]
    if shipped:
        names = ", ".join(
            f"{type(op).__name__} ({op.external.filename})" for op in shipped
        )
        raise ValueError(
            f"{recording.name}: {names} runs a shipped image, which no graph image "
            f"builds; call it on its own, outside a graph"
        )

    forced: list[str] = []
    if not dev.can_dispatch_full_elf:
        forced.append(f"{dev.name} ({dev.arch}) has no full-ELF dispatch")
    if check:
        forced.append("check=True: each step its own dispatch, checked")
    if full_elf and forced:
        raise ValueError(
            f"{recording.name}: full_elf=True is not possible here: "
            + "; ".join(forced)
        )

    if full_elf is None:
        full_elf = not forced
        reasons = forced or ["one sequence, one configuration set: a full ELF"]
    else:
        reasons = [f"full_elf={full_elf}: asked for", *forced]
    if teardown and not full_elf:
        raise ValueError(
            f"{recording.name}: teardown=True undoes a full ELF's configurations; "
            f"an xclbin per step has none to undo"
        )
    kept = [op for op in recording.operators if op.resident]
    if kept and not full_elf:
        raise NotImplementedError(
            f"{recording.name}: {type(kept[0]).__name__} reads a buffer kept on "
            f"chip across a full ELF's configurations, which an xclbin per step "
            f"does not build yet"
        )
    if teardown and switch is Switch.RELOAD:
        raise ValueError(
            f"{recording.name}: a firmware reload resets the array before each "
            f"configuration, which teardown=True undoes instead; choose one"
        )
    if switch is Switch.CONTROL_PACKETS and not full_elf:
        raise ValueError(
            f"{recording.name}: control packets load a full ELF's configurations; "
            f"an xclbin per step loads none"
        )
    if switch is Switch.RELOAD and full_elf:
        reasons.append(
            "switch=RELOAD: each configuration loaded by the firmware as a PDI"
        )
    if switch is Switch.CONTROL_PACKETS:
        reasons.append(
            "switch=CONTROL_PACKETS: each configuration streamed as control "
            "packets by a DMA once the one before has run"
        )
    if teardown:
        reasons.append(
            "teardown=True: each configuration undone once done, not the array "
            "reset before the next"
        )

    values = []
    for v in recording.values:
        if full_elf:
            lowering = "patched through the parameter scratchpad"
        else:
            lowering = (
                "no scratchpad on an xclbin: a dispatch-time scalar; "
                "an offset use regenerates the stream, a core-read use is "
                "written into the array by the sequence"
            )
        values.append((v.name, v.marker.value, lowering))
    # A version taking no tensor stays one command: a loop drains its values
    # into one. A host step ends one, and a version with one does not loop.
    commands: list[int] = []
    n = len(recording.steps)
    hosted = {s.at for s in recording.host if 0 < s.at < n}
    starts = [i for i, _ in Fusion.dispatches(fusions, n)]
    inside = set(range(n)) - set(starts)
    if hosted & inside:
        raise ValueError(
            f"{recording.name}: a host step runs within a fusion, before steps "
            f"{sorted(hosted & inside)}"
        )
    if full_elf and (recording.inputs or recording.host):
        per_step = step_words or [frozenset()] * n
        held: frozenset[str] = frozenset()
        split = []
        for i, end in zip(starts, [*starts[1:], n]):
            words = frozenset().union(*per_step[i:end])
            if len(words) > SCRATCHPAD_WORDS:
                names = ", ".join(s.op.name for s in recording.steps[i:end])
                raise ValueError(
                    f"{recording.name}: steps {i} to {end - 1} ({names}), one "
                    f"call, read {len(words)} scratchpad words; a command's "
                    f"scratchpad holds {SCRATCHPAD_WORDS}"
                )
            full = len(held | words) > SCRATCHPAD_WORDS
            if i in hosted or full:
                commands.append(i)
                held = frozenset()
                if full:
                    split.append(i)
            held |= words
        if split:
            reasons.append(
                f"a command's scratchpad holds {SCRATCHPAD_WORDS} words: a "
                f"command also starts at steps {split}"
            )
        if hosted:
            reasons.append(
                f"a host step runs between commands: one starts at steps "
                f"{sorted(hosted)}"
            )
    return Plan(full_elf, reasons, values, tuple(commands), teardown, switch)
