# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Throughput: the bottleneck actor and one trip around a cycle, from the analysis and measured runs."""

import dataclasses
from fractions import Fraction

import aie.utils as aie_utils
import pytest

from iron.common.declare import Profile
from iron.common.declare.composition import Entry, Hold, Region
from iron.common.graph.clock import kernel_cycles
from iron.common.graph.record import Recording
from iron.common.graph.sdf import analyze
from iron.common.image.step import Edge, EdgeKind
from iron.operators.elementwise_add import ElementwiseAdd
from iron.operators.elementwise_mul import ElementwiseMul
from iron.operators.silu import SiLU
from iron.tests.support import sequences, toys_edges, toys_schedule
from iron.tests.support import toys_dataflow as toys
from iron.tests.support.toys_edges import member
from iron.tune.autotune import Timed
from iron.tune.search import measure

pytestmark = pytest.mark.usefixtures("device")

# Elements a measured toy moves: its cores' work, not a call's dispatch, sets its time.
MEASURED = 1 << 18


def test_a_kernel_is_priced_only_on_the_npu_it_is_built_for(device):
    """A kernel's cycles are traced on its own NPU: built for any other than the one attached, or with none attached, its pricing waits.

    So the analysis has no knee there, and candidates proposes the depth
    doublings alone rather than failing on the device.
    """
    runtime = aie_utils.DefaultNPURuntime
    attached = None if runtime is None else runtime.device().resolve().name
    if device.resolve().name == attached:
        pytest.skip(f"{attached} is attached, so its kernels are traced")
    add = ElementwiseAdd(size=256, num_aie_columns=1, tile_size=256)
    with pytest.raises(NotImplementedError, match="it is built for attached"):
        kernel_cycles(add.kernel(), add.scalars())


# npu1's waits on host 203.
@pytest.mark.supported_devices("npu2")
def test_every_core_is_priced_its_kernels_own_scalars_and_calls(device):
    """A norm feeding two GEMVs: every core is priced by its kernel's traced cycles.

    RMSNorm's kernel takes its epsilon at run time, the norm's own; GEMV's
    writes a slice of its output tile a call, so it is traced over the
    calls that fill the tile.
    """
    norm, gate, up = toys_schedule.two_gemv_window(columns=1, channels=1)
    recording = toys_schedule.two_gemv_window_recording("priced", norm, gate, up)
    region = Region(
        (member(norm), member(gate), member(up)),
        (
            Edge(0, "y", 1, "B", kind=EdgeKind.STREAM),
            Edge(0, "y", 2, "B", kind=EdgeKind.STREAM),
        ),
    )
    analysis = analyze(region, recording, device)
    priced = [
        max(costs)
        for costs, kernels in zip(analysis.costs, analysis.kernels, strict=True)
        if kernels
    ]
    assert len(priced) == 3
    assert all(cycles > 0 for cycles in priced)
    assert (0, (norm.epsilon,)) in [
        call for actor in analysis.calls for made in actor if made for call in made
    ]


def test_a_scan_block_is_priced_at_the_rows_its_core_computes(device):
    """A scan bounded to 3 of its 8 rows, 2 a block: the analysis reads each block's live rows off the core's program.

    The core computes them as ``clamp(n - 2b, 0, 2)``, 2, 1, 0 and 0 for
    each of its two slices' four blocks. Writing none, it is priced before
    each input it frees the calls since the one before: a block's call
    before the next block's first row, the last block's before its slice.
    """
    recording, region = toys_edges.scan_bounded(rows=8, block_rows=2)
    analysis = analyze(region, recording, device, {"n": 3})
    (calls,) = [c for k, c in zip(analysis.kernels, analysis.calls) if k]
    live = [((0, (rows,)),) for rows in (2, 1, 0, 0)]
    per_slice = [(), (), live[0], (), live[1], (), live[2], (), live[3]]
    assert calls == per_slice * 2


def test_a_core_is_priced_every_kernel_call_before_its_work(device):
    """A GEMV whose core calls its kernel once a row pair, freeing its vector once a call: priced every call before that one free, not one."""
    norm, gate, up = toys_schedule.two_gemv_window(columns=1, channels=1)
    recording = toys_schedule.two_gemv_window_recording("priced", norm, gate, up)
    region = Region(
        (member(norm), member(gate), member(up)),
        (
            Edge(0, "y", 1, "B", kind=EdgeKind.STREAM),
            Edge(0, "y", 2, "B", kind=EdgeKind.STREAM),
        ),
    )
    analysis = analyze(region, recording, device)
    resolved = gate.resolved(device)
    rows = resolved.M // resolved.num_aie_columns // resolved.num_channels
    counts = [
        [len(made) for made in calls]
        for kernels, calls in zip(analysis.kernels, analysis.calls)
        if kernels and "matvec" in kernels[0].name
    ]
    assert counts == [[rows // resolved.tile_size_input]] * 2


# npu1's waits on host 203.
@pytest.mark.supported_devices("npu2")
def test_steps_on_one_core_cost_each_its_own_kernel_in_turn(device):
    """Two SiLUs on one core, eight tiles a core: each pass runs both, so the pair's period is twice the steps' apart.

    Each step's kernel is priced before its own outputs, the second's
    drained to the host as the first's feed the second.
    """
    size = 2048 * 8 * 2
    first = SiLU(size=size, tile_size=2048, num_aie_columns=2)
    second = SiLU(size=size, tile_size=2048, num_aie_columns=2)
    recording = Recording.of_steps(
        "two_silus",
        sequences.steps((first, "x", "h"), (second, "h", "y")),
        ["x"],
        ["y"],
    )
    apart = Region((member(first), member(second)), (Edge(0, "y", 1, "x"),))
    joined = apart.held(0, Hold.L1)
    assert joined.workers == ((0, 1),)
    assert (
        analyze(joined, recording, device).period
        == 2 * analyze(apart, recording, device).period
    )


@pytest.mark.supported_devices("npu1", "npu2")
def test_unbalanced_pipeline_period_is_the_bottleneck_actors(device):
    """``add -> SiLU -> mul`` at uneven widths, SiLU at one column against the others' two: a positive period, bounded by the narrower, slower actor."""
    add = ElementwiseAdd(size=512, tile_size=128, num_aie_columns=2)
    silu = SiLU(size=512, tile_size=128, num_aie_columns=1)
    mul = ElementwiseMul(size=512, tile_size=128, num_aie_columns=2)
    region = toys.add_silu_mul_region(add, silu, mul)
    recording = toys.add_silu_mul_recording("bottleneck", add, silu, mul)
    analysis = analyze(region, recording, device)
    assert analysis.consistent
    assert isinstance(analysis.period, Fraction)
    assert analysis.period > 0


@pytest.mark.supported_devices("npu1", "npu2")
def test_narrowing_the_bottleneck_actor_raises_the_period(device):
    """Narrowing SiLU, the bottleneck (several times add's cycles a call), from two columns to one raises the period."""
    add = ElementwiseAdd(size=512, tile_size=128, num_aie_columns=2)
    wide = SiLU(size=512, tile_size=128, num_aie_columns=2)
    narrow = SiLU(size=512, tile_size=128, num_aie_columns=1)
    mul = ElementwiseMul(size=512, tile_size=128, num_aie_columns=2)
    wide_region = toys.add_silu_mul_region(add, wide, mul)
    narrow_region = toys.add_silu_mul_region(add, narrow, mul)
    wide_recording = toys.add_silu_mul_recording("wide-bottleneck", add, wide, mul)
    narrow_recording = toys.add_silu_mul_recording(
        "narrow-bottleneck", add, narrow, mul
    )
    wide_period = analyze(wide_region, wide_recording, device).period
    narrow_period = analyze(narrow_region, narrow_recording, device).period
    assert narrow_period > wide_period


@pytest.mark.supported_devices("npu1", "npu2")
def test_widening_a_non_bottleneck_actor_leaves_the_period_unchanged(device):
    """Widening ``add``, which is not the bottleneck, from one column to two leaves the period unchanged; SiLU alone still bounds it."""
    narrow_add = ElementwiseAdd(size=512, tile_size=128, num_aie_columns=1)
    wide_add = ElementwiseAdd(size=512, tile_size=128, num_aie_columns=2)
    silu = SiLU(size=512, tile_size=128, num_aie_columns=1)
    mul = ElementwiseMul(size=512, tile_size=128, num_aie_columns=1)
    narrow_region = toys.add_silu_mul_region(narrow_add, silu, mul)
    wide_region = toys.add_silu_mul_region(wide_add, silu, mul)
    narrow_recording = toys.add_silu_mul_recording("narrow-add", narrow_add, silu, mul)
    wide_recording = toys.add_silu_mul_recording("wide-add", wide_add, silu, mul)
    narrow_period = analyze(narrow_region, narrow_recording, device).period
    wide_period = analyze(wide_region, wide_recording, device).period
    assert narrow_period == wide_period


@pytest.mark.supported_devices("npu1", "npu2")
def test_measured_seconds_a_call_tracks_the_analyzed_period(device):
    """Narrowing the bottleneck's tunable, as a profile edit over one recorded toy, raises both the analyzed period and the measured seconds a call.

    ``measure``'s paired runs against a ``base`` profile are how the
    analysis's period is held to a real clock; this is the timing half of
    the bottleneck check above, restored once ``measure`` names what to
    pair against what. Large enough that the cores' work, not the call's
    dispatch, sets the time a call; staged, as a two-column lane meeting a
    one-column one needs.
    """
    add = ElementwiseAdd(size=MEASURED, tile_size=128, num_aie_columns=2)
    silu = SiLU(size=MEASURED, tile_size=128, num_aie_columns=2)
    mul = ElementwiseMul(size=MEASURED, tile_size=128, num_aie_columns=2)
    recording = toys.add_silu_mul_recording("measured-period", add, silu, mul)
    wide_region = toys.add_silu_mul_region(add, silu, mul, kind=EdgeKind.STAGED)
    narrow_region = Region(
        parts=(
            wide_region.parts[0],
            dataclasses.replace(
                wide_region.parts[1],
                tunables={"num_aie_columns": 1, "tile_size": silu.tile_size},
            ),
            wide_region.parts[2],
        ),
        edges=wide_region.edges,
    )
    wide_period = analyze(wide_region, recording, device).period
    narrow_period = analyze(narrow_region, recording, device).period
    assert narrow_period > wide_period
    wide_profile = Profile()
    wide_profile.add_entry(Entry(root=wide_region))
    narrow_profile = Profile()
    narrow_profile.add_entry(Entry(root=narrow_region))
    measured = measure(narrow_profile, wide_profile, [Timed(recording)], device)
    assert measured.ratio > 1.0
    assert measured.seconds > measured.base_seconds


@pytest.mark.supported_devices("npu1", "npu2")
def test_feedback_loop_period_is_one_trip_around_the_cycle(device):
    """The running-sum loop: a positive period, the time one trip around the cycle takes, independent of how many cycles the call runs."""
    region, add = toys.running_sum()
    recording = toys.running_sum_recording("cycle-period", add, carried=True)
    analysis = analyze(region, recording, device)
    assert analysis.period > 0
