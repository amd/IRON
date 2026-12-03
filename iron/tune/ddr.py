# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""The device's DDR ceiling, measured: the bytes a host stream moves a core cycle, against how many run at once and how large an object.

Each figure is the slope of a call's latency over the bytes each stream
moves, fitted across four sizes of one design, so a call's fixed cost
drops out; every timed run is first checked against its operator's
reference. A size's latency is the fastest of its separate timed runs
(``Curve``: a long dispatch flips to slow levels about 1 ms apart from one
run to the next, and a slow run is no DDR rate), and one off the line the
other sizes make (``off_line``), or no latency at all, is measured again,
its runs added: kept where it measures alike under the line (the curve's
own bend), the curve refused with its numbers where it stays off; the
others are checked again past one kept. Latencies are
dispatch times, submit to completion, whose fixed overhead the slope
drops. Read and write together are ``Copy``'s memtile
pass-throughs, each channel a stream in and a stream out; read alone is a
weight-bound ``GEMV``'s ``A``, a lane a stream, at the widths the bandwidth
tests request.

``python -m iron.tune.ddr`` measures the attached NPU and writes its curves,
under its part and power mode, to the cost store (``CostModel.ddr``). They
are read back only on that part, in that mode, at the core clock they were
measured at: another part (Strix, Krackan) waits until it is measured.
Curves are stored only where they agree with what is kept
(``Ceiling.moved``), or, where nothing kept vouches for them (a part's
first, or ``--replace``), where two of up to ``PASSES`` passes agree
(``Ceiling.agreed``).

The curves' best rates floor a call (``Ceiling.floor_us``): the bytes its
steps move (``step_bytes``) take no less.
"""

from __future__ import annotations

import argparse
import dataclasses
import math
import subprocess
from collections.abc import Callable, Collection, Mapping, Sequence
from pathlib import Path

import aie.utils as aie_utils
import numpy as np
from aie.utils import bfp
from aie.utils.benchmark import CPU_WAIT_US
from ml_dtypes import bfloat16

from iron.common.declare import Operator, Unresolvable
from iron.common.declare.operand import concrete
from iron.common.image.packaging import require_device
from iron.common.image.step import EdgeKind, Fusion
from iron.common.testing import run_test, vectors
from iron.operators.copy import Copy
from iron.operators.gemv import GEMV

from .autotune import Point, Timed
from .costmodel import REFITS, CostModel
from .measure import CPU_WAIT_TRIES, CpuWaitRefused, platform

# bf16 elements a stream moves, the sizes its slope is fitted across.
PER_STREAM = (1 << 17, 1 << 18, 1 << 19, 1 << 20)
# Copy's pass-throughs, each a stream in and a stream out.
CHANNELS = (1, 2, 3, 4, 6, 8)
# Elements an object, at OBJECT_CHANNELS pass-throughs.
OBJECTS = (256, 1024, 4096, 16384)
OBJECT_CHANNELS = 3
# A weight-bound GEMV's (columns, channels), as the bandwidth tests request.
READ_WIDTHS = ((1, 1), (2, 1), (4, 1), (8, 1), (8, 2))
# GEMV's K, and the rows of A a lane reads, the sizes its slope is fitted across.
READ_K, READ_ROWS = 2048, (64, 128, 256, 512)
FIELDS = ("mixed", "objects", "read")
TIMED_ITERS = 50
# Separate timed runs, each TIMED_ITERS runs' median, a size is measured at each time.
RUNS = 3
# Runs a size whose fastest sits over the line the others make is measured again
# with: a slow level, npu1's Copy at 2 MB a stream slow in 10 of 12 runs (run 10).
LEVEL_RUNS = 3 * RUNS
# Re-measures running whose fastest run fails to fall that settle a size over its line:
# npu1's slow Copy level at 2 MB stalls through one (run 13), a ~20%-low rate stored in
# ~3.6% of first stores at one, ~0.1% at two (rev-b 129b).
STALLS = 2
# A size this far off the line the others make, as a share of the line's rise across the sizes, is off it.
OFF_LINE = 0.1
# How many times sizes off the line are measured again before the curve is refused: once
# each of a curve's four sizes, the bend kept alike and up to three slow runs past it.
AGAIN = 4
# A size under the line measured again within this share of its latency is the curve's own:
# npu2's GEMV reads bend under the line at 2 MB alike each time (236.3, 237.1, 236.8 us).
# One over it never is: npu1's Copy at 2 MB a stream read slow alike twice (3237.6, 3193.9 us)
# where its fast runs sit on the line (1222.2 us).
AGREE = 0.02
# A stored figure a new curve moves by more than this share is not replaced unless asked,
# and two passes apart by more do not agree:
# npu2's re-measures moved its figures 5% at most, host 203's slow runs 34-191%.
MOVED = 0.15
# Passes a store with nothing kept to vouch for it (a first, or --replace) measures,
# stored once two agree: npu1's run 13 disagreed in a second pass that sat on a
# steady slow level (GEMV at 6 streams, 512 KB at 363-370 us against 284-301).
PASSES = 3


class OffLine(RuntimeError):
    """A curve's size stayed off the line its others make, measured again and again."""


def off_line(
    moved: Sequence[float], latencies: Sequence[float], alike: Collection[int] = ()
) -> int | None:
    """Return the size whose latency is off the line the other sizes make, or is no latency at all; None where every size is on it.

    A latency of zero or less is no measurement: its size is off. Else the
    line is fitted to every size but one, the one whose leaving out fits
    the rest best, so one far-off latency does not drag the line toward
    itself; a size's distance from it, either side, is a share of the
    line's rise across the sizes, which the slope is read from, and the
    one furthest from it, where more than ``OFF_LINE``, is off. A size of
    ``alike`` is never named: it measured alike again, the curve's own
    shape, and a slow size behind it is found past it.

    Args:
        moved: The bytes a stream moves at each size; four or more.
        latencies: The latency at each, in any one unit.
        alike: Sizes measured alike again (``_per_stream``).
    """
    for k, t in enumerate(latencies):
        if t <= 0 and k not in alike:
            return k
    span = max(moved) - min(moved)
    best: tuple[float, list[float]] | None = None
    for k in range(len(moved)):
        rest = [i for i in range(len(moved)) if i != k]
        slope, intercept = np.polyfit(
            [moved[i] for i in rest], [latencies[i] for i in rest], 1
        )
        rise = slope * span
        off = [
            abs(t - (slope * m + intercept)) / rise if rise > 0 else math.inf
            for m, t in zip(moved, latencies)
        ]
        fit = max(off[i] for i in rest)
        if best is None or fit < best[0]:
            best = (fit, off)
    assert best is not None, "four or more sizes"
    _, off = best
    named = [i for i in range(len(moved)) if i not in alike]
    if not named:
        return None
    worst = max(named, key=lambda i: off[i])
    return worst if off[worst] > OFF_LINE else None


@dataclasses.dataclass
class Curve:
    """One design's timed runs at each of its sizes, fitted through each size's fastest.

    A dispatch running past about a millisecond flips between a fast mode and
    slow levels about 1 ms apart from one run to the next, the same binary
    throughout (npu1 and npu2): a slow run is no DDR rate, and the median of
    a few can land on one, so a size's latency is its fastest run's.

    Attributes:
        moved: The bytes a stream moves at each size.
        runs: Each size's timed runs' latencies (us), in the order measured.
        alike: Sizes under the line the others make that measured alike
            again (``add``): the curve's own bend, never named off it.
        settled: Sizes over their line whose fastest run failed to fall
            ``STALLS`` re-measures running (``add``): the curve's own shape,
            never measured again for it.
        stalls: Each size over its line, the re-measures running whose
            fastest run failed to fall.
    """

    moved: Sequence[int]
    runs: list[list[float]]
    alike: set[int] = dataclasses.field(default_factory=set)
    settled: set[int] = dataclasses.field(default_factory=set)
    stalls: dict[int, int] = dataclasses.field(default_factory=dict)

    @property
    def latencies(self) -> list[float]:
        """Each size's fastest run (us)."""
        return [min(r) for r in self.runs]

    def over(self, k: int) -> float:
        """Return how far size ``k``'s fastest run sits over the line the other sizes make, those not kept alike, as a share of that line's rise across the sizes.

        Negative under it; -inf where fewer than two sizes make the line or
        it does not rise.
        """
        rest = [i for i in range(len(self.moved)) if i != k and i not in self.alike]
        if len(rest) < 2:
            return -math.inf
        line = np.polyfit(
            [self.moved[i] for i in rest], [self.latencies[i] for i in rest], 1
        )
        rise = line[0] * (max(self.moved) - min(self.moved))
        if rise <= 0:
            return -math.inf
        return float((self.latencies[k] - np.polyval(line, self.moved[k])) / rise)

    def above(self) -> int | None:
        """Return the size furthest ``over`` its line of the others, by more than ``OFF_LINE``; None where none is.

        Never a size kept alike or settled. ``off_line`` fits the line that leaves out the
        size it fits worst without, so a slow 2 MB point (npu1's 1464 us where
        the others put 1166) can pass as 1 MB's small dip; over its own line
        of the others it is 28%.
        """
        over = {
            k: self.over(k)
            for k in range(len(self.moved))
            if k not in self.alike and k not in self.settled
        }
        k = max(over, key=over.__getitem__, default=None)
        return k if k is not None and over[k] > OFF_LINE else None

    def off(self) -> int | None:
        """Return the size off the line the others make (``off_line``), or None."""
        return off_line(self.moved, self.latencies, self.alike)

    def suspect(self) -> int | None:
        """Return the size to measure again: one ``off``, else one ``above`` its line of the others, or None.

        Over its line alone, a size is measured again but never refuses the
        curve: npu2's 8-stream read sits 15% over at 2 MB run after run
        (375.0 us, its 256 KB raised by the dispatch floor), its own shape.
        """
        k = self.off()
        return k if k is not None else self.above()

    def add(self, k: int, runs: Sequence[float]) -> bool:
        """Add ``runs``, size ``k`` measured again; return whether it is kept alike, the curve's own.

        Kept where its fastest was under the line the other sizes make and
        ``runs``' fastest is within ``AGREE`` of it: a bend. A size over the
        line is never kept so, however alike: a slow level repeats. Over
        it, a size whose fastest run failed to fall by more than ``AGREE``
        ``STALLS`` re-measures running is settled (``settled``): npu2's
        8-stream read at 2 MB sits 15% over its line run after run, its
        256 KB raised by the dispatch floor; npu1's slow Copy level stalls
        once (2025.5 us, then nothing faster in three) before its fast run.

        Args:
            k: The size measured again.
            runs: Its new timed runs' latencies (us).
        """
        was = min(self.runs[k])
        over = self.over(k)
        self.runs[k].extend(runs)
        if 0 < was and over < 0 and abs(min(runs) - was) <= AGREE * was:
            self.alike.add(k)
        if 0 < was and over > 0:
            stalled = min(runs) >= (1 - AGREE) * was
            self.stalls[k] = self.stalls.get(k, 0) + 1 if stalled else 0
            if self.stalls[k] >= STALLS:
                self.settled.add(k)
        return k in self.alike

    def rate(self, hz: float) -> float:
        """Return the bytes a stream moves a cycle at ``hz``: the inverse slope of the latencies over ``moved``.

        Raises:
            ValueError: A size is off the line the others make (``off``);
                names the latencies.
        """
        k = self.off()
        if k is not None:
            raise ValueError(
                f"latencies (us) {[round(t, 1) for t in self.latencies]} at "
                f"{list(self.moved)} B: {self.moved[k]} B stays off the line the "
                f"others make (more than {OFF_LINE:.0%})"
            )
        slope, _ = np.polyfit(self.moved, [t * 1e-6 for t in self.latencies], 1)
        return 1 / slope / hz


def _runs_us(
    op: Operator, log: Callable[[str], object], count: int = RUNS
) -> list[float]:
    """Return ``count`` separate timed runs' dispatch latencies of ``op`` in microseconds, each checked against its reference first.

    Each run's dispatch median (``time_call``'s "Dispatch latency", submit
    to completion): its fixed per-dispatch overhead falls in the slope's
    intercept, and no separately timed empty dispatch's median is taken
    from it, as the "Latency" figure takes one. A run whose median timed
    call waited for a CPU more than ``CPU_WAIT_US`` (``time_call``'s "CPU
    wait": another process on the host) is timed again, as a tune's timing
    refuses one.

    Raises:
        RuntimeError: An output differs from its operator's reference.
        CpuWaitRefused: The host kept the run waiting for a CPU
            ``CPU_WAIT_TRIES`` times.
    """
    runs: list[float] = []
    refused: list[str] = []
    while len(runs) < count:
        timed: dict[str, float] = {}
        errors = run_test(
            op,
            vectors(op),
            tolerance=op.tolerance(),
            timed_iters=TIMED_ITERS,
            record=timed.__setitem__,
        )
        if errors:
            raise RuntimeError(
                f"{op!r}: {', '.join(f'{n}: {v.detail}' for n, v in errors.items())}"
            )
        waited = timed.get("CPU wait")
        if waited is not None and waited > CPU_WAIT_US:
            refused.append(f"{waited:.0f} us a call")
            log(f"  waited {waited:.0f} us a call for a CPU: timed again")
            if len(refused) == CPU_WAIT_TRIES:
                raise CpuWaitRefused(
                    f"{op!r}: the host kept each of {CPU_WAIT_TRIES} runs waiting "
                    f"for a CPU ({', '.join(refused)}); measure with it otherwise "
                    f"idle"
                )
            continue
        runs.append(timed["Dispatch latency"])
    return runs


def _per_stream(
    ops: Sequence[Operator], moved: Sequence[int], hz: float, log: Callable
) -> tuple[float, list[float]]:
    """Return the bytes a stream moves a cycle, the inverse slope of ``ops``' latencies over the bytes ``moved`` a stream, each, and the latencies (us) it is fitted to.

    Each size's latency the fastest of its runs (``Curve``); a size off the
    line the others make (``off_line``) is measured again, its runs added,
    up to ``AGAIN`` times in all. One under the line that measures alike
    again is the curve's own bend and kept (``Curve.add``); the other sizes
    are checked again past it, as a bend further off the line can hide a
    slow run.

    Raises:
        RuntimeError: An output differs from its operator's reference, or a
            size stays off the line, measured again ``AGAIN`` times, or reads
            no latency.
        CpuWaitRefused: The host kept a run waiting for a CPU, again and
            again.
    """
    curve = Curve(moved, [_runs_us(op, log) for op in ops])
    for _ in range(AGAIN):
        k = curve.suspect()
        if k is None:
            break
        log(
            f"  latencies (us) {[round(t, 1) for t in curve.latencies]} at {list(moved)} B: "
            f"{moved[k]} B off the line (runs {[round(t, 1) for t in curve.runs[k]]}), "
            f"measured again"
        )
        count = LEVEL_RUNS if curve.over(k) > 0 else RUNS
        if curve.add(k, _runs_us(ops[k], log, count)):
            log(
                f"  {moved[k]} B alike again ({curve.latencies[k]:.1f} us): the curve's own"
            )
    try:
        rate = curve.rate(hz)
    except ValueError as e:
        raise OffLine(f"{ops[0]!r}: {e} after {AGAIN} more measurements") from e
    log(f"  latencies (us) {[round(t, 1) for t in curve.latencies]} at {list(moved)} B")
    return rate, curve.latencies


def read_gemv(rows: int, columns: int, channels: int, device) -> GEMV:
    """Return a weight-bound GEMV, resolved, reading ``rows`` of ``A`` a lane at the widest width up to ``columns`` the shim's DMAs admit.

    Args:
        rows: A's rows each lane reads, ``READ_K`` long.
        columns: The columns asked for.
        channels: The lanes a column.
        device: The device it resolves for.
    """
    while True:
        try:
            return GEMV(
                M=rows * columns * channels,
                K=READ_K,
                feed_b=True,
                num_aie_columns=columns,
                num_channels=channels,
            ).resolved(device)
        except Unresolvable:
            columns -= 1


def read_gemvs(device, log: Callable[[str], object] = print) -> dict[int, list[GEMV]]:
    """Return, by the streams each places, the weight-bound GEMVs each of ``READ_WIDTHS`` places on ``device``, one at each of ``READ_ROWS``.

    A width is placed as ``read_gemv`` places it, the widest up to the
    columns asked, so a count is the one it ran, never the one asked for.
    One whose sizes place at other widths, or that places a count another
    already placed, is skipped and logged.

    Args:
        device: The device they resolve for.
        log: Called with each width skipped.
    """
    out: dict[int, list[GEMV]] = {}
    for columns, channels in READ_WIDTHS:
        ops = [read_gemv(r, columns, channels, device) for r in READ_ROWS]
        widths = sorted({(op.num_aie_columns, op.num_channels) for op in ops})
        if len(widths) > 1:
            log(
                f"GEMV {columns}x{channels} reading: skipped, its sizes place at "
                f"{', '.join(f'{c}x{n}' for c, n in widths)}"
            )
            continue
        ((placed, lanes),) = widths
        if placed * lanes in out:
            log(
                f"GEMV {columns}x{channels} reading: skipped, placed at "
                f"{placed}x{lanes}, whose {placed * lanes} streams are measured"
            )
            continue
        out[placed * lanes] = ops
    return out


def step_bytes(call: Timed, fused: Sequence[Fusion] = ()) -> list[tuple[float, float]]:
    """Return the bytes each step of ``call`` reads from DDR and writes to it, weighted over its points.

    Each operand's entries valid at a point (``Handle.valid_nbytes``), or,
    fewer, those its walk visits where its step walks the buffer
    (``Operand.views``: a copy's row of a table) or the rows a per-call
    gather names of its table (``Step.gather``), once, but where it stays
    on chip: an input a fusion of ``fused`` feeds on chip (an edge but a
    ``DDR`` one) or from another member's fill (``Fusion.inflows``), or a
    configuration keeps (``Operator.resident``), and an output a fusion
    feeds on chip and does not keep for the host (``Fusion.kept``). The
    least the step moves: a re-read (``flm.ProjectionGEMM``'s ``A``, once
    per column block) or a transfer past the bound (``GEMM`` bounds its
    compute, not its DMA) moves more.

    Args:
        call: The call, as a profile builds it (``Timed.under``).
        fused: Its fusions, as the profile builds them.
    """
    unread = {
        (s, name)
        for s, step in enumerate(call.recording.steps)
        for name, *_ in step.op.resident
    }
    unwritten = set()
    for fusion in fused:
        for e in fusion.edges:
            if e.kind is not EdgeKind.DDR:
                unread.add((e.consumer, e.input))
                if (e.producer, e.output) not in fusion.kept:
                    unwritten.add((e.producer, e.output))
        unread.update((reader, name) for _, _, reader, name, _ in fusion.inflows)
    out = []
    for s, step in enumerate(call.recording.steps):
        gathered = step.gather
        # A gather's table is its first input (as the reference reads it).
        table = (
            None if gathered is None or step.inputs[0] is gathered else step.inputs[0]
        )
        operands = list(zip(step.slots, step.op.buffers))
        visited: list[float] = []
        for h, b in operands:
            elements = sum(math.prod(concrete(t.sizes, t)) for t in b.views)
            visited.append(elements * bfp.itemsize(h.dtype) if b.views else math.inf)
        read = written = 0.0
        for point in call.points or [Point(1.0, {})]:
            values = {
                **dict.fromkeys(call.recording.addresses, 0),
                **call.values,
                **point.values,
            }
            for (h, b), most in zip(operands, visited):
                if h is table and gathered is not None:
                    rows = gathered.valid_nbytes(values) // bfp.itemsize(gathered.dtype)
                    most = min(most, rows * h.nbytes // h.shape[0])
                moved = point.weight * min(h.valid_nbytes(values), most)
                if b.fills and (s, b.name) not in unread:
                    read += moved
                if b.drains and (s, b.name) not in unwritten:
                    written += moved
        out.append((read, written))
    return out


@dataclasses.dataclass
class Ceiling:
    """A device's measured DDR rates, each the bytes a stream moves a core cycle.

    Attributes:
        core_mhz: The clock the cycles count (the runtime's ``core_mhz``).
        mixed: Against the streams running at once, half reading and half
            writing.
        objects: Against an object's elements, at ``OBJECT_CHANNELS``
            pass-throughs.
        read: Against the streams running at once, all reading (a GEMV lane
            each), by the count each width placed (``read_gemvs``).
        latencies: Each rate's latencies (us) at its sizes, by field and key,
            as measured; a stored ceiling keeps none.
    """

    core_mhz: float
    mixed: dict[int, float]
    objects: dict[int, float]
    read: dict[int, float]
    latencies: dict[str, dict[int, list[float]]] = dataclasses.field(
        default_factory=dict, compare=False
    )

    @classmethod
    def measure(cls, device, log: Callable[[str], object] = print) -> Ceiling:
        """Return ``device``'s ceiling, measured on it (the attached NPU, bound as current).

        Args:
            device: The device.
            log: Called with each figure as it is measured.
        """
        core_mhz = float(aie_utils.DefaultNPURuntime.core_mhz)
        hz = core_mhz * 1e6
        item = np.dtype(bfloat16).itemsize
        mixed, objects, read = {}, {}, {}
        latencies: dict[str, dict[int, list[float]]] = {f: {} for f in FIELDS}
        for channels, tile in dict.fromkeys(
            [(c, 4096) for c in CHANNELS] + [(OBJECT_CHANNELS, t) for t in OBJECTS]
        ):
            ops = [
                Copy(
                    input_buffer_size=channels * n,
                    num_channels=channels,
                    tile_size=tile,
                ).resolved(device)
                for n in PER_STREAM
            ]
            rate, timed = _per_stream(ops, [n * item for n in PER_STREAM], hz, log)
            log(f"Copy, {channels} channels, objects of {tile}: {rate:.3f}")
            if tile == 4096:
                mixed[2 * channels] = rate
                latencies["mixed"][2 * channels] = timed
            if channels == OBJECT_CHANNELS:
                objects[tile] = rate
                latencies["objects"][tile] = timed
        for streams, ops in read_gemvs(device, log).items():
            read[streams], latencies["read"][streams] = _per_stream(
                ops, [r * READ_K * item for r in READ_ROWS], hz, log
            )
            log(f"GEMV, {streams} streams reading: {read[streams]:.3f}")
        return cls(core_mhz, mixed, objects, read, latencies)

    @classmethod
    def stored(cls, device: str, directory: Path = REFITS) -> Ceiling | None:
        """Return ``device``'s ceiling on the attached part in its present power mode, as the cost store keeps it.

        None where it is not measured on that part in that mode, it was
        measured at another core clock than the runtime's, or no part can be
        read (no XRT).
        """
        runtime = aie_utils.DefaultNPURuntime
        if runtime is None:
            return None
        ceiling = cls.kept(device, directory)
        if ceiling is None or ceiling.core_mhz != float(runtime.core_mhz):
            return None
        return ceiling

    @classmethod
    def kept(cls, device: str, directory: Path = REFITS) -> Ceiling | None:
        """Return ``device``'s ceiling on the attached part in its present power mode, as the cost store keeps it.

        At the clock it was measured at, whatever the runtime's: it opens no
        NPU runtime. None where it is not measured on that part in that
        mode, or no part can be read (no ``xrt-smi``).
        """
        model = CostModel.load(device, directory)
        if model is None or not model.ddr:
            return None
        try:
            report = platform()
        except (OSError, subprocess.CalledProcessError, RuntimeError):
            return None
        kept = model.ddr.get(report["Name"], {}).get(report["Power Mode"])
        return None if kept is None else cls.from_json(kept)

    @classmethod
    def from_json(cls, data: Mapping) -> Ceiling:
        """Return the ceiling ``as_json`` wrote."""
        return cls(
            float(data["core_mhz"]),
            *({int(k): float(v) for k, v in data[f].items()} for f in FIELDS),
        )

    def as_json(self) -> dict:
        """Return this ceiling as the cost store keeps it."""
        return {
            "core_mhz": self.core_mhz,
            **{f: {str(k): v for k, v in vars(self)[f].items()} for f in FIELDS},
        }

    def moved(self, stored: Ceiling) -> list[str]:
        """Return each figure of ``stored`` this one moves by more than ``MOVED``, or no longer has, or that is no rate (zero or less), one line each.

        Args:
            stored: The figures kept for the same part and power mode.
        """
        out = []
        for field in FIELDS:
            now = vars(self)[field]
            for k, was in vars(stored)[field].items():
                if was <= 0:
                    out.append(f"{field} {k}: {was:.3f} stored, no rate")
                elif k not in now:
                    out.append(f"{field} {k}: {was:.3f} stored, not measured now")
                elif abs(now[k] / was - 1) > MOVED:
                    out.append(
                        f"{field} {k}: {was:.3f} stored, {now[k]:.3f} now "
                        f"({100 * (now[k] / was - 1):+.0f}%)"
                    )
        return out

    @classmethod
    def agreed(cls, passes: Sequence[Ceiling | None]) -> Ceiling | None:
        """Return the fastest of ``passes`` another one agrees with, to store where no kept curve vouches for them; None where no two agree.

        Two agree where neither moves a figure of the other by more than
        ``MOVED`` (``moved``). A pass that refused (None: a size stayed off
        its line) agrees with none. Passes are never merged: each guards the
        other against a state the device shifted into partway (npu1's run 13:
        a second pass on a steady slow level read GEMV's 6 streams 16% high).
        Agreeing passes can still differ by a slow level within ``MOVED``, so
        the whole pass with the lowest geometric mean latency over every
        size of every curve is kept, as a size keeps its fastest run
        (``Curve``): each size weighs alike, so a slow level at the small
        sizes is not outweighed by the large ones' noise (npu1's run 16: a
        second pass slow at GEMV 6 streams' two small sizes read it 10% high).
        A pass with no latencies (as stored) ranks after every measured
        one; of equals, the latest is kept.

        Args:
            passes: The same curves measured one pass after another, on the
                same part, mode and clock.
        """
        agreeing = [
            ceiling
            for k, ceiling in enumerate(passes)
            if ceiling is not None
            and any(
                other is not None
                and not ceiling.moved(other)
                and not other.moved(ceiling)
                for j, other in enumerate(passes)
                if j != k
            )
        ]
        keys = []
        for k, ceiling in enumerate(agreeing):
            logs = [
                math.log(t)
                for curves in ceiling.latencies.values()
                for timed in curves.values()
                for t in timed
            ]
            keys.append((not logs, sum(logs) / len(logs) if logs else 0.0, -k))
        if not agreeing:
            return None
        return agreeing[min(range(len(agreeing)), key=keys.__getitem__)]

    def peaks(self) -> tuple[float, float]:
        """Return the most bytes a cycle the device was measured moving in all, reading and reading and writing together.

        Each curve's best: its streams times each one's rate, at the count
        that moves the most (``read``'s, then ``mixed``'s).
        """
        return (
            max(n * rate for n, rate in self.read.items()),
            max(n * rate for n, rate in self.mixed.items()),
        )

    def floor_us(self, read: float, written: float) -> float:
        """Return the least microseconds moving ``read`` bytes from DDR and ``written`` to it takes at ``peaks``.

        A floor only as far as the curves reach: no stream count or mix of
        reads and writes they did not measure is known to be faster.
        """
        reading, mixed = self.peaks()
        return max(read / reading, (read + written) / mixed) / self.core_mhz


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog="Run it with the host otherwise idle: nothing else on its CPUs or "
        "its NPU (a timing refused for a busy CPU raises CpuWaitRefused).",
    )
    parser.add_argument(
        "--replace",
        action="store_true",
        help=f"store the curves though they move a stored figure by more than "
        f"{100 * MOVED:.0f}%% (Ceiling.moved), once two of up to {PASSES} passes "
        f"agree (Ceiling.agreed)",
    )
    args = parser.parse_args()
    device = require_device()
    name = device.name
    report = platform()
    part, mode = report["Name"], report["Power Mode"]
    model = CostModel.load(name) or CostModel()
    kept = model.ddr.get(part, {}).get(mode)
    first = kept is None or args.replace
    passes: list[Ceiling | None] = []
    for n in range(PASSES if first else 1):
        state = platform()
        print(
            f"pass {n + 1}: {state['Name']}, power mode {state['Power Mode']}, core "
            f"clock {float(aie_utils.DefaultNPURuntime.core_mhz):.0f} MHz"
        )
        try:
            passes.append(Ceiling.measure(device))
        except OffLine as e:
            if not first:
                raise
            print(f"pass {n + 1} refused: {e}")
            passes.append(None)
        if first and Ceiling.agreed(passes) is not None:
            break
    ceiling = Ceiling.agreed(passes) if first else passes[0]
    if ceiling is None:
        apart = [
            f"passes {i + 1} and {j + 1}: "
            + (
                "one refused"
                if passes[i] is None or passes[j] is None
                else "; ".join(passes[j].moved(passes[i]))
            )
            for i in range(len(passes))
            for j in range(i + 1, len(passes))
        ]
        raise SystemExit(
            f"not stored: {part} ({mode}): no two of {len(passes)} passes agree "
            f"within {MOVED:.0%} (the first of each pair read as stored):\n  "
            + "\n  ".join(apart)
            + "\nmeasure again with the host idle"
        )
    if first:
        stored = next(i for i, p in enumerate(passes) if p is ceiling)
        print(f"pass {stored + 1} of {len(passes)}: the fastest agreeing pass")
    for field in FIELDS:
        curve = ", ".join(f"{k}: {v:.2f}" for k, v in vars(ceiling)[field].items())
        print(
            f"{part} ({mode}) {field}, bytes a stream a cycle at {ceiling.core_mhz:.0f} MHz: {curve}"
        )
    moved = [] if kept is None else ceiling.moved(Ceiling.from_json(kept))
    if moved and not args.replace:
        raise SystemExit(
            f"not stored: the curves move what {part} ({mode}) keeps:\n  "
            + "\n  ".join(moved)
            + "\nmeasure again with the host idle, or pass --replace to store them"
        )
    model.ddr.setdefault(part, {})[mode] = ceiling.as_json()
    print(f"wrote {model.save(name)}")


if __name__ == "__main__":
    main()
