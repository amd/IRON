# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

import functools
import math
from typing import Any, ClassVar, Self

import aie.dialects.index as index
import numpy as np
from aie.dialects.aie import AIETileType, T
from aie.helpers.taplib import TensorAccessPattern
from aie.iron import Buffer, ExternalFunction, In, InOut, Out, Worker, ceildiv
from aie.iron.controlflow import range_
from aie.iron.device import Device
from aie.iron.kernels import (
    KernelContract,
    Param,
    TensorLayout,
    Trace,
    datamovement,
    eltwise,
    linalg,
    zero,
)
from aie.utils.compile.jit.params import (
    Select,
    divisors,
    param,
    per_call,
    tunable,
    widths,
)
from aie.utils.verify import Tolerance
from ml_dtypes import bfloat16

from iron.common import Built, Precision, Rtp, Unresolvable
from iron.common.declare.operand import concrete, viewed
from iron.common.elementwise import (
    Finish,
    Finishing,
    FinishStep,
    finish_bound,
    finish_reference,
)
from iron.common.testing import Case, Testing
from iron.operators.convert import Convert
from iron.operators.elementwise_add import ElementwiseAdd
from iron.operators.gemm import GEMM

# Bytes [at, at + n) of B from one head tile of a coded A stream: whole
# 64-byte vectors, as a coded tile and B are.
CODED_HEAD_COPY = """
#include <aie_api/aie.hpp>
#include <stdint.h>

extern "C" void coded_head_copy(const uint8_t *__restrict head,
                                uint8_t *__restrict b, int32_t at, int32_t n) {
  for (int32_t i = 0; i < n; i += 64)
    aie::store_v(b + at + i, aie::load_v<64>(head + i));
}
"""


def coded_head_copy_ref(head, at, n, *, elements: int):
    """Return ``coded_head_copy``'s B each call as bf16 bits: zeroed, from byte ``at`` the head tile's first ``n`` bytes in whole 64-byte vectors.

    Args:
        head: Each call's head tile, ``(calls, ...)`` bytes.
        at: Where in B's bytes the copy lands.
        n: The bytes copied, rounded up to whole vectors as the kernel stores them.
        elements: B's length.

    Raises:
        ValueError: ``at`` is not a multiple of 64: the kernel stores whole
            aligned 64-byte vectors at ``b + at``.
    """
    if at % 64:
        raise ValueError(
            f"coded_head_copy: at ({at}) is not a multiple of 64, where its "
            f"64-byte vector stores land"
        )
    head = np.asarray(head, np.uint8).reshape(len(head), -1)
    b = np.zeros((len(head), 2 * elements), np.uint8)
    whole = -(-n // 64) * 64
    b[:, at : at + whole] = head[:, :whole]
    return b.view(np.int16)


def _cases(cls, dev: Device):
    # M, K, columns, tile_size_input, tile_size_output
    plain = [
        (128, 128, 1, 32, 128),
        (2048, 8192, 8, 1, 256),
        (8192, 2048, 8, 4, 1024),
        # A single-buffered: Gemma 4's down projection.
        (1536, 12288, 8, 1, 64),
    ]
    # ... and num_batches.
    batched = [
        (256, 128, 1, 1, 256, 4),  # tiny
        (256, 128, 8, 1, 32, 100),  # large num_batches: the size-uncapped dim
        (448, 64, 8, 1, 56, 192),  # a multi-dim run split, and many batches
        (64, 1536, 1, 1, 64, 8),  # large K
        (1026, 64, 1, 1, 2, 2),  # a run that needs an even (granule) split
        (1024, 1024, 1, 1, 64, 2),  # batch stride > 2**20
        (512, 64, 8, 4, 64, 32),  # attention's: several rows, a batch per head
    ]
    # ... and repeat: several batches per matrix of A.
    repeated = [
        (256, 128, 2, 1, 64, 8, 4),  # A re-read for each batch it serves
        (256, 128, 2, 1, 64, 4, 4),  # one matrix for every batch
        (1024, 1024, 1, 1, 64, 4, 2),  # matrix stride > 2**20
        (2048, 64, 8, 4, 256, 32, 4),  # Llama decode's scores: 32 heads, 8 groups
    ]
    # ... and two lanes a column.
    laned = [(8192, 2048, 8, 4, 512)]

    widest = dev.cols

    # A case of 8 columns takes all of a narrower device.
    def case(M, K, cols, tsi, tso, *, bench=False, lower=False, id=None, **extra):
        kwargs = dict(M=M, K=K, num_aie_columns=min(cols, widest), tile_size_input=tsi)
        kwargs.update(tile_size_output=tso, **extra)
        return Case(kwargs, bench=bench, lower=lower, id=id)

    def bench(M, K, cols, *_):
        return min(cols, widest) == widest and M * K >= 2048 * 8192

    return (
        [case(*p, bench=bench(*p)) for p in plain]
        + [
            case(*p, num_batches=batches, lower=i == 0)
            for i, (*p, batches) in enumerate(batched)
        ]
        + [case(*p, num_batches=batches, repeat=r) for *p, batches, r in repeated]
        + [case(*p, bench=bench(*p), num_channels=2) for p in laned]
        + [
            case(256, 128, 2, 1, 32, num_channels=2, num_batches=8),
            case(2048, 64, 4, 4, 256, num_channels=2, num_batches=32, repeat=4),
        ]
        # ... and B a real stream of its own, broadcast to every lane.
        + [case(2048, 2048, 8, 4, 256, feed_b=True)]
        # ... and C the float32 sums: Llama decode's scores, into Softmax.
        + [
            case(128, 128, 1, 32, 128, output_dtype=np.float32, id="f32_out"),
            case(
                2048,
                64,
                8,
                4,
                256,
                num_batches=32,
                repeat=4,
                output_dtype=np.float32,
                id="f32_out-decode_scores",
            ),
        ]
        # ... and A as coded rows: Llama 3.2 1B's decode shapes, B in A's
        # head tile, in two where one coded row is shorter than B (2048x8192
        # at one row a tile), and on its own stream.
        + [
            case(8192, 2048, 8, 4, 1024, coded_a=True, bench=True, lower=True),
            case(2048, 2048, 4, 4, 256, coded_a=True, lower=True),
            case(2048, 8192, 8, 1, 256, coded_a=True, lower=True),
            case(2048, 8192, 8, 1, 256, coded_a=True, feed_b=True),
            case(8192, 2048, 8, 4, 512, coded_a=True, num_channels=2),
            case(128, 128, 1, 32, 128, coded_a=True),
        ]
    )


class GEMV(Finishing):
    """``C = A @ B`` as row-blocks of A per lane, ``tile_size_input`` rows per mv.cc call.

    By default B rides each lane's A stream ahead of its rows so every input channel of
    a column can carry A; ``feed_b`` instead makes B a real stream of its own, broadcast
    to every lane since each one's dot products read the whole vector, which
    ``B.feed()`` can then take from another operator's output on-chip.
    """

    accept_views = (("a_view", None), ("b_view", None))

    test = Testing(_cases, draw=lambda op: dict(normal=(op.A, op.B)))

    M: int = param()
    K: int = param()
    # A's or B's walk of a wider host buffer where the step reads a view of it
    # (``accept_views``, ``Operand.view``); None: the operand as it is.
    a_view: TensorAccessPattern | None = param(default=None, repr=False)
    b_view: TensorAccessPattern | None = param(default=None, repr=False)
    # float32: C is the kernel's float32 sums, unrounded.
    output_dtype: Any = param(default=bfloat16, repr=False, array=True)
    # None: a single batch, with no batch dimension.
    num_batches: int | None = param(default=None)
    # Batches per matrix of A (grouped-query scores): no repeated copy.
    repeat: int = param(default=1)
    num_matrices: int | None = param(
        derive=lambda op: (
            None if op.num_batches is None else op.num_batches // op.repeat
        )
    )
    num_aie_columns: int = tunable(domain=widths)
    num_channels: int = tunable(domain=widths)
    # None: two rows where they fit one L1 programmer bank, else one.
    tile_size_input: int = tunable(
        domain=lambda op, dev, t: divisors(
            t,
            of=op.M,
            cap=dev.core_memory_bytes
            // (op.A.depth * op.K * np.dtype(bfloat16).itemsize),
        )
    )
    # At least two rows: the shim moves C in 4-byte granules.
    tile_size_output: int = tunable(
        domain=lambda op, dev, t: divisors(t, of=op.M, step=op.tile_size_input, span=3)
    )
    kernel_vector_size: int = tunable(repr=False)
    # Filled by resolve: A double-buffered where two of its tiles fit a core, else one.
    a_depth: int = tunable(repr=False, init=False)
    # False (the head-tile layout) unless a fed B, or fusion pricing, asks
    # for B's own stream: that costs a shim input channel, so it is not free.
    feed_b: bool = tunable(default=False, domain=(False, True))
    # A, a weight, streams as coded rows (aie.utils.coded): 0.76x the bytes,
    # decoded in each core into the bits plain A gives.
    coded_a: bool = tunable(default=False, domain=(False, True))
    # One step folded into these cores, its output C's tile.
    finish: tuple[FinishStep, ...] = param(default=(), array=True)
    # C's type: the kernel's own, or what a step folded into its cores writes.
    c_dtype: Any = param(
        derive=lambda op: op.finish[-1].written if op.finish else op.output_dtype,
        repr=False,
    )
    # A plain default, not derived: shim_columns() reads it from the class
    # alone (a Testing case), before any instance exists to derive it from.
    uses_extra: bool = param(default=False)
    # feed_b already holds both of a core's input channels; a finish input
    # then rides A's instead of its own (A's own tile re-read, below C's).
    rides: bool = param(default=False, array=True)

    A = In(
        num_matrices,
        M,
        K,
        obj_shape=(tile_size_input, K),
        per=(num_aie_columns, num_channels),
        depth=2,
        coded=coded_a,
        capacity=datamovement.CODED_CAPACITY,
    )
    B = In(num_batches, K, obj_shape=Select(feed_b, (K,), None))
    C = Out(
        num_batches,
        M,
        dtype=c_dtype,
        obj_shape=(tile_size_output,),
        per=(num_aie_columns, num_channels),
        depth=2,
    )
    # A finish step's other input, on the channel feed_b would otherwise use,
    # or, riding, no stream of its own (A's tile carries it, re-read).
    finish0 = In(
        num_batches,
        M,
        obj_shape=Select(rides, None, (tile_size_output,)),
        per=(num_aie_columns, num_channels),
        depth=2,
        when=uses_extra,
    )
    valid = per_call(bounds=M)
    tiles = per_call(
        derive=lambda op: ceildiv(
            op.valid, op.num_aie_columns * op.num_channels * op.tile_size_output
        ),
    )
    batches = per_call(derive=lambda op: op.num_batches or 1)

    def extent_unit(self, buffer: str) -> int | None:
        # A in output tiles, so its rows and C's line up under the round-robin split.
        return self.tile_size_output if buffer == "A" else None

    # mv.cc's widths, widest first; narrower than 16 is untested, so refused.
    _KERNEL_VECTOR_SIZES: ClassVar[tuple[int, ...]] = (64, 32, 16)
    # bf16 elements in one of eltwise.passthrough's 64-byte vectors.
    _COPY_ELEMENTS: ClassVar[int] = 32
    # Safe: C's drains go out before the fills feeding them.
    aiecc_flags: ClassVar[tuple[str, ...]] = ("--reclaim-runtime-bds",)

    def validate(self):
        if np.dtype(self.output_dtype) not in (
            np.dtype(bfloat16),
            np.dtype(np.float32),
        ):
            raise ValueError(
                f"GEMV: output_dtype must be bfloat16 or float32, got "
                f"{np.dtype(self.output_dtype)}"
            )
        viewed = self.a_view is not None or self.b_view is not None
        if viewed and (self.coded_a or self.finish or (self.num_matrices or 1) > 1):
            raise NotImplementedError(
                "GEMV: reading a view of wider rows with coded A, a finish step "
                "or several matrices is not built yet"
            )
        f32 = np.dtype(self.output_dtype) == np.dtype(np.float32)
        if f32 and (self.coded_a or self.finish):
            raise ValueError(
                "GEMV: a float32 C is the plain kernel's, with no coded A and "
                "no finish step (both run on bf16 tiles)"
            )
        if self.repeat < 1 or (self.num_batches or 1) % self.repeat:
            raise ValueError(
                f"GEMV: repeat ({self.repeat}) must divide num_batches "
                f"({self.num_batches})"
            )
        tso, tsi = self.tile_size_output, self.tile_size_input
        if tso is not None and tsi is not None and not (tso % tsi == 0 and tso >= tsi):
            raise ValueError(
                f"GEMV: tile_size_output ({tso}) must be a multiple of "
                f"tile_size_input ({tsi})"
            )
        self._legal_kernel_vector_size()
        if not self.feed_b and self.K % self._COPY_ELEMENTS:
            raise ValueError(
                f"GEMV: K ({self.K}) must be a multiple of {self._COPY_ELEMENTS}: "
                f"each core copies B out of its A stream in "
                f"{self._COPY_ELEMENTS}-element vectors"
            )
        if self.coded_a:
            self._validate_coded()
        if self.finish:
            super().validate()
            if self.feed_b and not self.rides:
                raise ValueError(
                    "GEMV: feed_b already holds both of a core's input "
                    "channels, leaving none for a finish step's other input "
                    "that does not ride A's"
                )

    def _validate_coded(self):
        if self.K % 64:
            raise ValueError(
                f"GEMV: coded_a needs K ({self.K}) a multiple of 64, the "
                f"coded rows' unit"
            )
        if self.repeat > 1:
            raise ValueError(
                f"GEMV: coded_a codes a weight; repeat ({self.repeat}) re-reads "
                f"an activation A"
            )
        if self.rides:
            raise ValueError(
                "GEMV: coded_a's tiles are coded rows, which a finish input "
                "cannot ride"
            )

    def _head_tiles(self) -> int:
        """Return the tiles of A's stream that carry B to a lane each batch.

        One, or for a coded tile shorter than B's 2K bytes, as many as hold it.
        """
        if not self.coded_a:
            return 1
        return -(-2 * self.K // math.prod(self.A.obj_shape))

    def _legal_kernel_vector_size(self) -> int:
        """Return the vector width the matvec kernel is compiled at.

        mv.cc's static_asserts, ``K % w == 0`` and ``K >= 2 * w``,
        checked here.
        """
        legal = [
            size
            for size in self._KERNEL_VECTOR_SIZES
            if self.K % size == 0 and self.K >= 2 * size
        ]
        if self.kernel_vector_size is None:
            if not legal:
                raise ValueError(
                    f"GEMV: K ({self.K}) has no legal kernel_vector_size: need a "
                    f"width w in {self._KERNEL_VECTOR_SIZES} with K % w == 0 and "
                    "K >= 2*w, so K must be an even multiple of at least 16"
                )
            return legal[0]
        if self.kernel_vector_size not in legal:
            raise ValueError(
                f"GEMV: kernel_vector_size ({self.kernel_vector_size}) is not legal "
                f"for K ({self.K}): the matvec kernel needs K % kernel_vector_size "
                f"== 0 and K >= 2*kernel_vector_size; "
                + (
                    f"legal here: {legal}"
                    if legal
                    else "no width works for this K, which must be an even multiple "
                    "of at least 16"
                )
            )
        return self.kernel_vector_size

    def resolve(self, dev):
        # With no device bound, two rows, unchecked.
        two_rows = 2 * self.K * np.dtype(bfloat16).itemsize
        fits = dev is None or two_rows <= dev.core_memory_bank_bytes
        rows = self.tile_size_input or (2 if fits else 1)
        channels = self.num_channels or 1
        tile = self.tile_size_output or max(rows, 2)
        unit = math.lcm(tile, rows)
        cols = self.resolve_columns(
            dev,
            self.num_aie_columns,
            channels,
            fits=lambda c: self.M % (c * channels * unit) == 0,
        )
        new = self.replace(
            num_aie_columns=cols,
            num_channels=channels,
            tile_size_input=rows,
            tile_size_output=tile,
            kernel_vector_size=self._legal_kernel_vector_size(),
        )
        if dev is None:
            return new.replace(a_depth=self.a_depth or new.A.depth)
        item = np.dtype(bfloat16).itemsize
        line = self.K * item
        out = new.tile_size_output * np.dtype(new.C.dtype).itemsize
        tile_bytes = math.prod(new.A.obj_shape) * np.dtype(new.A.dtype).itemsize
        rest = line + new.C.depth * out + dev.default_core_stack_bytes
        # A folded finish chain's tiles as `Finish` holds them: tile i, the
        # kernel's own then each step's but the last, in scratch i % 2, one
        # more where its type differs; a binary step's own input streams in
        # at C's depth.
        tiles = [self.output_dtype, *(f.written for f in new.finish)]
        rest += sum(
            new.tile_size_output * dtype.itemsize
            for _, dtype in dict.fromkeys(
                (i % 2, np.dtype(t)) for i, t in enumerate(tiles[: len(new.finish)])
            )
        )
        if new.uses_extra and not new.rides:
            rest += new.C.depth * new.tile_size_output * np.dtype(bfloat16).itemsize
        if new.coded_a:
            # The rows a call decodes into, which the matvec then reads.
            rest += new.tile_size_input * line
        depth = self.a_depth or new.A.depth
        if self.a_depth is None and depth * tile_bytes + rest > dev.core_memory_bytes:
            depth = 1
        held = depth * tile_bytes + rest
        if held > dev.core_memory_bytes:
            raise Unresolvable(
                f"GEMV: K ({self.K}), tile_size_input ({new.tile_size_input}), "
                f"tile_size_output ({new.tile_size_output}): a core holds {held} "
                f"bytes, past its {dev.core_memory_bytes}"
            )
        return new.replace(a_depth=depth)

    def compatible(self):
        lanes = self.num_aie_columns * self.num_channels
        rows = self.M // lanes
        if self.M % lanes:
            raise Unresolvable(f"GEMV: M ({self.M}) must divide across {lanes} lanes")
        for name, tile in (
            ("tile_size_output", self.tile_size_output),
            ("tile_size_input", self.tile_size_input),
        ):
            if tile > rows:
                raise Unresolvable(f"GEMV: {name} ({tile}) exceeds M/lanes ({rows})")
            if rows % tile:
                raise Unresolvable(
                    f"GEMV: {name} ({tile}) must divide M/lanes ({rows})"
                )
        for step in self.finish:
            # Its kernel runs on this GEMV's output tile; the factory refuses one it cannot.
            step.consumer_at(self.tile_size_output, self.dev).layout().kernel()

    def merged(self, calls: int, kept: frozenset[str]) -> Self:
        batches = calls * (self.num_batches or 1)
        if self.a_view is not None or self.b_view is not None:
            raise NotImplementedError(
                f"GEMV: {calls} calls merged into one, reading views of wider "
                f"rows, are not built yet"
            )
        if kept - {"A"}:
            raise NotImplementedError(
                f"GEMV: {calls} calls merged into one, each reading the one "
                f"{', '.join(sorted(kept - {'A'}))}, are not built yet"
            )
        if "A" not in kept:
            # Each call's matrices after the last call's, a batch of B each.
            return self.replace(num_batches=batches)
        if self.num_matrices not in (None, 1) or self.coded_a:
            raise NotImplementedError(
                f"GEMV: {calls} calls merged into one, each reading the one A, "
                f"of {self.num_matrices} matrices or coded, are not built yet"
            )
        return self.replace(num_batches=batches, repeat=batches)

    # The most K splits declared: the fewest windows that are whole runs of
    # B's copy vectors and the kernel's, a few of them.
    K_SPLITS: ClassVar[int] = 3

    def whole_passes(self, name: str) -> int:
        """Return its batches for ``A`` where they share its one matrix, each reading it whole; else one."""
        if name == "A" and self.num_matrices == 1:
            return self.num_batches or 1
        return 1

    def equivalents(self) -> dict[str, bool]:
        """GEMM where batches share one matrix; where a core cannot hold K, K split into windows whose float32 partials sum, rounded once.

        Each K window is a GEMV of its own reading it out of A's and B's
        wider rows (``a_view``, ``b_view``): the one design a K past a core
        has. Where this GEMV runs, the partials only add their sums, so no
        split is declared. Neither is bit-identical: each sums in another
        order.
        """
        if self.coded_a or self.finish:
            return {}
        found = {}
        if self.num_batches is not None and self.repeat == self.num_batches:
            found["gemm"] = False
        try:
            self.resolved()
            return found
        except ValueError:
            pass
        splits = [
            s
            for s in range(2, self.K // (2 * self._COPY_ELEMENTS) + 1)
            if self.K % s == 0 and (self.K // s) % self._COPY_ELEMENTS == 0
        ]
        found |= {f"k_split_{s}": False for s in splits[: self.K_SPLITS]}
        return found

    def equivalent(self, name, operands) -> None:
        if name not in self.equivalents():
            super().equivalent(name, operands)
        A, B, C = operands["A"], operands["B"], operands["C"]
        if name == "gemm":
            GEMM.step(
                B,
                A.reshape(self.M, self.K),
                C,
                b_col_maj=True,
                precision=Precision.HIGHEST,
                output_dtype=self.output_dtype,
            )
            return
        splits = int(name.removeprefix("k_split_"))
        share = self.K // splits
        elements = C.elements
        total = None
        for j in range(splits):
            window = slice(j * share, (j + 1) * share)
            part = GEMV.step(
                A[(slice(None),) * (len(A.shape) - 1) + (window,)],
                B[(slice(None),) * (len(B.shape) - 1) + (window,)],
                num_batches=self.num_batches,
                repeat=self.repeat,
                output_dtype=np.float32,
            ).reshape(elements)
            last = j == splits - 1 and np.dtype(C.dtype) == np.dtype(np.float32)
            if total is None:
                total = part
            elif last:
                ElementwiseAdd.step(total, part, C.reshape(elements), dtype=np.float32)
            else:
                total = ElementwiseAdd.step(total, part, dtype=np.float32)
        if np.dtype(C.dtype) != np.dtype(np.float32):
            Convert.step(total, C.reshape(elements))

    def fold(self, consumer, at: int):
        # Finish steps run on bf16 tiles.
        if np.dtype(self.output_dtype) == np.dtype(np.float32):
            return None
        return super().fold(consumer, at)

    def _can_ride(self) -> bool:
        """Whether A's own tile could carry a finish's other input instead of a stream of its own.

        No batches or per-call bound to walk it by (one tile is this whole call, so one
        extra transfer a lane suffices), A's tile holds a whole number of a finish
        tile's, re-read at most a descriptor's iteration limit, and a lane's extra
        transfer still fits its shim tile's descriptor budget.
        """
        if self.bound_extents or self.num_batches is not None or self.coded_a:
            return False
        try:
            lanes = self.num_aie_columns * self.num_channels
            if self.M != lanes * self.tile_size_output:
                return False
            carried, line = self.tile_size_input * self.K, self.tile_size_output
            if carried % line:
                return False
        except TypeError:  # a tunable not yet resolved: not decidable here
            return False
        dev = self.dev
        if dev is None:
            return False
        if carried // line > (1 << dev.get_dma_bd_iter_bits(0, 0)):
            return False
        shims = sum(
            dev.get_tile_type(col, 0) is AIETileType.ShimNOCTile
            for col in range(dev.cols)
        )
        held = (
            dev.get_num_bds(AIETileType.ShimNOCTile)
            * shims
            // (dev.shim_dma_channels_in + dev.shim_dma_channels_out)
        )
        return 2 <= held

    def build(self) -> Built:
        K, lanes = self.K, self.num_aie_columns * self.num_channels
        tile_size_input, tile_size_output = (
            self.tile_size_input,
            self.tile_size_output,
        )

        # Built here, not at import: CompilableDesign clears earlier ExternalFunctions.
        matvec = linalg.mv(
            tile_size_input,
            K,
            bfloat16,
            self.output_dtype,
            vectorized=True,
            vec_size=self.kernel_vector_size,
            output_rows=tile_size_output,
            a_coded=self.coded_a,
        )
        # The decoded rows of a coded tile, one buffer a lane: matvec's A.
        decoded = [
            [Buffer(matvec.arg_types()[3])] if self.coded_a else []
            for _ in range(lanes)
        ]

        A_ends = self.A.fifos(self.a_depth)
        C_ends = self.C.fifos(self.C.depth)
        rtps = [Rtp([self.tiles, self.batches]) for _ in range(lanes)]

        if not self.feed_b:
            fed = [b.name for b in (self.A, self.B) if b.fed_from is not None]
            if fed:
                raise ValueError(
                    f"GEMV: {fed[0]} is fed, which needs feed_b=True: unfed, B's "
                    f"vector rides each lane's A stream from the host, which a fed "
                    f"input cannot carry"
                )
            vector = np.ndarray[(K,), np.dtype[bfloat16]]
            if not self.coded_a:
                # A lossless copy of the head tile's first row, B, as 16-bit words.
                copy = eltwise.passthrough(K, np.int16).object_file.bind(
                    "passThroughLine", [self.A.obj_type, vector, np.int32]
                )
                # Per head tile, the copy's arguments past the tile and b.
                head_copies = [(K,)]
            else:
                # B's 2K bytes, from as many coded tiles as hold them. The
                # symbol is the tile type's own, beside a plain GEMV's.
                copy = ExternalFunction(
                    "coded_head_copy",
                    source_string=CODED_HEAD_COPY,
                    arg_types=[self.A.obj_type, vector, np.int32, np.int32],
                    symbol_prefix="coded_head_" + "x".join(map(str, self.A.obj_shape)),
                    contract=KernelContract(
                        roles=(In, InOut, Param, Param),
                        reference=functools.partial(coded_head_copy_ref, elements=K),
                        initializers=((1, lambda fn: zero(K, bfloat16)),),
                        tolerance=Tolerance.exact(note="a byte copy, B by its bits"),
                        trace=Trace.whole_call(),
                        ops_per_call=0,
                        # B's bits, so exact is equal bits, NaN payloads and -0 too.
                        layouts=(
                            None,
                            TensorLayout(
                                (K,),
                                pack=lambda b: np.asarray(b, np.int16).view(bfloat16),
                                unpack=lambda b: np.asarray(b, bfloat16).view(np.int16),
                            ),
                            None,
                            None,
                        ),
                        alignments=((0, 64), (1, 64)),
                    ),
                )
                tile, total = math.prod(self.A.obj_shape), 2 * K
                head_copies = [
                    (h * tile, min(tile, total - h * tile))
                    for h in range(self._head_tiles())
                ]
            vectors = [Buffer(vector) for _ in range(lanes)]

            finish = Finish(self, tile_size_output)
            # Riding, a finish's other input is A's own tile re-read, cast down to
            # one finish tile (A's holds several, identical repeats).
            riding = any(f.binary for f in self.finish) and self.rides

            def core_body(A_fifo, C_fifo, b, matvec, copy, *rest):
                chain = rest[: finish.width]
                rtp = rest[finish.width]
                lane_decoded = rest[finish.width + 1 :]
                words = rtp.read()
                n = words[self.tiles]
                batches = words[self.batches]
                for _ in range_(batches):
                    # The batch's head tiles carry B.
                    for args in head_copies:
                        head = A_fifo.acquire(1)
                        copy(head, b, *args)
                        A_fifo.release(1)
                    for _ in range_(n):
                        c = C_fifo.acquire(1)
                        target = finish.target(chain, c)
                        for j_idx in range_(tile_size_output // tile_size_input):
                            j_i32: Any = index.casts(T.i32(), j_idx)
                            output_row_offset = j_i32 * tile_size_input
                            a = A_fifo.acquire(1)
                            matvec(
                                tile_size_input,
                                output_row_offset,
                                a,
                                *lane_decoded,
                                b,
                                target,
                            )
                            A_fifo.release(1)
                        finish.run(chain, c, A_fifo if riding else None, cast=riding)
                        C_fifo.release(1)

            workers = [
                Worker(
                    core_body,
                    [A_ends[i], C_ends[i], vectors[i], matvec, copy]
                    + finish.args(i)
                    + [rtps[i]]
                    + decoded[i],
                )
                for i in range(lanes)
            ]
            return Built(workers, rtps)

        # One fifo, a fresh cons() per core: every lane reads the same
        # vector, not a share of it. Depth 1, as the local buffer it
        # replaces held: resolve()'s memory budget counts one copy. Fed,
        # this gives every core its own reader end of the source's fifo.
        (B_ends,) = self.B.fifos(1, readers=lanes)

        def core_body_fed(A_fifo, B_fifo, C_fifo, matvec, rtp, *decoded):
            words = rtp.read()
            n = words[self.tiles]
            batches = words[self.batches]
            for _ in range_(batches):
                b = B_fifo.acquire(1)
                for _ in range_(n):
                    c = C_fifo.acquire(1)
                    for j_idx in range_(tile_size_output // tile_size_input):
                        j_i32: Any = index.casts(T.i32(), j_idx)
                        output_row_offset = j_i32 * tile_size_input
                        a = A_fifo.acquire(1)
                        matvec(tile_size_input, output_row_offset, a, *decoded, b, c)
                        A_fifo.release(1)
                    C_fifo.release(1)
                B_fifo.release(1)

        workers = [
            Worker(
                core_body_fed,
                [A_ends[i], B_ends[i], C_ends[i], matvec, rtps[i]] + decoded[i],
            )
            for i in range(lanes)
        ]
        return Built(workers, rtps)

    def resident_settings(self, operand: str) -> dict[str, Any]:
        """``feed_b`` for ``A``: B's own stream, not its head tile on A's lanes."""
        return {"feed_b": True} if operand == "A" else {}

    def sequence(self, rt):
        """Sequence per batch and lane: B's head tile (``feed_b``: one fill to B's own stream instead), then A's rows.

        C drains are issued first: an undrained C would stop A.
        """
        if self.repeat > 1:
            for buf in (self.A, self.C):
                if buf.bounded is not None:
                    raise ValueError(
                        f"GEMV: {buf.name} takes no per-call bound when repeat "
                        f"({self.repeat}) is above 1"
                    )
        M, K, tsi = self.M, self.K, self.tile_size_input
        # A's row as it moves: K elements, or a coded row's bytes.
        width = self.A.shape[-1]
        drains = [
            self.C.drain(
                tap,
                lane=k,
                wait=True,
                length_parameter=word,
                length_unit=unit,
                managed=False,
            )
            for k, tap, word, unit in self.C.transfers(self.dev)
        ]
        # Each fill, done once its C drains are, settled after them; one on a
        # packet flow carries a token to be awaited.
        fills = []
        binary_finish = any(f.binary for f in self.finish)
        riding = binary_finish and self.rides
        if binary_finish and not self.rides:
            # finish0's shape matches C's, so the same per-lane walk fills it.
            for k, tap, word, unit in self.finish0.transfers(self.dev):
                fills.append(
                    self.finish0.fill(
                        tap,
                        lane=k,
                        wait=self.finish0.packeted,
                        length_parameter=word,
                        length_unit=unit,
                        managed=False,
                    )
                )
        ride_taps = (
            {k: tap for k, tap, _, _ in self.C.transfers(self.dev)} if riding else {}
        )
        reads = (tsi * K) // self.tile_size_output if riding else 0
        rows = self.A.transfers(self.dev)
        if (self.num_matrices or 1) > 1 and self.A.bounded is None:
            parts = TensorAccessPattern.full((M, width)).partition(len(rows), 0)
            rows = [
                (
                    k,
                    TensorAccessPattern(
                        self.A.shape, part.offset, part.sizes, part.strides
                    ),
                    None,
                    None,
                )
                for (k, _, _, _), part in zip(rows, parts, strict=True)
            ]
        elif (self.num_matrices or 1) > 1:
            rows = [
                (
                    k,
                    TensorAccessPattern(
                        tap.tensor_dims,
                        tap.offset,
                        [1, *tap.sizes[1:]],
                        [0, *tap.strides[1:]],
                    ),
                    word,
                    unit,
                )
                for k, tap, word, unit in rows
            ]
        # B's row as a walk of its host buffer: its view's where it reads one.
        logical_b = tuple(self.B.logical_shape)
        for b in range(self.num_batches or 1):
            if self.feed_b:
                row = TensorAccessPattern(logical_b, b * K, [1, K], [0, 1])
                fills.append(
                    self.B.fill(
                        row if self.b_view is None else viewed(self.b_view, row),
                        wait=self.B.packeted,
                        managed=False,
                    )
                )
            elif self.coded_a:
                # B, then the rest of its last head tile, unread: A's first
                # bytes, one linear run.
                pad = self._head_tiles() * tsi * width - 2 * K
                heads = [
                    (TensorAccessPattern(self.B.shape, b * K, [1, K], [0, 1]), self.B)
                ]
                if pad:
                    heads.append(
                        (TensorAccessPattern(self.A.shape, 0, [1, pad], [0, 1]), None)
                    )
            else:
                # B's row repeated over an A tile in the iteration dim (stride 0).
                head = TensorAccessPattern(
                    logical_b, b * K, [tsi, 1, 1, K], [0, 0, 0, 1]
                )
                heads = [
                    (
                        head if self.b_view is None else viewed(self.b_view, head),
                        self.B,
                    )
                ]
            for k, tap, word, unit in rows:
                if not self.feed_b:
                    for head, source in heads:
                        fills.append(
                            self.A.fill(
                                head,
                                lane=k,
                                wait=self.A.packeted,
                                source=source,
                                managed=False,
                            )
                        )
                (offset,) = concrete((tap.offset,), tap)
                matrix = TensorAccessPattern(
                    tap.tensor_dims,
                    offset + b // self.repeat * M * width,
                    tap.sizes,
                    tap.strides,
                )
                fills.append(
                    self.A.fill(
                        matrix,
                        lane=k,
                        wait=self.A.packeted,
                        length_parameter=word,
                        length_unit=unit,
                        managed=False,
                    )
                )
                if riding:
                    # The finish's row, re-read to fill one of A's tiles.
                    fills.append(
                        self.A.fill(
                            ride_taps[k].repeat(reads),
                            lane=k,
                            wait=self.A.packeted,
                            source=self.finish0,
                            managed=False,
                        )
                    )
        rt.await_tasks(drains, fills=fills)

    def ops(self) -> int:
        total = 2 * self.M * self.K * (self.num_batches or 1)
        for step in self.finish:
            consumer = step.consumer_at(self.tile_size_output, self.dev)
            total += (
                consumer.ops()
                * self.M
                * (self.num_batches or 1)
                // self.tile_size_output
            )
        return total

    def reference(self, A, B, finish0=None):
        """``C = A @ B``, one product per batch, then its finish step's."""
        c = self._matvec_reference(A, B)
        if not self.finish:
            return c
        extra = () if finish0 is None else (finish0,)
        return finish_reference(self.finish, c, extra, self.dev, self.tile_size_output)

    def _matvec_reference(self, A, B):
        if self.repeat > 1:
            A = np.repeat(A.reshape(-1, *A.shape[-2:]), self.repeat, axis=0)
        # numpy's bf16 matmul accumulates in bf16, the kernel in float32; a
        # float32 C's reference sums in float64, so only its rounding is ours.
        f32 = np.dtype(self.output_dtype) == np.dtype(np.float32)
        acc = np.float64 if f32 else np.float32
        a, b = A.astype(acc), B.astype(acc)
        if A.ndim == 3:
            b = b.reshape(A.shape[0], A.shape[2], 1)
            c = np.matmul(a, b).reshape(A.shape[0], A.shape[1])
        else:
            c = a @ b.reshape(A.shape[-1])
        return c.astype(self.output_dtype)

    def tolerance(self) -> Tolerance:
        """C accumulates in f32 and rounds once; tighter than linalg.mv's contract, then each finish step's own.

        A float32 C holds linalg.mv's float32 contract, plus the reference's
        own rounding to float32.
        """
        if np.dtype(self.output_dtype) == np.dtype(np.float32):

            def bound(A, B):
                magnitude = self._matvec_reference(np.abs(A), np.abs(B))
                return linalg.mv_f32_bound(
                    magnitude, dim_k=self.K, vec_size=self._legal_kernel_vector_size()
                ) + 2.0**-24 * np.asarray(magnitude, np.float64)

            return Tolerance.bounded(
                bound,
                note=linalg.MV_F32_NOTE + "; plus the reference's float32 rounding",
            )
        own = Tolerance.relative(0.04, 1e-3, note="f32 accumulation, rounded once")
        if not self.finish:
            return own
        return Tolerance.bounded(
            finish_bound(
                self.finish,
                own,
                self._matvec_reference,
                2,
                bfloat16,
                self.dev,
                self.tile_size_output,
            ),
            note="f32 accumulation rounded once, then each finish step's contract",
        )
