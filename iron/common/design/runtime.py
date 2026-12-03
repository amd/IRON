# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""The runtime sequence of one operator, as aie.iron's ``Runtime``."""

from __future__ import annotations

import functools
import itertools
from collections.abc import Callable, Iterable, Sequence
from math import prod
from typing import Any, cast

import numpy as np
from aie.dialects.aie import get_target_model, shim_dma_allocation
from aie.dialects.aiex import shim_dims
from aie.extras.dialects import arith
from aie.helpers.taplib import TensorAccessPattern
from aie.ir import IntegerType
from aie.iron import (
    Buffer,
    DmaEndpoint,
    Flow,
    Lock,
    PacketFlow,
    Runtime,
    Task,
    TaskGroup,
    TileDma,
    Worker,
    sync_parameters,
)
from aie.iron.dataflow.objectfifo import ObjectFifoHandle
from aie.iron.runtime.dmatask import emit_shim_transfer

from ..declare import Built, Operator, Value
from ..declare.operand import (
    DescriptorRefused,
    Operand,
    SizedTransfer,
    active_runtime,
    concrete,
    lane_streams,
    sized_transfers,
)


def laid_out(
    tap: TensorAccessPattern, place: np.ndarray, item: int
) -> TensorAccessPattern:
    """Return ``tap``'s walk of a buffer as recorded as its walk of that buffer laid out so element ``i`` lies at ``place[i]``.

    The same elements, in the same order.

    Raises:
        NotImplementedError: The walk is not one of whole 4-byte words (the
            shim's DMA moves no less), or no strided pattern makes it.
    """
    sizes = [n for n in tap.sizes if isinstance(n, int)]
    strides = [n for n in tap.strides if isinstance(n, int)]
    offset = tap.offset
    if (
        len(sizes) != len(tap.sizes)
        or len(strides) != len(tap.strides)
        or not isinstance(offset, int)
    ):
        raise NotImplementedError(
            f"{tap} over a state laid out otherwise, sized per call, is not built yet"
        )
    index = np.full((), offset, dtype=np.int64)
    for size, stride in zip(sizes, strides):
        index = index[..., None] + stride * np.arange(size, dtype=np.int64)
    starts = place[index.reshape(-1)]
    dims: list[tuple[int, int]] = []
    while len(starts) > 1:
        step = int(starts[1] - starts[0])
        longest = 1 + int(np.argmin(np.append(np.diff(starts) == step, False)))
        for n in range(longest, 1, -1):
            if len(starts) % n:
                continue
            rows = starts.reshape(-1, n)
            if (rows == rows[:, :1] + step * np.arange(n)).all():
                dims.append((n, step))
                starts = rows[:, 0]
                break
        else:
            raise NotImplementedError(
                f"{tap} over a state laid out otherwise walks no strided pattern"
            )
    dims.reverse()
    start = int(starts[0])
    run = dims[-1][0] if dims and dims[-1][1] == 1 else 1
    # Where each run starts: its offset, and each stride above the run.
    words = [start, *(stride for size, stride in dims[: -1 if run > 1 else None])]
    if any((w * item) % 4 for w in words) or (run * item) % 4:
        raise NotImplementedError(
            f"{tap} over a state laid out otherwise moves runs of {run * item} "
            f"bytes; the shim's DMA moves whole 4-byte words"
        )
    return TensorAccessPattern(
        tap.tensor_dims,
        start,
        [size for size, _ in dims] or [1],
        [stride for _, stride in dims] or [1],
    )


def chunked(
    tap: TensorAccessPattern, buffer: Operand, operand: Operand, transfer_bytes: int
) -> list[TensorAccessPattern]:
    """Return ``tap`` over ``buffer`` cut into walks of ``transfer_bytes`` each, in its order: one walk where it moves no more.

    A cut runs along one dimension, the walks over the dimensions above it
    in turn, so each is one descriptor's pattern; each holds whole objects
    of ``operand``'s stream.

    Raises:
        NotImplementedError: No dimension cuts it into walks of that many
            bytes, or a walk would cut an object.
    """
    item = buffer.nbytes // buffer.elements
    sizes = [n for n in tap.sizes if isinstance(n, int)]
    strides = [n for n in tap.strides if isinstance(n, int)]
    offset = tap.offset
    if (
        transfer_bytes % item
        or len(sizes) != len(tap.sizes)
        or len(strides) != len(tap.strides)
        or not isinstance(offset, int)
    ):
        raise NotImplementedError(
            f"{buffer.name}: {tap} in tasks of {transfer_bytes} bytes is not built yet"
        )
    each = transfer_bytes // item
    if each >= prod(sizes):
        return [tap]
    objects = prod(operand.obj_shape)
    for at in reversed(range(len(sizes))):
        inner = prod(sizes[at + 1 :])
        if each % inner or sizes[at] % (each // inner) or each % objects:
            continue
        step = each // inner
        cuts = []
        for outer in itertools.product(*(range(n) for n in sizes[:at])):
            start = offset + sum(i * s for i, s in zip(outer, strides))
            for k in range(sizes[at] // step):
                cuts.append(
                    TensorAccessPattern(
                        tap.tensor_dims,
                        start + k * step * strides[at],
                        [step, *sizes[at + 1 :]],
                        [strides[at], *strides[at + 1 :]],
                    )
                )
        return cuts
    raise NotImplementedError(
        f"{buffer.name}: {tap} in tasks of {transfer_bytes} bytes, whole objects of "
        f"{objects} elements each, is not built yet: no dimension cuts it so"
    )


class OperatorRuntime(Runtime):
    """The ``rt`` an operator's ``sequence(rt)`` receives.

    aie.iron's ``Runtime`` running the preamble, then that sequence or the
    one its declaration derives. A managed transfer on a pinned lane keeps
    at most the operand's ``depth`` in flight, all awaited at the
    sequence's end. A transfer cut into tasks of ``transfer_bytes``, or into
    ``transfer_chunks`` tasks, puts on its channel at most the task queue's
    depth (``chunked``), or ``transfers_in_flight`` where fewer, as any
    transfer does where those are chosen; the rest of one such transfer is
    issued once every other transfer of the sequence is (``issue_held``),
    each task after its channel's oldest completes.

    Args:
        op: The resolved operator, its array built and its operands' lanes
            bound or pinned.
        name: The sequence's symbol; the Program names it when None.

    Attributes:
        built: What the operator's ``build()`` made, which ``sequence`` may read.
        pins: Each pinned lane this runtime declares, by its symbol.
        unplaced: Buffers no worker places: a shipped image's parameter
            blocks, or a pool only descriptors address.
    """

    def __init__(self, op: Operator, built: Built, name: str | None = None) -> None:
        self.op = op
        self.built = built
        self.unplaced = [b for b in built.objects if isinstance(b, Buffer)]
        self._tensors: dict[str, Any] = {}
        self._queues: dict[str, list[Task]] = {}
        self._deferred: list[Task] = []
        # Its unmanaged fills not yet settled, which an operator's own
        # sequence settles after its drains (``await_tasks``): circuit fills
        # issued without a token, freed once an awaited drain proves them
        # done, and fills issued with one, awaited; and the frees a fused
        # sequence defers.
        self._unawaited: set[Task] = set()
        self._tokened: set[Task] = set()
        self._freeing: list[tuple[list[Task], list[Task]]] = []
        self.group: TaskGroup | None = None
        # A phased fusion's phase awaits its fills too: its descriptors and shim
        # channels are reused by the next phase's sequence only once they complete.
        self.await_fills = False
        # The shim burst length its transfers take, in bytes (0: the longest):
        # its operator's, or a fused region's while it runs.
        self.burst_length = op.burst_length
        # The bytes each shim task of its transfers moves (0: one task a
        # transfer), likewise.
        self.transfer_bytes = op.transfer_bytes
        # The tasks each of its transfers is cut into, and the tasks it keeps
        # in flight on a channel (0: its queue's depth), likewise.
        self.transfer_chunks = op.transfer_chunks
        self.transfers_in_flight = op.transfers_in_flight
        # A phase's sequence issuing only these operands' fills for a member
        # of the next phase, which skips them (``Fusion.hoisted``).
        self.only: frozenset[str] | None = None
        self.skipped: frozenset[str] = frozenset()
        # Transfers' tasks past their channels' queues, issued last: the
        # channel's symbol, the operand's name, then how to issue the rest.
        self.held: list[tuple[str, str, Callable[..., Task], Any, list, dict]] = []
        # The tasks put on each lane's channel and not yet awaited here, and
        # each task's channel.
        self.on_channel: dict[str, int] = {}
        self._channel_of: dict[Task, str] = {}
        # Raises if any stream of a built array is unbound. A stream kept
        # on-chip has no host end.
        lanes = [
            (b, i, h)
            for b in op.buffers
            if b.streamed and not b.on_chip
            for i, h in enumerate(b.handles)
        ]
        # A shared array's pins are declared by the runtime of the array that built them.
        ours = {id(e) for e in built.objects if isinstance(e, DmaEndpoint)}
        self.pins = {f"{b.name}_{i}": h for b, i, h in lanes if id(h) in ours}
        if len(self.pins) != len(ours):
            raise TypeError(
                f"{type(op).__name__}.build() makes a DmaEndpoint no operand "
                f"is pinned to"
            )
        handles = [h for _, _, h in lanes if not isinstance(h, DmaEndpoint)]
        super().__init__(
            self.body,
            [
                *(b.flat_type for b in self.host_buffers),
                handles,
                *(v.param for v in op.values),
            ],
            name=name,
        )
        # Before resolving: the sequence body, generated last, may address any of it.
        for obj in built.objects:
            if isinstance(obj, (Flow, PacketFlow)):
                self.add_flow(obj)
            elif isinstance(obj, Lock):
                self.add_lock(obj)
            elif isinstance(obj, TileDma):
                self.add_tile_dma(obj)
            elif not isinstance(obj, (Worker, DmaEndpoint, Buffer)):
                raise TypeError(
                    f"{type(op).__name__}.build() makes Workers, Flows, "
                    f"PacketFlows, Locks, TileDmas, the DmaEndpoints it pinned "
                    f"and Buffers; got {obj!r}"
                )

    @property
    def host_buffers(self) -> list[Operand]:
        """The operands the host passes: all but those kept on-chip."""
        return [b for b in self.op.buffers if not b.on_chip]

    def body(self, *args) -> None:
        """Record the sequence body, given the operator's runtime tensors, its lanes' handles.

        Then each per-call value not in the scratchpad as its scalar.
        """
        self.take(*args)
        token = active_runtime.set(self)
        try:
            if not self.op.own_preamble:
                self.preamble()
            self.run()
        finally:
            active_runtime.reset(token)
        self.await_queues()

    def take(self, *args) -> None:
        """Hold ``body``'s arguments: the host tensors and per-call scalars."""
        buffers = self.host_buffers
        self._tensors = {b.name: a for b, a in zip(buffers, args)}
        self.on_channel, self.held, self._channel_of = {}, [], {}
        self._unawaited, self._tokened, self._freeing = set(), set(), []
        for value, arg in zip(self.op.values, args[len(buffers) + 1 :]):
            if not value.in_scratchpad:
                value.ssa = arg

    def await_queues(self) -> None:
        """Await every managed transfer still in flight, and every await a fused sequence deferred, then free what it deferred freeing."""
        for queue in self._queues.values():
            for task in queue:
                task.await_()
        for task in self._deferred:
            task.await_()
        for proven, after in self._freeing:
            for task in proven:
                task.free(after=after)
                self.awaited(task)
        self._queues, self._deferred, self._freeing = {}, [], []

    def await_tasks(
        self, tasks: Iterable[Task | None], fills: Sequence[Task | None] = ()
    ) -> None:
        """Await a sequence's own ``tasks`` (a None emitted nothing), then settle ``fills``, in a fused sequence once every operator in it has issued.

        Args:
            tasks: Its tasks to await.
            fills: Its unmanaged fills, each done once those tasks are
                (drains of outputs its cores compute from them), settled
                after them so a sequence after its own on their channels (a
                merge's next member's) finds them finished and may reuse
                their descriptors: one issued with a token is awaited, one
                issued on a circuit without is freed, the drains proving it
                done. One riding a packet flow without a token is left
                unfreed, as no drain proves it done with several sources on
                its route, and so is one already awaited.
        """
        issued = [t for t in tasks if t is not None]
        tokened = [t for t in fills if t in self._tokened]
        proven = [t for t in fills if t in self._unawaited] if issued else []
        self._tokened.difference_update(tokened)
        self._unawaited.difference_update(proven)
        if self.group is not None:
            self._deferred += issued + tokened
            self._freeing.append((proven, issued))
            return
        for task in issued + tokened:
            task.await_()
            self.awaited(task)
        for task in proven:
            task.free(after=issued)
            self.awaited(task)

    def awaited(self, task: Task) -> None:
        """Free ``task``'s place on its channel, awaited here."""
        symbol = self._channel_of.pop(task, None)
        if symbol is not None:
            self.on_channel[symbol] -= 1

    def resolve(self, loc=None, ip=None, *, device=None, **options) -> None:
        self.declare(device)
        super().resolve(loc, ip, device=device, **options)

    def declare(self, device) -> None:
        """Its pins and buffers, at ``device`` scope ahead of the sequence.

        aie.iron names a shim channel by its route and places a buffer by
        the worker that reads it, and these have neither.
        """
        for symbol, end in self.pins.items():
            device.resolve_tile(end.tile)
            shim_dma_allocation(symbol, end.tile.op, end.direction, end.channel)
        for buffer in self.unplaced:
            device.resolve_tile(buffer.tile)
            buffer.resolve()

    def task_group(self) -> TaskGroup:
        """Return the group a sequence issues transfers in.

        A fused sequence's own while it runs, else a new one.
        """
        return TaskGroup() if self.group is None else self.group

    def finish(self, tg: TaskGroup) -> None:
        """Finish ``tg``, unless it is a fused sequence's, finished once every operator in it has issued."""
        if tg is not self.group:
            tg.finish()

    def run(self) -> None:
        if self.op.has_sequence_override():
            self.op.sequence(self)
            if self.group is None:
                self.issue_held([self])
            return
        tg = self.task_group()
        self.issue(tg)
        if self.group is None:
            self.issue_held([self])
        self.finish(tg)

    @staticmethod
    def issue_held(runtimes: Sequence[OperatorRuntime]) -> None:
        """Issue the rest of the transfers of ``runtimes`` past their channels' queues, one operand's lanes in turn.

        Each task once its channel's oldest completes.

        Every other transfer of theirs is issued by then, and each lane as far
        through its own as the others, so what a task waits on is in flight.

        Raises:
            NotImplementedError: Two operands' transfers are past their
                channels' queues, or one operand's lanes hold unequal shares
                of tasks past them: awaiting one's task could wait on data
                the other has not issued.
        """
        operands = sorted(
            {
                (type(runtime.op).__name__, k, name)
                for k, runtime in enumerate(runtimes)
                for _, name, *_ in runtime.held
            }
        )
        if len(operands) > 1:
            (a, i, x), (b, j, y) = operands[:2]
            raise NotImplementedError(
                f"cutting {a}.{x} (step {i} of its sequence) and {b}.{y} (step "
                f"{j}) each into more tasks than a channel's queue holds is not "
                f"built: awaiting one's task before the other's are issued can "
                f"wait on data not yet issued"
            )
        # Each channel's held tasks in order, the channels in turn.
        lanes: dict[tuple[int, str], list] = {}
        for runtime in runtimes:
            for symbol, _, fn, data, rest, common in runtime.held:
                lanes.setdefault((id(runtime), symbol), []).extend(
                    (runtime, symbol, fn, data, tap, common) for tap in rest
                )
        if len({len(tasks) for tasks in lanes.values()}) > 1:
            (a, i, x), *_ = operands
            raise NotImplementedError(
                f"cutting {a}.{x} (step {i}) into more tasks than a channel's "
                f"queue holds, its lanes holding unequal shares of them, is not "
                f"built: a core reading them in turn can wait on a lane's task "
                f"not yet issued"
            )
        for k in range(max((len(tasks) for tasks in lanes.values()), default=0)):
            for tasks in lanes.values():
                runtime, symbol, fn, data, tap, common = tasks[k]
                queue = runtime._queues[symbol]
                # A slot frees as its channel's oldest task of ours completes.
                oldest = queue.pop(0)
                oldest.await_()
                runtime.awaited(oldest)
                task = fn(data, tap=tap, **common)
                runtime._channel_of[task] = symbol
                runtime.on_channel[symbol] += 1
                queue.append(task)
        for runtime in runtimes:
            runtime.held = []

    def issue(self, tg: TaskGroup) -> None:
        """Fill every host input and drain every host output in ``tg``, each walk once a pass (``Operator.whole_passes``).

        The drains awaited when ``tg`` finishes; an on-chip operand's fill/drain emit
        nothing.

        Raises:
            NotImplementedError: A buffer moved whole again is bounded per call.
        """
        for verb, bufs in (("fill", self.op.inputs), ("drain", self.op.outputs)):
            for buf in bufs:
                passes = self.op.whole_passes(buf.name)
                for lane, tap, word, unit in buf.transfers(self.op.dev):
                    if passes > 1 and word is not None:
                        raise NotImplementedError(
                            f"{type(self.op).__name__}.{buf.name}: a buffer moved "
                            f"whole {passes} times a call, bounded per call, is not "
                            f"built yet"
                        )
                    walk = tap if passes == 1 else tap.repeat(passes)
                    if verb == "fill":
                        buf.fill(
                            walk,
                            lane=lane,
                            group=tg,
                            length_parameter=word,
                            length_unit=unit,
                        )
                    else:
                        buf.drain(
                            walk,
                            lane=lane,
                            group=tg,
                            wait=True,
                            length_parameter=word,
                            length_unit=unit,
                        )

    def transfer(
        self,
        verb: str,
        operand: Operand,
        tap: TensorAccessPattern | None,
        *,
        lane: int | None,
        group,
        wait: bool,
        source: Operand | None = None,
        offset_parameter: Value | None = None,
        length_parameter: Value | None = None,
        length_unit: int | None = None,
        repeat_parameter: Value | None = None,
        managed: bool = True,
    ):
        """``Operand.fill``/``drain`` (``verb``): ``source``'s (else ``operand``'s) ``tap``.

        Through ``lane`` of ``operand``'s stream, its per-call words a
        scratchpad parameter on a full ELF, the pattern's sizes and offset
        on an xclbin.
        """
        if lane is None:
            if operand.lanes != 1:
                raise ValueError(f"{operand.name} is per-{operand.lanes}; name a lane")
            lane = 0
        if operand.name in self.skipped or (
            self.only is not None and operand.name not in self.only
        ):
            return None  # issued in the phase before (``Fusion.hoisted``)
        buffer = operand if source is None else source
        tap = buffer.tap if tap is None else tap
        # Its data, ``source``'s too, moved through a dissolved step's walk of
        # another buffer, at its offset.
        if buffer.through is not None:
            far, word = buffer.through
            # Through its own buffer whole, only the walk's offset is the walk's.
            if far == TensorAccessPattern.full(far.tensor_dims):
                conflicting = [offset_parameter] if word is not None else []
            else:
                conflicting = [offset_parameter, length_parameter, repeat_parameter]
            if any(v is not None for v in conflicting):
                raise NotImplementedError(
                    f"{type(self.op).__name__}.{buffer.name}: a transfer offset, "
                    f"sized or repeated per call, moved through a dissolved step's "
                    f"view, is not built yet"
                )
            tap = buffer.land(tap, buffer.through)
            if word is not None:
                offset_parameter = word
        laid = {name: (layout, shape) for name, layout, shape in self.op.relaid}
        if buffer.name in laid:
            # Placed per call, the word the host writes is the place so laid out
            # (``Recording.laid``); sized per call, the walk's outermost units
            # stay outermost, which the length search below holds it to.
            layout, shape = laid[buffer.name]
            place = np.empty(prod(shape), dtype=np.int64)
            place[layout.arrangement(shape)] = np.arange(prod(shape))
            tap = laid_out(tap, place, buffer.nbytes // buffer.elements)
            if repeat_parameter is not None or (
                offset_parameter is not None and tap.offset
            ):
                raise NotImplementedError(
                    f"{type(self.op).__name__}.{buffer.name}: a walk of a state laid "
                    f"out otherwise, repeated per call or placed per call from other "
                    f"than its start, is not built yet"
                )
        streams = lane_streams.get()
        if streams is not None and operand.name in streams:
            streams[operand.name].append(
                (
                    lane,
                    buffer.name,
                    tap,
                    (offset_parameter, length_parameter, repeat_parameter)
                    != (None,) * 3,
                )
            )
        if operand.resident is not None:
            if buffer is not operand:
                raise NotImplementedError(
                    f"{type(self.op).__name__}.{operand.name}: its lanes also "
                    f"carry {buffer.name}, which keeping {operand.name} on chip "
                    f"would freeze"
                )
            return None  # a memtile sends it (``Operand.resident``)
        # A sequence naming its own lanes, not the host lanes a drain or fill
        # join folds them into (``Operand.transfers``), names one past them.
        if (operand.drain_join > 1 or operand.fill_join > 1) and lane >= len(
            operand.handles
        ):
            raise NotImplementedError(
                f"{type(self.op).__name__}.{operand.name}: its sequence moves its "
                f"lane {lane} itself, which lanes joined in a memtile into "
                f"{len(operand.handles)} host lanes (a drain or fill join) do not "
                f"take yet"
            )
        handle = operand.handles[lane]
        pinned = isinstance(handle, DmaEndpoint)
        symbol = f"{operand.name}_{lane}"
        fn = (
            functools.partial(emit_shim_transfer, symbol)
            if pinned
            else getattr(handle, verb)
        )
        for value in (offset_parameter, length_parameter, repeat_parameter):
            if value is None:
                continue
            if not isinstance(value, Value):
                raise TypeError(
                    f"a per-call parameter is a value member (self.count), "
                    f"got {value!r}"
                )
            if value.param is None:
                raise ValueError(
                    f"{value.name} has no device parameter: it is not per call "
                    f"here (Value.per_call), or the build has not created it yet"
                )
        if length_parameter is not None and length_parameter.dispatch:
            raise ValueError(
                f"{length_parameter.name} is a DispatchTime value; a per-call "
                f"length is a scratchpad word patched into the descriptor"
            )
        _, sizes, strides = shim_dims(tap)
        # Read before a per-call size or repeat is patched in below, so still concrete.
        static_sizes, static_strides = concrete(sizes, tap), concrete(strides, tap)
        dim = scale = None
        if length_parameter is not None:
            assert length_unit is not None, "length_unit accompanies length_parameter"
            # A patched descriptor's length ends at its outermost dimension
            # below the iteration; an xclbin's stream, regenerated per call,
            # sizes any dimension of length_unit-element units, but a walk of
            # a state laid out otherwise only its outermost: the dimensions
            # above would cut the units the layout spreads over them.
            patched = length_parameter.ssa is None
            outermost = patched or buffer.name in laid
            dim = next(
                (
                    d
                    for d in range(1, 4)
                    if (prod(static_sizes[1:d]) == 1 or not outermost)
                    and prod(static_sizes[d + 1 :]) == length_unit
                ),
                None,
            )
            if (
                dim is None
                and prod(static_sizes[1:3]) == 1
                and static_sizes[3] % length_unit == 0
            ):
                # One linear run, whose length counts its elements: units of them.
                dim, scale = 3, length_unit
            if dim is None and buffer.name in laid:
                raise NotImplementedError(
                    f"{type(self.op).__name__}.{buffer.name}: {tap}, a walk of a "
                    f"state laid out otherwise, sized per call in {length_unit}-"
                    f"element units, keeps no dimension of them outermost"
                )
            if dim is None:
                raise DescriptorRefused(
                    f"{type(self.op).__name__}.{buffer.name}: {tap} has no "
                    f"descriptor dimension of {length_unit}-element units"
                    + (" below the iteration, outermost" if outermost else "")
                )
        data = self._tensors[buffer.name]
        # Invariant: every host drain is awaited and each input is consumed before the last output leaves, so that await proves the fills done.
        # A hoisted fill's phase holds none of its member's drains to prove it.
        settled = (
            not managed
            and verb == "fill"
            and not wait
            and (
                self.only is not None
                or (
                    self.await_fills
                    and not any(b.drains and not b.on_chip for b in self.op.buffers)
                )
            )
        )
        common: dict[str, Any]
        if pinned and managed:
            # The image's memtiles hold depth objects: past that, wait for the oldest.
            queue = self._queues.setdefault(symbol, [])
            if len(queue) == operand.depth:
                oldest = queue.pop(0)
                oldest.await_()
                self.awaited(oldest)
            common = dict(wait=True, managed=False)
        elif managed:
            # No drain's progress proves a packet flow's fill done (its route
            # has several sources), so it is awaited before its descriptor
            # is freed for reuse.
            waited = wait or (verb == "fill" and (self.await_fills or operand.packeted))
            common = dict(wait=waited, group=group)
        else:
            if group is not None:
                raise ValueError("an unmanaged transfer joins no group")
            common = dict(wait=wait or settled, managed=False)
        common["burst_length"] = self.burst_length
        listening = sized_transfers.get()
        sized = length_parameter is not None or repeat_parameter is not None
        # A lane routed as a flow of its own (no object fifo) is no fifo's to size.
        if listening is not None and sized and isinstance(handle, ObjectFifoHandle):
            # The descriptor's iterations, each a run of everything below
            # them; a per-call length patches dimension ``dim`` of that run.
            listening.append(
                SizedTransfer(
                    handle.object_fifo,
                    length_parameter,
                    (
                        prod(static_sizes[1:dim]) * (length_unit or 1)
                        if dim is not None
                        else 0
                    ),
                    repeat_parameter,
                    prod(static_sizes[1:]),
                    static_sizes[0],
                )
            )
        on_channel = self.on_channel.get(symbol, 0)
        device = self.op.array_device()
        assert device is not None, "a built operator's device is bound"
        depth = get_target_model(device.resolve()).get_dma_task_queue_depth()
        # Tasks in flight at the queue's depth or past it hold nothing back:
        # the transfer builds as it does uncapped.
        capped = 0 < self.transfers_in_flight < depth
        cuts = self.transfer_bytes or self.transfer_chunks > 1
        if (cuts or capped) and not pinned:
            # Cut into tasks, every task on a lane's channel is this runtime's,
            # awaited at the sequence's end (``await_queues``), none the
            # caller's: at most the queue's depth issued, the rest of the
            # channel's tasks held, in order, past every other transfer.
            if capped:
                depth = self.transfers_in_flight
            holding = any(h[0] == symbol for h in self.held)
            if (offset_parameter, length_parameter, repeat_parameter) != (None,) * 3:
                if holding or on_channel >= depth:
                    raise NotImplementedError(
                        f"{type(self.op).__name__}.{buffer.name}: a transfer placed "
                        f"or sized per call behind {on_channel} tasks on its channel, "
                        f"its queue's depth ({depth}), is not built yet"
                    )
            else:
                moved = prod(n for n in tap.sizes if isinstance(n, int))
                if self.transfer_bytes:
                    chunks = chunked(tap, buffer, operand, self.transfer_bytes)
                elif (
                    self.transfer_chunks > 1
                    and moved % (self.transfer_chunks * prod(operand.obj_shape)) == 0
                ):
                    each = moved // self.transfer_chunks
                    chunks = chunked(
                        tap, buffer, operand, each * buffer.nbytes // buffer.elements
                    )
                else:
                    # Uncut, or objects the chunks do not divide (one vector
                    # every chunk reads): whole, in its turn on the channel.
                    chunks = [tap]
                queue = self._queues.setdefault(symbol, [])
                free = 0 if holding else max(depth - on_channel, 0)
                tasks = dict(common, wait=True, managed=False)
                tasks.pop("group", None)
                issued = [fn(data, tap=t, **tasks) for t in chunks[:free]]
                for task in issued:
                    self._channel_of[task] = symbol
                queue += issued
                self.on_channel[symbol] = on_channel + len(issued)
                if len(chunks) > free:
                    if not queue:
                        raise NotImplementedError(
                            f"{type(self.op).__name__}.{buffer.name}: its channel "
                            f"holds {on_channel} tasks, its queue's depth, none of "
                            f"them cut, before a transfer cut into tasks; issuing "
                            f"that is not built yet"
                        )
                    if self.group is None and self.op.has_sequence_override():
                        # Its own sequence may await inline, before the rest issues.
                        raise NotImplementedError(
                            f"{type(self.op).__name__}.{buffer.name}: an "
                            f"operator's own sequence, run alone, putting more "
                            f"tasks on a channel than it keeps in flight ({depth}) "
                            f"is not built yet"
                        )
                    self.held.append(
                        (symbol, operand.name, fn, data, chunks[free:], tasks)
                    )
                return None
        self.on_channel[symbol] = on_channel + 1
        # A per-call size lands in one descriptor's length, a repeat count in
        # its push; an offset patches every split piece.
        per_call = length_parameter is not None or repeat_parameter is not None
        if per_call and not buffer.fits(tap, self.op.dev):
            raise DescriptorRefused(
                f"{type(self.op).__name__}.{buffer.name}: {tap} moves by a per-call "
                f"size, so it must fit one buffer descriptor, and does not"
            )
        dynamic = any(
            v is not None and v.ssa is not None
            for v in (offset_parameter, length_parameter, repeat_parameter)
        )
        if not dynamic:
            task = fn(
                data,
                tap=tap,
                offset_parameter=(
                    None if offset_parameter is None else offset_parameter.param
                ),
                length_parameter=(
                    None if length_parameter is None else length_parameter.param
                ),
                length_unit=None if length_parameter is None else length_unit,
                repeat_parameter=(
                    None if repeat_parameter is None else repeat_parameter.param
                ),
                **common,
            )
            self._channel_of[task] = symbol
            if pinned and managed:
                queue.append(task)
            if settled:
                self.await_tasks([task])
            elif not managed and verb == "fill" and common["wait"]:
                self._tokened.add(task)
            elif not managed and verb == "fill" and not operand.packeted:
                self._unawaited.add(task)
            return task
        if dim is not None:
            # dim is set only inside the length_parameter is not None branch above.
            assert length_parameter is not None
            # A unit dimension's stride is normalised to 0, which a dynamic
            # size may not have; its count never passes 1, so the stride the
            # next block would have moves the same bytes.
            if sizes[dim] == 1 and strides[dim] == 0:
                # dim's own size and stride are patched below, but nothing past
                # it, which stays concrete.
                inner = zip(static_sizes[dim + 1 :], static_strides[dim + 1 :])
                strides[dim] = max(n * stride for n, stride in inner)
            sizes[dim] = length_parameter.ssa
            if scale is not None:
                sizes[dim] = arith.muli(
                    length_parameter.ssa,
                    arith.constant(scale, IntegerType.get_signless(32)),
                )
        if repeat_parameter is not None:
            sizes[0] = repeat_parameter.ssa + arith.constant(
                1, IntegerType.get_signless(32)
            )
        offset: Any = tap.offset
        if offset_parameter is not None and offset_parameter.ssa is not None:
            offset = offset_parameter.ssa
            if tap.offset:
                offset = offset + arith.constant(
                    concrete((tap.offset,), tap)[0], IntegerType.get_signless(32)
                )
        task = fn(
            data,
            tap=TensorAccessPattern(tap.tensor_dims, offset, sizes, strides),
            **common,
        )
        self._channel_of[task] = symbol
        if pinned and managed:
            queue.append(task)
        if settled:
            self.await_tasks([task])
        elif not managed and verb == "fill" and common["wait"]:
            self._tokened.add(task)
        elif not managed and verb == "fill" and not operand.packeted:
            self._unawaited.add(task)
        return task

    def data(self, buffer: Operand):
        return self._tensors[buffer.name]

    def preamble(self, opened: bool = True, **values) -> None:
        """Write each core's runtime parameters, the parameter sync, then each core's barrier, before any DMA.

        A shipped image's parameter blocks (``buffers``) get the residents'
        words in declaration order, for its sequence to release. An
        ``own_preamble`` operator's sequence calls it, ``values`` overriding
        residents.

        Args:
            opened: Open the barriers too; else ``open_barriers`` does, so
                steps sharing a core's barrier (``compose.share``) write all
                their words before any opens.
            values: Residents' words, by name, in place of their own.

        Raises:
            ValueError: ``values`` names no resident of the operator, or a
                parameter block holds another number of words.
        """
        op = self.op
        residents = op.residents
        unknown = set(values) - set(residents)
        if unknown:
            raise ValueError(
                f"{type(op).__name__} has no resident {sorted(unknown)} to override"
            )
        # Without a scratchpad, a per-call word a core reads is the dispatch-time scalar.
        words = {v.name: v.ssa for v in op.values if not v.in_scratchpad}
        words.update(residents, **values)
        for rtp in self.built.rtps:
            rtp.write(words)
        block = []
        for word in (words[name] for name in residents):
            block += word if isinstance(word, (list, tuple)) else [word]
        for buffer in self.unplaced if op.external is not None else ():
            if len(block) != prod(buffer.shape):
                raise ValueError(
                    f"{type(op).__name__}'s parameter block holds "
                    f"{prod(buffer.shape)} words; its residents are {len(block)}"
                )
            for i, word in enumerate(block):
                buffer[i] = word
        if any(value.in_scratchpad for value in op.values):
            sync_parameters()
        if opened:
            self.open_barriers()

    def open_barriers(self) -> None:
        """Open each core's barrier this step's words are read behind, once every word is written."""
        for rtp in self.built.rtps:
            if rtp.barrier is not None:
                rtp.barrier.set(1)


class SplicedRuntime(OperatorRuntime):
    """A spliced step's sequence: each core's stage takes its runtime parameters, then the step's own host transfers.

    Args:
        op: The step, its host operands moving along its producer's lanes.
        built: The step's build, which makes nothing of its own.
        stages: Each stage's sequence, whose preamble alone runs.
        name: The sequence's symbol; the Program names it when None.
    """

    def __init__(
        self,
        op: Operator,
        built: Built,
        stages: Sequence[OperatorRuntime],
        name: str | None = None,
    ) -> None:
        super().__init__(op, built, name=name)
        self.stages = list(stages)

    def preamble(self, opened: bool = True, **values) -> None:
        """Write the step's own parameters, then each stage's."""
        super().preamble(opened, **values)
        for stage in self.stages:
            stage.preamble(opened)

    def open_barriers(self) -> None:
        """Open the step's own barriers, then each stage's."""
        super().open_barriers()
        for stage in self.stages:
            stage.open_barriers()


class OtherPhase(Runtime):
    """A step another phase of a fusion runs, in a phase's sequence: its host buffers and per-call values, taken and left alone.

    Each phase's sequence takes every step's host buffers and per-call
    values, so the phases take one argument list, as the entries of an
    xclbin do: one kernel, whose every stream reads the same arguments.

    Args:
        op: The step's resolved operator, its array built.
    """

    def __init__(self, op: Operator) -> None:
        super().__init__(
            self.body,
            [
                *(b.flat_type for b in op.buffers if not b.on_chip),
                *(v.param for v in op.values),
            ],
        )

    def body(self, *args) -> None:
        """Run nothing: the step's own phase runs it."""


class MergedRuntime(Runtime):
    """Operator runtimes run back to back as one sequence (``Runtime.merge``).

    Declaring each array's pins and buffers once. A step another phase runs
    (``OtherPhase``) only takes its arguments.
    """

    runtimes: list[OperatorRuntime]

    @classmethod
    def merge(
        cls,
        runtimes: Sequence[Runtime],
        name: str | None = None,
        run: Callable[[Sequence[tuple[Runtime, tuple]]], None] | None = None,
    ) -> MergedRuntime:
        # Runtime.merge() builds cls(...), so this is really a MergedRuntime;
        # its own declared return type is the non-generic base.
        merged = cast(MergedRuntime, super().merge(runtimes, name, run))
        checked: list[OperatorRuntime] = []
        for runtime in runtimes:
            if isinstance(runtime, OtherPhase):
                continue
            assert isinstance(
                runtime, OperatorRuntime
            ), "MergedRuntime merges OperatorRuntime steps"
            checked.append(runtime)
        merged.runtimes = checked
        return merged

    @classmethod
    def fuse(
        cls,
        runtimes,
        name=None,
        await_fills: bool = False,
        burst_length: int = 0,
        transfer_bytes: int = 0,
        transfer_chunks: int = 1,
        transfers_in_flight: int = 0,
    ) -> MergedRuntime:
        """Operator runtimes whose streams meet on-chip, as one sequence.

        Each writes its words, then each opens its barriers (a barrier one core's
        steps share opens once all of theirs are written), then all their
        transfers go in one task group that finishes once (``task_group``), since an
        operator's input completes only once a later operator drains; one whose
        sequence reserves its shims' descriptor ids (``Operator.programs_shims``)
        runs first, before another's task holds one, as a reservation needs. With
        ``await_fills`` (a phase of a phased fusion) the
        group awaits the fills as well as the drains, so the next phase's sequence,
        which may take the same shim channels and descriptors, runs once they are done.
        Every transfer takes ``burst_length`` bytes a burst and is cut into
        tasks of ``transfer_bytes``, or into ``transfer_chunks`` tasks, and
        keeps ``transfers_in_flight`` tasks in flight a channel; 0 (1 chunk)
        leaves each operator's own (``Operator.burst_length``,
        ``Operator.transfer_bytes``, ``Operator.transfer_chunks``,
        ``Operator.transfers_in_flight``). The one
        transfer whose tasks pass its channel's queue finishes issuing once
        every member has issued (``OperatorRuntime.issue_held``).
        An unmanaged fill (a sequence an operator writes itself, GEMV's) is never freed,
        so its descriptors are never reused within the sequence; its channel's next
        tasks queue behind it, and ``compose.phases`` keeps every member a phase feeds
        able to finish without the next phase. So a phase's member none of whose
        outputs reaches the host, whose awaited drains would otherwise prove its
        unmanaged fills done, awaits them too (``OperatorRuntime.transfer``): on an
        xclbin the next phase is its own entry and dispatch, numbering descriptors from
        0, and in a full ELF a sequence ``aiex.run`` calls must finish using its
        channels before it returns.
        """

        def run(calls) -> None:
            calls = [(r, args) for r, args in calls if isinstance(r, OperatorRuntime)]
            for runtime, args in calls:
                runtime.take(*args)
                token = active_runtime.set(runtime)
                try:
                    # A member's hoisted fills alone write none of its words.
                    if not runtime.op.own_preamble and runtime.only is None:
                        runtime.preamble(opened=False)
                finally:
                    active_runtime.reset(token)
            for runtime, _ in calls:
                if not runtime.op.own_preamble and runtime.only is None:
                    runtime.open_barriers()
            tg = TaskGroup()
            for runtime, _ in sorted(
                calls, key=lambda call: not call[0].op.programs_shims
            ):
                token = active_runtime.set(runtime)
                runtime.group = tg
                runtime.await_fills = await_fills
                runtime.burst_length = burst_length or runtime.op.burst_length
                runtime.transfer_bytes = transfer_bytes or runtime.op.transfer_bytes
                runtime.transfer_chunks = (
                    transfer_chunks
                    if transfer_chunks != 1
                    else runtime.op.transfer_chunks
                )
                runtime.transfers_in_flight = (
                    transfers_in_flight or runtime.op.transfers_in_flight
                )
                try:
                    runtime.run()
                finally:
                    runtime.group = None
                    runtime.await_fills = False
                    runtime.burst_length = runtime.op.burst_length
                    runtime.transfer_bytes = runtime.op.transfer_bytes
                    runtime.transfer_chunks = runtime.op.transfer_chunks
                    runtime.transfers_in_flight = runtime.op.transfers_in_flight
                    active_runtime.reset(token)
            OperatorRuntime.issue_held([runtime for runtime, _ in calls])
            tg.finish()
            for runtime, _ in calls:
                runtime.await_queues()

        return cls.merge(runtimes, name, run)

    def resolve(self, loc=None, ip=None, *, device=None, **options) -> None:
        # Steps of one design share its array: one runtime declares it, in
        # the phase that runs the step, not one only hoisting its fills.
        for runtime in {id(r.op): r for r in self.runtimes if r.only is None}.values():
            runtime.declare(device)
        super().resolve(loc, ip, device=device, **options)
