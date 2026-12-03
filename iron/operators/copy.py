# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""A copy between two views: ``Copy(k, keys[i][:, pos])``."""

import dataclasses
import functools
from collections.abc import Mapping, Sequence
from math import gcd, isqrt, prod
from typing import Any, ClassVar

import numpy as np
from aie.dialects.aie import DMAChannelDir, WireBundle
from aie.dialects.aiex import release_bd_ids, reserve_bd_ids, shim_dims
from aie.helpers.taplib import Affine, TensorAccessPattern
from aie.iron import (
    DmaEndpoint,
    ExternalFunction,
    Flow,
    FlowEndpoint,
    In,
    Out,
    PacketFlow,
    Worker,
)
from aie.iron.device import Device, Tile
from aie.iron.kernels import datamovement
from aie.utils.compile.jit.params import divisors, param, per_call, tunable, widths
from aie.utils.verify import Tolerance
from ml_dtypes import bfloat16

from iron.common import Built, Operand, Operator, Rtp, Unresolvable
from iron.common.declare.operand import DescriptorRefused, concrete
from iron.common.declare.value import Value
from iron.common.testing import Case, Testing

# kDDRAIEAddrOffset (TxnEncoding.h)
APERTURE = 0x80000000

LENGTHS = """
#include <stdint.h>

extern "C" void gather_lengths(uint32_t *lengths, int32_t valid) {
    for (int r = 0; r < ROWS; r++)
        lengths[r] = r < valid ? ROW_WORDS : PAD_WORDS;
}
"""


def _control_header(beats: int, address: int) -> int:
    """Build a control packet that writes ``beats + 1`` words from ``address``.

    Odd parity.
    """
    header = (beats << 20) | address
    return header | ((1 ^ (bin(header).count("1") & 1)) << 31)


@dataclasses.dataclass(frozen=True, kw_only=True)
class _GatherBuilt(Built):
    """Gather's build.

    With the control routes ``sequence()`` fills and the feed endpoints it
    waits on.
    """

    controls: list[PacketFlow]
    pushes: list[FlowEndpoint]


class Gather(Operator):
    """``Copy(table[ids])`` with ``ids`` per call: the rows a call names.

    Moved through ``feeds`` pairs of shims; a row past a bound moves
    ``pad_bytes`` instead, a descriptor's minimum 16-byte unit.
    """

    test = Testing(
        [
            Case(dict(rows=64, table_rows=1024, row=256), id="four_pairs"),
            Case(dict(rows=15, table_rows=1024, row=256), id="short_last_batch"),
            Case(
                dict(rows=16, table_rows=64, row=64, dtype=np.float32),
                id="float32",
                lower=True,
            ),
            # A table no larger than the rows, so its bytes are the ones moved.
            Case(
                dict(rows=2048, table_rows=2048, row=2048),
                id="bench_prompt_chunk",
                bench=True,
            ),
        ]
    )

    chain: ClassVar[int] = 8
    programs_shims: ClassVar[bool] = True
    # Measured: a fifth pair of shims would gain little over four.
    max_feeds: ClassVar[int] = 4
    control_id: ClassVar[int] = 29
    bd_base: ClassVar[int] = 0x1D000
    # MM2S 1's control register; its task queue is the next word.
    mm2s_1_control: ClassVar[int] = 0x1D218
    # BD words 3 to 6 as the compiler writes a linear shim BD.
    bd_tail: ClassVar[tuple[int, ...]] = (0, 0xC0000000, 0x2000000, 0)
    valid: ClassVar[int] = 1 << 25
    use_next: ClassVar[int] = 1 << 26
    aiecc_flags: ClassVar[tuple[str, ...]] = ("--reclaim-runtime-bds",)
    pad_bytes: ClassVar[int] = 16

    rows: int = param()
    table_rows: int = param()
    row: int = param()
    dtype: Any = param(default=bfloat16, repr=False)
    words: int = param(
        derive=lambda op: 20 * op.chain
        + 6 * op.rows
        + 3 * len(op.batches)
        + (3 if op.rows % op.chain else 0),
        repr=False,
    )
    feeds: int = tunable(domain=widths)

    table = In(table_rows, row, dtype=dtype)
    control = In(words, dtype=np.uint32)
    y = Out(rows, row, dtype=dtype, obj_shape=(row,), per=(feeds,))
    valid_rows = per_call(bounds=rows)
    # Per feed, the 16-byte units it drains under a bound.
    drained0 = per_call(derive=lambda op: op.drained(0))
    drained1 = per_call(derive=lambda op: op.drained(1))
    drained2 = per_call(derive=lambda op: op.drained(2))
    drained3 = per_call(derive=lambda op: op.drained(3))

    @property
    def batches(self) -> list[int]:
        """The rows of each batch, ``chain`` at most."""
        return [min(self.chain, self.rows - r) for r in range(0, self.rows, self.chain)]

    @property
    def runs(self) -> list[range]:
        """Per feed, the batches it streams: a run of whole pairs."""
        n = len(self.batches)
        pairs = -(-n // 2)
        bounds = [2 * (k * pairs // self.feeds) for k in range(self.feeds + 1)]
        return [range(a, min(b, n)) for a, b in zip(bounds, bounds[1:])]

    def drained(self, feed: int) -> int:
        """Return the 16-byte units feed ``feed`` drains.

        With ``valid_rows`` rows valid.
        """
        valid = self.valid_rows
        if feed >= self.feeds:
            return 0
        run = self.runs[feed]
        first = run.start * self.chain
        count = min(run.stop * self.chain, self.rows) - first
        kept = min(max(valid - first, 0), count)
        row_bytes = self.row * np.dtype(self.dtype).itemsize
        return (kept * row_bytes + (count - kept) * self.pad_bytes) // 16

    def validate(self) -> None:
        if self.rows < 1:
            raise ValueError(f"Gather: rows ({self.rows}) must be at least 1")
        if self.row * np.dtype(self.dtype).itemsize % 4:
            raise ValueError(
                f"Gather: a row of {self.row} {np.dtype(self.dtype).name} is not whole "
                f"32-bit words, which a descriptor's length counts"
            )

    def resolve(self, dev):
        pairs = -(-len(self.batches) // 2)
        feeds = self.feeds
        if feeds is None:
            feeds = min(self.max_feeds, dev.cols // 2, pairs)
        if not 1 <= feeds <= dev.cols // 2:
            raise Unresolvable(
                f"Gather: a gather feeds from 1 to {dev.cols // 2} pairs of shim "
                f"columns on a device of {dev.cols}, not {feeds}"
            )
        return self.replace(feeds=feeds)

    def compatible(self) -> None:
        if (
            "valid_rows" in self.bound_extents
            and self.row * np.dtype(self.dtype).itemsize % 16
        ):
            raise Unresolvable(
                f"Gather: a row of {self.row} {np.dtype(self.dtype).name} is not whole "
                f"16-byte units, which a bounded drain's length counts"
            )
        pairs = -(-len(self.batches) // 2)
        if self.feeds > pairs:
            raise Unresolvable(
                f"Gather: {self.rows} rows are {pairs} pairs of batches of {self.chain}, "
                f"and a feed streams whole pairs, so {self.feeds} feeds leave "
                f"{self.feeds - pairs} idle"
            )

    def ops(self) -> int:
        return 0  # a data mover: its figure is bandwidth

    def extent_unit(self, buffer: str) -> int:
        return 0  # a bound shortens y's drains by the drained words, not by tiles

    def build(self) -> Built:
        shims = [(Tile(2 * k, 0), Tile(2 * k + 1, 0)) for k in range(self.feeds)]
        drains = [DmaEndpoint(drain, DMAChannelDir.S2MM, 0) for _, drain in shims]
        self.y.pin(drains)
        # Per feed, the control packets from the drain shim into the feed
        # shim's TileControl.
        controls = [
            PacketFlow(
                Gather.control_id - k,
                drain,
                feed,
                dst_port=WireBundle.TileControl,
                # An explicit False drops the header TileControl reads: the run hangs.
                keep_pkt_header=True,
            )
            for k, (feed, drain) in enumerate(shims)
        ]
        feeds = [
            Flow(feed, drain, src_channel=1, dst_channel=0) for feed, drain in shims
        ]
        return _GatherBuilt(
            [*controls, *feeds, *drains],
            controls=controls,
            # The feed shim's MM2S 1, which runs the descriptors the packets push.
            pushes=[flow.endpoint(feed) for flow, (feed, _) in zip(feeds, shims)],
        )

    def sequence(self, rt) -> None:
        words = rt.data(self.control)
        controls, pushes = rt.built.controls, rt.built.pushes
        chain, batches, runs = self.chain, self.batches, self.runs
        # The descriptors the packets write, two sets of a chain on each feed
        # shim, kept from every other task a configuration it shares issues.
        for push in pushes:
            reserve_bd_ids(push.tile.op, list(range(2 * chain)))
        bounded = "valid_rows" in self.bound_extents
        unit = 16 // np.dtype(self.dtype).itemsize
        drained, pending = [], []
        for k, run in enumerate(runs):
            first = run.start * chain * self.row
            size = min(run.stop * chain, self.rows) * self.row - first
            drained.append(
                self.y.drain(
                    TensorAccessPattern(
                        (self.rows * self.row,), first, [1, 1, 1, size], [0, 0, 0, 1]
                    ),
                    lane=k,
                    wait=True,
                    managed=False,
                    length_parameter=self.value(f"drained{k}") if bounded else None,
                    length_unit=unit if bounded else None,
                )
            )
            # Every feed's preamble writes the same descriptors, from one copy.
            pending.append(
                [
                    controls[k].fill(
                        words,
                        tap=TensorAccessPattern(
                            (self.words,), 0, [4 * chain, 1, 1, 5], [5, 0, 0, 1]
                        ),
                        managed=False,
                    )
                ]
            )
        for i in range(max(len(run) for run in runs)):
            for k, run in enumerate(runs):
                if i >= len(run):
                    continue
                j = run[i]
                if i >= 2:
                    # MM2S 1 finished the feed's batch i - 2: its set and packets are free.
                    pushes[k].sync()
                    for task in pending[k][:-1]:
                        task.free()
                    pending[k] = pending[k][-1:]
                # A row's two packets, the push, and on a short last batch its end.
                packets = 2 * batches[j] + 1 + int(batches[j] < chain)
                pending[k].append(
                    controls[k].fill(
                        words,
                        tap=TensorAccessPattern(
                            (self.words,),
                            20 * chain + (6 * chain + 3) * j,
                            [packets, 1, 1, 3],
                            [3, 0, 0, 1],
                        ),
                        managed=False,
                    )
                )
        for k, run in enumerate(runs):
            for _ in run[-2:]:
                pushes[k].sync()
            for task in pending[k]:
                task.free()
        # Every feed's batches synced, the descriptors its packets wrote are
        # idle: another member's tasks in the phase may take them.
        for push in pushes:
            release_bd_ids(push.tile.op, list(range(2 * chain)))
        rt.await_tasks(drained)

    def lane_transfers(self, operand, dev):
        """Return ``y``'s lanes, a feed's own run of batches, as ``sequence`` moves them.

        The bound shortens the drain's length (``drainedN``, in 16-byte units), not
        which elements a lane starts from.
        """
        if operand is not self.y:
            return None
        bounded = "valid_rows" in self.bound_extents
        unit = 16 // np.dtype(self.dtype).itemsize
        out = []
        for k, run in enumerate(self.runs):
            first = run.start * self.chain * self.row
            size = min(run.stop * self.chain, self.rows) * self.row - first
            tap = TensorAccessPattern(
                (self.rows * self.row,), first, [1, 1, 1, size], [0, 0, 0, 1]
            )
            length_parameter = self.value(f"drained{k}") if bounded else None
            out.append((k, tap, length_parameter, unit if bounded else None))
        return out

    def word_source(self) -> "GatherWords":
        """Return the step writing row addresses into the template.

        For ids the device made.
        """
        return GatherWords(
            rows=self.rows,
            table_rows=self.table_rows,
            row_bytes=self.row * np.dtype(self.dtype).itemsize,
            words=self.words,
            bounded="valid_rows" in self.bound_extents,
        )

    @functools.cached_property
    def template(self) -> tuple[np.ndarray, np.ndarray]:
        """Return the control words with every row's address zero.

        And where each row's address-low word is (its length one before,
        its high word two after).
        """
        chain, words, slots = self.chain, [], []
        row_words = self.row * np.dtype(self.dtype).itemsize // 4
        for b in range(2 * chain):
            at = self.bd_base + 0x20 * b
            last = b % chain == chain - 1
            word7 = self.valid | (0 if last else self.use_next | ((b + 1) << 27))
            words += [_control_header(3, at), row_words, 0, 0, self.bd_tail[0]]
            words += [_control_header(3, at + 16), *self.bd_tail[1:], word7]
        for j, n in enumerate(self.batches):
            sets = (j % 2) * chain
            for k in range(n):
                at = self.bd_base + 0x20 * (sets + k)
                slots.append(len(words) + 2)
                words += [_control_header(1, at), row_words, 0]
                words += [_control_header(1, at + 8), 0, self.bd_tail[0]]
            if n < chain:
                # The batch's last descriptor ends the chain.
                at = self.bd_base + 0x20 * (sets + n - 1) + 24
                words += [_control_header(1, at), self.bd_tail[3], self.valid]
            words += [
                _control_header(1, self.mm2s_1_control),
                0xF00,
                (1 << 31) | sets,
            ]
        assert len(words) == self.words
        return np.array(words, dtype=np.uint32), np.array(slots)

    def control_words(
        self, ids: Sequence[int] | np.ndarray, address: int, valid: int | None = None
    ) -> np.ndarray:
        """Compute the control words gathering ``ids`` from a table at ``address``.

        Args:
            ids: Each row to gather, by table row index.
            address: The table's device address.
            valid: Rows past it move ``pad_bytes`` of the table's first row
                instead of their own; ``None`` moves every row.

        Raises:
            IndexError: An id is past the table, either way, or ``valid`` is
                outside ``[0, rows]``.
        """
        ids = np.asarray(ids).astype(np.int64)
        if ids.shape != (self.rows,):
            raise ValueError(
                f"Gather: a gather of {self.rows} rows takes {self.rows} ids, got {ids.shape}"
            )
        valid = self.rows if valid is None else int(valid)
        if not 0 <= valid <= self.rows:
            raise IndexError(f"Gather: {valid} valid rows of a gather of {self.rows}")
        ids = ids[:valid]
        n = self.table_rows
        if ((ids < -n) | (ids >= n)).any():
            raise IndexError(
                f"Gather: gathering {ids[(ids < -n) | (ids >= n)]} from {n} rows"
            )
        template, slots = self.template
        stride = self.row * np.dtype(self.dtype).itemsize
        rows = np.full(self.rows, address + APERTURE, dtype=np.uint64)
        rows[:valid] += ((ids % n) * stride).astype(np.uint64)
        words = template.copy()
        words[slots[valid:] - 1] = self.pad_bytes // 4
        words[slots] = (rows & np.uint64(0xFFFFFFFC)).astype(np.uint32)
        words[slots + 2] = ((rows >> np.uint64(32)) & np.uint64(0xFFFF)).astype(
            np.uint32
        )
        return words

    def addressed_inputs(
        self,
        addresses: Mapping[str, int],
        rng: np.random.Generator,
        values: Mapping[str, int],
    ) -> dict[str, np.ndarray]:
        ids = rng.integers(0, self.table_rows, self.rows)
        return {
            "control": self.control_words(
                ids, addresses["table"], values.get("valid_rows")
            )
        }

    def reference(self, table, control):
        """Return the rows of ``table`` that ``control`` names, read with the table at address 0.

        As ``addressed_inputs`` writes them at address 0.

        Raises:
            ValueError: An address is not a row of the table at address 0.
        """
        _, slots = self.template
        words = np.asarray(control).astype(np.uint64)
        at = (words[slots] | (words[slots + 2] << np.uint64(32))) - np.uint64(APERTURE)
        rows, apart = np.divmod(at, np.uint64(self.row * np.dtype(self.dtype).itemsize))
        if apart.any() or (rows >= self.table_rows).any():
            raise ValueError(
                f"Gather: control names addresses off the rows of a table at "
                f"address 0, as addressed_inputs writes them there: "
                f"{at[(apart != 0) | (rows >= self.table_rows)][:4]}"
            )
        return np.asarray(table).reshape(self.table_rows, self.row)[
            rows.astype(np.int64)
        ]

    def tolerance(self) -> Tolerance:
        return Tolerance.exact()


class GatherWords(Operator):
    """A ``Gather``'s control words for ids the device made, in a graph.

    Each id, clipped to the table, becomes its row's address words, split at
    ``low_bits``. Where ``bounded``, it also writes each row's length, capped
    past ``valid_rows``.
    """

    low_bits: ClassVar[int] = 29

    rows: int = param()
    table_rows: int = param(array=True)
    row_bytes: int = param(array=True)
    words: int = param()
    pairs: int = param(derive=lambda op: 2 * op.rows, repr=False, array=True)
    bounded: bool = param(default=False, array=True)
    # The words a call writes: the address pairs, then if bounded the lengths.
    record: int = param(
        derive=lambda op: op.pairs + (op.rows if op.bounded else 0), repr=False
    )

    ids = In(rows, dtype=np.int32, obj_shape=(rows,), depth=1)
    control = Out(words, dtype=np.uint32, obj_shape=(record,), depth=1)
    base_lo = per_call()
    base_hi = per_call()
    valid_rows = per_call(bounds=rows)
    valid = per_call(derive=lambda op: op.valid_rows)

    def ops(self) -> int:
        return 0

    def address_words(self, address: int) -> dict[str, int]:
        """``base_lo`` and ``base_hi`` for a table at ``address``."""
        return dict(
            base_lo=address & ((1 << self.low_bits) - 1),
            base_hi=address >> self.low_bits,
        )

    def build(self) -> Built:
        kernel = datamovement.row_addresses(
            self.rows,
            self.table_rows,
            self.row_bytes,
            low_bits=GatherWords.low_bits,
            aperture=APERTURE,
        )
        (ids,) = self.ids.fifos(self.ids.depth)
        lengths = lengths_kernel = None
        if self.bounded:
            lengths_ty = np.ndarray[(self.rows,), np.dtype[np.uint32]]
            pad = Gather.pad_bytes // 4
            lengths_kernel = ExternalFunction(
                "gather_lengths",
                source_string=LENGTHS,
                arg_types=[lengths_ty, np.int32],
                compile_flags=[
                    f"-DROWS={self.rows}",
                    f"-DROW_WORDS={self.row_bytes // 4}",
                    f"-DPAD_WORDS={pad}",
                ],
                symbol_prefix=(
                    f"gather_lengths_{self.rows}_{self.row_bytes // 4}_{pad}"
                ),
            )
            # A core has two output channels: a memtile joins its two records.
            (control_prod,) = self.control.fifos(self.control.depth)
            addresses, lengths = control_prod.join(
                [0, self.pairs],
                obj_types=[
                    np.ndarray[(self.pairs,), np.dtype[np.uint32]],
                    lengths_ty,
                ],
                depths=[1, 1],
            )
            addresses = addresses.prod()
        else:
            (addresses,) = self.control.fifos(self.control.depth)
        read = [self.base_lo, self.base_hi]
        rtp = Rtp(read + ([self.valid] if self.bounded else []))

        def core(ids, addresses, kernel, rtp, lengths, lengths_kernel):
            words = rtp.read()
            i, a = ids.acquire(1), addresses.acquire(1)
            kernel(i, a, words[self.base_lo], words[self.base_hi])
            ids.release(1)
            addresses.release(1)
            if lengths is not None:
                lengths_kernel(lengths.acquire(1), words[self.valid])
                lengths.release(1)

        worker = Worker(
            core,
            [
                ids,
                addresses,
                kernel,
                rtp,
                None if lengths is None else lengths.prod(),
                lengths_kernel,
            ],
        )
        return Built([worker], [rtp])

    def sequence(self, rt) -> None:
        tg = rt.task_group()
        self.ids.fill(group=tg)
        for tap in self.taps():
            self.control.drain(tap, group=tg, wait=True)
        rt.finish(tg)

    def taps(self) -> list[TensorAccessPattern]:
        """Return where the rows' address words go in ``control``, in row order.

        Then if ``bounded`` their lengths, the word before each address.
        """
        chain, at = Gather.chain, 20 * Gather.chain + 2
        full, short = divmod(self.rows, chain)
        taps = []
        for start, width in [(at, 2)] + ([(at - 1, 1)] if self.bounded else []):
            if full:
                taps.append(
                    TensorAccessPattern(
                        (self.words,),
                        start,
                        [1, full, chain, width],
                        [0, 6 * chain + 3, 6, 2],
                    )
                )
            if short:
                taps.append(
                    TensorAccessPattern(
                        (self.words,),
                        start + (6 * chain + 3) * full,
                        [1, 1, short, width],
                        [0, 0, 6, 2],
                    )
                )
        return taps

    def tolerance(self) -> Tolerance:
        return Tolerance.exact()


def _into_slot(slot, seq=128, num_channels=1) -> dict[str, Any]:
    """Kwargs scattering an (8, 64) block into slot ``slot`` of an (8, seq, 64) one."""
    return dict(
        src=TensorAccessPattern.full((8, 64)),
        dst=TensorAccessPattern.full((8, seq, 64))[:, slot],
        input_buffer_size=8 * 64,
        output_buffer_size=8 * seq * 64,
        num_channels=num_channels,
    )


def _by_head(num_channels: int) -> dict[str, Any]:
    """Kwargs reading a (16, 4, 64) buffer head by head into a flat one."""
    return dict(
        src=TensorAccessPattern.full((16, 4, 64)).permute((1, 0, 2)),
        dst=TensorAccessPattern.full((16 * 4 * 64,)),
        input_buffer_size=16 * 4 * 64,
        num_channels=num_channels,
    )


class Copy(Operator):
    """A copy between two views, gathered by ``src`` and scattered by ``dst``.

    Through ``num_channels`` memtile pass-throughs, split on the innermost
    run every pattern holds whole. A ``tile_size`` short of a descriptor
    never completes it, and the drain hangs (ERT_CMD_STATE_TIMEOUT).
    """

    accept_views = (("src", "in_offset"), ("dst", "out_offset"))
    copies_views = True

    test = Testing(
        [
            Case(dict(input_buffer_size=1024), id="contiguous"),
            Case(
                dict(input_buffer_size=1024, dtype=np.float32), id="float32", lower=True
            ),
            Case(dict(input_buffer_size=1024, num_channels=2), id="two_channels"),
            Case(dict(input_buffer_size=1024, tile_size=256), id="chunked_transfer"),
            # Left to resolve, a share past a memtile is cut to fit one.
            Case(dict(input_buffer_size=1 << 19), id="past_one_memtile"),
            Case(_into_slot(5), id="slot5", lower=True),
            Case(_into_slot(127), id="slot_last"),
            # The rows of a strided scatter split across the channels.
            Case(_into_slot(5, num_channels=2), id="slot5_two_channels"),
            # The sides' innermost axes differ.
            Case(_by_head(num_channels=2), id="by_head_two_channels", lower=True),
            Case(
                dict(input_buffer_size=1 << 22, num_channels=4, tile_size=4096),
                id="bench_flat_4mi",
                bench=True,
            ),
        ],
    )

    input_buffer_size: int = param(repr=False)
    src: TensorAccessPattern | tuple[TensorAccessPattern, ...] = param(
        default=lambda op: TensorAccessPattern.full((op.input_buffer_size,))
    )
    # A repeated source's walk is its capacity: the destination's rows are the copy's.
    output_buffer_size: int = param(
        default=lambda op: sum(
            prod(p.sizes)
            for p in (
                (op.dst,)
                if op.src_repeat
                else op.src if isinstance(op.src, tuple) else (op.src,)
            )
        ),
        repr=False,
    )
    # Rows as wide as the source's innermost axis: the channels split both alike.
    dst: TensorAccessPattern | tuple[TensorAccessPattern, ...] = param(
        default=lambda op: TensorAccessPattern.full(
            (op.output_buffer_size // op.src.sizes[-1], op.src.sizes[-1])
            if isinstance(op.src, TensorAccessPattern)
            else (op.output_buffer_size // op.src[0].sizes[-1], op.src[0].sizes[-1])
        ),
    )
    # The axis of each pattern a graph bounds per call.
    src_bound: int | None = param(default=None)
    dst_bound: int | None = param(default=None)
    # The source's first axis runs a per-call count of times (Handle.at's repeat).
    src_repeat: bool = param(default=False)
    tile_size: int = tunable(
        domain=lambda op, dev, t: divisors(
            t,
            of=op.channel_share,
            cap=op.object_bytes // np.dtype(op.dtype).itemsize,
            span=3,
        )
    )
    # A memtile holds 512 KiB; the cap leaves room for every channel placed on one.
    object_bytes: ClassVar[int] = 64 * 1024
    # The patterns a repeated source walks in turn: a repeat word each.
    max_walks: ClassVar[int] = 8
    num_channels: int = tunable(default=1, domain=widths)
    dtype: Any = param(default=bfloat16, repr=False)

    x = In(
        input_buffer_size,
        dtype=dtype,
        obj_shape=(tile_size,),
        per=(num_channels,),
        depth=1,
    )
    y = Out(
        output_buffer_size,
        dtype=dtype,
        obj_shape=(tile_size,),
        per=(num_channels,),
        depth=1,
    )
    # In elements.
    in_offset = per_call(derive=lambda op: 0)
    out_offset = per_call(derive=lambda op: 0)
    src_valid = per_call(derive=lambda op: op.src_bound)
    dst_valid = per_call(derive=lambda op: op.dst_bound)
    # Each walk's runs past the first, as a task queue's repeat count counts them.
    src_repeats0 = per_call(derive=lambda op: 0)
    src_repeats1 = per_call(derive=lambda op: 0)
    src_repeats2 = per_call(derive=lambda op: 0)
    src_repeats3 = per_call(derive=lambda op: 0)
    src_repeats4 = per_call(derive=lambda op: 0)
    src_repeats5 = per_call(derive=lambda op: 0)
    src_repeats6 = per_call(derive=lambda op: 0)
    src_repeats7 = per_call(derive=lambda op: 0)

    def walks(self) -> list[tuple[TensorAccessPattern, ...]]:
        """Return the patterns each side walks in turn, ``[src, dst]``."""
        return [t if isinstance(t, tuple) else (t,) for t in (self.src, self.dst)]

    aiecc_flags: ClassVar[tuple[str, ...]] = ("--reclaim-runtime-bds",)

    def validate(self) -> None:
        walks = len(self.walks()[0])
        if self.src_repeat and (
            walks > self.max_walks
            or self.num_channels not in (None, 1)
            or isinstance(self.dst, tuple)
        ):
            raise ValueError(
                f"Copy: a repeated source walks at most {self.max_walks} patterns, a "
                f"descriptor each, on one channel into one pattern; got {walks}"
            )
        src, dst = (sum(prod(concrete(p.sizes, p)) for p in w) for w in self.walks())
        if src != dst and not self.src_repeat:
            raise ValueError(
                f"Copy: a copy moves the same element count both ways: src has {src} "
                f"elements, dst {dst}"
            )
        for side, tap, bound in (
            ("src", self.src, self.src_bound),
            ("dst", self.dst, self.dst_bound),
        ):
            if isinstance(tap, tuple) and bound is not None and not self.src_repeat:
                raise ValueError(
                    f"Copy: {side} walks {len(tap)} patterns in turn; a per-call bound "
                    f"takes one pattern"
                )

    def resolve(self, dev):
        whole = self.channel_share
        cap = self.object_bytes // np.dtype(self.dtype).itemsize
        tile_size = self.tile_size or max(
            d
            for i in range(1, isqrt(whole) + 1)
            if whole % i == 0
            for d in (i, whole // i)
            if d <= cap
        )
        return self.replace(tile_size=tile_size)

    @property
    def channel_share(self) -> int:
        """What each channel's transfers split into."""
        pieces = [
            prod(concrete(p.sizes, p)) // self.num_channels
            for w in self.walks()
            for p in w
        ]
        return gcd(*pieces, *self._row_shares())

    def build(self) -> Built:
        self.y.bind(
            [cons.forward(depth=self.y.depth) for cons in self.x.fifos(self.x.depth)]
        )
        return Built([])

    def compatible(self) -> None:
        channels = self.num_channels
        step = gcd(
            *(concrete(tap.sizes, tap)[-1] for walk in self.walks() for tap in walk)
        )
        if step % channels:
            raise Unresolvable(
                f"Copy: the innermost axes of {self.src} and {self.dst} have a common "
                f"run of {step} elements, which num_channels ({channels}) must divide"
            )
        for walk in self.walks():
            for tap in walk:
                sizes = concrete(tap.sizes, tap)
                per_channel = prod(sizes) // channels
                if per_channel % self.tile_size:
                    raise Unresolvable(
                        f"Copy: tile_size ({self.tile_size}) must divide the per-channel "
                        f"transfer {per_channel} (= {prod(sizes)} / {channels} "
                        f"channels)"
                    )
        item = np.dtype(self.dtype).itemsize
        for row in self._row_shares():
            if row % self.tile_size:
                raise Unresolvable(
                    f"Copy: tile_size ({self.tile_size}) must divide the {row} elements "
                    f"per channel one row of the bounded axis moves: a call "
                    f"moves any number of rows"
                )
            if row * item % 16:
                raise Unresolvable(
                    f"Copy: one row of the bounded axis moves {row * item} bytes per "
                    f"channel over {self.num_channels} channels; a per-call length "
                    f"counts whole 16-byte units"
                )

    def moved_through(
        self, neighbour: Operand
    ) -> tuple[TensorAccessPattern, Value | None] | None:
        """Return the walk of its other buffer this copy moves ``neighbour``'s elements along, and the per-call value offsetting it; else None.

        The side ``neighbour`` meets walks its whole buffer in order at no
        per-call offset; the other side is one pattern, at a per-call offset
        where a view gave one; no repeat. Bounded per call, by one graph
        value, as ``neighbour`` is (the rows of the bounded axis the
        elements ``neighbour``'s bound moves, the other side whole), or
        neither bounded. Away from its whole buffer in order, or at a
        per-call offset, neither is bounded. Whoever writes ``neighbour``'s
        sequence, its fills and drains land through the walk
        (``Operand.land``).

        Args:
            neighbour: The operand of the step beside it that its edge joins.
        """
        near, far, near_offset, far_offset = (
            (self.src, self.dst, self.in_offset, self.out_offset)
            if neighbour.drains
            else (self.dst, self.src, self.out_offset, self.in_offset)
        )
        if (
            not isinstance(near, TensorAccessPattern)
            or not isinstance(far, TensorAccessPattern)
            or near != TensorAccessPattern.full(near.tensor_dims)
            or prod(concrete(near.sizes, near)) != prod(concrete(far.sizes, far))
            or self.src_bound != self.dst_bound
            or self.src_repeat
            or near_offset.per_call
        ):
            return None
        offset = far_offset if far_offset.per_call else None
        whole = far == TensorAccessPattern.full(far.tensor_dims)
        if (not whole or offset is not None) and self.src_bound is not None:
            return None
        try:
            bounded = neighbour.bounded
        except ValueError:  # its own sequence moves it, by words no bound names
            return None
        if self.src_bound is None or bounded is None:
            return (far, offset) if self.src_bound is None and bounded is None else None
        extent, axis, _ = bounded
        ours = self.bound_values.get("src_valid")
        theirs = neighbour.op.bound_values.get(extent.name)
        if (
            isinstance(ours, Affine)
            and isinstance(theirs, Affine)
            and ours.linear
            and theirs.linear
            and ours * prod(concrete(self.src.sizes, self.src)[self.src_bound + 1 :])
            == theirs * prod(neighbour.shape[axis + 1 :])
        ):
            return far, offset
        return None

    def _row_shares(self) -> list[int]:
        """Per bounded pattern, the elements per channel one bounded row moves."""
        src, dst = self.walks()
        shares = []
        for walk, bound, repeated in (
            (src, self.src_bound, self.src_repeat),
            (dst, self.dst_bound, False),
        ):
            if bound is None:
                continue
            for tap in walk:
                sizes = concrete(tap.sizes, tap)
                row = (
                    prod(sizes[bound + 1 :])
                    if repeated
                    else prod(sizes) // sizes[bound]
                )
                shares.append(row // self.num_channels)
        return shares

    def _shares(self, tap: TensorAccessPattern) -> list[TensorAccessPattern]:
        """``tap``'s share per channel, in order."""
        step = gcd(*(concrete(p.sizes, p)[-1] for walk in self.walks() for p in walk))
        if tap.sizes[-1] != step:
            tap = tap.split(tap.rank - 1, step)
        share = step // self.num_channels
        return [tap[..., c * share : (c + 1) * share] for c in range(self.num_channels)]

    def _taps(
        self,
        tap: TensorAccessPattern,
        bound: int | None,
        operand: Operand,
        dev: Device,
    ) -> list[tuple[TensorAccessPattern, int | None]]:
        """Return per channel, its share of ``tap`` and the elements of one unit, as ``dev``'s descriptors take them.

        Of the dimension a bound patches. A bounded share is one descriptor,
        its bounded axis on D2 where it fits: D2 has no wrap.

        Raises:
            ValueError: The bound is on a channel-split innermost axis.
            DescriptorRefused: A bounded share fits no one descriptor, or its
                bounded axis lands on the descriptor's iteration, whose passes
                a per-call length does not count.
        """
        shares = self._shares(tap)
        if bound is None:
            return [(share, None) for share in shares]
        if bound == tap.rank - 1 and self.num_channels > 1:
            raise ValueError(
                f"Copy: {tap} is bounded on the axis the {self.num_channels} channels "
                f"split; bound another axis or copy on one channel"
            )
        out = []
        for share in shares:
            ns, ss = zip(*share.transformation_dims)
            dims: list[tuple[int, int]] = list(
                zip(concrete(ns, share), concrete(ss, share))
            )
            # Below the bounded axis a unit dimension drops and a contiguous
            # one merges, so a view's share fits however many axes it kept.
            inner: list[tuple[int, int]] = []
            for n, s in dims[bound + 1 :]:
                if n == 1:
                    continue
                if inner and inner[-1][1] == n * s:
                    inner[-1] = (inner[-1][0] * n, s)
                else:
                    inner.append((n, s))
            dims = dims[: bound + 1] + inner
            rank = len(dims)
            dim = 4 - rank + bound
            on_d2 = bound <= 1 and 1 <= rank - bound - 1 <= 2
            if on_d2:
                lead, inner = dims[:bound], dims[bound + 1 :]
                dims = (
                    (lead or [(1, 0)])
                    + [dims[bound]]
                    + [(1, 0)] * (2 - len(inner))
                    + inner
                )
            placed = TensorAccessPattern(
                share.tensor_dims,
                share.offset,
                [n for n, _ in dims],
                [s for _, s in dims],
            )
            (run, step), half = dims[-1], dims[-1][0] // 2
            if on_d2 and dims[-2][0] == 1 and step == 1 and run % 2 == 0:
                # A size-1 D1 is dropped, so the bound would take D1's 1023
                # wrap: past it, the run's halves fill D1 instead.
                halves = TensorAccessPattern(
                    share.tensor_dims,
                    share.offset,
                    [*placed.sizes[:2], 2, half],
                    [*placed.strides[:2], half, 1],
                )
                if not operand.fits(placed, dev) and operand.fits(halves, dev):
                    placed = halves
            if not operand.fits(placed, dev):
                raise DescriptorRefused(
                    f"Copy: {tap} does not fit one descriptor per channel, which a "
                    f"bounded axis needs (its size is patched in place)"
                )
            # A per-call length counts passes of the dimensions below the
            # iteration, at each of its iterations (DMATask).
            if not on_d2 and dim == 0:
                raise DescriptorRefused(
                    f"Copy: {tap} bounded on axis {bound} lands on the descriptor's "
                    f"iteration, whose passes a per-call length does not count; bound "
                    f"an axis with at most two below it that do not merge"
                )
            _, raw_sizes, _ = shim_dims(placed)
            sizes = concrete(raw_sizes, placed)
            out.append((placed, prod(sizes[(1 if on_d2 else dim) + 1 :])))
        return out

    def ops(self) -> int:
        return 0  # a data mover: its figure is bandwidth

    def reference(
        self,
        x,
        y=None,
        *,
        in_offset=0,
        out_offset=0,
        src_valid=None,
        dst_valid=None,
        src_repeats0=None,
        src_repeats1=None,
        src_repeats2=None,
        src_repeats3=None,
        src_repeats4=None,
        src_repeats5=None,
        src_repeats6=None,
        src_repeats7=None,
    ):
        """Gather by ``src``, scatter by ``dst``, into ``y`` in place if given."""

        # Offsets count elements: the firmware scales the word by the element size.
        def at(tap, bound, valid):
            if valid is None:
                return tap
            # A call bounded at 0 moves nothing, which no access pattern spells.
            if int(valid) == 0:
                return None
            return tap[(*[slice(None)] * bound, slice(int(valid)))]

        src, dst = self.walks()
        if self.src_repeat:
            repeats = (
                src_repeats0,
                src_repeats1,
                src_repeats2,
                src_repeats3,
                src_repeats4,
                src_repeats5,
                src_repeats6,
                src_repeats7,
            )
            src = [w if r is None else w[: int(r) + 1] for w, r in zip(src, repeats)]
        src = tuple(
            p
            for p in (at(tap, self.src_bound, src_valid) for tap in src)
            if p is not None
        )
        dst = tuple(
            p
            for p in (at(tap, self.dst_bound, dst_valid) for tap in dst)
            if p is not None
        )
        gather, scatter = (
            np.concatenate(
                [p.gather(np.arange(prod(concrete(p.tensor_dims, p)))) for p in tap]
                + [np.empty(0, dtype=np.int64)]
            )
            + int(offset)
            for tap, offset in ((src, in_offset), (dst, out_offset))
        )
        if len(gather) != len(scatter):
            raise ValueError(
                f"Copy: pattern element counts differ ({len(gather)} vs {len(scatter)}); "
                "src and dst must move the same number of elements"
            )
        out = (
            np.zeros(self.output_buffer_size, dtype=x.dtype)
            if y is None
            else y.reshape(-1)
        )
        out[scatter] = x.reshape(-1)[gather]
        if y is None:
            return out
        # A strided y reshapes to a copy, so the result is written back through it.
        y[...] = out.reshape(y.shape)
        return y

    def tolerance(self) -> Tolerance:
        return Tolerance.exact()

    @staticmethod
    def _stacked(
        pieces: list[TensorAccessPattern], operand: Operand, dev: Device
    ) -> list[TensorAccessPattern]:
        """Return ``pieces`` with each evenly stepped run made one pattern.

        Twice, so rows make runs and runs make a grid.
        """
        for _ in range(2):
            runs: list[tuple[TensorAccessPattern, int, int]] = []  # first, count, step
            for p in pieces:
                if runs:
                    first, n, step = runs[-1]
                    offset, first_offset = concrete((p.offset, first.offset), p)
                    step = offset - first_offset if n == 1 else step
                    if (
                        (p.sizes, p.strides) == (first.sizes, first.strides)
                        and step >= 0
                        and offset == first_offset + n * step
                        and operand.fits(
                            TensorAccessPattern(
                                first.tensor_dims,
                                first.offset,
                                [n + 1, *first.sizes],
                                [step, *first.strides],
                            ),
                            dev,
                        )
                    ):
                        runs[-1] = (first, n + 1, step)
                        continue
                runs.append((p, 1, 0))
            pieces = [
                (
                    first
                    if n == 1
                    else TensorAccessPattern(
                        first.tensor_dims,
                        first.offset,
                        [n, *first.sizes],
                        [step, *first.strides],
                    )
                )
                for first, n, step in runs
            ]
        return pieces

    def sequence(self, rt):
        in_off = self.in_offset if self.in_offset.per_call else None
        out_off = self.out_offset if self.out_offset.per_call else None
        if self.src_repeat:
            # The drain first, so the walks' fills queue behind a consumer.
            tg = rt.task_group()
            # validate() refuses src_repeat with a tuple dst.
            assert not isinstance(self.dst, tuple)
            ((tap, unit),) = self._taps(self.dst, self.dst_bound, self.y, self.dev)
            self.y.drain(
                tap,
                group=tg,
                wait=True,
                offset_parameter=out_off,
                length_parameter=None if unit is None else self.dst_valid,
                length_unit=unit,
            )
            for k, walk in enumerate(self.walks()[0]):
                ((tap, unit),) = self._taps(walk, self.src_bound, self.x, self.dev)
                self.x.fill(
                    tap,
                    group=tg,
                    offset_parameter=in_off,
                    length_parameter=None if unit is None else self.src_valid,
                    length_unit=unit,
                    repeat_parameter=self.value(f"src_repeats{k}"),
                )
            rt.finish(tg)
            return
        if isinstance(self.src, tuple) or isinstance(self.dst, tuple):
            # A drain goes out before the fills that feed it.
            issued = []
            for side, walk in enumerate(self.walks()):
                operand = (self.x, self.y)[side]
                for c in range(self.num_channels):
                    at = 0
                    shares = [self._shares(p)[c] for p in walk]
                    for tap in self._stacked(shares, operand, self.dev):
                        issued.append((at, c, side == 0, tap))
                        at += prod(concrete(tap.sizes, tap))
            issued.sort(key=lambda t: t[:3])
            # A channel's drains finish in order, so its last one is the copy's.
            last = {c: i for i, (_, c, fill, _) in enumerate(issued) if not fill}
            tokens, fills = [], []
            for i, (_, c, fill, tap) in enumerate(issued):
                if fill:
                    fills.append(
                        self.x.fill(
                            tap,
                            lane=c,
                            wait=self.x.packeted,
                            offset_parameter=in_off,
                            managed=False,
                        )
                    )
                    continue
                task = self.y.drain(
                    tap,
                    lane=c,
                    offset_parameter=out_off,
                    wait=last[c] == i,
                    managed=False,
                )
                if last[c] == i:
                    tokens.append(task)
            # Every element filled is drained: the last drains prove a circuit's
            # fills done; a packet flow's carry a token to be awaited.
            rt.await_tasks(tokens, fills=fills)
            return

        ins = self._taps(self.src, self.src_bound, self.x, self.dev)
        outs = self._taps(self.dst, self.dst_bound, self.y, self.dev)
        tg = rt.task_group()
        for c in range(self.num_channels):
            tap, unit = ins[c]
            self.x.fill(
                tap,
                lane=c,
                group=tg,
                offset_parameter=in_off,
                length_parameter=None if unit is None else self.src_valid,
                length_unit=unit,
            )
            tap, unit = outs[c]
            self.y.drain(
                tap,
                lane=c,
                group=tg,
                wait=True,
                offset_parameter=out_off,
                length_parameter=None if unit is None else self.dst_valid,
                length_unit=unit,
            )
        rt.finish(tg)

    def repeated(self, operand):
        """Return whether ``operand`` is the source, walked a per-call count of times (``src_repeat``)."""
        return operand is self.x and self.src_repeat

    def lane_transfers(self, operand, dev):
        """Return each channel's share of ``src``/``dst``, as ``sequence`` moves it.

        None where a per-call view offset (``accept_views``) or a repeated or
        multi-walk source is not describable here.
        """
        if operand not in (self.x, self.y):
            return None
        if (
            self.src_repeat
            or isinstance(self.src, tuple)
            or isinstance(self.dst, tuple)
        ):
            return None
        if self.in_offset.per_call or self.out_offset.per_call:
            return None
        if operand is self.x:
            taps, length_parameter = (
                self._taps(self.src, self.src_bound, self.x, dev),
                self.src_valid,
            )
        else:
            taps, length_parameter = (
                self._taps(self.dst, self.dst_bound, self.y, dev),
                self.dst_valid,
            )
        return [
            (c, tap, None if unit is None else length_parameter, unit)
            for c, (tap, unit) in enumerate(taps)
        ]
