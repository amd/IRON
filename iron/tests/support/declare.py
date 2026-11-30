# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Operators for the declaration and the analysis: rows a graph may bound, runs of growing length, and two inputs a core takes in turn."""

import numpy as np
from aie.extras.dialects import arith
from aie.helpers.util import np_dtype_to_mlir_type
from aie.iron import Buffer, In, ObjectFifo, Out, Worker
from aie.iron.controlflow import range_, yield_
from aie.iron.kernels import datamovement
from aie.utils.compile.jit.params import param, per_call, tunable, widths
from ml_dtypes import bfloat16

from iron.common import Built, Operator


class Rows(Operator):
    """Rows of ``cols`` elements over ``lanes`` lanes; ``rows`` may be bounded."""

    rows: int = param()
    cols: int = param()
    lanes: int = tunable(default=2, domain=widths)
    valid = per_call(bounds=rows)
    count = per_call(derive=lambda op: op.valid // op.lanes)  # reads the extent
    width = per_call(derive=lambda op: op.cols)  # does not
    x = In(rows, cols, obj_shape=(1, cols), per=(lanes,))
    y = Out(rows, cols, obj_shape=(1, cols), per=(lanes,))

    def build(self) -> Built:
        return Built([])

    def reference(self, x):
        return x


class Triangle(Operator):
    """Float32 tiles rounded to bf16 in ``runs`` runs, run ``r`` of ``r + 1`` tiles.

    A loop whose trips follow the loop around it: its index (``count``
    ``"index"``), a value it carries from run to run (``"carried"``), its
    index through float32 and back (``"floated"``), or a carried value it
    steps through float32 (``"carried_floated"``). ``"shifted"`` runs
    ``64 >> (r - 1)`` tiles instead, a shift by -1 at the first run: poison,
    its program broken; ``"shifted_beside_a_float"`` so too, its run loop
    carrying a float32 its bound never reads.
    """

    runs: int = param(array=True)
    tile: int = param(default=64, array=True)
    count: str = param(default="index", array=True)
    tiles: int = param(derive=lambda op: op.runs * (op.runs + 1) // 2, repr=False)
    x = In(tiles, tile, dtype=np.float32, obj_shape=(tile,))
    y = Out(tiles, tile, dtype=bfloat16, obj_shape=(tile,))

    def build(self) -> Built:
        (x_end,) = self.x.fifos(2)
        (y_end,) = self.y.fifos(2)

        def converted(of_in, of_out, convert, n):
            for _ in range_(n):
                a, o = of_in.acquire(1), of_out.acquire(1)
                convert(a, o, self.tile)
                of_in.release(1)
                of_out.release(1)

        def core_fn(of_in, of_out, convert):
            i32 = np_dtype_to_mlir_type(np.int32)
            f32 = np_dtype_to_mlir_type(np.float32)
            if self.count in ("carried", "carried_floated"):
                first = arith.constant(1, index=True)
                for _, (n,), _ in range_(self.runs, iter_args=[first]):
                    converted(of_in, of_out, convert, n)
                    if self.count == "carried":
                        yield_([n + 1])
                    else:
                        whole = arith.sitofp(f32, arith.index_cast(n, to=i32))
                        stepped = arith.addf(whole, arith.constant(1.0, f32))
                        yield_([arith.index_cast(arith.fptosi(i32, stepped))])
                return
            if self.count == "shifted_beside_a_float":
                zero = arith.constant(0.0, f32)
                for run, (_,), _ in range_(self.runs, iter_args=[zero]):
                    n = arith.shrsi(arith.constant(64, index=True), run - 1)
                    converted(of_in, of_out, convert, n)
                    yield_([arith.sitofp(f32, arith.index_cast(run, to=i32))])
                return
            for run in range_(self.runs):
                n = run + 1
                if self.count == "floated":
                    whole = arith.index_cast(n, to=i32)
                    n = arith.fptosi(i32, arith.sitofp(f32, whole))
                elif self.count == "shifted":
                    n = arith.shrsi(arith.constant(64, index=True), run - 1)
                converted(of_in, of_out, convert, n)

        kernel = datamovement.convert_copy(self.tile)
        return Built([Worker(core_fn, [x_end, y_end, kernel])])

    def reference(self, x):
        return np.asarray(x, np.float32).astype(bfloat16)


class Coded(Operator):
    """Float32 tiles rounded to bf16 in ``len(rows)`` runs of ``rows[r]`` tiles each.

    The core decodes run ``r``'s count from three words: ``rows[0]`` for the
    first run, and for each other ``base`` plus its 2-bit code, ``codes``
    sixteen runs a word, by comparisons, selects, shifts and masks on the
    run's index.
    """

    rows: tuple[int, ...] = param(array=True)
    tile: int = param(default=64, array=True)
    tiles: int = param(derive=lambda op: sum(op.rows), repr=False)
    x = In(tiles, tile, dtype=np.float32, obj_shape=(tile,))
    y = Out(tiles, tile, dtype=bfloat16, obj_shape=(tile,))

    def validate(self) -> None:
        base = min(self.rows[1:], default=0)
        if len(self.rows) > 16 or any(n - base > 3 for n in self.rows[1:]):
            raise ValueError(
                f"Coded: {self.rows} past the first are not 2-bit codes over "
                f"{base}, sixteen runs at most"
            )

    def build(self) -> Built:
        (x_end,) = self.x.fifos(2)
        (y_end,) = self.y.fifos(2)
        base = min(self.rows[1:], default=0)
        codes = sum((n - base) << 2 * r for r, n in enumerate(self.rows) if r)

        def core_fn(of_in, of_out, convert):
            i32 = np_dtype_to_mlir_type(np.int32)
            first, low = arith.constant(self.rows[0], i32), arith.constant(base, i32)
            word = arith.constant(codes, i32)
            for run in range_(len(self.rows)):
                r = arith.index_cast(run, to=i32)
                code = arith.shrsi(word, r * 2) & 3
                for _ in range_(arith.select(r == 0, first, low + code)):
                    a, o = of_in.acquire(1), of_out.acquire(1)
                    convert(a, o, self.tile)
                    of_in.release(1)
                    of_out.release(1)

        kernel = datamovement.convert_copy(self.tile)
        return Built([Worker(core_fn, [x_end, y_end, kernel])])

    def reference(self, x):
        return np.asarray(x, np.float32).astype(bfloat16)


class Ramp(Operator):
    """Float32 tiles rounded to bf16 in ``runs`` runs: run ``r`` a ``w`` tile, then ``r + 1`` tiles of ``x``, then two more.

    A loop whose trips follow its run's index beside one that runs alike,
    each run opened by a tile of another fifo: its order shows each entry's
    count.
    """

    runs: int = param(array=True)
    tile: int = param(default=64, array=True)
    # The run count read from a buffer the core writes itself: one the
    # program does not fix.
    hidden: bool = param(default=False, array=True)
    tiles: int = param(
        derive=lambda op: op.runs * (op.runs + 1) // 2 + 2 * op.runs, repr=False
    )
    written: int = param(derive=lambda op: op.tiles + op.runs, repr=False)
    x = In(tiles, tile, dtype=np.float32, obj_shape=(tile,))
    w = In(runs, tile, dtype=np.float32, obj_shape=(tile,))
    y = Out(written, tile, dtype=bfloat16, obj_shape=(tile,))

    def build(self) -> Built:
        (x_end,) = self.x.fifos(2)
        (w_end,) = self.w.fifos(2)
        (y_end,) = self.y.fifos(2)

        def core_fn(of_x, of_w, of_y, convert, count):
            runs = self.runs
            if count is not None:
                count[0] = self.runs
                runs = count[0]
            for run in range_(runs):
                a, o = of_w.acquire(1), of_y.acquire(1)
                convert(a, o, self.tile)
                of_w.release(1)
                of_y.release(1)
                for _ in range_(run + 1):
                    a, o = of_x.acquire(1), of_y.acquire(1)
                    convert(a, o, self.tile)
                    of_x.release(1)
                    of_y.release(1)
                for _ in range_(2):
                    a, o = of_x.acquire(1), of_y.acquire(1)
                    convert(a, o, self.tile)
                    of_x.release(1)
                    of_y.release(1)

        kernel = datamovement.convert_copy(self.tile)
        count = Buffer(np.ndarray[(1,), np.dtype[np.int32]]) if self.hidden else None
        return Built([Worker(core_fn, [x_end, w_end, y_end, kernel, count])])

    def reference(self, x, w):
        x, w = np.asarray(x, np.float32), np.asarray(w, np.float32)
        rows, at = [], 0
        for run in range(self.runs):
            rows += [w[run : run + 1], x[at : at + run + 3]]
            at += run + 3
        return np.concatenate(rows).astype(bfloat16)


class Forwarded(Operator):
    """Each float32 tile of ``b`` rounded to bf16, after ``burst`` tiles of ``a`` its core takes and drops; each input forwarded through a memtile.

    The core takes ``burst`` of ``a``'s tiles, then ``b``'s, in one order;
    past what the placer reads of one period (4096 uses), one channel does
    not serve the two in turn.
    """

    tiles: int = param(array=True)
    burst: int = param(default=1, array=True)
    tile: int = param(default=1024, array=True)
    bursts: int = param(derive=lambda op: op.tiles * op.burst, repr=False)
    a = In(bursts, tile, dtype=np.float32, obj_shape=(tile,))
    b = In(tiles, tile, dtype=np.float32, obj_shape=(tile,))
    y = Out(tiles, tile, dtype=bfloat16, obj_shape=(tile,))

    def build(self) -> Built:
        hosts = [ObjectFifo(op.obj_type, depth=2) for op in (self.a, self.b)]
        a_end, b_end = (host.cons().forward(depth=2) for host in hosts)
        (y_end,) = self.y.fifos(2)

        def core_fn(of_a, of_b, of_y, convert):
            for _ in range_(self.tiles):
                for _ in range_(self.burst):
                    of_a.acquire(1)
                    of_a.release(1)
                b, o = of_b.acquire(1), of_y.acquire(1)
                convert(b, o, self.tile)
                of_b.release(1)
                of_y.release(1)

        kernel = datamovement.convert_copy(self.tile)
        self.a.bind(hosts[0].prod())
        self.b.bind(hosts[1].prod())
        return Built([Worker(core_fn, [a_end.cons(), b_end.cons(), y_end, kernel])])

    def reference(self, a, b):
        return np.asarray(b, np.float32).astype(bfloat16)
