# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Runtime schedule: how a region's transfers run, and what waits for what."""

from __future__ import annotations

import dataclasses
import re

import aie.utils as aie_utils
import pytest
from aie.dialects.aie import get_target_model
from aie.helpers.taplib import TensorAccessPattern
from aie.iron.dataflow.objectfifo import ObjectFifoHandle
from aie.iron.device import from_name

from iron.common.declare.composition import (
    Edge as CompositionEdge,
)
from iron.common.declare.composition import (
    Entry,
    Hold,
    Refinement,
    Region,
    RuntimePlan,
    Schedule,
)
from iron.common.declare.profile import Profile
from iron.common.design import OperatorDesign
from iron.common.design.runtime import chunked
from iron.common.graph.compiled import apply_profile, unbuilt_image
from iron.common.graph.fusion import composed
from iron.common.graph.record import Recording
from iron.common.image.compose import Composition, fused_configuration
from iron.common.image.packaging import Plan, plan
from iron.common.image.step import EdgeKind
from iron.operators.elementwise_add import ElementwiseAdd
from iron.operators.elementwise_mul import ElementwiseMul
from iron.operators.gemv import GEMV
from iron.operators.rms_norm import RMSNorm
from iron.operators.silu import SiLU
from iron.tests.support import sequences, toys_dataflow, toys_schedule
from iron.tests.support.fusable import (
    gemv_silu_mul,
    gemv_silu_mul_recording,
    silu_mul,
    silu_mul_recording,
)
from iron.tests.support.toys_edges import member
from iron.tests.support.toys_settings import kv_rows
from iron.tests.support.tuning import planned_by_candidates
from iron.tune.autotune import Timed
from iron.tune.fusions import Applied
from iron.tune.search import AddEntry, PlanRegion, candidates, check, fit, search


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
    """``RuntimePlan.overlap`` (none, prefetch, pipelined) round-trips and is a candidate.

    A prefetch on the phased GEMV -> GEMV.B, where a fill runs a phase early;
    on a region of one phase it would hoist nothing (``Fusion.hoisted``).
    """
    for overlap in ("none", "prefetch", "pipelined"):
        region, recording = (
            _prefetch_region(columns=device.cols)
            if overlap == "prefetch"
            else _window_region(overlap=overlap)
        )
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


def test_burst_and_transfer_bytes_round_trip_and_transfer_bytes_are_proposed(
    tmp_path, device
):
    """``RuntimePlan.burst`` and ``transfer_bytes`` (DDR access shape) round-trip; transfer sizes are candidates and burst lengths are not.

    None leaves mlir-aie's burst, the device's longest, and on npu2 no
    shorter one beats it (a GEMV of 2048x8192: 64 B 1.878x, 128 B 1.301x,
    256 B 1.047x, 512 B 0.999x).
    """
    lengths = get_target_model(device.resolve()).get_shim_burst_lengths()
    for burst, transfer_bytes in (
        (None, None),
        (lengths[-2], 4096),
        (lengths[-1], 8192),
        (None, 4096),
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
        if burst is None:
            reached = planned_by_candidates(region, [Timed(recording)], device)
            assert reached.entries() == [entry]
        held = Profile()
        held.add_entry(Entry(root=dataclasses.replace(region, runtime=None)))
        assert not any(
            isinstance(edit, PlanRegion) and edit.field == "burst"
            for edit in candidates([Timed(recording)], held, device)
        )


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


@pytest.mark.parametrize("ddr_first", [True, False])
def test_an_edge_through_host_memory_is_a_phase_boundary_where_phases_are_chosen(
    ddr_first,
):
    """``add -> SiLU`` through host memory, ``SiLU -> mul`` held a phase later, either first: the SiLU a phase after the add, the multiply after it.

    The SiLU reads in host memory what the add wrote, which the composer
    runs a phase later; chosen phases putting it in the add's it does not
    build.
    """
    add, silu, mul = toys_dataflow.add_silu_mul()
    region = toys_dataflow.add_silu_mul_region(add, silu, mul)
    holds = [(0, Hold.DDR), (1, Hold.LATER_PHASE)]
    for index, place in holds if ddr_first else holds[::-1]:
        region = region.held(index, place)
    assert region.phases == (1, 2)


def test_a_carry_through_host_memory_is_no_phase_boundary_and_a_hold_moved_off_one_drops_it():
    """``add -> SiLU``, ``SiLU -> mul`` a phase later, ``mul`` carried through host memory into the SiLU's next call: phases (0, 0, 1).

    The carry is read in the next call, not a phase later in this one. Held
    in a memtile instead, the later phase's edge stops being a boundary.
    """
    add, silu, mul = toys_dataflow.add_silu_mul()
    region = Region(
        toys_dataflow.add_silu_mul_region(add, silu, mul).parts,
        (
            CompositionEdge(0, "y", 1, "x"),
            CompositionEdge(1, "y", 2, "a"),
            CompositionEdge(2, "y", 1, "x"),
        ),
    )
    region = region.held(2, Hold.DDR).held(1, Hold.LATER_PHASE)
    assert region.step_phases() == (0, 0, 1)
    assert region.held(1, Hold.MEMTILE).step_phases() == (0, 0, 0)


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


def test_chunks_on_one_step_are_its_operators_own(device):
    """A one-step region's chunks become its step's operator's (``Operator.transfer_chunks``), a design of its own; the other steps keep one task a transfer."""
    gemv, silu, mul = gemv_silu_mul(M=256, cols=4, tile=64)
    recording = gemv_silu_mul_recording("one_step_chunks_op", gemv, silu, mul)
    profile = Profile()
    profile.add_entry(
        Entry(root=Region(parts=(member(gemv),), runtime=RuntimePlan(chunks=2)))
    )
    built, _, _ = apply_profile(recording, profile, device)
    assert built.steps[0].op.transfer_chunks == 2
    assert [s.op.transfer_chunks for s in built.steps[1:]] == [1, 1]
    plain, _, _ = apply_profile(recording, Profile(), device)
    assert built.steps[0].op.design_key() != plain.steps[0].op.design_key()


@pytest.mark.supported_devices("npu1", "npu2")
def test_chunks_are_bit_identical_with_no_hang(device):
    """The window's host transfers in 2, 4 and 8 chunks (``RuntimePlan.chunks``): bit-identical to one task a transfer, no hang.

    GEMV's A moves 64 rows on each of four lanes, cut into that many tasks;
    the vector riding its first object and each lane's 64-element drain,
    one object each, move whole. At 4 and 8 a lane's tasks pass its
    channel's queue, the rest issued in turn once every other transfer is.
    """
    base_region, recording = _window_region()
    base = Profile()
    base.add_entry(Entry(root=base_region))
    for chunks in (2, 4, 8):
        profile = Profile()
        profile.add_entry(
            Entry(
                root=dataclasses.replace(
                    base_region, runtime=RuntimePlan(chunks=chunks)
                )
            )
        )
        result = check(profile, base, [Timed(recording)], device, Refinement.EXACT)
        assert result.ok, f"{chunks} chunks: {result.why}"


def test_tasks_in_flight_on_one_step_are_its_operators_own(device):
    """A one-step region's tasks in flight become its step's operator's (``Operator.transfers_in_flight``), a design of its own; the other steps keep the queue's depth."""
    gemv, silu, mul = gemv_silu_mul(M=256, cols=4, tile=64)
    recording = gemv_silu_mul_recording("one_step_in_flight_op", gemv, silu, mul)
    profile = Profile()
    profile.add_entry(
        Entry(root=Region(parts=(member(gemv),), runtime=RuntimePlan(in_flight=2)))
    )
    built, _, _ = apply_profile(recording, profile, device)
    assert built.steps[0].op.transfers_in_flight == 2
    assert [s.op.transfers_in_flight for s in built.steps[1:]] == [0, 0]
    plain, _, _ = apply_profile(recording, Profile(), device)
    assert built.steps[0].op.design_key() != plain.steps[0].op.design_key()


@pytest.mark.supported_devices("npu1", "npu2")
def test_tasks_in_flight_are_bit_identical_with_no_hang(device):
    """The window at 1 to its queue's depth of tasks in flight a channel (``RuntimePlan.in_flight``): bit-identical to the queue's depth, no hang.

    At one, each GEMV lane's rows wait on the vector ahead of them on its
    channel, issued once every other transfer is; with 4 chunks, at 2 and 3
    the rest of each lane's rows do too.
    """
    base_region, recording = _window_region()
    base = Profile()
    base.add_entry(Entry(root=base_region))
    depth = get_target_model(device.resolve()).get_dma_task_queue_depth()
    for in_flight in range(1, depth + 1):
        for chunks in (1, 4):
            profile = Profile()
            profile.add_entry(
                Entry(
                    root=dataclasses.replace(
                        base_region,
                        runtime=RuntimePlan(in_flight=in_flight, chunks=chunks),
                    )
                )
            )
            result = check(profile, base, [Timed(recording)], device, Refinement.EXACT)
            assert result.ok, f"{in_flight} in flight, {chunks} chunks: {result.why}"


def _prefetch_region(
    prefetch=True, phased=True, rows_a_tile=8, first_columns=None, columns=8, rows=1024
):
    """Return GEMV -> GEMV.B (the second fed its vector, a phase boundary) as a region, prefetching the second's weight or not, and its recording.

    Eight columns wide (npu2's) unless ``columns`` says otherwise; the
    second's weight ``rows`` rows.
    """
    first, second = toys_schedule.gemv_into_gemv(
        rows_a_tile, first_columns, columns, rows
    )
    region = Region(
        parts=(member(first), member(second)),
        edges=(CompositionEdge(0, "C", 1, "B", kind=EdgeKind.STAGED),),
        phases=(1,) if phased else None,
        runtime=RuntimePlan(overlap="prefetch") if prefetch else None,
    )
    return region, toys_schedule.gemv_into_gemv_recording(
        "prefetch_window", first, second
    )


def _composed(region, recording, device) -> str:
    """Return the region's full ELF composed over ``recording``, as text."""
    profile = Profile()
    profile.add_entry(Entry(root=region))
    with aie_utils.set_current_device(device):
        applied = Applied.of(Timed(recording), profile, device)
        return Composition(
            unbuilt_image(
                applied.recording,
                plan(device, applied.recording, fusions=applied.fused),
                fusions=applied.fused,
                packing=applied.packing,
            )
        ).text()


def _sequences(region, recording, device) -> list[set[str]]:
    """Return the fifos each runtime sequence of the region's composed full ELF transfers, its main one last."""
    return [
        set(re.findall(r"dma_configure_task_for @(\w+)", body))
        for body in _composed(region, recording, device).split("aie.runtime_sequence")[
            1:
        ]
    ]


@pytest.mark.parametrize("device", ["npu2"], indirect=True)
def test_prefetch_fills_the_next_phase_s_weight_in_the_phase_before(device):
    """Prefetching, the first phase also fills the second GEMV's weight, into memtile pools a call deep; the second phase fills none of it.

    Its eight lanes take 16 objects each, so the pools hold a call apiece.
    """
    region, recording = _prefetch_region()
    profile = Profile()
    profile.add_entry(Entry(root=region))
    assert fit(profile, [Timed(recording)], device).ok
    with aie_utils.set_current_device(device):
        (fusion,) = Applied.of(Timed(recording), profile, device).fused
    assert fusion.hoisted == ((1, "A"),)
    hoisted, later, _ = _sequences(region, recording, device)
    plain, plain_later, _ = _sequences(
        _prefetch_region(prefetch=False)[0], recording, device
    )
    assert len(hoisted) == len(plain) + 8 and len(later) == len(plain_later) - 8
    assert hoisted - plain == plain_later - later


@pytest.mark.parametrize("device", ["npu2"], indirect=True)
def test_prefetch_in_one_phase_fills_nothing_early(device):
    """A region of one phase has no phase before its members': prefetch hoists nothing, building what no overlap builds, and ``candidates`` does not propose it as it is.

    It proposes it with the edge held a phase later, one edit in the
    region's place: the later phase alone costs a little, and prefetch
    needs it.
    """
    region, recording = _prefetch_region(phased=False)
    profile = Profile()
    profile.add_entry(Entry(root=region))
    with aie_utils.set_current_device(device):
        (fusion,) = Applied.of(Timed(recording), profile, device).fused
    assert fusion.hoisted == ()
    plain = Profile()
    plain_entry = Entry(root=_prefetch_region(prefetch=False, phased=False)[0])
    plain.add_entry(plain_entry)
    found = list(candidates([Timed(recording)], plain, device))
    assert not any(
        isinstance(edit, PlanRegion) and edit.value == "prefetch" for edit in found
    )
    (joint,) = [
        edit
        for edit in found
        if isinstance(edit, AddEntry)
        and edit.replaces == plain_entry
        and edit.entry.root.runtime is not None
    ]
    assert joint.entry.root == _prefetch_region()[0]


@pytest.mark.parametrize("device", ["npu2"], indirect=True)
def test_a_prefetch_pool_past_a_channel_s_descriptors_is_refused(device):
    """A weight read two rows an object pools 64 objects a lane, past what a lock counts, so not walked whole, and past a memtile channel's descriptor ids: refused at the counts, naming the pool."""
    region, recording = _prefetch_region(rows_a_tile=2)
    profile = Profile()
    profile.add_entry(Entry(root=region))
    verdict = fit(profile, [Timed(recording)], device)
    assert not verdict.ok and verdict.stage == "counts"
    assert "into a memtile pool of 64 objects" in (verdict.why or "")
    assert "not walked whole" in (verdict.why or "")


@pytest.mark.parametrize("device", ["npu2"], indirect=True)
def test_a_prefetch_pool_walked_whole_fits_past_a_channel_s_descriptor_ids(device):
    """A weight of 896 rows read two rows an object pools 56 objects a lane, past a channel's 24 descriptor ids but walked whole, an id at either end: it fits, as it builds."""
    region, recording = _prefetch_region(rows_a_tile=2, rows=896)
    profile = Profile()
    profile.add_entry(Entry(root=region))
    verdict = fit(profile, [Timed(recording)], device)
    assert verdict.ok, verdict.why


@pytest.mark.supported_devices("npu2")
@pytest.mark.parametrize("device", ["npu2"], indirect=True)
def test_prefetch_is_bit_identical_with_no_hang(device):
    """The prefetching region is bit-identical to the GEMVs run apart, and does not hang."""
    region, recording = _prefetch_region()
    profile = Profile()
    profile.add_entry(Entry(root=region))
    result = check(profile, Profile(), [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.parametrize("device", ["npu2"], indirect=True)
def test_tasks_in_flight_at_the_queue_s_depth_build_as_uncapped(device):
    """A cap at the channel's queue depth holds nothing back: the window's tasks, tokens and awaits are those it composes uncapped."""
    region, recording = _window_region()
    depth = get_target_model(device.resolve()).get_dma_task_queue_depth()
    texts = [
        _composed(dataclasses.replace(region, runtime=runtime), recording, device)
        for runtime in (None, RuntimePlan(in_flight=depth))
    ]
    for op in ("dma_configure_task_for", "issue_token = true", "dma_await_task"):
        assert texts[0].count(op) == texts[1].count(op), op


def test_chunks_across_phases_wait(device):
    """Chunks of a phased region, each phase run again a chunk at a time, wait naming it."""
    region, recording = _skip_region(phases=(0, 2, 1, 2))
    profile = Profile()
    profile.add_entry(
        Entry(root=dataclasses.replace(region, runtime=RuntimePlan(chunks=2)))
    )
    with pytest.raises(NotImplementedError, match="2 chunks across phases"):
        fit(profile, [Timed(recording)], device)


def test_chunks_beside_a_transfer_size_are_refused(device):
    """A runtime plan cutting each transfer both by size and into chunks is refused at the counts, naming both."""
    region, recording = _window_region(chunks=2)
    profile = Profile()
    profile.add_entry(
        Entry(
            root=dataclasses.replace(
                region, runtime=RuntimePlan(chunks=2, transfer_bytes=8192)
            )
        )
    )
    verdict = fit(profile, [Timed(recording)], device)
    assert not verdict.ok and verdict.stage == "counts"
    assert "both into tasks of 8192 bytes and into 2 chunks" in (verdict.why or "")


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

    The lane moves each batch's head of B, then the matrix in 8 KiB tasks, as
    one task a transfer moves them; it never holds more than its queue's
    depth of tasks unawaited.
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
    text = Composition(image).text()
    tasks: dict[str, tuple[str, str, int]] = {}
    events: list[tuple[str, str]] = []
    configured = None
    for line in text[text.index("aie.runtime_sequence") :].splitlines():
        found = re.search(r"(%\w+) = aiex\.dma_configure_task_for @(\w+)", line)
        if found:
            configured = found.groups()
        found = re.search(r"aie\.dma_bd\(%\w+ : memref<(\d+)x\w+> offset = (\d+)", line)
        if found and configured is not None:
            ssa, symbol = configured
            tasks[ssa] = (symbol, found.group(1), int(found.group(2)))
            configured = None
        found = re.search(r"aiex\.dma_(start|await)_task\((%\w+)\)", line)
        if found:
            events.append(found.groups())
    lane = tasks[events[0][1]][0]
    # B's 512 elements (two batches' heads), A's 65536 (one matrix, read twice).
    moved = [(size, at) for symbol, size, at in tasks.values() if symbol == lane]
    assert moved == [
        entry
        for b in range(2)
        for entry in [("512", 256 * b), *(("65536", 4096 * k) for k in range(16))]
    ]
    depth = get_target_model(device.resolve()).get_dma_task_queue_depth()
    held, most = 0, 0
    for kind, ssa in events:
        if tasks[ssa][0] == lane:
            held += 1 if kind == "start" else -1
            most = max(most, held)
    assert most == depth and held == 0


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


@pytest.mark.parametrize(
    ("kind", "verdict"), [(EdgeKind.DDR, None), (EdgeKind.STREAM, "1 objects written")]
)
def test_a_region_of_reads_sized_per_call_is_analysed_on_its_device(
    kind, verdict, device
):
    """A row written per call and the rows read back sized per call, as one region, are analysed with the fitted device bound.

    A DDR edge fits, on an xclbin per step as on a full ELF: each phase is an
    entry taking the call's per-call values. A stream edge, one row written
    and four read, is refused. Copy's lanes read the device's descriptor
    limits as the analysis derives what each call moves.
    """
    recording = kv_rows().record(x=(64,))
    write, read = (s.op for s in recording.steps)
    profile = Profile()
    profile.add_entry(
        Entry(
            Region(
                parts=(member(write), member(read)),
                edges=(CompositionEdge(0, "y", 1, "x", kind=kind),),
            )
        )
    )
    # None bound, as a search fitting another device than the attached one:
    # the analysis reads the fitted device's limits, not the bound one's.
    calls = [Timed(recording, values={"pos": 3, "n": 4})]
    with aie_utils.set_current_device(None):
        result = fit(profile, calls, device)
    if verdict is None:
        assert result.ok, result.why
    else:
        assert not result.ok and verdict in (result.why or "")


@pytest.mark.parametrize("bound", [None, "npu2"], ids=["none_bound", "npu2_bound"])
def test_a_sized_reads_lanes_are_read_on_the_device_given(bound, device):
    """kv_rows' read, sized per call, moves per lane what the device given takes, whatever device is bound, none included.

    Copy's lanes read the shim descriptors' limits (``Operand.fits``) of the
    device a caller passes, as fit passes the one it fits.
    """
    recording = kv_rows().record(x=(64,))
    with aie_utils.set_current_device(device):
        (read,) = [s.op.resolved(device) for s in recording.steps[1:]]
        want = read.x.moved_per_lane(device), read.x.transfers(device)
    other = None if bound is None else from_name(bound, n_cols=8)
    with aie_utils.set_current_device(other):
        assert (read.x.moved_per_lane(device), read.x.transfers(device)) == want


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


def _skip_a_phase_later(tile=256, depth=None, skip=EdgeKind.STREAM):
    """Return the skip toy's region with its second add a phase after the GEMV, and its recording.

    The second add takes ``tile``-element tiles; the GEMV's edge into it is
    restaged, ``depth`` deep where given; the skip edge is ``skip``.
    """
    add = ElementwiseAdd(size=2048, num_aie_columns=2, tile_size=256)
    norm = RMSNorm(rows=1, tile_size=2048)
    proj = GEMV(M=2048, K=2048, feed_b=True, num_aie_columns=2)
    add2 = ElementwiseAdd(size=2048, num_aie_columns=2, tile_size=tile)
    members = (member(add), member(norm), member(proj), member(add2))
    edges = (
        CompositionEdge(0, "y", 1, "x", kind=EdgeKind.STAGED),
        CompositionEdge(1, "y", 2, "B", kind=EdgeKind.STAGED),
        CompositionEdge(2, "C", 3, "a", kind=EdgeKind.STAGED, depth=depth),
        CompositionEdge(0, "y", 3, "b", kind=skip),
    )
    region = Region(parts=members, edges=edges, phases=(0, 1, 2, 2))
    recording = toys_schedule.skip_recording(
        "runtime_skip_unheld", add, norm, proj, add2
    )
    return region, recording


@pytest.mark.supported_devices("npu1", "npu2")
def test_a_skip_crossing_a_phase_boundary_unheld_is_bit_identical(device):
    """A skip edge on the stream, held in no memtile or DDR, crossing a phase boundary: its reader's end holds the add's call.

    The GEMV's first reader, the second add, runs a phase after it, its
    restage's memtile pools holding the GEMV's call. Bit-identical to the
    steps run apart, and no hang.
    """
    region, recording = _skip_a_phase_later()
    profile = Profile()
    profile.add_entry(Entry(root=region))
    calls = [Timed(recording)]
    verdict = fit(profile, calls, device)
    assert verdict.ok, verdict.why
    result = check(profile, Profile(), calls, device, Refinement.EXACT)
    assert result.ok, result.why


def test_a_first_reader_a_phase_later_holds_the_call_at_a_chosen_depth(device):
    """The GEMV's edge into the second add a phase later, chosen one deep: its restage's memtile pools still hold the GEMV's call.

    The reader waits a phase, so the GEMV's phase finishes only where its
    whole call has somewhere to wait.
    """
    region, recording = _skip_a_phase_later(depth=1)
    profile = Profile()
    profile.add_entry(Entry(root=region))
    _, (fusion,) = composed(recording, profile)
    designs = [
        OperatorDesign(recording.steps[s].op.resolved(device)) for s in fusion.steps
    ]
    _, arrays = fused_configuration("later", fusion, designs, device=device)
    (sink,) = [b for b in arrays[3].op.buffers if b.name == "a"]
    assert [f.depth for f in sink.staged] == list(sink.restage.rounds)
    assert min(sink.restage.rounds) > 2


def _add_into_mul_a_phase_later(
    size, tile, reader_tile, depth=None, kind=EdgeKind.STAGED, kept=False
):
    """Return an add's output into a multiply a phase later, each on two columns, and its recording.

    ``depth``, where given, is the edge's chosen depth, ``kind`` its kind;
    ``kept``, the host drains the add's output too.
    """
    add = ElementwiseAdd(size=size, num_aie_columns=2, tile_size=tile)
    mul = ElementwiseMul(size=size, num_aie_columns=2, tile_size=reader_tile)
    steps = sequences.steps((add, "a", "b", "s"), (mul, "s", "u", "out"))
    recording = Recording.of_steps(
        "add_into_mul_a_phase_later",
        steps,
        ["a", "b", "u"],
        ["out", "s"] if kept else ["out"],
    )
    region = Region(
        (member(add), member(mul)),
        (CompositionEdge(0, "y", 1, "a", kind=kind, depth=depth),),
        phases=(1,),
    )
    return region, recording


def test_a_staged_reader_a_phase_later_whose_lanes_meet_holds_the_call_in_its_core(
    device,
):
    """A staged edge whose lanes meet, a phase later: the call waits in the reader's own end, filled by DMA, so a core tile bounds it, not a memtile.

    Its 32 objects a lane need 32 buffer descriptors on the reader's core,
    past a core tile's, so fit waits, naming the call held elsewhere.
    """
    region, recording = _add_into_mul_a_phase_later(65536, 1024, 1024)
    profile = Profile()
    profile.add_entry(Entry(root=region))
    with pytest.raises(NotImplementedError, match="its reader's end holds 32 objects"):
        fit(profile, [Timed(recording)], device)


@pytest.mark.parametrize("depth,held", [(4, 32), (64, 64)])
def test_a_staged_reader_a_phase_later_holds_the_call_whatever_depth_is_chosen(
    depth, held, device
):
    """The same edge at a chosen depth: its reader's end holds the call's 32 objects, or the chosen depth where that is more.

    Not the chosen depth alone: below the analysis's least depth (30) it
    would read as a deadlock, and on a memtile past its descriptors.
    """
    region, recording = _add_into_mul_a_phase_later(65536, 1024, 1024, depth)
    profile = Profile()
    profile.add_entry(Entry(root=region))
    with pytest.raises(
        NotImplementedError, match=f"its reader's end holds {held} objects"
    ):
        fit(profile, [Timed(recording)], device)


def test_a_kept_output_read_a_phase_later_holds_no_call_so_below_its_least_depth_is_refused(
    device,
):
    """The add's output kept too: its reader holds no call, so the edge runs at its chosen depth, 2.

    Below its least depth, 6, it is refused, not fitted.
    """
    region, recording = _add_into_mul_a_phase_later(16384, 1024, 1024, 2, kept=True)
    profile = Profile()
    profile.add_entry(Entry(root=region))
    result = fit(profile, [Timed(recording)], device)
    assert not result.ok and result.stage == "analysis"
    assert "below its least depth" in (result.why or "")


@pytest.mark.parametrize("depth", [None, 6])
def test_a_kept_output_read_a_phase_later_whose_lanes_meet_fits_at_its_least_depth(
    depth, device
):
    """The kept add's output with no chosen depth, its lanes meeting: no memtile restages it, so its reader's end holds the least depth, 6, as when 6 is chosen.

    Not a memtile pool's default two rounds. fit takes it, and the composer
    builds the multiply's end of each lane 6 deep.
    """
    region, recording = _add_into_mul_a_phase_later(16384, 1024, 1024, depth, kept=True)
    profile = Profile()
    profile.add_entry(Entry(root=region))
    result = fit(profile, [Timed(recording)], device)
    assert result.ok, result.why
    with aie_utils.set_current_device(device):
        _, (fusion,) = composed(recording, profile, device)
        designs = [
            OperatorDesign(recording.steps[s].op.resolved(device)) for s in fusion.steps
        ]
        _, arrays = fused_configuration("kept_later", fusion, designs, device=device)
    (y,) = [b for b in arrays[0].op.buffers if b.name == "y"]
    assert not [b for b in arrays[1].op.buffers if b.name == "a" and b.staged]
    reads = [
        h.depth
        for w in arrays[1].workers
        for h in w.fifos
        if isinstance(h, ObjectFifoHandle)
        and h.handle_type == "cons"
        and h.object_fifo in y.lane_fifos
    ]
    assert reads and set(reads) == {6}


def test_a_stream_read_a_phase_later_holds_the_call_in_its_reader_s_end(device):
    """A stream edge a phase later holds its producer's call at its reader's end, as a staged one does.

    32 objects a lane, past a core's descriptors: fit waits at the count.
    """
    region, recording = _add_into_mul_a_phase_later(
        65536, 1024, 1024, kind=EdgeKind.STREAM
    )
    profile = Profile()
    profile.add_entry(Entry(root=region))
    with pytest.raises(NotImplementedError, match="its reader's end holds 32 objects"):
        fit(profile, [Timed(recording)], device)


def test_a_restage_a_phase_later_counts_a_descriptor_for_each_end_of_a_round(device):
    """An add's 16-element tiles restaged into a multiply's 32-element ones a phase later: 32 rounds a lane, each a descriptor in and one out.

    64 descriptors, past a memtile's, though the rounds alone are fewer.
    """
    region, recording = _add_into_mul_a_phase_later(2048, 16, 32)
    profile = Profile()
    profile.add_entry(Entry(root=region))
    with pytest.raises(NotImplementedError, match="64 buffer descriptors"):
        fit(profile, [Timed(recording)], device)


def test_a_restage_a_phase_later_for_a_reader_not_the_first_waits(device):
    """The skip edge restaged into the second add a phase later, the add's output read first by the norm: fit waits.

    The restage's memtile would take the add's call at its end in, in the
    add's own objects, which is not built.
    """
    region, recording = _skip_a_phase_later(tile=64, skip=EdgeKind.STAGED)
    profile = Profile()
    profile.add_entry(Entry(root=region))
    with pytest.raises(NotImplementedError, match="a reader not its output's first"):
        fit(profile, [Timed(recording)], device)


def test_a_reader_a_phase_later_whose_call_is_past_a_memtile_waits(device):
    """The second add in 16-element tiles: the GEMV's call is 64 memtile rounds a lane, past a memtile's buffer descriptors.

    The call could wait in the reader's own end instead, which the composer
    does not build, so fit waits, naming it.
    """
    region, recording = _skip_a_phase_later(tile=16, skip=EdgeKind.STAGED)
    profile = Profile()
    profile.add_entry(Entry(root=region))
    with pytest.raises(NotImplementedError, match="holding the call elsewhere"):
        fit(profile, [Timed(recording)], device)
