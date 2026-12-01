# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Carried values computed on the device, and a loop that never asks the host.

A full-ELF version with ``Carried`` values ends in an ``Emit`` step, whose
program (``CompiledGraph.emit_to()``) turns the shared ``carry``, ``(2, carried)``
int32 (start values, computed ones), into the next call's scratchpad and start.
"""

from __future__ import annotations

import dataclasses
from collections import deque
from collections.abc import Iterator, Mapping, Sequence
from typing import TYPE_CHECKING

import numpy as np
from aie.helpers.taplib import Affine

from ...operators.emit import ROW, UNCLAMPED, Emit
from ..image.artifacts import Parameter
from ..image.callable import FullELFCallable, FullELFRun, PerStepCallable, PerStepSlot
from .handle import Dense, Handle, State
from .record import CALL_SUFFIX, Recording, Step

if TYPE_CHECKING:
    from .compiled import CompiledGraph, Word

CARRY, PROGRAM, IMAGE = "carry", "emit_program", "emit_image"


@dataclasses.dataclass(frozen=True)
class EmitSite:
    """What a version's Emit step reads and writes."""

    carried: tuple[str, ...]  # the graph's carried values, in plane order
    carry: State  # (2, len(carried)), shared by every version
    program: State  # (slots + len(carried), ROW), this version's own
    slots: int  # the words of the scratchpad the image is written into


def attach_emit(
    recording: Recording, carried: list[str], carry: State, slots: int
) -> EmitSite:
    """Append an Emit step to ``recording`` for a target of ``slots`` values.

    Each computed carried element is moved into plane 1 of ``carry``.
    """
    if slots < 1:
        raise ValueError(
            f"{recording.name}: the image its carried values are emitted into takes "
            f"no per-call values"
        )
    taken = {h.name for s in recording.steps for h in s.slots} | set(recording.pinned)
    clash = taken & {CARRY, PROGRAM, IMAGE}
    if clash:
        raise ValueError(
            f"{recording.name}: buffer names {sorted(clash)} are the Emit's"
        )
    n = len(carried)
    planes = _resident(recording, carry)
    for j, name in enumerate(carried):
        nxt = recording.carry[name]
        if isinstance(nxt, Handle):
            if any(nxt is h for h in recording.returned):
                raise NotImplementedError(
                    f"{recording.name}: {name} is carried and returned; on a full ELF "
                    f"it is computed into the carry, so read it from the Carry"
                )
            _move(recording, nxt, planes, n + j)
    program = State((slots + n, ROW), np.int32, PROGRAM)
    image = Handle.whole((slots,), np.int32, IMAGE, "intermediate")
    current = Handle(planes.buffer, (n,), np.int32, {}, Dense(0))
    inputs = [_resident(recording, program), planes]
    recording.steps.append(
        Step(
            Emit(slots=slots, carried=n),
            inputs + [image, current],
            inputs,
            [image, current],
        )
    )
    recording.feedback = [IMAGE]
    return EmitSite(tuple(carried), carry, program, slots)


def _resident(recording: Recording, state: State) -> Handle:
    assert state.name is not None, "the carry and the program are named"
    handle = Handle.whole(state.shape, state.dtype, state.name, "state")
    recording.states[id(state)] = (state, handle)
    recording.pinned[handle.name] = handle.nbytes
    return handle


def _move(recording: Recording, handle: Handle, planes: Handle, start: int) -> None:
    """Put ``handle``'s buffer, a carried element, at element ``start`` of ``planes``'s.

    In every step and in the carry.
    """
    old = handle.buffer

    def moved(h):
        if not isinstance(h, Handle) or h.buffer is not old:
            return h
        if h.layout != Dense():
            raise NotImplementedError(
                f"{recording.name}: {h!r} slices the carried element {old.name!r}"
            )
        return dataclasses.replace(h, buffer=planes.buffer, layout=Dense(start))

    for s in recording.steps:
        s.slots, s.inputs, s.outputs = (
            [moved(h) for h in hs] for hs in (s.slots, s.inputs, s.outputs)
        )
    recording.carry = {k: moved(v) for k, v in recording.carry.items()}
    recording.outputs = [h for h in recording.outputs if h.buffer is not old]


def compose(
    site: EmitSite,
    next_values: Mapping[str, Handle | Affine],
    words: list[Word],
    parameters: list[Parameter],
) -> np.ndarray:
    """Return the Emit program that starts a call of the image with ``words`` and ``parameters``.

    Every word of it must follow from a carried value.
    """
    plane_of = {name: j for j, name in enumerate(site.carried)}
    if len(parameters) != site.slots:
        raise ValueError(
            f"the Emit writes {site.slots} scratchpad words, and the image it "
            f"starts takes {len(parameters)}; compile with feeds= that image"
        )
    if sorted(p.index for p in parameters) != list(range(site.slots)):
        raise ValueError(f"scratchpad indices {[p.index for p in parameters]}")

    def source(name: str) -> tuple[int, int, int, int]:
        nxt = next_values[name]
        if isinstance(nxt, Handle):
            return 1, plane_of[name], 1, 0
        if nxt.value.name not in plane_of:
            raise ValueError(
                f"the next {name} is {nxt}, and {nxt.value.name} is not carried"
            )
        return 0, plane_of[nxt.value.name], nxt.scale, nxt.bias

    by_symbol = {w.symbol: w for w in words}
    program = np.zeros(site.program.shape, dtype=np.int64)
    for p in parameters:
        word = by_symbol.get(p.name)
        if word is None:
            raise ValueError(f"{p.name} is not a word the graph writes")
        form = word.form
        if form is None:
            raise ValueError(
                f"{p.name} has no Emit form (an Affine of one graph value): "
                f"the device cannot compute it"
            )
        if form.value.name not in plane_of:
            raise ValueError(
                f"{p.name} is computed from {form.value.name}, which is not carried: "
                f"the device cannot know it"
            )
        plane, index, scale, bias = source(form.value.name)
        program[p.index] = (
            plane,
            index,
            form.scale * scale,
            form.scale * bias + form.bias,
            form.down,
            form.mul,
            form.add,
            UNCLAMPED[0] if form.lo is None else form.lo,
            UNCLAMPED[1] if form.hi is None else form.hi,
            -1 if form.mod is None else form.mod - 1,
            p.shift,
        )
    for name, j in plane_of.items():
        program[site.slots + j] = (*source(name), 0, 1, 0, *UNCLAMPED, -1, 0)
    info = np.iinfo(np.int32)
    if program.min() < info.min or program.max() > info.max:
        raise OverflowError(f"an emit program word is outside int32:\n{program}")
    return program.astype(np.int32)


class CarriedLoop:
    """A graph's calls looped on the device, ``depth`` commands in flight.

    ``start`` runs ``first`` once from the host, then ``steps`` runs
    ``body`` (no tensor) with ``depth`` runs in flight, each run's Emit
    writing the next's scratchpad, so the host only waits and restarts.
    ``calls`` runs a batch of ``body``'s calls, each with its own tensors
    in its run's own input and output buffers, ``depth`` in flight; where
    ``body`` carries values, the first call's are the host's and each
    later call's the Emit of the call before, as ``steps``' are. A buffer
    or state carried from one call to the next stays on the device between
    them, as commands on one context run in turn. A version running several
    calls a command takes the batch that many at a time: back to back
    (``Recording.repeated``), each call's tensors and values its own; merged
    into one (``Recording.merged``), each input the calls' stacked and each
    output split back. An xclbin per step runs ``calls`` ``depth`` commands
    at a time, each on buffers of its own, each dispatch's runs for them
    started back to back (``PerStepCallable.run_in_flight``); it carries no
    values (it has no Emit), and with several in flight holds no state from
    one call to the next, whose dispatches would run in another order.
    """

    def __init__(self, first: CompiledGraph, body: CompiledGraph, depth: int = 2):
        for version in (first, body):
            if version.recording.carry and version.emit is None:
                raise ValueError(
                    f"{version.recording.name}: a full-ELF version with carried values "
                    f"loops; this one has no Emit step (compile one that takes a "
                    f"tensor with feeds= the version it starts)"
                )
            if not version.plan.full_elf and version.recording.carry:
                raise ValueError(
                    f"{version.recording.name}: an xclbin per step dispatches each "
                    f"step; a loop's carried values are a full ELF's"
                )
            carried = version.recording.carried()
            if not version.plan.full_elf and depth > 1 and carried:
                root, w = carried[0]
                raise NotImplementedError(
                    f"{version.recording.name}: commands in flight on an xclbin per "
                    f"step holding {root}, which step {w} writes, from one call to "
                    f"the next are not built yet: each dispatch runs every "
                    f"command's in turn, so a later call's step would read it "
                    f"before an earlier call's step writes it"
                )
        if first.arena is not body.arena:
            raise ValueError("first and body are versions of one graph")
        if depth < 1:
            raise ValueError(f"depth is at least 1, got {depth}")
        self.first, self.body, self.depth = first, body, depth
        if body.emit is not None:
            first.emit_to(body)
            body.emit_to(body)
        # Each run holds a copy of its ELF's control code in the device heap,
        # 64 MB on older amdxdna, so the loop reuses each version's own run.
        first_call, body_call = first.callable, body.callable
        self._first_call, self._body_call = first_call, body_call
        # Built on the first start(): first runs once and, where it is not
        # body itself, is dead after, so the heap holds first's ctrlcode and
        # body's first copy, then body's depth copies, never 1 + depth.
        self._runs: list[FullELFRun] | None = None
        # calls()'s runs, each with its own input and output buffers, built on
        # its first batch and kept for the next; an xclbin per step's slots.
        self._batch_runs: list[FullELFRun] = []
        self._batch_slots: list[PerStepSlot] = []

    def calls(
        self, batch: Sequence[tuple[Sequence[np.ndarray], Mapping[str, int]]]
    ) -> list[dict[str, np.ndarray]]:
        """Run each of ``batch``'s calls of ``body``, ``depth`` in flight, and return what each returned, by name.

        Args:
            batch: Each call's tensors and per-call values; where ``body``
                carries values, a call after the first gives neither (the
                call before's Emit writes its values).

        Raises:
            ValueError: The batch is not whole commands of a version running
                several calls a command, a later call gives values ``body``'s
                Emit writes, or
                tensors (a carried version after its first call takes none).
            NotImplementedError: ``depth`` is past one and ``body`` returns
                an output outside its output buffer, which a later run in
                flight would write over, or runs a host step between its
                commands.
        """
        call = self.body.callable
        # A full ELF's runs own their input and output buffers; an xclbin per
        # step's slots every buffer but those they share.
        shared = [
            h.name
            for h in self.body.recording.returned
            if (
                h.ref().root in call.shared_by_slots
                if isinstance(call, PerStepCallable)
                else call.op.layout[h.ref().root][0] not in ("input", "output")
            )
        ]
        if self.depth > 1 and shared:
            raise NotImplementedError(
                f"{self.body.recording.name}: calls in flight returning {shared}, "
                f"outside the output buffer, are not built yet: a later run would "
                f"write over them before the host reads them"
            )
        if self.body.recording.host:
            raise NotImplementedError(
                f"{self.body.recording.name}: calls in flight around a host step "
                f"are not built yet"
            )
        if self.body.emit is not None and any(t or v for t, v in batch[1:]):
            raise ValueError(
                f"{self.body.recording.name}: a later call's values are the Emit's "
                f"of the call before, and it takes no tensor; give only the first "
                f"call's"
            )
        per = self.body.recording.calls
        if len(batch) % per:
            raise ValueError(
                f"{self.body.recording.name} runs {per} calls a command; got "
                f"{len(batch)}"
            )
        stacked = self.body.recording.stacked
        # A command of a merged version takes each input its calls' stacked; of
        # a repeated version, each of its calls' tensors in turn, and each
        # call's values under its own names.
        batch = [
            (
                (
                    [
                        np.concatenate(parts)
                        for parts in zip(*(t for t, _ in batch[k : k + per]))
                    ]
                    if stacked
                    else [t for tensors, _ in batch[k : k + per] for t in tensors]
                ),
                (
                    {
                        name + CALL_SUFFIX.format(j): value
                        for j, (_, values) in enumerate(batch[k : k + per])
                        for name, value in values.items()
                    }
                    if per > 1 and not stacked
                    else batch[k][1]
                ),
            )
            for k in range(0, len(batch), per)
        ]
        results: list[dict[str, np.ndarray]] = []
        if isinstance(call, PerStepCallable):
            if self.depth == 1:
                for tensors, values in batch:
                    self.body(*tensors, **values)
                    results.append(self.body.returned())
                return self._per_call(results, per, stacked)
            if not self._batch_slots:
                self._batch_slots = [call.new_slot() for _ in range(self.depth)]
            for k in range(0, len(batch), self.depth):
                slots = self._batch_slots[: len(batch[k : k + self.depth])]
                for slot, (tensors, values) in zip(slots, batch[k : k + self.depth]):
                    self.body.stage(slot, *tensors, **values)
                call.run_in_flight(slots)
                results += [self.body.returned(slot) for slot in slots]
            return self._per_call(results, per, stacked)
        assert isinstance(call, FullELFCallable), "an image is a full ELF or per step"
        if not self._batch_runs:
            self._batch_runs = [
                call.new_run(owned=("input", "output")) for _ in range(self.depth)
            ]
        runs = self._batch_runs
        if self.body.emit is not None:
            for k, run in enumerate(runs):
                run.bind_feedback(runs[(k + 1) % self.depth].scratchpad_alias())
        out: deque[tuple[int, FullELFRun]] = deque()
        try:
            for k, (tensors, values) in enumerate(batch):
                run = runs[k % self.depth]
                if len(out) == self.depth:
                    _, done = out.popleft()
                    call.wait(done)
                    results.append(self.body.returned(done))
                if k and self.body.emit is not None:
                    call.start(run)  # the call before's Emit wrote its values
                else:
                    self.body.start(run, *tensors, **values)
                out.append((k, run))
            while out:
                _, done = out.popleft()
                call.wait(done)
                results.append(self.body.returned(done))
        finally:
            call.wait(*(run for _, run in out))
            for run in runs:
                run.wired = False
        return self._per_call(results, per, stacked)

    @staticmethod
    def _per_call(
        results: list[dict[str, np.ndarray]], per: int, stacked: bool
    ) -> list[dict[str, np.ndarray]]:
        """Return each command's returned outputs as its calls': split from the stack, or by each call's own names."""
        if per == 1:
            return results
        if stacked:
            return [
                dict(zip(returned, parts, strict=True))
                for returned in results
                for parts in zip(*(np.split(v, per) for v in returned.values()))
            ]
        return [
            {
                name.removesuffix(CALL_SUFFIX.format(j)): value
                for name, value in returned.items()
                if name.endswith(CALL_SUFFIX.format(j))
            }
            for returned in results
            for j in range(per)
        ]

    def run(self, steps: int, /, *tensors, **values) -> Iterator[int]:
        """``start`` now, then ``steps``, each index yielded once complete."""
        self.start(*tensors, **values)
        return self.steps(steps)

    def start(self, *tensors, **values) -> None:
        """Run ``first`` on ``tensors`` and ``values``, and wait for it.

        Raises:
            ValueError: A version is an xclbin per step, which runs no loop.
        """
        if not isinstance(self._first_call, FullELFCallable) or not isinstance(
            self._body_call, FullELFCallable
        ):
            raise ValueError(
                f"{self.body.recording.name}: an xclbin per step runs ``calls`` "
                f"alone; a loop's runs are a full ELF's"
            )
        self.body.upload()
        first_run = self._first_call.run
        runs = self._runs or [self._body_call.run]
        first_run.bind_feedback(runs[0].scratchpad_alias())
        self.first.start(first_run, *tensors, **values)
        self._first_call.wait(first_run)
        if self._first_call is not self._body_call:
            # first never runs again: free its ctrlcode heap copy, as any
            # other callable's idle run is (FullELFCallable.release()), not
            # just when a later new_run() happens to need the room.
            first_run.wired = False
            self._first_call.release()
        # pyxrt frees a run's ctrlcode only once nothing references the run.
        del first_run
        if self._runs is None:
            runs += [self._body_call.new_run() for _ in range(self.depth - 1)]
            for k, run in enumerate(runs):
                run.bind_feedback(runs[(k + 1) % self.depth].scratchpad_alias())
            self._runs = runs

    def steps(self, steps: int) -> Iterator[int]:
        """Run ``steps`` steps of ``body``, yielding each index once complete.

        Closing early waits out the steps in flight.
        """
        assert self._runs is not None, "start() builds body's runs first"
        assert isinstance(self._body_call, FullELFCallable), "start() loops a full ELF"
        if self.body.recording.inputs:
            raise ValueError(
                f"{self.body.recording.name}: the looped version takes no tensor, got "
                f"{[h.name for h in self.body.recording.inputs]}; give each call's "
                f"to calls()"
            )
        in_flight: deque[int] = deque()
        for k in range(min(self.depth, steps)):
            self._runs[k].start()
            in_flight.append(k)
        try:
            for k in range(steps):
                run = self._runs[k % self.depth]
                self._body_call.wait(run)
                in_flight.popleft()
                if k + self.depth < steps:
                    run.start()
                    in_flight.append(k + self.depth)
                yield k
        finally:
            self._body_call.wait(*(self._runs[k % self.depth] for k in in_flight))
