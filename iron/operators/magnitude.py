# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

from typing import Any

import numpy as np
from aie.iron import In, Out
from aie.iron.kernels import eltwise
from aie.utils.compile.jit.params import param

from iron.common import Rowwise
from iron.common.elementwise import CORES
from iron.common.testing import Case, Testing


class Magnitude(Rowwise):
    """The magnitude of each row of complex float32 held as `[re | im]`."""

    test = Testing(
        [
            Case(dict(rows=64, width=640, num_aie_columns=1)),
            Case(dict(rows=512, width=640, num_aie_columns=4)),
            lambda cls, dev: [
                Case(dict(rows=4096, width=640, num_aie_columns=dev.cols), bench=True)
            ],
        ],
        # Spectra span many decades and pad with zero bins.
        draw=lambda op: dict(
            given={
                op.x: (
                    np.random.default_rng(42).standard_normal((op.rows, op.width))
                    * 10.0 ** np.random.default_rng(43).uniform(-8, 3, (op.rows, 1))
                    * (np.arange(op.width) % op.tile_size < op.tile_size - 32)
                ).astype(np.float32)
            }
        ),
    )

    width: int = param()
    tile_size: int = param(derive=lambda op: op.width // 2)
    # Its magnitudes' float32, or what a step folded into its cores writes.
    y_dtype: Any = param(
        derive=lambda op: op.finish[-1].written if op.finish else np.float32,
        repr=False,
    )

    x = In(
        Rowwise.rows,
        width,
        dtype=np.float32,
        obj_shape=(width,),
        per=CORES,
    )
    y = Out(
        Rowwise.rows,
        tile_size,
        dtype=y_dtype,
        obj_shape=(tile_size,),
        per=CORES,
    )

    def validate(self) -> None:
        if self.width % 2:
            raise ValueError(
                f"Magnitude: width ({self.width}) is not two halves, re and im"
            )

    def kernel(self):
        return eltwise.magnitude_f32(self.tile_size)
