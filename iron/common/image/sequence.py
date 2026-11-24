# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Image: what one run of a recorded graph builds and dispatches."""

from __future__ import annotations

import itertools
import logging
from collections.abc import Hashable, Mapping, Sequence
from typing import TYPE_CHECKING

import aie.utils as aie_utils
import numpy as np
from aie.utils import bfp

from ..declare import Operand, Operator
from .allocator import Allocation, ArenaPlan, lay_out
from .artifacts import Artifacts, Step
from .callable import BF16, FullELFCallable, PerStepCallable, ScratchArena
from .link import FullELF, PerStep
from .step import BufferRef, Fusion, FusionKind, SequenceStep

if TYPE_CHECKING:
    from ..graph.record import Recording

logger = logging.getLogger(__name__)


def _signature(op):
    """Return the runtime arguments an operator takes: direction, shape and dtype each."""
    return [
        (b.role.__name__, tuple(b.shape), bfp.dtype_name(b.dtype)) for b in op.buffers
    ]


class Image:
    """A recorded graph's steps, built and dispatched as one image.

    ``residents``, by storage key, keep one place in the shared ``arena``
    across images.
    """

    def __init__(
        self,
        recording: Recording,
        packaging: FullELF | PerStep,
        arena: ArenaPlan | None = None,
        residents: Mapping[str, Hashable] | None = None,
        fusions: Sequence[Fusion] = (),
    ):
        if residents and arena is None:
            raise ValueError("residents are placed in an arena; pass arena= too")
        self.steps = [SequenceStep(s.op, s.refs()) for s in recording.steps]
        # A fusion's kernel instances are named from this label.
        self.name = recording.name
        self.inputs = [h.name for h in recording.inputs]
        self.outputs = [h.name for h in recording.outputs]
        self.feedback = list(recording.feedback)
        self.pinned = dict(recording.pinned)
        self.packaging = packaging
        self.arena = arena
        self.residents = dict(residents or {})
        self.fusions = tuple(fusions)
        if self.fusions and isinstance(packaging, PerStep) and packaging.check:
            raise ValueError(
                "fusions need their own single dispatch; check=True checks "
                "each step on its own, against its reference"
            )
        self._validate_fusions()
        self._arena_layout: dict[str, Allocation] | None = None
        self.layout: dict[str, tuple[str, int, int]] | None = None
        self._artifacts: Artifacts | None = None

    def _validate_fusions(self) -> None:
        """Raise ``ValueError`` unless each fusion's steps are valid.

        Real, consecutive and claimed once, a pack's steps independent, and each edge
        names a real whole-buffer hand-off, kept in host memory where anything past
        the fusion reads it.
        """
        claimed: set[int] = set()
        for fusion in self.fusions:
            if list(fusion.steps) != list(range(fusion.steps[0], fusion.steps[-1] + 1)):
                raise ValueError(
                    f"an image fusion's steps {fusion.steps} must be consecutive"
                )
            for s in fusion.steps:
                if not 0 <= s < len(self.steps):
                    raise ValueError(
                        f"fusion step {s} names no step ({len(self.steps)} steps)"
                    )
                if s in claimed:
                    raise ValueError(f"step {s} is in two fusions")
            claimed |= set(fusion.steps)
            if fusion.kind is FusionKind.PACK:
                for i, k in itertools.combinations(fusion.steps, 2):
                    if self.steps[i].conflicts(self.steps[k]):
                        raise ValueError(
                            f"pack {fusion.steps}: step {i} and step {k} are not "
                            f"independent, so issuing them concurrently is a hazard"
                        )
            if fusion.kind in (FusionKind.STREAM, FusionKind.STAGED):
                # A member no edge touches runs beside the chain, not fed by or
                # feeding it: independent of every other member, the same hazard
                # a pack's own members must clear, since nothing elides their
                # host transfers into one another. A pair that waits on host
                # memory (``Fusion.waits``) runs a phase apart.
                edged = {e.producer for e in fusion.edges} | {
                    e.consumer for e in fusion.edges
                }
                direct = {(e.producer, e.consumer) for e in fusion.edges} | {
                    (e.consumer, e.producer) for e in fusion.edges
                }
                for i, k in itertools.combinations(fusion.steps, 2):
                    if (i, k) in fusion.waits or (
                        (i in edged and k in edged) and (i, k) in direct
                    ):
                        continue
                    if self.steps[i].conflicts(self.steps[k]):
                        raise ValueError(
                            f"{fusion.kind.value} {fusion.steps}: step {i} and "
                            f"step {k} share a root with no edge between them, "
                            f"so running them in one configuration is a hazard"
                        )
            for edge in fusion.edges:
                producer, consumer = (
                    self.steps[edge.producer],
                    self.steps[edge.consumer],
                )
                out = next(
                    (
                        ref
                        for ref, b in zip(producer.buffers, producer.op.buffers)
                        if b.name == edge.output and b.drains
                    ),
                    None,
                )
                if out is None:
                    raise ValueError(
                        f"step {edge.producer} ({type(producer.op).__name__}) has "
                        f"no drained buffer {edge.output!r}"
                    )
                in_ = next(
                    (
                        ref
                        for ref, b in zip(consumer.buffers, consumer.op.buffers)
                        if b.name == edge.input and b.fills
                    ),
                    None,
                )
                if in_ is None:
                    raise ValueError(
                        f"step {edge.consumer} ({type(consumer.op).__name__}) has "
                        f"no filled buffer {edge.input!r}"
                    )
                # A slice (``Fusion.slices``) reads part of the whole buffer.
                (sliced,) = [
                    at
                    for c, name, at in fusion.slices
                    if (c, name) == (edge.consumer, edge.input)
                ] or [None]
                item = bfp.itemsize(
                    next(b for b in producer.op.buffers if b.name == edge.output).dtype
                )
                if (
                    out.nbytes is not None
                    or out.root != in_.root
                    or (in_.nbytes is not None) != (sliced is not None)
                    or (sliced is not None and in_.start != out.start + sliced * item)
                ):
                    raise ValueError(
                        f"edge {edge.producer}->{edge.consumer}: {edge.output!r} "
                        f"({out}) and {edge.input!r} ({in_}) do not name one "
                        f"whole buffer"
                        + (
                            ""
                            if sliced is None
                            else f", nor it a slice from element {sliced}"
                        )
                    )
                outside = [
                    i
                    for i, s in enumerate(self.steps)
                    if i not in fusion.steps and out.root in s.roots()[0]
                ]
                if (outside or out.root in {*self.outputs, *self.feedback}) and (
                    edge.producer,
                    edge.output,
                ) not in fusion.kept:
                    raise ValueError(
                        f"edge {edge.producer}->{edge.consumer}: {out.root!r} is "
                        f"also read "
                        + (f"by steps {outside}" if outside else "by the host")
                        + ", but the fusion keeps no copy of it in host memory"
                    )

    @property
    def traced(self) -> bool:
        """Whether any step's operator is built with a ``trace``."""
        return any(s.op.trace is not None for s in self.steps)

    def unique_operators(self):
        """Operators in step order, de-duplicated by identity."""
        seen = {}
        for s in self.steps:
            seen.setdefault(id(s.op), s.op)
        return list(seen.values())

    def unique_designs(self):
        """Return the designs to build, and which each operator uses.

        Operators reporting one ``design_key`` share a design, built and
        configured once.
        """
        designs = []
        design_of = {}
        first_with_key = {}
        for op in self.unique_operators():
            key = op.design_key()
            if key in first_with_key:
                shared = designs[first_with_key[key]]
                if _signature(op) != _signature(shared):
                    raise ValueError(
                        f"{op.name} and {shared.name} report the same design_key but "
                        "different runtime arguments, so the design cannot be shared"
                    )
                design_of[id(op)] = first_with_key[key]
                continue
            first_with_key[key] = len(designs)
            design_of[id(op)] = len(designs)
            designs.append(op)
        return designs, design_of

    def _uses(self, roots) -> list[tuple[list[str], list[str]]]:
        """Return each dispatch's reads and writes among ``roots``, in order.

        A part of a buffer is its use. A fusion whose members run at once (any kind but a
        merge) is one use, so no member's buffer shares bytes with another's.
        """
        together = [f for f in self.fusions if f.kind is not FusionKind.MERGE]
        uses = []
        for i, fusion in Fusion.dispatches(together, len(self.steps)):
            reads, writes = [], []
            for j in (i,) if fusion is None else fusion.steps:
                step_reads, step_writes = self.steps[j].roots()
                reads += [r for r in step_reads if r in roots]
                writes += [w for w in step_writes if w in roots]
            uses.append((reads, writes))
        return uses

    def _place_in_arena(self, uses, sizes: Mapping[str, int]) -> dict[str, Allocation]:
        """Place this sequence's scratch buffers in the shared arena, once.

        A part's use is a use of its buffer.
        """
        if self._arena_layout is not None:
            return self._arena_layout
        missing = set(self.residents) - set(sizes)
        if missing:
            raise ValueError(
                f"residents {sorted(missing)} are not scratch buffers of {self.name}"
            )
        assert self.arena is not None, "placed in an arena plan"
        self._arena_layout = self.arena.place_image(uses, sizes, self.residents)
        return self._arena_layout

    def _layout(self):
        """Return each buffer's ``(argument kind, byte offset, bytes)`` and each argument's bytes.

        ``pinned`` sizes a buffer over what the steps naming it whole
        declare.
        """
        sizes: dict[str, int] = {}
        declared: dict[str, Operand] = {}
        parts = []
        for s in self.steps:
            if len(s.buffers) != len(s.op.buffers):
                raise ValueError(
                    f"{s.op!r} declares {len(s.op.buffers)} buffers, but its step "
                    f"names {len(s.buffers)}"
                )
            for ref, b in zip(s.buffers, s.op.buffers):
                if ref.nbytes is not None:
                    # A part's bytes are its operator's buffer's, no fewer:
                    # parts of one buffer are independent only by their runs.
                    if ref.nbytes != b.nbytes:
                        raise ValueError(
                            f"{s.op!r} names {ref} as its {b.name}, {ref.nbytes} "
                            f"bytes; it declares {b.nbytes}"
                        )
                    parts.append(ref)
                    continue
                seen = declared.setdefault(ref.root, b)
                if seen.nbytes != b.nbytes:
                    raise ValueError(
                        f"Buffer {ref.root!r} has conflicting sizes between "
                        f"operators: {seen.shape} {bfp.dtype_name(seen.dtype)} vs "
                        f"{b.shape} {bfp.dtype_name(b.dtype)}"
                    )
                sizes.setdefault(ref.root, self.pinned.get(ref.root, b.nbytes))
        for root, nbytes in self.pinned.items():
            sizes.setdefault(root, nbytes)
        for ref in parts:
            if ref.root not in sizes:
                raise ValueError(f"{ref} is part of {ref.root!r}, which has no size")
        for kind, roots in (
            ("Input", self.inputs),
            ("Output", self.outputs),
            ("Feedback", self.feedback),
        ):
            for root in roots:
                if root not in sizes:
                    raise ValueError(f"{kind} buffer {root!r} is no step's buffer")
        both = set(self.feedback) & {*self.inputs, *self.outputs}
        if both:
            raise ValueError(f"Feedback buffers {sorted(both)} are inputs or outputs")
        uses = self._uses(sizes)
        arena = {}
        if self.arena is not None:
            hosted = {*self.inputs, *self.outputs, *self.feedback}
            scratch = [r for r in sizes if r not in hosted]
            placed = self.packaging.in_arena(scratch, self.residents)
            arena = self._place_in_arena(uses, {r: sizes[r] for r in placed})
        host = (self.inputs, self.outputs, self.feedback)
        return lay_out(sizes, uses, host, self.pinned, arena)

    def buffer_dtype(self, ref: BufferRef) -> np.dtype:
        """Return the host dtype ``ref`` is viewed as.

        What the first step naming it declares, else a whole buffer's
        parts' if they agree (bytes if not), or bf16.
        """
        parts = set()
        for s in self.steps:
            for r, b in zip(s.buffers, s.op.buffers):
                if r == ref:
                    return np.dtype(b.host_dtype)
                if ref.nbytes is None and r.root == ref.root:
                    parts.add(np.dtype(b.host_dtype))
        if len(parts) == 1:
            return parts.pop()
        return np.dtype(np.uint8) if parts else BF16

    def _prepare(self):
        """Resolve the operators and lay the buffers out, before anything is built."""
        dev = aie_utils.get_current_device()
        # Resolved before unique_designs() takes identities, so operators that
        # resolve alike are one design.
        resolved: dict[int, Operator] = {}
        for s in self.steps:
            if id(s.op) not in resolved:
                resolved[id(s.op)] = s.op.resolved(dev)
        self.steps = [SequenceStep(resolved[id(s.op)], s.buffers) for s in self.steps]
        self.layout, self.buffer_sizes = self._layout()

    def prepare(self) -> Image:
        """Resolve the operators and lay the buffers out, building nothing; return this image."""
        if self.layout is None:
            self._prepare()
        return self

    def compile(self):
        """Build the image ahead of time."""
        self.prepare()
        self._link()
        return self

    def own_scratch(self) -> dict[str, tuple[int, int]]:
        """Each scratch buffer a run of this image holds in its own pool, not an arena's: ``(byte offset, bytes)``."""
        assert self.layout is not None, "laid out first"
        return {
            root: (offset, length)
            for root, (kind, offset, length) in self.layout.items()
            if kind == "scratch"
            and not (self.arena is not None and root in self.residents)
        }

    def held_bytes(self) -> int:
        """Bytes a run of this image holds on the device outside its arena plan, as its callable allocates them."""
        assert self.layout is not None, "laid out first"
        if isinstance(self.packaging, FullELF):
            sizes = self.buffer_sizes
            scratch = 0 if self.arena is not None else sizes.scratch
            return sizes.input + sizes.output + (sizes.feedback or 0) + scratch
        hosted = sum(
            length
            for root, (kind, _, length) in self.layout.items()
            if kind != "scratch"
            and not (self.arena is not None and root in self.residents)
        )
        return hosted + max((o + n for o, n in self.own_scratch().values()), default=0)

    def _link(self):
        """Build this sequence's image, once; sets ``self.image`` and ``artifacts``."""
        self.image = self.packaging.link(self)
        self._artifacts = self._record()
        return self.image

    @property
    def artifacts(self) -> Artifacts:
        """The record of what ``compile`` produced."""
        if self._artifacts is None:
            raise RuntimeError(f"{self.name} is not linked; compile() first")
        return self._artifacts

    def _record(self):
        """Record what this image consists of: its designs, its steps, its buffers."""
        assert self.layout is not None, "_prepare() ran before _link()"
        designs, design_of = self.unique_designs()
        operators = list(self.unique_operators())
        sharing = [
            tuple(op.name for op in operators if design_of[id(op)] == i)
            for i in range(len(designs))
        ]
        records, entry, insts = self.packaging.record(designs, sharing)
        labels = [d.name for d in records]
        step_labels = [labels[design_of[id(s.op)]] for s in self.steps]
        for fusion in self.fusions:
            paired = "+".join(step_labels[j] for j in fusion.steps)
            for j in fusion.steps:
                step_labels[j] = paired
        steps = tuple(
            Step(i, s.op.name, label, s.buffers)
            for i, (s, label) in enumerate(zip(self.steps, step_labels))
        )
        return Artifacts(
            full_elf=isinstance(self.packaging, FullELF),
            image=self.image,
            insts=insts,
            entry=entry,
            designs=records,
            steps=steps,
            buffers=dict(self.layout),
        )

    def get_callable(
        self, arena: ScratchArena | None = None
    ) -> FullELFCallable | PerStepCallable:
        """Return the callable of this sequence's image, compiling first if needed.

        Runs in ``arena`` what it placed in an arena plan (a new arena if
        not given).
        """
        if self.layout is None:
            self._prepare()
        self._link()
        if self.arena is not None and arena is None:
            arena = ScratchArena(self.arena)
        return self.packaging.callable(self, arena)
