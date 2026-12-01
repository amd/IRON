# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Region shape and schedule, over the composition contract."""

from __future__ import annotations

import dataclasses

import numpy as np
import pytest
from aie.utils import set_current_device
from ml_dtypes import bfloat16

import iron
from iron.common.declare import Unresolvable
from iron.common.declare.composition import (
    Edge,
    EdgeWaits,
    Entry,
    Hold,
    Inflow,
    Member,
    Refinement,
    Region,
    RuntimePlan,
    Schedule,
    Scope,
    Substitution,
)
from iron.common.declare.operand import Staging, Unstageable
from iron.common.declare.profile import Profile
from iron.common.elementwise import BinaryElementwise, FinishStep
from iron.common.graph.compiled import apply_profile, image_recording
from iron.common.graph.fusion import composed
from iron.common.graph.record import HostStep, Recording, rows_apart
from iron.common.graph.sdf import Derivation
from iron.common.image.link import FullELF, PerStep
from iron.common.image.packaging import attached_part
from iron.common.image.sequence import Image
from iron.common.image.step import BufferRef, EdgeKind, SequenceStep
from iron.operators import (
    GEMM,
    GEMV,
    MHA,
    DepthwiseConv1d,
    ElementwiseAdd,
    ElementwiseMul,
    ReLU,
    RoPE,
    Sample,
    Sigmoid,
    SiLU,
    Tanh,
)
from iron.tests.support import sequences, toys_dataflow, toys_schedule, toys_settings
from iron.tests.support import toys_composition as toys
from iron.tests.support.llama_model import small
from iron.tests.support.toys_edges import chain, member
from iron.tests.support.tuning import unbuilt
from iron.tune.autotune import Timed
from iron.tune.fusions import drawn_inputs
from iron.tune.search import (
    CONNECTED_STEPS,
    AddEntry,
    DepthEdge,
    HoldEdge,
    PlanRegion,
    ScheduleVersion,
    built_alike,
    candidates,
    check,
    fit,
    measure,
    pruned,
    search,
)

pytestmark = pytest.mark.usefixtures("device")

M = 64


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
    schedule = Schedule(
        version=recording.version, recompute=(recording.steps[0].outputs[0].ref().root,)
    )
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


def _projection_rope_mha() -> tuple[Recording, Region]:
    """Return the small decode and its projection -> RoPE -> split MHA, staged."""
    model = small()
    decode, _ = model.shapes()
    recording = model.record(**decode)
    mha = next(s for s in recording.steps if isinstance(s.op, MHA))
    (q,) = [r.root for b, r in zip(mha.op.buffers, mha.refs()) if b.name == "Q"]
    rope = next(
        s
        for s in recording.steps
        if s is not mha and any(r.root == q for r in s.refs())
    )
    (x,) = [r.root for b, r in zip(rope.op.buffers, rope.refs()) if b.name == "x"]
    projection = next(
        s
        for s in recording.steps
        if s is not rope and any(r.root == x for r in s.refs())
    )
    plain = Region(
        tuple(member(s.op) for s in (projection, rope, mha)),
        (
            Edge(0, "C", 1, "x", kind=EdgeKind.STAGED),
            Edge(1, "y", 2, "Q", kind=EdgeKind.STAGED),
        ),
    )
    return recording, plain


def _norm_head_sample() -> tuple[Recording, Region]:
    """Return the small decode and its final norm -> head GEMV -> Sample, staged, the sampled tokens carried on chip into the next call's Sample."""
    model = small()
    decode, _ = model.shapes()
    recording = model.record(**decode)
    sample = max(i for i, s in enumerate(recording.steps) if isinstance(s.op, Sample))
    plain = Region(
        tuple(member(recording.steps[s].op) for s in range(sample - 2, sample + 1)),
        (
            Edge(0, "y", 1, "B"),
            Edge(1, "C", 2, "logits", kind=EdgeKind.STAGED),
            Edge(2, "tokens", 2, "tokens", kind=EdgeKind.STAGED),
        ),
    )
    return recording, plain


def test_a_wait_naming_its_edge_is_held_only_at_that_edge_s_role(device):
    """The small decode's final norm -> head GEMV -> Sample waits on Sample's carried ``tokens``: held at that role alone, in memory, it fits.

    No core of Sample reads ``tokens``'s lanes. ``EdgeWaits`` names the
    edge, so ``Region.held_forms`` keeps only the moves holding Sample's
    ``tokens`` edges.
    """
    if device.resolve().name != "npu2":
        pytest.skip("the small model's profile is npu2's tune")
    recording, plain = _norm_head_sample()
    profile = Profile()
    profile.add_entry(Entry(root=plain))
    with pytest.raises(EdgeWaits, match="no core of Sample reads tokens") as waits:
        fit(profile, [Timed(recording)], device)
    assert waits.value.role == (Sample, "tokens")
    every = [repr(form) for form in plain.held_forms()]
    scoped = [repr(form) for form in plain.held_forms(waits.value.role)]
    assert set(scoped) < set(every)
    held = plain.held(2, Hold.MEMORY)
    assert repr(held) in scoped
    assert repr(plain.held(0, Hold.DDR)) not in scoped
    profile = Profile()
    profile.add_entry(Entry(root=held))
    result = fit(profile, [Timed(recording)], device)
    assert result.ok, result.why


def test_an_l1_edge_held_elsewhere_leaves_the_worker_no_other_l1_edge_keeps():
    """Held anywhere but ``L1``, an edge's steps leave the worker it put them on, but where another ``L1`` edge still joins them."""
    _, region = chain()
    both = region.held(0, Hold.L1).held(1, Hold.L1)
    assert both.workers == ((0, 1, 2),)
    assert both.held(1, Hold.MEMTILE).workers == ((0, 1),)
    assert both.held(0, Hold.DDR).workers == ((1, 2),)
    assert both.held(0, Hold.MEMORY).workers == ((1, 2),)
    for place in Hold:
        if place is not Hold.L1:
            held = region.held(1, Hold.L1).held(1, place)
            assert held.workers == ()
            assert held == region.held(1, place)


def test_a_wait_s_role_holds_the_edges_of_a_member_naming_its_class_or_a_base():
    """A member naming ``BinaryElementwise``, which the multiply's step is: a wait at the multiply's ``a`` holds that member's edge, as its occurrences match."""
    _, region = chain()
    norm, mul = region.parts[1:]
    based = dataclasses.replace(
        region,
        parts=(
            region.parts[0],
            norm,
            Member(BinaryElementwise, mul.dims, mul.tunables),
        ),
    )
    held = based.held_forms((ElementwiseMul, "a"))
    assert held
    assert held == based.held_forms((BinaryElementwise, "a"))
    assert based.held_forms((SiLU, "a")) == ()


def test_a_form_moving_an_l1_role_off_it_fits_as_the_region_held_there_alone(device):
    """The small decode's projection -> RoPE -> split MHA, ``Q`` held in ``L1``: its forms holding ``Q`` in host memory are the plain region's, no stale worker, and fit."""
    if device.resolve().name != "npu2":
        pytest.skip("the small model's profile splits MHA on npu2 only")
    recording, plain = _projection_rope_mha()
    on_one = plain.held(1, Hold.L1)
    assert on_one.workers == ((1, 2),)
    for form in (on_one.held(1, Hold.DDR), on_one.held(1, Hold.DDR).held(0, Hold.DDR)):
        assert form.workers == ()
        profile = Profile()
        profile.add_entry(Entry(root=form))
        result = fit(profile, [Timed(recording)], device)
        assert result.ok, result.why
    assert on_one.held(1, Hold.DDR) == plain.held(1, Hold.DDR)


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


def test_the_regions_proposed_on_a_decode_are_its_convex_joined_sets(device):
    """Every convex set of 2 to ``CONNECTED_STEPS`` steps hand-offs or memory dependences join is proposed on the small decode.

    Every region proposed is convex, and each with edges consecutive or
    joined. Enumerated here from
    the recording's dependences and its steps' buffers, not by
    ``candidates``' code: a hand-off joins a step to a later one reading a
    buffer it alone writes, whole; a memory dependence one reading a buffer
    it writes in part or beside others (a KV cache two copies write); a set
    is convex
    where no step outside it depends on one of it and has one depend on it,
    and no host step runs among its steps. Some sets are joined only
    through memory.
    """
    model = small()
    # Each device resolves its own widths: the small model's profile is npu2's tune.
    model.profile = Profile()
    decode_shapes, _ = model.shapes()
    recording = model.record(**decode_shapes)
    steps = recording.steps
    after: list[set[int]] = [set() for _ in steps]
    for i, j in recording.dependences():
        after[i].add(j)
    reach: list[set[int]] = [set() for _ in steps]
    for i in reversed(range(len(steps))):
        for j in after[i]:
            reach[i] |= {j} | reach[j]
    whole = [
        {
            ref.root
            for ref, b in zip(step.refs(), step.op.buffers)
            if b.drains and ref.nbytes is None
        }
        for step in steps
    ]
    _, writers = recording.users()
    handed: list[set[int]] = [set() for _ in steps]
    joined: list[set[int]] = [set() for _ in steps]
    for j, later in enumerate(steps):
        reads, _ = later.roots()
        for i in range(j):
            shared = set(reads) & set(steps[i].roots()[1])
            if shared:
                joined[i] |= {j}
                joined[j] |= {i}
            if any(writers[r] == [i] for r in shared & whole[i]):
                handed[i] |= {j}
                handed[j] |= {i}

    def convex(group: frozenset[int]) -> bool:
        outside = set().union(*(reach[i] for i in group)) - group
        return not any(reach[o] & group for o in outside) and not any(
            min(group) < h.at <= max(group) for h in recording.host
        )

    def connected(group: frozenset[int], near: list[set[int]]) -> bool:
        seen, frontier = {min(group)}, [min(group)]
        while frontier:
            for j in near[frontier.pop()] & group - seen:
                seen.add(j)
                frontier.append(j)
        return seen == group

    edits = list(candidates([Timed(recording)], Profile(), device))
    regions = [
        e
        for e in edits
        if isinstance(e, AddEntry)
        and isinstance(e.entry.root, Region)
        and len(e.entry.root.parts) > 1
        and all(isinstance(p, Member) and p.part is None for p in e.entry.root.parts)
    ]
    assert all(convex(e.touches) for e in regions)
    assert all(
        connected(e.touches, joined) or max(e.touches) - min(e.touches) < len(e.touches)
        for e in regions
        if e.entry.root.edges
    )
    proposed = {frozenset(m) for e in regions for m in recording.occurrences(e.entry)}
    sets: set[frozenset[int]] = set()
    grown = {frozenset([s]) for s in range(len(steps))}
    for _ in range(CONNECTED_STEPS - 1):
        grown = {g | {k} for g in grown for s in g for k in joined[s] - g}
        sets |= {g for g in grown if convex(g)}
    assert {g for g in sets if connected(g, handed)}
    assert {g for g in sets if not connected(g, handed)}
    assert not sorted(sorted(g) for g in sets - proposed)


@pytest.mark.supported_devices("npu1", "npu2")
def test_a_reordered_region_is_bit_identical_to_the_recorded_order(device):
    recording = toys.qkv_among_rope_recording("qkv_b")
    profile, base = Profile(), Profile()
    profile.add_entry(Entry(root=_qkv_region()))
    result = check(profile, base, [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.supported_devices("npu1", "npu2")
def test_qkv_reading_x_once_is_bit_identical(device):
    """``{Q, K, V}`` run at once reading ``x`` once, its stream fed on chip to each (inflows): bit-identical to the recorded order.

    The fused dispatch takes ``x`` once: one host fill.
    """
    recording = toys.qkv_among_rope_recording("qkv_read_once")
    region = dataclasses.replace(
        _qkv_region(), inflows=tuple(Inflow("x", k, "B") for k in range(3))
    )
    profile, base = Profile(), Profile()
    profile.add_entry(Entry(root=region))
    ordered = recording.ordered(profile)
    _, (fusion,) = composed(ordered, profile)
    refs = fusion.host_refs([SequenceStep(s.op, s.refs()) for s in ordered.steps])
    assert [ref.root for ref in refs].count("x") == 1
    result = check(profile, base, [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.supported_devices("npu1", "npu2")
def test_an_inflow_s_source_sent_as_packets_feeds_its_readers_too(device):
    """``{Q, K, V}`` reading ``x`` once, the host fills sent as packet flows: bit-identical to the steps apart.

    ``x``'s packet flow into Q's cores is the stream K's and V's read too:
    one packet flow, three consumers (``Fusion.packets``, ``Fusion.inflows``).
    Packaged as the device dispatches: npu1's an xclbin per step.
    """
    recording = toys.qkv_among_rope_recording("qkv_packets")
    region = dataclasses.replace(
        _qkv_region(), inflows=tuple(Inflow("x", k, "B") for k in range(3))
    )
    profile = Profile()
    profile.add_entry(Entry(root=region))
    built, (fusion,), _ = apply_profile(recording, profile, device)
    inputs = drawn_inputs(built, 0)
    outputs = []
    for fusions in ((dataclasses.replace(fusion, packets=True),), ()):
        packaging = FullELF() if device.can_dispatch_full_elf else PerStep()
        image = Image(built, packaging, fusions=fusions)
        image.compile()
        run = image.get_callable()
        for h, x in zip(built.inputs, inputs, strict=True):
            run.get_buffer(BufferRef(h.name)).numpy_view()[:] = x.reshape(-1)
        run()
        outputs.append(
            [run.get_buffer(BufferRef(h.name)).numpy().copy() for h in built.outputs]
        )
    for fused, apart in zip(*outputs, strict=True):
        assert np.array_equal(fused.view(np.uint8), apart.view(np.uint8))


def test_an_inflow_read_in_two_phases_is_proposed(device):
    """The window over ``x``'s four readers, its inflows reading ``x`` once, is proposed; with one edge held a phase later, so is the other."""
    region, recording = toys.split_phase_readers("split_phases_proposed")
    assert any(
        isinstance(edit, AddEntry) and edit.entry == Entry(region)
        for edit in candidates([Timed(recording)], Profile(), device)
    )
    start = Profile()
    start.add_entry(Entry(region.held(0, Hold.LATER_PHASE)))
    assert any(
        isinstance(edit, HoldEdge)
        and edit.apply(start).entries()
        == [Entry(region.held(0, Hold.LATER_PHASE).held(1, Hold.LATER_PHASE))]
        for edit in candidates([Timed(recording)], start, device)
    )


@pytest.mark.parametrize("place", [Hold.LATER_PHASE, Hold.DDR], ids=lambda h: h.value)
@pytest.mark.supported_devices("npu1", "npu2")
def test_an_inflow_read_in_two_phases_is_read_once_a_phase(place, device):
    """``x``'s readers in two phases: each phase's first reader fills ``x`` and feeds the other there, bit-identical.

    A phase's sequence awaits its own fills, so one fill cannot feed a
    later phase: the dispatch takes ``x`` once a phase.
    """
    region, recording = toys.split_phase_readers(f"split_phases_{place.value}")
    profile = Profile()
    profile.add_entry(Entry(region.held(0, place).held(1, place)))
    ordered = recording.ordered(profile)
    _, (fusion,) = composed(ordered, profile)
    assert fusion.inflows == ((0, "x", 1, "x", None), (2, "a", 3, "a", None))
    refs = fusion.host_refs([SequenceStep(s.op, s.refs()) for s in ordered.steps])
    assert [ref.root for ref in refs].count("x") == 2
    result = check(profile, Profile(), [Timed(recording)], device, Refinement.EXACT)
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


def _reordered_windows(recording) -> Region:
    """Return the two windows of ``independent_regions_recording`` as one region of their four steps, the first's SiLU a phase after the rest."""
    gemv0, silu0, gemv1, silu1 = (member(step.op) for step in recording.steps)
    return Region(
        (gemv0, silu0, gemv1, silu1), (Edge(0, "C", 1, "x"), Edge(2, "C", 3, "x"))
    ).held(0, Hold.LATER_PHASE)


def test_a_region_its_phases_reorder_is_composed_and_fitted(device):
    """The two windows as one region, the first's SiLU a phase later: run after the second window, and still matched there.

    The composer builds it as one fusion over its four steps, in phase
    order; fit analyses it, refusing its held edge below its least depth.
    """
    recording = toys.independent_regions_recording("reordered_by_phases")
    region = _reordered_windows(recording)
    profile = Profile()
    profile.add_entry(Entry(region))
    ordered = recording.ordered(profile)
    assert [s.op for s in ordered.steps] == [
        recording.steps[s].op for s in (0, 2, 3, 1)
    ]
    assert ordered.occurrences(Entry(region)) == ((0, 3, 1, 2),)
    _, fused = composed(ordered, profile)
    assert [(f.steps, f.phases) for f in fused] == [((0, 1, 2, 3), (0, 0, 0, 1))]
    assert fit(profile, [Timed(recording)], device).ok
    below = Profile()
    below.add_entry(Entry(region.deepened(0, 0)))
    verdict = fit(below, [Timed(recording)], device)
    assert not verdict.ok and verdict.stage == "analysis"
    assert "below its least depth" in (verdict.why or "")


def test_a_region_over_steps_another_gathered_gives_way(device):
    """The second window, refused alone below its least depth, after the region of both windows: it gives way, and only that region is built."""
    recording = toys.independent_regions_recording("gives_way")
    region = _reordered_windows(recording)
    gemv1, silu1 = (member(step.op) for step in recording.steps[2:])
    window = Region((gemv1, silu1), (Edge(0, "C", 1, "x"),)).deepened(0, 0)
    alone = Profile()
    alone.add_entry(Entry(window))
    verdict = fit(alone, [Timed(recording)], device)
    assert not verdict.ok and "below its least depth" in (verdict.why or "")
    profile = Profile()
    profile.add_entry(Entry(region))
    profile.add_entry(Entry(window))
    assert fit(profile, [Timed(recording)], device).ok
    _, fused = composed(recording.ordered(profile), profile)
    assert [f.steps for f in fused] == [(0, 1, 2, 3)]


@pytest.mark.supported_devices("npu1", "npu2")
def test_a_region_its_phases_reorder_is_bit_identical(device):
    """The two windows as one region, the first's SiLU a phase later, run in phase order: bit-identical to the steps apart."""
    recording = toys.independent_regions_recording("reordered_by_phases_check")
    profile = Profile()
    profile.add_entry(Entry(_reordered_windows(recording)))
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
def test_dependent_nested_regions_run_with_a_wait_are_bit_identical(device):
    """Two windows nested in one region, the second reading the first's output through host memory: bit-identical to apart.

    One fusion of the four steps, the second window's first step waiting on
    the first window's last.
    """
    a, b, c, d = toys.crossed_pairs()
    recording = toys.dependent_windows_recording("dependent_nested", a, b, c, d)
    first = Region((member(a), member(b)), (Edge(0, "y", 1, "x"),))
    second = Region((member(c), member(d)), (Edge(0, "y", 1, "x"),))
    profile = Profile()
    profile.add_entry(Entry(Region((first, second))))
    _, (fusion,) = composed(recording.ordered(profile), profile)
    assert fusion.steps == (0, 1, 2, 3) and fusion.waits == ((1, 2),)
    result = check(profile, Profile(), [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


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


def test_interleaved_nested_regions_edges_are_proposed_deeper(device):
    """``R1 = {a, d}`` and ``R2 = {b, c}`` nested, their steps interleaved in recorded order: ``candidates`` proposes each edge deeper, analysed as built."""
    a, b, c, d = toys.crossed_pairs()
    recording = toys.crossed_pairs_recording("interleaved_depths", a, b, c, d)
    entry = Entry(
        Region(
            (
                Region((member(a), member(d)), (Edge(0, "y", 1, "x"),)),
                Region((member(b), member(c)), (Edge(0, "y", 1, "x"),)),
            )
        )
    )
    start = Profile()
    start.add_entry(entry)
    for index in range(2):
        assert any(
            isinstance(edit, DepthEdge) and edit.entry == entry and edit.index == index
            for edit in candidates([Timed(recording)], start, device)
        )


@pytest.mark.supported_devices("npu1", "npu2")
def test_a_recomputed_step_is_bit_identical(device):
    """A SiLU two steps read, run again right before each: bit-identical to the recorded order."""
    recording = toys.shared_read_recording("recompute")
    profile, base = Profile(), Profile()
    profile.add_schedule(
        Schedule(
            version=recording.version,
            recompute=(recording.steps[0].outputs[0].ref().root,),
        )
    )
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
    """``{gemv_q, consumer}`` is not convex: ``rope_q``, the only path between them, is outside the set.

    No hold of its edges changes that, so it is no stepping stone (``Fit.held``).
    """
    region = Region(
        parts=(Member(GEMV, dict(M=M, K=M)), Member(ElementwiseAdd, dict(size=M)))
    )
    profile = Profile()
    profile.add_entry(Entry(root=region))
    recording = toys.qkv_among_rope_recording("non_convex")
    verdict = fit(profile, [Timed(recording)], device)
    assert not verdict.ok and verdict.stage == "analysis"
    assert not verdict.held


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


class StagedAfterARead(iron.Graph):
    """A SiLU of ``staged``, read by a Tanh; the host then stages the input into ``staged``, and a ReLU reads the SiLU's output."""

    def __init__(self):
        self.staged = iron.state((M,))

    def body(self, x):
        s = SiLU.step(self.staged, tile_size=32)
        t = Tanh.step(s, tile_size=32)
        iron.on_host(self.stage, x, writes=(self.staged,))
        return t, ReLU.step(s, tile_size=32)

    def stage(self, x, staged):
        staged[:] = x


def test_a_step_run_again_keeps_a_host_step_after_its_reader(device):
    """The host copies the ReLU's output after it: the SiLU run again before the Tanh and the ReLU, the host step still runs after the ReLU."""
    recording = toys.SharedReadThenHost().record(x=(M,))
    again = recording.recomputed([0])
    assert [type(s.op) for s in again.steps] == [SiLU, Tanh, SiLU, ReLU]
    assert [h.at for h in again.host] == [4]


@pytest.mark.supported_devices("npu1", "npu2")
def test_a_step_run_again_before_a_host_step_is_bit_identical(device):
    """The SiLU run again for each reader, the host then copying the ReLU's output into a state: bit-identical, that state too."""
    recording = toys.SharedReadThenHost().record(x=(M,))
    profile = Profile()
    profile.add_schedule(
        Schedule(
            version=recording.version,
            recompute=(recording.steps[0].outputs[0].ref().root,),
        )
    )
    result = check(profile, Profile(), [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


def test_a_step_reading_what_a_later_host_step_writes_is_not_run_again(device):
    """The host writes the SiLU's input between its readers: neither run again nor proposed.

    Run again before the ReLU, the SiLU would read what the host wrote.
    """
    recording = StagedAfterARead().record(x=(M,))
    with pytest.raises(ValueError, match="a host step after it writes"):
        recording.recomputed([0])
    edits = list(candidates([Timed(recording)], Profile(), device))
    assert not any(
        isinstance(e, ScheduleVersion) and e.field == "recompute" for e in edits
    )


def _silu_then_a_tanh_apart() -> Recording:
    """Return a SiLU of ``x``, a Tanh of ``y`` and a ReLU of the SiLU's output: run again before the ReLU, the SiLU runs after the Tanh."""
    silu, tanh, relu = (op(size=M, tile_size=32) for op in (SiLU, Tanh, ReLU))
    steps = sequences.steps((silu, "x", "s"), (tanh, "y", "t"), (relu, "s", "r"))
    return Recording.of_steps("moved_by_a_recompute", steps, ["x", "y"], ["t", "r"])


def test_a_step_run_again_stays_run_again_once_an_earlier_step_runs_as_its_graph(
    device,
):
    """A SiLU run again where read, after a fused decode MHA, then the MHA run as its graph: the schedule still runs the SiLU again, and fit admits both.

    The graph's four steps come before the SiLU, so a schedule naming it by
    its place would name the graph's GEMV, whose input another step writes.
    """
    mha = toys.decode_attention_operator(128, 64, 32)
    silu, tanh, relu = (op(size=M, tile_size=32) for op in (SiLU, Tanh, ReLU))
    steps = sequences.steps(
        (mha, "Q", "K", "V", "out"),
        (silu, "x", "s"),
        (tanh, "s", "t"),
        (relu, "s", "r"),
    )
    recording = Recording.of_steps(
        "graph_before_a_recompute", steps, ["Q", "K", "V", "x"], ["out", "t", "r"]
    )
    calls = [Timed(recording)]
    (recompute,) = [
        edit
        for edit in candidates(calls, Profile(), device)
        if isinstance(edit, ScheduleVersion) and edit.field == "recompute"
    ]
    profile = recompute.apply(Profile())
    profile.add_substitution(Substitution(member(mha), "graph"))
    verdict = fit(profile, calls, device)
    assert verdict.ok, verdict.why
    with set_current_device(device):
        run = recording.substituted(profile).ordered(profile)
    assert [type(step.op) for step in run.steps].count(SiLU) == 2


def test_regions_proposed_after_a_recompute_match_the_steps_run_again(device):
    """The SiLU run again before the ReLU, after the Tanh: each region ``candidates`` then proposes matches the steps as they run.

    So ``fit`` decides each. Proposed over the steps as recorded, a region
    of the SiLU and the Tanh would match nowhere ``fit`` looks: the SiLU now
    runs after the Tanh.
    """
    recording = _silu_then_a_tanh_apart()
    profile = Profile()
    profile.add_schedule(
        Schedule(
            version=recording.version,
            recompute=(recording.steps[0].outputs[0].ref().root,),
        )
    )
    calls = [Timed(recording)]
    regions = [
        edit.entry
        for edit in candidates(calls, profile, device)
        if isinstance(edit, AddEntry) and isinstance(edit.entry.root, Region)
    ]
    assert Entry(Region(tuple(member(s.op) for s in recording.steps[1::-1]))) in regions
    for entry in regions:
        edited = profile.copy()
        edited.add_entry(entry)
        assert recording.ordered(edited).occurrences(entry), entry
        try:
            fit(edited, calls, device)
        except NotImplementedError:
            continue


def test_regions_proposed_beside_a_fission_name_its_parts(device):
    """Each GEMV split in halves of its rows: each region ``candidates`` then proposes matches the parts, each named by its step and share.

    None is split again.
    """
    recording = toys.independent_regions_recording("beside_a_fission")
    profile = _halves(recording.steps[0].op, "M", M)
    calls = [Timed(recording)]
    regions = [
        edit.entry
        for edit in candidates(calls, profile, device)
        if isinstance(edit, AddEntry) and isinstance(edit.entry.root, Region)
    ]
    split = {m.part for entry in regions for m in entry.root.steps() if m.cls is GEMV}
    assert split == {("M", 0, M // 2), ("M", M // 2, M)}
    for entry in regions:
        edited = profile.copy()
        edited.add_entry(entry)
        assert recording.ordered(edited).occurrences(entry), entry


def test_a_region_over_a_split_s_part_takes_its_scope_revisions(device):
    """A region over a GEMV's second half and its SiLU, kept beside the split: ``candidates`` offers it each other scope, as it does the region unsplit.

    Its matches are of the steps the split runs, which the call as recorded
    does not hold.
    """
    recording = toys.independent_regions_recording("chosen_parts")
    profile = _halves(recording.steps[0].op, "M", M)
    calls = [Timed(recording)]
    over = next(
        edit.entry
        for edit in candidates(calls, profile, device)
        if isinstance(edit, AddEntry)
        and isinstance(edit.entry.root, Region)
        and [m.part is None for m in edit.entry.root.steps()] == [False, True]
    )
    profile.add_entry(over)
    scopes = {
        edit.entry.scope
        for edit in candidates(calls, profile, device)
        if isinstance(edit, AddEntry) and edit.replaces == over
    }
    assert Scope(occurrences=(0,)) in scopes
    assert Scope(versions=frozenset({recording.version})) in scopes


def test_no_region_is_proposed_over_a_kept_fold_s_steps(device):
    """A GEMV and the add folded into its cores, kept: every region ``candidates`` then proposes matches the steps fit matches on, none naming the folded steps.

    The fold runs them as one step, which no other entry names.
    """
    recording = toys.gemv_add_recording("kept_fold_proposals")
    calls = [Timed(recording)]
    profile = Profile()
    profile.add_entry(
        next(
            edit.entry
            for edit in candidates(calls, profile, device)
            if isinstance(edit, AddEntry)
            and isinstance(edit.entry.root, Region)
            and edit.entry.root.workers
        )
    )
    regions = [
        edit.entry
        for edit in candidates(calls, profile, device)
        if isinstance(edit, AddEntry)
        and isinstance(edit.entry.root, Region)
        and edit.replaces is None
    ]
    for entry in regions:
        edited = profile.copy()
        edited.add_entry(entry)
        with set_current_device(device):
            image = image_recording(recording, edited)
        assert image.occurrences(entry), entry


def test_a_region_of_steps_a_recompute_moves_apart_gives_way(device):
    """The SiLU and the Tanh as recorded, the SiLU run again after the Tanh: the region gives way to the schedule, built nowhere.

    It names the call's steps as recorded, so it is no other graph's entry.
    """
    recording = _silu_then_a_tanh_apart()
    profile = Profile()
    profile.add_schedule(
        Schedule(
            version=recording.version,
            recompute=(recording.steps[0].outputs[0].ref().root,),
        )
    )
    profile.add_entry(Entry(Region(tuple(member(s.op) for s in recording.steps[:2]))))
    assert fit(profile, [Timed(recording)], device).ok
    _, fused = composed(recording.ordered(profile), profile)
    assert not fused


def test_a_split_of_steps_another_split_takes_gives_way(device):
    """Each GEMV split in halves of its rows, then in halves of its sum: the second split gives way to the first, as which the steps run.

    The first entry naming a step splits it, so the second's parts are
    nowhere; with its own split alone it matches the steps, so it is no
    other graph's entry.
    """
    recording = toys.independent_regions_recording("split_twice")
    gemv = recording.steps[0].op
    profile = _halves(gemv, "M", M)
    profile.add_entry(_halves(gemv, "K", M).entries()[0])
    assert fit(profile, [Timed(recording)], device).ok
    parts = {step.part for step in recording.ordered(profile).steps}
    assert parts == {None, ("M", 0, M // 2), ("M", M // 2, M)}


def test_a_region_of_a_step_a_fold_takes_gives_way(device):
    """A GEMV and the add folded into its cores, then a region of the GEMV alone: the region gives way to the fold, whose step the GEMV runs in."""
    recording = toys.gemv_add_recording("fold_then_region")
    calls = [Timed(recording)]
    profile = Profile()
    profile.add_entry(
        next(
            edit.entry
            for edit in candidates(calls, profile, device)
            if isinstance(edit, AddEntry)
            and isinstance(edit.entry.root, Region)
            and edit.entry.root.workers
        )
    )
    profile.add_entry(Entry(Region((member(recording.steps[0].op),))))
    assert fit(profile, calls, device).ok


def test_a_region_a_later_split_displaces_is_pruned_and_the_build_is_unchanged(device):
    """Each GEMV and its SiLU as a region, then each GEMV split in halves of its rows: pruning drops the region and builds the same.

    The split runs, so the region composes nowhere: fit gives it way, and
    search keeps such a take.
    """
    recording = toys.independent_regions_recording("split_after")
    gemv, silu = (member(step.op) for step in recording.steps[:2])
    region = Entry(Region((gemv, silu), (Edge(0, "C", 1, "x"),)))
    split = _halves(recording.steps[0].op, "M", M).entries()[0]
    profile = Profile()
    profile.add_entry(region)
    profile.add_entry(split)
    calls = [Timed(recording)]
    assert fit(profile, calls, device).ok
    kept = pruned(profile, calls, device)
    assert kept.entries() == [split]
    assert built_alike(kept, profile, calls, device)


def test_a_region_a_recompute_moves_apart_is_pruned_and_the_build_is_unchanged(device):
    """The SiLU and the Tanh as recorded, then the SiLU run again after the Tanh: the region composes nowhere; pruning drops it and keeps the schedule."""
    recording = _silu_then_a_tanh_apart()
    profile = Profile()
    profile.add_entry(Entry(Region(tuple(member(s.op) for s in recording.steps[:2]))))
    schedule = Schedule(
        version=recording.version, recompute=(recording.steps[0].outputs[0].ref().root,)
    )
    profile.add_schedule(schedule)
    calls = [Timed(recording)]
    kept = pruned(profile, calls, device)
    assert kept.entries() == [] and kept.schedules() == [schedule]
    assert built_alike(kept, profile, calls, device)


def test_a_width_a_fold_displaces_is_pruned_and_the_fold_kept(device):
    """A GEMV and the add folded into its cores, then the GEMV at another width alone: pruning drops the width, keeps the fold, and builds the same.

    The fold runs the GEMV, so the width composes nowhere.
    """
    recording = toys.gemv_add_recording("fold_then_width")
    calls = [Timed(recording)]
    fold = next(
        edit.entry
        for edit in candidates(calls, Profile(), device)
        if isinstance(edit, AddEntry)
        and isinstance(edit.entry.root, Region)
        and edit.entry.root.workers
    )
    gemv = recording.steps[0].op
    width = next(
        w
        for w in gemv.resolved(device)._domains(device)["num_aie_columns"]
        if w != gemv.resolved(device).num_aie_columns
    )
    profile = Profile()
    profile.add_entry(fold)
    profile.add_entry(
        Entry(
            Region(
                (
                    dataclasses.replace(
                        member(gemv), tunables={"num_aie_columns": width}
                    ),
                )
            )
        )
    )
    kept = pruned(profile, calls, device)
    assert kept.entries() == [fold]
    assert built_alike(kept, profile, calls, device)


def test_pruning_keeps_every_entry_that_composes(device):
    """The SiLU and the Tanh as one region, and the ReLU at another width: both compose, so pruning keeps both."""
    recording = _silu_then_a_tanh_apart()
    relu = recording.steps[2].op
    resolved = relu.resolved(device)
    width = next(
        w
        for w in resolved._domains(device)["num_aie_columns"]
        if w != resolved.num_aie_columns
    )
    profile = Profile()
    profile.add_entry(Entry(Region(tuple(member(s.op) for s in recording.steps[:2]))))
    profile.add_entry(
        Entry(
            Region(
                (
                    dataclasses.replace(
                        member(relu), tunables={"num_aie_columns": width}
                    ),
                )
            )
        )
    )
    calls = [Timed(recording)]
    assert pruned(profile, calls, device).entries() == profile.entries()


def test_pruning_keeps_what_another_part_builds(device):
    """A chain of four steps: a region over the first two scoped to another part, regions over the middle two and the last two, and the first two again unscoped: pruning drops only the repeat.

    This host builds the middle region alone, so the last region composes
    nowhere here; but the other part builds its own region over the first
    two, the middle region gives way, and the last composes there. Both the
    other part's region and the last stay; the build here is unchanged.
    """
    ops = [op(size=M, tile_size=32) for op in (SiLU, Tanh, ReLU, Sigmoid)]
    recording = Recording.of_steps(
        "pruned_by_part",
        sequences.steps(*((op, f"v{k}", f"v{k + 1}") for k, op in enumerate(ops))),
        ["v0"],
        ["v4"],
    )
    first, middle, last = (
        Region(
            (member(ops[k]), member(ops[k + 1])),
            (Edge(0, "y", 1, "x", kind=EdgeKind.STREAM),),
        )
        for k in range(3)
    )
    other = next(p for p in ("krackan", "phoenix") if p != attached_part())
    theirs = Entry(first, Scope(device_part=other))
    profile = Profile()
    for entry in (theirs, Entry(middle), Entry(last), Entry(first)):
        profile.add_entry(entry)
    calls = [Timed(recording)]
    kept = pruned(profile, calls, device)
    assert kept.entries() == profile.entries()[:3]
    assert built_alike(kept, profile, calls, device)


def test_pruning_drops_a_repeat_scoped_to_another_part(device):
    """One region scoped to another part twice: pruning drops the repeat, which that part builds nowhere."""
    ops = [op(size=M, tile_size=32) for op in (SiLU, Tanh)]
    recording = Recording.of_steps(
        "pruned_repeat",
        sequences.steps(*((op, f"v{k}", f"v{k + 1}") for k, op in enumerate(ops))),
        ["v0"],
        ["v2"],
    )
    region = Region(
        (member(ops[0]), member(ops[1])), (Edge(0, "y", 1, "x", kind=EdgeKind.STREAM),)
    )
    other = next(p for p in ("krackan", "phoenix") if p != attached_part())
    profile = Profile()
    for _ in range(2):
        profile.add_entry(Entry(region, Scope(device_part=other)))
    calls = [Timed(recording)]
    kept = pruned(profile, calls, device)
    assert kept.entries() == profile.entries()[:1]


@pytest.mark.supported_devices("npu1", "npu2")
def test_a_search_s_profile_holds_no_entry_composing_nowhere(device):
    """The two windows searched: what search keeps prunes to itself, no entry built alike without."""
    recording = toys.independent_regions_recording("search_pruned")
    calls = [Timed(recording)]
    found = search(calls, Profile(), device, budget_s=60.0)
    assert pruned(found, calls, device).entries() == found.entries()


def test_a_schedule_running_a_part_past_a_host_step_is_refused(device):
    """The second GEMV -> SiLU window scheduled first, a host step between the windows: refused and not proposed.

    No step moves past a host step. With the host step after both windows,
    the order keeps it there.
    """
    recording = toys.independent_regions_recording("past_host")
    gemv, silu = (step.op for step in recording.steps[:2])
    window = Entry(Region((member(gemv), member(silu)), (Edge(0, "C", 1, "x"),)))
    start = Profile()
    start.add_entry(window)
    ordered = start.copy()
    ordered.add_schedule(Schedule(version=recording.version, order=((2, 0),)))
    after = dataclasses.replace(recording, host=[HostStep(4, print, (), ())])
    assert [h.at for h in after.ordered(ordered).host] == [4]
    between = dataclasses.replace(recording, host=[HostStep(2, print, (), ())])
    with pytest.raises(ValueError, match="past a host step"):
        between.ordered(ordered)
    edits = list(candidates([Timed(between)], start, device))
    assert not any(isinstance(e, ScheduleVersion) and e.field == "order" for e in edits)


def _flat_halves(recording) -> Entry:
    """Return ``RowsThenHost``'s multiply split in halves of the 512 elements it walks."""
    mul = member(recording.steps[0].op)
    return Entry(
        Region(
            tuple(
                dataclasses.replace(mul, part=("size", lo, lo + 256)) for lo in (0, 256)
            )
        )
    )


def test_fission_takes_its_share_as_its_operator_walks_it(device):
    """A multiply handed ``(2, 256)`` walks 512 elements flat: each half takes 256 of them (512 bytes).

    Whatever rows the graph handed it in; the host step after it runs after
    both halves.
    """
    recording = toys.RowsThenHost().record(a=(2, 256), b=(2, 256))
    profile = Profile()
    profile.add_entry(_flat_halves(recording))
    split = recording.fissioned(profile)
    assert [str(s.slots[0].ref()) for s in split.steps] == ["a[0:512]", "a[512:1024]"]
    assert [h.at for h in split.host] == [2]


@pytest.mark.supported_devices("npu1", "npu2")
def test_fission_of_a_flat_step_handed_rows_is_bit_identical(device):
    """The multiply's halves, the host then copying its output into a state: bit-identical, that state too."""
    recording = toys.RowsThenHost().record(a=(2, 256), b=(2, 256))
    profile = Profile()
    profile.add_entry(_flat_halves(recording))
    result = check(profile, Profile(), [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


def test_a_part_naming_fewer_bytes_than_its_operator_declares_is_refused(device):
    """A half of the multiply named with a quarter of ``a``: parts of one buffer are independent only by their bytes, so the image refuses it."""
    recording = toys.RowsThenHost().record(a=(2, 256), b=(2, 256))
    profile = Profile()
    profile.add_entry(_flat_halves(recording))
    split = recording.fissioned(profile)
    first = split.steps[0]
    narrow = first.slots[0][0:128]
    broken = dataclasses.replace(
        first, slots=[narrow, *first.slots[1:]], inputs=[narrow, *first.inputs[1:]]
    )
    split = dataclasses.replace(split, steps=[broken, *split.steps[1:]])
    with pytest.raises(ValueError, match="256 bytes; it declares 512"):
        Image(split, FullELF()).prepare()


def _fissions(recording, device) -> list[Entry]:
    """Return the entries ``candidates`` proposes from an empty profile whose members name a share."""
    edits = list(candidates([Timed(recording)], Profile(), device))
    return [
        e.entry
        for e in edits
        if isinstance(e, AddEntry)
        and any(isinstance(p, Member) and p.part for p in e.entry.root.parts)
    ]


def _halves(op, dimension: str, extent: int) -> Profile:
    """Return a profile splitting ``op`` in halves of ``dimension``."""
    profile = Profile()
    profile.add_entry(
        Entry(
            Region(
                tuple(
                    dataclasses.replace(
                        member(op), part=(dimension, lo, lo + extent // 2)
                    )
                    for lo in (0, extent // 2)
                )
            )
        )
    )
    return profile


def test_fission_refuses_a_sum_of_finished_parts(device):
    """A GEMV finishing its output with a SiLU: a sum of its halves of ``K``, each finished, is not it finished. Its rows still split."""
    gemv = GEMV(
        M=M,
        K=M,
        tile_size_input=4,
        tile_size_output=32,
        finish=(FinishStep.of(SiLU(size=M, tile_size=32), 0),),
    )
    recording = Recording.of_steps(
        "finished", sequences.steps((gemv, "A", "B", "C")), ["A", "B"], ["C"]
    )
    with pytest.raises(ValueError, match="each finished"):
        recording.fissioned(_halves(gemv, "K", M))
    assert [
        [p.part[0] for p in e.root.parts] for e in _fissions(recording, device)
    ] == [["M", "M"]]


def test_fission_refuses_an_output_no_part_takes_a_share_of(device):
    """A scan's ``y`` leads with its rows, its ``final`` state does not: each half would write all of ``final``, so its rows neither split nor are proposed."""
    recording = toys.multi_output_recording("scan_rows", rows=2)
    scan = recording.steps[0].op
    with pytest.raises(ValueError, match="takes no share of rows"):
        recording.fissioned(_halves(scan, "rows", 2))
    assert not any(
        p.cls is type(scan) for e in _fissions(recording, device) for p in e.root.parts
    )


def test_fission_refuses_a_coded_operand(device):
    """A ``Decode``'s coded ``A`` holds its rows as bytes, not its elements: its rows neither split nor are proposed."""
    decode, gemv = toys_settings.coded_consumer(M, M, rows=2)
    recording = toys_settings.coded_consumer_recording("coded_rows", decode, gemv)
    with pytest.raises(NotImplementedError, match="coded rows are bytes"):
        recording.fissioned(_halves(decode, "M", M))
    assert not any(
        p.cls is type(decode)
        for e in _fissions(recording, device)
        for p in e.root.parts
    )


def test_fission_refuses_a_gather(device):
    """A gather is all DMA, its ``feeds`` already spreading it over shim pairs: split in halves of its rows it gains nothing, so neither split nor proposed."""
    table = np.arange(64 * 256).astype(bfloat16).reshape(64, 256)
    recording = toys.Lookup(table).record(ids=((16,), np.int32))
    (gather,) = [step.op for step in recording.steps if step.gather is not None]
    with pytest.raises(ValueError, match="gains nothing"):
        recording.fissioned(_halves(gather, "rows", 16))
    assert not any(
        p.cls is type(gather)
        for e in _fissions(recording, device)
        for p in e.root.parts
    )


def test_fission_refuses_rows_that_read_each_other(device):
    """A causal depthwise convolution's row reads the four before it: neither split nor proposed.

    Its halves apart compute other rows than together, as its reference says.
    """
    conv = DepthwiseConv1d(rows=64, channels=64, num_aie_columns=1)
    recording = Recording.of_steps(
        "causal_rows",
        sequences.steps((conv, "x", "weight", "y")),
        ["x", "weight"],
        ["y"],
    )
    with pytest.raises(ValueError, match="a row reads another"):
        recording.fissioned(_halves(conv, "rows", 64))
    assert not _fissions(recording, device)


def test_fission_refuses_a_dimension_sizing_no_buffer(device):
    """Attention's ``seq_len`` sizes none of its buffers: neither split nor proposed.

    Its queries are padded to its blocks, so its derived ``seq_pad`` sizes
    them: no part along ``seq_len`` takes a share of its work.
    """
    mha = MHA(num_heads=2, num_KV_heads=2, seq_len=256, kv_len=256, num_pipelines=1)
    recording = Recording.of_steps(
        "attention_rows",
        sequences.steps((mha, "Q", "K", "V", "O")),
        ["Q", "K", "V"],
        ["O"],
    )
    with pytest.raises(ValueError, match="sizes none of its buffers"):
        recording.fissioned(_halves(mha, "seq_len", 256))
    assert not _fissions(recording, device)


def test_fission_refuses_rows_whose_shared_input_is_read_by_position(device):
    """A rope's angle row serves ``rows / angle_rows`` consecutive rows: its halves of the rows, each with every angle row, read other angles.

    Neither split nor proposed, though its angles take no share of the rows.
    """
    rope = RoPE(rows=32, cols=128, num_aie_columns=1, angle_rows=8)
    recording = Recording.of_steps(
        "rope_rows", sequences.steps((rope, "x", "angles", "y")), ["x", "angles"], ["y"]
    )
    with pytest.raises(ValueError, match="a row reads another"):
        recording.fissioned(_halves(rope, "rows", 32))
    assert not any(
        p.cls is RoPE for e in _fissions(recording, device) for p in e.root.parts
    )


def test_the_rows_check_refuses_where_its_reference_refuses_the_split(device):
    """A decode's coded rows reshape to no share of its rows: the check refuses the split rather than raising."""
    decode, _ = toys_settings.coded_consumer(M, M, rows=2)
    why = rows_apart(decode.resolved(device), "M", [(0, M // 2), (M // 2, M)])
    assert why is not None and "its reference refuses" in why


@pytest.mark.parametrize(
    "device", [pytest.param("npu1", id="device_npu1")], indirect=True
)
def test_a_half_that_does_not_resolve_on_the_device_is_neither_proposed_nor_fitted(
    device,
):
    """On npu1 a GEMM's halves of K, their partial sums float32, take more core memory than a core holds.

    Not proposed, and fit refuses one named rather than raising.
    """
    recording = toys_schedule.PreNormMLP(512, 1024, device.cols).record(
        x=(256, 512), up=(512, 1024), down=(1024, 512)
    )
    gemm = next(step.op for step in recording.steps if isinstance(step.op, GEMM))
    assert not any(
        p.cls is GEMM and p.part[0] == "K"
        for e in _fissions(recording, device)
        for p in e.root.parts
    )
    verdict = fit(_halves(gemm, "K", gemm.K), [Timed(recording)], device)
    assert not verdict.ok and verdict.stage == "counts"
    assert "of its region over steps" in (verdict.why or "")
    assert "a core holds" in (verdict.why or "")


def test_a_half_its_operator_refuses_is_a_refusal_naming_its_steps(device):
    """A hand-written split whose halves take a GEMV's pinned 64-row tile at 32 rows: each half's GEMV refuses it.

    Fit refuses the region over them, naming its steps.
    """
    gemv = GEMV(
        M=M,
        K=M,
        tile_size_input=4,
        tile_size_output=M,
        num_aie_columns=1,
        num_channels=1,
    )
    recording = Recording.of_steps(
        "pinned_tile", sequences.steps((gemv, "A", "B", "C")), ["A", "B"], ["C"]
    )
    verdict = fit(_halves(gemv, "M", M), [Timed(recording)], device)
    assert not verdict.ok and verdict.stage == "counts"
    assert "over steps [0, 1]" in (verdict.why or "")
    assert "exceeds M/lanes" in (verdict.why or "")


def test_a_region_whose_first_match_another_takes_is_fitted_where_it_runs(device):
    """A GEMV -> SiLU entry whose first match's SiLU an entry before it takes: fitted at its second match, where the composer builds it.

    The first GEMV spreads over four lanes, so the entry's whole-M tile
    resolves only at the second.
    """
    wide, narrow = (
        GEMV(
            M=M,
            K=M,
            tile_size_input=4,
            tile_size_output=16,
            num_aie_columns=lanes,
            num_channels=lanes,
        )
        for lanes in (2, 1)
    )
    first, second = (SiLU(size=M, tile_size=M) for _ in range(2))
    relu = ReLU(size=M, tile_size=M)
    recording = Recording.of_steps(
        "first_match_taken",
        sequences.steps(
            (wide, "A0", "B0", "mid0"),
            (first, "mid0", "act0"),
            (relu, "act0", "out0"),
            (narrow, "A1", "B1", "mid1"),
            (second, "mid1", "out1"),
        ),
        ["A0", "B0", "A1", "B1"],
        ["out0", "out1"],
    )
    window = Entry(
        Region(
            (
                dataclasses.replace(member(narrow), tunables={"tile_size_output": M}),
                member(second),
            ),
            (Edge(0, "C", 1, "x"),),
        )
    )
    assert recording.occurrences(window) == ((0, 1), (3, 4))
    profile = Profile()
    profile.add_entry(
        Entry(Region((member(first), member(relu)), (Edge(0, "y", 1, "x"),)))
    )
    profile.add_entry(window)
    verdict = fit(profile, [Timed(recording)], device)
    assert verdict.ok, verdict.why


def test_an_entry_scoped_to_its_second_run_is_proposed_deeper_from_that_run(device):
    """A GEMV -> SiLU entry scoped to its second run, whose whole-M tile resolves there and not at the first: ``candidates`` analyses the run it names.

    The first GEMV spreads over four lanes, the second over one.
    """
    wide, narrow = (
        GEMV(
            M=M,
            K=M,
            tile_size_input=4,
            tile_size_output=16,
            num_aie_columns=lanes,
            num_channels=lanes,
        )
        for lanes in (2, 1)
    )
    first, second = (SiLU(size=M, tile_size=M) for _ in range(2))
    recording = Recording.of_steps(
        "second_run",
        sequences.steps(
            (wide, "A0", "B0", "mid0"),
            (first, "mid0", "out0"),
            (narrow, "A1", "B1", "mid1"),
            (second, "mid1", "out1"),
        ),
        ["A0", "B0", "A1", "B1"],
        ["out0", "out1"],
    )
    entry = Entry(
        Region(
            (
                dataclasses.replace(member(narrow), tunables={"tile_size_output": M}),
                member(second),
            ),
            (Edge(0, "C", 1, "x"),),
        ),
        Scope(occurrences=(1,)),
    )
    assert recording.occurrences(entry) == ((2, 3),)
    start = Profile()
    start.add_entry(entry)
    assert any(
        isinstance(edit, DepthEdge) and edit.entry == entry
        for edit in candidates([Timed(recording)], start, device)
    )


def _two_layers_interleaved(lanes: int) -> tuple[Recording, Entry]:
    """Return ``a -> d`` beside ``b -> c`` twice, recorded ``a, b, c, d`` then ``a, b, d, c``, and the entry nesting the two pairs, ``a`` at a whole-size tile.

    The second layer's ``a`` spreads over ``lanes`` columns.
    """
    layers = [
        (
            ReLU(size=M, tile_size=32, num_aie_columns=columns, num_channels=1),
            Tanh(size=M, tile_size=32),
            SiLU(size=M, tile_size=32),
            Sigmoid(size=M, tile_size=M),
        )
        for columns in (1, lanes)
    ]
    rows = []
    for k, (a, b, c, d) in enumerate(layers):
        pair = [(c, f"o_b{k}", f"o_c{k}"), (d, f"o_a{k}", f"o_d{k}")]
        rows += [(a, f"x{k}", f"o_a{k}"), (b, f"y{k}", f"o_b{k}")]
        rows += pair if k == 0 else pair[::-1]
    recording = Recording.of_steps(
        f"two_layers_{lanes}",
        sequences.steps(*rows),
        ["x0", "y0", "x1", "y1"],
        ["o_c0", "o_d0", "o_c1", "o_d1"],
    )
    a, b, c, d = layers[0]
    entry = Entry(
        Region(
            (
                Region(
                    (
                        dataclasses.replace(member(a), tunables={"tile_size": M}),
                        member(d),
                    ),
                    (Edge(0, "y", 1, "x"),),
                ),
                Region((member(b), member(c)), (Edge(0, "y", 1, "x"),)),
            )
        )
    )
    return recording, entry


@pytest.mark.parametrize("lanes", [1, 2])
def test_each_order_an_entry_s_matches_take_is_fitted_and_analysed(lanes, device):
    """One nested entry over two layers, recorded ``a, b, c, d`` and ``a, b, d, c``: each order is fitted, and depths are proposed from both.

    On two lanes the second layer's ``a`` takes no whole-size tile: fit
    refuses it, and no depth is proposed from the first layer alone.
    """
    recording, entry = _two_layers_interleaved(lanes)
    assert {(0, 3, 1, 2), (4, 6, 5, 7)} <= set(recording.occurrences(entry))
    profile = Profile()
    profile.add_entry(entry)
    verdict = fit(profile, [Timed(recording)], device)
    proposed = list(candidates([Timed(recording)], profile, device))
    deeper = [e for e in proposed if isinstance(e, DepthEdge) and e.entry == entry]
    if lanes == 1:
        assert verdict.ok, verdict.why
        assert {e.index for e in deeper} == {0, 1}
    else:
        assert not verdict.ok
        assert "do not divide into whole" in (verdict.why or "")
        assert not deeper


@pytest.mark.parametrize(
    "device", [pytest.param("npu2", id="device_npu2")], indirect=True
)
def test_a_side_writing_its_own_sequence_is_unstageable(device):
    """The small decode's RoPE into its one-query MHA on npu2: the MHA's Q has no obj_shape, so no restage is planned.

    MHA writes its own sequence; a refusal, not an error.
    """
    model = small()
    model.profile = Profile()
    decode_shapes, _ = model.shapes()
    recording = model.record(**decode_shapes)
    rope = next(s.op for s in recording.steps if isinstance(s.op, RoPE))
    mha = next(s.op for s in recording.steps if isinstance(s.op, MHA))
    (y,) = [b for b in rope.resolved(device).buffers if b.name == "y"]
    (q,) = [b for b in mha.resolved(device).buffers if b.name == "Q"]
    with set_current_device(device):
        with pytest.raises(Unstageable, match="writes its own sequence"):
            Staging(y, q)


def test_a_bound_no_word_counts_is_unstageable_on_an_own_sequence_side(device):
    """The small prompt's projection GEMM: its A is bounded per call with no word counting its tiles, so no restage into it is planned.

    Its own sequence moves A; a refusal, not an error.
    """
    model = small()
    model.profile = Profile()
    _, prompt_shapes = model.shapes()
    recording = model.record(**prompt_shapes)
    _, writers = recording.users()
    step = next(
        step for step in recording.steps if type(step.op).__name__ == "ProjectionGEMM"
    )
    gemm = step.op.resolved(device)
    (a,) = [b for b in gemm.buffers if b.name == "A"]
    assert a.unworded is not None
    root = dict(zip((b.name for b in step.op.buffers), step.refs()))["A"].root
    (p,) = writers[root]
    made = recording.steps[p]
    producer = made.op.resolved(device)
    (source,) = [
        b
        for b, ref in zip(producer.buffers, made.refs())
        if b.drains and ref.root == root
    ]
    with set_current_device(device):
        with pytest.raises(Unstageable, match="no per-call word counts its tiles"):
            Staging(source, a)


def test_a_region_matching_no_step_raises_out_of_its_derivation(device):
    """A region of another recording's steps matches none of this one's: an error in the analysis, which raises rather than reading as a refusal."""
    recording = toys.independent_regions_recording("matches_none")
    a, b, _, _ = toys.crossed_pairs()
    region = Region((member(a), member(b)), (Edge(0, "y", 1, "x"),))
    with pytest.raises(ValueError, match="matches none of the recording") as raised:
        Derivation(region, recording, device)
    assert not isinstance(raised.value, Unresolvable)
