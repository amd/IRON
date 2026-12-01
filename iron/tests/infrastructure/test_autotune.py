# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""An operator shape's settings timed alone, on the NPU.

An operator timed and searched from the command line, and the kernel bounds
that spare a setting its timing.
"""

import os
import subprocess
import sys

import aie.utils as aie_utils
import numpy as np
import pytest

from iron import Profile
from iron.operators import ElementwiseAdd
from iron.operators.gemm import GEMM
from iron.tune.autotune import Shape, settings, time_shape
from iron.tune.measure import Cache, Timing, platform, time_kernels

SIZE = 8192
TILE = 256

pytestmark = [pytest.mark.supported_devices("npu2"), pytest.mark.extensive]


def test_one_operator_is_timed_and_searched_from_the_command_line(tmp_path):
    """Each setting timed and printed, then the call searched alone (``search``), the profile it keeps printed and written."""
    out = tmp_path / "found.json"
    run = subprocess.run(
        [
            sys.executable,
            "-m",
            "iron.tune.cli",
            "ElementwiseAdd",
            f"size={SIZE}",
            f"tile_size={TILE}",
            "--rounds=1",
            "--calls=5",
            "--budget=60",
            f"--out={out}",
        ],
        env=os.environ | {"NPU_CACHE_HOME": str(tmp_path / "cache")},
        capture_output=True,
        text=True,
    )
    assert run.returncode == 0, run.stderr
    printed = [line for line in run.stdout.splitlines() if " us" in line]
    assert len(printed) > 1
    assert sum("(recorded)" in line for line in printed) == 1
    assert '{"entries": [' in run.stdout
    assert Profile.load(out).dumps() in run.stdout


def test_a_setting_cached_as_the_default_is_judged_against_the_next_one(tmp_path):
    # Given four columns, the first search records (4 columns, its channels)
    # as its default; given those channels, the second searches the columns
    # from its own recorded width and meets four columns in the cache.
    dev = aie_utils.ensure_current_device()
    report = platform()
    cache = Cache(report["Name"], report["Power Mode"], root=tmp_path / "c")
    first = ElementwiseAdd(size=SIZE, tile_size=TILE, num_aie_columns=4)
    channels = first.resolved(dev).num_channels
    trials = []
    for op in (first, ElementwiseAdd(size=SIZE, tile_size=TILE, num_channels=channels)):
        shape = Shape(op)
        shape.members.append((op, [(1.0, {})], {}))
        trials = time_shape(
            shape,
            dev,
            full_elf=True,
            timing=Timing(rounds=2, calls=5),
            cache=cache,
            log=lambda _: None,
        )
    four = [t for t in trials if t.tunables.get("num_aie_columns") == 4]
    assert four and all(np.isfinite(t.delta_us) for t in four)


def test_a_kernel_is_traced_once_per_device(tmp_path):
    dev = aie_utils.ensure_current_device()
    report = platform()
    cache = Cache(report["Name"], report["Power Mode"], root=tmp_path / "c")
    fn = GEMM(M=256, K=256, N=256, precision="highest").resolved(dev).layout().matmul()
    logged: list[str] = []
    first = time_kernels([fn], cache, logged.append)
    again = time_kernels([fn], cache, logged.append)
    assert first == again and first[fn.recipe_key] > 0
    assert sum("tracing" in line for line in logged) == 1


def test_a_gemm_setting_its_kernels_cannot_make_faster_is_not_timed(tmp_path):
    """With no kernel timings at hand, the shape's kernels are traced; a setting whose busiest core alone takes longer than the best found is skipped."""
    dev = aie_utils.ensure_current_device()
    report = platform()
    op = GEMM(M=512, K=512, N=512, precision="highest", num_aie_columns=4)
    shape = Shape(op)
    shape.members.append((op, [(1.0, {})], {}))
    logged: list[str] = []
    trials = time_shape(
        shape,
        dev,
        full_elf=True,
        timing=Timing(rounds=2, calls=5),
        cache=Cache(report["Name"], report["Power Mode"], root=tmp_path / "c"),
        cycles={},
        core_mhz=aie_utils.DefaultNPURuntime.core_mhz,
        log=logged.append,
    )
    skipped = sum(
        int(line.split()[0])
        for line in logged
        if "slower by their kernel alone" in line
    )
    assert any("tracing" in line for line in logged)
    assert skipped > 0 and len(trials) + skipped <= len(settings(op, dev, shape.pinned))
