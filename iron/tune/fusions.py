# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Whether steps share one device, and two builds of a call compared.

``group_fit_verdict`` places a group of designs as one device
configuration (``_composed_module``) and keeps its verdict in a cache
under ``NPU_CACHE_HOME``. ``Applied`` is a call built under a profile, and
``compare_graphs`` runs two of a call's builds on the same drawn inputs
(``drawn_inputs``), holding them bit-identical where asked, and times one
against the other.
"""

from __future__ import annotations

import contextlib
import dataclasses
import hashlib
import logging
import math
import re
import statistics
import time
from collections.abc import Callable, Hashable, Mapping, Sequence
from pathlib import Path

import numpy as np
from aie import ir
from aie.dialects.aie import WireBundle, get_target_model
from aie.iron import Program
from aie.iron.device import Device
from aie.utils.compile.jit.operator import Unresolvable

from iron.common.declare import Operator, Profile
from iron.common.declare.composition import Switch
from iron.common.declare.operand import (
    CoupledPacketFills,
    DescriptorRefused,
    PacketsRefused,
    PastMemtile,
    Unstageable,
)
from iron.common.design import OperatorDesign, configuration
from iron.common.graph.compiled import (
    CompiledGraph,
    _step_words,
    apply_profile,
    packaged,
)
from iron.common.graph.record import Recording
from iron.common.image.compose import (
    _FIT_PIPELINE,
    CROSSED,
    PLACERS,
    SEQUENTIAL,
    UNTRACED,
    CoResidenceError,
    KeptLane,
    Packing,
    crossed_ports,
    fused_configuration,
    hold,
    packed_arrays,
    placement,
    run_placement,
    stamp_chains,
    transports,
    unvalued,
)
from iron.common.image.packaging import plan
from iron.common.image.step import Edge, EdgeKind, Fusion, FusionKind
from iron.common.testing import draws

from .autotune import (
    FIT_CACHE,
    Timed,
    _identity,
)
from .failures import (
    Kind,
    Ledger,
    aie_opt_identity,
    first_error,
)
from .measure import (
    NpuLock,
    Spent,
    Timing,
    _sample,
    sized,
    standard_error,
    time_interleaved,
    write,
)

logger = logging.getLogger(__name__)


def _composed_module(
    designs: Mapping[str, OperatorDesign],
    kind: FusionKind | None = None,
    edges: Sequence[tuple[int, str, int, str]] = (),
    kept: Sequence[tuple[int, str]] = (),
    depths: Mapping[tuple[int, str, int, str], int] | None = None,
    waits: Sequence[tuple[int, int]] = (),
    workers: Sequence[tuple[int, ...]] = (),
    cascades: Sequence[tuple[int, str, int, str]] = (),
    packets: bool = False,
    phases: Sequence[int] | None = None,
    drains: int = 1,
    slices: Sequence[tuple[int, str, int]] = (),
    filled: Sequence[tuple[int, str, int]] = (),
    inflows: Sequence[tuple[int, str, int, str]] = (),
    bypassed: Sequence[tuple[int, str, int, str]] = (),
    least: Mapping[tuple[int, str, int, str], int] | None = None,
    held: Sequence[KeptLane] = (),
    hoisted: Sequence[tuple[int, str]] = (),
) -> ir.Module:
    """Return the one module ``fits`` places ``designs`` as, built the same way it does.

    Plain (``configuration``), or, given ``kind``, as ``kind``'s own fusion wires
    ``edges`` (and ``cascades`` over the cascade), each output ``kept`` drained
    to the host too, each of ``waits`` a phase apart, each member at its
    chosen ``phases``, each of ``slices`` read off a memtile (``Fusion.slices``),
    each of ``filled`` filled from host memory that deep (``Fusion.filled``),
    each of ``inflows`` reading another member's host fill (``Fusion.inflows``),
    each of ``bypassed`` (among ``edges``) read through its producer's walk
    (``Fusion.bypassed``), each edge ``least`` names read at least that deep
    (``Fusion.least``), each of ``hoisted`` filled a phase early into a
    memtile pool a call deep (``Fusion.hoisted``), its host fills packet
    flows given ``packets`` and its
    drains joined in runs of ``drains`` (``fused_configuration``,
    which also tells a pack's or a stream's own array per member, fuse=True, from a
    merge's shared one), and a placeholder of each lane of ``held`` its
    designs do not read, as every configuration of its image holds them
    (``compose.hold``). Composing is cheap next to
    running the placement pipeline on the result, so a group-fit verdict's cache key is
    this module's own text: it reflects every code path composing takes
    (``configuration``, ``BuiltArray``, ...), not only ``compose.py``'s.
    """
    unvalued(designs)
    if kind is None:
        arrays = packed_arrays(designs, packets=packets)
        configured = configuration(next(iter(arrays)), arrays)
    else:
        fusion = Fusion(
            kind,
            tuple(range(len(designs))),
            tuple(
                Edge(p, out, c, inp, depth=(depths or {}).get((p, out, c, inp)))
                for p, out, c, inp in edges
            )
            + tuple(
                Edge(p, out, c, inp, kind=EdgeKind.CASCADE)
                for p, out, c, inp in cascades
            ),
            phased=bool(waits) or phases is not None,
            kept=tuple(kept),
            waits=tuple(waits),
            workers=tuple(workers),
            packets=packets,
            phases=None if phases is None else tuple(phases),
            drains=drains,
            slices=tuple(slices),
            filled=tuple(filled),
            inflows=tuple(inflows),
            bypassed=tuple(
                Edge(p, out, c, inp, depth=(depths or {}).get((p, out, c, inp)))
                for p, out, c, inp in bypassed
            ),
            least=(
                tuple((least or {}).get(e) for e in (*edges, *cascades))
                if least
                else ()
            ),
            hoisted=tuple(hoisted),
        )
        configured, fused = fused_configuration("fused", fusion, list(designs.values()))
    read = {symbol for d in designs.values() for _, symbol, _, _ in d.op.resident}
    hold(
        configured,
        [lane for lane in held if lane.buffer not in read],
        next(iter(designs.values())).op.dev,
    )
    module = Program.compose(
        [configured], entry=configured.runtimes[0]
    ).resolve_program()
    if kind is not None:
        stamp_chains(module, dict(enumerate(fused)))
    return module


# A composition's refusal where its memtile fifo ends outnumber the device's
# memtile DMA channels: no placement takes it.
MEMTILE_PAST = "memtile DMA channels, past the"


def memtile_shortfall(module: ir.Module, dev: Device) -> str | None:
    """Return why ``module``'s fifos need more memtile DMA channels than ``dev`` has, a bound no placement passes; None where they fit.

    A fifo's reading end on a memtile takes one of its input channels, and
    its writing end on one an output channel; but a fifo between memtiles
    that no link names, whose ends may share memory (a linked fifo shares
    none, as the objectfifo lowering holds). A time link's merge fills its
    link point's one channel from all its inputs, and its dispatch drains
    one to all its outputs (``#aie.link_mode<time>``). Reading ends over
    packets on one memtile may share one channel: they count one per memtile
    they are pinned to, or one where none is pinned (an unplaced one may
    join any).
    """
    model = get_target_model(dev.resolve())
    memtiles = [
        (c, r)
        for c in range(model.columns())
        for r in range(model.rows())
        if model.is_mem_tile(c, r)
    ]
    channels = [
        sum(count(c, r, WireBundle.DMA) for c, r in memtiles)
        for count in (
            model.get_num_dest_switchbox_connections,
            model.get_num_source_switchbox_connections,
        )
    ]
    fifos, linked = [], set()
    # Per fifo and side a time link's merge reads or dispatch writes, the
    # channel it shares: its link's.
    turns: dict[tuple[str, int], tuple[int, int]] = {}
    stack = [module.operation]
    while stack:
        operation = stack.pop()
        if operation.name == "aie.objectfifo":
            fifos.append(operation)
        elif operation.name == "aie.objectfifo.link":
            sides = [
                [
                    ir.FlatSymbolRefAttr(n).value
                    for n in ir.ArrayAttr(operation.attributes[side])
                ]
                for side in ("fifoIns", "fifoOuts")
            ]
            linked |= {name for names in sides for name in names}
            timed = "mode" in operation.attributes and (
                str(operation.attributes["mode"]) == "#aie.link_mode<time>"
            )
            for side, names in enumerate(sides):
                if timed and len(names) > 1:
                    turns |= {(name, side): (id(operation), side) for name in names}
        stack += [
            inner.operation
            for region in operation.regions
            for block in region.blocks
            for inner in block.operations
        ]
    ends = [0, 0]
    shared: set[tuple[int, int]] = set()
    packets: set[tuple[str, str] | None] = set()
    for fifo in fifos:
        name = ir.StringAttr(fifo.attributes["sym_name"]).value
        tiles = [v.owner for v in fifo.operands]
        on = [tile.opview.is_mem_tile() for tile in tiles]
        if all(on) and name not in linked:
            continue
        packet = "transport" in fifo.attributes and "packet" in str(
            fifo.attributes["transport"]
        )
        for side, at in (
            (0, [t for t, m in zip(tiles[1:], on[1:]) if m]),
            (1, tiles[:1] if on[0] else []),
        ):
            for tile in at:
                key = turns.get((name, side))
                if key is None and side == 0 and packet:
                    packets.add(
                        (str(tile.attributes["col"]), str(tile.attributes["row"]))
                        if "col" in tile.attributes
                        else None
                    )
                elif key is None:
                    ends[side] += 1
                elif key not in shared:
                    shared.add(key)
                    ends[side] += 1
    ends[0] += len(packets - {None}) or len(packets)
    for (side, end), (n, have) in zip(
        (("input", "reading"), ("output", "writing")),
        zip(ends, channels, strict=True),
        strict=True,
    ):
        if n > have:
            return (
                f"its fifos' {n} {end} ends on memtiles take {n} {side} "
                f"{MEMTILE_PAST} device's {have} on its {len(memtiles)} memtiles"
            )
    return None


def design_cores(op: Operator) -> int:
    """Return the cores ``op``'s design places."""
    return len(re.findall(r"aie\.core\(", str(OperatorDesign(op).module())))


def group_fit_verdict(
    ops: Sequence[Operator],
    fit_cache: Path = FIT_CACHE,
    kind: FusionKind | None = None,
    edges: Sequence[tuple[int, str, int, str]] = (),
    ledger: Ledger | None = None,
    kept: Sequence[tuple[int, str]] = (),
    depths: Mapping[tuple[int, str, int, str], int] | None = None,
    waits: Sequence[tuple[int, int]] = (),
    workers: Sequence[tuple[int, ...]] = (),
    cascades: Sequence[tuple[int, str, int, str]] = (),
    phases: Sequence[int] | None = None,
    packet_fills: bool = True,
    placers: Sequence[str] = PLACERS,
    slices: Sequence[tuple[int, str, int]] = (),
    filled: Sequence[tuple[int, str, int]] = (),
    inflows: Sequence[tuple[int, str, int, str]] = (),
    bypassed: Sequence[tuple[int, str, int, str]] = (),
    least: Mapping[tuple[int, str, int, str], int] | None = None,
    held: Sequence[KeptLane] = (),
    streams: bool = False,
    hoisted: Sequence[tuple[int, str]] = (),
) -> str | None:
    """Why ``placers`` refuse ``ops``' resolved designs sharing one device configuration (plain, or as ``kind``'s fusion wires ``edges``).

    Each output ``kept`` drains to the host too (``Fusion.kept``), each
    edge ``depths`` names is built at that depth, and each of ``waits``
    runs its consumer a phase after its producer (``Fusion.waits``); each of
    ``workers`` shares its members' cores (``Fusion.workers``); each of
    ``cascades`` carries an output to an input over the cascade. A fusion whose
    circuits run the shim's or a core's DMA channels short is placed again
    as its build would take it (``compose.placement``, under each of
    ``placers`` in turn): its host fills as packet flows, its drains joined
    in memtiles, a core's channels shared, unless ``packet_fills`` is False: a
    search pruning on "never faster narrower" holds that of circuits, not of
    fills sharing a channel. ``phases`` are its members' chosen
    phases (``Fusion.phases``), each of ``slices`` reads part of an output
    off a memtile (``Fusion.slices``), each of ``filled`` fills its input
    from host memory that deep (``Fusion.filled``), each of ``inflows``
    reads another member's host fill (``Fusion.inflows``), each of
    ``bypassed`` is read through its producer's walk (``Fusion.bypassed``),
    and each edge ``least`` names is read at least that deep
    (``Fusion.least``), each of ``hoisted`` filled a phase early into a
    memtile pool a call deep (``Fusion.hoisted``). The configuration holds a placeholder of each lane
    of ``held`` its steps do not read, on its pinned memtile, as every
    configuration of its image
    does (``compose.hold``). Where ``streams``, its image loads each
    configuration as control packets: the placer reserves each shim's
    overlay channel and the router routes the overlay beside it
    (``compose.places``).

    Or None if they co-reside; kept under ``fit_cache``, keyed on the composed module's
    own text (``_composed_module``) and each design's build (``artifact_hash``, as
    ``autotune.refusal`` keeps a single design's): a change to any code path composing
    takes invalidates it by construction, not only one to ``compose.py``'s own source.
    The placer runs in a process of its own (``compose.run_placement``): a compiler crash
    refuses the group, recorded in ``ledger`` where one is given. A packet
    transport the composer refuses (``PacketsRefused``: fills that may
    deadlock on a shared shim channel, or slots no out-of-order flow
    carries) is refused as the build refuses it, the next tried; it is
    waited on only where no placer places the group, at the placer, in
    fit's own words.

    Raises:
        NotImplementedError: Composing them is not built yet, or no transport
            places them and a deadlocking one waits on what is not built.
    """
    unbuilt: list[PacketsRefused] = []

    def refusal(placer: str, packets: bool, drains: int) -> str | None:
        try:
            found = _fit_record(
                ops,
                fit_cache,
                kind,
                edges,
                kept,
                depths,
                waits,
                workers,
                cascades,
                packets,
                phases,
                drains,
                slices,
                filled,
                inflows,
                bypassed,
                least,
                held,
                hoisted,
            )
        except PacketsRefused as e:
            # The build's ``compose.fits`` refuses this transport and tries the
            # next; fit too, waiting on it only where none places.
            unbuilt.append(e)
            return str(e)
        if isinstance(found, str):
            return found  # composing itself refused; no placement pass to cache
        text, record = found
        if placer != SEQUENTIAL:
            record = record.with_name(f"{record.name}-{placer}")
        if streams:
            record = record.with_name(f"{record.name}-streams")
        if record.exists():
            verdict = record.read_text()
        else:
            outcome, diagnostic = run_placement(
                text,
                _FIT_PIPELINE.format(placer=placer, streams=str(streams).lower()),
            )
            if outcome in ("crash", "hang"):
                if ledger is not None:
                    dev = ops[0].dev
                    ledger.record(
                        Kind.CRASH,
                        "?" if dev is None else dev.name,
                        diagnostic,
                        "placing "
                        + ", ".join(type(op).__name__ for op in ops)
                        + " in one device",
                        module=text,
                        streams=streams,
                    )
                diagnostic = (
                    f"the compiler hung: {diagnostic}"
                    if outcome == "hang"
                    else f"the compiler crashed: {first_error(diagnostic)}"
                )
            elif outcome == "killed":
                diagnostic = f"the compiler was killed: {diagnostic}"
            crossed = crossed_ports(diagnostic) if outcome == "fits" else None
            verdict = (
                "fits"
                if outcome == "fits" and crossed is None
                else f"refused: {crossed or diagnostic}"
            )
            # A hang or a kill may be the host's load rather than the module's:
            # not kept.
            if outcome not in ("hang", "killed"):
                write(record, verdict)
        if CROSSED in verdict or UNTRACED in verdict:
            # The build's ``compose.places`` refuses this route and tries the
            # next placer; fit too, waiting on it only where none places.
            unbuilt.append(CoupledPacketFills(verdict.removeprefix("refused: ")))
        return None if verdict == "fits" else verdict.removeprefix("refused: ")

    dev = ops[0].dev
    assert dev is not None, "a group is fitted with a device bound"
    # Each placer tries a fusion's transports as its build would
    # (``compose.placement``), and refuses it for why the first one does.
    if kind is not None and packet_fills:
        tries = transports([OperatorDesign(op.resolved()) for op in ops])
    elif packet_fills and len(ops) > 1:
        # A pack short of the shims' channels shares its members' host fills
        # over packet flows (``compose.packed_arrays``).
        tries = [(False, 1), (True, 1)]
    else:
        tries = [(False, 1)]
    chosen = placement(tries, refusal, dev, placers)
    if isinstance(chosen, str) and unbuilt:
        raise NotImplementedError(
            f"the placer refuses it under every transport: {chosen}"
        ) from unbuilt[0]
    return chosen if isinstance(chosen, str) else None


# The rules a cached placement verdict was reached and read under: bumped
# when they change, so a verdict cached under older ones misses rather than
# keep their judgement.
FIT_RULES = 2


def _fit_record(
    ops: Sequence[Operator],
    fit_cache: Path,
    kind: FusionKind | None,
    edges: Sequence[tuple[int, str, int, str]],
    kept: Sequence[tuple[int, str]] = (),
    depths: Mapping[tuple[int, str, int, str], int] | None = None,
    waits: Sequence[tuple[int, int]] = (),
    workers: Sequence[tuple[int, ...]] = (),
    cascades: Sequence[tuple[int, str, int, str]] = (),
    packets: bool = False,
    phases: Sequence[int] | None = None,
    drains: int = 1,
    slices: Sequence[tuple[int, str, int]] = (),
    filled: Sequence[tuple[int, str, int]] = (),
    inflows: Sequence[tuple[int, str, int, str]] = (),
    bypassed: Sequence[tuple[int, str, int, str]] = (),
    least: Mapping[tuple[int, str, int, str], int] | None = None,
    held: Sequence[KeptLane] = (),
    hoisted: Sequence[tuple[int, str]] = (),
) -> tuple[str, Path] | str:
    """``ops`` composed into one module, its text and its placement verdict's file under ``fit_cache``; or why composing them refused.

    The verdict is keyed on the module's text, the designs' builds, the
    ``aie-opt`` that places it (``aie_opt_identity``), the fit pipeline and
    ``FIT_RULES``.

    A refusal is the module's own (``MLIRError``) or a typed one: a walk no
    descriptor takes, designs that cannot share a configuration, a restage
    past a memtile, a design that does not resolve here. Any other error is
    a bug, and raises.

    Raises:
        NotImplementedError: Composing them is not built yet, a restage
            ``Staging`` does not plan among them.
    """
    designs = {str(i): OperatorDesign(op.resolved()) for i, op in enumerate(ops)}
    try:
        module = _composed_module(
            designs,
            kind,
            edges,
            kept,
            depths,
            waits,
            workers,
            cascades,
            packets,
            phases,
            drains,
            slices,
            filled,
            inflows,
            bypassed,
            least,
            held,
            hoisted,
        )
    except (
        ir.MLIRError,
        DescriptorRefused,
        CoResidenceError,
        PastMemtile,
        Unresolvable,
    ) as e:
        return str(e)
    except Unstageable as e:
        raise NotImplementedError(
            f"a restage Staging does not plan is not built yet: {e}"
        ) from e
    short = memtile_shortfall(module, ops[0].dev)
    if short is not None:
        return short
    text = str(module)
    builds = sorted(d.compilable().artifact_hash for d in designs.values())
    opt = aie_opt_identity()
    key = hashlib.sha256(
        repr((FIT_RULES, _FIT_PIPELINE, opt, text, builds)).encode()
    ).hexdigest()[:24]
    return text, fit_cache / key


def drawn_inputs(recording: Recording, seed: int) -> list[np.ndarray]:
    """Return each of ``recording``'s inputs, drawn as the first step reading it whole draws it.

    That step's operator's own test draw (``testing.draws`` with its
    ``test.draw``), so an input with preconditions meets them (a draw row's
    temperature and top-k), a coded one as its draw's coded rows
    (``Operand.device_form``); a gather's ids in its table's rows; any other,
    or one whose draw is not its shape and type, seeded random bytes
    (``_random_tensor``).
    """
    rng = np.random.default_rng(seed)
    table_rows = _gather_table_rows(recording)
    out = []
    for h in recording.inputs:
        if h.name in table_rows:
            out.append(rng.integers(0, table_rows[h.name], h.shape).astype(h.dtype))
            continue
        reader = next(
            (
                (step.op, b)
                for step in recording.steps
                for b, slot in zip(step.op.buffers, step.slots, strict=True)
                if b.fills
                and slot.ref().root == h.ref().root
                and slot.ref().nbytes is None
            ),
            None,
        )
        if reader is not None:
            op, b = reader
            spec = {} if op.test is None or op.test.draw is None else op.test.draw(op)
            t = b.device_form(draws(op, seed=seed, **spec)[b.name])
            if t.size == math.prod(h.shape) and np.dtype(t.dtype) == np.dtype(h.dtype):
                out.append(t.reshape(h.shape))
                continue
        out.append(_random_tensor(h, rng))
    return out


def _random_tensor(handle, rng: np.random.Generator) -> np.ndarray:
    """Return ``handle``'s shape and dtype, filled with ``rng``'s bytes.

    An end to end confirmation only compares a fused version's output to the same
    recording's unfused one, not a numpy reference, so the content need not be
    representative.
    """
    sampled = _sample(handle.dtype, handle.nbytes, rng)
    return sampled.view(handle.dtype).reshape(handle.shape)


def _gather_table_rows(recording) -> dict[str, int]:
    """Return an input ids handle's buffer name to the table row count a ``Gather`` holds it to.

    Random bytes are not valid ids (``Gather.control_words`` raises past the table), so
    these need drawing in range instead. Keyed by name, not identity: the handle a
    step's ``gather`` holds is its own view, a different object from
    ``recording.inputs``' of the same buffer.
    """
    return {
        step.gather.name: step.op.table_rows
        for step in recording.steps
        if step.gather is not None and step.gather.role == "input"
    }


def _bound_points(recording, values: Mapping[str, int]) -> list[dict[str, int]]:
    """``values`` with each per-call value that bounds an extent halved, one at a time.

    Where the recording's limits allow it and every bounded operator derives its
    per-call words there: a design reading a bound wrongly agrees with the right one
    when every bound is at its largest, as it is in a full prompt chunk.
    """
    bounded = [b for b in recording.bindings if b.member.bounds is not None]
    bounding = sorted({b.expression.value.name for b in bounded if b.expression.linear})
    points = []
    for name in bounding:
        if values.get(name, 0) < 2:
            continue
        point = {**values, name: values[name] // 2}
        try:
            recording.check_limits(point)
            for op in {id(b.op): b.op for b in bounded}.values():
                extents = {
                    b.member.name: b.expression.evaluate(point)
                    for b in bounded
                    if b.op is op
                }
                resolved = op.resolved()
                for word in resolved._per_call_derived() - resolved.bound_values.keys():
                    resolved.derived_at(word, **extents)
        except (IndexError, ValueError):
            continue
        points.append(point)
    return points


class NotBitIdentical(RuntimeError):
    """``compare_graphs``.

    Two builds of one recording, run on the same seeded inputs, did not agree. A
    ``RuntimeError`` of its own kind (not a device timeout, nor a build failure), so a
    caller tells the two apart by type rather than guessing from the message.
    """


@dataclasses.dataclass(frozen=True)
class Applied:
    """A call's recording as a profile compiles it, its weights coded.

    Attributes:
        recording: The recording with the profile applied.
        fused: The fusions it takes.
        packing: The packing it takes.
        full_elf: One full ELF, else an xclbin per step; None for the
            device's default (``packaged``).
        teardown: Whether a full ELF undoes each configuration once done.
        switch: How a full ELF enters each configuration (``Plan.switch``).
        commands_in_flight: The commands its version's schedule keeps in
            flight from the host (``CarriedLoop``).
    """

    recording: Recording
    fused: tuple[Fusion, ...]
    packing: Packing
    full_elf: bool | None = None
    teardown: bool = False
    switch: Switch | None = None
    commands_in_flight: int = 1

    @classmethod
    def of(
        cls, call: Timed, profile: Profile, dev, *, required: bool = False
    ) -> Applied:
        """Return ``call`` under ``profile`` on ``dev``.

        The design its values select where ``profile`` has variants
        (``Recording.selected``), refused where a point it is timed at lies
        in another range, its steps run as the graphs ``profile``
        substitutes (``Recording.substituted``), the version its schedule
        builds (``Recording.scheduled``), and the commands it keeps in
        flight.

        Its weights coded as ``Graph.compile`` codes them (``Recording.code_weights``),
        in ``call``'s recording itself: how a weight is read is its recording's, the
        same under every profile. ``required``: a packing group that does not place
        refuses the build rather than running unpacked (``Packing.required``).

        Raises:
            NotImplementedError: Its variant or its schedule's version is not
                built yet (``Recording.selected``, ``Recording.scheduled``).
        """
        begun = time.perf_counter()
        call.recording.code_weights()
        selected, profile = call.recording.selected(
            profile, call.values, [values for _, values in call.timed_points()]
        )
        recording, fused, packing = apply_profile(selected, profile, dev, batched=True)
        out = cls(
            recording,
            fused,
            dataclasses.replace(packing, required=required),
            *packaged(recording, profile),
            commands_in_flight=max(
                (
                    s.commands_in_flight
                    for s in profile.schedules()
                    if s.version == recording.version
                ),
                default=1,
            ),
        )
        Spent.charge(build_s=time.perf_counter() - begun)
        return out

    def fingerprint(self, dev) -> Hashable:
        """Return what this builds and how it is run: two with one fingerprint build one image and dispatch it alike."""
        steps = tuple(_identity(s.op, dev) for s in self.recording.steps)
        return (
            steps,
            self.fused,
            self.packing,
            self.full_elf,
            self.teardown,
            self.switch,
            self.commands_in_flight,
        )

    def built(self, dev) -> CompiledGraph:
        """Return the version, packaged as ``dev`` does."""
        begun = time.perf_counter()
        chosen = plan(
            dev,
            self.recording,
            self.full_elf,
            False,
            step_words=_step_words(self.recording),
            fusions=self.fused,
            teardown=self.teardown,
            switch=self.switch,
        )
        out = CompiledGraph(
            self.recording, chosen, fusions=self.fused, packing=self.packing
        )
        Spent.charge(build_s=time.perf_counter() - begun)
        return out


@dataclasses.dataclass
class Compared:
    """Two builds' figures at each point they were timed at, so a tune times a pair once a point.

    Attributes:
        points: Each point's delta and its standard error, unweighted, by the
            point's values as sorted items.
        medians: Each timed point's two medians, before then after, in
            microseconds.
        ratios: Each timed point's median of the paired ratios, after over
            before.
    """

    points: dict[tuple, tuple[float, float | None]] = dataclasses.field(
        default_factory=dict
    )
    medians: dict[tuple, tuple[float, float]] = dataclasses.field(default_factory=dict)
    ratios: dict[tuple, float] = dataclasses.field(default_factory=dict)

    def weighted(self, call: Timed) -> tuple[float, float | None] | None:
        """Return ``call``'s delta over its points (``Timed.timed_points``) and its standard error; None where a point is not held."""
        delta, variance = 0.0, 0.0
        for weight, values in call.timed_points():
            held = self.points.get(tuple(sorted(values.items())))
            if held is None:
                return None
            delta += weight * held[0]
            variance = (
                None
                if variance is None or held[1] is None
                else variance + (weight * held[1]) ** 2
            )
        return delta, None if variance is None else math.sqrt(variance)


def compare_graphs(
    call: Timed,
    before: CompiledGraph,
    after: CompiledGraph,
    *,
    timing: Timing,
    seed: int = 0,
    log: Callable[[str], None] = print,
    lock: NpuLock | None = None,
    known: Compared | None = None,
    cap_s: float = math.inf,
    exact: bool = True,
    curtail: bool = False,
) -> tuple[float, float | None]:
    """How much longer ``after`` takes than ``before``, two builds of ``call``'s recording.

    Run interleaved on the same seeded inputs and states at each of the call's points
    (``Timed.timed_points``), weighted, and that difference's standard error; both are
    released after. A point ``known`` holds is checked bit-identical but not timed
    again; one timed is added to it. Its timing takes at most ``cap_s``, each point
    not yet timed an equal share of what is left (``sized``).

    With ``curtail``, a point whose first round finds ``after`` past
    ``timing.first_cutoff`` times ``before`` (``Timing.first_round_stops``) is
    timed no further, its difference that round's and its error unknown.

    Raises:
        NotBitIdentical: ``exact``, and ``after``'s outputs, each within its
            bound (past it an operator may write whole tiles), its carried
            buffers or its states are not bit-identical to ``before``'s at a
            point, the call's values or one of its bounds halved
            (``_bound_points``).
        CheckTooLong: One call a round would take a point past its share of
            ``cap_s``.
        RuntimeError: A device timeout propagates as it is raised.
        ValueError: ``before`` or ``after`` takes, returns or holds a handle
            the call's recording does not, by name, role, shape and dtype.
    """
    known = Compared() if known is None else known
    begun = time.perf_counter()
    recording = call.recording
    inputs = drawn_inputs(recording, seed)
    rng = np.random.default_rng(seed + 1)
    states = {h.name: _random_tensor(h, rng) for _, h in recording.states.values()}
    # Two recordings of one call (under two profiles) hold their own States.
    own = [{h.name: s for s, h in g.recording.states.values()} for g in (before, after)]
    held = [
        {
            h.name: (role, h.shape, np.dtype(h.dtype))
            for role, handles in (
                *((f"input {i}", [h]) for i, h in enumerate(r.inputs)),
                ("output", r.returned),
                ("state", [h for _, h in r.states.values()]),
            )
            for h in handles
        }
        for r in (recording, before.recording, after.recording)
    ]
    for build, found in zip(("before", "after"), held[1:]):
        differ = {
            n: (held[0].get(n), found.get(n))
            for n in held[0].keys() | found.keys()
            if held[0].get(n) != found.get(n)
        }
        if differ:
            raise ValueError(
                f"{recording.name}: {build} is not the call's build; each handle as "
                f"(call's, {build}'s) (role, shape, dtype): {differ}"
            )
    carried = {
        h.ref().root: h
        for step in recording.steps
        for h in step.slots
        if h.ref().root in recording.feedback and h.ref().nbytes is None
    }
    timed = call.timed_points()
    # A timed point right after it is staged: timing dispatches what was
    # staged last.
    staged = [(None, v) for v in _bound_points(recording, call.values)] + timed
    untimed = sum(tuple(sorted(v.items())) not in known.points for _, v in timed)
    with lock or contextlib.nullcontext():
        try:
            for weight, values in staged:
                for name, content in states.items():
                    before.write(own[0][name], content)
                    after.write(own[1][name], content)
                before(*inputs, **values)
                after(*inputs, **values)
                # Everything a call leaves the host: every output, not only
                # those returned, every buffer carried to the next call, and
                # every state.
                differ = (
                    [
                        h.name
                        for h in recording.outputs
                        if not np.array_equal(
                            before.read(h)[h.valid_index(values)],
                            after.read(h)[h.valid_index(values)],
                        )
                    ]
                    + [
                        name
                        for name, h in carried.items()
                        if not np.array_equal(before.read(h), after.read(h))
                    ]
                    + [
                        name
                        for name in states
                        if not np.array_equal(
                            before.read(own[0][name]), after.read(own[1][name])
                        )
                    ]
                )
                if differ and exact:
                    raise NotBitIdentical(
                        f"{recording.name}: {', '.join(differ)} not bit-identical "
                        f"to it as before at {values}"
                    )
                point = tuple(sorted(values.items()))
                if weight is None or point in known.points:
                    continue
                share_us = (cap_s - (time.perf_counter() - begun)) * 1e6 / untimed
                untimed -= 1
                runs = [before.callable, after.callable]
                fitted = sized(timing, runs, share_us)
                # Half the rounds each way round: the second run of a round
                # finds the device warmer, which would favour one side.
                ahead = -(-fitted.rounds // 2)
                samples: list[list[float]] = [[], []]
                forward = ahead
                # A first round where after is clearly the slower ends it there.
                if curtail and fitted.rounds > 1:
                    first = time_interleaved(
                        runs, dataclasses.replace(fitted, rounds=1), log=log, lock=lock
                    )
                    samples = [list(first[0].samples_us), list(first[1].samples_us)]
                    stops = timing.first_round_stops(
                        [statistics.median(samples[0]), statistics.median(samples[1])]
                    )
                    if stops:
                        known.points[point] = (
                            statistics.median(samples[1])
                            - statistics.median(samples[0]),
                            None,
                        )
                        known.medians[point] = (
                            statistics.median(samples[0]),
                            statistics.median(samples[1]),
                        )
                        known.ratios[point] = known.medians[point][1] / (
                            known.medians[point][0]
                        )
                        log(
                            f"{recording.name}: after is past {timing.first_cutoff:g}x "
                            f"before in a first round at {values}: timed no further"
                        )
                        continue
                    forward -= 1
                if forward:
                    times = time_interleaved(
                        runs,
                        dataclasses.replace(fitted, rounds=forward),
                        log=log,
                        lock=lock,
                    )
                    samples[0] += times[0].samples_us
                    samples[1] += times[1].samples_us
                if fitted.rounds > ahead:
                    back = time_interleaved(
                        runs[::-1],
                        dataclasses.replace(fitted, rounds=fitted.rounds - ahead),
                        log=log,
                        lock=lock,
                    )
                    samples[0] += back[1].samples_us
                    samples[1] += back[0].samples_us
                paired = [a - b for b, a in zip(*samples)]
                known.points[point] = (
                    statistics.median(paired),
                    standard_error(paired),
                )
                known.medians[point] = (
                    statistics.median(samples[0]),
                    statistics.median(samples[1]),
                )
                known.ratios[point] = statistics.median(a / b for b, a in zip(*samples))
        finally:
            before.release()
            after.release()
            Spent.charge(timing_s=time.perf_counter() - begun)
    found = known.weighted(call)
    assert found is not None, "every point is timed above or was known"
    return found
