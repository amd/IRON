# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

import numpy as np
from aie.iron import In
from aie.iron.kernels import datamovement

from iron.common import UnaryElementwise
from iron.common.elementwise import CORES, Sweep
from iron.common.testing import Testing


class Convert(UnaryElementwise):
    """Float32 rounded once to bf16, half to even, as GEMM rounds its float32 sums."""

    test = Testing(Sweep())

    x = In(
        UnaryElementwise.size,
        dtype=np.float32,
        obj_shape=(UnaryElementwise.tile_size,),
        per=CORES,
    )

    def kernel(self):
        return datamovement.convert_copy(self.tile_size)
