# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""The depth family: the minimum deadlock-free depth, below it, and past the knee, for every edge role, hand-off shape and rate."""

import itertools
import multiprocessing
import os
import re
import time

import aie.utils as aie_utils
import numpy as np
import pytest
from ml_dtypes import bfloat16
from aie.dialects.aie import get_target_model
from aie.iron.dataflow.objectfifo import ObjectFifoHandle
from aie.utils import set_current_device

import iron
from iron import Scratchpad
from iron.common.declare import Profile
from iron.common.declare.composition import (
    Edge,
    Entry,
    Hold,
    Refinement,
    Region,
    Schedule,
)
from iron.common.design import OperatorDesign
from iron.common.graph.fusion import composed
from iron.common.graph.record import Recording
from iron.common.graph.sdf import (
    Derivation,
    Unbounded,
    _class_least,
    analyze,
    least_depths,
)
from iron.common.image.compose import fused_configuration
from iron.common.image.step import EdgeKind, FusionKind, HandOff
from iron.operators import ElementwiseAdd, ElementwiseMul, RMSNorm, SiLU
from iron.tests.support import sequences, toys_composition, toys_edges
from iron.tests.support import toys_dataflow as toys
from iron.tests.support.tools import DEVICES
from iron.tests.support.toys_edges import member
from iron.tune.autotune import Timed
from iron.tune.fusions import Applied, _composed_module
from iron.tune.search import (
    AddEntry,
    DepthEdge,
    Fit,
    candidates,
    check,
    fit,
    measure,
    search,
)

pytestmark = pytest.mark.usefixtures("device")


def _held_where_it_can_be(device, role, shape, depth, rate):
    """Return the combination toy, its distinguished edge held in L1 where its derived hand-off streams as is, else in a memtile, and the edge's minimum depth.

    A stream edge's lanes meet as they are, so only an equal or broadcast
    hand-off can be held in L1; the analysis, not the toy's name, says which,
    read off the memtile-held toy (the hand-off is the operators' lanes', not
    where the value waits). An L1 hold the analysis does not model, or the
    composer does not build, yet stays in the memtile.
    """
    staged = toys_edges.combination_toy(
        device, shape, role, "memtile", depth, rate, "recorded"
    )
    _, recording, region, index = staged
    analysis = analyze(region, recording, device)
    if analysis.hand_off[region.edges[index]] in (HandOff.EQUAL, HandOff.BROADCAST):
        _, held, joined, at = toys_edges.combination_toy(
            device, shape, role, "l1", depth, rate, "recorded"
        )
        try:
            held_analysis = analyze(joined, held, device)
            profile = Profile()
            profile.add_entry(
                Entry(
                    root=toys_edges.with_resolved_depth(
                        joined, at, held_analysis.min_depth[joined.edges[at]]
                    )
                )
            )
            fit(profile, [Timed(held)], device)
        except NotImplementedError:
            pass  # held in the memtile instead
        else:
            recording, region, index = held, joined, at
            analysis = held_analysis
    return recording, region, index, analysis.min_depth[region.edges[index]]


@pytest.mark.parametrize(
    ("device", "role", "shape", "rate"),
    [
        pytest.param(
            name,
            role,
            shape,
            rate,
            id=f"device_{name}-role_{role}-shape_{shape}-rate_{rate}",
        )
        for name in sorted(DEVICES)
        for role in toys_edges.ROLES
        for shape in toys_edges.SHAPES
        for rate in toys_edges.RATES
    ],
    indirect=["device"],
)
@pytest.mark.supported_devices("npu1", "npu2")
def test_minimum_depth_runs_bit_identical(role, shape, rate, device):
    """Every role, shape and rate, at its distinguished edge's minimum depth: ``check`` holds it bit-identical to the steps run apart."""
    recording, region, index, minimum = _held_where_it_can_be(
        device, role, shape, "min", rate
    )
    region = toys_edges.with_resolved_depth(region, index, minimum)
    profile = Profile()
    profile.add_entry(Entry(root=region))
    result = check(profile, Profile(), [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.parametrize("rate", toys_edges.RATES)
@pytest.mark.parametrize("shape", toys_edges.SHAPES)
@pytest.mark.parametrize("role", toys_edges.ROLES)
def test_depth_below_minimum_is_refused_before_any_build(role, shape, rate, device):
    """Every role, shape and rate, one short of the minimum: ``fit`` refuses it at stage ``"analysis"``, before any build, and at the minimum it does not."""
    recording, region, index, minimum = _held_where_it_can_be(
        device, role, shape, "min_minus_one", rate
    )
    at_minimum = Profile()
    at_minimum.add_entry(
        Entry(root=toys_edges.with_resolved_depth(region, index, minimum))
    )
    try:
        result = fit(at_minimum, [Timed(recording)], device)
        assert result.ok, result.why
    except NotImplementedError:
        pass  # Not built yet, which is no refusal.
    profile = Profile()
    profile.add_entry(
        Entry(root=toys_edges.with_resolved_depth(region, index, minimum - 1))
    )
    result = fit(profile, [Timed(recording)], device)
    assert not result.ok
    assert result.stage == "analysis"
    assert "deadlock" in (result.why or "")


# A device's measured DDR rates (``Ceiling.mixed``), any: they time the host
# streams the analysis runs as actors.
_MEASURED = {2: 4.0, 4: 4.0, 8: 4.0, 16: 3.0}


# The roles whose rates once moved a verdict, run on every change; the
# rest of every combination is the extensive tier's.
_RATES_EVERY_CHANGE = {
    (HandOff.EQUAL, role, held, rate, "recorded")
    for role in ("fan_in", "skip", "diamond")
    for held in ("memtile", "ddr", "later_phase")
    for rate in toys_edges.RATES
} | {
    (HandOff.LAYOUT, "through_memory", "ddr", rate, "smaller")
    for rate in toys_edges.RATES
}


@pytest.mark.parametrize(
    ("shape", "role", "held", "rate", "size"),
    [
        pytest.param(
            *combo,
            id="-".join(a.value if isinstance(a, HandOff) else a for a in combo),
            marks=() if combo in _RATES_EVERY_CHANGE else pytest.mark.extensive,
        )
        for combo in itertools.product(
            toys_edges.SHAPES,
            toys_edges.ROLES,
            toys_edges.HELDS,
            toys_edges.RATES,
            toys_edges.SIZES,
        )
    ],
)
def test_least_depths_do_not_depend_on_measured_ddr_rates(
    shape, role, held, rate, size, device
):
    """Every combination toy: one verdict and least depths, or one wait or refusal, with DDR rates or none.

    Either way each host stream is an actor in its step's phase, its phase
    ending once its transfers do; the rates only time it. A memtile's
    links run from the start, no phase's sequence issuing them, so it takes
    what its producer writes in the producer's phase. Held a phase later, a
    core runs steps of two phases, and each step's own streams keep their
    step's phase.
    """
    _, recording, region, _ = toys_edges.combination_toy(
        device, shape, role, held, "min", rate, size
    )
    verdicts = []
    for rates in (None, _MEASURED):
        try:
            analysis = analyze(region, recording, device, None, rates)
        except (NotImplementedError, ValueError) as e:
            verdicts.append(repr(e))
            continue
        verdicts.append((analysis.why, analysis.min_depth))
    assert verdicts[1] == verdicts[0]


def test_a_ddr_edges_chosen_depth_is_its_readers_own_fill(device):
    """``add -> SiLU`` through host memory, held 3 deep: the SiLU fills its input from host memory into a fifo 3 objects deep."""
    add, silu, mul = toys.add_silu_mul()
    region = toys.add_silu_mul_region(add, silu, mul).held(0, Hold.DDR)
    recording = toys.add_silu_mul_recording("ddr_depth", add, silu, mul)
    profile = Profile()
    profile.add_entry(Entry(root=region.deepened(0, 3)))
    _, (fusion,) = composed(recording, profile)
    assert fusion.filled == ((1, "x", 3),)
    designs = [
        OperatorDesign(recording.steps[s].op.resolved(device)) for s in fusion.steps
    ]
    _, arrays = fused_configuration("ddr_depth", fusion, designs)
    (filled,) = [b for b in arrays[1].op.buffers if b.name == "x"]
    assert [f.depth for f in filled.lane_fifos] == [3]


@pytest.mark.parametrize("role", toys_edges.ROLES)
def test_depth_over_l1_or_memtile_is_refused(role, device):
    """Every role, at an implausibly deep hold: ``fit`` refuses it at stage ``"counts"``, before any build."""
    _, recording, region, index = toys_edges.combination_toy(
        device, toys_edges.SHAPES[0], role, "memtile", "more", "same", "recorded"
    )
    region = toys_edges.with_resolved_depth(region, index, 1 << 20)
    profile = Profile()
    profile.add_entry(Entry(root=region))
    result = fit(profile, [Timed(recording)], device)
    assert not result.ok
    assert result.stage == "counts"


def test_a_least_depth_past_a_core_s_memory_is_refused_before_any_build(device):
    """``add -> SiLU`` on one core, a call's 1024 tiles a core held between them, is refused before any build: past a core's memory.

    One core runs each step's whole call in turn, so its fifo holds all of
    the first's tiles; with no depth chosen, the build takes the analysis's.
    """
    add, silu, mul = toys.add_silu_mul(size=1 << 18, cols=2)
    recording = toys.add_silu_mul_recording("past_memory", add, silu, mul)
    profile = Profile()
    profile.add_entry(
        Entry(root=toys.add_silu_mul_region(add, silu, mul).held(0, Hold.L1))
    )
    result = fit(profile, [Timed(recording)], device)
    assert not result.ok
    assert result.stage == "analysis"
    assert "a core tile holds" in (result.why or "")


@pytest.mark.parametrize("past", [0, 1])
def test_a_least_depth_past_what_a_lock_counts_is_refused_before_any_build(
    past, device
):
    """``add -> SiLU`` on one core, small tiles, fits at as many tiles a call as a lock counts, and one more is refused before any build.

    The depth the analysis needs is then past a lock's range, which the
    target model gives.
    """
    locks = get_target_model(device.resolve()).get_max_lock_value()
    add, silu, mul = toys.add_silu_mul(size=32 * (locks + past), tile=32, cols=1)
    recording = toys.add_silu_mul_recording("past_locks", add, silu, mul)
    profile = Profile()
    profile.add_entry(
        Entry(root=toys.add_silu_mul_region(add, silu, mul).held(0, Hold.L1))
    )
    result = fit(profile, [Timed(recording)], device)
    assert result.ok is not bool(past), result.why
    if past:
        assert result.stage == "analysis"
        assert "a lock counts" in (result.why or "")


# npu1's waits on host 203.
@pytest.mark.supported_devices("npu2")
def test_a_pair_on_one_core_at_what_a_lock_counts_is_bit_identical(device):
    """The same pair at as many tiles as a lock counts, the depth one short of the refusal, runs bit-identical to the steps apart."""
    locks = get_target_model(device.resolve()).get_max_lock_value()
    add, silu, mul = toys.add_silu_mul(size=32 * locks, tile=32, cols=1)
    recording = toys.add_silu_mul_recording("at_locks", add, silu, mul)
    profile = Profile()
    profile.add_entry(
        Entry(root=toys.add_silu_mul_region(add, silu, mul).held(0, Hold.L1))
    )
    result = check(profile, Profile(), [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


def test_skip_diamond_minimum_depth_is_one(device):
    """The residual-add skip/broadcast window, its skip read through an end one deep, runs on npu2: the analysis's minimum is that one.

    Measured: the skip's fifo lowers as ``[2, 2, 1]`` (the add's own two,
    the norm's end and the skip's) and runs bit-identical, as it does at
    two, three and four.
    """
    region, first, norm, second = toys.broadcast_skip(depth=None)
    recording = toys.broadcast_skip_recording("known-answer", first, norm, second)
    analysis = analyze(region, recording, device)
    skip_edge = region.edges[1]
    assert analysis.min_depth[skip_edge] == 1


@pytest.mark.supported_devices("npu1", "npu2")
def test_skip_diamond_minimum_depth_runs_bit_identical(device):
    """The residual-add skip/broadcast window, its skip at its minimum: ``check`` holds it bit-identical to the steps run apart."""
    region, first, norm, second = toys.broadcast_skip(depth=1)
    profile = Profile()
    profile.add_entry(Entry(root=region))
    recording = toys.broadcast_skip_recording("depth-one", first, norm, second)
    result = check(profile, Profile(), [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


_HANG_S = 60

#: Set to run the checks that hang the NPU on purpose: each wedges the device
#: until its child is killed, so no sweep runs one unless asked.
HANG_CHECKS = "IRON_HANG_CHECKS"

# After a deliberate hang the NPU comes back some minutes after the hung
# process exits, and a run meeting it sooner hangs too and holds it longer:
# each fresh known-good run waits this long untouched first.
_RECOVERY_IDLE_S = 600
_RECOVERY_RUNS = 2

# The rate skip in tiles past what its route holds in flight: one fifo
# broadcasts the add's tiles to the memtile and the skip in lockstep, so a
# 64-element tile waiting in stream switch words lets it run one shallower.
_WIDE_SKIP = dict(tile=256, row=1024, size=8192)


def _run_rate_skip(device_name: str, depth: int) -> None:
    """Build the wide ``toys.rate_skip`` at skip depth ``depth`` and run it once on ``device_name``'s NPU: the target a hang-safe child runs."""
    device = DEVICES[device_name]()
    region, recording = toys.rate_skip(depth=depth, **_WIDE_SKIP)
    profile = Profile()
    profile.add_entry(Entry(region))
    rng = np.random.default_rng(0)
    inputs = [rng.standard_normal(h.shape).astype(h.dtype) for h in recording.inputs]
    with set_current_device(device):
        graph = Applied.of(Timed(recording), profile, device).built(device)
        graph(*inputs)
        graph.release()


def _send_attached(conn) -> None:
    """Send the attached NPU's name down ``conn``, "" where none is: the target of the child the hang check asks, so its own process never opens the device."""
    runtime = aie_utils.DefaultNPURuntime
    conn.send("" if runtime is None else runtime.device().resolve().name)
    conn.close()


def _run_known_good(device_name: str) -> None:
    """Add two vectors of small integers on ``device_name``'s NPU and hold the sum to numpy's: the target each recovery run's fresh child runs.

    Raises:
        AssertionError: The device's sum is not numpy's.
    """
    device = DEVICES[device_name]()
    add = ElementwiseAdd(size=2048, num_aie_columns=1, tile_size=256)
    recording = Recording.of_steps(
        "recovered", sequences.steps((add, "a", "b", "y")), ["a", "b"], ["y"]
    )
    rng = np.random.default_rng(0)
    a, b = (rng.integers(-8, 8, 2048).astype(bfloat16) for _ in range(2))
    with set_current_device(device):
        graph = Applied.of(Timed(recording), Profile(), device).built(device)
        try:
            graph(a, b)
            (y,) = recording.returned
            got = np.array(graph.read(y))
        finally:
            graph.release()
    want = (a.astype(np.float32) + b.astype(np.float32)).astype(bfloat16)
    assert np.array_equal(got.view(np.uint16), want.view(np.uint16))


@pytest.mark.supported_devices("npu1", "npu2")
def test_rate_skip_runs_bit_identical_at_its_minimum(device):
    """A skip around a norm that takes four of its producer's tiles a row: the analysis's minimum (four) is safe, the window bit-identical there."""
    region, recording = toys.rate_skip()
    minimum = analyze(region, recording, device).min_depth[region.edges[1]]
    assert minimum == 4
    region, recording = toys.rate_skip(depth=minimum)
    profile = Profile()
    profile.add_entry(Entry(region))
    result = check(profile, Profile(), [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


def test_a_rate_skip_with_no_chosen_depth_is_built_at_its_least(device):
    """The skip with no chosen depth fits and is read at the analysis's least, four, not a call's objects, which the placer refuses."""
    region, recording = toys.rate_skip()
    least = analyze(region, recording, device).min_depth[region.edges[1]]
    profile = Profile()
    profile.add_entry(Entry(region))
    calls = [Timed(recording)]
    fitted = fit(profile, calls, device)
    assert fitted.ok, fitted.why
    (fusion,) = Applied.of(calls[0], profile, device).fused
    assert dict(zip(fusion.edges, fusion.least))[fusion.edges[1]] == least == 4


def test_a_rate_skip_held_staged_whose_lanes_meet_is_built_at_its_least(device):
    """The skip held staged, its lanes meeting, no depth chosen: no memtile restages it, so it fits, its reader's end built at the least, four.

    Both adds take one tile size, so the skip's lanes meet as they are.
    """
    region, recording = toys.rate_skip(skip=EdgeKind.STAGED)
    assert analyze(region, recording, device).min_depth[region.edges[1]] == 4
    profile = Profile()
    profile.add_entry(Entry(region))
    fitted = fit(profile, [Timed(recording)], device)
    assert fitted.ok, fitted.why
    with set_current_device(device):
        _, (fusion,) = composed(recording, profile, device)
        designs = [
            OperatorDesign(recording.steps[s].op.resolved(device)) for s in fusion.steps
        ]
        _, arrays = fused_configuration("staged_skip", fusion, designs, device=device)
    (y,) = [b for b in arrays[0].op.buffers if b.name == "y"]
    (skipped,) = [b for b in arrays[2].op.buffers if b.name == "b"]
    assert skipped.restage is None
    reads = [
        h.depth
        for w in arrays[2].workers
        for h in w.fifos
        if isinstance(h, ObjectFifoHandle)
        and h.handle_type == "cons"
        and h.object_fifo in y.lane_fifos
    ]
    assert reads == [4]


@pytest.mark.parametrize("depth", [1, 2, 3])
def test_a_rate_skip_held_staged_below_its_least_is_refused(depth, device):
    """The same staged skip chosen one to three objects deep, below its least, four: refused as a deadlock."""
    region, recording = toys.rate_skip(depth=depth, skip=EdgeKind.STAGED)
    profile = Profile()
    profile.add_entry(Entry(region))
    fitted = fit(profile, [Timed(recording)], device)
    assert not fitted.ok and fitted.stage == "analysis"
    assert "below its least depth, 4" in (fitted.why or "")


def _entry_tiled_skip() -> tuple[Region, Recording]:
    """Return the rate skip with its adds' tiles left to a tunable entry."""
    first = ElementwiseAdd(size=2048, num_aie_columns=1)
    norm = RMSNorm(rows=8, tile_size=256, num_aie_columns=1)
    second = ElementwiseAdd(size=2048, num_aie_columns=1)
    recording = Recording.of_steps(
        "entry_skip",
        sequences.steps(
            (first, "a", "r", "h"), (norm, "h", "n"), (second, "n", "h", "out")
        ),
        ["a", "r"],
        ["out"],
    )
    region = Region(
        tuple(member(s.op) for s in recording.steps),
        (
            Edge(0, "y", 1, "x", kind=EdgeKind.STAGED),
            Edge(0, "y", 2, "b"),
            Edge(1, "y", 2, "a", kind=EdgeKind.STAGED),
        ),
    )
    return region, recording


def test_a_least_depth_reads_the_steps_as_tunable_entries_set_them(device):
    """The skip's least as the build carries it is the analysis's of the adds at a tunable entry's tile: four, where their untuned tile gives one."""
    region, recording = _entry_tiled_skip()
    profile = Profile()
    profile.add(ElementwiseAdd, size=2048, tile_size=64)
    profile.add_entry(Entry(region))
    (fusion,) = Applied.of(Timed(recording), profile, device).fused
    assert dict(zip(fusion.edges, fusion.least))[fusion.edges[1]] == 4
    assert analyze(region, recording, device).min_depth[region.edges[1]] == 1


def test_fit_the_tuner_s_build_and_compile_carry_one_least_per_edge(device):
    """Fit, the tuner's build (``Applied.of``) and ``Graph.compile`` compose a bounded ``add -> mul`` from one recording: each places its edge at one least."""
    recording = toys.BoundedChain().record(a=(1024,), b=(1024,), c=(1024,))
    profile = Profile()
    profile.add_entry(Entry(toys.bounded_chain_region(recording)))
    result = fit(profile, [Timed(recording, {"n": 512})], device)
    assert result.ok, result.why
    (fitted,) = result.fused
    (applied,) = Applied.of(Timed(recording, {"n": 512}), profile, device).fused
    graph = toys.BoundedChain()
    graph.profile = profile
    with set_current_device(device):
        compiled = graph.compile(a=(1024,), b=(1024,), c=(1024,))
    (built,) = compiled.sequence.fusions
    assert fitted.least == applied.least == built.least != (None,)


class _UnboundedValid(iron.Graph):
    """An add whose per-call valid length is given it whole, no slice bounding it, into a multiply."""

    def body(self, a, b, c, *, n: Scratchpad[np.int32]):
        h = ElementwiseAdd.step(
            a, b, size=1024, tile_size=128, num_aie_columns=1, valid=n
        )
        return ElementwiseMul.step(h, c, size=1024, tile_size=128, num_aie_columns=1)


def test_a_region_reading_a_value_bound_nowhere_is_refused_at_fit(device):
    """One image serves every call, its depths held at every value it is built for: a value bound nowhere is refused at fit."""
    recording = _UnboundedValid().record(a=(1024,), b=(1024,), c=(1024,))
    profile = Profile()
    profile.add_entry(
        Entry(
            Region(
                tuple(member(s.op) for s in recording.steps), (Edge(0, "y", 1, "a"),)
            )
        )
    )
    result = fit(profile, [Timed(recording, values={"n": 512})], device)
    assert not result.ok
    assert result.stage == "analysis"
    assert "no limit of the recording bounds it" in (result.why or "")


def test_a_call_giving_no_value_a_region_reads_is_refused_at_fit_naming_it(device):
    """The add and multiply over a value no limit bounds, timed with no values: fit refuses the region at the analysis, naming the value, rather than raising."""
    recording = _UnboundedValid().record(a=(1024,), b=(1024,), c=(1024,))
    profile = Profile()
    profile.add_entry(
        Entry(
            Region(
                tuple(member(s.op) for s in recording.steps), (Edge(0, "y", 1, "a"),)
            )
        )
    )
    result = fit(profile, [Timed(recording)], device)
    assert not result.ok
    assert result.stage == "analysis"
    assert "does not give n" in (result.why or "")


def test_a_value_bound_nowhere_is_the_analysis_own_error(device):
    """The add and multiply over a value no limit bounds, the call giving none: the analysis raises ``Unbounded``, the one error of its own fit refuses."""
    recording = _UnboundedValid().record(a=(1024,), b=(1024,), c=(1024,))
    region = Region(
        tuple(member(s.op) for s in recording.steps), (Edge(0, "y", 1, "a"),)
    )
    with pytest.raises(Unbounded, match="does not give n"):
        Derivation(region, recording, device)


def test_two_calls_a_command_are_fitted_as_the_call_a_command_compile_builds(device):
    """Two calls a command of the add and multiply over a value bound nowhere: ``Graph.compile`` builds a call a command, so fit refuses that image at the analysis.

    The batched image analyses each call's value under its own name, at the
    call's own value; the image ``Graph.compile`` ships reads it once.
    """
    recording = _UnboundedValid().record(a=(1024,), b=(1024,), c=(1024,))
    profile = Profile()
    profile.add_entry(
        Entry(
            Region(
                tuple(member(s.op) for s in recording.steps), (Edge(0, "y", 1, "a"),)
            )
        )
    )
    profile.add_schedule(Schedule(version=recording.version, calls_per_command=2))
    result = fit(profile, [Timed(recording, values={"n": 512})], device)
    assert not result.ok
    assert result.stage == "analysis"
    assert "as Graph.compile builds it" in (result.why or "")
    assert "no limit of the recording bounds it" in (result.why or "")


def test_a_round_s_batching_edits_share_one_call_a_command_fit(device):
    """Fit keeps the call-a-command fit a batching schedule asks for by its profile, and a search round's later edit reads it there rather than fitting it again."""
    recording = toys.BoundedChain().record(a=(1024,), b=(1024,), c=(1024,))
    profile = Profile()
    profile.add_entry(Entry(toys.bounded_chain_region(recording)))
    profile.add_schedule(Schedule(version=recording.version, calls_per_command=2))
    calls = [Timed(recording, {"n": 512})]
    unbatched: dict[str, Fit] = {}
    assert fit(profile, calls, device, unbatched=unbatched).ok
    (key,) = unbatched
    unbatched[key] = Fit(False, "counts", "kept for the round")
    result = fit(profile, calls, device, unbatched=unbatched)
    assert not result.ok
    assert "kept for the round" in (result.why or "")


class _TwoChains(iron.Graph):
    """Two ``add -> mul`` chains, each over the first of its own per-call value's elements."""

    def body(self, a, b, c, d, *, n: Scratchpad[np.int32], m: Scratchpad[np.int32]):
        h = ElementwiseAdd.step(
            a[:n], b[:n], size=1024, tile_size=128, num_aie_columns=1
        )
        x = ElementwiseMul.step(h, c[:n], size=1024, tile_size=128, num_aie_columns=1)
        g = ElementwiseAdd.step(
            c[:m], d[:m], size=1024, tile_size=128, num_aie_columns=1
        )
        y = ElementwiseMul.step(g, d[:m], size=1024, tile_size=128, num_aie_columns=1)
        return x, y


def test_values_of_dataflows_apart_are_held_apart_and_of_one_on_their_grid(device):
    """Two chains each reading its own value are held at each value's runs alone; sharing a core, on the grid of theirs.

    Each value's words step every 128 elements over ``[0, 1024]``, nine runs
    of one analysis (``Derivation.segments``): apart nine analyses each, on
    one core their grid of 81.
    """
    recording = _TwoChains().record(a=(1024,), b=(1024,), c=(1024,), d=(1024,))
    parts = tuple(member(s.op) for s in recording.steps)
    edges = (Edge(0, "y", 1, "a"), Edge(2, "y", 3, "a"))
    apart = least_depths(Region(parts, edges), recording, device)
    assert apart == dict.fromkeys(edges, 1)
    shared = Region(parts, edges, workers=((1, 2),))
    runs = Derivation(shared, recording, device).segments("n", 0, 1024)
    assert runs == [0, *range(1, 1024, 128)]
    assert least_depths(shared, recording, device) == dict.fromkeys(edges, 1)


class _BoundedStaged(iron.Graph):
    """SiLU over the first ``n`` of its input, into a multiply staged through a memtile, at the lanes and tiles given."""

    def __init__(self, silu: tuple[int, int], mul: tuple[int, int]) -> None:
        self.silu, self.mul = silu, mul

    def body(self, x, up, *, n: Scratchpad[np.int32]):
        tile, columns = self.silu
        y = SiLU.step(x[:n], tile_size=tile, num_aie_columns=columns)
        tile, columns = self.mul
        return ElementwiseMul.step(y, up, tile_size=tile, num_aie_columns=columns)


@pytest.mark.parametrize(
    ("silu", "mul"), [((32, 4), (128, 1)), ((64, 1), (32, 2))], ids=["join", "split"]
)
def test_each_run_of_a_value_is_one_analysis_and_its_least_the_scan_s(
    silu, mul, device
):
    """A staged pair over ``n`` in ``[0, 256]``: at every value of each of its runs the analysis replays one flow, and the least depths are the most a scan of every value finds.

    The runs are read off the words the analysis reads (``Derivation.segments``).
    """
    recording = _BoundedStaged(silu, mul).record(x=(256,), up=(256,))
    region = Region(
        tuple(member(s.op) for s in recording.steps),
        (Edge(0, "y", 1, "a", kind=EdgeKind.STAGED),),
    )
    runs = Derivation(region, recording, device).segments("n", 0, 256)
    assert runs is not None and len(runs) < 257
    scanned: dict[Edge, int] = {}
    for start, end in zip(runs, [*runs[1:], 257]):
        flows = [
            Derivation(region, recording, device, {"n": n}).analysis()
            for n in range(start, end)
        ]
        first = flows[0].flow
        for analysis in flows:
            assert (analysis.flow.channels, analysis.flow.programs) == (
                first.channels,
                first.programs,
            ), (start, end)
            for edge, depth in analysis.min_depth.items():
                scanned[edge] = max(scanned.get(edge, 0), depth)
    assert least_depths(region, recording, device) == scanned


@pytest.mark.parametrize("device", ["npu2"], indirect=True)
def test_a_staged_pair_over_a_wide_value_is_held_at_its_runs(device):
    """SiLU's eight lanes of 2048 into the multiply's four of 4096 over ``n`` in ``[0, 131072]``: each lane moves ``ceil(n / 16384)`` objects, nine runs of one analysis, not a period of 16384 values read three times."""
    recording = _BoundedStaged((2048, 8), (4096, 4)).record(x=(131072,), up=(131072,))
    edge = Edge(0, "y", 1, "a", kind=EdgeKind.STAGED)
    region = Region(tuple(member(s.op) for s in recording.steps), (edge,))
    runs = Derivation(region, recording, device).segments("n", 0, 131072)
    assert runs == [0, *range(1, 131072, 16384)]
    assert least_depths(region, recording, device) == {edge: 1}


@pytest.mark.parametrize(
    ("middle", "last", "depths", "held"),
    [
        (4, 8, (1, 2, 5, 9), 9),
        (4, 8, (0, 1, 16, 64), 64),
        (4, 8, (4, 11, 20, 4), 20),
        (1, 2, (1, 2, 2, 1), 2),
        (4, 8, (1, 1, 1, 2), None),
        (3, 8, (4, 11, 19, 4), None),
    ],
    ids=[
        "linear",
        "convex",
        "peak-sampled",
        "peak-at-the-second",
        "step",
        "peak-between",
    ],
)
def test_a_class_s_least_is_its_samples_most_or_read_whole(middle, last, depths, held):
    """A class's least read at its first two, middle and last values: where a quadratic through them peaks at most at one, the most of them, the second's too; otherwise every value is read.

    Hand-built reads: no operator pair's least varies along a class of its
    balance points.
    """
    edge = Edge(0, "y", 1, "a")
    samples = [{edge: d} for d in depths]
    expected = None if held is None else {edge: held}
    assert _class_least(middle, last, samples) == expected


def test_a_chosen_depth_names_its_own_edge_in_what_fit_places(device):
    """Fit places the rate skip with its staged edge chosen two deep and the skip at its least, four, though both read one output."""
    _, recording = toys.rate_skip()
    designs = {
        str(i): OperatorDesign(step.op.resolved(device))
        for i, step in enumerate(recording.steps)
    }
    with set_current_device(device):
        module = _composed_module(
            designs,
            FusionKind.STAGED,
            edges=[
                Edge(0, "y", 1, "x", kind=EdgeKind.STAGED, depth=2),
                Edge(0, "y", 2, "b"),
                Edge(1, "y", 2, "a", kind=EdgeKind.STAGED),
            ],
            least={(0, "y", 2, "b"): 4},
        )
    # The memtile's end, chosen, then the skip's, at its least.
    assert re.search(
        r"\{%logical_mem\w*, %logical_core\w*\}, \[\d+ : i32, 2 : i32, 4 : i32\]",
        str(module),
    )


@pytest.mark.supported_devices("npu1", "npu2")
def test_a_rate_skip_with_no_chosen_depth_runs_bit_identical(device):
    """The skip read at its least where none is chosen runs, bit-identical; at two it hangs."""
    region, recording = toys.rate_skip()
    profile = Profile()
    profile.add_entry(Entry(region))
    result = check(profile, Profile(), [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.extensive
@pytest.mark.parametrize(
    "device",
    [
        pytest.param(
            name,
            id=f"device_{name}",
            # npu1's has not run on its device yet.
            marks=(
                ()
                if name == "npu2"
                else pytest.mark.xfail(
                    strict=True,
                    raises=AssertionError,
                    reason="the analysis counts a reading end alone, not its "
                    "producer's own buffers: on npu2 this skip runs read three deep "
                    "and hangs at two, one below the analysis's minimum of four",
                )
            ),
        )
        for name in sorted(DEVICES)
    ],
    indirect=True,
)
@pytest.mark.skipif(
    not os.environ.get(HANG_CHECKS),
    reason=f"hangs the NPU on purpose, then waits up to "
    f"{_RECOVERY_RUNS * (_RECOVERY_IDLE_S + _HANG_S) // 60} min for it to recover; "
    f"opt in with {HANG_CHECKS}=1, run alone under the device lock",
)
def test_rate_skip_deadlocks_one_below_its_minimum_opt_in_device_check(device):
    """One below the analysis's minimum really deadlocks on the device, confirming the analysis is tight and not merely safe.

    In tiles wider than its route holds in flight (``_WIDE_SKIP``). Run in a
    spawned child killed past ``_HANG_S``: the deliberate exception to "a
    hang always fails a test". The device is then left untouched and a
    known-good add run in a fresh child until it is back, so no later test
    meets it wedged. This process never opens the device (no
    ``supported_devices``): a child says which NPU is attached.
    """
    spawn = multiprocessing.get_context("spawn")
    name = device.resolve().name
    ours, theirs = spawn.Pipe(duplex=False)
    asked = spawn.Process(target=_send_attached, args=(theirs,))
    asked.start()
    asked.join(_HANG_S)
    if asked.is_alive():
        asked.kill()
        asked.join()
    attached = ours.recv() if ours.poll() else ""
    if attached != name:
        pytest.skip(
            f"Not supported on {attached or 'a host with no NPU'}: needs {name}"
        )
    region, recording = toys.rate_skip(**_WIDE_SKIP)
    minimum = analyze(region, recording, device).min_depth[region.edges[1]]
    child = spawn.Process(target=_run_rate_skip, args=(name, minimum - 1))
    child.start()
    child.join(_HANG_S)
    hung = child.is_alive()
    if hung:
        child.kill()
        child.join()
        for _ in range(_RECOVERY_RUNS):
            time.sleep(_RECOVERY_IDLE_S)
            probe = spawn.Process(target=_run_known_good, args=(name,))
            probe.start()
            probe.join(_HANG_S)
            if probe.is_alive():
                probe.kill()
                probe.join()
            elif probe.exitcode == 0:
                break
        else:
            pytest.fail(
                f"the NPU did not come back after the deliberate hang: "
                f"{_RECOVERY_RUNS} fresh runs of a known-good add, each after "
                f"{_RECOVERY_IDLE_S} s untouched, failed or hung; any later run on "
                f"it is no result until a canary passes"
            )
    assert hung, f"skip depth {minimum - 1} ran; the analysis's minimum is {minimum}"


@pytest.mark.extensive
@pytest.mark.supported_devices("npu1", "npu2")
def test_tuner_keeps_a_depth_at_or_past_the_minimum(device):
    """``search``, run on the chain toy alone, keeps a depth at or past the analysis's minimum and passes ``check`` against the start, exact."""
    add, silu, mul = toys.add_silu_mul()
    region = toys.add_silu_mul_region(add, silu, mul, depth=1)
    profile = Profile()
    profile.add_entry(Entry(root=region))
    recording = toys.add_silu_mul_recording("searched-depth", add, silu, mul)
    calls = [Timed(recording)]
    tuned = search(calls, profile, device)
    verdict = check(tuned, profile, calls, device, Refinement.EXACT)
    assert verdict.ok, verdict.why
    tuned_entry = tuned.entries()[0]
    tuned_edge = tuned_entry.root.edges[0]
    analysis = analyze(tuned_entry.root, recording, device)
    assert tuned_edge.depth is not None
    assert tuned_edge.depth >= analysis.min_depth[tuned_edge]


def test_a_kept_fold_s_depths_are_proposed_on_the_device_given(device):
    """A kept fold, no device bound: ``candidates`` prices its knee and widths on the device it is given, so its depths are proposed.

    The fold is a GEMV and the add finished in its cores.
    """
    recording = toys_composition.gemv_add_recording("kept_fold")
    calls = [Timed(recording)]
    fold = next(
        edit.entry
        for edit in candidates(calls, Profile(), device)
        if isinstance(edit, AddEntry)
        and isinstance(edit.entry.root, Region)
        and edit.entry.root.workers
    )
    profile = Profile()
    profile.add_entry(fold)
    with set_current_device(None):
        edits = list(candidates(calls, profile, device))
    assert any(isinstance(edit, DepthEdge) for edit in edits)


# npu1's waits on host 203.
@pytest.mark.supported_devices("npu2")
def test_each_depth_up_to_the_knee_is_measured_against_the_next(device):
    """The chain toy at every depth from the analysis's minimum to its knee, each measured against the next by ``measure``'s paired runs, and one past it.

    The measured knee (the depth past which a further measured pair gains
    nothing more) is the one ``analyze`` itself reports as ``knee_depth``.
    One depth names every edge, so its bounds are the deepest edge's. Large
    enough that the cores' work, not the call's dispatch, sets its time.
    """
    add, silu, mul = toys.add_silu_mul(size=1 << 18, cols=2)
    recording = toys.add_silu_mul_recording("measured-depth", add, silu, mul)
    calls = [Timed(recording)]
    base_region = toys.add_silu_mul_region(add, silu, mul)
    analysis = analyze(base_region, recording, device)
    minimum = max(analysis.min_depth.values())
    knee = max(analysis.knee_depth.values())
    for depth in range(minimum, knee):
        shallower = Profile()
        shallower.add_entry(
            Entry(root=toys.add_silu_mul_region(add, silu, mul, depth=depth))
        )
        deeper = Profile()
        deeper.add_entry(
            Entry(root=toys.add_silu_mul_region(add, silu, mul, depth=depth + 1))
        )
        measured = measure(deeper, shallower, calls, device)
        assert measured.ratio <= 1.0
    at_knee = toys.add_silu_mul_region(add, silu, mul, depth=knee)
    assert list(analyze(at_knee, recording, device).knee_depth.values()) == list(
        analysis.knee_depth.values()
    )
    knee_profile = Profile()
    knee_profile.add_entry(Entry(root=at_knee))
    past = Profile()
    past.add_entry(Entry(root=toys.add_silu_mul_region(add, silu, mul, depth=knee + 1)))
    assert not measure(past, knee_profile, calls, device).gains
