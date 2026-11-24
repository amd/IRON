# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

import numpy as np
from aie.iron import In, Out
from aie.iron.kernels import datamovement
from aie.utils.compile.jit.params import param, per_call
from aie.utils.verify import Tolerance

from iron.common import UnaryElementwise
from iron.common.elementwise import CORES, Elementwise
from iron.common.testing import Case, Testing


class Cast(Elementwise):
    """Each float32 element rounded once to bf16, half to even: a sum kept in float32, rounded at its end."""

    test = Testing(
        [
            Case(dict(size=4096, tile_size=1024), id="f32_to_bf16", lower=True),
            Case(
                dict(size=1 << 22, tile_size=4096, num_channels=2),
                id="bench_4mi",
                bench=True,
            ),
        ]
    )

    size: int = param()
    valid = per_call(bounds=size)

    x = In(size, dtype=np.float32, obj_shape=(Elementwise.tile_size,), per=CORES)
    y = Out(size, obj_shape=(Elementwise.tile_size,), per=CORES)

    @property
    def valid_elements(self) -> int:
        return self.valid

    over = UnaryElementwise.over
    merged = UnaryElementwise.merged

    def kernel(self):
        return datamovement.convert_copy(self.tile_size)

    def tolerance(self) -> Tolerance:
        return Tolerance.exact(note="one conv_even rounding, as ml_dtypes rounds")
