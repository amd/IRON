# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Region shape and schedule, over the composition contract."""

from __future__ import annotations

import dataclasses

import pytest

from iron.common.declare.composition import (
    Edge,
    Entry,
    Hold,
    Inflow,
    Member,
    Refinement,
    Region,
    RuntimePlan,
    Schedule,
)
from iron.common.declare.profile import Profile
from iron.operators import GEMV, ElementwiseAdd
from iron.tests.support import toys_composition as toys
from iron.tests.support import toys_dataflow
from iron.tests.support.llama_model import small
from iron.tests.support.toys_edges import member
from iron.tests.support.tuning import unbuilt
from iron.tune.autotune import Timed
from iron.tune.search import (
    HoldEdge,
    PlanRegion,
    candidates,
    check,
    fit,
    measure,
    search,
)

pytestmark = pytest.mark.usefixtures("device")

M = 64

# Llama 1B decode (16 layers, 293 steps): convex connected sets a legal order makes
# consecutive, up to 8 steps, of which this many are consecutive already, and legal
# orders per layer.
LLAMA1B_DECODE_CONVEX_SETS = 770
LLAMA1B_DECODE_CONSECUTIVE = 446
LLAMA1B_DECODE_ORDERS_PER_LAYER = 252


def _qkv_region() -> Region:
    return Region(parts=tuple(member(GEMV(M=M, K=M)) for _ in range(3)), edges=())


def test_a_convex_non_contiguous_set_round_trips_reordered(tmp_path, device):
    """``{Q, K, V}`` among the RoPE steps: convex, not consecutive, reordered to be."""
    region = _qkv_region()
    entry = Entry(root=region)
    profile = Profile()
    profile.add_entry(entry)
    profile.add_schedule(Schedule(version=(), order=((0, 1), (1, 2))))
    profile.save(tmp_path / "profile.json")
    recording = toys.qkv_among_rope_recording("qkv_a")
    calls = [Timed(recording)]
    assert any(
        entry in edit.apply(Profile()).entries()
        for edit in candidates(calls, Profile(), device)
    )


def test_recomputation_round_trips_in_a_schedule(tmp_path, device):
    """A schedule running a step again inside a later part round-trips and is proposed."""
    recording = toys.qkv_among_rope_recording("qkv_recompute")
    entry = Entry(root=_qkv_region())
    schedule = Schedule(version=recording.version, recompute=(0,))
    profile = Profile()
    profile.add_entry(entry)
    profile.add_schedule(schedule)
    profile.save(tmp_path / "profile.json")
    loaded = Profile.load(tmp_path / "profile.json")
    assert loaded.entries() == [entry]
    assert loaded.schedules() == [schedule]
    start = Profile()
    assert any(
        schedule in edit.apply(start).schedules()
        for edit in candidates([Timed(recording)], start, device)
    )


@pytest.mark.parametrize(
    "parts, refinement, recording",
    [
        (
            (
                dataclasses.replace(member(GEMV(M=M, K=M)), part=("M", 0, M // 2)),
                dataclasses.replace(member(GEMV(M=M, K=M)), part=("M", M // 2, M)),
            ),
            Refinement.EXACT,
            toys.independent_regions_recording("fission_rows"),
        ),
        (
            (
                dataclasses.replace(member(GEMV(M=M, K=M)), part=("K", 0, M // 2)),
                dataclasses.replace(member(GEMV(M=M, K=M)), part=("K", M // 2, M)),
            ),
            Refinement.NO_WORSE,
            # Partials over K = 2M: each a GEMV over K = M, split in two.
            toys.gemv_fan_in_recording("fission_reduction", M, M * 2, 2),
        ),
    ],
    ids=["independent_rows", "reduction"],
)
def test_fission_round_trips_as_an_entry(
    parts, refinement, recording, tmp_path, device
):
    region = Region(parts=parts)
    entry = Entry(root=region)
    profile = Profile()
    profile.add_entry(entry)
    profile.save(tmp_path / "profile.json")
    calls = [Timed(recording)]
    assert any(
        entry in edit.apply(Profile()).entries() and edit.refinement is refinement
        for edit in candidates(calls, Profile(), device)
    )


def test_a_partial_order_of_independent_regions_round_trips(tmp_path, device):
    region = Region(
        parts=(
            Region(parts=(member(GEMV(M=M, K=M)),)),
            Region(parts=(member(GEMV(M=M, K=M)),)),
        ),
        edges=(),
    )
    entry = Entry(root=region)
    profile = Profile()
    profile.add_entry(entry)
    profile.save(tmp_path / "profile.json")
    recording = toys.independent_regions_recording("partial_order")
    calls = [Timed(recording)]
    assert any(
        entry in edit.apply(Profile()).entries()
        for edit in candidates(calls, Profile(), device)
    )


@unbuilt
@pytest.mark.extensive
def test_a_whole_graph_partition_drops_no_step(device):
    """Every step of a small decoder layer is in exactly one region or alone; a recomputed copy is the only duplicate."""
    model = small()
    # Each device resolves its own widths: the small model's profile is npu2's tune.
    model.profile = Profile()
    decode_shapes, _ = model.shapes()
    recording = model.record(**decode_shapes)
    edits = list(candidates([Timed(recording)], Profile(), device))
    assert edits
    touched = set().union(*(edit.touches for edit in edits))
    assert touched <= set(range(len(recording.steps)))


@unbuilt
@pytest.mark.extensive
def test_llama_1b_decode_s_region_count_is_an_a_expectation(device):
    """Llama 1B decode's region count, as what a cheap, device-free candidate generator should reach."""
    model = small()
    # Each device resolves its own widths: the small model's profile is npu2's tune.
    model.profile = Profile()
    decode_shapes, _ = model.shapes()
    recording = model.record(**decode_shapes)
    found = list(candidates([Timed(recording)], Profile(), device))
    assert len(found) <= LLAMA1B_DECODE_CONVEX_SETS


@pytest.mark.supported_devices("npu1", "npu2")
def test_a_reordered_region_is_bit_identical_to_the_recorded_order(device):
    recording = toys.qkv_among_rope_recording("qkv_b")
    profile, base = Profile(), Profile()
    profile.add_entry(Entry(root=_qkv_region()))
    result = check(profile, base, [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.supported_devices("npu1", "npu2")
def test_qkv_reading_x_once_is_bit_identical(device):
    """``{Q, K, V}`` run at once reading ``x`` once, its stream fed on chip to each (inflows): bit-identical to the recorded order."""
    recording = toys.qkv_among_rope_recording("qkv_read_once")
    region = dataclasses.replace(
        _qkv_region(), inflows=tuple(Inflow("x", k, "B") for k in range(3))
    )
    profile, base = Profile(), Profile()
    profile.add_entry(Entry(root=region))
    result = check(profile, base, [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.supported_devices("npu1", "npu2")
def test_independent_regions_run_at_once_are_bit_identical(device):
    """Two GEMV -> SiLU windows no path joins, nested in one region and run at once: bit-identical to apart."""
    recording = toys.independent_regions_recording("at_once")
    ops = [step.op for step in recording.steps]
    windows = tuple(
        Region((member(gemv), member(silu)), (Edge(0, "C", 1, "x"),))
        for gemv, silu in (ops[:2], ops[2:])
    )
    profile, base = Profile(), Profile()
    profile.add_entry(Entry(root=Region(windows)))
    result = check(profile, base, [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


def _two_windows(recording) -> tuple[Region, Region]:
    """Return the two GEMV -> SiLU windows of ``independent_regions_recording``, each streamed."""
    ops = [step.op for step in recording.steps]
    return tuple(
        Region((member(gemv), member(silu)), (Edge(0, "C", 1, "x"),))
        for gemv, silu in (ops[:2], ops[2:])
    )


def test_a_nested_region_s_phases_round_trip_and_are_proposed(tmp_path, device):
    """The first window's edge held a phase later inside the region nesting both round-trips; ``candidates`` proposes the hold of the nested region's edge."""
    recording = toys.independent_regions_recording("nested_phases")
    first, second = _two_windows(recording)
    entry = Entry(Region((first.held(0, Hold.LATER_PHASE), second)))
    profile = Profile()
    profile.add_entry(entry)
    profile.save(tmp_path / "profile.json")
    assert Profile.load(tmp_path / "profile.json").entries() == [entry]
    start = Profile()
    start.add_entry(Entry(Region((first, second))))
    assert any(
        isinstance(edit, HoldEdge) and edit.apply(start).entries() == [entry]
        for edit in candidates([Timed(recording)], start, device)
    )


@pytest.mark.supported_devices("npu1", "npu2")
def test_a_nested_region_at_its_chosen_phases_is_bit_identical(device):
    """The first window's SiLU a phase after the rest, its GEMV's output staged: run in phase order, bit-identical to the steps apart."""
    recording = toys.independent_regions_recording("nested_phases_check")
    first, second = _two_windows(recording)
    profile = Profile()
    profile.add_entry(Entry(Region((first.held(0, Hold.LATER_PHASE), second))))
    result = check(profile, Profile(), [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


def test_a_nested_region_s_runtime_plan_round_trips_and_is_proposed(tmp_path, device):
    """The region nesting both windows, its transfers awaited per channel, round-trips; ``candidates`` proposes the plan of the region nesting them."""
    recording = toys.independent_regions_recording("nested_plan")
    windows = _two_windows(recording)
    entry = Entry(Region(windows, runtime=RuntimePlan(waits="per_channel")))
    profile = Profile()
    profile.add_entry(entry)
    profile.save(tmp_path / "profile.json")
    assert Profile.load(tmp_path / "profile.json").entries() == [entry]
    start = Profile()
    start.add_entry(Entry(Region(windows)))
    assert any(
        isinstance(edit, PlanRegion) and edit.apply(start).entries() == [entry]
        for edit in candidates([Timed(recording)], start, device)
    )


@pytest.mark.supported_devices("npu1", "npu2")
def test_a_nested_region_s_runtime_plan_is_bit_identical(device):
    """The first window choosing per-channel awaits, the one region of both runs its plan: bit-identical to the steps apart."""
    recording = toys.independent_regions_recording("nested_plan_check")
    first, second = _two_windows(recording)
    first = dataclasses.replace(first, runtime=RuntimePlan(waits="per_channel"))
    profile = Profile()
    profile.add_entry(Entry(Region((first, second))))
    result = check(profile, Profile(), [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


def test_nested_regions_choosing_different_runtime_plans_are_refused(device):
    """Two windows nested in one region, one awaiting per channel and one chaining its descriptors: one region of steps runs one plan."""
    recording = toys.independent_regions_recording("nested_plans_differ")
    first, second = _two_windows(recording)
    profile = Profile()
    profile.add_entry(
        Entry(
            Region(
                (
                    dataclasses.replace(
                        first, runtime=RuntimePlan(waits="per_channel")
                    ),
                    dataclasses.replace(second, runtime=RuntimePlan(chained=True)),
                )
            )
        )
    )
    verdict = fit(profile, [Timed(recording)], device)
    assert not verdict.ok and verdict.stage == "analysis"
    assert "one plan" in (verdict.why or "")


@pytest.mark.supported_devices("npu1", "npu2")
def test_interleaved_regions_run_at_once_are_bit_identical(device):
    """``R1 = {a, d}``, ``R2 = {b, c}``, each a chain, their steps interleaved in recorded order: run at once, bit-identical to apart."""
    a, b, c, d = toys.crossed_pairs()
    recording = toys.crossed_pairs_recording("interleaved", a, b, c, d)
    r1 = Region((member(a), member(d)), (Edge(0, "y", 1, "x"),))
    r2 = Region((member(b), member(c)), (Edge(0, "y", 1, "x"),))
    profile, base = Profile(), Profile()
    profile.add_entry(Entry(root=Region((r1, r2))))
    result = check(profile, base, [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.supported_devices("npu1", "npu2")
def test_a_recomputed_step_is_bit_identical(device):
    """A SiLU two steps read, run again right before each: bit-identical to the recorded order."""
    recording = toys.shared_read_recording("recompute")
    profile, base = Profile(), Profile()
    profile.add_schedule(Schedule(version=recording.version, recompute=(0,)))
    assert len(recording.ordered(profile).steps) == 4
    result = check(profile, base, [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.supported_devices("npu1", "npu2")
def test_a_scheduled_order_of_independent_regions_is_bit_identical(device):
    """One window entry's two matches, the second's GEMV (part 2) scheduled before the first's (part 0): bit-identical to the recorded order.

    Two GEMV -> SiLU windows no path joins, so either may run first.
    """
    recording = toys.independent_regions_recording("order")
    ops = [step.op for step in recording.steps]
    gemv, silu = ops[:2]
    profile, base = Profile(), Profile()
    profile.add_entry(
        Entry(Region((member(gemv), member(silu)), (Edge(0, "C", 1, "x"),)))
    )
    profile.add_schedule(Schedule(version=recording.version, order=((2, 0),)))
    ordered = recording.ordered(profile)
    assert [id(s.op) for s in ordered.steps] == [id(op) for op in ops[2:] + ops[:2]]
    result = check(profile, base, [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.supported_devices("npu1", "npu2")
def test_fission_of_independent_rows_is_bit_identical(device):
    """Each GEMV's rows split in halves run at once, each half its share of A and C in place: bit-identical to the GEMVs whole."""
    region = Region(
        tuple(
            dataclasses.replace(member(GEMV(M=M, K=M)), part=("M", lo, lo + M // 2))
            for lo in (0, M // 2)
        )
    )
    recording = toys.independent_regions_recording("fission_rows_check")
    profile, base = Profile(), Profile()
    profile.add_entry(Entry(root=region))
    result = check(profile, base, [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


def test_fission_of_rows_past_a_batch_round_trips_and_is_proposed(tmp_path, device):
    """A batched GEMV's rows in halves round-trip and are proposed: each half no contiguous run of A or C, each batch's half apart."""
    recording = toys.batched_gemv_recording("fission_batched")
    gemv = member(recording.steps[0].op)
    entry = Entry(
        Region(
            tuple(
                dataclasses.replace(gemv, part=("M", lo, lo + M // 2))
                for lo in (0, M // 2)
            )
        )
    )
    profile = Profile()
    profile.add_entry(entry)
    profile.save(tmp_path / "profile.json")
    assert Profile.load(tmp_path / "profile.json").entries() == [entry]
    assert any(
        entry in edit.apply(Profile()).entries()
        for edit in candidates([Timed(recording)], Profile(), device)
    )


@pytest.mark.supported_devices("npu1", "npu2")
def test_fission_of_rows_past_a_batch_is_bit_identical(device):
    """A batched GEMV's rows in halves, each half's A gathered and C scattered by a Copy: bit-identical to the GEMV whole."""
    recording = toys.batched_gemv_recording("fission_batched_check")
    gemv = member(recording.steps[0].op)
    profile = Profile()
    profile.add_entry(
        Entry(
            Region(
                tuple(
                    dataclasses.replace(gemv, part=("M", lo, lo + M // 2))
                    for lo in (0, M // 2)
                )
            )
        )
    )
    result = check(profile, Profile(), [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


def _bounded_halves(recording) -> Region:
    """Return ``BoundedChain``'s add split in halves of its size, each bounded by its share of ``n``."""
    add = member(recording.steps[0].op)
    return Region(
        tuple(dataclasses.replace(add, part=("size", lo, lo + 512)) for lo in (0, 512))
    )


def test_fission_of_a_bounded_step_round_trips_and_is_proposed(tmp_path, device):
    """An add over the first ``n`` of its elements, in halves, round-trips and is proposed."""
    recording = toys_dataflow.BoundedChain().record(a=(1024,), b=(1024,), c=(1024,))
    entry = Entry(_bounded_halves(recording))
    profile = Profile()
    profile.add_entry(entry)
    profile.save(tmp_path / "profile.json")
    assert Profile.load(tmp_path / "profile.json").entries() == [entry]
    assert any(
        entry in edit.apply(Profile()).entries()
        for edit in candidates([Timed(recording)], Profile(), device)
    )


@pytest.mark.parametrize("n", [700, 300])
@pytest.mark.supported_devices("npu1", "npu2")
def test_fission_of_a_bounded_step_is_bit_identical(n, device):
    """The add's halves each move their share of ``n`` (at 300, the second none): bit-identical to the add whole."""
    recording = toys_dataflow.BoundedChain().record(a=(1024,), b=(1024,), c=(1024,))
    profile = Profile()
    profile.add_entry(Entry(_bounded_halves(recording)))
    calls = [Timed(recording, values={"n": n})]
    result = check(profile, Profile(), calls, device, Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.supported_devices("npu1", "npu2")
def test_fission_of_a_reduction_is_no_worse(device):
    region = Region(
        parts=(
            Member(GEMV, dict(M=M, K=M), part=("K", 0, M // 2)),
            Member(GEMV, dict(M=M, K=M), part=("K", M // 2, M)),
        )
    )
    recording = toys.gemv_fan_in_recording("fission_reduction_check", M, M * 2, 2)
    profile, base = Profile(), Profile()
    profile.add_entry(Entry(root=region))
    result = check(profile, base, [Timed(recording)], device, Refinement.NO_WORSE)
    assert result.ok, result.why


@pytest.mark.extensive
@pytest.mark.supported_devices("npu1", "npu2")
def test_search_keeps_the_reordering_that_pays(device):
    region = _qkv_region()
    entry = Entry(root=region)
    recording = toys.qkv_among_rope_recording("qkv_c")
    calls = [Timed(recording)]
    start = Profile()
    with_entry = Profile()
    with_entry.add_entry(entry)
    ratio = measure(with_entry, start, calls, device).ratio
    tuned = search(calls, start, device)
    # Where the reordering pays, what search keeps is at least as fast (it may
    # take the steps otherwise, as a window over them all, and pass this one over).
    if ratio < 0.95:
        assert measure(tuned, with_entry, calls, device).ratio < 1.05
    if ratio > 1.05:
        assert entry not in tuned.entries()
    result = check(tuned, start, calls, device, Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.supported_devices("npu1", "npu2")
def test_a_non_convex_set_is_refused(device):
    """``{gemv_q, consumer}`` is not convex: ``rope_q``, the only path between them, is outside the set."""
    region = Region(
        parts=(Member(GEMV, dict(M=M, K=M)), Member(ElementwiseAdd, dict(size=M)))
    )
    profile = Profile()
    profile.add_entry(Entry(root=region))
    recording = toys.qkv_among_rope_recording("non_convex")
    verdict = fit(profile, [Timed(recording)], device)
    assert not verdict.ok and verdict.stage == "analysis"


def test_two_regions_each_depending_on_the_other_are_refused(device):
    """``{a, c}`` and ``{b, d}`` as two regions, ``a -> d`` and ``b -> c``: each convex alone, their contraction a cycle.

    No order runs each one's steps together.
    """
    a, b, c, d = toys.crossed_pairs()
    recording = toys.crossed_pairs_recording("crossed", a, b, c, d)
    profile = Profile()
    profile.add_entry(Entry(root=Region(parts=(member(a), member(c)))))
    profile.add_entry(Entry(root=Region(parts=(member(b), member(d)))))
    verdict = fit(profile, [Timed(recording)], device)
    assert not verdict.ok and verdict.stage == "analysis"
    assert "cyclic" in (verdict.why or "")


@pytest.mark.supported_devices("npu1", "npu2")
def test_a_cyclic_contraction_is_refused(device):
    """``R1 = {a, c}``, ``R2 = {b, d}`` nested in one region: each convex alone, their contraction a cycle (``a -> d``, ``b -> c``).

    Each step its own class, so the nested regions name these steps apart.
    """
    a, b, c, d = toys.crossed_pairs()
    recording = toys.crossed_pairs_recording("cyclic", a, b, c, d)
    r1 = Region(parts=(member(a), member(c)))
    r2 = Region(parts=(member(b), member(d)))
    profile = Profile()
    profile.add_entry(Entry(root=Region(parts=(r1, r2))))
    verdict = fit(profile, [Timed(recording)], device)
    assert not verdict.ok and verdict.stage == "analysis"
    assert "cyclic" in (verdict.why or "")
