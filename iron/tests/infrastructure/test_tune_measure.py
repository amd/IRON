# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""``iron.tune.measure``'s device lock, its cache and the pairing of a setting with its default, device-free."""

import json
import math
import subprocess
import sys
import time
from pathlib import Path

import aie.utils as aie_utils
import numpy as np
import pytest
from ml_dtypes import bfloat16

from iron.common.image.callable import WAIT_PER_DISPATCH_US
from iron.operators.elementwise_add import ElementwiseAdd
from iron.operators.relu import ReLU
from iron.operators.silu import SiLU
from iron.tests.support.busy_host import BusyHost, in_child
from iron.tests.support.graphs import Adds
from iron.tune.measure import (
    Cache,
    CheckTooLong,
    CpuWaitRefused,
    Measurement,
    NpuLock,
    Standalone,
    Timing,
    measure,
    sized,
    standard_error,
    time_interleaved,
)


def test_npu_lock_keeps_another_process_out_until_its_outermost_exit(tmp_path):
    path = tmp_path / "npu.lock"
    probe = [
        sys.executable,
        "-c",
        "import fcntl\n"
        f"f = open({str(path)!r}, 'a+')\n"
        "fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)",
    ]
    lock = NpuLock(path)
    with lock:
        with lock:
            assert lock.depth == 2
        held = subprocess.run(probe, capture_output=True).returncode
    released = subprocess.run(probe, capture_output=True).returncode
    assert held != 0 and released == 0
    assert lock.depth == 0 and lock.file is None


def test_a_setting_pairs_with_the_default_timed_in_its_own_batch():
    """Another batch's default, timed later on a drifted clock, does not enter its delta."""
    rounds = np.array([101.0, 103.0, 102.0, 104.0])
    beside = np.array([100.0, 101.0, 101.5, 102.0])
    setting = Measurement(
        float(np.median(rounds)), tuple(rounds), "o", "first", "p", 50, tuple(beside)
    )
    last_default = Measurement(
        200.0, (199.0, 200.0, 201.0, 202.0), "o", "last", "p", 50
    )
    delta, noise = setting.against_default(last_default)
    assert delta == np.median(rounds) - np.median(beside)
    assert noise == standard_error(list(rounds - beside))


def test_a_figure_with_no_default_beside_it_pairs_with_the_given_one():
    own = Measurement(5.0, (4.0, 5.0, 6.0), "o", "a", "p", 50)
    default = Measurement(3.0, (3.0, 3.5, 2.5), "o", "b", "p", 50)
    assert own.against_default(default) == own.difference(default)


def test_a_setting_over_twice_the_fastest_step_stops_after_one_round():
    timing = Timing(rounds=8)
    assert timing.first_round_stops([300.0, 150.0, 290.0, 301.0]) == {3}
    assert timing.first_round_stops([300.0, 150.0, 601.0]) == {2}


def test_a_step_under_the_floor_or_one_round_stops_nothing_early():
    """Two ~5 us winners' first rounds read twice their figures: under the floor, none stops."""
    assert Timing().first_round_stops([12.0, 5.0, 11.0]) == set()
    assert Timing(rounds=1).first_round_stops([300.0, 100.0, 900.0]) == set()


def test_the_default_is_never_stopped_after_one_round():
    assert Timing().first_round_stops([900.0, 150.0]) == set()


def test_a_cap_trims_a_round_s_calls_then_refuses_a_timing_past_it():
    """A run of 20 ms: ten calls a round uncapped, two in 0.19 s, none in 80 ms.

    A capped round's calls are the most whose two warm-up calls and three
    rounds fit the cap at the round time ``sized`` measured, which lies
    between the run's own time and the whole call's. A loaded host that
    stretches the call by more than 3.75 ms makes one call fit; less, the
    bounds hold two and only two.
    """
    took: list[float] = []

    def run() -> None:
        begun = time.perf_counter()
        time.sleep(0.02)
        took.append((time.perf_counter() - begun) * 1e6)

    timing = Timing(rounds=3, calls=10)
    assert sized(timing, [run]).calls == 10
    cap_us = 1.9e5
    begun = time.perf_counter()
    calls = sized(timing, [run], cap_us=cap_us).calls
    whole_us = (time.perf_counter() - begun) * 1e6
    assert (2 + 3 * calls) * took[-1] <= cap_us < (2 + 3 * (calls + 1)) * whole_us
    with pytest.raises(CheckTooLong):
        sized(timing, [run], cap_us=8e4)


def test_a_cached_measurement_names_the_operator_it_timed(tmp_path, npu2):
    cache = Cache("Test NPU", "default", root=tmp_path)
    m = Measurement(3.0, (2.9, 3.1), "abc", "run", "default", 50)
    op = SiLU(size=2048, tile_size=256, num_aie_columns=2).resolved()
    cache.put("k", m, op)
    assert cache.get("k") == m
    (path,) = tmp_path.rglob("k.json")
    named = json.loads(path.read_text())["op"]
    assert named["class"] == "SiLU" and "tile_size" in named["tunables"]
    assert named["params"]["size"] == 2048 and named["params"]["tile_size"] == 256
    cache.put("plain", m)
    assert cache.get("plain") == m


@pytest.mark.supported_devices("npu1", "npu2")
def test_a_per_step_call_is_timed_with_a_cpu_wait_cap_its_dispatches_earn():
    x, w = (np.full(1024, v, bfloat16) for v in (1.0, 0.5))
    graph = Adds(ElementwiseAdd(size=1024, tile_size=128), 64)
    per_step = graph.compile(full_elf=False, x=(1024,), w=(1024,))
    assert per_step.callable.dispatches == 64
    expected = (x.astype(np.float32) + 64 * 0.5).astype(bfloat16)
    assert np.array_equal(np.asarray(per_step(x, w)), expected)
    (stats,) = time_interleaved(
        [per_step.callable], Timing(rounds=2, calls=5), log=lambda _: None
    )
    assert stats.median_us > 0
    if not aie_utils.get_current_device().can_dispatch_full_elf:
        return  # NPU1 has no full-ELF dispatch to compare the cap against.
    whole = graph.compile(full_elf=True, x=(1024,), w=(1024,))
    assert whole.callable.dispatches == 1
    extra = per_step.callable.cpu_wait_cap_us() - whole.callable.cpu_wait_cap_us()
    assert extra == 63 * WAIT_PER_DISPATCH_US


@pytest.mark.supported_devices("npu2")
@pytest.mark.parametrize("floor_us, stopped", [(0.0, True), (math.inf, False)])
def test_measure_stops_a_setting_far_behind_after_one_round(floor_us, stopped):
    """One column against eight over a long vector: several times slower a step.

    With no floor it is timed one round; with an infinite floor both are timed until the existing cutoff.
    """
    default = ReLU(size=2**22, num_aie_columns=8).resolved()
    narrow = ReLU(size=2**22, num_aie_columns=1).resolved()
    logged = []
    timing = Timing(rounds=4, calls=5, first_floor_us=floor_us)
    m = measure([default, narrow], full_elf=True, timing=timing, log=logged.append)
    assert m[1].t_step_us > 2 * m[0].t_step_us, m
    assert len(m[0].round_us) == 4
    assert (len(m[1].round_us) == 1) == stopped, m[1].round_us
    assert m[0].output != "" and m[1].output == m[0].output


def _a_refusal_kept_then_sixteen_probes(tmp: Path) -> dict:
    """``in_child``'s: two settings timed on a busy host and refused, the refusal kept, then sixteen probes of the default and seven more settings loaded and run."""
    default, narrow, *others = (
        ReLU(size=2**22, num_aie_columns=c, num_channels=ch, tile_size=t).resolved()
        for c, ch, t in (
            (8, 1, None),
            (1, 1, None),
            (2, 1, None),
            (4, 1, None),
            (1, 2, None),
            (2, 2, None),
            (4, 2, None),
            (8, 2, None),
            (8, 1, 512),
        )
    )
    with BusyHost():
        try:
            measure([default, narrow], full_elf=True, log=lambda _: None)
        except CpuWaitRefused as e:
            # Kept to the end, as a log handler keeps a record's arguments.
            refused = e
        else:
            return {"refused": False}
    loaded = [
        Standalone(f"loaded{n}_{k}", [op] * n)
        for k, op in enumerate([default, *others])
        for n in (1, 2)
    ]
    matched = []
    for probe in loaded:
        probe.digest()
        for k in range(len(probe.steps)):
            (x,) = probe.inputs(k).values()
            (y,) = probe.written(k).values()
            matched.append(bool(np.array_equal(y, np.maximum(x, 0))))
    return {"refused": refused.__traceback__ is not None, "matched": matched}


@pytest.mark.supported_devices("npu2")
def test_a_batch_refused_on_a_busy_host_leaves_the_next_batch_its_contexts(tmp_path):
    """In a child process, two settings timed on a busy host are refused and the refusal kept: sixteen probes of the default and seven more settings still load and run, as the device holds sixteen contexts."""
    got = in_child(
        "iron.tests.infrastructure.test_tune_measure:_a_refusal_kept_then_sixteen_probes",
        tmp_path,
    )
    assert got["refused"]
    assert len(got["matched"]) == 24 and all(got["matched"])


def _timed_alone(tmp: Path) -> dict:
    """``in_child``'s: one ReLU's setting timed, and how long that took, the guard's refusal included."""
    op = ReLU(size=2**16, num_aie_columns=1).resolved()
    begun = time.perf_counter()
    try:
        measure([op], full_elf=True, log=lambda _: None)
    except CpuWaitRefused:
        pass  # the host's load, not a wait on the parent
    return {"timed_s": time.perf_counter() - begun}


@pytest.mark.supported_devices("npu2")
def test_a_child_s_timing_does_not_wait_on_a_full_elf_this_process_holds(tmp_path):
    """A full ELF's probe run here and kept alive across in_child: its run is released first, so the child's timing returns well inside its timeout rather than waiting on this process, and the probe runs again after, matching numpy."""
    op = ReLU(size=2**16, num_aie_columns=1).resolved()
    kept = Standalone("kept", [op])
    kept.digest()
    got = in_child(
        "iron.tests.infrastructure.test_tune_measure:_timed_alone",
        tmp_path,
        timeout_s=120,
    )
    assert got["timed_s"] < 60
    kept.digest()
    (x,) = kept.inputs(0).values()
    (y,) = kept.written(0).values()
    assert np.array_equal(y, np.maximum(x, 0))
