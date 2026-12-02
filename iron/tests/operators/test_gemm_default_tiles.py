# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""GEMM's default tile_n: twice 64 only where a core keeps the rows it takes at 64."""

import pytest
from aie.iron.device import from_name

from iron import Precision
from iron.operators.gemm import GEMM

NPU2 = from_name("npu2", n_cols=8)


@pytest.mark.parametrize(
    "M,precision,tile_m,tile_n",
    [
        # Timed on npu2: 0.62-0.65x of tile_n 64's time, bit-identical.
        (64, Precision.MEDIUM, 16, 128),
        # Doubled, a core would hold it only at tile_m 16: fewer MACs a
        # loaded element, so 64 stays.
        (256, Precision.HIGHEST, 64, 64),
    ],
)
def test_the_default_tile_n_doubles_only_where_tile_m_stays(
    M, precision, tile_m, tile_n
):
    op = GEMM(M=M, K=2048, N=8192, precision=precision).resolved(NPU2)
    assert (op.tile_m, op.tile_n) == (tile_m, tile_n)
