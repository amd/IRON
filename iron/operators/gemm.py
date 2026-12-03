# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

from collections.abc import Mapping
from enum import StrEnum
from typing import Any

import numpy as np
from aie.dialects.aie import AIEArch
from aie.extras.dialects import arith
from aie.helpers.taplib import TensorAccessPattern
from aie.iron import Buffer, In, ObjectFifo, Out, Worker, ceildiv, kernels
from aie.iron.controlflow import if_, range_
from aie.iron.device import (
    NPU1,
    NPU2,
    AnyComputeTile,
    AnyMemTile,
    Device,
    NPU1Col1,
    NPU1Col2,
    Tile,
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

from iron.common import Built, Operator, Precision, Rtp, Unresolvable
from iron.common.declare import Operand
from iron.common.declare.operand import Join
from iron.common.declare.operator import LaneTransfers
from iron.common.elementwise import (
    Elementwise,
    Finish,
    FinishStep,
    Rowwise,
    finish_bound,
    finish_reference,
)
from iron.common.testing import Case, Testing

# fmt: off
#   M,     K,     N, columns, b_col_maj, c_col_maj,   m,   k,   n
_REGULAR = [
    (2048,  2048,  2048,       1,     False,     False,  64,  64,  64),
    (2048,  2048,  2048,       2,      True,     False,  64,  64,  64),
    (2048,  2048,  2048,       8,      True,      True,  64,  64,  64),
    ( 384,  1536,  1792,       4,      True,     False,  32,  48,  64),
    (1792,   896,  1152,       8,     False,      True,  64,  32,  48),
    ( 896,  1792,   640,       8,     False,      True,  32,  64,  80),
    ( 192,   384,    64,       4,      True,      True,  48,  96,  16),
    # M short of four core rows of 16 (EmbeddingGemma 2's audio conv).
    (  32,  1152,  2048,       4,      True,      True,  16,  64,  64),
]
_EXTENSIVE = [
    (2048,  2048,  2048,       8,     False,     False,  32,  32, 128),
    (2048,  2048,  2048,       8,      True,     False, 128,  32,  32),
    # Many N tiles, a long K loop, one K tile, and both.
    (2048,  2048,  8192,       2,      True,     False,  64,  64,  64),
    (2048,  8192,  2048,       2,      True,     False,  64,  64,  64),
    (2048,    64,  2048,       2,      True,     False,  64,  64,  64),
    (2048,    64,  8192,       2,      True,     False,  64,  64,  64),
    (2048,  2048,  2048,       2,     False,      True,   8,  16,  32),
    # C's row stride past the shim BD's 20-bit step: a drain per row-block.
    (1024,  2560, 10240,       8,     False,     False,  64,  64,  64),
]
# fmt: on


def _cases(cls, dev: Device):
    # aie2's mm kernels block m by 4 r (mm_aie2.h): no 8-row tile there.
    min_tile_m = 16 if dev.arch is AIEArch.AIE2 else 1
    out = []
    for rows, extensive in ((_REGULAR, False), (_EXTENSIVE, True)):
        for M, K, N, cols, b_col_maj, c_col_maj, m, k, n in rows:
            if m < min_tile_m:
                continue
            # A case of 8 columns takes all of a narrower device.
            cols = min(cols, dev.cols)
            kwargs: dict[str, Any] = dict(
                M=M, K=K, N=N, num_aie_columns=cols, tile_m=m, tile_k=k
            )
            kwargs.update(tile_n=n, b_col_maj=b_col_maj, c_col_maj=c_col_maj)
            kwargs.update(precision=Precision.HIGHEST)
            lower = c_col_maj and not extensive
            out.append(Case(kwargs, extensive=extensive, lower=lower))
    # MEDIUM's bfp16 inputs, C rounded to bf16 between K tiles; its label is
    # the benchmark history's.
    medium = dict(M=2048, K=2048, N=2048, b_col_maj=True, precision=Precision.MEDIUM)
    label = "M_2048-K_2048-N_2048-b_col_maj_True"
    out.append(Case(medium, id=label, bench=True, lower=True))
    out.append(
        Case(
            dict(
                M=256,
                K=1024,
                N=64,
                tile_m=16,
                tile_n=16,
                precision=Precision.MEDIUM,
                accumulate_f32=True,
            ),
            id="bfp16_f32_accumulation",
            lower=True,
        )
    )
    # A small M at the default tile_n, which doubles to 128 there.
    out.append(
        Case(
            dict(M=64, K=2048, N=8192, b_col_maj=True, precision=Precision.MEDIUM),
            id="M_64-K_2048-N_8192-default_tile_n",
        )
    )
    # flm/gemm's README compares flm.ProjectionGEMM and the shipped overlay
    # with this, in the same emulated mode, on the eight-column NPU2.
    if dev.arch is AIEArch.AIE2p and dev.cols == 8:
        flm = dict(M=1024, K=1536, N=6144, precision=Precision.MEDIUM)
        out.append(Case(flm, id="M_1024-K_1536-N_6144", bench=True, extensive=True))
    # An f32 C at the default 64-wide tiles overflows a core's memory.
    f32 = dict(M=512, K=256, N=512, output_dtype=np.float32, tile_m=32, tile_k=32)
    out.append(
        Case(dict(f32, tile_n=32, precision=Precision.MEDIUM), id="f32_out", lower=True)
    )
    # The placement the tuner tries beside the default.
    kwargs: dict[str, Any] = dict(
        M=2048, K=2048, N=2048, num_aie_columns=2, b_col_maj=True
    )
    kwargs.update(precision=Precision.MEDIUM)
    out.append(Case(dict(kwargs, placement=GEMMPlacement.TILES), extensive=True))
    return out


# What the tile search budgets for a core's stack, which aiecc sizes per
# build: above the 2784 B the deepest measured tile needs (npu1), and the
# budget mlir-aie's nightly times GEMM's tiles under. Reading each tile's own
# frame builds a kernel per tile a search tries.
STACK_BYTES = 0xD00
# The depth of each core-side fifo of A, B and C.
FIFO_DEPTH = 2
# The widest tile_n GEMM resolves N's columns at; a wider one only where they still split it.
BASE_TILE_N = 64


class GEMMPlacement(StrEnum):
    """The tiles GEMM's array pins; aiecc's placer takes the rest.

    The shim ends stay pinned in both: unpinned, a large b_col_maj GEMM
    piles too many active buffer descriptors onto one shim tile. The tuner
    tries both.
    """

    SHIMS = "shims"
    TILES = "tiles"  # and each core and memtile in its stream's column


class GEMM(Operator):
    """``C = A @ B``, tiled m x k x n.

    A broadcasts across columns and splits across cores' rows, B splits
    across columns and broadcasts across rows, C joins across rows and
    splits across columns. Used wherever ``flm.ProjectionGEMM`` doesn't
    apply (a weight operand, MEDIUM/HIGH, two or more rows).
    """

    test = Testing(_cases, draw=lambda op: dict(normal=(op.A,)))

    M: int = param()
    K: int = param()
    N: int = param()
    # None: the widest of 64, 32, 16, 8 that splits M and the m block divides.
    tile_m: int = tunable(
        domain=lambda op, dev, t: divisors(
            t, of=op.M // op.n_aie_rows, step=op.mac_block(dev)[0]
        ),
    )
    # Searched at HIGHEST alone: below it C rounds to bf16 after every K
    # tile, so tile_k changes the result.
    tile_k: int = tunable(
        default=64,
        domain=lambda op, dev, t: (
            divisors(t, of=op.K, step=op.mac_block(dev)[1])
            if op.precision == Precision.HIGHEST
            else ()
        ),
    )
    # None: the widest of 64, 32, 16 splitting N over the most columns, then
    # twice that where those columns still split N and a core holds it at
    # the same tile_m.
    tile_n: int = tunable(
        domain=lambda op, dev, t: divisors(t, of=op.N, step=op.mac_block(dev)[2]),
    )
    # None: the most columns the shim budget allows that split N into tiles.
    num_aie_columns: int = tunable(domain=widths)
    placement: GEMMPlacement = tunable(
        default=GEMMPlacement.SHIMS, domain=GEMMPlacement
    )
    b_col_maj: bool = param(default=False, array=True)
    c_col_maj: bool = param(default=False, array=True)
    precision: Precision = param(array=True)
    # Keep partial sums in float32 independently of input rounding. This
    # permits MEDIUM's BFP multiplies with one final rounding to bf16.
    accumulate_f32: bool = param(default=False, array=True)
    input_dtype: Any = param(default=bfloat16, repr=False)
    output_dtype: Any = param(default=bfloat16, repr=False)
    # Unary steps folded into these cores, run on each bf16 C tile before it
    # leaves L1 (``fold``); None where there are none.
    finish: tuple[FinishStep, ...] | None = param(default=None, array=True)
    # Filled by resolve.
    n_aie_rows: int = tunable(repr=False, init=False)
    n_shim_mem_a: int = tunable(repr=False, init=False)
    a_l2: int = tunable(repr=False, init=False)
    b_l2: int = tunable(repr=False, init=False)
    c_l2: int = tunable(repr=False, init=False)
    # Bounded rows: C drains only the row blocks a call computes
    # (``row_block_walks``), its padding tiles making none.
    drains_bounded: bool = tunable(repr=False, init=False)

    A = In(M, K, dtype=input_dtype, obj_shape=(a_l2,), per=(n_shim_mem_a,))
    B = In(
        Select(b_col_maj, (N, K), (K, N)),
        dtype=input_dtype,
        obj_shape=(b_l2,),
        per=(num_aie_columns,),
    )
    C = Out(
        Select(c_col_maj, (N, M), (M, N)),
        dtype=output_dtype,
        obj_shape=(c_l2,),
        per=(num_aie_columns,),
    )
    # A bound limits the compute, not A's or B's DMAs: A's pattern fills all
    # four BD dims. C's drain it limits where ``drains_bounded`` holds it.
    valid = per_call(bounds=M)
    # The last K tile zeroes A's columns and B's rows past the bound.
    valid_k = per_call(bounds=K)
    # Reduction steps per output tile, and output tiles per core.
    k_div_k = per_call(derive=lambda op: op.K // op.tile_k)
    n_tiles = per_call(
        derive=lambda op: (op.M // op.mem_tile_m_c) * (op.N // op.mem_tile_n),
    )
    # Under a bound: the row blocks it covers, and the column tiles of each.
    row_blocks_valid = per_call(derive=lambda op: ceildiv(op.valid, op.mem_tile_m_c))
    col_tiles = per_call(derive=lambda op: op.N // op.mem_tile_n)
    k_valid = per_call(derive=lambda op: op.valid_k)

    def extent_unit(self, buffer: str) -> int:
        return 0  # no extent word: a shortened C drain reads row_blocks_valid

    @property
    def n_a_tiles_per_shim(self) -> int:
        c, rows = self.num_aie_columns, self.n_aie_rows
        return rows // c if c < rows else 1

    @property
    def mem_tile_m_a(self) -> int:
        return self.tile_m * self.n_a_tiles_per_shim

    @property
    def mem_tile_m_c(self) -> int:
        return self.tile_m * self.n_aie_rows

    @property
    def mem_tile_n(self) -> int:
        return self.tile_n * self.num_aie_columns

    def mac_block(self, dev) -> tuple[int, int, int]:
        """Return what ``tile_m``, ``tile_k`` and ``tile_n`` must each be a multiple of.

        mm.cc's r x s x t blocks, two in m and n (four in m on aie2).
        ``dev=None`` assumes aie2p's geometry.
        """
        r, s, t = kernels.mm.mac_dims(  # pyright: ignore[reportFunctionMemberAccess]
            self.input_dtype,
            self.output_dtype,
            device=dev,
            arch=None if dev is not None else "aie2p",
            emulate_bf16_mmul_with_bfp16=self.precision == Precision.MEDIUM,
        )
        aie2 = dev is not None and dev.arch is AIEArch.AIE2
        return (4 if aie2 else 2) * r, s, 2 * t

    def validate(self) -> None:
        # aie2p's geometry: no device is resolved yet, and npu1's is looser.
        min_tile_m, min_tile_k, min_tile_n = self.mac_block(None)
        if self.tile_m is not None and self.tile_m % min_tile_m != 0:
            raise ValueError(
                f"GEMM: tile_m ({self.tile_m}) must be a multiple of {min_tile_m} "
                f"(aie_kernels/linalg/mm_aie2p.h requires m % (2*r) == 0)"
            )
        if self.tile_k % min_tile_k != 0:
            raise ValueError(
                f"GEMM: tile_k ({self.tile_k}) must be a multiple of {min_tile_k} "
                f"(aie_kernels/linalg/mm_aie2p.h requires k % s == 0)"
            )
        if self.tile_n is not None and self.tile_n % min_tile_n != 0:
            raise ValueError(
                f"GEMM: tile_n ({self.tile_n}) must be a multiple of {min_tile_n} "
                f"(aie_kernels/linalg/mm_aie2p.h requires n % (2*t) == 0)"
            )
        din, dout = np.dtype(self.input_dtype), np.dtype(self.output_dtype)
        if np.issubdtype(din, np.integer) != np.issubdtype(dout, np.integer):
            raise ValueError(
                f"GEMM: input_dtype ({din}) and output_dtype ({dout}) must both be "
                "integer or both be float"
            )
        if dout.itemsize < din.itemsize:
            raise ValueError(
                f"GEMM: output_dtype ({dout}) must be at least as wide as input_dtype ({din})"
            )
        # Checked at construction where no tunable is needed; N waits for the columns.
        if self.K % self.tile_k != 0:
            raise ValueError(f"GEMM: K ({self.K}) must be a multiple of {self.tile_k}")
        rows, tile_m = self.n_aie_rows, self.tile_m
        if not rows and self.dev:
            rows, tile_m = self._auto_tiling(self.dev)
        tile_m = tile_m or min_tile_m
        if rows and self.M % (tile_m * rows) != 0:
            raise ValueError(
                f"GEMM: M ({self.M}) must be a multiple of {tile_m * rows}: C is "
                f"tiled into (m * n_aie_rows, n)-sized blocks"
            )

    def _auto_tiling(self, dev) -> tuple[int, int]:
        """Return the rows of ``dev``'s cores C is split over, and ``tile_m``."""
        block, _, _ = self.mac_block(dev)
        rows = len(dev.core_rows)
        widths = [self.tile_m] if self.tile_m else [64, 32, 16, 8]
        return next(
            (
                (r, m)
                for r in (rows >> i for i in range(rows.bit_length()))
                for m in widths
                if m % block == 0 and self.M % (m * r) == 0
            ),
            (rows, self.tile_m or block),
        )

    def held(self, dev, tile_m: int) -> int:
        """Core memory a core of ``dev`` holds at ``tile_m``."""
        m, k, n = tile_m, self.tile_k, self.tile_n
        din = np.dtype(self.input_dtype).itemsize
        dout = np.dtype(self.output_dtype).itemsize
        wider = self.replace(tile_m=m).layout().wider_accumulator
        c = m * n * (dout + 4 if wider else FIFO_DEPTH * dout)
        # A finish chain's scratch, as ``Finish`` holds it: the tile each step
        # reads, in scratch i % 2, one more where its type differs.
        tiles = [self.output_dtype, *(f.written for f in self.finish or ())]
        c += sum(
            m * n * dtype.itemsize
            for _, dtype in dict.fromkeys(
                (i % 2, np.dtype(t)) for i, t in enumerate(tiles[:-1])
            )
        )
        return FIFO_DEPTH * (m * k + k * n) * din + c + STACK_BYTES

    def resolve(self, dev):
        if dev is None:
            raise Unresolvable(
                "GEMM: the rows of cores are the device's; none is bound"
            )
        if self.tile_n is None:
            # The columns 64 (or the widest narrower tile) splits N over, then a
            # B object twice as wide where those columns still split N and a
            # core holds it at the same tile_m: a column broadcasts half as
            # many objects.
            *wider, narrowest = [
                n
                for n in (BASE_TILE_N, BASE_TILE_N // 2, BASE_TILE_N // 4)
                if n % self.mac_block(dev)[2] == 0
            ]
            base = None
            for n in wider:
                try:
                    base = self.replace(tile_n=n).resolve(dev)
                    base.compatible()
                    break
                except Unresolvable:
                    base = None
            if base is None:
                return self.replace(tile_n=narrowest).resolve(dev)
            # Only where the rows a core takes stay: a narrower tile_m would
            # trade the broadcast's objects for fewer MACs a loaded element.
            try:
                doubled = self.replace(
                    tile_n=2 * base.tile_n, num_aie_columns=base.num_aie_columns
                ).resolve(dev)
                doubled.compatible()
            except Unresolvable:
                return base
            return doubled if doubled.tile_m == base.tile_m else base
        rows = len(dev.core_rows)
        cols = self.resolve_columns(
            dev,
            self.num_aie_columns,
            fits=lambda c: self.N % (self.tile_n * c) == 0
            and (c >= rows or rows % c == 0),
        )
        rows, tile_m = self._auto_tiling(dev)
        block, _, _ = self.mac_block(dev)
        # An open tile_m narrows until a core holds its tiles.
        while (
            self.tile_m is None
            and tile_m // 2 % block == 0
            and self.held(dev, tile_m) > dev.core_memory_bytes
        ):
            tile_m //= 2
        new = self.replace(tile_m=tile_m, num_aie_columns=cols, n_aie_rows=rows)
        held = new.held(dev, tile_m)
        if held > dev.core_memory_bytes:
            raise Unresolvable(
                f"GEMM: tile_m={new.tile_m}, tile_k={self.tile_k}, "
                f"tile_n={self.tile_n}: a core holds {held} bytes, past its "
                f"{dev.core_memory_bytes}"
            )
        new = new.replace(
            n_shim_mem_a=min(cols, new.n_aie_rows),
            a_l2=new.mem_tile_m_a * self.tile_k,
            b_l2=self.tile_k * self.tile_n,
            c_l2=new.mem_tile_m_c * self.tile_n,
        )
        return new.replace(
            drains_bounded="valid" in self.bound_values
            and new.row_block_walks is not None
        )

    def compatible(self) -> None:
        if self.N % self.mem_tile_n != 0:
            raise Unresolvable(
                f"GEMM: N ({self.N}) must be a multiple of {self.mem_tile_n}: B is "
                f"tiled into (k, n * num_aie_columns)-sized blocks"
            )
        if self.M % self.mem_tile_m_a != 0:
            raise Unresolvable(
                f"GEMM: M ({self.M}) must be a multiple of {self.mem_tile_m_a}: A is "
                "tiled into (tile_m * n_a_tiles_per_shim, k)-sized blocks"
            )
        cols, rows = self.num_aie_columns, self.n_aie_rows
        if cols < rows and rows % cols:
            raise Unresolvable(
                f"GEMM: {cols} columns do not divide the {rows} rows of cores "
                f"among them, each shim carrying A to as many"
            )
        for step in self.finish or ():
            # Its kernel runs on this GEMM's C tile; the factory refuses one it cannot.
            step.consumer_at(self.tile_m * self.tile_n, self.dev).layout().kernel()

    def design_key(self):
        cls, own = super().design_key()
        # Absent without a finish, so a GEMM that folds nothing keys as before.
        return cls, (own if self.finish else tuple(f for f in own if f[0] != "finish"))

    def fold(self, consumer: Operator, at: int) -> "GEMM | None":
        """Return this GEMM with ``consumer``, a unary elementwise step over C, run on each C tile in its own cores (``Finish``).

        The step's own kernel runs on the bf16 tile it would read apart. A
        step taking another input is not folded: a core's two input channels
        carry A and B.
        """
        if (
            not isinstance(consumer, Elementwise)
            or isinstance(consumer, Rowwise)
            or len(consumer.inputs) != 1
            or np.dtype(self.output_dtype) != np.dtype(bfloat16)
            or np.dtype(consumer.inputs[at].dtype) != np.dtype(self.output_dtype)
        ):
            return None
        step = FinishStep.of(consumer, at)
        if np.dtype(step.written) != np.dtype(self.output_dtype):
            return None
        return self.replace(finish=(*(self.finish or ()), step))

    def array_device(self):
        dev = self.dev
        if dev is None:
            raise Unresolvable("GEMM: array_device() needs a bound device")
        if dev.arch is AIEArch.AIE2:
            return {1: NPU1Col1, 2: NPU1Col2, 4: NPU1}[self.num_aie_columns]()
        return NPU2()

    @property
    def wider_accumulator(self) -> bool:
        """Check whether ``build()`` and ``GEMM.held()`` need an f32 buffer.

        For a bf16 C's partial sums, beside C's own.
        """
        return (self.precision == Precision.HIGHEST or self.accumulate_f32) and (
            np.dtype(self.output_dtype) == np.dtype(bfloat16)
        )

    @property
    def row_block_walks(self) -> list[TensorAccessPattern] | None:
        """Return each lane's C walk with its row blocks a dimension below a unit iteration, the dimension a per-call length sizes.

        None where there is no such walk: a column-major C, more than one
        column tile a lane (the walk then takes every dimension, the blocks
        its iteration), or a walk one descriptor does not hold.
        """
        M, N, rows, n = self.M, self.N, self.mem_tile_m_c, self.tile_n
        if self.c_col_maj or N != self.mem_tile_n:
            return None
        walks = [
            TensorAccessPattern(
                (M, N), col * n, [1, M // rows, rows, n], [0, rows * N, N, 1]
            )
            for col in range(self.num_aie_columns)
        ]
        return walks if all(self.C.fits(w, self.dev) for w in walks) else None

    def matmul(self):
        """Return the m x k x n kernel each core runs."""
        return kernels.linalg.mm(
            self.tile_m,
            self.tile_k,
            self.tile_n,
            input_dtype=self.input_dtype,
            # Wider accumulation keeps the matmul's C in f32 in L1.
            output_dtype=(np.float32 if self.wider_accumulator else self.output_dtype),
            b_col_maj=self.b_col_maj,
            c_col_maj=self.c_col_maj,
            emulate_bf16_mmul_with_bfp16=self.precision == Precision.MEDIUM,
            round_conv_even=True,
        )

    def build(self) -> Built:
        m, k, n = self.tile_m, self.tile_k, self.tile_n
        n_aie_cols = self.num_aie_columns
        n_aie_rows = self.n_aie_rows
        pinned = self.placement is GEMMPlacement.TILES
        a_cols = [2 * i if n_aie_cols == 8 else i for i in range(self.n_shim_mem_a)]
        n_A_tiles_per_shim = n_aie_rows // n_aie_cols if n_aie_cols < n_aie_rows else 1
        input_dtype, output_dtype = self.input_dtype, self.output_dtype
        wider = self.wider_accumulator

        B_l2_ty = self.B.obj_type
        A_l1_ty = np.ndarray[(m, k), np.dtype[input_dtype]]
        B_l1_ty = np.ndarray[(k, n), np.dtype[input_dtype]]
        C_l1_ty = np.ndarray[(m * n,), np.dtype[output_dtype]]

        dtype_acc = np.float32 if wider else output_dtype
        matmul_kernel = self.matmul()
        streams = matmul_kernel.stream_dims
        zero_kernel = kernels.zero(m * n, dtype_acc)
        convert_copy_kernel = None
        if wider:
            fifo_depth_out = 1  # the f32 accumulator is the other buffer
            convert_copy_kernel = kernels.datamovement.convert_copy(m * n)
        else:
            fifo_depth_out = FIFO_DEPTH

        # Each lane's fifo into its memtile split: the host's, or an on-chip feed's.
        A_l3l2_fifos = self.A.fifos(
            FIFO_DEPTH,
            tiles=[
                Tile(a_cols[i], 0) if pinned else None for i in range(self.n_shim_mem_a)
            ],
        )
        A_l2l1_fifos: list[Any] = [None] * n_aie_rows
        B_l3l2_fifos: list[Any] = [None] * n_aie_cols
        B_l2l1_fifos: list[Any] = [None] * n_aie_cols
        C_l1l2_fifos: list[list[Any]] = [[None] * n_aie_cols for _ in range(n_aie_rows)]

        # A folded finish chain, run on each C tile; None, as built before, without.
        finish = Finish(self, m * n, n_aie_rows * n_aie_cols) if self.finish else None

        bounded = self.value("valid").in_scratchpad
        trimmed = bounded and self.drains_bounded
        k_bounded = self.value("valid_k").per_call
        read = [self.k_div_k, self.n_tiles]
        if bounded:
            read += [self.row_blocks_valid, self.col_tiles]
        if k_bounded:
            read.append(self.k_valid)
        rtps = [Rtp(read) for _ in range(n_aie_rows * n_aie_cols)]

        for i in range(self.n_shim_mem_a):
            # Fewer A shims than rows: a shim's tiles split over several rows.
            start_row = i * n_A_tiles_per_shim
            stop_row = start_row + n_A_tiles_per_shim
            of_offsets = [m * k * j for j in range(stop_row - start_row)]
            a_tmp_fifos = A_l3l2_fifos[i].split(
                of_offsets,
                obj_types=[A_l1_ty] * (stop_row - start_row),
                to_stream=[streams.A] * (stop_row - start_row),
                tile=Tile(a_cols[i], 1) if pinned else AnyMemTile,
            )
            for j in range(stop_row - start_row):
                A_l2l1_fifos[j + start_row] = a_tmp_fifos[j]

        c_cores = self.C.fifos(
            FIFO_DEPTH,
            tiles=[Tile(c, 0) if pinned else None for c in range(n_aie_cols)],
            to_stream=streams.C,
            join=Join(
                offsets=[m * n * i for i in range(n_aie_rows)],
                obj_types=[C_l1_ty] * n_aie_rows,
                depths=[fifo_depth_out] * n_aie_rows,
                tiles=[
                    Tile(col, 1) if pinned else AnyMemTile for col in range(n_aie_cols)
                ],
            ),
        )
        for col in range(n_aie_cols):
            for j in range(n_aie_rows):
                C_l1l2_fifos[j][col] = c_cores[col][j]
        for col in range(n_aie_cols):
            B_l3l2_fifos[col] = ObjectFifo(B_l2_ty, depth=FIFO_DEPTH)
            B_l2l1_fifos[col] = (
                B_l3l2_fifos[col]
                .cons()
                .forward(
                    obj_type=B_l1_ty,
                    to_stream=streams.B,
                    tile=Tile(col, 1) if pinned else AnyMemTile,
                )
            )

        def core_fn(
            in_a,
            in_b,
            out_c,
            zero,
            matmul,
            convert_copy,
            k_tail_zero,
            rtp,
            elem_out_internal,
            *chain,
        ):
            words = rtp.read()
            rtp_K_div_k = words[self.k_div_k]
            rtp_n_tiles_per_core = words[self.n_tiles]
            row_blocks = col_tiles = 0
            if bounded:
                row_blocks = words[self.row_blocks_valid]
                col_tiles = words[self.col_tiles]
            # (K tiles, whether they are multiplied), in the order they arrive.
            spans = [(rtp_K_div_k, True)]
            if k_bounded:
                k_bound = words[self.k_valid]
                k_compute = (k_bound + (k - 1)) // k
                last = k_compute - 1
                kept = k_bound - last * k
                spans = [(k_compute, True), (rtp_K_div_k - k_compute, False)]

            def tile(compute: bool):
                # A padding tile makes no C where the drain takes only the
                # computed row blocks.
                makes_c = compute or not trimmed
                if wider:
                    acc = elem_out_internal
                elif finish is not None:
                    # The finish's first scratch tile, which its chain reads.
                    acc = finish.target(tuple(chain), None)
                elif makes_c:
                    acc = c = out_c.acquire(1)
                if compute:
                    zero(acc)
                for count, multiply in spans:
                    for kk in range_(count):
                        elem_in_a = in_a.acquire(1)
                        elem_in_b = in_b.acquire(1)
                        if compute and multiply:
                            if k_bounded:
                                with if_(arith.index_cast(kk, to=last.type) == last):
                                    k_tail_zero(elem_in_a, elem_in_b, kept)
                            matmul(elem_in_a, elem_in_b, acc)
                        in_a.release(1)
                        in_b.release(1)
                if not makes_c:
                    return
                if wider:
                    c = out_c.acquire(1)
                    if compute:
                        target = c if finish is None else finish.target(tuple(chain), c)
                        convert_copy(acc, target, m * n)
                elif finish is not None:
                    c = out_c.acquire(1)
                if compute and finish is not None:
                    finish.run(tuple(chain), c)
                out_c.release(1)

            if bounded:
                for _ in range_(row_blocks):
                    for _ in range_(col_tiles):
                        tile(compute=True)
                for _ in range_(rtp_n_tiles_per_core - row_blocks * col_tiles):
                    tile(compute=False)  # a padding tile
                return
            for _ in range_(rtp_n_tiles_per_core):
                tile(compute=True)

        workers = []
        for row in range(n_aie_rows):
            for col in range(n_aie_cols):
                acc_buffer = None
                if wider:
                    acc_buffer = Buffer(type=np.ndarray[(m * n,), np.dtype[np.float32]])
                workers.append(
                    Worker(
                        core_fn,
                        [
                            A_l2l1_fifos[row].cons(),
                            B_l2l1_fifos[col].cons(),
                            C_l1l2_fifos[row][col].prod(),
                            zero_kernel,
                            matmul_kernel,
                            convert_copy_kernel,
                            matmul_kernel.k_tail if k_bounded else None,
                            rtps[row * n_aie_cols + col],
                            acc_buffer,
                            *(
                                []
                                if finish is None
                                else finish.args(row * n_aie_cols + col)
                            ),
                        ],
                        tile=Tile(col, 2 + row) if pinned else AnyComputeTile,
                    )
                )

        self.B.bind(
            [
                f.prod(tile=Tile(c, 0) if pinned else None)
                for c, f in enumerate(B_l3l2_fifos)
            ]
        )
        return Built(workers, rtps)

    def sequence(self, rt):
        M, K, N = self.M, self.K, self.N
        m, k, n = self.tile_m, self.tile_k, self.tile_n
        n_aie_cols, n_aie_rows = self.num_aie_columns, self.n_aie_rows
        mem_tile_m_A, mem_tile_m_C, mem_tile_n = (
            self.mem_tile_m_a,
            self.mem_tile_m_c,
            self.mem_tile_n,
        )
        c_col_maj, b_col_maj = self.c_col_maj, self.b_col_maj

        # The transfer blocks count descriptors, so B and C are checked against one.
        n_c_col_tiles_per_core = N // mem_tile_n
        n_c_row_tiles_per_core = M // mem_tile_m_C

        # A transfer block's BDs free at its sync: 4 row tiles, 2 col-major.
        tb_max_n_rows = 4 if not c_col_maj else 2

        A_rows = TensorAccessPattern.full((M, K)).tile((mem_tile_m_A, k))
        if b_col_maj:
            B_grid = TensorAccessPattern.full((N, K)).tile((n, k))
            B_tiles = [B_grid[col::n_aie_cols] for col in range(n_aie_cols)]
        else:
            B_grid = TensorAccessPattern.full((K, N)).tile((k, n))
            B_tiles = [
                B_grid[:, col::n_aie_cols].permute((1, 0, 2, 3))
                for col in range(n_aie_cols)
            ]

        # A B fill the compiler splits is not overlapped: 12 of 16 BDs assumes one.
        b_unrolled = not all(self.B.fits(tap, self.dev) for tap in B_tiles)

        # A bounded call's padding tiles make no C, so no drain in a block
        # proves its fills done before their descriptors are reused: each is
        # awaited instead.
        def fill(col, c_row, tg, awaited):
            tile_offset = (c_row * self.n_shim_mem_a + col) % (M // mem_tile_m_A)
            if col < n_aie_rows:
                A_tile = A_rows[tile_offset].repeat(n_c_col_tiles_per_core)
                self.A.fill(A_tile, lane=col, group=tg, wait=awaited)
            self.B.fill(B_tiles[col], lane=col, group=tg, wait=awaited)

        C_grid = (
            TensorAccessPattern.full((N, M)).tile((n, m))
            if c_col_maj
            else TensorAccessPattern.full((M, N)).tile((mem_tile_m_C, n))
        )

        def c_tile(col, c_row_base, c_n_rows):
            if c_col_maj:
                pieces = slice(c_row_base * n_aie_rows, (c_row_base + 1) * n_aie_rows)
                return C_grid[col::n_aie_cols, pieces]
            return C_grid[c_row_base : c_row_base + c_n_rows, col::n_aie_cols]

        # Under a bound, each lane's C one drain sized by the row blocks the
        # call computes, awaited once every fill is.
        trimmed = (
            self.row_block_walks
            if self.drains_bounded and self.value("valid").in_scratchpad
            else None
        )
        if trimmed is not None:
            drains = rt.task_group()
            for col, walk in enumerate(trimmed):
                self.C.drain(
                    walk,
                    lane=col,
                    group=drains,
                    wait=True,
                    length_parameter=self.row_blocks_valid,
                    length_unit=mem_tile_m_C * n,
                )
        tg = rt.task_group()
        for tb in range(ceildiv(n_c_row_tiles_per_core, tb_max_n_rows)):
            for pingpong in [0, 1]:
                row_base = tb * tb_max_n_rows + pingpong * tb_max_n_rows // 2
                current_tb_n_rows = min(
                    [tb_max_n_rows // 2, n_c_row_tiles_per_core - row_base]
                )
                if current_tb_n_rows <= 0:
                    break
                for col in range(n_aie_cols):
                    # A row stride past the BD's 20-bit step: a drain per row-block.
                    C_tiles = (
                        [] if trimmed else [c_tile(col, row_base, current_tb_n_rows)]
                    )
                    if (
                        C_tiles
                        and not c_col_maj
                        and not self.C.fits(C_tiles[0], self.dev)
                    ):
                        C_tiles = [
                            c_tile(col, row_base + r, 1)
                            for r in range(current_tb_n_rows)
                        ]
                    for C_tile in C_tiles:
                        self.C.drain(C_tile, lane=col, group=tg, wait=True)
                    if not b_unrolled:
                        for tile_row in range(current_tb_n_rows):
                            fill(col, row_base + tile_row, tg, trimmed is not None)
                if b_unrolled:
                    # Row-block first: column-first hangs on a full task queue.
                    for tile_row in range(current_tb_n_rows):
                        for col in range(n_aie_cols):
                            fill(col, row_base + tile_row, tg, trimmed is not None)
                if b_unrolled or tb > 0 or (tb == 0 and pingpong > 0):
                    rt.finish(tg)
                    tg = rt.task_group()
        rt.finish(tg)
        if trimmed is not None:
            rt.finish(drains)

    def lane_transfers(self, operand: Operand, dev: Device) -> LaneTransfers | None:
        """Return each lane's whole-buffer walk, the one ``sequence`` emits.

        A's and B's host order never shortens under a bound: ``sequence`` moves
        every tile regardless. C's drain moves the row blocks the call computes
        where ``drains_bounded`` holds it, else every tile.
        """
        M, K, N = self.M, self.K, self.N
        tm, tk, tn = self.tile_m, self.tile_k, self.tile_n
        n_cols, n_shim_a = self.num_aie_columns, self.n_shim_mem_a
        n_row_tiles = M // self.mem_tile_m_c
        n_col_tiles = N // self.mem_tile_n
        if operand is self.A:
            grid = TensorAccessPattern.full((M, K)).tile((self.mem_tile_m_a, tk))
            out = []
            for col in range(n_shim_a):
                lane = grid[col::n_shim_a]
                # The K-sweep of each A row tile is resent once per N column
                # tile: a repeat axis inserted between the row-tile and K axes.
                sizes = [lane.sizes[0], n_col_tiles, *lane.sizes[1:]]
                strides = [lane.strides[0], 0, *lane.strides[1:]]
                tap = TensorAccessPattern(lane.tensor_dims, lane.offset, sizes, strides)
                out.append((col, tap, None, None))
            return out
        if operand is self.B:
            out = []
            for col in range(n_cols):
                if self.b_col_maj:
                    grid = TensorAccessPattern.full((N, K)).tile((tn, tk))
                    lane = grid[col::n_cols]
                else:
                    grid = TensorAccessPattern.full((K, N)).tile((tk, tn))
                    lane = grid[:, col::n_cols].permute((1, 0, 2, 3))
                # B is refetched, unchanged, once per A row tile.
                out.append((col, lane.repeat(n_row_tiles), None, None))
            return out
        if operand is self.C:
            if self.c_col_maj:
                # The M grid axis splits into (row-tile, piece of n_aie_rows),
                # the piece moved outermost: each drain joins n_aie_rows row
                # tiles across the compute rows.
                grid = (
                    TensorAccessPattern.full((N, M))
                    .tile((tn, tm))
                    .split(1, self.n_aie_rows)
                    .permute((1, 0, 2, 3, 4))
                )
            else:
                grid = TensorAccessPattern.full((M, N)).tile((self.mem_tile_m_c, tn))
            walks = (
                self.row_block_walks
                if self.drains_bounded and self.value("valid").in_scratchpad
                else None
            )
            if walks is not None:
                unit = self.mem_tile_m_c * tn
                return [
                    (col, walk, self.row_blocks_valid, unit)
                    for col, walk in enumerate(walks)
                ]
            return [(col, grid[:, col::n_cols], None, None) for col in range(n_cols)]
        return None

    def ops(self) -> int:
        return 2 * self.M * self.K * self.N

    def matmul_calls(self, values: Mapping[str, int]) -> int:
        """Return the fewest matmul kernel calls the busiest core makes in a step.

        At per-call ``values``: each output tile under the bound takes one
        call per K tile under it.
        """
        calls = (
            ceildiv(values.get("valid", self.M), self.tile_m)
            * ceildiv(values.get("valid_k", self.K), self.tile_k)
            * (self.N // self.tile_n)
        )
        return ceildiv(calls, self.n_aie_rows * self.num_aie_columns)

    def reference(self, A, B):
        """Compute ``A @ B`` over the first ``valid_k`` of K, a bounded call's, then its finish chain's."""
        C = self._product(A, B)
        if not self.finish:
            return C
        return finish_reference(self.finish, C, (), self.dev, self.tile_m * self.tile_n)

    def _product(self, A, B):
        """``A @ B`` over the first ``valid_k`` of K, in the output's type."""
        # float32, not mm_ref's float64, which doubles the weight's host copy.
        a = A.astype(np.float32)[:, : self.valid_k]
        b = (B.T if self.b_col_maj else B).astype(np.float32)[: self.valid_k]
        C = np.matmul(b.T, a.T) if self.c_col_maj else np.matmul(a, b)
        return C.astype(self.output_dtype)

    def tolerance(self) -> Tolerance:
        """Return C's roundings, in units of 2^-8 of what each rounds.

        2 of ``|A| @ |B|`` for C's own, 2 per K tile's partial sum but the
        last when C accumulates in bf16, and 2 more for bfp16 inputs;
        measured at no more than 0.83 of this over K = 256-8192 on npu2.
        """
        if np.issubdtype(np.dtype(self.input_dtype), np.integer):
            return Tolerance.exact(note="integer matmul")
        units = 4.0 if self.precision == Precision.MEDIUM else 2.0
        per_tile = (
            np.dtype(self.output_dtype) == np.dtype(bfloat16)
            and not self.wider_accumulator
        )

        def bound(A, B):
            a = A.astype(np.float32)
            b = (B.T if self.b_col_maj else B).astype(np.float32)
            err = units * (np.abs(a) @ np.abs(b))
            if per_tile:
                partial = np.zeros_like(err)
                for k0 in range(0, self.K - self.tile_k, self.tile_k):
                    partial += a[:, k0 : k0 + self.tile_k] @ b[k0 : k0 + self.tile_k]
                    err += 2 * np.abs(partial)
            err *= 2.0**-8
            return err.T if self.c_col_maj else err

        own = Tolerance.bounded(
            bound,
            note=f"{units:g} units of |A| @ |B|"
            + (", 2 of each bf16 partial sum" if per_tile else ""),
        )
        if not self.finish:
            return own
        return Tolerance.bounded(
            finish_bound(
                self.finish,
                own,
                self._product,
                2,
                bfloat16,
                self.dev,
                self.tile_m * self.tile_n,
            ),
            note=f"{own.note}, then each finish step's contract",
        )
