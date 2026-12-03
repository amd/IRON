# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Composition: a sequence's designs as one module, mlir-aie's ``Program.compose``.

A ``DeviceConfiguration`` per array, designs of one array sharing their
device, and a main one whose runtime sequence configures and runs them in
turn.
"""

from __future__ import annotations

import dataclasses
import hashlib
import itertools
import logging
import math
import re
import signal
import subprocess
import tempfile
from collections import Counter
from collections.abc import (
    Callable,
    Collection,
    Hashable,
    Iterable,
    Iterator,
    Mapping,
    Sequence,
)
from pathlib import Path
from typing import Any

import aie.utils.config as aie_config
import numpy as np
from aie import ir
from aie.dialects import aie as aie_d
from aie.dialects import memref, vector
from aie.dialects.aie import AIETileType, WireBundle, get_target_model
from aie.dialects.aiex import npu_load_pdi
from aie.extras.dialects.arith import constant
from aie.helpers.npdtypes import np_ndarray_type_get_dtype, np_ndarray_type_get_shape
from aie.helpers.taplib import TensorAccessPattern
from aie.helpers.util import np_dtype_to_mlir_type, np_ndarray_type_to_memref_type
from aie.iron import (
    Buffer,
    CascadeFlow,
    DeviceConfiguration,
    Flow,
    ObjectFifo,
    Program,
    Resident,
    Runtime,
    Worker,
)
from aie.iron.controlflow import range_
from aie.iron.dataflow.objectfifo import ObjectFifoHandle, ObjectFifoLink
from aie.iron.device import Device, Tile
from aie.utils import bfp
from aie.utils.compile.jit.compilabledesign import compile_context

from ..declare import Operator
from ..declare.composition import Switch, Unschedulable
from ..declare.operand import (
    JOIN_PIECES,
    CoupledPacketFills,
    Operand,
    OutOfOrderSlots,
    Slicing,
    Staging,
    Unstageable,
    in_place,
    lane_streams,
)
from ..declare.rtp import Rtp
from ..design import (
    BuiltArray,
    DissolvedArray,
    OperatorDesign,
    SplicedArray,
    configuration,
    identities,
)
from ..elementwise import Elementwise, FinishStep, Rowwise
from .step import BufferRef, Edge, EdgeKind, Fusion, FusionKind

logger = logging.getLogger(__name__)

# The shim DMA addresses host memory in 32-bit words, so every buffer handed
# to a sub-design must start on one.
SHIM_ADDRESS_ALIGNMENT = 4

# One cascade word, 512 bits on aie2 and aie2p (``aie.put_cascade``'s verifier).
CASCADE_BYTES = 64

# aiecc's own placement, lowering, buffer address and routing stages.
# Loaded as control packets, the placer also reserves each shim's overlay
# channel and the router routes the overlay, as aiecc's stages do.
_FIT_PIPELINE = (
    "builtin.module(aie-resource-stages{{placer={placer} "
    "load-pdi-to-ctrl-pkt={streams}}})"
)


SEQUENTIAL, ANNEALED = "sequential_placer", "sa_placer"

# Placements here take seconds; the sequential placer has run 19 min on one
# composed module (a pre-norm MLP's configuration), and the annealing one 26
# on a pack no placement fits.
PLACE_SECONDS = 300.0
# The placers every build tries in turn, whatever its packaging, and fit with
# it (``placement``): aiecc places with its default, so a device only the
# annealing placer places is placed before it (an xclbin's module, a full
# ELF's annealed devices).
PLACERS = (SEQUENTIAL, ANNEALED)

# The sequential placer's diagnostic where no shim tile has a channel left.
SHIM_SHORT = "DMA channel(s) free"

# A refusal of a design past one packet id space, the device's: no
# placement changes it.
PACKET_IDS_PAST = "max number of packet IDs reached"

# The sequential placer's tally where no tile of a type has the channels a
# logical tile needs left, after its own assignments.
_CHANNELS_LEFT = re.compile(
    r"has (\d+) input/(\d+) output DMA channel\(s\) free: all \d+ \w+\(s\) are "
    r"at (\d+)/(\d+) input, (\d+)/(\d+) output channels used"
)

# A placement ended for its time or killed by the host: no verdict of the
# design's, so not kept.
TRANSIENT = ("the compiler hung", "the compiler was killed")


# An xclbin's per-call values are its sequences' scalars; a dissolved step has none.
DISSOLVED_PER_CALL_ON_XCLBIN = (
    "a step dissolved into its neighbour's DMA at a per-call offset on an xclbin "
    "per step is not built yet: the offset is a dispatch scalar of the step's own "
    "sequence, which it does not run"
)

# Each packed group's or lone fusion's placer and the diagnostic where none
# routes it, by its designs' identities or the fusion's symbol.
_placed: dict[Hashable, tuple[str, str | None]] = {}

# Whether a plain pack's host fills ride packet flows, by its designs'
# identities, shared words and overlay, as ``placement`` chooses for it.
_packeted: dict[Hashable, bool] = {}


class CoResidenceError(ValueError):
    """The designs cannot share one device configuration."""


@dataclasses.dataclass(frozen=True)
class KeptLane:
    """One lane of a buffer kept on chip (``Operator.resident``), as every configuration of its image holds it.

    Attributes:
        buffer: The symbol the buffer's data is kept by.
        lane: The lane's index: its global is ``{buffer}_{lane}``.
        count: Its elements.
        dtype: Their scalar type.
        column: The column of the memtile it is pinned to.
    """

    buffer: str
    lane: int
    count: int
    dtype: Any
    column: int


def hold(configured: DeviceConfiguration, lanes: Sequence[KeptLane], device) -> None:
    """Give ``configured`` a placeholder of each of ``lanes`` on its pinned memtile.

    The placer and the allocator then keep the configuration's own buffers
    off the lane's bytes (mlir-aie settles every holder of a global at one
    address), its pools spilling to a neighbour memtile or refused where
    they do not fit beside it.
    """
    model = get_target_model(device.resolve())
    row = next(r for r in range(device.rows) if model.is_mem_tile(0, r))
    for lane in lanes:
        kept = np.ndarray[(lane.count,), np.dtype[lane.dtype]]
        configured.add_buffer(
            Buffer(
                kept,
                tile=Tile(lane.column, row),
                resident=Resident(kept, f"{lane.buffer}_{lane.lane}"),
                name=f"{lane.buffer}_{lane.lane}_held",
            )
        )


@dataclasses.dataclass(frozen=True)
class Packing:
    """A partition of a sequence's designs into device configurations.

    A design in no group (or a group of one) has its own.
    """

    groups: tuple[tuple[str, ...], ...] = ()
    # Designs whose device routes only as the annealing placer places it; out
    # of the repr, so an image without one keeps its cache key.
    annealed: tuple[str, ...] = dataclasses.field(default=(), repr=False)
    # A group that does not place refuses the image (CoResidenceError) where
    # it would otherwise run unpacked: a tuner's check builds what it names.
    required: bool = dataclasses.field(default=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        seen: set[str] = set()
        for group in self.groups:
            for design in group:
                if design in seen:
                    raise ValueError(f"{design} is packed into two groups")
                seen.add(design)

    def group_of(self, design: str) -> tuple[str, ...]:
        for group in self.groups:
            if design in group and len(group) > 1:
                return group
        return (design,)

    def device_of(self, design: str) -> str:
        group = self.group_of(design)
        return design if len(group) == 1 else self.device_name(group)

    def devices(self, designs: Iterable[str]) -> dict[str, tuple[str, ...]]:
        """Each device symbol and the designs it carries, in first-use order."""
        out: dict[str, tuple[str, ...]] = {}
        for design in designs:
            out.setdefault(self.device_of(design), self.group_of(design))
        return out

    def sharing(self, arrays: Mapping[str, Hashable]) -> Packing:
        """Return this packing with one array's designs in one device.

        ``arrays`` maps each design in first-use order to it.
        """
        order = list(arrays)
        by_array: dict[Hashable, set[str]] = {}
        for design, array in arrays.items():
            by_array.setdefault(array, set()).add(design)
        devices = [set(group) for group in self.groups]
        for mates in by_array.values():
            if len(mates) < 2:
                continue
            touched = [d for d in devices if d & mates]
            union = mates.union(*touched)
            devices = [d for d in devices if not d & mates] + [union]
        return dataclasses.replace(
            self, groups=tuple(tuple(sorted(g, key=order.index)) for g in devices)
        )

    def annealed_devices(self) -> set[str]:
        """Return the device symbols the annealing placer places before the image is built."""
        return {self.device_of(d) for d in self.annealed}

    @staticmethod
    def device_name(group: Sequence[str]) -> str:
        """Return a pack's symbol, independent of its members' order."""
        digest = hashlib.sha256("|".join(sorted(group)).encode()).hexdigest()[:8]
        return f"pack{len(group)}_{digest}"


def unvalued(designs: Mapping[str, OperatorDesign]) -> None:
    """Raise ``CoResidenceError`` where one of ``designs`` is built for an xclbin.

    And takes a per-call value, a dispatch parameter a pack's sequence
    cannot carry.
    """
    for name, design in designs.items():
        if not design.full_elf and design.op.values:
            raise CoResidenceError(
                f"{name} takes per-call value {design.op.values[0].name!r}, a "
                f"dispatch parameter on an xclbin, which a pack does not carry"
            )


# aie.ir re-exports MLIR's compiled bindings with a wildcard import, which
# pyright's stub does not see through: every ir.<X> below is suppressed for it.
def run_placement(
    module: str, pipeline: str, seconds: float = PLACE_SECONDS
) -> tuple[str, str]:
    """Run ``pipeline``, a placer's passes among it, on ``module`` in an ``aie-opt`` of its own, so a crash or hang ends that process, not the caller.

    Every placement a build or fit runs comes here, bounded by ``seconds``.

    Args:
        module: A module's text.
        pipeline: The pass pipeline.
        seconds: How long ``aie-opt`` may run before it counts as hung.

    Returns:
        ``("fits", the module as the pipeline leaves it)``, or
        ``("refused", diagnostic)``, ``("crash", diagnostic)``, ``("hang",
        diagnostic)`` or ``("killed", diagnostic)``: ended by SIGKILL (the
        out-of-memory killer, or a stuck process cleared on a shared host),
        as transient as a hang.
    """
    with tempfile.TemporaryDirectory() as tmp:
        given, left = Path(tmp) / "given.mlir", Path(tmp) / "left.mlir"
        given.write_text(module)
        try:
            done = subprocess.run(
                [
                    str(Path(aie_config.aiecc_path()).with_name("aie-opt")),
                    f"--pass-pipeline={pipeline}",
                    str(given),
                    "-o",
                    str(left),
                ],
                capture_output=True,
                text=True,
                timeout=seconds,
            )
        except subprocess.TimeoutExpired:
            return "hang", f"aie-opt ran past {seconds:g} s running {pipeline}"
        if done.returncode == 0:
            return "fits", left.read_text()
    if done.returncode == -signal.SIGKILL:
        return "killed", f"aie-opt was killed running {pipeline}"
    if done.returncode < 0 or "Stack dump" in done.stderr:
        return "crash", done.stderr[-4000:]
    # A refusal's error leads its diagnostic; the op dump after it can run long.
    lines = done.stderr.splitlines()
    first = next((i for i, line in enumerate(lines) if "error" in line), 0)
    return "refused", "\n".join(lines[first:])[:4000]


def places(
    module: ir.Module,
    placer: str = SEQUENTIAL,
    streams: bool = False,
    seconds: float = PLACE_SECONDS,
) -> str | None:
    """Return ``None`` if ``module``'s devices place, allocate and route under ``placer`` within ``seconds``, else why not (``run_placement``).

    Where ``streams``, each configuration is loaded as control packets
    beside them (``Composition.streams``).
    """
    outcome, found = run_placement(
        str(module),
        _FIT_PIPELINE.format(placer=placer, streams=str(streams).lower()),
        seconds,
    )
    if outcome == "fits":
        return crossed_ports(found)
    if outcome == "refused":
        return found
    ended = {"crash": "crashed", "hang": "hung", "killed": "was killed"}[outcome]
    return f"the compiler {ended}: {found}"


def transports(
    designs: Sequence[OperatorDesign],
    packets: bool | None = None,
    drains: int | None = None,
    fills: int | None = None,
) -> Iterator[tuple[bool, int, int]]:
    """Yield each ``(packets, drains, fills)`` a fusion of ``designs`` may take, in the order a build tries them.

    What is given is kept; what is None is varied: the host fills each lane
    on its own, then joined in runs of 2, 4, ... lanes up to the widest
    input's (``Fusion.fills``); at each the drains each lane on its own,
    then joined likewise up to the widest output's (``Fusion.drains``); and
    at each the host fills as circuits, then as packet flows
    (``Fusion.packets``): the fewest memtile hops first, and circuits
    before channels shared by packets.
    """
    outputs = max(
        (b.lanes for d in designs for b in d.op.buffers if b.drains), default=1
    )
    # An input its operator's own sequence moves, with no stream, has no
    # lanes to join.
    inputs = max(
        (b.lanes for d in designs for b in d.op.buffers if b.fills and b.streamed),
        default=1,
    )
    for fill in (
        [fills] if fills is not None else [1 << k for k in range(inputs.bit_length())]
    ):
        for run in (
            [drains]
            if drains is not None
            else [1 << k for k in range(outputs.bit_length())]
        ):
            for packeted in [packets] if packets is not None else [False, True]:
                yield packeted, run, fill


def core_short(diagnostic: str, dev: Device) -> bool:
    """Return whether a placer refused ``diagnostic``'s design for a core tile short of DMA channels, which sharing them may fix.

    The sequential placer names the tile it chose, or a core no tile its
    compute peers leave has the channels for (constrained to a column or a
    tile, or not); channel allocation, after the annealing placer, names
    the tile in its note, in the generic form or the custom ``aie.tile(c,
    r)``, and where it names none the shortfall is taken as a core's. A
    memtile or a shim short of channels is not a core's.
    """
    if "compute-peer DMA budget" in diagnostic:
        return True
    at = re.search(
        r"tile \((\d+), (\d+)\) requires \d+ input/\d+ output DMA channels",
        diagnostic,
    )
    exceeded = diagnostic.find("DMA channel exceeded")
    if at is None and exceeded >= 0:
        at = re.search(
            r"\"aie\.tile\"\(\) <\{col = (\d+) : i32, row = (\d+) : i32\}>"
            r"|aie\.tile\((\d+), (\d+)\)",
            diagnostic[exceeded:],
        )
        if at is None:
            return True
    if at is None:
        return False
    col, row = (int(n) for n in at.groups() if n is not None)
    return get_target_model(dev.resolve()).is_core_tile(col, row)


# A composition's refusal where a core tile's own DMA takes more locks or
# buffer descriptors than the tile has: no placement takes it.
CORE_PAST = "for its own DMA, past a core tile's"
# Its wait where only the ends between two cores take it past them: their
# pools homed on the other core's tile, written or read there as a
# neighbour, would take them off this tile's DMA and locks.
CORE_NEIGHBOURS = (
    "homing those pools on the other core's tile, a neighbour writing or "
    "reading them there, is not built yet"
)


@dataclasses.dataclass(frozen=True)
class CoreCount:
    """A core tile's locks and buffer descriptors for its own DMA (``core_counts``).

    Attributes:
        locks: Its lock pairs' locks: each pool its DMA fills or drains, and
            each segment of a link's pool met in place on it.
        bds: The descriptors its DMA ends take.
        between_locks: Of ``locks``, those of ends whose other ends are all cores.
        between_bds: Of ``bds``, those of the same ends.
        fifos: The fifos counted, by name.
        bytes: The memory its pools, buffers and its core's stack take.
    """

    locks: int
    bds: int
    between_locks: int
    between_bds: int
    fifos: tuple[str, ...]
    bytes: int


def _memref_bytes(text: str) -> int:
    """Return the bytes of the first memref ``text`` names, its element's width the digits ending its type's name."""
    found = re.search(r"memref<(?:([\dx]+)x)?[a-z]+?(\d+)[,>]", text)
    assert found is not None, f"a memref: {text}"
    shape = found.group(1).split("x") if found.group(1) else []
    return math.prod(int(n) for n in shape) * int(found.group(2)) // 8


def core_counts(module: ir.Module, dev: Device) -> dict[str, CoreCount]:
    """Return each core tile of ``module``'s count for its own DMA and its memory, by the tile's name, as ``core_shortfall`` and ``choose_homes`` read it.

    A link's pool sits on its tile; an end moving by DMA off its link's tile
    keeps a pool of its own there; a fifo met in place keeps one pool, as
    deep as its deeper end and of its larger end's objects, on the tile an
    allocate names or the one tile its ends share. A pool two cores share
    with no allocate goes on either as placed, so neither counts it.

    Args:
        module: The composed module.
        dev: The device whose core stack a core without its own takes.
    """
    model = get_target_model(dev.resolve())
    fifos: dict[str, ir.Operation] = {}
    # Each fifo's depth at each end, producer first, and elements and bytes an
    # object at each end.
    depths: dict[str, list[int]] = {}
    elements: dict[str, int] = {}
    sizes: dict[str, list[int]] = {}
    links: list[ir.Operation] = []
    allocated: dict[str, str] = {}
    held_bytes: dict[str, int] = {}
    core_tiles: set[str] = set()
    # The fifos given a depth at each end, and each core's largest acquire of
    # a fifo, by fifo, the core's tile and port (0 producing).
    per_end: set[str] = set()
    acquired: dict[tuple[str, str, int], int] = {}
    stack: list[tuple[ir.Operation, str | None]] = [(module.operation, None)]
    while stack:
        operation, core = stack.pop()
        if operation.name == "aie.core":
            core = operation.operands[0].get_name()
            core_tiles.add(core)
            held_bytes[core] = held_bytes.get(core, 0) + (
                ir.IntegerAttr(operation.attributes["stack_size"]).value
                if "stack_size" in operation.attributes
                else model.get_default_core_stack_size()
            )
        elif operation.name == "aie.buffer":
            at = operation.operands[0].get_name()
            held_bytes[at] = held_bytes.get(at, 0) + _memref_bytes(
                str(operation.results[0].type)
            )
        elif (
            operation.name == "aie.objectfifo.acquire"
            and core is not None
            and "port" in operation.attributes
        ):
            key = (
                ir.FlatSymbolRefAttr(operation.attributes["objFifo_name"]).value,
                core,
                ir.IntegerAttr(operation.attributes["port"]).value,
            )
            acquired[key] = max(acquired.get(key, 0), len(operation.results))
        elif operation.name == "aie.objectfifo":
            name = ir.StringAttr(operation.attributes["sym_name"]).value
            fifos[name] = operation
            number = operation.attributes["elemNumber"]
            if isinstance(number, ir.ArrayAttr):
                per_end.add(name)
            depths[name] = (
                [ir.IntegerAttr(d).value for d in ir.ArrayAttr(number)]
                if isinstance(number, ir.ArrayAttr)
                else [ir.IntegerAttr(number).value] * len(operation.operands)
            )
            shape = re.search(
                r"memref<([\dx]+)x\w+>", str(operation.attributes["elemType"])
            )
            assert shape is not None, "an objectfifo of a memref"
            elements[name] = math.prod(int(n) for n in shape.group(1).split("x"))
            core_tiles.update(
                v.get_name()
                for v in operation.operands
                if v.owner.opview.is_core_tile()
            )
            made = _memref_bytes(str(operation.attributes["elemType"]))
            taken_as = (
                _memref_bytes(str(operation.attributes["consumerElemType"]))
                if "consumerElemType" in operation.attributes
                else made
            )
            sizes[name] = [made] + [taken_as] * (len(operation.operands) - 1)
        elif operation.name == "aie.objectfifo.pool":
            # A pool its cores read in place (``ObjectFifo``): its objects.
            at = operation.operands[0].get_name()
            held_bytes[at] = held_bytes.get(at, 0) + ir.IntegerAttr(
                operation.attributes["depth"]
            ).value * _memref_bytes(str(operation.attributes["elemType"]))
        elif operation.name == "aie.objectfifo.link":
            links.append(operation)
        elif operation.name == "aie.objectfifo.allocate":
            allocated[
                ir.FlatSymbolRefAttr(operation.attributes["objFifo_name"]).value
            ] = operation.operands[0].get_name()
            if operation.operands[0].owner.opview.is_core_tile():
                core_tiles.add(operation.operands[0].get_name())
        stack += [
            (inner.operation, core)
            for region in operation.regions
            for block in region.blocks
            for inner in block.operations
        ]

    # Per link: its tile, its pool's depth there, and each end it moves on
    # that tile, by fifo and side, with its objects a slot.
    on_link: dict[tuple[str, int], tuple[str, int, int]] = {}
    # The ends that are a segment of their link's pool (a join's inputs, a
    # distribute's outputs), each with the tiles of the cores using it: its
    # own fifo's far end, and the link's other side's (the join's reader,
    # the distribute's writer).
    segments: dict[tuple[str, int], set[str]] = {}
    in_links: set[str] = set()
    for link in links:
        ins, outs = (
            [ir.FlatSymbolRefAttr(n).value for n in ir.ArrayAttr(link.attributes[s])]
            for s in ("fifoIns", "fifoOuts")
        )
        in_links.update(ins, outs)
        pool = outs[0] if len(ins) > 1 else ins[0]
        tile = fifos[outs[0]].operands[0].get_name()
        # A pool allocated on the link's tile is shared by every end of its
        # fifo, as deep as its deepest.
        held = max(
            d
            for v, d in zip(fifos[pool].operands, depths[pool], strict=True)
            if v.get_name() == tile or allocated.get(pool) == tile
        )
        held_bytes[tile] = held_bytes.get(tile, 0) + held * max(sizes[pool])
        offsets = [
            ir.IntegerAttr(o).value
            for o in ir.ArrayAttr(link.attributes["src_offsets"])
        ]
        for k, name in enumerate(ins):
            slot = (
                (offsets[k + 1] if k + 1 < len(offsets) else elements[pool])
                - offsets[k]
                if offsets
                else elements[name]
            )
            ends = [v.get_name() for v in fifos[name].operands]
            for side in range(1, len(ends)):
                if ends[side] == tile:
                    on_link[(name, side)] = (
                        tile,
                        held,
                        max(1, slot // elements[name]),
                    )
                    if len(ins) > 1:
                        segments[(name, side)] = {
                            fifos[name].operands[0].get_name()
                        } | {v.get_name() for v in fifos[outs[0]].operands[1:]}
        for name in outs:
            on_link[(name, 0)] = (tile, held, 1)
            if len(outs) > 1:
                segments[(name, 0)] = {
                    v.get_name() for v in fifos[name].operands[1:]
                } | {fifos[ins[0]].operands[0].get_name()}
    # Per core tile, its locks and descriptors, and those of ends between cores.
    taken: dict[str, list[int]] = {}
    names: dict[str, list[str]] = {}
    for name, fifo in fifos.items():
        tiles = [v.owner.opview for v in fifo.operands]
        # A link moves its fifos through its tile's DMAs wherever it is placed,
        # unless an allocate names a delegate both ends reach (dmaReason).
        dma = (
            (
                "transport" in fifo.attributes
                and "dma" in str(fifo.attributes["transport"])
            )
            or any(t.is_mem_tile() or t.is_shim_tile() for t in tiles)
            or (name in in_links and name not in allocated)
        )
        unlocked = "true" in str(fifo.attributes["disable_synchronization"])
        for side, (value, tile, depth) in enumerate(
            zip(fifo.operands, tiles, depths[name], strict=True)
        ):
            at = value.get_name()
            # Met in place on a link's tile by two cores, its segment of the
            # link's pool keeps its lock pair there, the one tile both reach;
            # one core's alone may go on any tile it reaches.
            if not dma and (name, side) in segments and tile.is_core_tile():
                if (
                    not unlocked
                    and name not in names.get(at, ())
                    and len(segments[(name, side)]) > 1
                ):
                    taken.setdefault(at, [0, 0, 0, 0])[0] += 2
                    names.setdefault(at, []).append(name)
                continue
            # Two ends on one tile share one pool there.
            if not dma or not tile.is_core_tile() or name in names.get(at, ()):
                continue
            linked = on_link.get((name, side))
            # An end given no depth of its own that moves by DMA holds its
            # core's largest acquire there and one more (the dialect's
            # dmaDepth), one where no core acquires it.
            if depth == 0 and name in per_end:
                depth = acquired.get((name, at, int(side > 0)), 0) + 1
            if linked is None:
                held_bytes[at] = held_bytes.get(at, 0) + depth * sizes[name][side]
            descriptors = depth if linked is None else linked[1] * linked[2]
            cores = all(t.is_core_tile() for i, t in enumerate(tiles) if i != side)
            counts = taken.setdefault(at, [0, 0, 0, 0])
            counts[0] += 0 if unlocked else 2
            counts[1] += descriptors
            if cores:
                counts[2] += 0 if unlocked else 2
                counts[3] += descriptors
            names.setdefault(at, []).append(name)
        ends = [v.get_name() for v in fifo.operands]
        if not dma and not any((name, side) in on_link for side in range(len(ends))):
            home = allocated.get(name, ends[0] if len(set(ends)) == 1 else None)
            if home is not None:
                held_bytes[home] = held_bytes.get(home, 0) + max(depths[name]) * max(
                    sizes[name]
                )
    return {
        at: CoreCount(
            *taken.get(at, [0, 0, 0, 0]),
            tuple(sorted(names.get(at, ()))),
            held_bytes.get(at, 0),
        )
        for at in {*taken, *held_bytes} & core_tiles
    }


def choose_homes(
    candidates: Mapping[tuple[int, str], Mapping[tuple[str, int], tuple[int, bool]]],
    variants: Sequence[
        tuple[
            Mapping[tuple[int, str], Mapping[tuple[str, int], int]],
            Mapping[str, CoreCount],
        ]
    ],
    dev: Device,
) -> Mapping[tuple[int, str], Mapping[tuple[str, int], int]]:
    """Return the homes of the variant whose touched core tiles fit their locks, descriptors and memory best: where each held link between two cores goes.

    A link's pool keeps a lock pair a segment on the tile that holds it, and
    each piece crossing between the two cores a DMA end on each, so where it
    sits decides both cores' counts and memory (``core_counts``). The
    touched tiles are those whose count or memory differs between the
    variants. Where they all fit with every link on its own side (its
    source lane's core for a distribute, its sink lane's for a join), none
    moves: a link homed on the other core ties the two cores as neighbours,
    which the placer must then meet. Otherwise a variant all of whose
    touched tiles fit wins over one that does not; then the larger least
    headroom (a tile's locks or descriptors left, whichever is fewer); then
    the most links on the core running fewer of the group's steps, so the
    build is deterministic.

    Args:
        candidates: The links that may move, by ``(consumer, input)`` and
            ``(kind, lane)``: the lane on the other core and whether that
            core runs fewer of the group's steps (``fused_configuration``).
        variants: Each choice of homes, and the composed module's counts.
        dev: The device whose core tiles' locks and descriptors bound them.
    """
    model = get_target_model(dev.resolve())
    row = next(r for r in range(model.rows()) if model.is_core_tile(0, r))
    most = (model.get_num_locks(0, row), model.get_num_bds(0, row))
    memory = model.get_local_memory_size()
    tiles = {t for _, counts in variants for t in counts}
    touched = {
        t
        for t in tiles
        if len(
            {
                (
                    (counts[t].locks, counts[t].bds, counts[t].bytes)
                    if t in counts
                    else (0, 0, 0)
                )
                for _, counts in variants
            }
        )
        > 1
    }
    scored = []
    for moved, counts in variants:
        rooms = [
            (
                min(most[0] - counts[t].locks, most[1] - counts[t].bds)
                if t in counts
                else min(most)
            )
            for t in touched
        ]
        fit = all(r >= 0 for r in rooms) and all(
            counts[t].bytes <= memory for t in touched if t in counts
        )
        fewer = sum(
            (link in moved.get(edge, {})) == other_fewer
            for edge, links in candidates.items()
            for link, (_, other_fewer) in links.items()
        )
        if not moved and fit:
            return moved
        scored.append(((fit, min(rooms, default=min(most)), fewer), moved))
    return max(scored, key=lambda pair: pair[0])[1]


def core_shortfall(module: ir.Module, dev: Device) -> str | None:
    """Return why a core tile of ``module`` holds more locks or buffer descriptors for its own DMA than ``dev``'s core tiles have; None where each fits.

    Every core tile counted, whatever steps share it. A fifo end on a core
    tile moves by DMA where its fifo asks for a DMA transport, another of
    its ends is a shim or a memtile, or a link passes it on with no
    allocate naming a delegate both ends reach (the dialect's
    ``dmaReason``). Its pool holds a lock pair on that tile (a core tile's
    DMA uses only its own locks) and a buffer descriptor an object: the
    end's depth or, landing in or drained from a link's pool on the tile,
    that pool's depth for each of the end's objects a slot. An end meeting
    a link in place on its tile (a pool homed there, ``Staging.wire``)
    holds its segment's lock pair there too, as the allocator keeps it. Any
    other pool only cores reach may hold its pair on any tile they reach,
    and an end meeting another core with no transport asked may share its
    memory, so neither is counted: a lower bound. Past it only with the
    ends whose other ends are all cores, which move by DMA only as
    composed, it waits on homing those pools on the other core's tile,
    written or read there as a neighbour (``CORE_NEIGHBOURS``): read in
    place on this tile, a pool keeps its segments' lock pairs here. Past it
    without them, no placement takes it (``CORE_PAST``).
    """
    model = get_target_model(dev.resolve())
    row = next(r for r in range(model.rows()) if model.is_core_tile(0, r))
    most = {
        "locks": model.get_num_locks(0, row),
        "buffer descriptors": model.get_num_bds(0, row),
    }
    # A tile past them however its ends between cores move is named first.
    waits = []
    for at, count in core_counts(module, dev).items():
        locks, bds = count.locks, count.bds
        over = [
            (what, n, between)
            for what, n, between in (
                ("locks", locks, count.between_locks),
                ("buffer descriptors", bds, count.between_bds),
            )
            if n > most[what]
        ]
        if not over:
            continue
        took = (
            f"the core tile {at}'s DMA ends ({', '.join(count.fifos)}) take "
            f"{locks} locks, a pair a pool, and {bds} buffer descriptors"
        )
        hard = [(what, n) for what, n, between in over if n - between > most[what]]
        if hard:
            what, n = hard[0]
            return f"{took} {CORE_PAST} {most[what]} {what}"
        what, n, between = over[0]
        waits.append(
            f"{took}, past a core tile's {most[what]} {what}; {between} of those "
            f"{what} are ends between two cores, and {CORE_NEIGHBOURS}"
        )
    return waits[0] if waits else None


# A composition's wait where an out-of-order receiving channel has no core
# on its tile to replenish its tasks (a memtile, or a core tile beside).
UNREPLENISHED = "no core of its own to replenish it"


def unreplenished(module: ir.Module) -> str | None:
    """Return why an out-of-order receiving channel of ``module`` has no core of its own to replenish it; None where every one has.

    mlir-aie pushes an unbounded out-of-order receiving channel's tasks
    again from the release of a core on the channel's own tile; a memtile
    has none, nor a free core tile a join sits on beside the core reading
    its pool in place (``Staging.beside``). Bounding each fifo sharing the
    channel (``iter_count``) would hold the channel to one configuration's
    passes, which only a reload every call renews.
    """
    fifos: list[ir.Operation] = []
    cored: set[str] = set()
    stack = [module.operation]
    while stack:
        operation = stack.pop()
        if operation.name == "aie.objectfifo":
            fifos.append(operation)
        elif operation.name == "aie.core":
            cored.add(operation.operands[0].get_name())
        stack += [
            inner.operation
            for region in operation.regions
            for block in region.blocks
            for inner in block.operations
        ]
    landing: dict[str, list[str]] = {}
    for fifo in fifos:
        if (
            "transport" not in fifo.attributes
            or "out_of_order = true" not in str(fifo.attributes["transport"])
            or "iter_count" in fifo.attributes
        ):
            continue
        for value in list(fifo.operands)[1:]:
            tile = value.owner.opview
            if tile.is_mem_tile() or value.get_name() not in cored:
                landing.setdefault(value.get_name(), []).append(
                    ir.StringAttr(fifo.attributes["sym_name"]).value
                )
    if not landing:
        return None
    at, names = next(iter(sorted(landing.items())))
    return (
        f"{', '.join(sorted(names))} land out of order on {at}, a channel with "
        f"{UNREPLENISHED} (mlir-aie pushes its tasks again from a local core's "
        f"release, or bounds every fifo sharing it with iter_count): iter_count "
        f"with a reload every call, or the per-call control code pushing its "
        f"tasks, is not built yet"
    )


def past_device_budget(refused: str) -> bool:
    """Return whether ``refused`` proves no placer places the design: past its packet id space, a tile type's channels, or a core tile's own DMA.

    A core tile's own DMA counted on the composed module (``core_shortfall``),
    or an out-of-order channel no core replenishes there (``unreplenished``),
    proves it whatever the placer. The sequential placer's tally of a tile type's channels (``no ... has
    X input/Y output DMA channel(s) free: all N ... are at a/b input, c/d
    output``) proves it only where the channels the type's tiles use, with
    those the tile still needs, exceed the type's whole: short after its own
    greedy assignments only, another placer may pack the ends otherwise
    (a shim shared, a logical tile of several ends).
    """
    if any(
        past in refused
        for past in (PACKET_IDS_PAST, CORE_PAST, CORE_NEIGHBOURS, UNREPLENISHED)
    ):
        return True
    tally = _CHANNELS_LEFT.search(refused)
    if tally is None:
        return False
    need_in, need_out, used_in, have_in, used_out, have_out = map(int, tally.groups())
    return used_in + need_in > have_in or used_out + need_out > have_out


def placement(
    tries: Iterable[tuple[bool, int, int]],
    refusal: Callable[[str, bool, int, int], str | None],
    dev: Device,
    placers: Sequence[str] = PLACERS,
) -> tuple[str, bool, int, int] | str:
    """Return the first ``(placer, packets, drains, fills)`` a design places under, else why each placer refuses it.

    Under each of ``placers`` in turn, each of ``tries`` (``transports``)
    in turn, ``refusal`` returning why the placer refuses that transport,
    or None: the next try is taken only where the refusal is the channels
    (a shim's, ``SHIM_SHORT``, or a core tile's, ``core_short``), a core
    tile's own DMA (``core_shortfall``) or an out-of-order channel no core
    replenishes (``unreplenished``); any other moves to the next placer. A transport whose refusal proves no placer
    places it (``past_device_budget``) is refused so under every later
    placer, which is not run on it. A longer run of host fills
    (``Fusion.fills``) is tried only where the placer refuses the run half
    as long, at the same packets and drains, for a shim's channels: joining
    fills frees a shim's sending channels and nothing else. Fit
    (``fusions.group_fit_verdict``) and the build (``placer_and_transport``)
    both choose so, so neither takes a placement the other does not.
    Refused by several, each placer's refusal is named whole: the
    sequential placer's names the annealing one as a way out, which was
    tried too.
    """
    tried = list(tries)
    refusals: list[tuple[str, str]] = []
    beyond: dict[tuple[bool, int, int], str] = {}
    for placer in placers:
        refused = None
        shim_short: set[tuple[bool, int, int]] = set()
        for packets, drains, fills in tried:
            shorter = (packets, drains, fills // 2)
            if fills > 1 and shorter in tried and shorter not in shim_short:
                continue
            transport = (packets, drains, fills)
            refused = beyond.get(transport) or refusal(placer, *transport)
            if refused is None:
                return placer, *transport
            if SHIM_SHORT in refused and "ShimNOCTile" in refused:
                shim_short.add(transport)
            if past_device_budget(refused):
                beyond[transport] = refused
            # Another transport may move fewer ends by a core tile's own DMA,
            # or land none out of order where no core replenishes it.
            if (
                SHIM_SHORT not in refused
                and not core_short(refused, dev)
                and CORE_PAST not in refused
                and CORE_NEIGHBOURS not in refused
                and UNREPLENISHED not in refused
            ):
                break
        assert refused is not None, "every placer tries at least one transport"
        refusals.append((placer, refused))
    if len(refusals) == 1:
        return refusals[0][1]
    return "every placer tried refuses it:\n" + "".join(
        f"{placer}: {refused.rstrip()}\n" for placer, refused in refusals
    )


def placer_and_transport(
    fusion: Fusion,
    designs: Sequence[OperatorDesign],
    words: Mapping[str, str] | None = None,
    beside: Mapping[str, OperatorDesign] | None = None,
    placers: Sequence[str] = PLACERS,
    streams: bool = False,
) -> tuple[str, Fusion, str | None]:
    """Return the placer the build places ``fusion`` with, ``fusion`` under the transport it takes, and why none places it, or None.

    Chosen as fit chooses (``placement``), over ``fusion``'s ``transports``
    and with ``beside``'s designs packed in the same configuration, and the
    control overlay beside them where ``streams``. Where none places,
    ``fusion`` as given and the sequential placer, for the build to report.
    """
    members = dict(zip((str(j) for j in fusion.steps), designs, strict=True))
    members.update(beside or {})
    dev = designs[0].op.dev
    assert dev is not None, "a fusion is built with a device bound"
    chosen = placement(
        transports(designs, fusion.packets, fusion.drains, fusion.fills),
        lambda placer, packets, drains, fills: fits(
            members,
            words,
            fusion=dataclasses.replace(
                fusion, packets=packets, drains=drains, fills=fills
            ),
            placer=placer,
            streams=streams,
        ),
        dev,
        placers,
    )
    if isinstance(chosen, str):
        return SEQUENTIAL, fusion, chosen
    placer, packets, drains, fills = chosen
    if (packets, drains, fills) == (fusion.packets, fusion.drains, fusion.fills):
        return placer, fusion, None
    return (
        placer,
        dataclasses.replace(fusion, packets=packets, drains=drains, fills=fills),
        None,
    )


def coupled_fills(
    fusion: Fusion,
    arrays: Mapping[int, BuiltArray],
    chosen: Mapping[Edge, int],
    least: Mapping[Edge, int],
    exempt: Collection[Edge],
) -> tuple[str, list[tuple[int, str, int]]] | None:
    """Return the host fills over packet flows that must not share a shim channel, and why; else None.

    A shim channel sends each fill's call whole before the next. An on-chip
    edge whose producer moves more objects a lane a call than its reader
    holds couples its steps within a call, as do the edges chained to it.
    The reader holds its ``chosen`` depth; else, a lane's first on-chip
    reader, the end its build bound (the lane's own depth, never shallower
    than the analysis's ``least``); else ``least``, else 2. A fill whose
    lane takes more objects a call than its fifo holds lands only as its
    core consumes it; on a channel ahead of another fill into the coupled
    steps, its call waits on that fill's consumer, which waits behind it.
    Where such a fill and a second lane over packets feed coupled steps,
    every such lane takes a channel of its own. An edge in ``exempt`` (a
    restage whose pools hold the call) and a DDR edge couple nothing.

    Returns:
        Why, and each coupled step's fills over packets: its step, operand
        and lanes; or None.
    """
    group = {j: frozenset([j]) for j in fusion.steps}
    reasons: dict[frozenset[int], str] = {}
    first_reader: dict[tuple[int, str], Edge] = {}
    for e in sorted(fusion.edges, key=lambda e: fusion.steps.index(e.consumer)):
        first_reader.setdefault((e.producer, e.output), e)
    for e in fusion.edges:
        if e.kind is EdgeKind.DDR or e in exempt:
            continue
        (source,) = [b for b in arrays[e.producer].op.buffers if b.name == e.output]
        if e in chosen:
            depth = chosen[e]
        elif (
            first_reader[(e.producer, e.output)] is e
            and (e.producer, e.output) not in fusion.kept
        ):
            depth = min(h.depth for h in source.handles)
        else:
            depth = least.get(e, 2)
        try:
            moved = source.moved_per_lane(source.op.dev)
        except ValueError:  # a count only the sequence knows: no depth holds it
            moved = None
        per_object = math.prod(source.obj_shape)
        call = (
            None if moved is None else max(-(-n // per_object) for n in moved.values())
        )
        if call is not None and call <= depth:
            continue
        merged = group[e.producer] | group[e.consumer]
        reasons[merged] = (
            f"{e} moves {'a per-call count of' if call is None else call} "
            f"objects a lane a call, more than the {depth} its reader holds"
        )
        for j in merged:
            group[j] = merged
    found: list[tuple[int, str, int]] = []
    why = []
    for steps in sorted(set(group.values()), key=min):
        reason = reasons.get(steps)
        if reason is None:
            continue
        fills, past = [], []
        for j in sorted(steps):
            for b in arrays[j].op.buffers:
                if not (b.fills and b.packeted):
                    continue
                fills.append((j, b.name, len(b.lane_fifos)))
                # Moved by its operator's own sequence, in no object a fifo
                # counts: its transfers' sizes are the sequence's.
                if not b.streamed:
                    continue
                try:
                    moved = b.moved_per_lane(b.op.dev)
                except ValueError:  # a count only the sequence knows: unbounded
                    moved = None
                per_object = math.prod(b.obj_shape)
                if moved is None or any(
                    -(-moved.get(lane, 0) // per_object) > (f.depth or b.l1_depth)
                    for lane, f in enumerate(b.lane_fifos)
                ):
                    past.append((j, b.name))
        if past and sum(lanes for _, _, lanes in fills) > 1:
            found += fills
            why.append(
                f"{reason}, so steps {sorted(steps)} advance together and their "
                f"host fills {past} take more objects a call than their fifos hold"
            )
    if not found:
        return None
    return "; ".join(why), found


def fifo_components(arrays: Mapping[int, BuiltArray]) -> dict[int, tuple[Any, int]]:
    """Return each fifo ``arrays``' cores touch, and each one a link joins to them, by id: the fifo and its component.

    A component is what cores' fifos, and the links between fifos, join:
    it advances only as a whole.
    """
    neighbours: dict[int, set[int]] = {}
    fifos: dict[int, Any] = {}
    for array in arrays.values():
        for w in array.workers:
            for h in w.fifos:
                if isinstance(h, ObjectFifoHandle):
                    neighbours.setdefault(id(w), set()).add(id(h.object_fifo))
                    neighbours.setdefault(id(h.object_fifo), set()).add(id(w))
                    fifos[id(h.object_fifo)] = h.object_fifo
    reach = list(fifos.values())
    while reach:
        fifo = reach.pop()
        for link in fifo.links:
            for end in (*link.srcs, *link.dsts):
                other = end.object_fifo
                neighbours.setdefault(id(fifo), set()).add(id(other))
                neighbours.setdefault(id(other), set()).add(id(fifo))
                if id(other) not in fifos:
                    fifos[id(other)] = other
                    reach.append(other)
    component: dict[int, int] = {}
    for start in fifos:
        if start in component:
            continue
        label, around = len(set(component.values())), [start]
        component[start] = label
        while around:
            for other in neighbours.get(around.pop(), ()):
                if other not in component:
                    component[other] = label
                    around.append(other)
    return {key: (fifo, component[key]) for key, fifo in fifos.items()}


def coupled_components(
    arrays: Mapping[int, BuiltArray], fills: Sequence[tuple[int, str, int]]
) -> dict[tuple[int, str, int], int]:
    """Return each of ``fills``' lanes' component (``fifo_components``).

    Args:
        arrays: Each step's array, built.
        fills: Fills: step, operand and lanes.

    Returns:
        Each lane's component, by ``(step, operand, lane)``.
    """
    of = fifo_components(arrays)
    return {
        (j, operand, lane): of[id(fifo)][1]
        for j, operand, _ in fills
        for b in arrays[j].op.buffers
        if b.name == operand
        for lane, fifo in enumerate(b.lane_fifos)
    }


def coupled_chains(
    arrays: Mapping[int, BuiltArray], fills: Sequence[tuple[int, str, int]]
) -> list[list[tuple[int, str, int]]]:
    """Return ``fills``' lanes in chains a shim channel may carry one after another, each chain its operand's lanes in lane order.

    A lane's component advances only as a whole (``coupled_components``).
    The sequence issues an operand's fills in lane order, steps in their
    order, so a channel carrying a chain sends each lane's call whole after
    the one before. A chain holds no two lanes of one component, and every
    chain takes the components in one order, so the first of them has each
    of its lanes ahead on its channel: none waits behind a lane whose steps
    wait on it. Where the chains take the components in no one order, each
    lane is a chain of its own. Routed, no switch port may carry two
    components' lanes off two channels (``crossed_ports``).

    Args:
        arrays: Each step's array, built.
        fills: The coupled fills over packets: step, operand and lanes.

    Returns:
        The chains, each of ``(step, operand, lane)``.
    """
    of = coupled_components(arrays, fills)
    lanes = list(of)
    chains: list[list[tuple[int, str, int]]] = []
    for j, operand, n in fills:
        chain: list[tuple[int, str, int]] = []
        for lane in range(n):
            if chain and of[(j, operand, lane)] in {of[k] for k in chain}:
                chains.append(chain)
                chain = []
            chain.append((j, operand, lane))
        if chain:
            chains.append(chain)
    # Each chain's components in its order: none may come before another in
    # one chain and after it in another.
    after = {c: set() for c in of.values()}
    for chain in chains:
        for first, then in itertools.pairwise(chain):
            after[of[first]].add(of[then])
    order = [c for c in after if not any(c in later for later in after.values())]
    placed: set[int] = set()
    while order:
        c = order.pop()
        placed.add(c)
        order += [
            d
            for d in after[c]
            if d not in placed
            and d not in order
            and all(d not in after[e] for e in after if e not in placed)
        ]
    if len(placed) < len(after):
        return [[lane] for lane in lanes]
    return chains


# A module attribute naming each coupled fill lane a shim channel carries in
# a chain with others, by fifo, and its component (``stamp_chains``).
CHAINED = "iron.chained_fills"

# A routed module's coupled fills of two components off two shim channels on
# one switch port (``crossed_ports``).
CROSSED = "of two components off two sending channels"

# A routed module's chained fill sharing its receiving S2MM with a packet flow
# no route check follows (``crossed_ports``).
UNTRACED = "which no route check follows yet"


def stamp_chains(module: ir.Module, arrays: Mapping[int, BuiltArray]) -> None:
    """Mark ``module`` with each of its fifos, by name, and its component (``CHAINED``).

    Only where a shim channel carries several coupled lanes in a chain.
    """
    spread = [
        (j, b)
        for j, array in arrays.items()
        for b in array.op.buffers
        if b.spread is not None
    ]
    sharing = Counter(at for _, b in spread for at in b.spread)
    if not sharing or max(sharing.values()) < 2:
        return
    with module.context:
        module.operation.attributes[CHAINED] = ir.DictAttr.get(
            {
                fifo.name: ir.IntegerAttr.get(ir.IntegerType.get_signless(32), c)
                for fifo, c in fifo_components(arrays).values()
                if fifo.name is not None
            }
        )


def crossed_ports(routed: str) -> str | None:
    """Return why ``routed``, placed, routed and marked ``CHAINED``, may stall its chains; else None.

    A packet holds each switch port on its route until its consumer takes
    it whole. Where a port carries flows of two components off two sending
    channels, a later component's flow, stalled mid-call because its own
    next lane waits behind an earlier component's on a channel, can hold
    the port the earlier one needs: a cycle. Flows off one channel run one
    after another, so they never hold each other. Every packet flow is
    followed from its sending channel: a shim's (its fills), a memtile's
    or a core's MM2S (forwards, pieces, outputs over packets), across
    packet rules and circuits alike, its component its fifo's (one the
    module does not name, a component of its own). A port a followed flow
    holds, fed by a packet rule no followed flow reaching it matches,
    takes a flow no check follows.
    """
    marked = re.search(rf"{CHAINED} = \{{([^}}]*)\}}", routed)
    if marked is None:
        return None
    of = {name: int(c) for name, c in re.findall(r"(\w+) = (\d+) : i32", marked[1])}
    device = next(d for d in routed.split("aie.device(") if "shim_dma_allocation" in d)
    rules: dict[tuple[int, int], list[tuple[str, int, int, list[str]]]] = {}
    for column, row, body in re.findall(
        r"%switchbox_(\d+)_(\d+) = aie\.switchbox\(%\w+\) \{(.*?)\n    \}",
        device,
        re.S,
    ):
        masters: dict[str, list[str]] = {}
        for port, amsels in re.findall(r"aie\.masterset\((\w+ : \d+), ([^)]*)\)", body):
            for amsel in amsels.split(","):
                masters.setdefault(amsel.strip(), []).append(port)
        # A packet flow may cross a switchbox on a circuit too: a connect
        # takes every packet id its slave port carries.
        rules[(int(column), int(row))] = [
            (slave, 0, 0, [master])
            for slave, master in re.findall(
                r"aie\.connect<(\w+ : \d+), (\w+ : \d+)>", body
            )
        ] + [
            (slave, int(mask), int(pkt), masters.get(amsel, []))
            for slave, block in re.findall(
                r"aie\.packet_rules\((\w+ : \d+)\) \{(.*?)\}", body, re.S
            )
            for mask, pkt, amsel in re.findall(
                r"aie\.rule\((\d+), (\d+), (%\d+)\)", block
            )
        ]
    sent = {
        (int(column), int(channel)): f"South : {port}"
        for column, body in re.findall(
            r"%shim_mux_(\d+)_0 = aie\.shim_mux\(%\w+\) \{(.*?)\n    \}", device, re.S
        )
        for channel, port in re.findall(
            r"aie\.connect<DMA : (\d+), North : (\d+)>", body
        )
    }
    # Each packet flow: its sending channel, where it enters the switches,
    # its packet id and its fifo.
    flows = [
        (("shim", int(column), int(channel)), (int(column), 0), entry, int(pkt), name)
        for name, column, channel, pkt in re.findall(
            r"aie\.shim_dma_allocation @(\w+)__shim_alloc\(%\w+_(\d+)_0, MM2S, "
            r"(\d+), <pkt_id = (\d+)>\)",
            device,
        )
        if (entry := sent.get((int(column), int(channel)))) is not None
    ]
    for column, row, body in re.findall(
        r"%(?:mem|memtile_dma)_(\d+)_(\d+) = aie\.(?:mem|memtile_dma)\(%\w+\) "
        r"\{(.*?)\n    \}",
        device,
        re.S,
    ):
        for channel, chain in re.findall(
            r"aie\.dma_start\(MM2S, (\d+),(.*?)(?=aie\.dma_start|$)", body, re.S
        ):
            flows += [
                (
                    ("tile", int(column), int(row), int(channel)),
                    (int(column), int(row)),
                    f"DMA : {channel}",
                    pkt,
                    name,
                )
                for pkt, name in dict.fromkeys(
                    (int(pkt), name)
                    for pkt, name in re.findall(
                        r"aie\.dma_bd_packet\(\d+, (\d+)\)\s+aie\.dma_bd\(%(\w+?)__",
                        chain,
                    )
                )
            ]
    onward = {
        "North": (0, 1, "South"),
        "South": (0, -1, "North"),
        "East": (1, 0, "West"),
        "West": (-1, 0, "East"),
    }
    held: dict[tuple[tuple[int, int], str], list[int]] = {}
    # The packet ids of followed flows reaching each switchbox's slave port.
    arriving: dict[tuple[tuple[int, int], str], set[int]] = {}
    for k, (_, start, entry, pkt, _) in enumerate(flows):
        reach, seen = [(start, entry)], set()
        while reach:
            at, slave = reach.pop()
            if (at, slave) in seen:
                continue
            seen.add((at, slave))
            arriving.setdefault((at, slave), set()).add(pkt)
            for into, mask, rule, ports in rules.get(at, []):
                if into != slave or pkt & mask != rule & mask:
                    continue
                for port in ports:
                    held.setdefault((at, port), []).append(k)
                    bundle, number = port.split(" : ")
                    if bundle in onward:
                        dx, dy, back = onward[bundle]
                        reach.append(((at[0] + dx, at[1] + dy), f"{back} : {number}"))
    # A port a followed flow holds, fed by a packet rule that matches no
    # followed flow reaching its slave port: a flow no check follows (a
    # trace or control stream, a DMA printed in another form) merges there.
    # A circuit carries what reached its slave, checked where it entered.
    for (at, port), ks in sorted(held.items()):
        for into, mask, rule, ports in rules.get(at, []):
            if port in ports and not (
                mask == 0
                or any(
                    pkt & mask == rule & mask for pkt in arriving.get((at, into), ())
                )
            ):
                return (
                    f"{flows[ks[0]][4]}'s way on tile {at}, {port}, takes a "
                    f"packet flow from {into} that no sending channel the "
                    f"module names reaches, {UNTRACED}"
                )
    for (at, port), ks in sorted(held.items()):
        for first, then in itertools.combinations(sorted(set(ks)), 2):
            (off_one, _, _, _, one), (off_other, _, _, _, other) = (
                flows[first],
                flows[then],
            )
            if off_one != off_other and of.get(one, ("own", first)) != of.get(
                other, ("own", then)
            ):
                return (
                    f"the router carries flows {one} and {other}, {CROSSED}, on "
                    f"tile {at}'s {port}: a later component's packet stalled "
                    f"there holds an earlier one's way, so chains sharing "
                    f"channels may wait on each other"
                )
    return None


def held_calls(
    edges: Sequence[Edge],
    order: Sequence[int],
    ops: Mapping[int, Operator],
    phase: Mapping[int, int],
    kept: Collection[tuple[int, str]],
    sliced: Collection[tuple[int, str]],
) -> list[Edge]:
    """Return each lane's first on-chip reader of several objects run a phase after its producer: it holds the producer's call, whatever depth is chosen.

    At its own end where the lanes meet, else in a restage's memtile pools
    (``Staging``'s ``later``). None of an output the host keeps, a slice's
    (its memtile holds the whole output already), or a cascade's.

    Args:
        edges: The on-chip edges.
        order: The steps in the order they run: a lane's first reader runs
            first.
        ops: Each step's operator.
        phase: Each step's phase.
        kept: Each ``(step, output)`` the host keeps (``Fusion.kept``).
        sliced: Each ``(step, input)`` reading a slice (``Fusion.slices``).
    """
    first_reader: dict[tuple[int, str], Edge] = {}
    for e in sorted(edges, key=lambda e: order.index(e.consumer)):
        first_reader.setdefault((e.producer, e.output), e)
    found = []
    for (p, output), e in first_reader.items():
        if (
            (p, output) in kept
            or e.kind is EdgeKind.CASCADE
            or phase[e.consumer] <= phase[p]
            or (e.consumer, e.input) in sliced
        ):
            continue
        (sink,) = [b for b in ops[e.consumer].buffers if b.name == e.input]
        per_object = math.prod(sink.obj_shape)
        if not all(n <= per_object for n in sink.moved_per_lane(sink.op.dev).values()):
            found.append(e)
    return found


def fused_configuration(
    name: str,
    fusion: Fusion,
    designs: Sequence[OperatorDesign],
    words: Mapping[str, str] | None = None,
    dispatch: Sequence[Mapping[str, object]] | None = None,
    independent: Mapping[str, BuiltArray] | None = None,
    device: Device | None = None,
    shared: Mapping[int, Collection[str]] | None = None,
    spread: Mapping[int, Mapping[str, Sequence[tuple[int, int]]]] | None = None,
    tenants: Mapping[str, Sequence[OperatorDesign]] | None = None,
    homed: Mapping[tuple[int, str], Mapping[tuple[str, int], int]] | None = None,
) -> tuple[DeviceConfiguration, list[BuiltArray]]:
    """Return ``fusion``'s members, ``designs`` in its step order, as one device configuration ``name`` and their arrays.

    Each array fed where an edge feeds it (staged through memtiles in a staged fusion),
    a cascade edge's lanes each carried by a pair of relays (``cascade_relay``), one
    run after the producer's core body and one before the consumer's
    (``share``), and one sequence running every member, in one task group, or back to back in a
    merge; a ``phased`` fusion's members in one sequence per phase (``phases``). On an
    xclbin, ``dispatch`` is each member's dispatch-time scalars. Given ``independent``,
    each of its arrays takes its own sequence beside the fusion's, in the same
    configuration: a packing group's other members, where one of its members is a
    fusion (``Composition``, ``common.graph.packing``). ``device`` is the one it is
    built for, as ``configuration`` takes it. ``shared`` names, by step, the
    operands whose ends share a channel on their cores (``Operand.shared_depths``);
    None leaves it to ``short_channels`` where ``fusion.packets`` is set, else none.
    Host fills over packets into steps an on-chip edge couples within a call
    (``coupled_fills``) take a shim channel per lane, ``spread`` naming each
    lane's column and channel by step; None spreads them where they couple.
    A member dissolved into its neighbour's DMA (``Fusion.dissolved``) builds
    nothing and runs no sequence: its neighbour's operand moves the member's
    other buffer, its lanes' fifos at the edge's chosen depth. A ``bypassed``
    edge's reader moves its member's source so too, the member still
    building for its other readers. Each of ``tenants`` (by name, its members'
    designs in step order, each over its namesake's array) runs its own
    sequences over this configuration's arrays (``configuration``'s ``tenants``).

    Raises:
        NotImplementedError: A dissolved member's buffers another edge or the
            host also reads.
        CoupledPacketFills: Coupled fills over packets with more lanes than
            the device has shim sending channels.
    """
    through = fusion.dissolved([d.op for d in designs])
    read = fusion.read_through([d.op for d in designs])
    for e, j in through.items():
        if e in fusion.bypassed:
            continue  # its member read by none but its reader, on no other edge
        neighbour = (e.producer, e.output) if j == e.consumer else (e.consumer, e.input)
        if (e.producer, e.output) in fusion.kept or any(
            d != e
            and (
                j in (d.producer, d.consumer)
                or neighbour in ((d.producer, d.output), (d.consumer, d.input))
            )
            for d in fusion.edges
        ):
            raise NotImplementedError(
                f"{e}: a step dissolved into its neighbour's DMA, its buffers "
                f"read elsewhere too, is not built yet"
            )
    # The phases are the whole fusion's; the rest builds without the dissolved.
    whole = fusion
    fusion = dataclasses.replace(
        fusion,
        edges=tuple(e for e in fusion.edges if e not in read),
        least=(
            tuple(
                d
                for e, d in zip(fusion.edges, fusion.least, strict=True)
                if e not in read
            )
            if fusion.least
            else ()
        ),
        # A bypassed member's output, read on chip by none, drains as a step's.
        kept=tuple(
            k
            for k in fusion.kept
            if any((e.producer, e.output) == k for e in fusion.edges if e not in read)
        ),
        bypassed=(),
        workers=tuple(
            rest
            for group in fusion.workers
            if len(rest := tuple(s for s in group if s not in through.values())) > 1
        ),
    )
    incoming: dict[int, list[Edge]] = {}
    for e in fusion.edges:
        incoming.setdefault(e.consumer, []).append(e)
    cascades = [e for e in fusion.edges if e.kind is EdgeKind.CASCADE]
    # The lanes' bound ends go to their first on-chip reader (by consumer in
    # step order), unless the host's drain keeps them (a tee).
    first_reader: dict[tuple[int, str], Edge] = {}
    for e in sorted(fusion.edges, key=lambda e: fusion.steps.index(e.consumer)):
        first_reader.setdefault((e.producer, e.output), e)
    kept = set(fusion.kept)
    # Each edge's depth: its chosen one; within one core, where none is chosen,
    # a call's objects a lane, since the producer's body runs through before
    # its reader's (``share``), as it does before its cascade relay's.
    chosen = {e: e.depth for e in fusion.edges if e.depth is not None}
    # Where none is chosen, each is read at least as deep as the analysis's
    # least (``Fusion.least``).
    least = {
        e: d
        for e, d in zip(fusion.edges, fusion.least)
        if d is not None and e.depth is None
    }
    # Spliced into its cores, a stage holds the same call's objects in the
    # cores' own (``Operand.pass_objects``).
    passes: dict[tuple[int, str], int] = {}
    for e in fusion.edges:
        if not (
            e.kind is EdgeKind.CASCADE
            or any({e.producer, e.consumer} <= set(group) for group in fusion.workers)
        ):
            continue
        made = designs[fusion.steps.index(e.producer)].op
        (source,) = [b for b in made.buffers if b.name == e.output]
        per_object = math.prod(source.obj_shape)
        objects = max(
            -(-n // per_object) for n in source.moved_per_lane(source.op.dev).values()
        )
        passes[(e.producer, e.output)] = objects
        chosen.setdefault(e, max(objects, least.get(e, 0)))
    # A lane's first reader of several objects run a phase after its producer
    # holds the producer's call: at its end, or restaged, in memtile pools (a
    # slice's memtile holds the whole output already).
    later: list[Edge] = []
    phase = dict(
        zip(fusion.steps, fusion.phases or [0] * len(fusion.steps), strict=True)
    )
    for e in held_calls(
        fusion.edges,
        fusion.steps,
        {j: designs[fusion.steps.index(j)].op for j in fusion.steps},
        phase,
        kept,
        {(c, name) for c, name, _ in fusion.slices},
    ):
        (source,) = [
            b
            for b in designs[fusion.steps.index(e.producer)].op.buffers
            if b.name == e.output
        ]
        (sink,) = [
            b
            for b in designs[fusion.steps.index(e.consumer)].op.buffers
            if b.name == e.input
        ]
        # Whatever depth is chosen: a restage's pools hold the call, as the
        # lanes' end does where they meet.
        if (
            fusion.kind is FusionKind.STAGED
            and sink.mismatch(source, sink.op.dev) is not None
        ):
            later.append(e)
            continue
        per_object = math.prod(source.obj_shape)
        call = max(
            -(-n // per_object) for n in source.moved_per_lane(source.op.dev).values()
        )
        chosen[e] = max(chosen.get(e, 0), call)
    # A stream whose ends' objects are each a whole number of the other's:
    # one fifo, each end at its own object size.
    delivered: dict[tuple[int, str], Any] = {}
    for e in fusion.edges:
        if (
            fusion.kind is FusionKind.STAGED
            or e.kind is not EdgeKind.STREAM
            or (e.producer, e.output) in kept
            or any({e.producer, e.consumer} <= set(g) for g in fusion.workers)
            or sum(
                (d.producer, d.output) == (e.producer, e.output) for d in fusion.edges
            )
            != 1
        ):
            continue
        (made,) = [
            b
            for b in designs[fusion.steps.index(e.producer)].op.buffers
            if b.name == e.output
        ]
        (taken,) = [
            b
            for b in designs[fusion.steps.index(e.consumer)].op.buffers
            if b.name == e.input
        ]
        if not (made.streamed and taken.streamed):
            continue
        sizes = math.prod(made.obj_shape), math.prod(taken.obj_shape)
        if (
            sizes[0] != sizes[1]
            and max(sizes) % min(sizes) == 0
            and np.dtype(made.dtype) == np.dtype(taken.dtype)
        ):
            delivered[(e.producer, e.output)] = taken.obj_type
    # A restage held in L1 of lanes each sending a round's slot of several of
    # their objects: each lane's fifo delivers its slot (``Staging.delivers``).
    # Offered before the producer builds, which may join its cores instead.
    slotted: set[tuple[int, str]] = set()
    # An output several restages held in L1 read delivers them one slot, the
    # same to each; one restaged through memtiles takes it as the output's
    # object (``Staging``'s ``reading``).
    slots: dict[tuple[int, str], set[Any]] = {}
    staged_readers: dict[tuple[int, str], list[Edge]] = {}
    for e in fusion.edges:
        if (
            e.kind is EdgeKind.STAGED
            and (e.producer, e.output) not in kept
            and (e.consumer, e.input) not in {(c, name) for c, name, _ in fusion.slices}
        ):
            staged_readers.setdefault((e.producer, e.output), []).append(e)
            continue
        if (
            e.kind is not EdgeKind.STREAM
            or (e.producer, e.output) in kept
            or (e.consumer, e.input) in {(c, name) for c, name, _ in fusion.slices}
            or not any({e.producer, e.consumer} <= set(g) for g in fusion.workers)
        ):
            slots[(e.producer, e.output)] = {None}
            continue
        (made,) = [
            b
            for b in designs[fusion.steps.index(e.producer)].op.buffers
            if b.name == e.output
        ]
        (taken,) = [
            b
            for b in designs[fusion.steps.index(e.consumer)].op.buffers
            if b.name == e.input
        ]
        if made.join is not None or taken.mismatch(made, taken.op.dev) is None:
            slots[(e.producer, e.output)] = {None}
            continue
        try:
            slot = Staging(made, taken, held=True, delivered=True).delivers
        except Unstageable:
            slot = None
        slots.setdefault((e.producer, e.output), set()).add(slot)
    for made_by, offered in slots.items():
        if len(offered) != 1 or None in offered:
            continue
        (slot,) = offered
        made = next(
            b
            for b in designs[fusion.steps.index(made_by[0])].op.buffers
            if b.name == made_by[1]
        )
        try:
            for e in staged_readers.get(made_by, ()):
                (later_input,) = [
                    b
                    for b in designs[fusion.steps.index(e.consumer)].op.buffers
                    if b.name == e.input
                ]
                Staging(made, later_input, reading=slot)
        except Unstageable:
            continue
        delivered[made_by] = slot
        slotted.add(made_by)
    # Each worker group's lanes by the core ``share`` runs them on: lanes
    # meeting lane for lane, or a restage's pairs, are one core. Its hub is
    # the core running the most of a group's steps.
    lanes_of: dict[tuple[int, int], frozenset[tuple[int, int]]] = {}
    for e in fusion.edges:
        if (
            e.kind is EdgeKind.CASCADE
            or e.across_calls
            or not any({e.producer, e.consumer} <= set(g) for g in fusion.workers)
        ):
            continue
        (made,) = [
            b
            for b in designs[fusion.steps.index(e.producer)].op.buffers
            if b.name == e.output
        ]
        (taken,) = [
            b
            for b in designs[fusion.steps.index(e.consumer)].op.buffers
            if b.name == e.input
        ]
        if not (made.streamed and taken.streamed) or made.join is not None:
            continue
        if taken.mismatch(made, taken.op.dev) is None:
            paired = [(k, k) for k in range(made.lanes)]
        else:
            try:
                paired = Staging(made, taken, held=e.kind is EdgeKind.STREAM).pairs
            except Unstageable:
                continue
        for k, j in paired:
            merged = lanes_of.get((e.producer, k), frozenset({(e.producer, k)})) | (
                lanes_of.get((e.consumer, j), frozenset({(e.consumer, j)}))
            )
            lanes_of.update(dict.fromkeys(merged, merged))
    steps_on = {core: len({s for s, _ in core}) for core in set(lanes_of.values())}
    # Each held restage's link between exactly two of the group's cores may
    # go on either's tile (``Staging.wire``): by ``(consumer, input)``, each
    # join's sink lane to the source lane on the other core, each
    # distribute's source lane to the sink lane on the other, and whether
    # the other runs fewer of the group's steps.
    candidates: dict[tuple[int, str], dict[tuple[str, int], tuple[int, bool]]] = {}
    for e in fusion.edges:
        if (
            e.kind is not EdgeKind.STREAM
            or e.across_calls
            or (e.consumer, e.input) in {(c, name) for c, name, _ in fusion.slices}
        ):
            continue
        if (e.producer, 0) not in lanes_of or (e.consumer, 0) not in lanes_of:
            continue
        (made,) = [
            b
            for b in designs[fusion.steps.index(e.producer)].op.buffers
            if b.name == e.output
        ]
        (taken,) = [
            b
            for b in designs[fusion.steps.index(e.consumer)].op.buffers
            if b.name == e.input
        ]
        if made.join is not None or taken.mismatch(made, taken.op.dev) is None:
            continue
        try:
            plan = Staging(
                made, taken, held=True, delivered=(e.producer, e.output) in slotted
            )
        except Unstageable:
            continue
        core = {
            lane: lanes_of.get(lane, frozenset({lane}))
            for k, j, *_ in plan.pieces
            for lane in ((e.producer, k), (e.consumer, j))
        }
        cut = Counter(k for k, *_ in plan.pieces)
        taking = Counter(j for _, j, *_ in plan.pieces)
        # A source the host or another edge reads too pools its readers only
        # on its writer's tile, so its distributes stay there.
        alone = (e.producer, e.output) not in fusion.kept and [
            (d.producer, d.output) for d in fusion.edges
        ].count((e.producer, e.output)) == 1
        for k in cut if alone else ():
            here = core[(e.producer, k)]
            others = {
                j: core[(e.consumer, j)]
                for q, j, *_ in plan.pieces
                if q == k and core[(e.consumer, j)] != here
            }
            if cut[k] > 1 and len(set(others.values())) == 1:
                j = min(others)
                candidates.setdefault((e.consumer, e.input), {})[("distribute", k)] = (
                    j,
                    steps_on.get(others[j], 1) < steps_on.get(here, 1),
                )
        for j in taking:
            here = core[(e.consumer, j)]
            others = {
                k: core[(e.producer, k)]
                for k, i, *_ in plan.pieces
                if i == j and core[(e.producer, k)] != here
            }
            if (
                taking[j] > 1
                and j not in plan.beside
                and len(set(others.values())) == 1
            ):
                k = min(others)
                candidates.setdefault((e.consumer, e.input), {})[("join", j)] = (
                    k,
                    steps_on.get(others[k], 1) < steps_on.get(here, 1),
                )
    # Each candidate link goes where the counts say (``choose_homes``): the
    # fusion composed with each choice of homes, every one where four or
    # fewer links may move, else none, each alone and all.
    if homed is None and candidates:
        links = [(edge, link) for edge, of in candidates.items() for link in of]
        masks = (
            list(itertools.product((False, True), repeat=len(links)))
            if len(links) <= 4
            else [
                tuple(i == n for i in range(len(links))) for n in range(-1, len(links))
            ]
            + [(True,) * len(links)]
        )
        variants = []
        for mask in masks:
            moved: dict[tuple[int, str], dict[tuple[str, int], int]] = {}
            for (edge, link), move in zip(links, mask, strict=True):
                if move:
                    moved.setdefault(edge, {})[link] = candidates[edge][link][0]
            configured, _ = fused_configuration(
                name,
                fusion,
                [OperatorDesign(d.op) for d in designs],
                words,
                dispatch,
                independent,
                device,
                shared,
                spread,
                tenants,
                homed=moved,
            )
            variants.append(
                (
                    moved,
                    core_counts(
                        Program.compose(
                            [configured], entry=configured.runtimes[0]
                        ).resolve_program(),
                        next(iter(designs)).op.dev,
                    ),
                )
            )
        homed = choose_homes(candidates, variants, next(iter(designs)).op.dev)
    homes: Mapping[tuple[int, str], Mapping[tuple[str, int], int]] = homed or {}
    # Over packets, the whole lanes a held restage's join takes by DMA ride
    # out-of-order flows onto its tile's one shared input channel
    # (``Staging.whole_joined``), as its distributed pieces do: one delivering
    # a slot of several objects gives them a segment each (``JOIN_PIECES``).
    out_of_order: dict[tuple[int, str], set[int]] = {}
    # Each such output's joins and their pools' depths, in rounds, and those
    # with a join on a core, which keeps its reader's depth.
    pools: dict[tuple[int, str], dict[Edge, int]] = {}
    core_joined: set[tuple[int, str]] = set()
    for e in fusion.edges if fusion.packets else ():
        if (
            e.kind is not EdgeKind.STREAM
            or (e.producer, e.output) in kept
            or (e.consumer, e.input) in {(c, name) for c, name, _ in fusion.slices}
            or not any({e.producer, e.consumer} <= set(g) for g in fusion.workers)
        ):
            continue
        (made,) = [
            b
            for b in designs[fusion.steps.index(e.producer)].op.buffers
            if b.name == e.output
        ]
        (taken,) = [
            b
            for b in designs[fusion.steps.index(e.consumer)].op.buffers
            if b.name == e.input
        ]
        if made.join is not None or taken.mismatch(made, taken.op.dev) is None:
            continue
        try:
            staging = Staging(
                made,
                taken,
                held=True,
                delivered=(e.producer, e.output) in slotted,
            )
        except Unstageable:
            continue
        # A lane whose join is homed on its own core lands there in place.
        lanes = staging.whole_joined - {
            k
            for (kind, _), k in homes.get((e.consumer, e.input), {}).items()
            if kind == "join"
        }
        # As the dialect pools it: its rounds, its reader's chosen depth where
        # the output delivers it none, and the depth its reader's end keeps,
        # but for joins all beside their cores, re-armed every call, which
        # hold the call's rounds (``Staging.joined_beside``).
        if lanes:
            pools.setdefault((e.producer, e.output), {})[e] = max(
                [
                    0 if (e.producer, e.output) in delivered else chosen.get(e, 0),
                    *staging.rounds,
                    *([] if staging.joined_beside else [taken.l1_depth]),
                ]
            )
            if not staging.joined_beside:
                core_joined.add((e.producer, e.output))
        if lanes and (e.producer, e.output) in slotted and not JOIN_PIECES:
            raise OutOfOrderSlots(
                f"{e}: a held restage's lanes {sorted(lanes)} joined out of order, "
                f"each delivering slots of several of its objects, which an "
                f"out-of-order flow does not take, is not built yet"
            )
        if lanes:
            out_of_order.setdefault((e.producer, e.output), set()).update(lanes)
    # A lane landing its slot as k of its objects (``JOIN_PIECES``) names one
    # receiving descriptor an object at every join it reaches, so each join's
    # pool is the deepest's, D rounds, and the lane sends from D * k buffers.
    pieced: dict[tuple[int, str], int] = {}
    pooled: dict[Edge, int] = {}
    for made_by, joins in pools.items() if JOIN_PIECES else ():
        if made_by not in slotted:
            continue
        (made,) = [
            b
            for b in designs[fusion.steps.index(made_by[0])].op.buffers
            if b.name == made_by[1]
        ]
        # Only a join lands a lane's pieces a segment each: a reader taking a
        # lane alone, restaged whole or read as it is, receives its slot.
        for e in staged_readers.get(made_by, ()):
            (later_input,) = [
                b
                for b in designs[fusion.steps.index(e.consumer)].op.buffers
                if b.name == e.input
            ]
            alone = out_of_order[made_by] & {
                ins[0]
                for ins, *_ in Staging(
                    made, later_input, reading=delivered[made_by]
                ).groups
                if len(ins) == 1
            }
            if alone:
                raise OutOfOrderSlots(
                    f"{e}: lanes {sorted(alone)} go out of order in pieces, which "
                    f"only a join lands; a reader taking each alone, as its "
                    f"slot, is not built yet"
                )
        deepest = max(joins.values())
        pooled.update(dict.fromkeys(joins, deepest))
        slot = math.prod(np_ndarray_type_get_shape(delivered[made_by]))
        pieced[made_by] = deepest * (slot // math.prod(made.obj_shape))
    arrays: dict[int, BuiltArray] = {}
    scalars = [None] * len(designs) if dispatch is None else dispatch
    # A member's buffers on-chip edges carry stay circuits: fed inputs, and
    # outputs read on-chip whose drain the host does not keep. A restage held
    # in L1 joins its pieces out of order over packets instead.
    on_chip = (
        {(e.consumer, e.input) for e in fusion.edges}
        | {(p, output) for (p, output) in first_reader if (p, output) not in kept}
        | {(reader, input) for _, _, reader, input, _ in fusion.inflows}
    )
    # A stream within one worker group whose producer joins its cores' fifos
    # in a memtile: its consumer's kernel is spliced into those cores.
    joined_in = [
        e
        for e in fusion.edges
        if e.kind is EdgeKind.STREAM
        and any({e.producer, e.consumer} <= set(group) for group in fusion.workers)
    ]
    spliced: dict[int, Spliced] = {}
    spliced_from: dict[int, int] = {}
    slice_at = {(c, name): at for c, name, at in fusion.slices}
    sliced: dict[tuple[int, str], Any] = {}
    slicings: dict[tuple[int, str], Slicing] = {}
    for design, j, own in zip(designs, fusion.steps, scalars, strict=True):
        if j in through.values():
            arrays[j] = DissolvedArray(design, words)
            continue
        into = [
            e
            for e in incoming.get(j, ())
            if e in joined_in
            and spliceable(design.op)
            and next(
                b for b in arrays[e.producer].op.buffers if b.name == e.output
            ).join
            is not None
        ]
        if into:
            (e,) = into
            spliced[j] = splice(
                e,
                design,
                arrays[e.producer],
                incoming.get(j, ()),
                any(c.producer == j for c in cascades),
                words,
            )
            arrays[j] = spliced[j].array
            spliced_from[j] = e.producer
            continue
        fed: dict[str, Operand | Any] = {}
        # A stream within one worker group whose lanes do not meet: restaged
        # in L1, linked on its lanes' cores once share() makes them.
        held: list[str] = []
        for e in incoming.get(j, ()):
            if e.kind is EdgeKind.CASCADE:
                continue
            (source,) = [b for b in arrays[e.producer].op.buffers if b.name == e.output]
            if (j, e.input) in slice_at and (j, e.input) not in sliced:
                # One split, on a memtile or in place on the producer's core,
                # sends every slice of the output.
                group = [
                    d
                    for d in fusion.edges
                    if (d.producer, d.output) == (e.producer, e.output)
                    and (d.consumer, d.input) in slice_at
                ]
                slicing = Slicing(
                    source,
                    [
                        (
                            next(
                                b
                                for b in designs[
                                    fusion.steps.index(d.consumer)
                                ].op.buffers
                                if b.name == d.input
                            ),
                            slice_at[(d.consumer, d.input)],
                        )
                        for d in group
                    ],
                    e in joined_in,
                )
                by_start = sorted(group, key=lambda d: slice_at[(d.consumer, d.input)])
                sliced.update(
                    ((d.consumer, d.input), fifo)
                    for d, fifo in zip(by_start, slicing.build(), strict=True)
                )
                slicings |= {(d.consumer, d.input): slicing for d in group}
            (sink,) = [b for b in design.op.buffers if b.name == e.input]
            # Its producer's cores joined in a memtile, a reader not spliced
            # into them restages the cores' own fifos.
            if (
                e in joined_in
                and (j, e.input) not in slice_at
                and (
                    sink.mismatch(source, sink.op.dev) is not None
                    or source.join is not None
                )
            ):
                if (e.producer, e.output) in kept or not source.lane_fifos:
                    raise NotImplementedError(
                        f"{e}: a restage held in L1 of an output read elsewhere "
                        f"too, or bound without its fifos, is not built yet"
                    )
                held.append(e.input)
            fed[e.input] = sliced.get((j, e.input), source)
        # An inflow's reader reads the stream the host fills its source's input with.
        for source_step, source_input, reader, input, _ in fusion.inflows:
            if reader == j:
                fed[input] = next(
                    b for b in arrays[source_step].op.buffers if b.name == source_input
                )
        # Its host fills joined in runs of ``Fusion.fills``, each run's host lane
        # split in a memtile, a circuit (``Operand.fill_join``); a fill sharing
        # its core's channel arrives from the split out of order.
        joined_fills = (
            {
                b.name: fusion.fills
                for b in design.op.buffers
                if b.fills
                and b.streamed
                and (j, b.name) not in on_chip
                and b.lanes > 1
                and b.lanes % fusion.fills == 0
            }
            if fusion.fills is not None and fusion.fills > 1
            else {}
        )
        arrays[j] = BuiltArray(
            design,
            words,
            own,
            fed=fed,
            staged=fusion.kind is FusionKind.STAGED,
            held=held,
            later=[e.input for e in later if e.consumer == j],
            depths={
                **{
                    e.output: chosen[e]
                    for (p, _), e in first_reader.items()
                    if p == j and e in chosen and (p, e.output) not in kept
                },
                # A pieced lane sends from D * k buffers whatever its first
                # reader chose, or where it chose none.
                **{o: d for (p, o), d in pieced.items() if p == j},
                # A dissolved read's chosen depth is its reader's fill's.
                **{
                    e.input: e.depth
                    for e in read
                    if e.consumer == j and e.depth is not None
                },
                # A delivered stream's depth counts the producer's objects;
                # its reader takes its own, at its own depth.
                **{
                    e.input: chosen[e]
                    for e in incoming.get(j, ())
                    if e in chosen and (e.producer, e.output) not in delivered
                },
                # A join of pieced out-of-order lanes pools the deepest's rounds.
                **{e.input: d for e, d in pooled.items() if e.consumer == j},
                # A DDR edge's reader fills its input from host memory at the
                # edge's chosen depth.
                **{name: depth for s, name, depth in fusion.filled if s == j},
                **{
                    input: depth
                    for _, _, reader, input, depth in fusion.inflows
                    if reader == j and depth is not None
                },
            },
            leasts={
                **{
                    e.output: least[e]
                    for (p, _), e in first_reader.items()
                    if p == j
                    and e in least
                    and e not in chosen
                    and (p, e.output) not in kept
                },
                **{
                    e.input: least[e]
                    for e in incoming.get(j, ())
                    if e in least and e not in chosen
                },
            },
            # A fill sharing its core's channel reaches its memtile on a
            # circuit: on the shim's shared channel too, the router finds a
            # wait cycle through both.
            packeted=(
                [
                    b.name
                    for b in design.op.buffers
                    if not b.drains
                    and (j, b.name) not in on_chip
                    and b.name not in (shared or {}).get(j, ())
                    and b.name not in joined_fills
                ]
                + held
                if fusion.packets
                else ()
            ),
            spread=(spread or {}).get(j),
            shared=(shared or {}).get(j, ()),
            splices=[e.output for e in [*joined_in, *cascades] if e.producer == j],
            restaged_by={
                e.output: next(
                    b
                    for b in designs[fusion.steps.index(e.consumer)].op.buffers
                    if b.name == e.input
                )
                for e in joined_in
                if e.producer == j
                and not spliceable(designs[fusion.steps.index(e.consumer)].op)
                and (e.consumer, e.input) not in slice_at
            },
            joined_drains=(
                {
                    b.name: fusion.drains
                    for b in design.op.buffers
                    if b.drains
                    and (j, b.name) not in first_reader
                    and b.lanes > 1
                    and b.lanes % fusion.drains == 0
                }
                if fusion.drains is not None and fusion.drains > 1
                else None
            ),
            joined_fills=joined_fills,
            delivers={o: t for (p, o), t in delivered.items() if p == j},
            out_of_order={o: k for (p, o), k in out_of_order.items() if p == j},
            # Its joins re-armed every call, an output's memtile joins of the
            # same lanes hold the call's rounds too (``Staging.pooled``).
            rearmed=[o for p, o in set(pools) - core_joined if p == j],
            drain_depths={
                e.output: e.depth
                for e in through
                if e.producer == j and e.depth is not None
            },
            passes={o: n for (p, o), n in passes.items() if p == j},
            pooled=[name for s, name in fusion.hoisted if s == j],
        )
        # Joined, an output's cores deliver their own slots (``Staging``'s
        # cores), so a slot offered its lanes is not its reader's.
        for b in arrays[j].op.buffers:
            if (j, b.name) in slotted and b.join is not None:
                b.delivers = None
        # A slice read in place pairs its core with its producer's, and links
        # once share() makes them one (``Slicing.wire``).
        for b in arrays[j].op.buffers:
            slicing = slicings.get((j, b.name))
            if slicing is not None and slicing.held:
                b.restage, b.staged = slicing, [sliced[(j, b.name)]]
        for producer, output in fusion.kept:
            if producer == j:
                (drained,) = [b for b in arrays[j].op.buffers if b.name == output]
                drained.keeps_host = True
    coupled = (
        coupled_fills(fusion, arrays, chosen, least, later)
        if fusion.packets and spread is None
        else None
    )
    if coupled is not None:
        # A shim channel sends each fill's call whole before the next: the
        # coupled lanes over packets share channels only in chains
        # (``coupled_chains``), across the shims' columns first, each cut to
        # spare channels and to the tasks a channel's queue takes, so every
        # task is issued before any is awaited.
        why, fills = coupled
        dev = designs[0].op.dev
        assert dev is not None, "a fusion is built with a device bound"
        model = get_target_model(dev.resolve())
        channels = [
            (column, channel)
            for channel in range(
                model.get_num_source_shim_mux_connections(0, 0, WireBundle.DMA)
            )
            for column in range(dev.cols)
        ]
        queue = model.get_dma_task_queue_depth()
        pieces = coupled_chains(arrays, fills)
        # Cut in place, so each operand's lanes keep their channels' order.
        while len(pieces) < len(channels) and any(len(p) > 1 for p in pieces):
            longest = max(range(len(pieces)), key=lambda k: len(pieces[k]))
            cut = pieces[longest]
            pieces[longest : longest + 1] = [cut[: len(cut) // 2], cut[len(cut) // 2 :]]
        if len(pieces) > len(channels) or any(len(p) > queue for p in pieces):
            raise CoupledPacketFills(
                f"{why}: their {sum(n for _, _, n in fills)} lanes over packet "
                f"flows share a shim channel only in chains no lane waits behind "
                f"a lane its steps wait on, at most {queue} a channel, and take "
                f"{len(pieces)} such, past the device's {len(channels)} shim "
                f"sending channels"
            )
        chained = sorted(
            {(j, operand) for p in pieces if len(p) > 1 for j, operand, _ in p}
        )
        # A chained lane relayed through a memtile has a second leg no route
        # check follows yet.
        for j, operand in chained:
            (lanes,) = [b for b in arrays[j].op.buffers if b.name == operand]
            if any(f.links for f in lanes.lane_fifos):
                raise CoupledPacketFills(
                    f"{why}: their lanes share shim channels in chains, and "
                    f"{operand}'s lanes reach their cores through a memtile, "
                    f"whose relay no route check follows yet"
                )
        at_lane: dict[tuple[int, str, int], tuple[int, int]] = {
            lane: at for piece, at in zip(pieces, channels) for lane in piece
        }
        spread_of: dict[int, dict[str, list[tuple[int, int]]]] = {}
        for j, operand, n in fills:
            spread_of.setdefault(j, {})[operand] = [
                at_lane[(j, operand, lane)] for lane in range(n)
            ]
        return fused_configuration(
            name,
            whole,
            designs,
            words,
            dispatch,
            independent,
            device,
            shared,
            spread_of,
            tenants,
            homes,
        )
    before: dict[int, list[Worker]] = {}
    after: dict[int, list[Worker]] = {}
    relays: list[tuple[Worker, Worker]] = []
    for e in cascades:
        (source,) = [b for b in arrays[e.producer].op.buffers if b.name == e.output]
        (sink,) = [b for b in arrays[e.consumer].op.buffers if b.name == e.input]
        sending, receiving = spliced.get(e.producer), spliced.get(e.consumer)
        if sending is not None or receiving is not None or source.join is not None:
            relays += cascade_cores(
                e, arrays[e.producer], sending, receiving, sink, before, after
            )
            continue
        per_object = math.prod(source.obj_shape)
        moved = source.moved_per_lane(source.op.dev)
        for lane, (reading, writing) in enumerate(source.cascade_to(sink)):
            objects = -(-moved.get(lane, 0) // per_object)
            pair = (
                cascade_relay(reading, objects, True),
                cascade_relay(writing, objects, False),
            )
            for j, end, at, relay in (
                (e.producer, reading, after, pair[0]),
                (e.consumer, writing, before, pair[1]),
            ):
                cores = [
                    w
                    for w in arrays[j].workers
                    if any(
                        isinstance(h, ObjectFifoHandle)
                        and h.object_fifo is end.object_fifo
                        for h in w.fifos
                    )
                ]
                if len(cores) != 1:
                    raise NotImplementedError(
                        f"{e}: a cascade whose lane {lane} is not one core's at "
                        f"each end (a memtile joins or splits it) is not built yet"
                    )
                at.setdefault(id(cores[0]), []).append(relay)
            relays.append(pair)
    grouped_steps = {s for group in fusion.workers for s in group}
    alone = [
        (j,)
        for j in fusion.steps
        if j not in grouped_steps
        and any(id(w) in before or id(w) in after for w in arrays[j].workers)
    ]
    # Each step's own cores, before splices and groups join them.
    built = {j: list(arrays[j].workers) for j in fusion.steps}
    joined: dict[int, Worker] = {}
    for j, made in spliced.items():
        producer = arrays[spliced_from[j]]
        for writer, stage in made.cores:
            (worker,) = stage.workers
            bodies = [
                writer,
                *before.get(id(worker), ()),
                worker,
                *after.get(id(worker), ()),
            ]
            try:
                core = Worker.join(bodies)
            except ValueError as e:  # joining what mlir-aie does not join
                raise NotImplementedError(
                    f"splicing step {j} into step {spliced_from[j]}'s cores is not "
                    f"built yet: {e}"
                ) from e
            producer.workers = [core if w is writer else w for w in producer.workers]
            joined |= {id(w): core for w in bodies}
    # A merge runs each member's sequence whole before the next writes its
    # words, so its members keep their own barriers.
    phase_of = (
        None
        if fusion.kind is FusionKind.MERGE
        else (
            phases(whole, {j: arrays[j].op for j in whole.steps})
            if fusion.phased
            else dict.fromkeys(whole.steps, 0)
        )
    )
    for group in [*fusion.workers, *alone]:
        if any(j in spliced for j in group):
            if len(group) != 2 or group[1] not in spliced:
                raise NotImplementedError(
                    f"one core for steps {tuple(group)} is not built yet: a step "
                    f"spliced into its producer's cores shares them with no other"
                )
            continue
        joined |= share(
            group,
            [
                e
                for e in fusion.edges
                if e.kind is not EdgeKind.CASCADE
                and {e.producer, e.consumer} <= set(group)
            ],
            arrays,
            before,
            after,
            phase_of,
        )
    # Each restage held in L1 links on the cores its lanes run on, joined;
    # a lane several cores read stays on its producer's, read in place by
    # the cores that reach it.
    cores = [w for j in fusion.steps for w in arrays[j].workers]
    for e in joined_in:
        (source,) = [b for b in arrays[e.producer].op.buffers if b.name == e.output]
        (sink,) = [b for b in arrays[e.consumer].op.buffers if b.name == e.input]
        restage = sink.restage
        if restage is None:
            for fifo in source.lane_fifos:
                ends = [(w, h) for w in cores for h in w.fifos if h.object_fifo is fifo]
                readers = sum(h.handle_type == "cons" for _, h in ends)
                # Every end on one core, the fifo is that core's own already.
                if len({id(w) for w, _ in ends}) == 1:
                    continue
                if readers > 1 and in_place(fifo):
                    fifo.delegate_tile = next(
                        w for w, h in ends if h.handle_type == "prod"
                    ).tile
            continue
        if not restage.held:
            continue
        restage.wire(
            *(
                [
                    next(
                        w for w in cores if any(h.object_fifo is f for h in w.fifos)
                    ).tile
                    for f in fifos
                ]
                for fifos in (restage.source_fifos, sink.staged)
            ),
            homes=homes.get((e.consumer, e.input), {}),
        )
    # The allocate takes a fifo read by one link at most whose pool it owns (a
    # distribute's or a forward's, its one input): read by more, it moves by DMA.
    fifos = {id(h.object_fifo): h.object_fifo for w in cores for h in w.fifos}
    for fifo in fifos.values():
        owning = [
            link
            for link in fifo.links
            if len(link.srcs) == 1 and link.srcs[0].object_fifo is fifo
        ]
        if fifo.delegate_tile is not None and len(owning) > 1:
            fifo.delegate_tile = None
        if fifo.delegate_tile is None or owning:
            continue
        # A link's output allocated to a tile of its own shares that pool with
        # one reader: the dialect's allocate is 1-to-1 off its producer's tile.
        producer, *readers = next(
            h for w in cores for h in w.fifos if h.object_fifo is fifo
        ).all_of_endpoints()
        if isinstance(producer, ObjectFifoLink) and len(readers) > 1:
            raise NotImplementedError(
                f"a link's pool {len(readers)} readers take, allocated to a tile "
                f"of its own, is not built yet: the dialect "
                f"allocates a pool to one reader only, off its producer's tile "
                f"(objectfifo.allocate, 1-to-1)"
            )
    if fusion.packets and shared is None:
        short = short_channels(
            {j: arrays[j] for j in fusion.steps},
            {j: [joined.get(id(w), w) for w in cores] for j, cores in built.items()},
        )
        if short:
            return fused_configuration(
                name,
                whole,
                designs,
                words,
                dispatch,
                independent,
                device=device,
                shared=short,
                tenants=tenants,
                homed=homes,
            )
    for send, receive in relays:
        CascadeFlow(joined[id(send)], joined[id(receive)])
    # The neighbour's operand moves through the dissolved or bypassed step's
    # walk.
    for e, j in read.items():
        neighbour, name = (
            (e.producer, e.output) if j == e.consumer else (e.consumer, e.input)
        )
        (moved,) = [b for b in arrays[neighbour].op.buffers if b.name == name]
        moved.through = arrays[j].op.moved_through(moved)
    running = [j for j in fusion.steps if j not in through.values()]
    grouped: dict[int, list[str]] = {}
    if fusion.phased:
        for j, p in (
            phase_of or phases(whole, {j: arrays[j].op for j in whole.steps})
        ).items():
            if j in running:
                grouped.setdefault(p, []).append(str(j))
    hosted = {
        tenant: dict(
            zip(
                [str(j) for j in whole.steps],
                fused_configuration(
                    tenant,
                    whole,
                    own,
                    words,
                    None,
                    None,
                    device,
                    shared,
                    spread,
                    homed=homes,
                )[1],
                strict=True,
            )
        )
        for tenant, own in (tenants or {}).items()
    }
    configured = configuration(
        name,
        {str(j): arrays[j] for j in running} | dict(independent or {}),
        steps=[str(j) for j in running],
        # A merge's steps have no edge to keep alive across a shared task
        # group; run them back to back, each fully awaited.
        fuse=fusion.kind is not FusionKind.MERGE,
        phases=[grouped[p] for p in sorted(grouped)],
        burst=fusion.burst,
        transfer_bytes=fusion.transfer_bytes,
        device=device,
        chunks=fusion.chunks,
        in_flight=fusion.in_flight,
        hoisted={
            str(j): [name for s, name in fusion.hoisted if s == j]
            for j in {s for s, _ in fusion.hoisted}
            if j in running
        },
        tenants={
            tenant: {str(j): own[str(j)] for j in running}
            for tenant, own in hosted.items()
        },
    )
    return configured, [arrays[j] for j in fusion.steps]


def spliceable(op: Operator) -> bool:
    """Return whether ``op`` splices into a producer's cores (``splice``): an elementwise operator over tiles, with one output and no per-call value.

    Another reads a joined output on its cores restaged instead
    (``Staging``'s cores).
    """
    return (
        isinstance(op, Elementwise)
        and not isinstance(op, Rowwise)
        and len(op.outputs) == 1
        and not op.values
    )


@dataclasses.dataclass
class Spliced:
    """A step spliced into its producer's cores (``splice``).

    Attributes:
        array: The step's array, its host operands moving along the
            producer's lanes.
        cores: Each core's own worker and its stage, lane by lane: what
            ``Worker.join`` makes one core, relays between.
        arriving: Each input the cascade fills, the fifo a core's stage
            reads it from, in ``cores``' order.
    """

    array: SplicedArray
    cores: list[tuple[Worker, BuiltArray]]
    arriving: dict[str, list[ObjectFifo]]


def splice(
    edge: Edge,
    design: OperatorDesign,
    producer: BuiltArray,
    incoming: Sequence[Edge],
    cascaded: bool,
    words: Mapping[str, str] | None = None,
) -> Spliced:
    """Splice step ``design``'s kernel into ``producer``'s cores, which ``edge`` streams it from: a stage on each core.

    ``producer``'s output joins its cores' fifos in a memtile, and was built
    to splice (``Operand.splices``). Each core runs the step on its own
    tile, as a finish step would (``FinishStep.consumer_at``), after its own
    body; the stages' outputs take the cores' places in the join, so the
    output's lanes carry the step's, unless its output leaves on the
    cascade (``cascaded``), each core's from that core. Each other input
    arrives in the same tiles: on the cascade, to each core (``arriving``),
    or its host buffer moving along the output's lanes, split in a memtile
    at the join's offsets and in its order (the output's ``to_stream`` as
    the split's ``from_stream``). The cores are joined later, relays
    between (``fused_configuration``).

    Args:
        edge: The stream from the producer's output into the step.
        design: The step's design.
        producer: The producer's array.
        incoming: Every edge into the step.
        cascaded: The step's output leaves on the cascade.
        words: On a full ELF, the shared scratchpad words.

    Raises:
        NotImplementedError: The step is not an elementwise operator over
            tiles, has another output or a per-call value, another of its
            inputs is fed on-chip other than by the cascade, or the output
            is read by another step or the host too: splicing those is not
            built yet.
        ValueError: The stage's output tile is not the core's
            (``Operand.join_from``).
    """
    op = design.op
    (source,) = [b for b in producer.op.buffers if b.name == edge.output]
    join = source.join
    assert join is not None, "splice() takes an output its build joined"
    if not spliceable(op):
        raise NotImplementedError(
            f"splicing {type(op).__name__} into {type(producer.op).__name__}'s "
            f"cores is not built yet: a step spliced into a producer's cores is "
            f"an elementwise operator over tiles, with one output and no per-call "
            f"value"
        )
    others = [e for e in incoming if e != edge]
    if (
        any(e.kind is not EdgeKind.CASCADE for e in others)
        or source.keeps_host
        or source.feeds
    ):
        raise NotImplementedError(
            f"splicing {type(op).__name__} into {type(producer.op).__name__}'s "
            f"cores is not built yet where another of its inputs is fed on-chip "
            f"but by the cascade, or {source.name} is read elsewhere too"
        )
    on_cascade = {e.input for e in others}
    names = [b.name for b in op.inputs]
    step = FinishStep.of(op, names.index(edge.input))
    (out,) = op.outputs
    moved = source.moved_per_lane(source.op.dev)
    per_object = math.prod(source.obj_shape)
    hosts: dict[str, list] = {
        b.name: []
        for b in op.buffers
        if b.name != edge.input and b.name not in on_cascade
    }
    if cascaded:
        del hosts[out.name]
    else:
        hosts[out.name] = list(source.handles)
    cores_of: list[tuple[Worker, BuiltArray]] = []
    arriving: dict[str, list[ObjectFifo]] = {n: [] for n in on_cascade}
    for lane, cores in enumerate(source.core_fifos):
        objects = -(-moved.get(lane, 0) // per_object)
        tiles: dict[str, list[ObjectFifo]] = {}
        for b in op.inputs:
            types = [np.ndarray[tuple(c.shape), np.dtype[b.dtype]] for c in cores]
            if b.name == edge.input:
                continue
            if b.name in on_cascade:
                # The receiving relay runs through before the stage reads.
                tiles[b.name] = [ObjectFifo(t, depth=objects) for t in types]
                arriving[b.name] += tiles[b.name]
                continue
            if join.from_streams is not None:
                raise NotImplementedError(
                    f"splicing {type(op).__name__} into {type(producer.op).__name__}'s "
                    f"cores is not built yet where another of its inputs is split "
                    f"to them: each core's objects are in a layout its join "
                    f"restores, which the split would have to make"
                )
            mirror = ObjectFifo(
                np.ndarray[tuple(source.obj_shape), np.dtype[b.dtype]],
                depth=source.lane_fifos[lane].depth,
            )
            hosts[b.name].append(mirror.prod())
            tiles[b.name] = mirror.cons(
                from_stream=source.lane_fifos[lane].to_stream
            ).split(
                join.offsets, tile=join.tiles[lane], obj_types=types, depths=join.depths
            )
        made = []
        # Each core's share of a lane's object, from its offset to the next:
        # several of its own objects where its object is smaller.
        ends = sorted([*join.offsets, per_object])
        for k, core in enumerate(cores):
            line = math.prod(core.shape)
            share = min(e for e in ends if e > join.offsets[k]) - join.offsets[k]
            stage = BuiltArray(
                OperatorDesign(
                    step.consumer_at(line, op.dev, objects * share // line * line)
                ),
                words,
                fed={edge.input: core} | {n: fifos[k] for n, fifos in tiles.items()},
                # Joined as the producer's core would be, in its layout.
                walked=(
                    {out.name: join.from_streams[k]}
                    if join.from_streams is not None
                    else None
                ),
            )
            made.append(stage.op.outputs[0])
            (writer,) = [
                w
                for w in producer.workers
                if any(
                    isinstance(h, ObjectFifoHandle) and h.object_fifo is core
                    for h in w.fifos
                )
            ]
            cores_of.append((writer, stage))
        if not cascaded:
            source.join_from(lane, made)
    return Spliced(
        SplicedArray(
            design,
            source,
            edge.input,
            hosts,
            [stage for _, stage in cores_of],
        ),
        cores_of,
        arriving,
    )


def cascade_cores(
    edge: Edge,
    producer: BuiltArray,
    sending: Spliced | None,
    receiving: Spliced | None,
    sink: Operand,
    before: dict[int, list[Worker]],
    after: dict[int, list[Worker]],
) -> list[tuple[Worker, Worker]]:
    """Carry ``edge`` over the cascade core by core, where an end is spliced or joined in a memtile: a relay pair a core.

    The sending end's cores are the spliced step's (``sending``), each core's
    stage output, or the cores of an output joined in a memtile (its
    ``core_fifos``); the receiving end's are the spliced step's
    (``receiving``), each core's fifo of the input (``Spliced.arriving``).
    Each sending relay runs after its core's body (``after``), each
    receiving one before (``before``).

    Returns:
        Each core pair's relays, sending then receiving.

    Raises:
        NotImplementedError: An end is neither spliced nor joined, the two
            ends' cores do not pair one to one with one object type, or the
            sending cores' join restores their layout (``Join.from_streams``).
    """
    (source,) = [b for b in producer.op.buffers if b.name == edge.output]
    # A join that restores its cores' layout (``Join.from_streams``): each
    # core, or a stage spliced into it, sends its objects in that layout.
    if source.join is not None and source.join.from_streams is not None:
        raise NotImplementedError(
            f"{edge}: a cascade from cores whose join restores the layout their "
            f"objects are written in (from_streams) is not built yet: each core "
            f"sends its objects in that layout, which no receiving core reads"
        )
    if sending is not None:
        sends = [
            (stage.workers[0], stage.op.outputs[0].reader(0))
            for _, stage in sending.cores
        ]
        for _, stage in sending.cores:
            stage.op.outputs[0].cascade = sink
    elif source.join is not None and source.splices:
        sends = [
            (
                next(
                    w
                    for w in producer.workers
                    if any(
                        isinstance(h, ObjectFifoHandle) and h.object_fifo is fifo
                        for h in w.fifos
                    )
                ),
                fifo.cons(fifo.depth),
            )
            for fifos in source.core_fifos
            for fifo in fifos
        ]
    else:
        sends = None
    receives = (
        None
        if receiving is None
        else [
            (stage, fifo.prod())
            for (_, stage), fifo in zip(
                receiving.cores, receiving.arriving[edge.input], strict=True
            )
        ]
    )
    if sends is None or receives is None or len(sends) != len(receives):
        raise NotImplementedError(
            f"{edge}: a cascade between a step's lanes and another's cores, or "
            f"between cores that do not pair one to one, is not built yet"
        )
    pairs = []
    for (sender, reading), (stage, writing) in zip(sends, receives):
        if reading.obj_type != writing.obj_type:
            raise NotImplementedError(
                f"{edge}: a cascade from a core's {reading.obj_type} into a core's "
                f"{writing.obj_type} is not built yet"
            )
        (fed,) = [b for b in stage.op.inputs if b.name == edge.input]
        objects = -(-fed.moved_per_lane(fed.op.dev)[0] // math.prod(fed.obj_shape))
        pair = (
            cascade_relay(reading, objects, True),
            cascade_relay(writing, objects, False),
        )
        after.setdefault(id(sender), []).append(pair[0])
        before.setdefault(id(stage.workers[0]), []).append(pair[1])
        pairs.append(pair)
    return pairs


def share(
    group: Sequence[int],
    edges: Sequence[Edge],
    arrays: Mapping[int, BuiltArray],
    before: Mapping[int, Sequence[Worker]] | None = None,
    after: Mapping[int, Sequence[Worker]] | None = None,
    phase: Mapping[int, int] | None = None,
) -> dict[int, Worker]:
    """Make ``group``'s members' cores one a lane (``Worker.join``): each lane's core runs the members' bodies in turn, in the group's (firing) order.

    Members of one ``phase`` on a core read their words behind the first's
    barrier (``Rtp.behind``): one lock a core a phase, which the phase's
    sequence opens once it has written all their words
    (``MergedRuntime.fuse``). A member whose sequence writes its own
    (``own_preamble``) keeps its barrier.

    ``edges`` pair a producer's core with its consumer's, lane by lane: the
    one writing a lane's fifo with the one reading it, or for an edge
    restaged on the cores, the one reading the input's lane of that index;
    a restage's lanes past the other step's run alone. The first member's
    array takes the cores; the others' take none.

    Args:
        group: The members, in firing order.
        edges: The edges among them.
        arrays: Each member's array, by step.
        before: Workers each core runs just before its own body, by the
            core's ``id``: a cascade's receiving relays.
        after: Workers each core runs just after its own body, by the
            core's ``id``: a cascade's sending relays.
        phase: Each member's phase, where its fused sequence writes the
            words of a phase's members before it opens any barrier; else
            each keeps its own barrier.

    Returns:
        Each worker joined, by its ``id``, mapped to the core it joined.

    Raises:
        NotImplementedError: The members' cores do not pair one to one
            through ``edges``, or ``Worker.join`` refuses them (traced,
            pinned or looping otherwise than a partner): joining those is not
            built yet.
    """
    before, after = before or {}, after or {}
    joined: dict[int, set[int]] = {
        id(w): {id(w)} for j in group for w in arrays[j].workers
    }
    restaged = False
    # Each producer lane's readers of the lane itself, by the fifo's id.
    readers: dict[int, list[tuple[Edge, int, Worker]]] = {}
    for e in edges:
        (made,) = [b for b in arrays[e.producer].op.buffers if b.name == e.output]
        (taken,) = [b for b in arrays[e.consumer].op.buffers if b.name == e.input]
        # Restaged on the cores (``Staging``), a sink lane is on the core of
        # the source lane its first piece leads.
        restaged |= taken.staged is not None
        pairs = (
            list(zip(made.lane_fifos, made.lane_fifos))
            if taken.restage is None
            else [
                (taken.restage.source_fifos[k], taken.staged[j])
                for k, j in taken.restage.pairs
            ]
        )
        for lane, (fifo, read) in enumerate(pairs):
            # A reader sharing its core's channel takes the lane through a
            # memtile forwarding it out of order (``Operand.arrive_out_of_order``).
            reaching = [
                {fifo},
                {read}
                | {
                    d.object_fifo
                    for link in read.links
                    if any(s.object_fifo is read for s in link.srcs)
                    for d in link.dsts
                },
            ]
            ends = [
                [
                    w
                    for w in arrays[j].workers
                    if any(h.object_fifo in fs for h in w.fifos)
                ]
                for j, fs in zip((e.producer, e.consumer), reaching)
            ]
            if len(ends[0]) != 1 or not ends[1]:
                raise NotImplementedError(
                    f"one core for steps {tuple(group)} is not built yet: lane "
                    f"{lane} of {e.output} is not one core's into one core's"
                )
            # A lane several cores read: the first shares its producer's core,
            # the rest read it apart.
            restaged |= len(ends[1]) > 1
            merged = joined[id(ends[0][0])] | joined[id(ends[1][0])]
            for w in merged:
                joined[w] = merged
            if read is fifo:
                readers.setdefault(id(fifo), []).extend((e, lane, w) for w in ends[1])
    for reading in readers.values():
        for (e, lane, w), (f, _, v) in itertools.combinations(reading, 2):
            if e.consumer == f.consumer or id(v) not in joined[id(w)]:
                continue
            # Read twice on its writer's core, the fifo is a pool there
            # (``ObjectFifo``), which no other core reaches.
            apart = [g for g, _, u in reading if id(u) not in joined[id(w)]]
            if apart:
                raise NotImplementedError(
                    f"one core for steps {tuple(group)} is not built yet: steps "
                    f"{e.consumer} and {f.consumer} read lane {lane} of step "
                    f"{e.producer}'s {e.output} on one core, and step "
                    f"{apart[0].consumer} on another"
                )
    workers = {id(w): (j, w) for j in group for w in arrays[j].workers}
    if not restaged and len(workers) != len(group) * len(arrays[group[0]].workers):
        raise NotImplementedError(
            f"one core for steps {tuple(group)} is not built yet: they place "
            f"{[len(arrays[j].workers) for j in group]} cores, not one a lane each"
        )
    cores: list[Worker] = []
    into: dict[int, Worker] = {}
    for _, lead in workers.values():
        if id(lead) in into:
            continue
        ordered = sorted(
            (workers[w] for w in joined[id(lead)]), key=lambda jw: group.index(jw[0])
        )
        steps = [j for j, _ in ordered]
        # A restage's lanes past the other step's run alone.
        if steps != list(group) and not (restaged and len(set(steps)) == len(steps)):
            raise NotImplementedError(
                f"one core for steps {tuple(group)} is not built yet: their cores "
                f"do not pair one a lane ({steps} on one)"
            )
        bodies = [
            r
            for _, w in ordered
            for r in (*before.get(id(w), ()), w, *after.get(id(w), ()))
        ]
        if len(bodies) == 1:
            cores.append(lead)
            into[id(lead)] = lead
            continue
        gates: set[int] = set()
        for j, w in ordered if phase is not None else ():
            gated = [
                a
                for a in w.fn_args
                if isinstance(a, Rtp)
                and a.barrier is not None
                and not arrays[j].op.own_preamble
            ]
            if gated and phase[j] not in gates:
                gates.add(phase[j])
                gated = gated[1:]
            behind = {id(a): a.behind() for a in gated}
            w.fn_args = [behind.get(id(a), a) for a in w.fn_args]
            rtps = arrays[j].built.rtps
            rtps[:] = [behind.get(id(r), r) for r in rtps]
        try:
            core = Worker.join(bodies)
        except ValueError as e:  # joining what mlir-aie does not join
            raise NotImplementedError(
                f"one core for steps {tuple(group)} is not built yet: {e}"
            ) from e
        cores.append(core)
        into |= {id(w): core for w in bodies}
    arrays[group[0]].workers = cores
    for j in group[1:]:
        arrays[j].workers = []
    return into


def call_ends(
    array: BuiltArray,
    on_cores: Mapping[int, int],
    beside: Collection[int],
    dev: Device,
    fed: Collection[str] = (),
) -> Iterator[tuple[Operand, ObjectFifo, str, int]]:
    """Yield each of ``array``'s lane fifo ends a core's DMA channel may share a call deep: its operand, fifo, side and bytes a call.

    An input its step reads off the host (each lane read on one core, or
    broadcast to its ``readers``), another core or a memtile, or an output
    its core releases, each lane's call count known (not
    ``Operator.repeated``) and its lanes built plain (not
    ``Operand.formed``): each pool may hold a call, so none waits on another
    sharing its channel. A reader beside its writer, on its core, stays on
    its edge's own fifo: where the fifo moves by DMA (its output kept) it
    takes a channel, never shared. ``short_channels`` shares a core's
    channel among them, and fit (``search._bds_past``,
    ``search._restaged_on_cores``) counts them alike.

    Args:
        array: A step's array.
        on_cores: Each fifo's ends on cores, by id.
        beside: The fifos, by id, ``array``'s step reads on their writer's
            core: in a step built alone, the lanes of an input an edge feeds
            from a step on its core.
        dev: The device whose descriptors take its lanes' transfers.
        fed: The inputs, by name, an edge feeds from a step on other cores,
            through a memtile or core to core, where ``array``'s step is
            built alone: each its own lanes, as the fused build feeds them,
            whatever cores read them.
    """
    for b in array.op.buffers:
        if b.drains:
            fifos = (
                []
                if b.join is not None or b.drain_join > 1 or b.delivers is not None
                else b.lane_fifos
            )
        elif b.restage is not None and b.restage.held:
            fifos = []
        elif b.staged is not None:
            fifos = b.staged
        elif isinstance(b.fed_from, Operand):
            fifos = b.fed_from.lane_fifos
        elif b.name in fed and b.fed_from is None:
            # Built alone, an input the fused build feeds: its lanes stand for
            # its feed's, built plain there however its own were formed.
            fifos = b.lane_fifos
        elif b.fills and b.fed_from is None:
            fifos = [f for f in b.lane_fifos if on_cores[id(f)] in (1, b.readers or 1)]
        else:
            fifos = []
        if not b.drains:
            fifos = [f for f in fifos if id(f) not in beside]
        # A walk run a per-call count of times sizes no pool a call deep.
        formed = b.formed and b.name not in fed
        if not fifos or b.cascade is not None or formed or array.op.repeated(b):
            continue
        try:
            moved = b.moved_per_lane(dev)
        except ValueError:  # a count only the sequence knows sizes no pool
            continue
        per_object = math.prod(b.obj_shape)
        for lane, fifo in enumerate(fifos):
            objects = -(-moved.get(lane, 0) // per_object)
            yield (
                b,
                fifo,
                "prod" if b.drains else "cons",
                objects * per_object * bfp.itemsize(b.dtype),
            )


def short_channels(
    arrays: Mapping[int, BuiltArray], cores_of: Mapping[int, Sequence[Worker]]
) -> dict[int, set[str]]:
    """Return, by step, the operands whose ends share a channel on a core their circuits run short of DMA channels.

    Every core is counted, one step's alone included: a restage held in L1
    adds the links on its source lanes' cores. A core's fifo end takes a
    channel of its own where another end of its fifo is the host or a link
    on another tile, a reader beside its writer included. One meeting
    another core takes none: the two may share a neighbour's memory, as
    the placer counts it. Ends a link on the core's own tile reaches are
    counted at the link's far side, and those pinned there to one channel
    out of order (a held join's pieces, ``Staging.shared``) take that one;
    a fifo between the core and such a link, not kept in the link's pool,
    takes a channel each way. On a core past a core tile's input or output
    channels, its steps' ends a call deep (``call_ends``) and the pieces a
    restage held in L1 sends off it from a lane written in place share one
    channel, the pieces first (their pools hold a call already), then the
    fewest bytes a call, as many as bring the core within its channels
    (``Operand.shared_depths``, ``Operand.shared_pieces``). A core those
    cannot bring within them is left to the placer to refuse.

    Args:
        arrays: Each step's array.
        cores_of: Each step's cores, joined (``share``).

    Returns:
        Each step's operands to share, by name; empty where no core runs short.
    """
    dev = next(iter(arrays.values())).op.dev
    assert dev is not None, "arrays are built with a device bound"
    model = get_target_model(dev.resolve())
    row = next(r for r in range(model.rows()) if model.is_core_tile(0, r))
    most = {
        "cons": model.get_num_dest_switchbox_connections(0, row, WireBundle.DMA),
        "prod": model.get_num_source_switchbox_connections(0, row, WireBundle.DMA),
    }
    joined = {
        id(core): (
            core,
            [j for j, cores in cores_of.items() if any(core is w for w in cores)],
        )
        for cores in cores_of.values()
        for core in cores
    }
    on_cores = Counter(
        id(h.object_fifo)
        for core, _ in joined.values()
        for h in core.fifos
        if isinstance(h, ObjectFifoHandle)
    )
    # The fifos each step reads beside their writer, on its writer's core.
    beside: dict[int, set[int]] = {}
    for core, steps in joined.values():
        for h in core.fifos:
            if not (
                isinstance(h, ObjectFifoHandle)
                and h.handle_type == "cons"
                and isinstance(writer := h.object_fifo.prod().endpoint, Worker)
                and writer.tile is core.tile
            ):
                continue
            for j in steps:
                if any(
                    isinstance(b.fed_from, Operand)
                    and any(h.object_fifo is f for f in b.fed_from.lane_fifos)
                    for b in arrays[j].op.buffers
                ):
                    beside.setdefault(j, set()).add(id(h.object_fifo))
    # Each lane fifo's core end that may share, by fifo and side: its step,
    # operand and bytes a call.
    hosted: dict[tuple[int, str], list[tuple[int, str, int]]] = {}
    for j, array in arrays.items():
        for b, fifo, side, size in call_ends(
            array, on_cores, beside.get(j, ()), array.op.dev
        ):
            hosted.setdefault((id(fifo), side), []).append((j, b.name, size))
    # Each piece a restage held in L1 sends off its source lane's core: the
    # step and input whose restage it is. Its pool holds a call already.
    pieced: dict[int, tuple[int, str, int]] = {}
    for j, array in arrays.items():
        for b in array.op.buffers:
            if b.restage is None or not b.restage.held:
                continue
            for kind, lane, pieces, made in b.restage.links:
                if kind != "distribute":
                    continue
                # Pushed by the core filling the lane in place, the pool's only
                # filler.
                if b.restage.source.lane_fifos[lane].delegate_tile is None:
                    continue
                for piece, fifo in zip(pieces, made):
                    if (lane, piece[1]) not in b.restage.pairs:
                        pieced[id(fifo)] = (j, b.name, 0)
    shared: dict[int, set[str]] = {}
    for core, steps in joined.values():
        tile = core.tile
        ends: dict[str, list[tuple[int, str, int] | None]] = {
            "cons": [],
            "prod": [],
        }
        pinned = {"cons": False, "prod": False}
        for h in core.fifos:
            if not isinstance(h, ObjectFifoHandle):
                continue
            side = h.handle_type
            writer = h.object_fifo.prod().endpoint if side == "cons" else None
            mine = next(
                (
                    end
                    for end in hosted.get((id(h.object_fifo), side), ())
                    if end[0] in steps
                ),
                None,
            )
            # A fifo moving by DMA reaches its ends on this core by DMA too, a
            # reader beside its writer included.
            try:
                others = h.all_of_endpoints()
            except ValueError:  # the host's end, bound with the sequence
                ends[side].append(mine)
                continue
            others.remove(core)
            # A fifo between the core and a link on its tile meets the link in
            # its pool only where it is kept there; else each end moves it.
            apart = h.object_fifo.delegate_tile is not tile and any(
                isinstance(e, ObjectFifoLink) and e.tile is tile for e in others
            )
            # Short of channels, a core's input from another core is not
            # taken to meet it in a neighbour's memory; a link's pool kept on
            # another core tile, beside it (``Staging.beside``) or homed on the
            # other core (``Staging.wire``), is met there in place.
            if (
                apart
                or any(
                    not isinstance(e, (Worker, ObjectFifoLink))
                    or (
                        isinstance(e, ObjectFifoLink)
                        and e.tile is not tile
                        and not (
                            h.object_fifo.delegate_tile is e.tile
                            and e.tile.tile_type == AIETileType.CoreTile
                        )
                    )
                    for e in others
                )
                or (isinstance(writer, Worker) and writer.tile is not tile)
            ):
                ends[side].append(mine)
            if apart:
                ends["prod" if side == "cons" else "cons"].append(None)
            for link in others:
                if not isinstance(link, ObjectFifoLink) or link.tile is not tile:
                    continue
                for far in link.srcs if side == "cons" else link.dsts:
                    try:
                        beyond = [e for e in far.all_of_endpoints() if e is not link]
                    except ValueError:
                        beyond = [None]
                    if all(isinstance(e, Worker) and e.tile is tile for e in beyond):
                        continue
                    if far.port is not None:
                        pinned[side] = True
                    else:
                        # A piece shares only the channel it leaves by.
                        ends[side].append(
                            pieced.get(id(far.object_fifo)) if side == "prod" else None
                        )
        for side, listed in ends.items():
            count = len(listed) + pinned[side]
            if count <= most[side]:
                continue
            need = count - most[side] + (not pinned[side])
            cheapest = sorted(
                (end for end in listed if end is not None), key=lambda end: end[2]
            )
            if len(cheapest) < need:
                continue
            for j, name, _ in cheapest[:need]:
                shared.setdefault(j, set()).add(name)
    return shared


def cascade_relay(end: ObjectFifoHandle, objects: int, send: bool) -> Worker:
    """Return a worker carrying ``objects`` of ``end``'s fifo a call over the cascade.

    Reading each object and putting it on the cascade (``send``), or getting
    it off the cascade and writing it, in whole cascade words.

    Raises:
        NotImplementedError: An object is not a whole number of cascade words.
    """
    shape, dtype = list(end.shape), end.dtype
    elements = math.prod(shape)
    width = CASCADE_BYTES // bfp.itemsize(dtype)
    if elements * bfp.itemsize(dtype) % CASCADE_BYTES:
        raise NotImplementedError(
            f"a cascade carrying objects of {elements} {np.dtype(dtype).name} "
            f"elements, not whole {CASCADE_BYTES}-byte cascade words, is not built "
            f"yet"
        )

    def relay(fifo):
        element = np_dtype_to_mlir_type(dtype)
        word = ir.VectorType.get([width], element)
        for _ in range_(objects):
            obj = fifo.acquire(1)
            if len(shape) > 1:
                obj = memref.collapse_shape(
                    ir.MemRefType.get([elements], element),
                    obj,
                    [list(range(len(shape)))],
                )
            for i in range_(0, elements, width):
                if send:
                    aie_d.put_cascade(vector.load(word, obj, [i]))
                else:
                    vector.store(aie_d.get_cascade(word), obj, [i])
            fifo.release(1)

    return Worker(relay, [end])


def phases(fusion: Fusion, ops: Mapping[int, Operator]) -> dict[int, int]:
    """Return each member's phase, the sequence of a phased fusion that runs it, given each member's resolved operator (``ops``, by step).

    Read from the fusion and its operators alone, so a build knows its phases
    without generating its module. A phase must finish without the next phase's
    transfers, as a dispatch does: its
    sequence awaits its fills, and the next takes the shim's channels after it. So a
    member's producer finishes into the member's fifo only where that fifo holds
    the producer's whole call: an input whose lanes each move one object a call
    (GEMV's fed ``B``, the whole vector), which starts a phase, or a lane's later
    reader, whose end holds the lane's call (``Operand.reader``), which may run a
    phase or more after its producer. Any other edge, a lane's first reader taking
    several objects, keeps producer and consumer in one phase: where the consumer
    runs later for another input, its producer runs later with it. A member that
    reads what another writes to host memory (``Fusion.waits``) runs a phase or
    more after it. An inflow's reader runs in its source's phase, whose fill it
    takes (``Fusion.inflows``).

    Chosen phases (``Fusion.phases``) take the place of these demands' least
    phases where they meet them: a whole object's reader then runs in its
    producer's phase or any later one, as in a fusion of one phase, and a
    lane's first reader of several objects may too, its end, or its restage's
    memtile pools, then holding the producer's call (``fused_configuration``).

    Raises:
        Unschedulable: The edges' demands contradict (an edge that must start a
            phase and a chain that must not, between the same members).
        NotImplementedError: Chosen phases a demand does not meet: a reader
            before its producer, a reader of host memory in its writer's
            phase, or an inflow's reader outside its source's.
    """
    # The order BuiltArray binds readers in: by consumer in step order, then edge.
    incoming: dict[int, list[Edge]] = {}
    for e in fusion.edges:
        incoming.setdefault(e.consumer, []).append(e)
    cascades = [e for e in fusion.edges if e.kind is EdgeKind.CASCADE]
    for e in cascades:
        if any(
            (d.producer, d.output) == (e.producer, e.output) and d != e
            for d in fusion.edges
        ):
            raise NotImplementedError(
                f"{e}: an output on the cascade that also feeds another step "
                f"on-chip is not built yet"
            )
    # A step dissolved into its neighbour's DMA runs in its neighbour's phase,
    # what host memory orders it by its neighbour's; a bypassed edge is no
    # hand-off on chip.
    members = [ops[j] for j in fusion.steps]
    through = fusion.read_through(members)
    alias = {
        j: e.producer if j == e.consumer else e.consumer
        for e, j in fusion.dissolved(members).items()
    }
    waits = [(alias.get(p, p), alias.get(c, c)) for p, c in fusion.waits]
    seen: set[tuple[int, str]] = set()
    starts, holds, joins = [], [], []
    for j in fusion.steps:
        for e in incoming.get(j, ()):
            if e in through:
                continue
            (sink,) = [b for b in ops[j].buffers if b.name == e.input]
            per_object = math.prod(sink.obj_shape)
            whole = all(
                n <= per_object for n in sink.moved_per_lane(sink.op.dev).values()
            )
            later = (e.producer, e.output) in seen
            seen.add((e.producer, e.output))
            (starts if whole else holds if later else joins).append(e)
    if fusion.phases is not None:
        phase = dict(zip(fusion.steps, fusion.phases, strict=True))
        phase |= {j: phase[k] for j, k in alias.items()}
        unmet = (
            [
                f"{e} runs its consumer in phase {phase[e.consumer]}, before its "
                f"producer's {phase[e.producer]}"
                for e in [*starts, *holds, *joins]
                if phase[e.consumer] < phase[e.producer]
            ]
            + [
                f"step {c} reads in host memory what step {p} writes, in its phase "
                f"{phase[p]}"
                for p, c in waits
                if phase[c] <= phase[p]
            ]
            + [
                f"step {reader} reads step {source}'s fill of {input} in phase "
                f"{phase[reader]}, not its {phase[source]}: a phase awaits its "
                f"own fills"
                for source, input, reader, _, _ in fusion.inflows
                if phase[source] != phase[reader]
            ]
        )
        if unmet:
            raise NotImplementedError(
                f"fusion {fusion.steps} at its chosen phases is not built yet: "
                f"{unmet[0]}"
            )
        starts, holds, joins = [], [], []
    else:
        phase = dict.fromkeys(fusion.steps, 0)
    while True:
        before = dict(phase)
        for producer, consumer in [(e.producer, e.consumer) for e in starts] + waits:
            phase[consumer] = max(phase[consumer], phase[producer] + 1)
        for e in holds:
            phase[e.consumer] = max(phase[e.consumer], phase[e.producer])
        for p, c in [(e.producer, e.consumer) for e in joins] + [
            (source, reader) for source, _, reader, _, _ in fusion.inflows
        ]:
            phase[p] = phase[c] = max(phase[p], phase[c])
        phase |= {j: phase[k] for j, k in alias.items()}
        if phase == before:
            break
        # Consistent demands need no more phases than members; past that, they cycle.
        if max(phase.values()) > len(fusion.steps):
            raise Unschedulable(
                f"fusion {fusion.steps}: an edge that starts a phase and a chain "
                f"that keeps one join the same members, so it runs in no phases"
            )
    order = [phase[j] for j in fusion.steps]
    # A phase with no host transfer (each buffer ``Fusion.on_chip``) holds no shim
    # channel: it runs in the latest hosted phase before it, else the first.
    on_chip = fusion.on_chip(members)
    hosted = sorted(
        {
            phase[j]
            for j in fusion.steps
            if any((j, b.name) not in on_chip for b in ops[j].buffers)
        }
    ) or [min(order)]
    merged = {
        p: hosted.index(max((q for q in hosted if q <= p), default=hosted[0]))
        for p in set(order)
    }
    return {j: merged[phase[j]] for j in fusion.steps}


def hoistable(
    fusion: Fusion, ops: Mapping[int, Operator]
) -> tuple[tuple[int, str], ...]:
    """Return each ``(step, input)`` of ``fusion`` whose host fill may run in the phase before its member's (``Fusion.hoisted``), given each member's resolved operator.

    A member past the first phase (``phases``) on cores of its own, whose
    words its own phase writes (not ``own_preamble``), with no input riding
    another's lanes, and reading no host memory a member writes (no
    ``Fusion.waits`` of its): each
    input it streams from the host, read by no on-chip edge or inflow and
    kept on no memtile across configurations. Its lanes then pool a call
    deep in memtiles, so the fill completes in the earlier phase without
    the member reading, and touches no buffer that phase writes.
    """
    phase = phases(fusion, ops)
    first = min(phase.values())
    on_chip = {(e.consumer, e.input) for e in fusion.edges} | {
        (reader, name) for _, _, reader, name, _ in fusion.inflows
    }
    waiting = {consumer for _, consumer in fusion.waits}
    found: list[tuple[int, str]] = []
    for j in fusion.steps:
        op = ops[j]
        if (
            phase[j] == first
            or j in waiting
            or any(j in group for group in fusion.workers)
            or op.own_preamble
            or any(b.fills and not b.streamed for b in op.buffers)
        ):
            continue
        found += [
            (j, b.name)
            for b in op.buffers
            if b.fills
            and (j, b.name) not in on_chip
            and b.resident is None
            and not b.on_chip
        ]
    return tuple(found)


def packed_arrays(
    designs: Mapping[str, OperatorDesign],
    words: Mapping[str, str] | None = None,
    packets: bool = False,
) -> dict[str, BuiltArray]:
    """Return each of ``designs``' arrays as a pack of them builds it: where ``packets``, each one's host fills ride packet flows, sharing a shim's channel as a fusion's do (``Fusion.packets``)."""
    return {
        name: BuiltArray(
            design,
            words,
            packeted=(
                [b.name for b in design.op.buffers if b.fills] if packets else ()
            ),
        )
        for name, design in designs.items()
    }


def fits(
    designs: Mapping[str, OperatorDesign],
    words: Mapping[str, str] | None = None,
    fusion: Fusion | None = None,
    placer: str = SEQUENTIAL,
    streams: bool = False,
    packets: bool = False,
) -> str | None:
    """Return ``None`` if ``designs``, by device name, place, allocate and route under ``placer``, else the diagnostic.

    ``words`` maps a design symbol to the scratchpad word it shares. Given ``fusion``,
    its members are ``designs`` keyed by their step index (``str``), built fused
    (``fused_configuration``); any other key of ``designs`` packs beside it, its own
    sequence in the same configuration. Where ``streams``, the control
    overlay is placed and routed beside them (``places``). Packed with no
    fusion, each design's host fills ride packet flows where ``packets``
    (``packed_arrays``). An exported design (another tool's) is a device of
    its own, which packs with no other.
    """
    exported = [n for n, d in designs.items() if d.op.exported_design() is not None]
    if exported and len(designs) > 1:
        return (
            f"{exported[0]} is exported by another tool, a device of its own, so "
            f"it packs with none of {list(designs)}"
        )
    try:
        unvalued(designs)
        if exported:
            (design,) = designs.values()
            module = ir.Module.parse(
                str(design.build()),
                ir.Context(),
            )
        else:
            if fusion is None:
                arrays = packed_arrays(designs, words, packets)
                configured = configuration(next(iter(arrays)), arrays)
            else:
                keys = {str(j) for j in fusion.steps}
                independent = {
                    n: BuiltArray(d, words) for n, d in designs.items() if n not in keys
                }
                configured, fused = fused_configuration(
                    "fused",
                    fusion,
                    [designs[str(j)] for j in fusion.steps],
                    words,
                    independent=independent or None,
                )
            module = Program.compose(
                [configured], entry=configured.runtimes[0]
            ).resolve_program()
            if fusion is not None:
                stamp_chains(module, dict(zip(fusion.steps, fused, strict=True)))
    except (
        ValueError,
        RuntimeError,
        ir.MLIRError,
    ) as e:
        return str(e)
    return unreplenished(module) or places(module, placer, streams)


class Composition:
    """An operator sequence's designs in one module, each device named for its design.

    So aiecc's device cache hits in any graph; ``seq`` is laid out, on a
    ``FullELF``.
    """

    def __init__(self, seq):
        full_elf = seq.packaging
        designs, design_of = seq.unique_designs()
        # unique_designs() made one design per identity, so one name is a collision.
        own = [OperatorDesign(op) for op in designs]
        named: dict[str, OperatorDesign] = {}
        for design in own:
            existing = named.setdefault(design.name, design)
            if existing is not design:
                raise ValueError(
                    f"{existing.op.name} and {design.op.name} are different designs "
                    f"whose device names collide, {design.name}; a tunable given "
                    f"to either one (a tile size, a column count) separates them"
                )
        # A fusion is one step of the composition, at its first member's place.
        self.fusions: dict[str, tuple[tuple[OperatorDesign, ...], Fusion]] = {}
        steps = []
        place: dict[int, int] = {}
        for i, fusion in Fusion.dispatches(seq.fusions, len(seq.steps)):
            place[i] = len(steps)
            if fusion is None:
                s = seq.steps[i]
                steps.append((own[design_of[id(s.op)]].name, s.buffers))
                continue
            member_designs = tuple(
                own[design_of[id(seq.steps[j].op)]] for j in fusion.steps
            )
            symbol = fusion.name([d.name for d in member_designs])
            self.fusions[symbol] = (member_designs, fusion)
            steps.append((symbol, fusion.host_refs(seq.steps)))
        self.steps = steps
        used = {name for name, _ in steps}
        self.designs = {name: design for name, design in named.items() if name in used}
        # A full ELF configures the array at every call where it loads more
        # than one configuration: one is configured by the first dispatch
        # alone, as the firmware skips an unexpanded load of the PDI it has
        # loaded, unless the build is traced or asks to reconfigure. Its loads
        # expand into writes, or stream as control packets (CONTROL_PACKETS).
        # Only ``text`` knows which designs share a configuration, so
        # ``expands`` holds wherever more than one design runs; ``text`` narrows it.
        self.reconfigure = seq.traced or full_elf.reconfigure
        reconfigures = len(self.designs) + len(self.fusions) > 1 or self.reconfigure
        self.streams = reconfigures and full_elf.switch is Switch.CONTROL_PACKETS
        self.expands = reconfigures and full_elf.switch not in (
            Switch.RELOAD,
            Switch.CONTROL_PACKETS,
        )
        # aiecc tears a configuration down only where its loads expand or stream.
        self.teardown = full_elf.teardown and (self.expands or self.streams)
        self.layout = seq.layout
        self.buffer_sizes = seq.buffer_sizes
        inside = set(range(len(seq.steps))) - set(place)
        if inside & set(full_elf.commands):
            raise ValueError(
                f"a command starts at steps {sorted(inside & set(full_elf.commands))}, "
                f"within a fusion's members, which are one call"
            )
        self.commands = tuple(place[i] for i in full_elf.commands)
        self.shared_words = full_elf.shared_words
        self.packing = self.placed(full_elf.packing)

    def placed(self, packing: Packing) -> Packing:
        """Return ``packing``'s groups that place and route as one device.

        A group the default placer cannot route is placed by the annealing one where
        that routes it (``Packing.annealed``), as is a fusion in no group (a
        cascade chain the default placer, which never moves a placed peer,
        cannot lay out); one neither routes (an operator's
        mapping changed since the profile was tuned) runs unpacked, with a warning. A
        group naming a fusion's own symbol builds it fused, its other members beside
        it (``fits``'s ``fusion``); one naming more than one fusion is not yet
        combined, so it runs unpacked too.
        """
        groups, annealed = [], set()
        for group in packing.groups:
            kept = [n for n in group if n in self.designs or n in self.fusions]
            plain = {n: self.designs[n] for n in kept if n in self.designs}
            windows = [n for n in kept if n in self.fusions]
            if len(windows) > 1:
                logger.warning(
                    "packing %s names more than one fusion, which packing does "
                    "not yet combine, so it is not packed",
                    ", ".join(kept),
                )
                continue
            if len(kept) < 2:
                continue
            if windows:
                (window,) = windows
                member_designs, fusion = self.fusions[window]
                designs = plain | dict(
                    zip((str(j) for j in fusion.steps), member_designs)
                )
                key = (*(d.identity for d in plain.values()), window, self.streams)
            else:
                fusion = None
                designs = plain
                key = (*(d.identity for d in plain.values()), self.streams)
            if key in _placed:
                placer, refused = _placed[key]
            elif fusion is not None:
                placer, _, refused = placer_and_transport(
                    fusion,
                    member_designs,
                    self.shared_words,
                    beside=plain,
                    streams=self.streams,
                )
            else:
                dev = next(iter(designs.values())).op.dev
                assert dev is not None, "a packing is placed with a device bound"
                # Placed as fit places a plain pack (``fusions.group_fit_verdict``):
                # plain, then with its host fills over packet flows.
                chosen = placement(
                    [(False, 1, 1), (True, 1, 1)],
                    lambda placer, packets, *_: fits(
                        designs,
                        self.shared_words,
                        placer=placer,
                        streams=self.streams,
                        packets=packets,
                    ),
                    dev,
                )
                placer, refused = (
                    (SEQUENTIAL, chosen)
                    if isinstance(chosen, str)
                    else (chosen[0], None)
                )
            if refused is None or not any(mark in refused for mark in TRANSIENT):
                _placed[key] = (placer, refused)
            if refused is not None and packing.required:
                raise CoResidenceError(
                    f"packing {', '.join(kept)} does not place: {refused}"
                )
            if refused is not None:
                logger.warning(
                    "packing %s does not place, so it is not packed: %s",
                    ", ".join(kept),
                    refused,
                )
                continue
            groups.append(tuple(kept))
            if placer == ANNEALED:
                annealed.update(kept)
        packed = {n for group in groups for n in group}
        for window, (member_designs, fusion) in self.fusions.items():
            if window in packed:
                continue
            # A fusion's symbol does not spell its edges' kinds or transport.
            key = (
                window,
                tuple(e.kind for e in fusion.edges),
                fusion.packets,
                self.streams,
            )
            if key in _placed:
                placer, _ = _placed[key]
            else:
                placer, _, refused = placer_and_transport(
                    fusion, member_designs, self.shared_words, streams=self.streams
                )
                if refused is None or not any(mark in refused for mark in TRANSIENT):
                    _placed[key] = (placer, refused)
            if placer == ANNEALED:
                annealed.add(window)
        return Packing(tuple(groups), tuple(sorted(annealed)))

    @property
    def identity(self) -> str:
        """Return what ``text()`` is a function of.

        So a cache hit costs a hash rather than a composition.
        """
        h = hashlib.sha256()
        for name, design in self.designs.items():
            h.update(f"{name}={design.compilable().recipe_hash};".encode())
        for symbol, (designs, _) in self.fusions.items():
            recipe = "+".join(d.compilable().recipe_hash for d in designs)
            h.update(f"{symbol}={recipe};".encode())
        state = (
            self.steps,
            self.layout,
            self.buffer_sizes,
            sorted(self.shared_words.items()),
            self.packing,
            # Absent when unsplit, so every one-command image keeps its key.
            *([self.commands] if self.commands else []),
            *([self.packing.annealed] if self.packing.annealed else []),
            *(["expands"] if self.expands else []),
            *(["streams"] if self.streams else []),
            *(["teardown"] if self.teardown else []),
            *([] if self.streams else ["reset_after_command"]),
        )
        h.update(repr(state).encode())
        return h.hexdigest()[:24]

    def text(self) -> str:
        """Return the composed module: a device configuration per array, pack or fusion, and ``main``.

        ``main``'s runtime sequence configures each in turn and runs its
        steps. Fusions alike, wired alike over members building one array
        each, take one configuration, each running its own sequences.
        """
        words = self.shared_words
        arrays: dict[str, BuiltArray] = {}
        exported: dict[str, str] = {}
        for name, design in self.designs.items():
            if design.op.exported_design() is None:
                arrays[name] = BuiltArray(design, words)
                continue
            # The composition configures each device; a child that also loads its
            # own links fine and hangs at dispatch (ERT_CMD_STATE_TIMEOUT).
            with compile_context(_iron_full_elf=False):
                exported[name] = str(design.build())
        of = identities(arrays)
        split: dict[Hashable, dict[Hashable, str]] = {}
        for name, array in arrays.items():
            split.setdefault(array.op.array_key(), {}).setdefault(of[name], name)
        for shared in split.values():
            if len(shared) > 1:
                logger.info(
                    "%s have one array_key, but their cores read other scratchpad "
                    "words, so they do not share an array",
                    list(shared.values()),
                )

        # Fusions wired alike over arrays alike (a batch's calls of one region)
        # share one device, each running its own sequences over it.
        alike: dict[Hashable, list[str]] = {}
        for symbol, (members, fusion) in self.fusions.items():
            if not fusion.workers and self.packing.group_of(symbol) == (symbol,):
                # What its symbol does not spell: transport, kinds, slices,
                # drains and the least depths its fifos are built at.
                wired = (
                    fusion.name([repr(d.op.array_key()) for d in members]),
                    fusion.packets,
                    tuple(e.kind for e in fusion.edges),
                    tuple((fusion.steps.index(c), n, at) for c, n, at in fusion.slices),
                    fusion.drains,
                    fusion.least,
                )
                alike.setdefault(wired, []).append(symbol)
        hosted = {
            symbol: (
                wired,
                tuple(BuiltArray(d, words).reads for d in self.fusions[symbol][0]),
            )
            for wired, symbols in alike.items()
            if len(symbols) > 1
            for symbol in symbols
        }
        packing = self.packing.sharing(
            {n: of[n] if n in arrays else n for n in self.designs}
            | {n: hosted.get(n, n) for n in self.fusions}
        )
        sample = next(iter(self.designs.values()), None)
        if sample is None:
            sample = next(iter(self.fusions.values()))[0][0]
        # One design alone takes its own part of the device; several, and every
        # configuration they load, the device they are bound to: a full ELF's
        # configurations are of its main device's type.
        device = (
            sample.op.array_device()
            if len(self.designs) == 1 and not self.fusions
            else sample.op.dev
        )
        configurations: dict[str, DeviceConfiguration] = {}
        runtimes: dict[str, Runtime] = {}
        types: dict[str, list] = {}
        # A phased fusion's sequences, each taking all of the fusion's buffers, run
        # in turn where the fusion's step runs.
        phased: dict[str, list[Runtime]] = {}
        packed: set[str] = set()
        for symbol, members in packing.devices(self.designs).items():
            windows = [m for m in members if m in self.fusions]
            outside = [m for m in members if m in exported]
            if outside and len(members) > 1:
                raise CoResidenceError(
                    f"{outside[0]} is exported by another tool, a device of its "
                    f"own, so it packs with none of {list(members)}"
                )
            if outside:
                (name,) = outside
                configured, types[name] = self._exported(symbol, name, exported[name])
                configurations[symbol] = configured
                runtimes.update(zip(members, configured.runtimes))
            elif windows:
                (window,) = windows
                member_designs, fusion = self.fusions[window]
                plain = [m for m in members if m != window]
                configured, fused_members = fused_configuration(
                    symbol,
                    placer_and_transport(
                        fusion,
                        member_designs,
                        words,
                        beside={m: self.designs[m] for m in plain},
                        streams=self.streams,
                    )[1],
                    member_designs,
                    words,
                    independent={m: arrays[m] for m in plain},
                    device=device,
                )
                configurations[symbol] = configured
                n_phases = len(configured.runtimes) - len(plain)
                runtimes[window] = configured.runtimes[0]
                for m, runtime in zip(plain, configured.runtimes[n_phases:]):
                    runtimes[m] = runtime
                    types[m] = [
                        b.flat_type for b in arrays[m].op.buffers if not b.on_chip
                    ]
                types[window] = [
                    b.flat_type
                    for array in fused_members
                    for b in array.op.buffers
                    if not b.on_chip
                ]
                phased[window] = configured.runtimes[:n_phases]
                packed.add(window)
            else:
                # A pack short of the shims' DMA channels shares its members'
                # host fills over packet flows, as a fusion's transports do.
                pack = {m: self.designs[m] for m in members}
                key = (
                    *((m, d.identity) for m, d in pack.items()),
                    tuple(sorted(words.items())),
                    self.streams,
                )
                if len(members) > 1:
                    if key not in _packeted:
                        dev = next(iter(pack.values())).op.dev
                        assert dev is not None, "a pack is built with a device bound"
                        chosen = placement(
                            [(False, 1, 1), (True, 1, 1)],
                            lambda placer, packets, *_: fits(
                                pack,
                                words,
                                placer=placer,
                                streams=self.streams,
                                packets=packets,
                            ),
                            dev,
                        )
                        _packeted[key] = not isinstance(chosen, str) and chosen[1]
                    if _packeted[key]:
                        arrays.update(packed_arrays(pack, words, packets=True))
                configured = configuration(
                    symbol, {m: arrays[m] for m in members}, device=device
                )
                for m in members:
                    types[m] = [
                        b.flat_type for b in arrays[m].op.buffers if not b.on_chip
                    ]
                configurations[symbol] = configured
                runtimes.update(zip(members, configured.runtimes))

        for symbol, (designs, fusion) in self.fusions.items():
            group = packing.group_of(symbol)
            if symbol in packed or group[0] != symbol:
                continue
            host = packing.device_of(symbol)
            configured, members = fused_configuration(
                host,
                placer_and_transport(fusion, designs, words, streams=self.streams)[1],
                designs,
                words,
                device=device,
                tenants={t: self.fusions[t][0] for t in group[1:]},
            )
            configurations[host] = configured
            n_phases = len(configured.runtimes) // len(group)
            for k, name in enumerate(group):
                runtimes[name] = configured.runtimes[k * n_phases]
                phased[name] = configured.runtimes[k * n_phases : (k + 1) * n_phases]
                types[name] = [
                    b.flat_type
                    for array in members
                    for b in array.op.buffers
                    if not b.on_chip
                ]

        # Each input kept on chip (``Operator.resident``): one configuration
        # writes each lane's memtile, as the reader's own sequence would send
        # it, before a command's first step reading it.
        kept: dict[
            str,
            tuple[
                Any,
                list[list[TensorAccessPattern]],
                Any,
                tuple[int, ...],
                tuple[int, ...],
            ],
        ] = {}
        reads: dict[str, list[tuple[str, int]]] = {}
        for symbol, (members, _) in self.fusions.items():
            if any(d.op.resident for d in members):
                raise NotImplementedError(
                    f"{symbol}: a fusion's step reading a buffer kept on chip is "
                    f"not built yet"
                )
        for name, design in self.designs.items():
            op = design.op
            if not op.resident:
                continue
            if name not in arrays:
                raise NotImplementedError(
                    f"{name}: an exported design reading a buffer kept on chip is "
                    f"not built yet"
                )
            streams: dict[str, list] = {operand: [] for operand, _, _, _ in op.resident}
            token = lane_streams.set(streams)
            try:
                BuiltArray(design, words).program().resolve_program()
            finally:
                lane_streams.reset(token)
            hosted = [b for b in op.buffers if not b.on_chip]
            for operand, symbol, counts, columns in op.resident:
                at = [b.name for b in hosted].index(operand)
                walks = [
                    [tap for lane, _, tap, _ in streams[operand] if lane == k]
                    for k in range(len(counts))
                ]
                found = kept.setdefault(
                    symbol,
                    (types[name][at], walks, hosted[at].obj_type, counts, columns),
                )
                if [[(t.offset, t.sizes, t.strides) for t in w] for w in found[1]] != [
                    [(t.offset, t.sizes, t.strides) for t in w] for w in walks
                ]:
                    raise NotImplementedError(
                        f"{symbol}: designs reading a buffer kept on chip in other "
                        f"walks is not built yet"
                    )
                reads.setdefault(name, []).append((symbol, at))
        fills: dict[str, Runtime] = {}
        model = get_target_model(device.resolve())
        row = next(r for r in range(device.rows) if model.is_mem_tile(0, r))
        # One flow into each pinned memtile, its lanes filled over it in turn:
        # one receiving channel a memtile, however many lanes it keeps.
        into_memtile: dict[int, tuple[Flow, Tile]] = {}
        for symbol, (view_type, walks, obj_type, counts, columns) in kept.items():
            dtype = np_ndarray_type_get_dtype(obj_type)
            lanes = []
            for k, (lane_walks, count) in enumerate(zip(walks, counts, strict=True)):
                lane_type = np.ndarray[(count,), np.dtype[dtype]]
                # The memtile each reader's lane is pinned to, so the fill
                # writes where the reader sends from.
                if columns:
                    if columns[k] not in into_memtile:
                        memtile = Tile(columns[k], row, tile_type=AIETileType.MemTile)
                        into_memtile[columns[k]] = (
                            Flow(Tile(tile_type=AIETileType.ShimNOCTile), memtile),
                            memtile,
                        )
                    into, memtile = into_memtile[columns[k]]
                else:
                    memtile = Tile(tile_type=AIETileType.MemTile)
                    into = Flow(Tile(tile_type=AIETileType.ShimNOCTile), memtile)
                lanes.append(
                    (
                        into,
                        memtile,
                        Buffer(
                            lane_type,
                            name=f"{symbol}_{k}_fill",
                            resident=Resident(lane_type, f"{symbol}_{k}"),
                        ),
                        lane_walks,
                    )
                )

            def fill(source, lanes=lanes):
                for into, memtile, stash, lane_walks in lanes:
                    # Awaited at the memtile: the data is there before a switch.
                    landed = into.endpoint(memtile).task(stash, wait=True)
                    landed.start()
                    sent = [
                        into.fill(source, tap=tap, wait=True, managed=False)
                        for tap in lane_walks
                    ]
                    landed.await_()
                    for task in sent:
                        task.await_()

            fills[symbol] = Runtime(fill, [view_type], name=f"fill_{symbol}")
            for into, _, _, _ in lanes:
                fills[symbol].add_flow(into)
        if fills:
            configurations[self.kept_device] = DeviceConfiguration(
                self.kept_device, device, runtimes=list(fills.values())
            )
            # The other configurations keep their buffers off each lane they do not read.
            lanes = [
                KeptLane(
                    symbol,
                    k,
                    count,
                    np_ndarray_type_get_dtype(obj_type),
                    columns[k],
                )
                for symbol, (_, _, obj_type, counts, columns) in kept.items()
                for k, count in enumerate(counts)
            ]
            held: dict[str, set[str]] = {}
            for name, read in reads.items():
                held.setdefault(packing.device_of(name), set()).update(
                    symbol for symbol, _ in read
                )
            for symbol, configured in configurations.items():
                if symbol != self.kept_device:
                    hold(
                        configured,
                        [
                            lane
                            for lane in lanes
                            if lane.buffer not in held.get(symbol, set())
                        ],
                        device,
                    )

        calls = [
            (
                configurations[packing.device_of(name)],
                runtimes[name],
                self._views(name, buffers, types[name]),
                name,
            )
            for name, buffers in self.steps
        ]
        commands = [
            calls[a:b] for a, b in itertools.pairwise((0, *self.commands, len(calls)))
        ]
        arguments = self.buffer_sizes.arguments()

        def sequence_of(command):
            filled: dict[str, tuple[str, int, Any]] = {}
            for _, _, views, name in command:
                for symbol, at in reads.get(name, ()):
                    if filled.setdefault(symbol, views[at]) != views[at]:
                        raise NotImplementedError(
                            f"{symbol}: a buffer kept on chip that the calls of "
                            f"one command read at other places is not built yet"
                        )

            def sequence(*tensors):
                held = dict(zip(arguments, tensors))
                if filled:
                    with configurations[self.kept_device].configure():
                        for symbol, (kind, offset, view_type) in filled.items():
                            fills[symbol].call(
                                memref.view(
                                    np_ndarray_type_to_memref_type(view_type),
                                    held[kind].op,
                                    constant(offset, index=True),
                                    [],
                                )
                            )
                # Consecutive steps in one device share its configure point.
                for configured, steps in itertools.groupby(command, key=lambda c: c[0]):
                    with configured.configure():
                        for _, runtime, views, name in steps:
                            args = [
                                memref.view(
                                    np_ndarray_type_to_memref_type(view_type),
                                    held[kind].op,
                                    constant(offset, index=True),
                                    [],
                                )
                                for kind, offset, view_type in views
                            ]
                            for sequence in phased.get(name, [runtime]):
                                sequence.call(*args)
                # Unless its configurations stream, a command ends loading main's
                # empty device: the next dispatch starts from a reset array, not
                # DMA state the compiler cannot prove balanced, which teardown
                # does not clear either (a resident sender's stream-switch words).
                if not self.streams:
                    npu_load_pdi(
                        device_ref=self.device,
                        expand_mode=ir.IntegerAttr.get(
                            ir.IntegerType.get_signless(32), 0
                        ),
                    )

            return sequence

        # Flat bytes; each buffer is a typed view at its byte offset.
        entries = [
            Runtime(
                sequence_of(command),
                [
                    np.ndarray[(nbytes,), np.dtype[np.int8]]
                    for nbytes in arguments.values()
                ],
                name=self.sequence_name(k),
            )
            for k, command in enumerate(commands)
        ]
        main = DeviceConfiguration(self.device, device, runtimes=entries)
        expands = self.expands and (len(configurations) > 1 or self.reconfigure)
        teardown = self.teardown and (expands or self.streams)
        module = Program.compose(
            [*configurations.values(), main],
            entry=entries[0],
            expand_load_pdis=expands or None,
            # aiecc tears down control-packet loads unless told not to.
            reconfig_teardown=teardown if self.streams else teardown or None,
            load_pdi_to_ctrl_pkt=self.streams or None,
        ).resolve_program()
        # aiecc places the rest with its default placer; these route only so.
        # The placer takes a whole module, so they are placed apart, in one of
        # their own, and put back where they stood.
        annealed = [
            op
            for op in module.body.operations
            if "sym_name" in op.attributes
            and ir.StringAttr(op.attributes["sym_name"]).value
            in packing.annealed_devices()
        ]
        if annealed:
            with module.context, ir.Location.unknown():
                apart = ir.Module.create()
                for op in annealed:
                    op.operation.clone(ip=ir.InsertionPoint(apart.body))
                outcome, left = run_placement(
                    str(apart), f"builtin.module(aie-place-tiles{{placer={ANNEALED}}})"
                )
                if outcome != "fits":
                    raise RuntimeError(
                        f"the annealing placer, which placed these devices before, "
                        f"does not now ({outcome}): {left}"
                    )
                kept = ir.Module.parse(left)
                placed = list(kept.body.operations)
                for op, done in zip(annealed, placed, strict=True):
                    done.operation.move_before(op.operation)
                    op.operation.erase()
        return str(module)

    # The device configuration every full ELF's commands run on.
    device = "main"
    # The one writing each buffer kept on chip, before a command's first reader.
    kept_device = "kept_fill"

    @staticmethod
    def sequence_name(command: int) -> str:
        """Return the runtime sequence of the ``command``-th command in ``main``."""
        return "sequence" if command == 0 else f"sequence_{command}"

    def _exported(
        self, symbol: str, name: str, text: str
    ) -> tuple[DeviceConfiguration, list]:
        """Return exported design ``name``'s device as configuration ``symbol``, and its sequence's argument types.

        None of its parameters may be a shared word.
        """
        with (
            ir.Context(),
            ir.Location.unknown(),
        ):
            configured = DeviceConfiguration.from_module(
                symbol,
                ir.Module.parse(text),
            )
        (runtime,) = configured.runtimes
        renamed = sorted(
            {p.name for p in runtime.scratchpad_parameters} & set(self.shared_words)
        )
        if renamed:
            raise ValueError(
                f"{name} is exported by another tool, so its scratchpad words "
                f"{renamed} are its own to name; none is shared"
            )
        return configured, runtime.arg_types

    def _views(
        self, name: str, buffers: tuple[BufferRef, ...], types
    ) -> list[tuple[str, int, type]]:
        """Return each of step ``name``'s buffers as ``(argument, byte offset, type)``.

        In the full ELF's arguments; each must match its type's bytes, on a
        shim word.
        """
        views = []
        for buffer, view_type in zip(buffers, types):
            kind, offset, length = buffer.place(self.layout)
            nbytes = math.prod(np_ndarray_type_get_shape(view_type)) * bfp.itemsize(
                np_ndarray_type_get_dtype(view_type)
            )
            if nbytes != length:
                raise ValueError(
                    f"Size mismatch for buffer '{buffer}': the runtime sequence of "
                    f"'{name}' takes {view_type} ({nbytes} bytes), the layout "
                    f"gives it {length} bytes"
                )
            # Low address bits are dropped: it would move.
            if offset % SHIM_ADDRESS_ALIGNMENT:
                raise ValueError(
                    f"Buffer '{buffer}' of '{name}' starts at byte {offset} of the "
                    f"{kind} argument, which is not a multiple of "
                    f"{SHIM_ADDRESS_ALIGNMENT}"
                )
            if kind == "scratch":
                kind, offset = self.buffer_sizes.scratch_argument(offset, length)
            views.append((kind, offset, view_type))
        return views
