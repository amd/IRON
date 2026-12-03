# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""GEMV reading its weight through a view of short runs, on a device.

``w.at(...)`` takes 16 elements of every 32 of a wider weight's rows. GEMV's
lanes walk whole rows of the view, so each walk runs on across the view's
runs (``viewed``): the device reads each run where the weight lays it.
"""

import numpy as np
import pytest
from aie.helpers.taplib import TensorAccessPattern
from aie.utils.verify import compare
from ml_dtypes import bfloat16

import iron
from iron.operators.gemv import GEMV

M = K = 1024
RUN = 16

pytestmark = [
    pytest.mark.usefixtures("npu2"),  # a bound device, restored
    pytest.mark.supported_devices("npu2"),
]

TUNABLES = dict(
    num_aie_columns=8, num_channels=1, tile_size_input=8, tile_size_output=128
)


class Viewed(iron.Graph):
    def body(self, w, x):
        runs = TensorAccessPattern(
            (M, 2 * K), 0, [M, K // RUN, RUN], [2 * K, 2 * RUN, 1]
        )
        return GEMV.step(w.at(runs, (M, K)), x, **TUNABLES)


class Whole(iron.Graph):
    def body(self, a, x):
        return GEMV.step(a, x, **TUNABLES)


def test_a_view_of_short_runs_reads_each_run_where_the_weight_lays_it():
    """The view's product is the product of its runs gathered on the host, bit for bit, and within GEMV's tolerance of the reference."""
    rng = np.random.default_rng(0)
    w = rng.standard_normal((M, 2 * K)).astype(bfloat16)
    x = rng.standard_normal(K).astype(bfloat16)
    gathered = np.ascontiguousarray(
        w.reshape(M, K // RUN, 2 * RUN)[:, :, :RUN].reshape(M, K)
    )
    viewed = Viewed()
    got = np.asarray(viewed.compile(w=(M, 2 * K), x=(K,))(w, x))
    whole = np.asarray(Whole().compile(a=(M, K), x=(K,))(gathered, x))
    assert np.array_equal(got.view(np.uint16), whole.view(np.uint16))
    want = viewed.reference(w, x)
    verdict = compare(got, want, GEMV(M=M, K=K, **TUNABLES).tolerance())
    assert verdict, verdict.detail
