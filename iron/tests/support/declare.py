# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Operators for the declaration and the analysis: rows a graph may bound, and runs of growing length."""

import numpy as np
from aie.iron import In, Out, Worker
from aie.iron.controlflow import range_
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

    A loop whose trips follow the index of the loop around it.
    """

    runs: int = param(array=True)
    tile: int = param(default=64, array=True)
    tiles: int = param(derive=lambda op: op.runs * (op.runs + 1) // 2, repr=False)
    x = In(tiles, tile, dtype=np.float32, obj_shape=(tile,))
    y = Out(tiles, tile, dtype=bfloat16, obj_shape=(tile,))

    def build(self) -> Built:
        (x_end,) = self.x.fifos(2)
        (y_end,) = self.y.fifos(2)

        def core_fn(of_in, of_out, convert):
            for run in range_(self.runs):
                for _ in range_(run + 1):
                    a, o = of_in.acquire(1), of_out.acquire(1)
                    convert(a, o, self.tile)
                    of_in.release(1)
                    of_out.release(1)

        kernel = datamovement.convert_copy(self.tile)
        return Built([Worker(core_fn, [x_end, y_end, kernel])])

    def reference(self, x):
        return np.asarray(x, np.float32).astype(bfloat16)
