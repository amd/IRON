# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""GEMM row blocks and per-call row bounds.

A prompt chunk projects ``x[:n]``: the cores compute the row blocks ``n``
covers and pass the rest through. One compiled graph is driven at bounds
on both sides of a row block, long ones before short ones and back, so a
count one call left must not reach the next; on an xclbin, whose cores
outlive the call, that is the runtime parameter the sequence writes.
"""

import re
from itertools import groupby

import numpy as np
import pytest
from aie.iron.device import from_name
from aie.utils.verify import compare
from ml_dtypes import bfloat16

from iron import Precision
from iron.common.design import OperatorDesign
from iron.operators.gemm import GEMM, GEMMPlacement
from iron.tests.support.graphs import Project

M, K, N = 512, 512, 512
BOUNDS = (M, 1, 300, 64, 65, M, 17, 128, 3)


@pytest.mark.parametrize(
    "full_elf",
    [
        pytest.param(None, id="full_elf", marks=pytest.mark.supported_devices("npu2")),
        pytest.param(
            False,
            id="xclbin",
            marks=pytest.mark.supported_devices("npu1", "npu2"),
        ),
    ],
)
def test_the_rows_of_a_bound_are_computed(full_elf):
    project = Project().compile(x=(M, K), w=(N, K), full_elf=full_elf)
    op = GEMM(M=M, K=K, N=N, b_col_maj=True, precision=Precision.MEDIUM)
    tolerance = op.resolved().tolerance()

    rng = np.random.default_rng(0)
    for n in BOUNDS:
        x = rng.standard_normal((M, K)).astype(bfloat16)
        w = rng.standard_normal((N, K)).astype(bfloat16)
        got = np.asarray(project(x, w, n=n)).reshape(M, N)
        verdict = compare(
            got[:n],
            op.reference(x[:n], w),
            tolerance,
            bound=tolerance.bound(x[:n], w),
        )
        assert verdict, f"n={n}: {verdict.detail}"


@pytest.mark.parametrize(
    "m,k,columns,b_col_maj,c_col_maj,input_wait_groups",
    [
        pytest.param(128, 6144, 8, True, True, 0, id="one-group"),
        pytest.param(256, 6144, 8, True, True, 1, id="two-groups"),
        pytest.param(384, 6144, 8, True, True, 2, id="three-groups"),
        pytest.param(512, 6144, 8, True, True, 3, id="four-groups"),
        pytest.param(256, 4096, 8, True, True, 0, id="k4096"),
        pytest.param(256, 6144, 4, True, True, 0, id="four-columns"),
        pytest.param(256, 6144, 8, False, False, 0, id="row-major"),
        pytest.param(256, 6144, 8, True, False, 0, id="b-column-major"),
        pytest.param(256, 6144, 8, False, True, 0, id="c-column-major"),
    ],
)
def test_gemm_dma_completion(m, k, columns, b_col_maj, c_col_maj, input_wait_groups):
    """Check that each group starts its tasks, awaits completion, then frees."""
    op = GEMM(
        M=m,
        K=k,
        N=2048,
        precision=Precision.HIGHEST,
        output_dtype=np.float32,
        tile_m=32,
        tile_k=64,
        tile_n=64,
        num_aie_columns=columns,
        b_col_maj=b_col_maj,
        c_col_maj=c_col_maj,
        placement=GEMMPlacement.SHIMS,
    ).resolved(from_name("npu2", n_cols=columns))
    ir = str(OperatorDesign(op, full_elf=False).module())
    operations = list(
        re.finditer(
            r"(%\w+) = aiex\.dma_configure_task_for @([ABC])_"
            r"|aiex\.dma_(start|await|free)_task\((%\w+)\)",
            ir,
        )
    )
    operands = {op[1]: op[2] for op in operations if op[1]}
    assert set(operands.values()) == {"A", "B", "C"}

    events = [("configure", op[1]) if op[1] else (op[3], op[4]) for op in operations]
    starts = [task for kind, task in events if kind == "start"]
    assert starts == list(operands)
    phases = [
        list(events)
        for _, events in groupby(
            events, key=lambda event: event[0] in {"configure", "start"}
        )
    ]
    assert len(phases) >= 2 and len(phases) % 2 == 0
    if input_wait_groups:
        assert len(phases) == 2 * (input_wait_groups + 1)

    for group, (start_phase, completion_phase) in enumerate(
        zip(phases[::2], phases[1::2], strict=True)
    ):
        tasks = [task for kind, task in start_phase if kind == "start"]
        waits = [
            ("await", task)
            for task in tasks
            if operands[task] == "C" or group < input_wait_groups
        ]
        frees = [("free", task) for task in tasks]
        assert tasks and waits
        assert start_phase == [
            (kind, task) for task in tasks for kind in ("configure", "start")
        ], f"DMA task group {group}"
        assert completion_phase == waits + frees, f"DMA task group {group}"
