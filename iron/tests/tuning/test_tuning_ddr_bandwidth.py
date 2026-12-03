# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""DDR bandwidth: the device's read ceiling, each weight-bound toy's share of it, and a phased call's period, which waits on the device's measured rates."""

from __future__ import annotations

import dataclasses

import aie.utils as aie_utils
import numpy as np
import pytest

from iron.common.declare.composition import Hold
from iron.common.graph.sdf import analyze
from iron.common.testing import run_test, vectors
from iron.tests.support import toys_dataflow as toys
from iron.tune.costmodel import CostModel
from iron.tune.ddr import (
    PER_STREAM,
    READ_K,
    READ_ROWS,
    Ceiling,
    Curve,
    off_line,
    read_gemv,
    read_gemvs,
)
from iron.tune.measure import platform

# (columns, channels) requested per nominal stream count; ``read_gemv`` takes
# the widest the device's shim DMAs admit, so the achieved count (read back
# off the resolved operator) is what is recorded against, never the request.
_REQUESTED = {1: (1, 1), 2: (2, 1), 4: (4, 1), 8: (8, 1), 16: (8, 2)}


def _timed(op) -> dict[str, float]:
    """Run ``op`` checked against its reference, then timed; return what the timing records."""
    timed: dict[str, float] = {}
    errors = run_test(
        op, vectors(op), tolerance=op.tolerance(), record=timed.__setitem__
    )
    assert not errors, {name: verdict.detail for name, verdict in errors.items()}
    return timed


@pytest.mark.extensive
@pytest.mark.supported_devices("npu1", "npu2")
@pytest.mark.parametrize("nominal_streams", sorted(_REQUESTED))
def test_ddr_read_ceiling_against_stream_count(
    nominal_streams, record_property, device
):
    """The ceiling: a large weight-bound GEMV's achieved read bandwidth at each stream count the device supports."""
    columns, channels = _REQUESTED[nominal_streams]
    op = read_gemv(8192 // nominal_streams, columns, channels, device)
    record_property("Requested streams", nominal_streams)
    record_property("Achieved streams", op.num_aie_columns * op.num_channels)
    for name, value in _timed(op).items():
        record_property(name, value)


@pytest.mark.extensive
@pytest.mark.supported_devices("npu1", "npu2")
@pytest.mark.parametrize("nominal_streams", [1, 4, 8])
def test_weight_bound_toy_reports_its_share_of_the_ceiling(
    nominal_streams, record_property, device
):
    """A smaller weight-bound GEMV, at the same stream count as a ceiling row, records its bandwidth as a fraction of that row's.

    The ceiling row runs first in this test (not shared across tests, so each
    is self-contained and free of ordering assumptions), then the toy; the
    ratio is recorded, never asserted, since it is a finding to attribute
    (IRON's access pattern, mlir-aie's defaults, or the hardware).
    """
    columns, channels = _REQUESTED[nominal_streams]
    ceiling = _timed(read_gemv(8192 // nominal_streams, columns, channels, device))
    toy = _timed(read_gemv(2048 // nominal_streams, columns, channels, device))
    record_property("Ceiling bandwidth GB/s", ceiling["Bandwidth"])
    record_property("Toy bandwidth GB/s", toy["Bandwidth"])
    record_property("Toy share of ceiling", toy["Bandwidth"] / ceiling["Bandwidth"])


def test_a_size_off_the_line_the_others_make_is_found_and_a_clean_curve_passes():
    """Latencies host 203's npu1 measured (us, at ``PER_STREAM``'s bf16 a stream): a Copy's largest size 2.5x slow throughout, beside clean ones."""
    moved = [2 * n for n in PER_STREAM]
    assert off_line(moved, [157.6, 313.5, 543.4, 2678.4]) == 3
    assert off_line(moved, [151.8, 284.5, 555.8, 1764.7]) == 3
    assert off_line(moved, [148.8, 292.3, 563.2, 1130.7]) is None
    # GEMV reading, 4 streams: its two runs' slopes 10% apart, each on its line.
    assert off_line(moved, [106.0, 161.4, 304.0, 571.2]) is None
    assert off_line(moved, [103.3, 163.2, 310.1, 618.7]) is None
    # The smallest size slow, or a middle one.
    assert off_line(moved, [400.0, 292.3, 563.2, 1130.7]) == 0
    assert off_line(moved, [148.8, 292.3, 900.0, 1130.7]) == 2
    # npu2's "Latency" (each dispatch less the empty dispatch's median) at
    # 350d9824: a run whose empty dispatches came out slow reads low, even
    # below zero, so a size under the line is off it too.
    assert off_line(moved, [25.6, 49.6, 98.0, 167.2]) == 3
    assert off_line(moved, [26.3, 49.1, 93.3, -21.6]) == 3
    assert off_line(moved, [65.3, -21.4, 173.3, 318.8]) == 1


def test_a_slow_size_behind_a_bend_kept_alike_is_found_past_it():
    """npu2's two-stream GEMV read (us at 256 KB..2 MB a stream), its 2 MB bend under the line kept alike, the others checked past it."""
    moved = [2 * n for n in PER_STREAM]
    for clean in (
        [85.9, 118.5, 175.5, 235.0],
        [94.1, 121.6, 172.9, 236.0],
        [88.2, 119.3, 164.5, 236.8],
    ):
        assert off_line(moved, clean) == 3
        assert off_line(moved, clean, alike={3}) is None
    # 512 KB slow 1.5x and 1 MB 1.3x: the bend is still the furthest off, and
    # stopping at it keeps a rate 18% high; past it, 512 KB is named.
    slowed = [88.2, 119.3 * 1.5, 164.5 * 1.3, 236.8]
    assert off_line(moved, slowed) == 3
    assert off_line(moved, slowed, alike={3}) == 1


# npu1 (host 203) Copy dispatch latencies (us), 20 separate runs of 50 timed calls a size in
# the order measured, at 256 KB, 512 KB and 1 MB a stream (run 11) and 2 MB (run 10).
_NPU1_RUNS = {
    1: [
        [279.3, 271.9, 270.8, 271.2, 275.8, 272.1, 271.0, 272.4, 271.4, 286.4]
        + [269.0, 270.4, 270.3, 271.0, 270.1, 270.5, 266.7, 270.5, 300.5, 271.2],
        [422.3, 445.4, 1236.6, 403.8, 405.3, 408.0, 449.1, 402.9, 401.6, 399.9]
        + [402.4, 412.8, 405.8, 408.7, 413.0, 717.7, 403.4, 404.8, 399.5, 397.6],
        [753.5, 666.4, 675.0, 671.9, 3106.7, 703.2, 3012.8, 706.6, 852.5, 745.2]
        + [724.2, 667.4, 3195.7, 2430.9, 775.9, 703.7, 721.1, 735.5, 714.9, 693.6],
        [1262.4, 3206.7, 1235.3, 3300.2, 3293.8, 3309.4, 2268.2, 1284.6, 3241.3]
        + [2412.5, 1268.1, 3219.0, 3124.2, 3032.3, 1520.7, 1355.4, 2919.4, 2127.9]
        + [2059.3, 1203.7],
    ],
    3: [
        [273.6, 278.8, 281.1, 280.8, 276.7, 283.1, 276.6, 277.2, 278.0, 283.7]
        + [279.0, 303.7, 273.8, 275.4, 276.2, 271.1, 272.2, 272.9, 261.7, 268.2],
        [412.9, 410.6, 412.7, 409.7, 422.9, 413.0, 414.2, 404.8, 410.1, 390.0]
        + [401.4, 413.7, 411.6, 389.8, 422.0, 413.5, 406.8, 397.0, 412.8, 413.9],
        [700.2, 723.0, 684.6, 3162.8, 858.0, 661.5, 663.7, 795.1, 673.1, 723.1]
        + [718.9, 711.8, 666.7, 662.9, 761.6, 706.1, 667.5, 721.8, 3164.5, 665.7],
        [2077.7, 2054.8, 2127.3, 2168.2, 2117.0, 1260.8, 3279.7, 3307.6, 3345.9]
        + [1267.1, 3321.0, 3335.0, 1269.7, 1351.5, 3016.6, 2763.0, 1222.2, 3058.5]
        + [3242.9, 3380.8],
    ],
}


def test_a_curve_fits_each_sizes_fastest_run_so_npu1s_slow_runs_are_no_rate():
    """npu1's Copy runs flip to slow levels about 1 ms apart: through each size's fastest the curve is on its line at 1.23 B/cycle, where medians put 2 MB off it."""
    moved = [2 * n for n in PER_STREAM]
    hz = 1600e6
    for channels, rows in _NPU1_RUNS.items():
        assert round(Curve(moved[:3], [list(r) for r in rows[:3]]).rate(hz), 2) == 1.23
        every = Curve(moved, [list(r) for r in rows])
        assert every.off() is None
        assert 1.18 < every.rate(hz) < 1.23
        assert Curve(moved, [[float(np.median(r))] for r in rows]).off() == 3
    # One window of RUNS runs a size: the median of three lands on a slow
    # run at 1 MB (3012.8 us), its fastest does not.
    window = Curve(moved, [r[4:7] for r in _NPU1_RUNS[1]])
    assert window.latencies[:3] == [271.0, 405.3, 703.2]
    # Its 2 MB runs are slow all three, and measured again the fast one
    # among the next three puts it on the line: no bend, never kept alike.
    assert window.off() == 3
    assert not window.add(3, _NPU1_RUNS[1][3][7:10])
    assert window.off() is None
    assert window.latencies[3] == 1284.6
    first = Curve(moved, [r[:3] for r in _NPU1_RUNS[3]])
    assert first.off() == 3
    assert not first.add(3, _NPU1_RUNS[3][3][3:6])
    assert first.off() is None
    assert 1.15 < first.rate(hz) < 1.23


def test_only_a_size_under_the_line_measured_alike_again_is_the_curves_own():
    """npu2's two-stream read bends under the line at 2 MB, alike again; npu1's Copy at 2 MB read slow alike twice over the line, which once stored 0.382."""
    moved = [2 * n for n in PER_STREAM]
    bend = Curve(moved, [[85.9], [118.5], [175.5], [235.0]])
    assert bend.off() == 3
    assert bend.add(3, [236.3])
    assert bend.off() is None and bend.alike == {3}
    slow = Curve(moved, [[259.7], [410.0], [735.4], [3237.6]])
    assert slow.off() == 3
    assert not slow.add(3, [3193.9])
    assert slow.off() == 3 and not slow.alike
    with pytest.raises(ValueError, match="2097152 B stays off the line"):
        slow.rate(1600e6)


def test_a_read_width_is_measured_under_the_streams_it_places_and_a_duplicate_is_skipped(
    device,
):
    """npu1 places 4 columns: 8x1 places at 4x1, measured already, so skipped; 8x2 places at 3x2, kept as 6 streams. npu2 places 8x2 at 7x2, 14 streams."""
    skipped: list[str] = []
    placed = read_gemvs(device, skipped.append)
    want = {"npu1": [1, 2, 4, 6], "npu2": [1, 2, 4, 8, 14]}[device.name]
    assert sorted(placed) == want
    for streams, ops in placed.items():
        assert {op.num_aie_columns * op.num_channels for op in ops} == {streams}
    if device.name == "npu1":
        (line,) = skipped
        assert "placed at 4x1, whose 4 streams are measured" in line
    else:
        assert not skipped


def test_a_new_curve_that_moves_a_stored_figure_far_is_named_and_one_within_noise_is_not():
    """Host 203's npu1 run 2 against its repeat (Copy's slow runs), and npu2's stored curves against its re-measure on dispatch times."""
    run2 = Ceiling(
        1600.0,
        {2: 0.70, 4: 0.45, 6: 1.17, 8: 0.47, 12: 0.47, 16: 1.30},
        {4096: 1.17, 256: 1.23, 1024: 1.34, 16384: 1.28},
        {1: 2.47, 2: 2.45, 4: 2.20, 6: 2.32},
    )
    repeat = Ceiling(
        1600.0,
        {2: 1.13, 4: 1.31, 6: 1.29, 8: 1.27, 12: 1.25, 16: 1.28},
        {4096: 1.29, 256: 0.81, 1024: 0.45, 16384: 1.03},
        {1: 2.48, 2: 2.51, 4: 2.20},
    )
    moved = repeat.moved(run2)
    assert [line.split(":")[0] for line in moved] == [
        "mixed 2",
        "mixed 4",
        "mixed 8",
        "mixed 12",
        "objects 256",
        "objects 1024",
        "objects 16384",
        "read 6",
    ]
    assert "0.450 stored, 1.310 now (+191%)" in moved[1]
    assert moved[-1] == "read 6: 2.320 stored, not measured now"
    stored = Ceiling(
        1800.0,
        {2: 4.031, 4: 4.041, 6: 4.021, 8: 4.017, 12: 3.635, 16: 2.973},
        {4096: 4.021, 256: 4.249, 1024: 4.111, 16384: 4.062},
        {1: 7.346, 2: 7.297, 4: 6.338, 8: 3.814, 14: 2.242},
    )
    measured = Ceiling(
        1800.0,
        {2: 3.992, 4: 3.975, 6: 4.000, 8: 3.955, 12: 3.601, 16: 2.945},
        {4096: 4.000, 256: 4.373, 1024: 4.182, 16384: 3.951},
        {1: 7.438, 2: 7.350, 4: 6.067, 8: 3.994, 14: 2.241},
    )
    assert measured.moved(stored) == []
    # A stored figure of zero or less is no rate, named as such.
    broken = dataclasses.replace(stored, read={**stored.read, 1: 0.0, 8: -18.449})
    assert measured.moved(broken) == [
        "read 1: 0.000 stored, no rate",
        "read 8: -18.449 stored, no rate",
    ]


def test_a_store_keeps_a_pass_only_where_an_earlier_one_agrees():
    """npu2's measures at b86712b5 and 46cba831 agree; a pass slow throughout, or at its largest size alone, agrees with none."""
    measured = Ceiling(
        1800.0,
        {2: 3.992, 4: 3.975, 6: 4.000, 8: 3.955, 12: 3.601, 16: 2.945},
        {4096: 4.000, 256: 4.373, 1024: 4.182, 16384: 3.951},
        {1: 7.438, 2: 7.350, 4: 6.067, 8: 3.994, 14: 2.241},
    )
    final = Ceiling(
        1800.0,
        {2: 4.018, 4: 3.985, 6: 3.980, 8: 3.973, 12: 3.571, 16: 2.928},
        {4096: 3.980, 256: 4.362, 1024: 4.112, 16384: 3.886},
        {1: 6.689, 2: 6.801, 4: 5.845, 8: 4.041, 14: 2.249},
    )
    assert Ceiling.agreed([measured, final]) is final
    assert Ceiling.agreed([measured]) is None
    moved = [2 * n for n in PER_STREAM]
    # The two-stream read, slow 1.5x throughout: its shape is the clean run's,
    # only the bend off the line, and measured slow again it is kept alike.
    bent = [88.2, 119.3, 164.5, 236.8]
    assert off_line(moved, [t * 1.5 for t in bent]) == off_line(moved, bent) == 3
    slow = dataclasses.replace(measured, read={**measured.read, 2: 7.350 / 1.5})
    assert Ceiling.agreed([slow, measured]) is None
    assert "read 2: 4.900 stored, 7.350 now (+50%)" in measured.moved(slow)
    # The run 7.350 is fitted to, its largest size slow 1.25x: no size off
    # the line off_line fits, but over its own line of the others, and the
    # rate 30% low.
    row = [92.2, 119.5, 159.5, 233.5]
    straightened = row[:3] + [row[3] * 1.25]
    assert off_line(moved, straightened) is None
    assert Curve(moved, [[t] for t in straightened]).suspect() == 3
    rate = 7.350 * np.polyfit(moved, row, 1)[0] / np.polyfit(moved, straightened, 1)[0]
    low = dataclasses.replace(measured, read={**measured.read, 2: rate})
    assert Ceiling.agreed([low, measured]) is None
    assert "read 2: 5.120 stored, 7.350 now (+44%)" in measured.moved(low)


# Host 203's npu1 run 13, three first-store attempts (bytes a stream a cycle at 1600 MHz):
# attempt 1's two passes and attempt 3's two.
_RUN13 = {
    "a1p1": (
        (1.203, 1.205, 1.198, 1.259, 1.194, 1.109),
        (1.297, 1.183, 1.214),
        (2.431, 2.453, 2.351, 2.262),
    ),
    "a1p2": (
        (1.197, 1.158, 0.951, 1.192, 1.249, 1.181),
        (1.233, 1.175, 1.132),
        (2.443, 2.421, 2.127, 2.468),
    ),
    "a3p1": (
        (1.258, 1.210, 1.213, 1.261, 1.252, 1.099),
        (1.305, 1.187, 1.203),
        (2.411, 2.444, 2.424, 2.211),
    ),
    "a3p2": (
        (1.134, 1.277, 1.280, 1.168, 1.138, 1.257),
        (1.238, 1.150, 1.269),
        (2.422, 2.412, 2.299, 2.564),
    ),
}


def _run13(name: str) -> Ceiling:
    """Return run 13's pass ``name`` as a ceiling: Copy's 1-8 channels, 3 channels' objects, GEMV's placed streams."""
    mixed, objects, read = _RUN13[name]
    return Ceiling(
        1600.0,
        dict(zip((2, 4, 6, 8, 12, 16), mixed)),
        {**dict(zip((256, 1024, 16384), objects)), 4096: mixed[2]},
        dict(zip((1, 2, 4, 6), read)),
    )


def test_npu1s_passes_store_once_two_agree_and_never_merge():
    """Run 13's pairs disagree, one a slow 2 MB point (mixed 6 at 0.951) and one GEMV's 6 streams on a slow level (+16%); a third pass agreeing with the first stores that third."""
    a1p1, a1p2, a3p1, a3p2 = (_run13(n) for n in _RUN13)
    assert Ceiling.agreed([a1p1, a1p2]) is None
    assert [line.split(":")[0] for line in a1p2.moved(a1p1)] == [
        "mixed 6",
        "objects 4096",
    ]
    assert Ceiling.agreed([a3p1, a3p2]) is None
    assert a3p2.moved(a3p1) == ["read 6: 2.211 stored, 2.564 now (+16%)"]
    # A third pass, here attempt 3's first: it agrees with attempt 1's first.
    assert Ceiling.agreed([a1p1, a1p2, a3p1]) is a3p1
    # A pass that refused agrees with none; the two after it still can.
    assert Ceiling.agreed([None, a1p1, a3p1]) is a3p1
    assert Ceiling.agreed([a1p1, None, a1p2]) is None


def test_of_two_agreeing_passes_the_faster_whole_pass_is_stored():
    """npu1's run 16: GEMV's 6 streams sat on the slow level at their two small sizes in the second pass, reading 2.459 against the first's 2.233, within ``MOVED`` of it; the first pass is stored, first or second."""
    moved = [r * READ_K * 2 for r in READ_ROWS]
    fast_us, slow_us = [209.8, 288.4, 450.6, 724.4], [251.8, 320.0, 436.6, 719.8]
    base = _run13("a3p1")
    first, second = (
        dataclasses.replace(
            base,
            read={**base.read, 6: Curve(moved, [[t] for t in us]).rate(1.6e9)},
            latencies={"read": {6: us}},
        )
        for us in (fast_us, slow_us)
    )
    assert (round(first.read[6], 3), round(second.read[6], 3)) == (2.233, 2.459)
    assert first.moved(second) == second.moved(first) == []
    assert Ceiling.agreed([first, second]) is first
    assert Ceiling.agreed([second, first]) is first
    assert Ceiling.agreed([None, second, first]) is first
    # A ceiling as stored keeps no latencies: it ranks after a measured pass.
    stored = dataclasses.replace(second, latencies={})
    assert Ceiling.agreed([stored, second]) is second
    assert Ceiling.agreed([second, stored]) is second


def test_a_fastest_run_over_its_line_of_the_others_is_measured_again():
    """npu1's run 13, Copy 3 channels at 2 MB a stream: its fastest run of 1464 us sat between the fast and slow levels; off_line's best line takes it as 1 MB's dip, over its own line of the others it is measured again."""
    moved = [2 * n for n in PER_STREAM]
    level = Curve(moved, [[259.0], [414.6], [665.3], [1464.0]])
    assert level.off() is None
    assert level.suspect() == 3
    assert level.over(3) > 0.25
    # Attempt 1's clean first pass, Copy at 1, 2, 3 and 4 channels: none over.
    for row in (
        [270.0, 407.0, 678.5, 1223.5],
        [255.9, 400.1, 673.2, 1210.5],
        [262.2, 396.4, 665.7, 1219.2],
        [273.2, 389.7, 667.0, 1178.4],
    ):
        assert Curve(moved, [[t] for t in row]).suspect() is None
    # npu2's 8-stream read over its line at 2 MB, its 256 KB raised by the
    # dispatch floor (dev-lm_ddr_replace_scratch.log): measured again, never
    # refused for it.
    floor = Curve(moved, [[140.9], [159.8], [227.9], [375.0]])
    assert floor.suspect() == 3 and floor.off() is None
    # Measured again twice its fastest does not fall (375.9 and 380.5 us,
    # local/gates/dev-lm_ddr*.log): settled after the second, measured no more.
    assert not floor.add(3, [375.9])
    assert not floor.settled and floor.suspect() == 3
    assert not floor.add(3, [380.5])
    assert floor.settled == {3} and floor.suspect() is None
    # npu1's run 13, Copy 3 channels at objects of 1024: its slow 2 MB level
    # stalls through one re-measure, then its fast run comes.
    slow = Curve(moved, [[262.3], [392.6], [670.6], [3158.0, 2025.5, 3308.9]])
    assert slow.suspect() == 3
    slow.add(3, [2569.3, 3190.5, 3114.1])
    assert not slow.settled and slow.suspect() == 3
    slow.add(3, [1229.1])
    assert slow.suspect() is None and not slow.settled
    # Measured again (runs of the same Copy at 2 MB, run 10), a fast run among
    # the level's puts it on the line.
    assert not level.add(3, _NPU1_RUNS[3][3][3:6])
    assert level.suspect() is None and not level.settled


@pytest.mark.parametrize("rates", [None, {}], ids=["unmeasured", "empty"])
def test_a_phased_period_waits_on_the_devices_measured_rates(rates, device):
    """``add -> SiLU -> mul`` with an edge through host memory runs in two phases.

    Without the device's DDR rates, or with none in them, its period names
    what it waits on.
    """
    add, silu, mul = toys.add_silu_mul(size=1 << 12, tile=128, cols=2)
    region = toys.add_silu_mul_region(add, silu, mul).held(0, Hold.DDR)
    recording = toys.add_silu_mul_recording("through_host", add, silu, mul)
    with pytest.raises(NotImplementedError, match="measured DDR rates"):
        analyze(region, recording, device, None, rates).period


# npu2's: the part, power mode and clock are the attached NPU's.
@pytest.mark.supported_devices("npu2")
def test_a_stored_ceiling_is_read_only_on_the_part_and_clock_it_was_measured_on(
    tmp_path, device
):
    """Rates kept for the attached part in its power mode, at its core clock, are read; another part's, or at another clock, are not measured here."""
    report = platform()
    part, mode = report["Name"], report["Power Mode"]
    here = Ceiling(
        float(aie_utils.DefaultNPURuntime.core_mhz), {2: 4.0}, {256: 4.2}, {1: 7.3}
    )
    elsewhere = dataclasses.replace(here, core_mhz=here.core_mhz / 2)
    for kept, read in (
        ({part: {mode: here.as_json()}}, here),
        ({"NPU Elsewhere": {mode: here.as_json()}}, None),
        ({part: {mode: elsewhere.as_json()}}, None),
    ):
        CostModel(ddr=kept).save(device.name, tmp_path)
        assert Ceiling.stored(device.name, tmp_path) == read
