# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""An operator's operands: the host buffers it is called with.

Each with an ``obj_shape=`` is its own stream into the array.
"""

from __future__ import annotations

import dataclasses
import itertools
import math
from collections import Counter
from collections.abc import Mapping, Sequence
from contextvars import ContextVar
from typing import TYPE_CHECKING, Any, get_args

import numpy as np
from aie.dialects.aie import (
    AIETileType,
    DMAChannelDir,
    ObjectFifoSegmentOp,
    WireBundle,
    get_target_model,
)
from aie.helpers.npdtypes import (
    np_ndarray_type_get_dtype,
    np_ndarray_type_get_shape,
)
from aie.helpers.taplib import TensorAccessPattern
from aie.iron import (
    DmaEndpoint,
    ObjectFifo,
    Packet,
    Port,
    Resident,
    TaskGroup,
    Transport,
)
from aie.iron.dataflow.endpoint import ObjectFifoEndpoint
from aie.iron.dataflow.objectfifo import ObjectFifoLink
from aie.iron.device import AnyMemTile, Device, Tile
from aie.utils import bfp, coded
from aie.utils.compile.jit.operator import Unresolvable
from aie.utils.compile.jit.params import OperatorParam, PerCallMember, Select, resolve
from ml_dtypes import bfloat16

from .value import ExtentWord, Value

if TYPE_CHECKING:
    from ..design import OperatorRuntime
    from .operator import Operator

# Whether the dialect fills an out-of-order join source's slot of several of
# its objects one segment an object, all on the first's lock pair.
JOIN_PIECES = "locksOf" in vars(ObjectFifoSegmentOp)

# The OperatorRuntime whose sequence body is running, which fill/drain emit through.
active_runtime: ContextVar[OperatorRuntime | None] = ContextVar(
    "active_runtime", default=None
)


@dataclasses.dataclass(frozen=True)
class SizedTransfer:
    """A transfer a sequence sizes per call (``OperatorRuntime.transfer``), on its lane's fifo.

    It moves its descriptor's iterations, ``repeat`` + 1 where a per-call
    repeat count sets them (else ``iterations``), each ``length`` x
    ``unit`` elements where a per-call length sizes it (else ``run``).
    """

    fifo: Any
    length: Value | None
    unit: int
    repeat: Value | None
    run: int
    iterations: int

    def elements(self, words: Mapping[str, int]) -> int | None:
        """Return the elements it moves at ``words``, by symbol; None where it reads a value they do not give."""
        if any(
            v is not None and v.symbol not in words for v in (self.length, self.repeat)
        ):
            return None
        iterations = (
            self.iterations if self.repeat is None else words[self.repeat.symbol] + 1
        )
        run = self.run if self.length is None else words[self.length.symbol] * self.unit
        return iterations * run


# Where an analysis keeps each transfer a sequence sizes per call, in issue
# order (``SizedTransfer``); None where none listens.
sized_transfers: ContextVar[list[SizedTransfer] | None] = ContextVar(
    "sized_transfers", default=None
)
# Where a build keeps what a sequence sends on each named operand's lanes, in
# issue order: the lane, the buffer it reads, its walk, and whether a per-call
# value places, sizes or repeats it (``OperatorRuntime.transfer``); None
# where none listens.
lane_streams: ContextVar[
    dict[str, list[tuple[int, str, TensorAccessPattern, bool]]] | None
] = ContextVar("lane_streams", default=None)


@dataclasses.dataclass
class Join:
    """How each lane of an output is joined in a memtile from per-core fifos, which the build's cores write.

    Attributes:
        offsets: Each core's offset in a lane's object, in elements.
        obj_types: Each core's object type.
        depths: Each core fifo's depth.
        tiles: Each lane's memtile.
        walk: How the lane's fifo walks each core's slot (its ``to_stream``),
            which ``Operand.fifos`` fills in.
        from_streams: Each core's walk of its stream into its place in the
            lane's object (a layout the memtile restores); None for none.
    """

    offsets: list[int]
    obj_types: list[Any]
    depths: list[int]
    tiles: list[Any]
    walk: TensorAccessPattern | None = None
    from_streams: list[Any] | None = None

    @property
    def core_walk(self) -> TensorAccessPattern | None:
        """The walk each core's own fifo moves its slot by, as the lane's fifo moves it, or None.

        The lane's ``walk`` where it walks one slot, as a join's fifo walks
        each in turn; else none, the slot read in order.
        """
        sizes = {math.prod(np_ndarray_type_get_shape(t)) for t in self.obj_types}
        if self.walk is None or {math.prod(self.walk.tensor_dims)} != sizes:
            return None
        return self.walk

    def core_streams(self, streams: Sequence[np.ndarray], obj: int) -> list[np.ndarray]:
        """Return the elements each core moves, in order, given each lane's (``streams``) in objects of ``obj``.

        The lane's fifo moves each object as its ``walk`` reads it: slot by
        slot in the cores' order where it walks one slot, across the object
        where it walks a whole one, else each slot in order. A core's own
        fifo moves its slot as ``core_walk`` reads it, so a core moves the
        elements at the places its slot's elements take in the lane's
        stream. Cores are numbered lane by lane, as an output's
        ``core_fifos``.

        Raises:
            NotImplementedError: The slots do not cover an object once, the
                walk reads neither one slot nor a whole object, or the join
                restores a layout its cores write (``from_streams``).
        """
        if self.from_streams is not None:
            raise NotImplementedError(
                "a restage held in L1 of cores whose join restores the layout "
                "their objects are written in (from_streams) is not built yet: "
                "each core's elements are in that layout, which no core's walk "
                "reads"
            )
        sizes = [math.prod(np_ndarray_type_get_shape(t)) for t in self.obj_types]
        index = np.arange(obj)
        slots = [at + np.arange(size) for at, size in zip(self.offsets, sizes)]
        walk = self.core_walk
        if walk is not None:
            read = [
                at + walk.gather(np.arange(size))
                for at, size in zip(self.offsets, sizes)
            ]
            emitted = np.concatenate(read)
        elif self.walk is not None and math.prod(self.walk.tensor_dims) == obj:
            read, emitted = slots, self.walk.gather(index)
        elif self.walk is None:
            read = slots
            emitted = np.concatenate(slots)
        else:
            raise NotImplementedError(
                f"a join of slots {sizes} in objects of {obj} whose lane walks "
                f"{self.walk}, neither one slot nor an object: a restage held in "
                f"L1 of its cores is not built yet"
            )
        if not np.array_equal(np.sort(np.concatenate(slots)), index) or not (
            np.array_equal(np.sort(emitted), index)
        ):
            raise NotImplementedError(
                f"a join at offsets {self.offsets} of slots {sizes} in objects of "
                f"{obj}: a restage held in L1 of cores whose slots do not cover an "
                f"object once is not built yet"
            )
        # Each place of an object, by where the lane's stream moves it.
        place = np.empty(obj, dtype=np.int64)
        place[emitted] = index
        return [
            stream.reshape(-1, obj)[:, place[positions]].reshape(-1)
            for stream in streams
            for positions in read
        ]


class Operand:
    """An operand as one operator holds it (``op.x``).

    The resolved ``In``, ``Out`` or ``InOut``, read through on use (a shape may follow a
    tunable), and its bound ``lane_handles``. An ``InOut`` keeps what its stream does
    not drain. ``lane_fifos`` holds the fifos ``fifos()`` made for each lane, kept past
    binding so another reader can add more ends to one already bound.

    A fed input reads ``fed_from``'s lanes (or one fifo's, a lane source), or ``staged`` fifos where ``Staging``
    restaged them; an output lists every input it ``feeds``, and one that
    ``keeps_host`` drains to the host too, its inputs reading ends of their own.
    Where a composition chose an edge's depth, which names the edge's reading
    end, ``chosen_depth`` holds it: on a fed input, the depth of the end it
    reads through; on an output, that of the end its lanes bind for their
    first on-chip reader (spliced, each core's fifo); on an input the
    cascade fills, its fifos' own. Where none is chosen, ``least_depth``
    holds the dataflow analysis's least for the same end: it is read no
    shallower, nor, as a later reader, deeper than the lane's own depth
    asks (``reader``).
    An output and the input it carries to over the cascade each hold the
    other as ``cascade`` (``cascade_to``). An output whose lanes are each
    joined in a memtile from its cores' fifos holds the ``join``, and each
    lane's ``core_fifos``, those its build's cores write. Where a
    composition ``splices`` a stage into it, those are fifos of the cores'
    own, and the stage's outputs write the join (``join_from``), each
    holding the output ``into`` which it writes; the stage's host operands
    move ``along`` that output's lanes, in its host order. Where a restage
    held in L1 reads them instead (``restaged_by``, its reader), each walks
    its objects as the lane does (``Join.core_streams``) and its reader
    takes its slot of a round whole (``Staging``'s ``cores``), as planned
    off the output as the host sees it (``as_host``: this one is its cores'
    view, ``Operator.layout``). An output drained
    only to the host whose ``drain_join`` is above one joins each run of that
    many lanes in a memtile into one host lane (``joined_drains``), so it
    takes fewer of the shim's receiving channels; an input filled only from
    the host whose ``fill_join`` is above one takes each run of that many
    lanes off one host lane a memtile splits (``joined_fills``), so it takes
    fewer of the shim's sending channels. An output whose first
    on-chip reader takes other objects than its own, either a whole number
    of the other, ``delivers`` that reader's object type: each lane's fifo
    sends its own objects and its reader receives its own (the dialect's
    asymmetric fifo). An operand whose ends share their core's channel with
    other fifos' holds each lane's ``shared_depths`` in its pool, a call's
    objects at least, so no packet on the channel waits on a full pool while
    its core waits on another fifo: an input, filled by the host or fed by
    another core or a memtile, arrives through a memtile that forwards it
    out of order onto the core's input channel 0 (``arrive_out_of_order``),
    and an output leaves the core's output
    channel 0 as a packet flow, each object pushed as the core releases it,
    its readers' pools a call deep too.
    An input restaged in L1 with ``shared_pieces`` sends the pieces leaving
    each source lane's core on that core's one output channel
    (``Staging.sent``). An output's ``out_of_order_lanes`` each ride an
    out-of-order packet flow, read on one input channel of the tile a held
    restage joins them on (``Staging.whole_joined``); ``rearmed``, every join
    they reach has no core of its own and is re-armed every call.
    An operand of a step that passes through, held in L1
    beside a neighbour that computes, is ``dissolved``: the neighbour's DMA
    moves its buffer, and it moves nothing itself (``Fusion.dissolved``); the
    neighbour's operand moves ``through`` the walk of that buffer the step
    took and the per-call value offsetting it (``Operator.moved_through``);
    an output the host drains at a dissolved edge's chosen depth builds its
    lanes' fifos ``drain_depth`` deep.
    An output whose on-chip readers walk its stream into their objects (a
    stage joined at a ``Join``'s ``from_streams``) is ``walked`` that way. A
    spliced output's ``pass_objects`` are the objects a lane moves in a
    call, which each core fifo holds its share of. An input ``resident`` on
    chip (``Operator.resident``) holds the symbol its lanes' data is kept
    by, each lane's elements a call and the column of the memtile each lane
    is pinned to (none: the placer's choice): each lane is a memtile sending
    what an earlier configuration left there, again each call, rather than
    a host fill. An input ``pooled`` takes each lane's call into a memtile
    pool that many objects deep (a call's), which forwards it to the lane's
    core: its fill completes without the core reading, so a phase before its
    reader's may issue it (``Fusion.hoisted``).
    """

    def __init__(self, member: Any, op: Operator) -> None:
        self.op = op
        self.lane_handles: list[Any] = []
        self.lane_fifos: list[Any] = []
        self.fed_from: Operand | ObjectFifo | None = None
        self.staged: list[ObjectFifo] | None = None
        self.restage: Staging | None = None
        self.feeds: list[Operand] = []
        self.keeps_host = False
        # Its host transfers ride packet flows, sharing the shim's channels; a
        # held restage's pieces into a join share the joining core's.
        self.packeted = False
        # Each lane's shim column and sending channel where its fills over
        # packets are spread apart (``compose.coupled_fills``).
        self.spread: list[tuple[int, int]] | None = None
        self.shared_depths: list[int] | None = None
        self.shared_pieces = False
        # Its lanes built, by any call, on given tiles or joined at a memtile
        # (``fifos``): none shares its core's channel a call deep.
        self.formed = False
        # The ends each lane gives the cores reading it, where its lanes are
        # built with several (``fifos``' ``readers``): a broadcast, whose
        # readers may each share their channel a call deep.
        self.readers: int | None = None
        self.chosen_depth: int | None = None
        self.dissolved = False
        self.through: tuple[TensorAccessPattern, Value | None] | None = None
        self.drain_depth: int | None = None
        self.least_depth: int | None = None
        self.cascade: Operand | None = None
        self.join: Join | None = None
        self.core_fifos: list[list[ObjectFifo]] = []
        self.splices = False
        self.restaged_by: Operand | None = None
        self.as_host: Operand | None = None
        self.along: Operand | None = None
        self.into: Operand | None = None
        self.read_lanes: set[int] = set()
        self.drain_join = 1
        self.fill_join = 1
        self.delivers: type[np.ndarray] | None = None
        self.out_of_order_lanes: frozenset[int] = frozenset()
        self.rearmed = False
        self.walked: Any = None
        self.pass_objects: int | None = None
        self.resident: tuple[str, tuple[int, ...], tuple[int, ...]] | None = None
        self.pooled: list[int] | None = None
        self._decl = member.of(op)

    def __getattr__(self, name: str) -> Any:
        if name.startswith("_"):  # unset while a copy is made
            raise AttributeError(name)
        prop = vars(Operand).get(name)
        if isinstance(prop, property):
            # One of this class's properties raised: raise its error again,
            # not the declaration's lacking the name.
            return prop.__get__(self)
        return getattr(self._decl, name)

    role = property(lambda self: type(self._decl))

    @property
    def lanes(self) -> int:
        return self._decl.lanes if self.along is None else self.along.lanes

    @property
    def tap(self) -> TensorAccessPattern:
        return TensorAccessPattern.full((self.elements,))

    @property
    def view(self) -> TensorAccessPattern | None:
        """The walk of a wider host buffer this operand reads, where its step reads a view of one (``Operator.accept_views``).

        None for the operand as declared, and for an operator that copies
        views, whose operands are their buffers.
        """
        if type(self.op).copies_views:
            return None
        views = self.views
        return views[0] if views else None

    @property
    def views(self) -> tuple[TensorAccessPattern, ...]:
        """Each walk of its host buffer its step takes, where its operator accepts a view there.

        A copy's too (``Operator.accept_views``); none for the whole buffer.
        """
        cls = type(self.op)
        names = [m.name for m in cls.declaration.operands]
        at = names.index(self.name)
        view = (
            vars(self.op)[cls.accept_views[at][0]]
            if at < len(cls.accept_views)
            else None
        )
        return () if view is None else view if isinstance(view, tuple) else (view,)

    @property
    def shape(self) -> tuple[int, ...]:
        """What moves: the declared shape, or a view's host buffer's."""
        view = self.view
        return (
            tuple(self._decl.shape)
            if view is None
            else concrete(view.tensor_dims, view)
        )

    @property
    def elements(self) -> int:
        return self._decl.elements if self.view is None else math.prod(self.shape)

    @property
    def nbytes(self) -> int:
        # np.dtype() raises on the block-float marker class.
        return self.elements * bfp.itemsize(self.dtype)

    # numpy has no block-float dtype: the host sees bytes where the array counts blocks.
    @property
    def host_shape(self) -> tuple[int, ...]:
        return (self.nbytes,) if bfp.is_bfp(self.dtype) else tuple(self.shape)

    @property
    def host_dtype(self):
        return np.uint8 if bfp.is_bfp(self.dtype) else self.dtype

    def device_form(self, value: np.ndarray) -> np.ndarray:
        """``value``, this operand's logical tensor, as its host buffer holds it.

        A coded operand's rows encoded, any other as it is.

        Raises:
            ValueError: A row holds more exceptions than the capacity.
        """
        if not self.coded:
            return value
        return coded.encode_rows(np.asarray(value, bfloat16), self.capacity)

    def logical_form(self, data: np.ndarray) -> np.ndarray:
        """Return ``data``, this operand's host buffer, as the logical tensor a reference reads.

        A coded operand's rows decoded, a view's walk of its buffer, any other
        as it is.
        """
        view = self.view
        if view is not None:
            flat = np.asarray(data).reshape(-1)
            return flat[view.gather(np.arange(flat.size))].reshape(self.logical_shape)
        if not self.coded:
            return data
        rows = np.asarray(data).reshape(self.shape)
        return coded.decode_rows(rows, self.logical_shape[-1])

    @property
    def flat_type(self):
        """The runtime-sequence argument type: this buffer flattened to 1-D.

        In its own element units (blocks, for block float); moving through a
        dissolved step's walk, the buffer that walk is over.
        """
        if self.through is not None:
            far, _ = self.through
            return np.ndarray[(math.prod(far.tensor_dims),), np.dtype[self.dtype]]
        return np.ndarray[(self.elements,), np.dtype[self.dtype]]

    @property
    def obj_type(self):
        """The fifo element type: ``np.ndarray[shape, dtype]``."""
        return np.ndarray[self.obj_shape, np.dtype[self.dtype]]

    @property
    def l1_depth(self) -> int:
        """The depth a core-side fifo of this operand's tiles can have: two, or one.

        One when a tile spans more than a hardware bank of the bound
        device's core memory.
        """
        dev = self.op.dev
        assert dev is not None, "l1_depth is read during build(), with a device bound"
        # Half a programmer bank: at the whole one, two 16 KB streams no longer fit.
        bank = dev.core_memory_bytes // (2 * dev.core_memory_banks)
        obj_bytes = math.prod(self.obj_shape) * bfp.itemsize(self.dtype)
        return 1 if obj_bytes > bank else 2

    def bind(self, handles) -> None:
        """Bind each lane, in lane order, to the fifo end ``build()`` built for it.

        A one-lane operand may take its handle bare. An output may take each
        lane's fifo itself (an ``ObjectFifo``, as ``forward()`` makes one):
        the lane binds the fifo's consumer end, at ``chosen_depth`` where a
        composition chose one, and keeps the fifo for later readers, as
        ``fifos()`` does for the fifos it makes.

        Raises:
            ValueError: Not one handle per lane, the operand is bound already,
                or it is fed: a fed input takes its lanes from ``fifos()``.
        """
        if self.fed_from is not None:
            raise ValueError(
                f"{self.name} is fed on-chip: its build must "
                f"take its lanes from fifos(), not bind()"
            )
        handles = list(handles) if isinstance(handles, (list, tuple)) else [handles]
        if len(handles) != self.lanes:
            raise ValueError(
                f"{self.name} has {self.lanes} lanes; bind() was given "
                f"{len(handles)} handles"
            )
        if self.lane_handles:
            raise ValueError(f"{self.name} is already bound")
        if self.drains and all(isinstance(h, ObjectFifo) for h in handles):
            self.lane_fifos = handles
            handles = [f.cons(self.chosen_depth) for f in handles]
        self.lane_handles = handles

    def fifos(
        self,
        depth: int | None = None,
        *,
        readers: int | None = None,
        tiles: list | None = None,
        obj_type: Any = None,
        join: Join | None = None,
        **objectfifo_kwargs: Any,
    ) -> list[Any]:
        """Return a fifo per lane, bound as this operand's lanes.

        Plain (``readers=None``, ``tiles=None``), returns the build's end of each: an
        input's consumer end, an output's producer end. A fed input gets its source's
        ends or fifos the same way, through ``Operand.reader``; a ``staged`` input
        reads fifos built for it. An output given a ``join`` returns, for each lane,
        the fifos its cores write (``core_fifos``), which the lane joins in a memtile.

        Args:
            depth: Fifo depth; ``l1_depth`` when None.
            readers: Several consumer ends a lane instead of one, each lane
                then its own list of them; refused on an output, which has
                one producer.
            tiles: Places each lane's host end. An output then returns the
                fifo itself, one per lane, rather than an end; an input
                returns the ends its build reads each lane through (its own
                fifo's, or a fed one's), as without ``tiles``.
            obj_type: The fifo element type, or a list of one a lane; this
                operand's own when None.
            join: Joins each lane of an output in a memtile from its cores'
                fifos.
            objectfifo_kwargs: Reach every lane's ``ObjectFifo(...)``.

        Raises:
            ValueError: ``readers`` is asked of an output, ``tiles`` does not
                name one tile a lane, or ``join`` is asked of an input.
            NotImplementedError: A lane of an operand neither fed nor staged
                shares its core's channel (``shared_depths``) and is asked
                with ``tiles`` or ``join``.
        """
        if join is not None and not self.drains:
            raise ValueError(f"{self.name} is an input: join= joins an output's lanes")
        source, staged = self.fed_from, self.staged
        if isinstance(source, ObjectFifo):
            # The composition made the fifo, and its depth with it.
            reading = source.depth
            if readers is None:
                return [source.cons(reading)]
            return [[source.cons(reading) for _ in range(readers)]]
        if source is not None:
            exact = self.chosen_depth is not None
            reading = self.chosen_depth if exact else depth
            ends = [
                (
                    [
                        source.reader(
                            lane, reading, exact=exact, least=self.least_depth
                        )
                        for _ in range(readers or 1)
                    ]
                    if staged is None
                    else [
                        staged[lane].cons(
                            max(
                                (
                                    staged[lane].depth
                                    if self.restage is not None
                                    and self.restage.joined_beside
                                    else self.l1_depth if depth is None else depth
                                ),
                                self.least_depth or 0,
                            )
                        )
                        for _ in range(readers or 1)
                    ]
                )
                for lane in range(self.lanes)
            ]
            if self.shared_depths is not None:
                ends = [
                    [
                        self.arrive_out_of_order(end, max(reading or self.l1_depth, d))
                        for end in lane
                    ]
                    for lane, d in zip(ends, self.shared_depths, strict=True)
                ]
            return [lane[0] for lane in ends] if readers is None else ends
        if readers is not None and self.drains:
            raise ValueError(
                f"{self.name} is an output: readers= reads a streamed input's "
                f"lane, not an output's own"
            )
        if self.chosen_depth is not None and self.fills:
            depth = self.chosen_depth
        if self.drain_depth is not None and self.drains:
            depth = self.drain_depth
        depth = self.l1_depth if depth is None else depth
        obj_type = self.obj_type if obj_type is None else obj_type
        types = obj_type if isinstance(obj_type, list) else [obj_type] * self.lanes
        if self.resident is not None:
            symbol, counts, columns = self.resident
            made = []
            for lane, (count, lane_type) in enumerate(zip(counts, types, strict=True)):
                kept = np.ndarray[
                    (count,), np.dtype[np_ndarray_type_get_dtype(lane_type)]
                ]
                made.append(
                    ObjectFifo(
                        kept,
                        depth=1,
                        consumer_obj_type=lane_type,
                        resident=Resident(kept, f"{symbol}_{lane}"),
                        **objectfifo_kwargs,
                    )
                )
            ends = [f.prod() for f in made]
            dev = self.op.dev
            row = next(
                r
                for r in range(dev.rows)
                if get_target_model(dev.resolve()).is_mem_tile(0, r)
            )
            for lane, end in enumerate(ends):
                end.endpoint = ObjectFifoEndpoint(
                    Tile(columns[lane], row, tile_type=AnyMemTile.tile_type)
                    if columns
                    else Tile(tile_type=AnyMemTile.tile_type)
                )
            self.lane_fifos = made
            self.bind(ends)
            if readers is None:
                return [f.cons(depth) for f in made]
            return [[f.cons(depth) for _ in range(readers)] for f in made]
        lane_tiles = [None] * self.lanes if tiles is None else tiles
        if len(lane_tiles) != self.lanes:
            raise ValueError(
                f"{self.name} has {self.lanes} lanes; tiles has {len(lane_tiles)}"
            )
        # Packet flows share a shim's sending channel only where they pin it.
        # A channel sends one whole call after another, so each of an op's
        # fills pins its own: two of one core's sharing one would deadlock.
        port = None
        if self.packeted:
            fills = [b.name for b in self.op.buffers if b.packeted and b.fills]
            sends = get_target_model(
                self.op.dev.resolve()
            ).get_num_source_shim_mux_connections(0, 0, WireBundle.DMA)
            if len(fills) > sends and self.spread is None:
                raise PacketFillsPastShim(
                    f"{type(self.op).__name__}'s {len(fills)} host fills over "
                    f"packet flows, past a shim's {sends} sending channels: two of "
                    f"one core's would share one, each sent a whole call after the "
                    f"other, which deadlocks; spreading them is not built yet"
                )
            port = Port.dma(fills.index(self.name) if self.name in fills else 0)
        if self.packeted:
            objectfifo_kwargs.setdefault("transport", Transport.dma(packet=Packet()))
        shared = self.shared_depths
        self.formed |= tiles is not None or join is not None
        if readers is not None:
            self.readers = readers
        if shared is not None and self.formed:
            raise NotImplementedError(
                f"{self.name}: a lane sharing its core's channel a call deep is not "
                f"built yet on given tiles, or joined at a memtile"
            )
        if shared is not None:
            held = [max(depth, d) for d in shared]
            if self.drains:
                made = [
                    ObjectFifo(
                        obj_type,
                        depth=d,
                        transport=Transport.dma(
                            packet=Packet(),
                            out_of_order=lane in self.out_of_order_lanes,
                        ),
                        **objectfifo_kwargs,
                    )
                    for lane, d in enumerate(held)
                ]
                self.lane_fifos = made
                # A lane its reader joins out of order lands on its channel 0.
                self.bind(
                    [
                        f.cons(
                            max(d, self.chosen_depth or 0),
                            port=(
                                Port.dma(0) if lane in self.out_of_order_lanes else None
                            ),
                        )
                        for lane, (f, d) in enumerate(zip(made, held))
                    ]
                )
                return [f.prod(port=Port.dma(0)) for f in made]
            if self.fills and self.fill_join > 1:
                # Each run's host lane lands in a memtile pool a call deep, which
                # splits it out of order onto each lane's core input channel 0.
                elements = math.prod(self.obj_shape)
                hosts, made = [], []
                for run in self.joined_fills():
                    deep = max(held[k] for k in run)
                    host = ObjectFifo(
                        np.ndarray[(len(run) * elements,), np.dtype[self.dtype]],
                        depth=deep,
                    )
                    lanes = [
                        ObjectFifo(
                            types[k],
                            depth=deep,
                            transport=Transport.dma(packet=Packet(), out_of_order=True),
                        )
                        for k in run
                    ]
                    ObjectFifoLink(
                        host.cons(),
                        [f.prod() for f in lanes],
                        AnyMemTile,
                        [],
                        [i * elements for i in range(len(run))],
                    )
                    hosts.append(host)
                    made += lanes
                self.lane_fifos = made
                self.lane_handles = [host.prod() for host in hosts]
                if readers is None:
                    return [f.cons(port=Port.dma(0)) for f in made]
                return [
                    [f.cons(port=Port.dma(0)) for _ in range(readers)] for f in made
                ]
            hops = [ObjectFifo(obj_type, depth=d, **objectfifo_kwargs) for d in held]
            self.lane_fifos = hops
            self.bind([hop.prod(port=port) for hop in hops])
            return [
                self.arrive_out_of_order(hop.cons(), d, readers)
                for hop, d in zip(hops, held)
            ]
        if self.drains and self.drain_join > 1 and join is None and tiles is None:
            # Each run of lanes a memtile joins, an object of each a round, into
            # one host lane; the cores write the runs' own fifos.
            runs = self.joined_drains()
            elements = math.prod(self.obj_shape)
            hosts, made = [], []
            for run in runs:
                host = ObjectFifo(
                    np.ndarray[(len(run) * elements,), np.dtype[self.dtype]],
                    depth=depth,
                )
                hosts.append(host)
                made += host.prod().join(
                    [k * elements for k in range(len(run))],
                    depths=[depth] * len(run),
                    obj_types=[types[k] for k in run],
                )
            self.lane_fifos = made
            self.lane_handles = [host.cons() for host in hosts]
            return [f.prod() for f in made]
        if self.fills and self.fill_join > 1 and join is None and tiles is None:
            # Each run of lanes a memtile splits, an object of each a round, off
            # one host lane; the cores read the runs' own fifos.
            runs = self.joined_fills()
            elements = math.prod(self.obj_shape)
            hosts, made = [], []
            for run in runs:
                host = ObjectFifo(
                    np.ndarray[(len(run) * elements,), np.dtype[self.dtype]],
                    depth=depth,
                )
                hosts.append(host)
                made += host.cons().split(
                    [k * elements for k in range(len(run))],
                    depths=[depth] * len(run),
                    obj_types=[types[k] for k in run],
                )
            self.lane_fifos = made
            self.lane_handles = [host.prod() for host in hosts]
            if readers is None:
                return [f.cons() for f in made]
            return [[f.cons() for _ in range(readers)] for f in made]
        # A delivered stream's chosen depth counts its producer's objects, as
        # the analysis and fit do: it deepens the producer's end, and the
        # reader's end keeps the lane's own depth.
        delivered = self.drains and self.delivers is not None
        # Out of order, a lane gives its slot as its own objects where the
        # dialect lands them a segment each (``JOIN_PIECES``).
        pieced = self.out_of_order_lanes if delivered and JOIN_PIECES else frozenset()
        if self.drains and self.walked is not None:
            objectfifo_kwargs.setdefault("from_stream_per_cons", self.walked)
        made = [
            ObjectFifo(
                lane_type,
                depth=(
                    self.chosen_depth
                    if delivered and self.chosen_depth is not None
                    else depth
                ),
                **(
                    (
                        {"consumer_obj_type": self.delivers}
                        if delivered and lane not in pieced
                        else {}
                    )
                    | objectfifo_kwargs
                    | (
                        {"transport": Transport.dma(packet=Packet(), out_of_order=True)}
                        if lane in self.out_of_order_lanes
                        else {}
                    )
                ),
            )
            for lane, lane_type in enumerate(types)
        ]
        self.lane_fifos = made
        if self.drains:
            spliced = self.splices and join is not None
            # Spliced, the first on-chip reader is each core's stage.
            reading = None if spliced else depth if delivered else self.chosen_depth
            if reading is None and not spliced and self.least_depth is not None:
                reading = max(self.least_depth, depth)
            # A lane its reader joins out of order lands on its channel 0.
            self.bind(
                [
                    f.cons(
                        reading,
                        tile=t,
                        port=Port.dma(0) if lane in self.out_of_order_lanes else None,
                    )
                    for lane, (f, t) in enumerate(zip(made, lane_tiles))
                ]
            )
            if join is not None:
                join = dataclasses.replace(
                    join, walk=objectfifo_kwargs.get("to_stream")
                )
                self.join = join
                # Spliced, a stage runs after its core's whole pass on one core
                # (Worker.join): each core fifo holds the core's share of the
                # objects its lane moves in a call, from its offset to the next.
                passes = [0] * len(join.offsets)
                if spliced and self.pass_objects is not None:
                    per_object = math.prod(self.obj_shape)
                    ends = sorted([*join.offsets, per_object])
                    for k, (t, at) in enumerate(zip(join.obj_types, join.offsets)):
                        share = min(e for e in ends if e > at) - at
                        passes[k] = (
                            self.pass_objects * share // math.prod(get_args(t)[0])
                        )
                cores = len(join.obj_types)
                walked = spliced and self.restaged_by is not None
                # Read by a restage held in L1, a core's reader takes its
                # slot of a round whole.
                reads: list[Any] = [None] * (self.lanes * cores)
                if walked:
                    assert self.as_host is not None, "a view's host twin plans it"
                    plan = Staging(self.as_host, self.restaged_by, True, cores=join)
                    for ins, taken, _, _ in plan.groups:
                        for k, t in zip(ins, taken, strict=True):
                            if t != plan.produce:
                                reads[k] = np.ndarray[(t,), np.dtype[self.dtype]]
                self.core_fifos = [
                    (
                        [
                            ObjectFifo(
                                t,
                                depth=max(d, self.chosen_depth or 0, passes[c]),
                                to_stream=join.core_walk if walked else None,
                                consumer_obj_type=reads[lane * cores + c],
                            )
                            for c, (t, d) in enumerate(
                                zip(join.obj_types, join.depths, strict=True)
                            )
                        ]
                        if spliced
                        else f.prod().join(
                            join.offsets,
                            tile=join.tiles[lane],
                            depths=join.depths,
                            obj_types=join.obj_types,
                            from_stream=join.from_streams,
                        )
                    )
                    for lane, f in enumerate(made)
                ]
                return self.core_fifos
            if tiles is not None:
                return made
            return [f.prod() for f in made]
        if self.spread is not None:
            self.bind(
                [
                    f.prod(tile=Tile(column, 0), port=Port.dma(channel))
                    for f, (column, channel) in zip(made, self.spread, strict=True)
                ]
            )
        else:
            self.bind([f.prod(tile=t, port=port) for f, t in zip(made, lane_tiles)])
        if self.pooled is not None:
            if readers is not None or tiles is not None or self.packeted:
                raise NotImplementedError(
                    f"{self.name}: a lane pooled a call deep in a memtile, read by "
                    f"several readers, on given tiles or over packets, is not "
                    f"built yet"
                )
            # The host lane lands in a memtile pool holding its whole call,
            # which forwards it to the core at the lane's own depth.
            return [
                f.cons(pool).forward(depth=depth).cons()
                for f, pool in zip(made, self.pooled, strict=True)
            ]
        if readers is None:
            return [f.cons() for f in made]
        return [[f.cons() for _ in range(readers)] for f in made]

    def arrive_out_of_order(
        self, end: Any, depth: int, readers: int | None = None
    ) -> Any:
        """Return this core's end of a fifo a memtile forwards ``end``'s objects into, out of order onto the core's input channel 0, ``depth`` deep.

        The pool is ``depth`` deep at both ends. ``end`` is the memtile's
        end of the fifo the host, another core or a memtile sends the lane
        on: neither names the core's receiving slot in each object's header,
        which the memtile's sending descriptors do. Given ``readers``, the
        memtile broadcasts each object to that many cores, each onto its own
        input channel 0, and their ends are returned.
        """
        # The memtile's pool is as deep as ``end``, and each object sent out
        # of order names a slot of the core's, as deep.
        fifo = ObjectFifo(
            end.object_fifo.consumer_obj_type,
            depth=max(depth, end.depth),
            transport=Transport.dma(packet=Packet(), out_of_order=True),
        )
        ObjectFifoLink(end, fifo.prod(), AnyMemTile, [], [])
        if readers is None:
            return fifo.cons(port=Port.dma(0))
        return [fifo.cons(port=Port.dma(0)) for _ in range(readers)]

    def join_from(self, lane: int, stages: Sequence[Operand]) -> None:
        """Join lane ``lane`` in its memtile from ``stages``, one output a core, at the ``join``'s offsets.

        Each of ``stages`` is a one-lane output on chip, writing the core's
        place in the join (its ``into``).

        Raises:
            ValueError: This output splices no stage into a join, or
                ``stages`` are not one a core of the join's object types.
        """
        join = self.join
        if not self.splices or join is None:
            raise ValueError(f"{self.name} splices no stage into a join of its lanes")
        types = [s.obj_type for s in stages]
        if types != join.obj_types or any(s.lanes != 1 for s in stages):
            raise ValueError(
                f"{self.name}'s lane {lane} joins one lane of {join.obj_types}, one "
                f"a core; the stages write {types}"
            )
        for s in stages:
            s.into = self
        tile = join.tiles[lane]
        if tile is AnyMemTile:
            tile = tile.copy()
        ObjectFifoLink(
            [s.reader(0) for s in stages],
            self.lane_fifos[lane].prod(),
            tile,
            join.offsets,
            [],
        )

    def feed(
        self,
        source: Operand | ObjectFifo,
        staged: bool = False,
        held: bool = False,
        later: bool = False,
    ) -> None:
        """Take this input's stream on-chip from ``source``, another operator's output or input, or one fifo (a lane source).

        Neither is a host transfer, but an input source's own fill: another
        input reads the stream the host fills it with (an inflow). Several
        inputs may each be fed one source.
        A lane source feeds a one-lane input its objects as they come: whose
        elements they are is the composition's, which made the fifo.

        Args:
            source: The output, its lanes bound, whose stream this input
                reads, or a fifo whose consumer end it reads.
            staged: Where the lanes do not meet directly, restage them
                through memtiles (``Staging``) rather than refuse.
            held: Where the lanes do not meet directly, restage them held
                in L1 on the cores of both operators' lanes (``Staging``'s
                ``held``, wired once those cores are known), rather than
                refuse.
            later: This input is read a phase after ``source`` writes it: a
                restage through memtiles holds a call (``Staging``'s
                ``later``).

        Raises:
            ValueError: This is not a streamed input, ``source`` not a bound
                output or streamed input, this is a held (``replicate``) input, ``source`` is
                pinned rather than streamed, a lane source feeds more than
                one lane or objects of another type, or, unless ``staged``
                or ``held`` and ``Staging`` takes them, their lanes or objects differ or
                a lane's host access pattern does not visit the same
                elements in the same order on both sides.
            NotImplementedError: Held in L1, what ``Staging`` does not hold
                on cores (``Staging.held_fifos``).
        """
        # Another streamed input: the stream the host fills it with (an inflow).
        drains = (
            source.drains or (source.fills and source.streamed)
            if isinstance(source, Operand)
            else True
        )
        if not (self.streamed and self.fills) or not drains:
            raise ValueError(
                f"{self.name} can be fed only as a streamed input, from an output "
                f"or another streamed input"
            )
        if self.replicate:
            raise ValueError(
                f"{self.name} holds one line the whole call, every core meeting "
                f"it: it cannot be fed a source's per-iteration stream"
            )
        if isinstance(source, ObjectFifo):
            if self.lanes != 1 or source.obj_type != self.obj_type:
                raise ValueError(
                    f"{self.name} reads {self.lanes} lanes of {self.obj_type}; a "
                    f"lane source feeds one lane of {source.obj_type}"
                )
            self.fed_from = source
            return
        if any(isinstance(h, DmaEndpoint) for h in source.handles):
            raise ValueError(
                f"{source.name} is pinned to shim channels, not a fifo: it "
                f"cannot feed {self.name} on-chip"
            )
        mismatch = self.mismatch(source, self.op.dev)
        if mismatch is not None and not (staged or held):
            raise ValueError(mismatch)
        if source.keeps_host:
            # The host's drain keeps each lane's bound end.
            source.read_lanes.update(range(source.lanes))
        # Held on its readers' cores, a joined output's cores are restaged
        # however its lanes meet.
        cores = source.join if held and source.splices else None
        if mismatch is not None or cores is not None:
            self.restage = Staging(
                source,
                self,
                held,
                later,
                cores,
                delivered=source.delivers is not None,
                reading=None if held else source.delivers,
            )
            self.staged = self.restage.build()
        self.fed_from = source
        source.feeds.append(self)

    def mismatch(self, source: Operand, dev: Device) -> str | None:
        """Return how ``source``'s lanes fail to meet this input's as they are, or None where each lane carries the same elements in order.

        In this input's objects: the source's own, or those it ``delivers``.
        A lane its sequence moves in several transfers moves each in turn.
        Read off both declarations, so either may be unbuilt, their lanes'
        transfers as ``dev``'s descriptors take them.
        """
        delivered = source.obj_type if source.delivers is None else source.delivers
        if source.lanes != self.lanes or delivered != self.obj_type:
            return (
                f"{source.name} streams {source.lanes} lanes of "
                f"{delivered}, but {self.name} reads {self.lanes} lanes of "
                f"{self.obj_type}"
            )
        mine, theirs = (
            [
                [tap for k, tap, _, _ in transfers if k == lane]
                for lane in range(self.lanes)
            ]
            for transfers in (self.transfers(dev), source.transfers(dev))
        )
        # Moved whole again, each end a pass at a time: as many passes.
        reads, written = self.op.whole_passes(self.name), source.op.whole_passes(
            source.name
        )
        if reads != written:
            return (
                f"{self.name} is read whole {reads} times a call, {source.name} "
                f"written whole {written}"
            )
        # Each lane's walks in turn as tensor indices, a padded place -1.
        walks = [
            [
                np.concatenate(
                    [np.empty(0, np.int64)]
                    + [
                        tap.gather(np.arange(math.prod(tap.tensor_dims)), -1)
                        for tap in taps
                    ]
                )
                for taps in side
            ]
            for side in (mine, theirs)
        ]
        lane = next(
            (
                k
                for k in range(self.lanes)
                if not np.array_equal(walks[0][k], walks[1][k])
            ),
            None,
        )
        if lane is None:
            return None
        return (
            f"{self.name} and {source.name} disagree on lane {lane}'s host access "
            f"order: {source.name} visits {theirs[lane]}, {self.name} visits "
            f"{mine[lane]}"
        )

    def cascade_to(self, sink: Operand) -> list[tuple[Any, Any]]:
        """Carry this output's stream to ``sink``, another operator's input, over the cascade.

        Neither is a host transfer, unless this output ``keeps_host``. Both
        are built, each lane on fifos of its own: a relay on the producer's
        core reads this output's lane and puts it on the cascade, and one on
        the consumer's core gets it and writes ``sink``'s.

        Returns:
            Each lane's two ends the relays take: a reading end of this
            output and ``sink``'s writing end.

        Raises:
            ValueError: This is not a bound output or ``sink`` a bound,
                streamed input of its own, either is pinned to shim
                channels, or their lanes do not carry the same objects in the
                same order.
        """
        if (
            not self.drains
            or not (sink.streamed and sink.fills)
            or sink.fed_from is not None
            or any(isinstance(h, DmaEndpoint) for h in self.handles + sink.handles)
        ):
            raise ValueError(
                f"{self.name} can carry over the cascade only from an output to "
                f"a streamed input of its own, each on fifos rather than pinned "
                f"to shim channels"
            )
        mismatch = sink.mismatch(self, sink.op.dev)
        if mismatch is not None:
            raise ValueError(mismatch)
        if self.keeps_host:
            # The host's drain keeps each lane's bound end.
            self.read_lanes.update(range(self.lanes))
        ends = [(self.reader(lane), sink.handles[lane]) for lane in range(sink.lanes)]
        self.cascade, sink.cascade = sink, self
        return ends

    def joined_drains(self) -> list[list[int]]:
        """Return each host lane's run of this output's lanes, ``drain_join`` of them a run.

        Raises:
            ValueError: The output is read on chip, or its lanes do not divide
                into runs of ``drain_join``.
        """
        g = self.drain_join
        if self.lanes % g:
            raise ValueError(
                f"{self.name}'s {self.lanes} lanes do not join in runs of {g}"
            )
        if self.feeds or self.cascade is not None or self.keeps_host:
            raise ValueError(
                f"{self.name} is read on chip: a drain join takes an output drained "
                f"only to the host"
            )
        return [list(range(k, k + g)) for k in range(0, self.lanes, g)]

    def joined_fills(self) -> list[list[int]]:
        """Return each host lane's run of this input's lanes, ``fill_join`` of them a run.

        Raises:
            ValueError: The input is fed on chip, or its lanes do not divide
                into runs of ``fill_join``.
        """
        g = self.fill_join
        if self.lanes % g:
            raise ValueError(
                f"{self.name}'s {self.lanes} lanes do not split off host lanes in "
                f"runs of {g}"
            )
        if self.fed_from is not None or self.cascade is not None:
            raise ValueError(
                f"{self.name} is fed on chip: a fill join takes an input filled "
                f"only from the host"
            )
        return [list(range(k, k + g)) for k in range(0, self.lanes, g)]

    def moved_per_lane(self, dev: Device) -> dict[int, int]:
        """Return the elements each lane moves in a call, by lane, as ``dev``'s descriptors take its transfers.

        Raises:
            ValueError: A transfer's count is staged, known only to the sequence.
        """
        moved: dict[int, int] = {}
        for lane, tap, _, _ in self.transfers(dev):
            n = tap.numel
            if not isinstance(n, int | np.integer):
                raise ValueError(
                    f"{self.name}'s lane {lane} moves a count only the sequence knows"
                )
            moved[lane] = moved.get(lane, 0) + int(n)
        return moved

    def reader(
        self,
        lane: int,
        depth: int | None = None,
        exact: bool = False,
        least: int | None = None,
        port: Port | None = None,
    ) -> Any:
        """Return a consumer end of output lane ``lane`` for an on-chip reader.

        The first call returns the end bound for the lane's drain; later calls return
        a new end of the lane's fifo, ``depth`` deep (else the fifo's own), and never
        shallower than the objects the lane moves in a call. A later reader can wait
        on what an earlier one computes from the same stream (a residual add read by a
        norm and, past the projections, by the next add), and a broadcast advances at
        its slowest reader: with fewer buffers the writer stalls before the earlier
        reader has its input, and the array deadlocks. ``exact`` takes ``depth`` as
        it is: a composition's chosen depth, which the dataflow analysis has held
        free of that deadlock. ``least``, the analysis's least for this end where
        none is chosen, stands for the call's objects: the end is as deep as the
        deeper of it and ``depth``. ``port`` pins a new end's channel (a join
        taking the lane out of order on its channel 0); the bound end keeps
        its own.

        An input's lane is read by its own cores already: another reader
        (an inflow's) is a later reader of the host's stream.

        Raises:
            ValueError: The lane has a reader already and its build bound the
                lane without ``fifos()``, so it has no fifo to add one to.
        """
        if lane not in self.read_lanes and self.drains:
            self.read_lanes.add(lane)
            return self.handles[lane]
        if not self.lane_fifos:
            raise ValueError(
                f"{self.name} was bound without fifos(), so its lane {lane} has "
                f"no fifo to add another reader to"
            )
        fifo = self.lane_fifos[lane]
        moved = self.moved_per_lane(self.op.dev).get(lane, 0)
        whole = -(-moved // math.prod(self.obj_shape))
        if exact:
            # A lane its core pushes onto a shared channel lands a call deep.
            return fifo.cons(
                depth if self.shared_depths is None else max(depth or 1, whole),
                port=port,
            )
        own = fifo.depth if depth is None else depth
        if least is not None:
            return fifo.cons(max(least, own or 1), port=port)
        return fifo.cons(max(whole, own or 1), port=port)

    @property
    def on_chip(self) -> bool:
        """Whether this operand's stream stays on-chip, with no host transfer of its own.

        Fed to or from another operator, on the cascade, spliced into a stage,
        or dissolved into a neighbour's DMA.
        """
        if self.fills and self.cascade is not None:
            return True
        if (
            (self.splices and self.join is not None)
            or self.into is not None
            or self.dissolved
        ):
            return True
        # An input feeding another (an inflow) is still filled by the host.
        return self.fed_from is not None or (
            (self.drains and bool(self.feeds) or self.cascade is not None)
            and not self.keeps_host
        )

    def pin(self, endpoints: list[DmaEndpoint]) -> None:
        """Pin each lane, in order, to a shim ``DmaEndpoint`` built elsewhere.

        ``DmaEndpoint`` is MM2S for an input, S2MM for an output, so its
        transfers are shim DMA tasks; ``build()`` returns the endpoints
        among its objects.

        Raises:
            ValueError: An endpoint moves the other way or names no channel,
                or ``bind`` refuses the endpoints.
        """
        moves = DMAChannelDir.S2MM if self.drains else DMAChannelDir.MM2S
        for e in endpoints:
            if e.direction != moves or e.channel is None:
                raise ValueError(
                    f"{self.name} moves {moves} on a channel it names, not {e}"
                )
        self.bind(endpoints)

    @property
    def handles(self) -> list[Any]:
        if not self.lane_handles:
            raise ValueError(
                f"{self.name} was never bound: build() must bind() every "
                f"streamed operand"
            )
        return self.lane_handles

    def fill(
        self,
        tap: TensorAccessPattern | None = None,
        *,
        lane: int | None = None,
        group: TaskGroup | None = None,
        wait: bool = False,
        source: Operand | None = None,
        offset_parameter: Value | None = None,
        length_parameter: Value | None = None,
        length_unit: int | None = None,
        repeat_parameter: Value | None = None,
        managed: bool = True,
    ):
        """Fill ``lane`` of this operand's stream from the host in ``sequence(rt)``.

        Returns the ``Task``, or None for an on-chip operand fed from another
        operator's output. A per-call ``Value`` is patched into the descriptor on a
        full ELF; on an xclbin it regenerates the instruction stream every call.

        Args:
            tap: The walk over ``source``; all of it where None.
            lane: Required unless the operand has one lane.
            group: The ``TaskGroup`` this transfer's ``Task`` joins, or None
                for its own wait; an unmanaged transfer joins no group.
            wait: End with an await rather than a free.
            source: Another input whose data rides this operand's lane.
            offset_parameter: A per-call element offset of ``tap``.
            length_parameter: A per-call count of ``length_unit`` elements
                sizing ``tap``'s outermost dimension below the iteration, in
                whole 16-byte units; ``tap`` must fit one descriptor.
            length_unit: The element count one ``length_parameter`` unit
                counts, matching a descriptor dimension's inner product.
            repeat_parameter: A per-call count of extra runs of ``tap``, at
                most its outermost size less one.
            managed: False hands the queue slot and descriptors to the
                compiler, which frees them after a later wait; joins no group.
        """
        if self.on_chip:
            return None
        return self._runtime().transfer(
            "fill",
            self,
            tap,
            lane=lane,
            group=group,
            wait=wait,
            source=source,
            offset_parameter=offset_parameter,
            length_parameter=length_parameter,
            length_unit=length_unit,
            repeat_parameter=repeat_parameter,
            managed=managed,
        )

    def drain(
        self,
        tap: TensorAccessPattern | None = None,
        *,
        lane: int | None = None,
        group: TaskGroup | None = None,
        wait: bool = False,
        offset_parameter: Value | None = None,
        length_parameter: Value | None = None,
        length_unit: int | None = None,
        repeat_parameter: Value | None = None,
        managed: bool = True,
    ):
        """Drain lane ``lane`` of this operand's stream to the host.

        Emits nothing and returns None for an on-chip operand, fed to another
        operator's input. The arguments are ``fill``'s, and a drain the sequence
        must see finish before it ends passes ``wait=True``.
        """
        if self.on_chip:
            return None
        return self._runtime().transfer(
            "drain",
            self,
            tap,
            lane=lane,
            group=group,
            wait=wait,
            offset_parameter=offset_parameter,
            length_parameter=length_parameter,
            length_unit=length_unit,
            repeat_parameter=repeat_parameter,
            managed=managed,
        )

    def _runtime(self):
        runtime = active_runtime.get()
        if runtime is None or runtime.op is not self.op:
            raise ValueError(
                f"{self.name}.fill/drain run in the operator's sequence(rt)"
            )
        return runtime

    @property
    def batch_axes(self) -> int:
        """1 if a leading ``T | None`` dimension is present on this instance, else 0."""
        dims = self.dims
        if (
            dims
            and isinstance(dims[0], OperatorParam)
            and dims[0].name in self.op.declaration.nullable
        ):
            return 1 if vars(self.op)[dims[0].name] is not None else 0
        return 0

    def extent_axis(self, extent: PerCallMember) -> int | None:
        """Return the axis of the resolved shape that ``extent`` bounds sizes.

        None where no axis matches, or ``extent`` bounds no parameter.
        """
        if extent.bounds is None:
            return None
        return axis_of(self.dims, extent.bounds.name, self.op)

    def fits(self, tap: TensorAccessPattern, dev: Device) -> bool:
        """Whether one buffer descriptor of a lane's shim tile on ``dev`` holds ``tap``.

        ``tap`` is a pattern over this operand.
        """
        # Every shim tile's descriptor is alike; column 0's stands for a lane's.
        return dev.dma_bd_fits(0, 0, tap, self.dtype, iteration=True)

    def split(self, elements: int, dev: Device) -> tuple[int, int] | None:
        """Return a contiguous run of ``elements`` of this operand as ``(d1, d0)``.

        ``d0`` is the largest a lane's shim descriptor on ``dev`` holds as its
        innermost dimension with ``d1`` beside it, or None where no ``d0`` does.
        """
        for d0 in range(elements, 0, -1):
            if elements % d0:
                continue
            # The run inside a strided walk, so neither dimension is exempt
            # from its wrap as a linear transfer is.
            probe = TensorAccessPattern(
                (8 * elements,),
                0,
                [1, 2, elements // d0, d0],
                [0, 4 * elements, d0, 1],
            )
            if dev.dma_bd_fits(0, 0, probe, self.dtype, iteration=True):
                return elements // d0, d0
        return None

    def extent_unit(self, axis: int) -> int:
        """Return the rows along ``axis`` of one round-robin unit under a bound.

        ``Operator.extent_unit``'s, else the stream tile's.
        """
        unit = self.op.extent_unit(self.name)
        if unit is not None:
            return unit
        obj_shape = self.obj_shape if self.streamed else ()
        k = axis - (len(self.shape) - len(obj_shape))
        return obj_shape[k] if k >= 0 else 1

    @property
    def bounded(self) -> tuple[Value, int, Value] | None:
        """``(extent, axis, word)`` when a bound extent sizes an axis.

        ``word`` is the per-call tiles per lane.

        Raises:
            ValueError: No per-call word counts its tiles (``unworded``).
        """
        op = self.op
        unworded = self.unworded
        if unworded is not None:
            raise ValueError(
                f"{type(op).__name__}.{self.name}: {unworded} bounds it, but no "
                f"per-call word {f'{unworded}_{self.name}'!r} counts its tiles; "
                f"its own sequence(rt) moves it"
            )
        for name in op.bound_extents:
            extent = op.value(name)
            axis = self.extent_axis(extent)
            if axis is not None:
                return extent, axis, op.value(f"{name}_{self.name}")
        return None

    @property
    def unworded(self) -> str | None:
        """The bound extent sizing one of its axes whose tiles no per-call word counts.

        The word is ``{extent}_{name}``; without it, its operator's own
        sequence moves the operand. None where there is none.
        """
        op = self.op
        words = {v.name for v in op.values}
        for name in op.bound_extents:
            if self.extent_axis(op.value(name)) is not None:
                return None if f"{name}_{self.name}" in words else name
        return None

    def transfers(
        self, dev: Device
    ) -> list[tuple[int, TensorAccessPattern, Value | None, int | None]]:
        """Return the ``(lane, tap, length_parameter, length_unit)`` transfers, as ``dev``'s descriptors take them.

        Moving ``along`` another output's lanes, that output's. Else what an operator
        writing its own sequence describes (``lane_transfers``), else derived: the
        whole buffer (one lane or replicated) or one block of the first non-batch axis
        per lane; under a bound, round-robin by tile instead. Moving ``through`` a
        dissolved step's walk of another buffer, ``fill`` and ``drain`` land each
        there (``land``).

        Raises:
            ValueError: ``along`` moves another count of elements, no
                ``obj_shape=``, or the split does not divide or cannot bound
                that axis.
            DescriptorRefused: The split, or a drain join's run, fits no
                one descriptor.
            Undescribed: Its operator writes its own sequence, a bound sizes
                it that no per-call word counts the tiles of, and
                ``lane_transfers`` does not describe it.
        """
        name = f"{type(self.op).__name__}.{self.name}"
        along = self.along
        if along is not None:
            if along.elements != self.elements:
                raise ValueError(
                    f"{name} moves along {along.name}'s lanes, whose {along.elements} "
                    f"elements are not its {self.elements}"
                )
            return [
                (
                    lane,
                    TensorAccessPattern(
                        tuple(self.shape), tap.offset, tap.sizes, tap.strides
                    ),
                    word,
                    unit,
                )
                for lane, tap, word, unit in along.transfers(dev)
            ]
        if not self.streamed:
            raise ValueError(
                f"{name} has no obj_shape=, so its sequence cannot be derived; add "
                f"obj_shape= or override sequence(rt)"
            )
        if self.drains and self.drain_join > 1:
            return self._joined_transfers(
                self._lane_transfers(dev), self.joined_drains(), dev
            )
        if self.fills and self.fill_join > 1:
            return self._joined_transfers(
                self._lane_transfers(dev), self.joined_fills(), dev
            )
        return self._lane_transfers(dev)

    def land(
        self,
        tap: TensorAccessPattern | None,
        through: tuple[TensorAccessPattern, Value | None],
    ) -> TensorAccessPattern:
        """Return ``tap`` over this operand's buffer moved ``through`` a dissolved step's walk of another buffer.

        Each element lands where the walk takes the step's element of that
        place: ``tap`` (all of the buffer where None) mapped element for
        element onto the walk and found again as one descriptor's walk, over
        the walk's buffer; ``tap`` itself where the walk is its buffer whole,
        in order.

        Args:
            tap: The walk over this operand's buffer.
            through: The walk and the per-call value offsetting it
                (``Operator.moved_through``).

        Raises:
            NotImplementedError: No walk of at most four dimensions takes it.
        """
        far, _ = through
        if tap is None:
            tap = TensorAccessPattern.full(tuple(self.shape))
        if far == TensorAccessPattern.full(far.tensor_dims):
            return tap
        sizes = concrete(far.sizes, far)
        strides = concrete(far.strides, far)
        (start,) = concrete((far.offset,), far)
        # The walk's k-th element's place, for the elements the tap moves.
        at = np.unravel_index(tap.gather(np.arange(self.elements)), sizes)
        walk = _walk(start + sum(i * stride for i, stride in zip(at, strides)))
        if walk is None or len(walk[1]) > 4:
            raise NotImplementedError(
                f"{type(self.op).__name__}.{self.name}'s {tap} through {far}: a "
                f"transfer no one walk takes moved through a dissolved step's view "
                f"is not built yet"
            )
        offset, shape, steps = walk
        return TensorAccessPattern(far.tensor_dims, offset, shape, steps)

    def landing(
        self, through: tuple[TensorAccessPattern, Value | None], dev: Device
    ) -> list[tuple[int, TensorAccessPattern]]:
        """Return each lane's transfer moved ``through`` a dissolved step's walk of another buffer (``land``), as ``fill`` and ``drain`` move it.

        Args:
            through: The walk and the per-call value offsetting it
                (``Operator.moved_through``).
            dev: The device whose descriptors take the lanes' transfers.

        Raises:
            NotImplementedError: A lane bounded per call through a walk other
                than its buffer whole, or one no walk of at most four
                dimensions takes.
        """
        far, _ = through
        whole = far == TensorAccessPattern.full(far.tensor_dims)
        landed = []
        for lane, tap, word, _ in self.transfers(dev):
            if word is not None and not whole:
                raise NotImplementedError(
                    f"{type(self.op).__name__}.{self.name}'s lane {lane} through "
                    f"{far}: a lane bounded per call moved through a dissolved "
                    f"step's view is not built yet"
                )
            landed.append((lane, self.land(tap, through)))
        return landed

    def _joined_transfers(
        self,
        lanes: list[tuple[int, TensorAccessPattern, Value | None, int | None]],
        runs: list[list[int]],
        dev: Device,
    ) -> list[tuple[int, TensorAccessPattern, Value | None, int | None]]:
        """Return ``lanes``' transfers as its joined drains or fills take them: a host lane a run of ``runs``, each round an object of each lane.

        The run's pattern is the strided walk of those elements, held
        element for element to the lanes' own walks.

        Raises:
            ValueError: A lane moves a per-call count or more than one
                transfer.
            DescriptorRefused: No one-descriptor pattern walks the lanes'
                elements in that order.
        """
        taps = dict.fromkeys(range(self.lanes))
        for lane, tap, word, _ in lanes:
            if word is not None or taps[lane] is not None:
                raise ValueError(
                    f"{self.name}'s lane {lane} moves a per-call count or more than "
                    f"one transfer, which a drain or fill join does not take"
                )
            taps[lane] = tap
        elements = math.prod(self.obj_shape)
        index = np.arange(self.elements)
        out = []
        for host, run in enumerate(runs):
            walks = [taps[k].gather(index).reshape(-1, elements) for k in run]
            want = np.stack(walks, axis=1).reshape(-1)
            found = _walk(want)
            joined = (
                TensorAccessPattern(tuple(self.shape), found[0], found[1], found[2])
                if found is not None and len(found[1]) <= 4
                else None
            )
            if (
                joined is None
                or not np.array_equal(joined.gather(index), want)
                or not self.fits(joined, dev)
            ):
                raise DescriptorRefused(
                    f"{self.name}'s lanes {run}, joined an object of each a round, "
                    f"have no one-descriptor host pattern"
                )
            out.append((host, joined, None, None))
        return out

    def _lane_transfers(
        self, dev: Device
    ) -> list[tuple[int, TensorAccessPattern, Value | None, int | None]]:
        """Return each lane's transfers as its cores move them (``transfers``, before any drain join).

        Raises:
            ValueError: Its lanes do not divide its shape, or a bound is not
                derived here.
            DescriptorRefused: A bounded tile, a lane's round-robin walk, or
                the dimensions bounding its axis needs, fits no one descriptor.
            Undescribed: Its operator writes its own sequence, a bound sizes
                it that no per-call word counts the tiles of, and
                ``lane_transfers`` does not describe it.
        """
        name = f"{type(self.op).__name__}.{self.name}"
        described = self.op.lane_transfers(self, dev)
        if described is not None:
            return described
        if self.unworded is not None and type(self.op).has_sequence_override():
            raise Undescribed(
                f"{name}: {self.unworded} bounds it, but no per-call word counts "
                f"its tiles: its own sequence moves it; describe it with "
                f"lane_transfers"
            )
        view = self.view
        if view is not None:
            # Derived over the tensor the view is, each walk then its buffer's.
            if self.bounded is not None:
                raise NotImplementedError(
                    f"{name}, a view of a wider buffer bounded per call, is not "
                    f"built yet"
                )
            logical = TensorAccessPattern.full(tuple(self.logical_shape))
            parts = (
                [logical] * self.lanes
                if self.lanes == 1 or self.replicate
                else logical.partition(self.lanes, self.batch_axes)
            )
            out = []
            for i, part in enumerate(parts):
                walk = viewed(view, part)
                # A run past a descriptor's innermost wrap, split as a
                # bounded lane's is.
                if not self.fits(walk, dev):
                    run = concrete(walk.sizes, walk)[-1]
                    halves = self.split(run, dev)
                    if halves is not None:
                        walk = walk.split(len(walk.sizes) - 1, halves[1])
                if not self.fits(walk, dev):
                    raise NotImplementedError(
                        f"{name}: lane {i}'s walk of its view, {walk}, fits no "
                        f"one descriptor; splitting it over several is not "
                        f"built yet"
                    )
                out.append((i, walk, None, None))
            return out
        count, shape = self.lanes, self.shape
        bounded = self.bounded
        if bounded is None:
            if count == 1:
                return [(0, self.tap, None, None)]
            if self.replicate:
                return [(i, self.tap, None, None) for i in range(count)]
            axis = self.batch_axes
            if axis >= len(shape) or shape[axis] % count:
                raise ValueError(
                    f"{self.name} {shape} does not divide across its {count} lanes "
                    f"on axis {axis}. Check {type(self.op).__name__}.compatible()"
                )
            parts = TensorAccessPattern.full(shape).partition(count, axis)
            return [(i, parts[i], None, None) for i in range(count)]
        extent, axis, word = bounded
        if axis != self.batch_axes:
            raise ValueError(
                f"{name}: {extent.name} bounds axis {axis}, but the derived "
                f"sequence splits axis {self.batch_axes}; override sequence(rt) "
                f"to bound another axis"
            )
        lanes = 1 if self.replicate else count
        inner = math.prod(shape[axis + 1 :])
        tile_rows = self.extent_unit(axis)
        if tile_rows == 0:
            raise ValueError(
                f"{name}: {type(self.op).__name__}.extent_unit({axis!r}) is 0, so "
                f"this operand's sequence is not derived; it must override sequence(rt)"
            )
        if shape[axis] % (lanes * tile_rows):
            raise ValueError(
                f"{self.name} {shape}: axis {axis} does not divide into "
                f"{tile_rows}-row tiles over {lanes} lanes"
            )
        if axis > 1:
            raise DescriptorRefused(
                f"{self.name} {shape}: bounding axis {axis} needs {axis + 3} "
                f"descriptor dimensions; a descriptor has four"
            )
        tiles = shape[axis] // (lanes * tile_rows)
        run = tile_rows * inner
        halves = self.split(run, dev)
        if halves is None:
            raise DescriptorRefused(
                f"{self.name}: a {run}-element tile does not fit one descriptor"
            )
        # A unit D1 is stripped, which would drop the tile count into D1's
        # wrap; past it, a tile split in two keeps the count on D2, which has
        # none (and a half of no whole granules fits no descriptor below).
        wrap = (1 << dev.get_dma_bd_wrap_bits(0, 0)) - 1
        if halves[0] == 1 and tiles > wrap and run % 2 == 0:
            halves = (2, run // 2)
        iterations = shape[0] if axis else 1
        tiled = TensorAccessPattern.full((iterations, tiles, lanes, run))
        out = []
        for lane in range(lanes):
            tap = tiled[:, :, lane].split(2, halves[1])
            if not self.fits(tap, dev):
                raise DescriptorRefused(
                    f"{self.name} {shape}: the round-robin split over {lanes} "
                    f"lanes does not fit one descriptor per lane"
                )
            for k in range(count) if self.replicate else [lane]:
                out.append((k, tap, word, run))
        return out

    def __getitem__(self, index) -> TensorAccessPattern:
        """Return a basic slice of this operand.

        As the pattern ``fill``/``drain`` take.
        """
        return TensorAccessPattern.full(self.shape)[index]

    def __repr__(self) -> str:
        return repr(self._decl)


class Undescribed(NotImplementedError):
    """An operand its operator's own sequence moves, bounded per call with no word counting its tiles, whose lanes ``lane_transfers`` does not describe."""


class PacketsRefused(NotImplementedError):
    """A fusion's packet transport the build refuses, as it refuses a placement.

    The next transport and placer are tried, and it is waited on only where
    none places.
    """


class OutOfOrderSlots(PacketsRefused):
    """Whole lanes a held join takes over out-of-order flows, each delivering slots of several of its objects.

    An out-of-order descriptor fills one whole receiving descriptor.
    """


class SharedChannelDeadlock(PacketsRefused):
    """Host fills over packet flows that may deadlock on a shared shim channel, refused for that transport.

    A shim channel sends each fill's call whole before the next, while their
    consumers may advance together.
    """


class PacketFillsPastShim(SharedChannelDeadlock):
    """An operator's host fills over packet flows, more than a shim's sending channels: two of one core's would share one, a whole call after the other."""


class CoupledPacketFills(SharedChannelDeadlock):
    """Host fills over packet flows into steps an on-chip edge couples within a call, on more lanes than the device has shim sending channels: two would share one."""


class Unstageable(ValueError):
    """No memtile restage carries one side's lanes into the other's (``Staging``)."""


class PastMemtile(Unstageable):
    """A round ``Staging`` plans is past a memtile's memory."""


class DescriptorRefused(Unresolvable):
    """A transfer's walk no shim buffer descriptor takes as the transfer needs it."""


class Staging:
    """``source``'s lanes restaged through memtiles into ``sink``'s, where they do not meet directly.

    Lanes sharing elements are a group, restaged a round at a time: each round
    joins a slot of each of the group's ``source`` lanes in turn and splits it
    into a slot of each of its ``sink`` lanes. One sink lane is a join, one
    source lane a split, and several of each (a ratio) a join split again. A
    round is as small as both sides' whole objects allow, so a split whose
    lanes change from object to object splits rounds of several objects. A
    round holding the sink's elements in another order is read off its
    memtile in the sink's (``walks``), as a strided walk of the joined
    round: one GEMM's column halves into another operator's rows. The
    memtile moves a round by the chain of descriptors its walk takes
    (``round_bds``, ``Device.objectfifo_walk_bds``), one where one holds it.
    A split to more lanes than a memtile sends is a split of splits.
    Derived from both operands' ``transfers()`` and checked element for element
    against them, so every lane of ``sink`` reads, round by round, what the host
    round trip gives it. A per-call bound is honored only where both sides move
    the same whole rounds every call.

    ``groups`` holds, per group, its lanes of ``source`` in the order a round
    joins them and each one's slot of a round, in elements, then its lanes of
    ``sink`` and their slots, in the order the round splits into them;
    ``walks``, per group, the walk reading a joined round in that order, or
    None where it is already; ``orders``, per group, each round's elements
    by their place as joined, in that order (None where it is already);
    ``rounds``, per group, the rounds a call moves.

    ``held``, the restage is held in L1 instead, each round within a core
    tile's memory, its order kept piece by piece and no memtile walk built:
    each group's round is cut into ``pieces``, the run of a
    source lane's slot that lands in one sink lane's, and a sink lane runs
    on its source lane's core where its first piece leads that lane's slot
    (``pairs``). ``build`` makes the sink's fifos; ``wire`` links them once
    the cores' tiles are known.

    ``later``, its reader runs a phase after its producer, so each group's
    memtile pool holds a call's rounds: the producer's phase finishes without
    the reader taking any.

    ``cores``, held on its readers' cores, a joined output's cores are its
    lanes instead, each its own fifo (``source_fifos``) moving its slot of
    each of a lane's objects (``Join.core_streams``): its join is not built.

    ``delivered``, its source's lanes may deliver it their slots of a round
    (``delivers``): the composer offers them to an output restages held in
    L1 read, one slot to each, the host's drain none. ``reading``, a restage
    through memtiles of such an output takes the slot each lane delivers as
    the source's object.

    Held, each walk is a core tile objectfifo end's, which the dialect
    moves as a chain of descriptors where one does not hold it
    (``walk_bds``, ``Device.objectfifo_walk_bds``); what the dialect leaves
    its callers is held here. Each walk covers its object, so a chain moves
    all of it and no one-descriptor walk runs its outer dimension on: a
    core's walk is a permutation of each of its objects
    (``Join.core_streams``), and a piece's landing walk of its run of the
    sink lane's slot (``placed``).
    Each end's descriptors, its pieces times its pool's depth (one copy, one
    pass, a held restage making no other), are fit's to count.

    Raises:
        Unstageable: The two are not one buffer, the lanes of a side whose
            operator writes its own sequence (or moves along such an
            output's) move a per-call length no bound of its operator names
            (a Copy of a graph's slice of a whole output, say), are bounded
            with no per-call word counting their tiles, or are not one
            transfer a lane each visiting its elements once in whole objects
            (MHA's O, say), a bound is not honored as above, or no round
            holds ``sink``'s elements in an order one memtile walk reads. A
            join of more lanes than a memtile takes is a join of joins, a
            split to more than it sends a split of splits.
        NotImplementedError: ``cores`` whose slots differ in size or do not
            follow one another, or a bound on their output; or a round
            holding ``sink``'s elements in an order only a walk no chain of a
            memtile's descriptors takes reads.
        PastMemtile: The most rounds the lanes' order allows leave a round
            past a memtile's memory.
        RuntimeError: A derived side's lanes move a per-call length no bound
            names, are not one transfer a lane each visiting its elements
            once in whole objects, or a bound sizes them that no per-call word
            counts the tiles of: a bug.
    """

    def __init__(
        self,
        source: Operand,
        sink: Operand,
        held: bool = False,
        later: bool = False,
        cores: Join | None = None,
        delivered: bool = False,
        reading: type[np.ndarray] | None = None,
    ) -> None:
        self.source, self.sink, self.held, self.later = source, sink, held, later
        self.delivered = delivered
        edge = (
            f"{type(source.op).__name__}.{source.name} -> "
            f"{type(sink.op).__name__}.{sink.name}"
        )
        if source.nbytes != sink.nbytes or source.dtype != sink.dtype:
            raise Unstageable(
                f"{edge}: {source.shape} and {sink.shape} of "
                f"{bfp.dtype_name(source.dtype)} and {bfp.dtype_name(sink.dtype)} "
                f"are not one buffer"
            )
        streams: list[list[np.ndarray]] = []
        # Per side, under a bound: the graph expression, rows per tile,
        # elements per tile, and length unit.
        bounds: list[tuple[Any, int, int, int | None] | None] = []
        for side in (source, sink):
            if side.along is None and not side.streamed:
                raise Unstageable(
                    f"{edge}: {side.name} has no obj_shape=: its operator writes "
                    f"its own sequence, whose lanes Staging does not plan"
                )
            # Lanes an operator writing its own sequence declares (its own, or
            # an output's it moves along, to the chain's end) may be any it
            # moves, which Staging does not plan; derived ones hold to
            # ``transfers``, so one that does not is a bug in the derivation.
            moved = [side]
            while moved[-1].along is not None:
                moved.append(moved[-1].along)
            own = any(
                type(s.op).has_sequence_override()
                or s.op.lane_transfers(s, s.op.dev) is not None
                for s in moved
            )
            unworded = [s for s in moved if s.unworded is not None]
            if unworded:
                why = (
                    f"{edge}: {unworded[0].unworded} bounds {unworded[0].name}, but "
                    f"no per-call word counts its tiles"
                )
                raise Unstageable(why) if own else RuntimeError(why)
            transfers = side.transfers(side.op.dev)
            bounded = side.bounded
            if bounded is None and any(w is not None for _, _, w, _ in transfers):
                # A per-call length with no declared bound: no round count to
                # compare. Derived lanes carry a length only under a bound.
                why = (
                    f"{edge}: {side.name}'s lanes move a per-call length, but "
                    f"no bound of its operator names it"
                )
                raise Unstageable(why) if own else RuntimeError(why)
            if bounded is None:
                bounds.append(None)
            else:
                extent, axis, word = bounded
                assert isinstance(word, ExtentWord), "a bound's per-call word"
                (unit,) = {u for _, _, _, u in transfers}
                rows = word.divisor(side.op)
                bounds.append(
                    (
                        side.op.bound_values.get(extent.name),
                        rows,
                        rows * math.prod(side.shape[axis + 1 :]),
                        unit,
                    )
                )
            taps = {lane: tap for lane, tap, _, _ in transfers}
            if len(transfers) != side.lanes or sorted(taps) != list(range(side.lanes)):
                why = f"{edge}: {side.name} has not one transfer a lane"
                raise Unstageable(why) if own else RuntimeError(why)
            obj = math.prod(
                side.obj_shape
                if side is sink or reading is None
                else np_ndarray_type_get_shape(reading)
            )
            index = np.arange(side.elements)
            stream = [taps[lane].gather(index) for lane in range(side.lanes)]
            if any(len(s) % obj for s in stream) or not np.array_equal(
                np.sort(np.concatenate(stream)), index
            ):
                why = (
                    f"{edge}: {side.name}'s lanes do not visit each element once, "
                    f"in whole {side.obj_shape} objects"
                )
                raise Unstageable(why) if own else RuntimeError(why)
            streams.append(stream)
        produced, consumed = streams
        produce = math.prod(
            source.obj_shape if reading is None else np_ndarray_type_get_shape(reading)
        )
        consume = math.prod(sink.obj_shape)
        self.cores = cores
        if cores is not None:
            if bounds[0] is not None:
                raise NotImplementedError(
                    f"{edge}: a restage held in L1 of a joined output's cores, "
                    f"bounded per call, is not built yet"
                )
            produced = cores.core_streams(produced, produce)
            sizes = {math.prod(np_ndarray_type_get_shape(t)) for t in cores.obj_types}
            if len(sizes) != 1:
                raise NotImplementedError(
                    f"{edge}: a restage held in L1 of cores writing slots of "
                    f"{sorted(sizes)} elements is not built yet"
                )
            (produce,) = sizes
        self.produce = produce
        # A memtile's rounds are fixed at build: a short round would stall it,
        # so both sides must move whole rounds.
        if (bounds[0] is None) != (bounds[1] is None):
            raise Unstageable(
                f"{edge}: one side is bounded per call and the other moves its "
                f"whole buffer"
            )
        produced_bound, consumed_bound = bounds
        if produced_bound is not None:
            assert consumed_bound is not None, "both sides bounded, checked above"
            graph_p, rows_p, round_p, _ = produced_bound
            graph_c, rows_c, round_c, _ = consumed_bound
            # One round count works for every value only where both extents
            # are one linear expression of it, a round apart.
            if (
                graph_p is None
                or graph_c is None
                or graph_p.value.name != graph_c.value.name
                or not (graph_p.linear and graph_c.linear)
                or round_p != round_c
                or graph_p.scale * rows_c != graph_c.scale * rows_p
                or graph_p.bias * rows_c != graph_c.bias * rows_p
            ):
                raise Unstageable(
                    f"{edge}: bounded per call by "
                    f"{None if graph_p is None else graph_p.name} in rounds of "
                    f"{round_p} elements and by "
                    f"{None if graph_c is None else graph_c.name} in rounds of "
                    f"{round_c}: not one graph value moving whole rounds alike"
                )
        units = (
            (None, None)
            if bounds[0] is None or bounds[1] is None
            else (bounds[0][3], bounds[1][3])
        )

        dev = sink.op.dev
        if dev is None:
            raise Unresolvable("Staging needs a bound device")
        tm = get_target_model(dev.resolve())
        row = next(r for r in range(tm.rows()) if tm.is_mem_tile(0, r))
        self.fan_in = tm.get_num_dest_switchbox_connections(0, row, WireBundle.DMA)
        self.fan_out = tm.get_num_source_switchbox_connections(0, row, WireBundle.DMA)
        # Each memtile channel's descriptor ids, by direction (``unplaced``).
        self.reach = {
            "in": [
                tuple(tm.get_bd_id_range_for_channel(0, row, c))
                for c in range(self.fan_in)
            ],
            "out": [
                tuple(tm.get_bd_id_range_for_channel(0, row, c))
                for c in range(self.fan_out)
            ],
        }
        self.capacity = tm.get_mem_tile_size()
        self.holder = "a memtile"
        if held:
            self.capacity = tm.get_local_memory_size()
            self.holder = "a core tile"
        self.item = bfp.itemsize(sink.dtype)

        self.groups: list[tuple[list[int], list[int], list[int], list[int]]] = []
        self.walks: list[TensorAccessPattern | None] = []
        # Per group, each round's elements by their place as joined, in the
        # order its sink lanes read them (None where in order), and the
        # descriptors the memtile's walk of a round takes.
        self.orders: list[np.ndarray | None] = []
        self.round_bds: list[int] = []
        self.rounds: list[int] = []
        owner = np.empty(source.elements, dtype=np.int64)
        for lane, stream in enumerate(produced):
            owner[stream] = lane
        reader = np.empty(sink.elements, dtype=np.int64)
        for lane, stream in enumerate(consumed):
            reader[stream] = lane
        # Lanes sharing an element are one group: source lanes first, then sink's.
        sources = len(produced)
        label = list(range(sources + sink.lanes))
        for p, c in np.unique(np.stack([owner, reader], axis=1), axis=0).tolist():
            a, b = label[p], label[sources + c]
            label = [a if x == b else x for x in label]
        for group in dict.fromkeys(label[sources:]):
            outs = [j for j in range(sink.lanes) if label[sources + j] == group]
            if len(outs) == 1:
                lanes, first = np.unique(owner[consumed[outs[0]]], return_index=True)
                ins = [int(k) for k in lanes[np.argsort(first)]]
            else:
                ins = sorted(
                    (k for k in range(sources) if label[k] == group),
                    key=lambda k: int(produced[k].min()),
                )
                lanes, first = np.unique(
                    reader[np.concatenate([produced[k] for k in ins])],
                    return_index=True,
                )
                outs = [int(j) for j in lanes[np.argsort(first)]]
            rounds = math.gcd(
                *(len(produced[k]) // produce for k in ins),
                *(len(consumed[j]) // consume for j in outs),
            )
            # The most rounds, so the smallest memtile object, whose slots
            # must still be whole 32-bit words.
            unwalked: str | None = None
            for k in range(rounds, 0, -1):
                taken = [len(produced[i]) // k for i in ins]
                given = [len(consumed[j]) // k for j in outs]
                if rounds % k or any(s * self.item % 4 for s in taken + given):
                    continue
                joined = np.concatenate(
                    [produced[i].reshape(k, -1) for i in ins], axis=1
                )
                wanted = np.concatenate(
                    [consumed[j].reshape(k, -1) for j in outs], axis=1
                )
                if np.array_equal(joined, wanted):
                    walk, order, bds = None, None, 1
                    break
                # Each round's elements, read off the memtile in the sink's
                # order: one walk, the same every round.
                order = np.argsort(joined, axis=1)
                at = np.take_along_axis(
                    order,
                    np.stack(
                        [
                            np.searchsorted(j[o], w)
                            for j, o, w in zip(joined, order, wanted, strict=True)
                        ]
                    ).clip(0, joined.shape[1] - 1),
                    axis=1,
                )
                if (
                    not np.array_equal(np.take_along_axis(joined, at, axis=1), wanted)
                    or (at != at[0]).any()
                ):
                    continue
                order, bds = at[0], 1
                found = _walk(order)
                walk = (
                    None
                    if found is None or found[0] != 0
                    else TensorAccessPattern((joined.shape[1],), 0, found[1], found[2])
                )
                # Held, a round lands piece by piece (placed): no memtile
                # walks it.
                if held:
                    break
                if walk is None:
                    continue
                # The memtile moves a round by the chain of descriptors its
                # walk takes, one where it holds it.
                try:
                    bds = dev.objectfifo_walk_bds(
                        0, row, walk, sink.dtype, length=joined.shape[1]
                    )
                except ValueError as e:
                    unwalked = unwalked or f"{walk}: {e}"
                    continue
                break
            else:
                if unwalked is not None:
                    raise NotImplementedError(
                        f"{edge}: a round of lanes {ins} of {source.name} read "
                        f"off its memtile in {sink.name}'s order by a walk no "
                        f"chain of a memtile's descriptors takes is not built "
                        f"yet: {unwalked}"
                    )
                raise Unstageable(
                    f"{edge}: no round of lanes {ins} of {source.name}, joined "
                    f"in turn, holds lanes {outs} of {sink.name} in an order "
                    f"one memtile walk reads in their host order"
                )
            whole = sum(taken)
            if whole * self.item > self.capacity:
                raise PastMemtile(
                    f"{edge}: a round of {whole} elements is past "
                    f"{self.holder}'s {self.capacity} bytes"
                )
            tile_p, tile_c = units
            if tile_p is not None and any(
                tile_p % s or tile_p // s * g != tile_c for s in taken for g in given
            ):
                raise Unstageable(
                    f"{edge}: a call's bound moves {tile_p}-element tiles of "
                    f"{source.name} and {tile_c} of {sink.name}, not whole "
                    f"rounds of slots {taken} into {given}"
                )
            self.groups.append((ins, taken, outs, given))
            self.walks.append(walk)
            self.orders.append(order)
            self.round_bds.append(bds)
            self.rounds.append(k)
        # Per piece: its source lane, sink lane, offsets in each one's slot
        # of a round, and elements. A round read in another order lands each
        # piece in a run of its sink lane's slot by a walk of a core tile's
        # (``placed``), None where none lands it or the piece is no run of
        # its source lane's slot.
        self.pieces: list[tuple[int, int, int, int, int]] = []
        self.placed: dict[tuple[int, int], TensorAccessPattern | None] = {}
        # Each walk's descriptors an object on a core tile, a chain where one
        # does not hold it (Device.objectfifo_walk_bds); a walk no chain
        # takes, why not.
        self.walk_bds: dict[tuple[int, int] | None, int] = {}
        self.unwalked: str | None = None
        core = next(r for r in range(tm.rows()) if tm.is_core_tile(0, r))
        walk = None if cores is None else cores.core_walk
        if walk is not None:
            try:
                self.walk_bds[None] = dev.objectfifo_walk_bds(
                    0, core, walk, source.dtype, length=produce
                )
            except ValueError as e:
                self.unwalked = str(e)
        for (ins, taken, outs, given), order in zip(
            self.groups, self.orders, strict=True
        ):
            starts = list(itertools.accumulate(taken[:-1], initial=0))
            ends = list(itertools.accumulate(given[:-1], initial=0))
            # Each element of a round, by its place as joined: its place as read.
            lands = np.arange(sum(taken))
            if order is not None:
                lands[order] = np.arange(sum(taken))
            for k, at, slot in zip(ins, starts, taken):
                mine = lands[at : at + slot]
                for j, to, size in zip(outs, ends, given):
                    inside = np.flatnonzero((mine >= to) & (mine < to + size))
                    if not len(inside):
                        continue
                    lo, hi = int(inside[0]), int(inside[-1]) + 1
                    where = mine[lo:hi] - to
                    first = int(where.min())
                    self.pieces.append((k, j, lo, first, hi - lo))
                    run = first + np.arange(hi - lo)
                    if np.array_equal(where, run):
                        continue
                    found = _walk(where - first)
                    self.placed[(k, j)] = None
                    if (
                        found is None
                        or found[0] != 0
                        or len(inside) != hi - lo
                        or not np.array_equal(np.sort(where), run)
                    ):
                        continue
                    tap = TensorAccessPattern((hi - lo,), 0, found[1], found[2])
                    try:
                        self.walk_bds[(k, j)] = dev.objectfifo_walk_bds(
                            0, core, tap, sink.dtype, length=hi - lo
                        )
                    except ValueError:
                        continue
                    self.placed[(k, j)] = tap
        self.pairs = [(k, j) for k, j, p, c, _ in self.pieces if p == 0 and c == 0]
        self.links: list[tuple[Any, ...]] = []

    def build(self) -> list[ObjectFifo]:
        """Wire each group at memtiles over ends of ``source``'s lanes (``Operand.reader``).

        One sink lane is a join of its group's source lanes. Several are a
        split of a round: of the source lane's own fifo where a round is
        one of its objects, else of the source lanes joined into rounds.
        ``later``, a group's rounds join in a pool a call deep.

        ``held``, the sink's fifos are made held in L1 instead
        (``held_fifos``), linked by ``wire``.

        Returns:
            Per lane of ``sink``, the fifo it reads, of ``sink``'s ``obj_type`` at
            its consumers.
        """
        if self.held:
            return self.held_fifos()
        source, sink = self.source, self.sink
        fifos: list[Any] = [None] * sink.lanes
        for group, ((ins, taken, outs, given), walk, pool) in enumerate(
            zip(self.groups, self.walks, self.pooled(sink.chosen_depth), strict=True)
        ):
            ends = [source.reader(k, least=sink.least_depth) for k in ins]
            if len(outs) == 1:
                fifos[outs[0]] = self.joined(ends, taken, pool, sink.obj_type, walk)
                continue
            if self.direct(group):
                end = ends[0]
            else:
                end = self.joined(ends, taken, pool, None, walk).cons()
            for k, out in zip(outs, self.split(end, given)):
                fifos[k] = out
        return fifos

    def descriptors(self, pools: Sequence[int]) -> int:
        """Return the buffer descriptors the memtile pool taking most takes, each group's last ``pools`` rounds deep (``levels``)."""
        return max(
            rounds * (sum(ins) + sum(outs))
            for group in self.levels(pools)
            for ins, outs, _, rounds in group
        )

    def memory(self, pools: Sequence[int]) -> int:
        """Return the bytes the memtile pool holding most holds, each group's last ``pools`` rounds deep (``levels``)."""
        return self.item * max(
            rounds * elements
            for group in self.levels(pools)
            for _, _, elements, rounds in group
        )

    def unplaced(self, pools: Sequence[int]) -> str | None:
        """Return why a memtile pool's ends take more descriptors than their channels submit, its last pools ``pools`` rounds deep; else None.

        Each end of a pool is a DMA channel of the memtile, its direction's,
        and takes its descriptors a round, ``rounds`` times, from the ids that
        channel submits (``get_bd_id_range_for_channel``). Channels whose ids
        are one range share them, in either direction: on a memtile, the even
        channels the low half and the odd ones the high. Held to that, as the
        dialect allocates them, the pool's ends must fit some choice of
        channels.
        """
        reach = self.reach
        ranges = sorted(set(reach["in"]) | set(reach["out"]))
        for group in self.levels(pools):
            for ins, outs, _, rounds in group:
                ends = sorted(
                    [("in", rounds * n) for n in ins]
                    + [("out", rounds * n) for n in outs],
                    key=lambda end: -end[1],
                )
                used = {r: 0 for r in ranges}
                taken = {(r, d): 0 for r in ranges for d in reach}
                if not self._channels(ends, reach, used, taken):
                    return (
                        f"a memtile pool's ends take "
                        f"{[n for d, n in ends if d == 'in']} descriptors in and "
                        f"{[n for d, n in ends if d == 'out']} out, more than "
                        f"their channels' descriptor ids hold "
                        f"({', '.join(f'{last - first} ids at {first}' for first, last in ranges)})"
                    )
        return None

    def _channels(
        self,
        ends: list[tuple[str, int]],
        reach: Mapping[str, list[tuple[int, int]]],
        used: dict[tuple[int, int], int],
        taken: dict[tuple[tuple[int, int], str], int],
    ) -> bool:
        """Return whether ``ends`` each take a channel of their direction in ``reach``, beside the ids ``used`` and channels ``taken``."""
        if not ends:
            return True
        (direction, need), rest = ends[0], ends[1:]
        for first, last in set(reach[direction]):
            ids = (first, last)
            if used[ids] + need > last - first or taken[(ids, direction)] >= reach[
                direction
            ].count(ids):
                continue
            used[ids] += need
            taken[(ids, direction)] += 1
            if self._channels(rest, reach, used, taken):
                return True
            used[ids] -= need
            taken[(ids, direction)] -= 1
        return False

    def levels(
        self, pools: Sequence[int]
    ) -> list[list[tuple[tuple[int, ...], tuple[int, ...], int, int]]]:
        """Return each group's memtile pools as ``build`` lays them out: each pool's ends in and out, by their descriptors a round, elements a round and rounds.

        Each pool is one link's, on a memtile of its own as placed, or more on
        one, which the placer counts. A join of several ends takes a
        descriptor a round for each end in, and its end out one for each slot
        it sends on; a forward, one in and its walk's chain out
        (``round_bds``); a split, one for each slot in, on its end in, and one
        for each end out. A round read by a walk across several ends is
        joined on one memtile and walked out of another. A join of more ends
        than a memtile takes, or a split to more than it sends, joins or
        splits in parts first (``parts``). The inner joins hold their own
        least rounds (``least``); the last join, and the splits after it, the
        group's ``pools`` rounds, a round's two at least. A split of a source
        lane's own objects (``direct``) holds its ``pools`` rounds as they
        are, the lane's end.
        """
        found = []
        for group, (pool, (_, taken, outs, given), walk, bds) in enumerate(
            zip(pools, self.groups, self.walks, self.round_bds, strict=True)
        ):
            if self.direct(group):
                found.append(self._splits(given, pool))
                continue
            last = max(pool, self.least(sum(taken)))
            joins = self._joins(taken, walk, bds, last)
            splits = self._splits(given, last) if len(outs) > 1 else []
            found.append(joins + splits)
        return found

    def direct(self, group: int) -> bool:
        """Return whether group ``group`` splits a source lane's own objects, joining none first.

        Its split reads the lane's end on its memtile, as deep as the edge's
        chosen depth (``Operand.bind``).
        """
        ins, taken, outs, _ = self.groups[group]
        return (
            len(outs) > 1
            and self.walks[group] is None
            and not self.later
            and len(ins) == 1
            and taken[0] == self.produce
        )

    def _joins(
        self, slots: list[int], walk: TensorAccessPattern | None, bds: int, rounds: int
    ) -> list[tuple[tuple[int, ...], tuple[int, ...], int, int]]:
        """Return the pools ``joined`` makes joining ends of ``slots``, the last ``rounds`` deep, read out by ``walk`` in ``bds`` descriptors."""
        if walk is not None and len(slots) > 1:
            return [
                *self._joins(slots, None, 1, self.least(sum(slots))),
                ((1,), (bds,), sum(slots), rounds),
            ]
        if len(slots) > self.fan_in:
            parts = [
                slots[run.start : run.stop]
                for run in self.parts(len(slots), self.fan_in)
            ]
            return [
                *(
                    pool
                    for part in parts
                    for pool in self._joins(part, None, 1, self.least(sum(part)))
                ),
                *self._joins([sum(part) for part in parts], walk, bds, rounds),
            ]
        if len(slots) > 1:
            return [((1,) * len(slots), (len(slots),), sum(slots), rounds)]
        return [((1,), (bds,), sum(slots), rounds)]

    def _splits(
        self, given: list[int], rounds: int
    ) -> list[tuple[tuple[int, ...], tuple[int, ...], int, int]]:
        """Return the pools ``split`` makes sending slots of ``given``, each ``rounds`` deep."""
        if len(given) <= self.fan_out:
            return [((len(given),), (1,) * len(given), sum(given), rounds)]
        runs = self.parts(len(given), self.fan_out)
        return [
            ((len(runs),), (1,) * len(runs), sum(given), rounds),
            *(
                pool
                for run in runs
                for pool in self._splits(given[run.start : run.stop], rounds)
            ),
        ]

    def parts(self, ends: int, most: int) -> list[range]:
        """Return the runs of ``ends`` a join or a split takes in parts, ``most`` a memtile's fan-in or fan-out.

        All of them in one where a memtile takes them.
        """
        if ends <= most:
            return [range(ends)]
        size = math.ceil(ends / math.ceil(ends / most))
        return [range(at, min(at + size, ends)) for at in range(0, ends, size)]

    def least(self, elements: int) -> int:
        """Return the rounds of ``elements`` a pool holds at least: two where two fit a memtile, else one."""
        return 2 if 2 * elements * self.item <= self.capacity else 1

    def held_fifos(self) -> list[ObjectFifo]:
        """Make each lane of ``sink``'s fifo, held in L1 lane by lane, and plan the links ``wire`` makes.

        A source lane cut into several pieces is distributed on its core, a
        piece a fifo; a sink lane taking one piece reads that fifo, and one
        taking several joins them on its core into a fifo of its own. A round
        read in another order lands each piece in its run of the sink lane's
        slot by a walk of its own (``placed``). A joined output's cores
        (``cores``) each deliver their slot of a round whole, their fifos
        taking it as one object (``Operand.fifos``), as do plain lanes whose
        slot is several of their rank-1 objects (``delivers``); a sink lane
        whose slot is several of its rank-1 objects drains them off its pool
        in place, a piece at a time (the dialect's asymmetric fifo). A join
        every piece of which lands by DMA sits on a free core tile beside its
        lane's core (``beside``). Every fifo is ``sink``'s ``chosen_depth``
        rounds deep, and a call's at least: a core runs its producer's whole
        call before its consumer's.
        A ``packeted`` sink's distributed pieces into a join ride packet
        flows out of order, sharing the joining core's one input channel
        (``shared`` names those sink lanes), and a ``shared_pieces`` sink's
        pieces leaving their source lane's core ride packet flows from its
        one output channel, each pushed as the core releases the lane's
        object (``sent`` names those source lanes): as each pool holds a
        call, no packet waits on a full pool and stalls the others.

        Returns:
            Per lane of ``sink``, the fifo it reads, of ``sink``'s
            ``obj_type`` at its consumers.

        Raises:
            NotImplementedError: What ``held_gap`` names.
        """
        gap = self.held_gap()
        if gap is not None:
            raise NotImplementedError(gap)
        sink = self.sink
        consume = math.prod(sink.obj_shape)
        cut: dict[int, list[tuple[int, int, int, int, int]]] = {}
        taking: dict[int, list[tuple[int, int, int, int, int]]] = {}
        for piece in self.pieces:
            cut.setdefault(piece[0], []).append(piece)
            taking.setdefault(piece[1], []).append(piece)
        self.depth = depth = max([sink.chosen_depth or 0, *self.rounds])
        elements = np.dtype[sink.dtype]
        slot = {j: g for _, _, outs, given in self.groups for j, g in zip(outs, given)}
        # A sink object not of rank 1, or several a slot, is read as its own
        # type, by DMA.
        read_as = {
            j: None if len(sink.obj_shape) == 1 and g == consume else sink.obj_type
            for j, g in slot.items()
        }
        parts: dict[tuple[int, int], ObjectFifo] = {}
        # A whole source lane's fifo is its producer's: a join taking one by
        # DMA shares its channel only where the lane rides out of order.
        self.shared = {
            j
            for j, pieces in taking.items()
            if sink.packeted
            and len(pieces) > 1
            and all(
                len(cut[k]) > 1 or to == 0 or k in self.source.out_of_order_lanes
                for k, _, _, to, _ in pieces
            )
        }
        # A piece leaves its source lane's core unless its sink lane runs
        # there (``pairs``).
        self.sent = {
            k
            for k, pieces in cut.items()
            if sink.shared_pieces and any((k, p[1]) not in self.pairs for p in pieces)
        }
        packets = Transport.dma(packet=Packet(), out_of_order=True)
        for k, pieces in cut.items():
            if len(pieces) == 1:
                continue
            fifos = [
                ObjectFifo(
                    np.ndarray[(size,), elements],
                    depth=depth,
                    from_stream_per_cons=(
                        self.placed.get((k, j)) if len(taking[j]) == 1 else None
                    ),
                    consumer_obj_type=read_as[j] if len(taking[j]) == 1 else None,
                    transport=(
                        packets
                        if j in self.shared
                        else (
                            Transport.dma(packet=Packet())
                            if k in self.sent and (k, j) not in self.pairs
                            else None
                        )
                    ),
                )
                for _, j, _, _, size in pieces
            ]
            parts |= {(p[0], p[1]): f for p, f in zip(pieces, fifos)}
            self.links.append(("distribute", k, pieces, fifos))
        fifos: list[Any] = [None] * sink.lanes
        for j, pieces in taking.items():
            pieces = sorted(pieces, key=lambda p: p[3])
            if len(pieces) == 1 and (pieces[0][0], j) in parts:
                fifos[j] = parts[(pieces[0][0], j)]
                continue
            fifo = ObjectFifo(
                np.ndarray[(slot[j],), elements],
                depth=depth,
                consumer_obj_type=read_as[j],
            )
            self.links.append(("join", j, pieces, fifo))
            fifos[j] = fifo
        self.piece_fifos = parts
        return fifos

    def held_gap(self) -> str | None:
        """Return what of this restage ``held_fifos`` does not build yet, or None.

        A joined output's cores walking their objects by no chain of a core
        tile's descriptors, a sink lane reading several of its objects a
        round off its pool but whole pieces of rank-1 ones (draining it in
        pieces in place), a source lane's slot of a round of several of its
        objects but where ``delivers`` names it (a joined output's cores
        deliver theirs whole), a round read in another order where a piece
        lands in its run of the sink lane's slot by no walk of a core tile's
        descriptors, or a lane's whole slot lands by one, or a packet-shared
        piece lands by a chain (which an out-of-order end does not take).
        """
        if self.unwalked is not None:
            return (
                f"{self.source.name} -> {self.sink.name}: a restage held in L1 "
                f"of cores walking each object as no chain of a core tile's "
                f"descriptors does is not built yet: {self.unwalked}"
            )
        if self.sink.packeted and any(
            n > 1 for piece, n in self.walk_bds.items() if piece is not None
        ):
            return (
                f"{self.source.name} -> {self.sink.name}: a restage held in L1 "
                f"whose packet-shared pieces land by a chain of descriptors, "
                f"which an out-of-order end does not take, is not built yet"
            )
        consume = math.prod(self.sink.obj_shape)
        if any(
            g != consume and (len(self.sink.obj_shape) != 1 or g % consume)
            for _, _, _, given in self.groups
            for g in given
        ):
            return (
                f"{self.source.name} -> {self.sink.name}: a restage held in L1 "
                f"whose reader takes several of its objects a round off its "
                f"pool, draining it in pieces in place, is not built yet"
            )
        cut = Counter(k for k, *_ in self.pieces)
        if (
            self.cores is None
            and (
                (
                    any(
                        t != self.produce
                        for _, taken, _, _ in self.groups
                        for t in taken
                    )
                    and self.delivers is None
                )
                or any(cut[k] == 1 for k, _ in self.placed)
            )
        ) or any(walk is None for walk in self.placed.values()):
            return (
                f"{self.source.name} -> {self.sink.name}: a restage held in L1 of "
                f"a lane's slot of several objects, or reading a round in another "
                f"order but a piece cut from it at a time, each landing in a run "
                f"of its reader's slot by a core tile's walk, is not built yet"
            )
        return None

    @property
    def beside(self) -> set[int]:
        """The sink lanes whose join sits on a free core tile beside the lane's core, which reads its rank-1 objects there in place.

        A lane running on a source lane's core (``pairs``) whose every piece
        lands by DMA, as none is a whole source lane kept in place in its
        pool: on its own core, the join's pool, channels, descriptors and
        locks would crowd the source lane's.
        """
        if len(self.sink.obj_shape) != 1:
            return set()
        cut = Counter(k for k, *_ in self.pieces)
        taking = Counter(j for _, j, *_ in self.pieces)
        return {
            j
            for k, j, *_ in self.pieces
            if (taking[j] > 1 or cut[k] == 1)
            and j in {i for _, i in self.pairs}
            and j not in self.led_in_place
        }

    @property
    def joined_beside(self) -> bool:
        """Whether every join of this restage sits beside its lane's core (``beside``).

        No core of its own replenishes such a join's channel, so it is re-armed
        every call: its pool holds the call's rounds, and the lane's core
        reads it in place at that depth.
        """
        cut = Counter(k for k, *_ in self.pieces)
        taking = Counter(j for _, j, *_ in self.pieces)
        joins = {j for k, j, *_ in self.pieces if taking[j] > 1 or cut[k] == 1}
        return bool(joins) and joins <= self.beside

    @property
    def led_in_place(self) -> dict[int, int]:
        """Each sink lane whose join a whole source lane leads kept in place in its pool, and that lane.

        Rank 1, landing by no walk, delivering its own objects: its core
        writes the pool its sink lane's core reads.
        """
        cut = Counter(k for k, *_ in self.pieces)
        return {
            j: k
            for k, j, _, to, _ in self.pieces
            if cut[k] == 1
            and to == 0
            and (k, j) not in self.placed
            and self.cores is None
            and self.delivers is None
            and len(self.source.obj_shape) == 1
        }

    @property
    def whole_joined(self) -> set[int]:
        """The source lanes a join takes whole by DMA, with other pieces: each rides an out-of-order packet flow where the join shares its tile's channel (``Operand.out_of_order_lanes``).

        But a lane leading its join in place (``led_in_place``), which moves
        nothing.
        """
        cut = Counter(k for k, *_ in self.pieces)
        taking = Counter(j for _, j, *_ in self.pieces)
        led = self.led_in_place
        return {
            k
            for k, j, *_ in self.pieces
            if cut[k] == 1 and taking[j] > 1 and (led.get(j) != k or j in self.beside)
        }

    @property
    def delivers(self) -> type[np.ndarray] | None:
        """The object each source lane's fifo delivers: its slot of a round, where that is several of its rank-1 objects alike on every lane; else None.

        The dialect's asymmetric fifo: a lane on its link's core fills each
        slot in place a piece at a time, any other sends its objects by DMA
        (``Operand.delivers``).
        """
        slots = {t for _, taken, _, _ in self.groups for t in taken}
        if (
            not self.delivered
            or self.cores is not None
            or len(self.source.obj_shape) != 1
            or len(slots) != 1
            or slots == {self.produce}
            or next(iter(slots)) % self.produce
        ):
            return None
        return np.ndarray[(next(iter(slots)),), np.dtype[self.source.dtype]]

    @property
    def source_fifos(self) -> list[ObjectFifo]:
        """Each source lane's fifo, by index: a joined output's cores' own (``cores``), else its lanes'."""
        if self.cores is not None:
            return [f for fifos in self.source.core_fifos for f in fifos]
        return self.source.lane_fifos

    def wire(
        self,
        source_tiles: Sequence[Any],
        sink_tiles: Sequence[Any],
        homes: Mapping[tuple[str, int], int] | None = None,
    ) -> None:
        """Link what ``held_fifos`` planned: a distribute on its source lane's core, a join on its sink lane's, unless ``homes`` puts it on the other side's.

        ``homes`` maps ``("distribute", source lane)`` to the sink lane, and
        ``("join", sink lane)`` to the source lane, whose core's tile takes the
        link and its pool instead, where the counts put it
        (``compose.choose_homes``). The link's own side writes or reads it
        there in place, as a neighbour; the home core's lanes meet it in place
        on its tile.

        The lane leading a link's pool on its tile, its objects that pool's
        or its slot, rank 1 and moved by nothing that forces a DMA, keeps
        them in the pool (``ObjectFifo.delegate_tile``): in place where its
        core is the link's or a neighbour reaching its memory, else by DMA;
        a core reaches any other slot only as a strided view. A joined
        output's core is read through an end of its own fifo, landing as
        ``placed``.

        Args:
            source_tiles: Each of ``source_fifos``' core tile.
            sink_tiles: Each lane of ``sink``'s core tile.
            homes: The links homed on the other side's core, as above.
        """
        homes = homes or {}
        for kind, lane, pieces, made in self.links:
            homed = (kind, lane) in homes
            if kind == "distribute":
                tile = sink_tiles[homes[(kind, lane)]] if homed else source_tiles[lane]
                end = (
                    self.source_fifos[lane].cons(self.depth)
                    if self.cores is not None
                    else self.source.reader(lane)
                )
                self._shares(end, lane, tile, distributes=True)
                for piece, fifo in zip(pieces, made):
                    # The leading piece a sink lane reads alone, of a rank-1
                    # pool, or one its reader reads on a homed link's tile; a
                    # joined one moves between two links' pools, by DMA.
                    if (
                        (piece[2] == 0 or (homed and sink_tiles[piece[1]] is tile))
                        and sum(q[1] == piece[1] for q in self.pieces) == 1
                        and len(end.object_fifo.shape) == 1
                        and fifo.from_stream_per_cons is None
                        and (len(self.sink.obj_shape) > 1 or in_place(fifo))
                    ):
                        fifo.delegate_tile = tile
                # Pieces sharing the output channel pin it, as push_queue takes,
                # the core writing their pool in place.
                pushed = lane in self.sent and end.object_fifo.delegate_tile is tile
                ObjectFifoLink(
                    end,
                    [
                        f.prod(
                            port=(
                                Port.dma(0)
                                if pushed and (lane, piece[1]) not in self.pairs
                                else None
                            )
                        )
                        for piece, f in zip(pieces, made)
                    ],
                    tile,
                    [],
                    [p[2] for p in pieces],
                )
                continue
            # A join every piece of which lands by DMA sits beside its lane's
            # core, on a free core tile the core reads in place.
            tile = (
                Tile(tile_type=AIETileType.CoreTile)
                if lane in self.beside
                else source_tiles[homes[(kind, lane)]] if homed else sink_tiles[lane]
            )
            ends = []
            # Packets out of order share one channel only where they pin it.
            port = Port.dma(0) if lane in self.shared else None
            for k, j, _, at, _ in pieces:
                placed = self.placed.get((k, j))
                if (k, j) in self.piece_fifos:
                    ends.append(
                        self.piece_fifos[(k, j)].cons(port=port, from_stream=placed)
                    )
                    continue
                end = (
                    self.source_fifos[k].cons(self.depth, from_stream=placed)
                    if self.cores is not None
                    else self.source.reader(
                        k,
                        port=(
                            Port.dma(0) if k in self.source.out_of_order_lanes else None
                        ),
                    )
                )
                if (
                    at == 0 or (homed and source_tiles[k] is tile)
                ) and lane not in self.beside:
                    self._shares(end, k, tile, distributes=False)
                ends.append(end)
            # A link's pool holds one object type: a lone end delivered in
            # objects of its own moves into it by DMA.
            if lane in self.beside or (
                made.consumer_obj_type == made.obj_type
                and (
                    len(ends) > 1
                    or ends[0].object_fifo.consumer_obj_type
                    == ends[0].object_fifo.obj_type
                )
            ):
                made.delegate_tile = tile
            ObjectFifoLink(
                ends,
                made.prod(),
                tile,
                [p[3] for p in pieces] if len(ends) > 1 else [],
                [],
            )

    def _shares(self, end: Any, lane: int, tile: Any, distributes: bool) -> None:
        """Keep ``end``'s fifo's objects in ``tile``'s memory where it can share a link's pool: rank 1, read as written (``in_place``).

        A lane read elsewhere too shares only a distribute's pool, each other
        reader draining a whole-object segment of it there (mlir-aie's
        ``linkedInPlace``), and only filled in whole objects: the dialect
        fills an object in pieces in place for one reader alone.

        Raises:
            NotImplementedError: ``lane`` is filled in pieces and read
                elsewhere too.
        """
        fifo = end.object_fifo
        if not (
            len(fifo.shape) == 1
            and end.from_stream is None
            and in_place(fifo)
            and (distributes or len(self.source.feeds) == 1)
            and not self.source.keeps_host
        ):
            return
        if fifo.consumer_obj_type != fifo.obj_type and len(self.source.feeds) > 1:
            (piece,), (whole,) = (
                np_ndarray_type_get_shape(t)
                for t in (fifo.obj_type, fifo.consumer_obj_type)
            )
            readers = [f"{type(f.op).__name__}.{f.name}" for f in self.source.feeds]
            raise NotImplementedError(
                f"lane {lane} of {type(self.source.op).__name__}."
                f"{self.source.name}, filled {piece} elements a piece into the "
                f"{whole}-element objects its readers {readers} take, held in "
                f"place for one of them, is not built yet: the dialect fills an "
                f"object in pieces in place for one reader only "
                f"(objectfifo.allocate, 1-to-1)"
            )
        fifo.delegate_tile = tile

    def split(self, end: Any, given: list[int]) -> list[ObjectFifo]:
        """Return a memtile split of ``end``'s objects, a fifo a slot of ``given`` in turn, each of ``sink``'s ``obj_type``.

        More slots than a memtile sends split in parts first, each part one
        link's output and the next's input, on another memtile.
        """
        if len(given) > self.fan_out:
            parts = [
                given[run.start : run.stop]
                for run in self.parts(len(given), self.fan_out)
            ]
            spans = [sum(part) for part in parts]
            return [
                fifo
                for part, fifo in zip(
                    parts,
                    end.split(
                        list(itertools.accumulate(spans[:-1], initial=0)),
                        obj_types=[
                            np.ndarray[(span,), np.dtype[self.sink.dtype]]
                            for span in spans
                        ],
                    ),
                    strict=True,
                )
                for fifo in self.split(fifo.cons(), part)
            ]
        return end.split(
            list(itertools.accumulate(given[:-1], initial=0)),
            obj_types=[self.sink.obj_type] * len(given),
        )

    def pooled(self, depth: int | None) -> list[int]:
        """Return the rounds each group's memtile pool holds, ``source``'s lanes ``depth`` objects deep each.

        Two where two rounds fit a memtile, else one: a round is a slot of
        whole objects from each lane it joins, so ``depth`` objects a lane
        take as many rounds as hold them, where that is more. ``later``, a
        call's rounds at least, as is a join two or more of whose lanes ride
        out of order (``Operand.out_of_order_lanes``): on their shared
        channel, a lane a round ahead into a full slot stalls the others'
        packets behind it. Where every join those lanes reach is re-armed
        every call (``Operand.rearmed``), exactly a call's rounds: a deeper
        pool holds nothing more. A ``direct`` split's lane end holds
        ``depth`` as it is.

        Raises:
            NotImplementedError: A join two or more lanes ride out of order
                into cannot hold a call's rounds on a memtile.
        """
        produce = math.prod(self.source.obj_shape)
        pools = []
        for group, ((ins, taken, _, _), rounds) in enumerate(
            zip(self.groups, self.rounds, strict=True)
        ):
            if depth is not None and self.direct(group):
                pools.append(depth)
                continue
            pool = self.least(sum(taken))
            if depth is not None:
                pool = max(pool, *(-(-depth * produce // slot) for slot in taken))
            racing = [k for k in ins if k in self.source.out_of_order_lanes]
            if len(racing) > 1 and rounds * sum(taken) * self.item > self.capacity:
                raise NotImplementedError(
                    f"{type(self.source.op).__name__}.{self.source.name} -> "
                    f"{type(self.sink.op).__name__}.{self.sink.name}: lanes "
                    f"{racing} ride out of order into one memtile pool, which "
                    f"holds a call's {rounds} rounds of {sum(taken)} elements only "
                    f"past {self.holder}'s {self.capacity} bytes; a shallower pool "
                    f"deadlocks their shared channel (COMPILER-FAILURES #30), and "
                    f"a sender-side round barrier is not built yet"
                )
            if len(racing) > 1 and self.source.rearmed:
                pools.append(rounds)
                continue
            pools.append(max(pool, rounds) if self.later or len(racing) > 1 else pool)
        return pools

    def joined(
        self,
        ends: list,
        slots: list[int],
        pool: int,
        read_as: Any,
        walk: TensorAccessPattern | None = None,
    ) -> ObjectFifo:
        """Return a memtile fifo whose objects join ``ends``' objects, ``pool`` of them in its memtile.

        More ends than a memtile takes join in parts first (``parts``), each
        part one link's output and the next's input, on another memtile. A
        join's output moves one end's slot at a time, so a walk across slots
        reads the joined object out of one more memtile, forwarded whole.
        Those inner pools hold their own least rounds (``least``); the last
        holds ``pool``, as ``levels`` counts them. Its consumers' ends keep
        the depths they take.

        Args:
            ends: The producer ends joined into one fifo's objects.
            slots: Each end's slot of the joined object, in elements.
            pool: The objects the last memtile pool holds (``pooled``).
            read_as: The type its consumers read objects as, where given.
            walk: How the memtile reads each joined object out, where not
                in order.
        """
        if walk is not None and len(ends) > 1:
            return self.joined(
                [self.joined(ends, slots, self.least(sum(slots)), None).cons()],
                [sum(slots)],
                pool,
                read_as,
                walk,
            )
        if len(ends) > self.fan_in:
            runs = self.parts(len(ends), self.fan_in)
            return self.joined(
                [
                    self.joined(
                        ends[run.start : run.stop],
                        slots[run.start : run.stop],
                        self.least(sum(slots[run.start : run.stop])),
                        None,
                    ).cons()
                    for run in runs
                ],
                [sum(slots[run.start : run.stop]) for run in runs],
                pool,
                read_as,
                walk,
            )
        obj = np.ndarray[(sum(slots),), np.dtype[self.sink.dtype]]
        fifo = ObjectFifo(
            obj,
            depth=pool,
            consumer_obj_type=None if read_as in (None, obj) else read_as,
            to_stream=walk,
        )
        # One source is a forward, which takes no offsets.
        offsets = list(itertools.accumulate(slots[:-1], initial=0))
        ObjectFifoLink(
            ends, fifo.prod(), AnyMemTile, offsets if len(ends) > 1 else [], []
        )
        return fifo


class Slicing(Staging):
    """``source``'s lanes gathered whole on a memtile, each of several inputs reading its slice of it.

    Each sink reads part of what ``source`` makes, from the element of
    ``source`` its slice starts at. A memtile holds all of ``source``, its
    lanes joined in element order (``Staging.joined``), and one split sends
    each sink its slice in turn, so the slices, in order of their starts,
    cover ``source`` end to end. Derived from both sides' ``transfers()``.

    ``held``, the slices are read in place on ``source``'s core instead: its
    one lane's one object a call is the pool a split on that core shares
    with every sink, each reading its slice as its one object a call. Each
    sink's lane runs on ``source``'s lane's core (``pairs``); ``build``
    makes the sinks' fifos, and ``wire`` links them once the core's tile is
    known.

    Args:
        source: The output sliced.
        sinks: Each one-lane input and the element of ``source`` its slice
            starts at.
        held: Read the slices in place on ``source``'s core, not off a
            memtile.

    Raises:
        ValueError: A side moves a per-call length; ``source``'s lanes do not
            each move one run of its elements in order; a sink is not one
            lane moving its slice in order, or of ``source``'s type; fewer
            than two slices, or more than a memtile sends, or slices that do
            not cover ``source`` end to end; ``source`` is past a memtile's
            memory; or, ``held``, ``source`` moves more than one lane's one
            object a call, or a sink more than one object.
    """

    def __init__(
        self, source: Operand, sinks: Sequence[tuple[Operand, int]], held: bool = False
    ) -> None:
        edge = f"{type(source.op).__name__}.{source.name}'s slices"
        self.source, self.held = source, held
        # It slices its source's lanes (``source_fifos``), never a join's cores.
        self.cores = None
        self.pairs = [(0, 0)]
        self.links: list[tuple[Any, ...]] = []
        self.sinks = sorted(sinks, key=lambda s: s[1])
        self.sink = self.sinks[0][0]
        streams = []
        for side in (source, *(s for s, _ in self.sinks)):
            transfers = side.transfers(side.op.dev)
            if any(w is not None for _, _, w, _ in transfers):
                raise ValueError(
                    f"{edge}: {side.name}'s lanes move a per-call length; a slice "
                    f"bounded per call is not built yet"
                )
            if side is not source and (side.lanes != 1 or side.dtype != source.dtype):
                raise ValueError(
                    f"{edge}: {side.name} reads {side.lanes} lanes of "
                    f"{bfp.dtype_name(side.dtype)}; a slice is read on one lane of "
                    f"{bfp.dtype_name(source.dtype)}"
                )
            taps = {lane: tap for lane, tap, _, _ in transfers}
            index = np.arange(side.elements)
            streams.append([taps[lane].gather(index) for lane in range(side.lanes)])
        produced = sorted(streams[0], key=lambda s: int(s[0]))
        self.lanes = sorted(range(source.lanes), key=lambda k: int(streams[0][k][0]))
        if not np.array_equal(np.concatenate(produced), np.arange(source.elements)):
            raise ValueError(
                f"{edge}: {source.name}'s lanes do not each move one run of its "
                f"elements in order"
            )
        starts = [at for _, at in self.sinks]
        reach = [at + s.elements for s, at in self.sinks]
        unread = [
            f"{type(s.op).__name__}.{s.name}"
            for (s, _), (stream,) in zip(self.sinks, streams[1:], strict=True)
            if not np.array_equal(stream, np.arange(s.elements))
        ]
        if unread:
            raise ValueError(
                f"{edge}: {', '.join(unread)} do not read their slice in order"
            )
        if (
            len(self.sinks) < 2
            or starts[0] != 0
            or starts[1:] != reach[:-1]
            or reach[-1] != source.elements
        ):
            raise ValueError(
                f"{edge}: slices from elements {starts} to {reach} do not cover "
                f"{source.name}'s {source.elements} end to end, in two or more"
            )
        dev = source.op.dev
        if dev is None:
            raise Unresolvable("Slicing needs a bound device")
        tm = get_target_model(dev.resolve())
        row = next(r for r in range(tm.rows()) if tm.is_mem_tile(0, r))
        self.fan_in = tm.get_num_dest_switchbox_connections(0, row, WireBundle.DMA)
        self.fan_out = tm.get_num_source_switchbox_connections(0, row, WireBundle.DMA)
        self.capacity = tm.get_mem_tile_size()
        self.holder = "a memtile"
        if held:
            self.capacity = tm.get_local_memory_size()
            self.holder = "a core tile"
        self.item = bfp.itemsize(source.dtype)
        # Held, every slice is read in place: no channel sends it.
        if not held and len(self.sinks) > self.fan_out:
            raise ValueError(
                f"{edge}: {len(self.sinks)} slices, more than a memtile's "
                f"{self.fan_out} sending channels"
            )
        if source.elements * self.item > self.capacity:
            raise ValueError(
                f"{edge}: {source.name}'s {source.elements * self.item} bytes are "
                f"past {self.holder}'s {self.capacity}"
            )
        self.slots = [len(streams[0][k]) for k in self.lanes]
        if held and (
            source.lanes != 1
            or math.prod(source.obj_shape) != source.elements
            or any(math.prod(s.obj_shape) != s.elements for s, _ in self.sinks)
        ):
            raise ValueError(
                f"{edge}: held in L1, a slice is read in place only as one "
                f"object of its producer's one lane's one object a call"
            )

    def build(self) -> list[ObjectFifo]:
        """Wire the memtile over ends of ``source``'s lanes (``Operand.reader``).

        ``held``, make each sink's fifo, as deep as ``source``'s lane, for
        ``wire`` to link on ``source``'s core.

        Returns:
            Per sink, in order of their starts (``sinks``), the fifo it
            reads, of its ``obj_type``.
        """
        source = self.source
        if self.held:
            depth = source.lane_fifos[0].depth
            fifos = [ObjectFifo(s.obj_type, depth=depth) for s, _ in self.sinks]
            self.links = [("distribute", 0, fifos)]
            for sink, _ in self.sinks:
                source.feeds.append(sink)
            return fifos
        if source.keeps_host:
            # The host's drain keeps each lane's bound end.
            source.read_lanes.update(range(source.lanes))
        least = max((s.least_depth or 0 for s, _ in self.sinks), default=0) or None
        whole = self.joined(
            [source.reader(k, least=least) for k in self.lanes],
            self.slots,
            self.least(sum(self.slots)),
            None,
        )
        fifos = whole.cons().split(
            [at for _, at in self.sinks],
            obj_types=[s.obj_type for s, _ in self.sinks],
        )
        for sink, _ in self.sinks:
            source.feeds.append(sink)
        return fifos

    def wire(
        self,
        source_tiles: Sequence[Any],
        sink_tiles: Sequence[Any],
        homes: Mapping[tuple[str, int], int] | None = None,
    ) -> None:
        """Link what ``build`` made, held: a split on ``source``'s lane's core, every slice read in place.

        Once: each sink's edge asks, and the first links them all.

        Args:
            source_tiles: ``source``'s lane's core tile.
            sink_tiles: The sink's core tile, ``source``'s lane's.
            homes: None or empty: the composer homes no slice's split.
        """
        assert not homes, "the composer homes no slice's split"
        if not self.links:
            return
        ((_, lane, fifos),) = self.links
        self.links = []
        tile = source_tiles[lane]
        end = self.source.reader(lane)
        self._shares(end, lane, tile, distributes=False)
        for fifo in fifos:
            fifo.delegate_tile = tile
        ObjectFifoLink(
            end, [f.prod() for f in fifos], tile, [], [at for _, at in self.sinks]
        )


def in_place(fifo: ObjectFifo) -> bool:
    """Return whether nothing forces ``fifo`` through a DMA: no walk to or from the stream, no repeat, no DMA transport, one object type.

    Or rank-1 objects its consumer takes a whole number of at once, which its
    producer fills in place a piece at a time (the dialect's asymmetric fifo).
    """
    taken, made = (
        np_ndarray_type_get_shape(t) for t in (fifo.consumer_obj_type, fifo.obj_type)
    )
    return (
        fifo.to_stream is None
        and fifo.from_stream_per_cons is None
        and fifo.repeat_count is None
        and (fifo.transport is None or fifo.transport.mode != "dma")
        and (
            fifo.consumer_obj_type == fifo.obj_type
            or (len(taken) == len(made) == 1 and taken[0] % made[0] == 0)
        )
    )


def _walk(index: np.ndarray) -> tuple[int, list[int], list[int]] | None:
    """Return ``(offset, sizes, strides)`` of the strided walk visiting ``index`` in order, outermost dimension first, or None where none does.

    Each dimension is the longest run at one stride that divides what is
    left into rows alike; the rows' starts are the next one out.
    """
    rest = np.asarray(index, dtype=np.int64)
    sizes: list[int] = []
    strides: list[int] = []
    while len(rest) > 1:
        step = int(rest[1] - rest[0])
        off = np.flatnonzero(np.diff(rest) != step)
        run = int(off[0]) + 1 if len(off) else len(rest)
        for n in range(run, 1, -1):
            if len(rest) % n:
                continue
            rows = rest.reshape(-1, n)
            if np.array_equal(
                rows - rows[:, :1], np.broadcast_to(step * np.arange(n), rows.shape)
            ):
                break
        else:
            return None
        sizes.insert(0, n)
        strides.insert(0, step)
        rest = rows[:, 0]
    return int(rest[0]), sizes or [1], strides or [1]


def concrete(values, where) -> tuple[int, ...]:
    """Return a static pattern's sizes, strides or offset as ints.

    Args:
        values: Entries read off a ``TensorAccessPattern``, which mlir-aie
            types as possibly symbolic.
        where: What they were read from, for the error.

    Raises:
        TypeError: An entry is a symbolic value; only a per-call bound makes
            one, never a pattern an operator builds.
    """
    out = tuple(int(v) for v in values if isinstance(v, (int, np.integer)))
    if len(out) != len(values):
        raise TypeError(f"{where}: a symbolic size, stride or offset, read as static")
    return out


def viewed(view: TensorAccessPattern, tap: TensorAccessPattern) -> TensorAccessPattern:
    """Return ``tap``, a walk of the contiguous tensor ``view.sizes`` shapes, as a walk of the buffer ``view`` walks.

    Each of ``tap``'s dimensions steps along one axis of that tensor, its
    stride a whole number of the axis's elements; or it runs on past the
    axis in whole walks of it, and walks a dimension for each axis it
    crosses.

    Raises:
        ValueError: A dimension of ``tap`` steps across the tensor's axes
            other than in whole walks of one, or past one, or ``tap`` walks
            another tensor's elements.
    """
    shape = concrete(view.sizes, view)
    units = [math.prod(shape[i + 1 :]) for i in range(len(shape))]
    if math.prod(concrete(tap.tensor_dims, tap)) != math.prod(shape):
        raise ValueError(f"{tap} walks {tap.tensor_dims}, not the {shape} {view} views")
    (start,) = concrete((tap.offset,), tap)
    index = []
    for unit in units:
        at, start = divmod(start, unit)
        index.append(at)
    reach = list(index)
    sizes, strides = [], []
    for size, stride in zip(concrete(tap.sizes, tap), concrete(tap.strides, tap)):
        if size == 1 or stride == 0:
            sizes.append(size)
            strides.append(0)
            continue
        walk = (stride, size)
        axis = next((i for i, u in enumerate(units) if stride % u == 0), None)
        pieces = []
        while axis is not None and (stride // units[axis]) * (size - 1) >= shape[axis]:
            step = stride // units[axis]
            inner = shape[axis] // step
            if (
                axis == 0
                or inner * step != shape[axis]
                or size % inner
                or index[axis] >= step
            ):
                axis = None
                break
            pieces.insert(0, (axis, inner, step))
            size, stride, axis = size // inner, stride * inner, axis - 1
        if axis is None:
            raise ValueError(
                f"{tap} steps {walk[0]} elements {walk[1]} times, across the axes "
                f"of the {shape} {view} views"
            )
        for axis, size, step in [(axis, size, stride // units[axis]), *pieces]:
            reach[axis] += step * (size - 1)
            sizes.append(size)
            strides.append(step * concrete(view.strides, view)[axis])
    if any(r >= n for r, n in zip(reach, shape)):
        raise ValueError(f"{tap} walks past the {shape} {view} views")
    (base,) = concrete((view.offset,), view)
    offset = base + sum(i * s for i, s in zip(index, concrete(view.strides, view)))
    return TensorAccessPattern(view.tensor_dims, offset, sizes, strides)


def axis_of(dims: tuple, name: str, op) -> int | None:
    """Return the axis of ``dims`` resolved on ``op`` that the parameter ``name`` sizes.

    Or None. A ``T | None`` dimension that is None is left out, and a
    ``Select`` is the branch its flag picks.
    """
    axis = 0
    for d in dims:
        if isinstance(d, Select):
            branch = d.branch(op)
            if branch is None:
                raise TypeError(
                    "a Select() with a None branch picks no stream, not a dimension"
                )
            inner = axis_of(branch, name, op)
            if inner is not None:
                return axis + inner
            axis += len(resolve(branch, op))
            continue
        if isinstance(d, OperatorParam):
            if d.name in op.declaration.nullable and vars(op)[d.name] is None:
                continue
            if d.name == name:
                return axis
        axis += 1
    return None
