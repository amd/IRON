# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Runtime schedule: how a region's transfers run, and what waits for what."""

from __future__ import annotations

import dataclasses
import re

import pytest
from aie.dialects.aie import get_target_model
from aie.helpers.taplib import TensorAccessPattern

from iron.common.declare.composition import (
    Edge as CompositionEdge,
)
from iron.common.declare.composition import (
    Entry,
    Member,
    Refinement,
    Region,
    RuntimePlan,
    Schedule,
)
from iron.common.declare.profile import Profile
from iron.common.design.runtime import chunked
from iron.common.graph.compiled import apply_profile, unbuilt_image
from iron.common.graph.record import Recording
from iron.common.image.compose import Composition
from iron.common.image.packaging import Plan
from iron.common.image.step import EdgeKind
from iron.operators.elementwise_add import ElementwiseAdd
from iron.operators.gemv import GEMV
from iron.operators.silu import SiLU
from iron.tests.support import sequences, toys_schedule
from iron.tests.support.fusable import (
    gemv_silu_mul,
    gemv_silu_mul_recording,
    silu_mul,
    silu_mul_recording,
)
from iron.tests.support.toys_edges import member
from iron.tests.support.tuning import planned_by_candidates, unbuilt
from iron.tune.autotune import Timed
from iron.tune.fusions import Applied
from iron.tune.search import check, fit, search


def _window_region(
    waits="barrier", overlap="none", chunks=1, in_flight=None, chained=False
):
    gemv, silu, mul = gemv_silu_mul(M=256, cols=4, tile=64)
    members = (member(gemv), member(silu), member(mul))
    edges = (
        CompositionEdge(0, "C", 1, "x", kind=EdgeKind.STREAM),
        CompositionEdge(1, "y", 2, "a", kind=EdgeKind.STREAM),
    )
    runtime = RuntimePlan(
        waits=waits,
        overlap=overlap,
        chunks=chunks,
        in_flight=in_flight,
        chained=chained,
    )
    region = Region(parts=members, edges=edges, runtime=runtime)
    recording = gemv_silu_mul_recording("runtime_window", gemv, silu, mul)
    return region, recording


def _skip_region(phases=None):
    add, norm, proj, add2 = toys_schedule.skip()
    members = (member(add), member(norm), member(proj), member(add2))
    edges = (
        CompositionEdge(0, "y", 1, "x", kind=EdgeKind.STAGED),
        CompositionEdge(0, "y", 3, "b", kind=EdgeKind.STAGED),
        CompositionEdge(1, "y", 2, "B", kind=EdgeKind.STAGED),
        CompositionEdge(2, "C", 3, "a", kind=EdgeKind.STAGED),
    )
    region = Region(parts=members, edges=edges, phases=phases)
    recording = toys_schedule.skip_recording("runtime_skip", add, norm, proj, add2)
    return region, recording


def test_waits_axis_round_trips_and_is_proposed(tmp_path, device):
    """``RuntimePlan.waits`` (barrier, per_channel) round-trips through a profile and is a candidate."""
    for waits in ("barrier", "per_channel"):
        region, recording = _window_region(waits=waits)
        entry = Entry(root=region)
        profile = Profile()
        profile.add_entry(entry)
        profile.save(tmp_path / f"waits_{waits}.json")
        loaded = Profile.load(tmp_path / f"waits_{waits}.json")
        assert loaded.entries() == [entry]
        assert planned_by_candidates(region, [Timed(recording)], device).entries() == [
            entry
        ]


def test_overlap_axis_round_trips_and_is_proposed(tmp_path, device):
    """``RuntimePlan.overlap`` (none, prefetch, pipelined) round-trips and is a candidate."""
    for overlap in ("none", "prefetch", "pipelined"):
        region, recording = _window_region(overlap=overlap)
        entry = Entry(root=region)
        profile = Profile()
        profile.add_entry(entry)
        profile.save(tmp_path / f"overlap_{overlap}.json")
        loaded = Profile.load(tmp_path / f"overlap_{overlap}.json")
        assert loaded.entries() == [entry]
        assert planned_by_candidates(region, [Timed(recording)], device).entries() == [
            entry
        ]


def test_chunks_axis_round_trips_and_is_proposed(tmp_path, device):
    """``RuntimePlan.chunks`` (phases repeated within one call) round-trips and is a candidate."""
    for chunks in (1, 2, 4):
        region, recording = _window_region(chunks=chunks)
        entry = Entry(root=region)
        profile = Profile()
        profile.add_entry(entry)
        profile.save(tmp_path / f"chunks_{chunks}.json")
        loaded = Profile.load(tmp_path / f"chunks_{chunks}.json")
        assert loaded.entries() == [entry]
        assert planned_by_candidates(region, [Timed(recording)], device).entries() == [
            entry
        ]


def test_in_flight_axis_round_trips_and_is_proposed(tmp_path, device):
    """``RuntimePlan.in_flight`` (tasks per channel; None for the queue depth) round-trips and is a candidate."""
    depth = get_target_model(device.resolve()).get_dma_task_queue_depth()
    for in_flight in (1, depth // 2 or 1, depth):
        region, recording = _window_region(in_flight=in_flight)
        entry = Entry(root=region)
        profile = Profile()
        profile.add_entry(entry)
        profile.save(tmp_path / f"in_flight_{in_flight}.json")
        loaded = Profile.load(tmp_path / f"in_flight_{in_flight}.json")
        assert loaded.entries() == [entry]
        assert planned_by_candidates(region, [Timed(recording)], device).entries() == [
            entry
        ]


def test_chained_axis_round_trips_and_is_proposed(tmp_path, device):
    """``RuntimePlan.chained`` (one task with chained BDs vs many tasks) round-trips and is a candidate."""
    for chained in (False, True):
        region, recording = _window_region(chained=chained)
        entry = Entry(root=region)
        profile = Profile()
        profile.add_entry(entry)
        profile.save(tmp_path / f"chained_{chained}.json")
        loaded = Profile.load(tmp_path / f"chained_{chained}.json")
        assert loaded.entries() == [entry]
        assert planned_by_candidates(region, [Timed(recording)], device).entries() == [
            entry
        ]


def test_burst_and_transfer_bytes_round_trip_and_are_proposed(tmp_path, device):
    """``RuntimePlan.burst`` and ``transfer_bytes`` (DDR access shape) round-trip and are candidates, each burst one the device's shim DMA has."""
    lengths = get_target_model(device.resolve()).get_shim_burst_lengths()
    for burst, transfer_bytes in (
        (None, None),
        (lengths[-2], 4096),
        (lengths[-1], 8192),
    ):
        gemv, silu, mul = gemv_silu_mul(M=256, cols=4, tile=64)
        runtime = RuntimePlan(burst=burst, transfer_bytes=transfer_bytes)
        members = (member(gemv), member(silu), member(mul))
        edges = (
            CompositionEdge(0, "C", 1, "x", kind=EdgeKind.STREAM),
            CompositionEdge(1, "y", 2, "a", kind=EdgeKind.STREAM),
        )
        region = Region(parts=members, edges=edges, runtime=runtime)
        entry = Entry(root=region)
        recording = gemv_silu_mul_recording("runtime_burst", gemv, silu, mul)
        profile = Profile()
        profile.add_entry(entry)
        profile.save(tmp_path / f"burst_{burst}_{transfer_bytes}.json")
        loaded = Profile.load(tmp_path / f"burst_{burst}_{transfer_bytes}.json")
        assert loaded.entries() == [entry]
        assert planned_by_candidates(region, [Timed(recording)], device).entries() == [
            entry
        ]


def test_phase_boundaries_round_trip_and_are_proposed(tmp_path, device):
    """``Region.phases`` boundaries on the skip toy (one phase a GEMV's row, two past it) round-trip and are candidates."""
    region, recording = _skip_region(phases=(0, 2, 1, 2))
    entry = Entry(root=region)
    profile = Profile()
    profile.add_entry(entry)
    profile.save(tmp_path / "phases.json")
    loaded = Profile.load(tmp_path / "phases.json")
    assert loaded.entries() == [entry]
    assert planned_by_candidates(region, [Timed(recording)], device).entries() == [
        entry
    ]


@pytest.mark.supported_devices("npu1", "npu2")
def test_window_schedule_is_bit_identical_with_no_hang(device):
    """The window at every ``RuntimePlan`` setting is bit-identical to the steps run apart, and does not hang."""
    base_region, recording = _window_region()
    base_profile = Profile()
    base_profile.add_entry(Entry(root=base_region))
    for waits in ("barrier", "per_channel"):
        region, _ = _window_region(waits=waits)
        profile = Profile()
        profile.add_entry(Entry(root=region))
        result = check(
            profile, base_profile, [Timed(recording)], device, Refinement.EXACT
        )
        assert result.ok, result.why


@pytest.mark.supported_devices("npu1", "npu2")
def test_each_burst_length_is_bit_identical_with_no_hang(device):
    """The window at each burst length its device's shim DMA has (``RuntimePlan.burst``) is bit-identical to the window at mlir-aie's own, and does not hang."""
    base_region, recording = _window_region()
    base_profile = Profile()
    base_profile.add_entry(Entry(root=base_region))
    for burst in get_target_model(device.resolve()).get_shim_burst_lengths():
        profile = Profile()
        profile.add_entry(
            Entry(
                root=dataclasses.replace(base_region, runtime=RuntimePlan(burst=burst))
            )
        )
        result = check(
            profile, base_profile, [Timed(recording)], device, Refinement.EXACT
        )
        assert result.ok, f"burst {burst}: {result.why}"


@pytest.mark.supported_devices("npu1", "npu2")
def test_each_burst_length_on_one_step_is_bit_identical_with_no_hang(device):
    """One step's host transfers at each burst length its device's shim DMA has (a one-step region's plan): bit-identical to mlir-aie's own, no hang."""
    gemv, silu, mul = gemv_silu_mul(M=256, cols=4, tile=64)
    recording = gemv_silu_mul_recording("runtime_one_step_burst", gemv, silu, mul)
    for burst in get_target_model(device.resolve()).get_shim_burst_lengths():
        profile = Profile()
        profile.add_entry(
            Entry(root=Region(parts=(member(gemv),), runtime=RuntimePlan(burst=burst)))
        )
        result = check(profile, Profile(), [Timed(recording)], device, Refinement.EXACT)
        assert result.ok, f"burst {burst}: {result.why}"


def test_a_burst_on_one_step_is_its_operators_own(device):
    """A one-step region's burst length becomes its step's operator's (``Operator.burst_length``), a design of its own; the other steps keep mlir-aie's."""
    gemv, silu, mul = gemv_silu_mul(M=256, cols=4, tile=64)
    recording = gemv_silu_mul_recording("one_step_burst_op", gemv, silu, mul)
    shortest = get_target_model(device.resolve()).get_shim_burst_lengths()[0]
    profile = Profile()
    profile.add_entry(
        Entry(root=Region(parts=(member(gemv),), runtime=RuntimePlan(burst=shortest)))
    )
    built, _, _ = apply_profile(recording, profile, device)
    assert built.steps[0].op.burst_length == shortest
    assert [s.op.burst_length for s in built.steps[1:]] == [0, 0]
    plain, _, _ = apply_profile(recording, Profile(), device)
    assert built.steps[0].op.design_key() != plain.steps[0].op.design_key()


def _one_column_window(transfer_bytes=None):
    """Return GEMV, SiLU and the multiply on one column each, GEMV's A one lane of 128 KiB, and its recording."""
    gemv = GEMV(
        M=256, K=256, tile_size_input=4, tile_size_output=256, num_aie_columns=1
    )
    silu, mul = silu_mul(256, 256, num_aie_columns=1)
    region = Region(
        parts=(member(gemv), member(silu), member(mul)),
        edges=(
            CompositionEdge(0, "C", 1, "x", kind=EdgeKind.STREAM),
            CompositionEdge(1, "y", 2, "a", kind=EdgeKind.STREAM),
        ),
        runtime=(
            None
            if transfer_bytes is None
            else RuntimePlan(transfer_bytes=transfer_bytes)
        ),
    )
    recording = gemv_silu_mul_recording("one_column_window", gemv, silu, mul)
    return region, recording


@pytest.mark.supported_devices("npu1", "npu2")
def test_transfer_sizes_are_bit_identical_with_no_hang(device):
    """The window's host transfers in tasks of 4, 8 and 16 KiB (``RuntimePlan.transfer_bytes``): bit-identical to one task a transfer, no hang.

    GEMV's A moves 32 KiB on each of four lanes, beside the vector riding
    its first: at 4 and 8 KiB each lane's tasks pass its channel's queue, the
    lanes' rest issued in turn once every other transfer is.
    """
    base_region, recording = _window_region()
    base = Profile()
    base.add_entry(Entry(root=base_region))
    for transfer_bytes in (4096, 8192, 16384):
        profile = Profile()
        profile.add_entry(
            Entry(
                root=dataclasses.replace(
                    base_region, runtime=RuntimePlan(transfer_bytes=transfer_bytes)
                )
            )
        )
        result = check(profile, base, [Timed(recording)], device, Refinement.EXACT)
        assert result.ok, f"{transfer_bytes} bytes: {result.why}"


@pytest.mark.supported_devices("npu1", "npu2")
def test_one_lane_past_its_channels_queue_issues_last_with_no_hang(device):
    """GEMV's one lane of A in 16 tasks of 8 KiB, past a channel's queue, issues its rest last: bit-identical, no hang.

    Its tasks past the queue are issued once the multiply's are, each after
    its channel's oldest completes. Issued in order, A's fifth task would wait on a queue slot that frees only
    as GEMV, SiLU and the multiply consume, which the multiply cannot without
    its ``up``, behind A in the sequence.
    """
    region, recording = _one_column_window(8192)
    assert get_target_model(device.resolve()).get_dma_task_queue_depth() < 16
    plain, _ = _one_column_window()
    base = Profile()
    base.add_entry(Entry(root=plain))
    profile = Profile()
    profile.add_entry(Entry(root=region))
    assert fit(profile, [Timed(recording)], device).ok
    result = check(profile, base, [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


def test_two_operands_past_their_channels_queues_wait(device):
    """SiLU's ``x`` and the multiply's ``up``, 64 KiB each in tasks of 4 KiB, both past a channel's queue, wait.

    Awaiting one's task before the other's are issued could wait on data not
    yet issued: the multiply consumes SiLU's output only beside ``up``.
    """
    silu, mul = silu_mul(32768, 1024, num_aie_columns=1)
    recording = silu_mul_recording("two_operands_cut", silu, mul)
    region = Region(
        parts=(member(silu), member(mul)),
        edges=(CompositionEdge(0, "y", 1, "a", kind=EdgeKind.STREAM),),
        runtime=RuntimePlan(transfer_bytes=4096),
    )
    profile = Profile()
    profile.add_entry(Entry(root=region))
    with pytest.raises(NotImplementedError, match="more tasks than a channel's queue"):
        fit(profile, [Timed(recording)], device)


def _batched_projection(transfer_bytes=None):
    """Return a batched GEMV (two vectors, its matrix read for each) feeding SiLU, one column each, and its recording.

    Each batch fills A's one lane with its vector's head, then the matrix:
    in tasks of 8 KiB the first batch's matrix passes the lane's queue, and
    the second batch's head and matrix follow it on that lane.
    """
    gemv = GEMV(
        M=256,
        K=256,
        tile_size_input=4,
        tile_size_output=256,
        num_aie_columns=1,
        num_batches=2,
        repeat=2,
    )
    silu = SiLU(size=512, tile_size=256, num_aie_columns=1)
    region = Region(
        parts=(member(gemv), member(silu)),
        edges=(CompositionEdge(0, "C", 1, "x", kind=EdgeKind.STREAM),),
        runtime=(
            None
            if transfer_bytes is None
            else RuntimePlan(transfer_bytes=transfer_bytes)
        ),
    )
    recording = Recording.of_steps(
        "batched_projection",
        sequences.steps((gemv, "A", "B", "mid"), (silu, "mid", "out")),
        ["A", "B"],
        ["out"],
    )
    return region, recording


def test_a_lanes_later_transfers_follow_its_held_ones(device):
    """On a lane whose transfer is held past its channel's queue, every later transfer is held behind it, in order.

    The queue takes no more than its depth before the first await.
    """
    region, recording = _batched_projection(8192)
    profile = Profile()
    profile.add_entry(Entry(root=region))
    assert fit(profile, [Timed(recording)], device).ok
    applied = Applied.of(Timed(recording), profile, device)
    image = unbuilt_image(
        applied.recording,
        Plan(full_elf=True, reasons=[], values=[]),
        fusions=applied.fused,
    )
    issued = []
    for line in Composition(image).text().splitlines():
        task = re.search(r"aiex\.dma_configure_task_for @(\w+)", line)
        if task:
            issued.append(task.group(1))
        elif "dma_await_task" in line:
            issued.append(None)
    depth = get_target_model(device.resolve()).get_dma_task_queue_depth()
    first = issued.index(None)
    lane = issued[0]
    assert issued[:first].count(lane) == depth
    assert issued.count(lane) > 2 * depth


@pytest.mark.supported_devices("npu1", "npu2")
def test_a_batched_projection_cut_past_its_queue_is_bit_identical(device):
    """The batched projection in tasks of 8 KiB, its lane's later transfers held behind the first batch's matrix: bit-identical, no hang.

    Against one task a transfer.
    """
    region, recording = _batched_projection(8192)
    plain, _ = _batched_projection()
    base = Profile()
    base.add_entry(Entry(root=plain))
    profile = Profile()
    profile.add_entry(Entry(root=region))
    result = check(profile, base, [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


def test_two_steps_of_one_class_past_their_queues_wait(device):
    """Two chained GEMVs, each's one lane of A past its channel's queue, wait: two steps' operands, though of one class and name."""
    first, second = (
        GEMV(M=256, K=256, tile_size_input=4, tile_size_output=256, num_aie_columns=1)
        for _ in range(2)
    )
    recording = Recording.of_steps(
        "chained_projections",
        sequences.steps((first, "A1", "x", "h"), (second, "A2", "h", "y")),
        ["A1", "A2", "x"],
        ["y"],
    )
    profile = Profile()
    profile.add_entry(
        Entry(
            root=Region(
                parts=(member(first), member(second)),
                edges=(CompositionEdge(0, "C", 1, "B", kind=EdgeKind.STREAM),),
                runtime=RuntimePlan(transfer_bytes=8192),
            )
        )
    )
    with pytest.raises(NotImplementedError, match="step 0 .* and GEMV.A .step 1"):
        fit(profile, [Timed(recording)], device)


def test_a_transfer_is_cut_along_one_dimension_into_whole_objects(device):
    """``chunked`` cuts a 4096-element walk into 8 walks of 512 bf16 (1 KiB tasks), in order; a size cutting an object is not built."""
    op = ElementwiseAdd(size=4096, tile_size=512, num_aie_columns=1).resolved(device)
    a = op.buffers[0]
    tap = TensorAccessPattern((4096,), 0, [4096], [1])
    walks = chunked(tap, a, a, 1024)
    assert [(w.offset, list(w.sizes)) for w in walks] == [
        (512 * k, [512]) for k in range(8)
    ]
    with pytest.raises(NotImplementedError, match="whole objects"):
        chunked(tap, a, a, 512)


def test_a_burst_length_the_shim_dma_does_not_have_is_refused(device):
    """A burst length past the longest its device's shim DMA has is refused by the counts, before any build."""
    region, recording = _window_region()
    longest = get_target_model(device.resolve()).get_shim_burst_lengths()[-1]
    profile = Profile()
    profile.add_entry(
        Entry(root=dataclasses.replace(region, runtime=RuntimePlan(burst=2 * longest)))
    )
    result = fit(profile, [Timed(recording)], device)
    assert not result.ok
    assert result.stage == "counts"
    assert "bursts" in (result.why or "")


@unbuilt
@pytest.mark.supported_devices("npu1", "npu2")
def test_skip_phases_are_bit_identical_with_no_hang(device):
    """The skip toy at a phase boundary past its held edge is bit-identical to the steps run apart, and does not hang."""
    base_region, recording = _skip_region()
    base_profile = Profile()
    base_profile.add_entry(Entry(root=base_region))
    region, _ = _skip_region(phases=(0, 2, 1, 2))
    profile = Profile()
    profile.add_entry(Entry(root=region))
    result = check(profile, base_profile, [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.supported_devices("npu1", "npu2")
def test_skip_phases_a_reader_of_its_row_starts_are_bit_identical(device):
    """The skip toy at chosen phases the norm and the GEMV each start is bit-identical to it in one phase, and does not hang.

    Each reads its producer's row whole, so each may run a phase later.
    """
    base_region, recording = _skip_region()
    base_profile = Profile()
    base_profile.add_entry(Entry(root=base_region))
    region, _ = _skip_region(phases=(1, 2, 2, 2))
    profile = Profile()
    profile.add_entry(Entry(root=region))
    result = check(profile, base_profile, [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.extensive
@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="candidates does not propose runtime plans yet",
)
@pytest.mark.supported_devices("npu1", "npu2")
def test_tuner_keeps_the_schedule_that_pays(device):
    """The tuner, on the window toy alone, keeps the ``RuntimePlan`` setting that pays."""
    _, recording = _window_region()
    start = Profile()
    found = search([Timed(recording)], start, device, budget_s=60.0)
    assert any(
        isinstance(e.root, Region) and e.root.runtime is not None
        for e in found.entries()
    )


def test_a_consumer_scheduled_before_its_producer_is_refused(device):
    """A schedule ordering a consumer before its producer is refused before any build."""
    region, recording = _window_region()
    profile = Profile()
    profile.add_entry(Entry(root=region))
    # Order the multiply (part 2) before the GEMV (part 0) it depends on.
    profile.add_schedule(Schedule(version=recording.version, order=((2, 0),)))
    result = fit(profile, [Timed(recording)], device)
    assert not result.ok
    assert result.stage == "analysis"
    assert "before" in (result.why or "")


def test_a_channel_reused_before_a_sure_await_is_refused(device):
    """A channel reused before its task's await is refused before any build, not left to hang the command."""
    region, recording = _window_region(waits="per_channel", in_flight=1, chained=False)
    profile = Profile()
    profile.add_entry(Entry(root=region))
    result = fit(profile, [Timed(recording)], device)
    assert not result.ok
    assert result.stage in ("counts", "analysis")
    assert "reused" in (result.why or "") or "await" in (result.why or "")


def test_more_tasks_in_flight_than_a_channels_queue_is_refused(device):
    """``in_flight`` past the channel's task queue depth is refused by counts, before any build."""
    depth = get_target_model(device.resolve()).get_dma_task_queue_depth()
    region, recording = _window_region(in_flight=depth + 1)
    profile = Profile()
    profile.add_entry(Entry(root=region))
    result = fit(profile, [Timed(recording)], device)
    assert not result.ok
    assert result.stage == "counts"
    assert "queue" in (result.why or "")


def test_more_buffer_descriptors_than_a_tile_has_is_refused(device):
    """A chunked, chained schedule past a tile's buffer-descriptor budget is refused by counts."""
    region, recording = _window_region(chunks=4096, chained=True)
    profile = Profile()
    profile.add_entry(Entry(root=region))
    result = fit(profile, [Timed(recording)], device)
    assert not result.ok
    assert result.stage == "counts"
    assert "descriptor" in (result.why or "") or "BD" in (result.why or "")


def test_a_skip_crossing_a_phase_boundary_unheld_is_refused(device):
    """A skip edge on the stream, held in no memtile or DDR, crossing a phase boundary is refused before any build."""
    add, norm, proj, add2 = toys_schedule.skip()
    members = (
        Member(type(add), {"size": add.size}),
        Member(type(norm), {"rows": norm.rows}),
        Member(type(proj), {"M": proj.M, "K": proj.K}),
        Member(type(add2), {"size": add2.size}),
    )
    edges = (
        CompositionEdge(0, "y", 1, "x", kind=EdgeKind.STAGED),
        CompositionEdge(1, "y", 2, "B", kind=EdgeKind.STAGED),
        CompositionEdge(2, "C", 3, "a", kind=EdgeKind.STAGED),
        CompositionEdge(0, "y", 3, "b", kind=EdgeKind.STREAM),
    )
    region = Region(parts=members, edges=edges, phases=(0, 1, 2, 2))
    recording = toys_schedule.skip_recording(
        "runtime_skip_unheld", add, norm, proj, add2
    )
    profile = Profile()
    profile.add_entry(Entry(root=region))
    result = fit(profile, [Timed(recording)], device)
    assert not result.ok
    assert result.stage == "analysis"
    assert "phase" in (result.why or "")
