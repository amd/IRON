# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

import numpy as np
from aie.iron import In
from aie.iron.kernels import datamovement

from iron.common import UnaryElementwise
from iron.common.elementwise import CORES, Sweep
from iron.common.testing import Testing

# Rounding's edges, each held to ml_dtypes' cast: infinities, NaNs, bf16's
# subnormals (float32's own and those float32 normals land on), the largest
# float32 (past bf16's largest, so infinity), and ties either side of even.
SPECIALS = np.array(
    [
        np.inf,
        -np.inf,
        np.nan,
        -np.nan,
        1.4e-45,
        -1.4e-45,
        5e-41,
        1e-39,
        -1e-39,
        1.1754942e-38,
        1.1754944e-38,
        3.4028235e38,
        -3.4028235e38,
        1.00390625,
        1.01171875,
        -1.00390625,
    ],
    np.float32,
)


def with_specials(size: int) -> np.ndarray:
    """Return ``size`` float32 normal draws, every seventh one of ``SPECIALS`` in turn."""
    x = (np.random.default_rng(42).standard_normal(size) * 4).astype(np.float32)
    x[::7] = np.resize(SPECIALS, len(x[::7]))
    return x


class Convert(UnaryElementwise):
    """Float32 rounded once to bf16, half to even, as GEMM rounds its float32 sums."""

    test = Testing(Sweep(), draw=lambda op: dict(given={op.x: with_specials(op.size)}))

    x = In(
        UnaryElementwise.size,
        dtype=np.float32,
        obj_shape=(UnaryElementwise.tile_size,),
        per=CORES,
    )

    def kernel(self):
        return datamovement.convert_copy(self.tile_size)
