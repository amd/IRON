# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Across calls: several calls per command, overlap between them, and state carried from one to the next."""

from __future__ import annotations

import math

import aie.utils as aie_utils
import numpy as np
import pytest
from ml_dtypes import bfloat16

import iron
from iron.common.declare.composition import (
    Configuration,
    Edge,
    Entry,
    Refinement,
    Region,
    Schedule,
)
from iron.common.declare.profile import Profile
from iron.common.graph.packing import merges
from iron.common.graph.record import Recording
from iron.common.image.compose import Packing
from iron.common.image.step import BufferRef, EdgeKind, FusionKind, SequenceStep
from iron.operators import GEMV, ElementwiseAdd, ElementwiseMul, ReLU
from iron.tests.support import hang, sequences, toys_schedule
from iron.tests.support.tools import DEVICES
from iron.tests.support.toys_edges import kv_write_then_read, member
from iron.tests.support.toys_settings import shared_kv_state
from iron.tests.support.tuning import scheduled_by_candidates, unbuilt
from iron.tune.autotune import Timed
from iron.tune.cli import WATCHDOG_HEADROOM, watchdog_s
from iron.tune.measure import Cache, Timing
from iron.tune.measure import measure as time_steps
from iron.tune.search import check, fit, measure, search

_DECODE_STEPS = 16


def _decode_recording():
    gemv, add = toys_schedule.decode_step()
    return toys_schedule.decode_step_recording("across_calls_decode", gemv, add)


def _kv_recording():
    write, read = toys_schedule.kv_write_read(width=64)
    return toys_schedule.kv_write_read_recording("across_calls_kv", write, read)


def test_calls_per_command_round_trips_and_is_proposed(tmp_path, device):
    """``Schedule.calls_per_command`` (1, 2, 4) round-trips through a profile and is a candidate."""
    recording = _decode_recording()
    for calls_per_command in (1, 2, 4):
        schedule = Schedule(
            version=recording.version, calls_per_command=calls_per_command
        )
        profile = Profile()
        profile.add_schedule(schedule)
        profile.save(tmp_path / f"calls_per_command_{calls_per_command}.json")
        loaded = Profile.load(tmp_path / f"calls_per_command_{calls_per_command}.json")
        assert loaded.schedules() == [schedule]
        assert scheduled_by_candidates(
            schedule, [Timed(recording)], device
        ).schedules() == [schedule]


def test_calls_overlapped_round_trips_and_is_proposed(tmp_path, device):
    """``Schedule.calls_overlapped`` (calls in flight inside one command) round-trips and is a candidate."""
    recording = _decode_recording()
    schedule = Schedule(
        version=recording.version, calls_per_command=2, calls_overlapped=1
    )
    profile = Profile()
    profile.add_schedule(schedule)
    profile.save(tmp_path / "calls_overlapped.json")
    loaded = Profile.load(tmp_path / "calls_overlapped.json")
    assert loaded.schedules() == [schedule]
    assert scheduled_by_candidates(
        schedule, [Timed(recording)], device
    ).schedules() == [schedule]


def test_interleave_with_decode_and_prefill_round_trips_and_is_proposed(
    tmp_path, device
):
    """``Schedule.interleave_with`` (decode interleaved with prefill) round-trips and is a candidate.

    One graph's two versions: its prefill-sized call writes the state its
    decode-sized call reads.
    """
    graph = shared_kv_state()
    prefill = graph.record(x=(256,))
    decode = graph.record(x=(512,))
    assert decode.version != prefill.version
    schedule = Schedule(version=decode.version, interleave_with=(prefill.version,))
    profile = Profile()
    profile.add_schedule(schedule)
    profile.save(tmp_path / "interleave.json")
    loaded = Profile.load(tmp_path / "interleave.json")
    assert loaded.schedules() == [schedule]
    assert scheduled_by_candidates(
        schedule, [Timed(decode), Timed(prefill)], device
    ).schedules() == [schedule]


def test_derived_size_merging_two_calls_round_trips_and_is_proposed(tmp_path, device):
    """``Schedule.size`` naming a derived version (two prefill chunks as one) round-trips and is a candidate."""
    recording = _decode_recording()
    schedule = Schedule(version=recording.version, size="merged_2x")
    profile = Profile()
    profile.add_schedule(schedule)
    profile.save(tmp_path / "derived_size.json")
    loaded = Profile.load(tmp_path / "derived_size.json")
    assert loaded.schedules() == [schedule]
    assert scheduled_by_candidates(
        schedule, [Timed(recording)], device
    ).schedules() == [schedule]


@pytest.mark.supported_devices("npu1", "npu2")
def test_several_calls_per_command_are_bit_identical_to_one_per_command(device):
    """Two and four calls per command are bit-identical to the same calls run one per command, one command at a time."""
    recording = _decode_recording()
    base = Profile()
    base.add_schedule(Schedule(version=recording.version, calls_per_command=1))
    for calls_per_command in (2, 4):
        profile = Profile()
        profile.add_schedule(
            Schedule(version=recording.version, calls_per_command=calls_per_command)
        )
        result = check(profile, base, [Timed(recording)], device, Refinement.EXACT)
        assert result.ok, result.why


@pytest.mark.supported_devices("npu1", "npu2")
def test_four_calls_a_command_are_held_no_worse_as_their_calls_one_at_a_time(device):
    """Held to ``NO_WORSE``, four calls a command are each no worse than one a command, and their batches bit-identical to them."""
    recording = _decode_recording()
    profile = Profile()
    profile.add_schedule(Schedule(version=recording.version, calls_per_command=4))
    result = check(profile, Profile(), [Timed(recording)], device, Refinement.NO_WORSE)
    assert result.ok, result.why


@pytest.mark.supported_devices("npu2")
def test_calls_merged_into_one_are_bit_identical_to_one_a_command(device):
    """Two and four calls of an elementwise step merged into one call at that many times the size are bit-identical to them one a command."""
    add, mul = toys_schedule.residual_step()
    recording = toys_schedule.residual_step_recording("across_calls_merged", add, mul)
    for calls in (2, 4):
        profile = Profile()
        profile.add_schedule(
            Schedule(version=recording.version, size=f"merged_{calls}x")
        )
        assert fit(profile, [Timed(recording)], device).ok
        result = check(profile, Profile(), [Timed(recording)], device, Refinement.EXACT)
        assert result.ok, result.why


def test_a_merge_under_a_region_over_its_steps_waits(device):
    """Calls merged into one under a region over their steps wait in fit: the region names the steps' shape, which the merge changes."""
    add, mul = toys_schedule.residual_step()
    recording = toys_schedule.residual_step_recording("merged_under_region", add, mul)
    profile = Profile()
    profile.add_entry(
        Entry(
            root=Region(
                parts=(member(add), member(mul)),
                edges=(Edge(0, "y", 1, "a", kind=EdgeKind.STREAM),),
            )
        )
    )
    profile.add_schedule(Schedule(version=recording.version, size="merged_2x"))
    with pytest.raises(NotImplementedError, match="merge changes"):
        fit(profile, [Timed(recording)], device)


class _SharedVector(iron.Graph):
    """A GEMV over each call's matrix and one vector every call reads (a weight)."""

    def __init__(self, vector):
        self.vector = iron.weight(vector)

    def body(self, a):
        return GEMV.step(a, self.vector, tile_size_input=4, tile_size_output=32)


def test_calls_reading_one_gemv_vector_are_not_merged_yet(device):
    """Calls of a GEMV whose vector is a weight wait to merge: only a matrix every call reads stays one."""
    recording = _SharedVector(np.ones(256, dtype=bfloat16)).record(a=(256, 256))
    with pytest.raises(NotImplementedError, match="each reading the one B"):
        recording.merged(2)


@pytest.mark.supported_devices("npu1", "npu2")
def test_a_merge_into_a_larger_shape_is_no_worse_where_it_reorders_a_reduction(device):
    """Two decode steps merged into one larger GEMV call (GEMV becoming GEMM-shaped) is no-worse against the reference.

    The reduction order changes, so this is held to ``NO_WORSE``, not bit identity.
    """
    recording = _decode_recording()
    base = Profile()
    base.add_schedule(Schedule(version=recording.version, calls_per_command=1))
    profile = Profile()
    profile.add_schedule(Schedule(version=recording.version, size="merged_2x"))
    result = check(profile, base, [Timed(recording)], device, Refinement.NO_WORSE)
    assert result.ok, result.why


@pytest.mark.supported_devices("npu1", "npu2")
def test_calls_one_at_a_time_are_bit_identical_to_a_base_batching_them(device):
    """Calls one at a time held exact to a base batching two a command: the base's batches are checked against them apart."""
    recording = _decode_recording()
    base = Profile()
    base.add_schedule(Schedule(version=recording.version, calls_per_command=2))
    result = check(Profile(), base, [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.supported_devices("npu1", "npu2")
def test_residency_across_calls_is_bit_identical_to_reloading(device):
    """State (KV tail) kept resident across calls is bit-identical to reloading it each call."""
    recording = _kv_recording()
    base = Profile()
    base.add_schedule(Schedule(version=recording.version))
    profile = Profile()
    profile.add_schedule(Schedule(version=recording.version, calls_per_command=2))
    result = check(profile, base, [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.supported_devices("npu1", "npu2")
def test_per_call_parameters_updated_inside_one_command_are_bit_identical(device):
    """Per-call parameters (position, valid length) updated between calls inside one command, no new dispatch, are bit-identical to a dispatch each."""
    recording = _kv_recording()
    base = Profile()
    base.add_schedule(Schedule(version=recording.version, calls_per_command=1))
    profile = Profile()
    profile.add_schedule(Schedule(version=recording.version, calls_per_command=3))
    result = check(profile, base, [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.parametrize("packaging", [None, "xclbin"])
@pytest.mark.parametrize("calls_per_command", [2, 3])
@pytest.mark.supported_devices("npu1", "npu2")
def test_per_call_values_of_calls_in_one_command_are_each_their_own(
    calls_per_command, packaging, device
):
    """A cache write then a read bounded per call, several calls a command, bit-identical to a command each.

    Each call reads its own count (the call's and its bound halved, in
    turn), from a cache state the calls before wrote on the device. An
    xclbin per step binds the written row, which starts inside a coherence
    line, as a region of the cache.
    """
    recording, _ = kv_write_then_read(3)
    call = Timed(recording, values={"n": 4})
    base = Profile()
    profile = Profile()
    profile.add_schedule(
        Schedule(
            version=recording.version,
            calls_per_command=calls_per_command,
            packaging=packaging,
        )
    )
    assert fit(profile, [call], device).ok
    result = check(profile, base, [call], device, Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.supported_devices("npu1", "npu2")
@pytest.mark.parametrize(
    ("device", "packaging"),
    [
        # npu1's xclbin per step is checked on its NPU (host 203).
        pytest.param("npu1", "xclbin", id="device_npu1-xclbin", marks=unbuilt),
        pytest.param("npu2", "full_elf", id="device_npu2-full_elf"),
        pytest.param("npu2", "xclbin", id="device_npu2-xclbin"),
    ],
    indirect=["device"],
)
def test_commands_in_flight_are_bit_identical_to_one_at_a_time(packaging, device):
    """1, 2 and 3 commands in flight are bit-identical to one finishing before the next is submitted, in a full ELF and as an xclbin per step."""
    recording = _decode_recording()
    base = Profile()
    base.add_schedule(
        Schedule(version=recording.version, commands_in_flight=1, packaging=packaging)
    )
    for commands_in_flight in (2, 3):
        profile = Profile()
        profile.add_schedule(
            Schedule(
                version=recording.version,
                commands_in_flight=commands_in_flight,
                packaging=packaging,
            )
        )
        result = check(profile, base, [Timed(recording)], device, Refinement.EXACT)
        assert result.ok, result.why


class _SliceOfInput(iron.Graph):
    """ReLU of the first half of ``x``: ``x`` is pinned, read in part, and staged each call."""

    def body(self, x):
        return ReLU.step(x[:2048])


class _SliceOfParent(iron.Graph):
    """ReLU of the first half of a ReLU: the inner one's output is pinned, read in part."""

    def body(self, x):
        return ReLU.step(ReLU.step(x)[:2048])


def _halves_recording():
    """``x + x`` and ``y + y`` written into the two halves of ``out``, then ``out + out``: ``out`` is pinned, written in parts and returned."""
    half = ElementwiseAdd(size=2048, num_aie_columns=1, tile_size=1024)
    whole = ElementwiseAdd(size=4096, num_aie_columns=1, tile_size=1024)
    steps = [
        *(
            SequenceStep(
                half, (BufferRef(name), BufferRef(name), BufferRef("out", at, 4096))
            )
            for name, at in (("x", 0), ("y", 4096))
        ),
        SequenceStep(whole, (BufferRef("out"), BufferRef("out"), BufferRef("z"))),
    ]
    return Recording.of_steps(
        "in_flight_halves", steps, ["x", "y"], ["out", "z"], pinned={"out": 8192}
    )


def _feedback_recording():
    """``acc + x``, fed back into the next call's ``acc``, times ``up``."""
    add = ElementwiseAdd(size=4096, num_aie_columns=1, tile_size=1024)
    mul = ElementwiseMul(size=4096, num_aie_columns=1, tile_size=1024)
    steps = sequences.steps((add, "acc", "x", "acc"), (mul, "acc", "up", "out"))
    return Recording.of_steps(
        "in_flight_feedback", steps, ["x", "up"], ["out"], feedback=["acc"]
    )


_IN_FLIGHT = {
    "slice_of_input": lambda: _SliceOfInput().record(x=(4096,)),
    "slice_of_parent": lambda: _SliceOfParent().record(x=(4096,)),
    "halves": _halves_recording,
    "feedback": _feedback_recording,
}

# What each toy holds from one call to the next (``Recording.carried``), which
# an xclbin per step's commands in flight wait on by name.
_CARRIED = {"slice_of_parent": "holding relu0", "feedback": "holding acc"}


@pytest.mark.supported_devices("npu2")
@pytest.mark.parametrize("packaging", ["full_elf", "xclbin"])
@pytest.mark.parametrize("toy", sorted(_IN_FLIGHT))
def test_commands_in_flight_keep_each_command_s_own_pinned_buffers(
    toy, packaging, device
):
    """A pinned buffer a step writes or a call stages is each command's own: 2 and 3 in flight are bit-identical to one at a time.

    On an xclbin per step, each dispatch runs every command's in turn, so a
    buffer one call leaves for the next is waited on, by name.
    """
    recording = _IN_FLIGHT[toy]()
    base = Profile()
    base.add_schedule(
        Schedule(version=recording.version, commands_in_flight=1, packaging=packaging)
    )
    for commands_in_flight in (2, 3):
        profile = Profile()
        profile.add_schedule(
            Schedule(
                version=recording.version,
                commands_in_flight=commands_in_flight,
                packaging=packaging,
            )
        )
        if packaging == "xclbin" and toy in _CARRIED:
            with pytest.raises(NotImplementedError, match=_CARRIED[toy]):
                fit(profile, [Timed(recording)], device)
            continue
        assert fit(profile, [Timed(recording)], device).ok
        result = check(profile, base, [Timed(recording)], device, Refinement.EXACT)
        assert result.ok, result.why


class _Peeked(iron.Graph):
    """ReLU twice, the host reading the first between them."""

    def __init__(self):
        self.seen = []

    def body(self, x):
        y = ReLU.step(x)
        iron.on_host(self.seen.append, y)
        return ReLU.step(y)


def test_commands_in_flight_on_an_xclbin_per_step_wait_on_a_host_step(device):
    """A host step between an xclbin per step's dispatches, which only reads, is waited on at 2 in flight; each command's runs would pass it."""
    recording = _Peeked().record(x=(4096,))
    profile = Profile()
    profile.add_schedule(
        Schedule(version=recording.version, commands_in_flight=2, packaging="xclbin")
    )
    with pytest.raises(NotImplementedError, match="around a host step"):
        fit(profile, [Timed(recording)], device)


@pytest.mark.supported_devices("npu2")
def test_several_calls_a_command_are_priced_a_call_at_a_time(device):
    """Four calls a command are timed per call against one a command, not as one command against one call.

    Priced per command, four calls would take about four times one.
    """
    recording = _decode_recording()
    profile = Profile()
    profile.add_schedule(Schedule(version=recording.version, calls_per_command=4))
    measured = measure(
        profile, Profile(), [Timed(recording)], device, timing=Timing(rounds=2, calls=8)
    )
    assert measured.ratio < 2, measured


@pytest.mark.parametrize(
    "device", [pytest.param("npu1", id="device_npu1")], indirect=True
)
def test_calls_a_command_on_an_xclbin_per_step_are_one_merged_dispatch(device):
    """On npu1's xclbin per step, the projection toy's four calls a command fit, and its image runs the four as one merged run: one dispatch a command."""
    recording = toys_schedule.projection_step_recording(
        "across_calls_xclbin", toys_schedule.projection_step()
    )
    profile = Profile()
    profile.add_schedule(Schedule(version=recording.version, calls_per_command=4))
    assert fit(profile, [Timed(recording)], device).ok
    with aie_utils.set_current_device(device):
        four = recording.scheduled(profile)
        merged = merges(four, (), Packing(), device)
    assert [(f.kind, f.steps) for f in merged] == [(FusionKind.MERGE, (0, 1, 2, 3))]


@pytest.mark.extensive
@pytest.mark.supported_devices("npu1", "npu2")
def test_tuner_keeps_the_call_schedule_that_pays(device):
    """The tuner, on a projection toy alone, keeps the call schedule that pays.

    One GEMV, which no region joins and no merge takes, so each call
    schedule is priced on its own. Its call is short enough that a dispatch
    is much of it: four calls a command pay well clear of noise (npu2: 0.78
    a call, against 0.95 to gain).
    """
    recording = toys_schedule.projection_step_recording(
        "across_calls_projection", toys_schedule.projection_step()
    )
    calls = [Timed(recording)]
    start = Profile()
    four = Profile()
    four.add_schedule(Schedule(version=recording.version, calls_per_command=4))
    assert measure(four, start, calls, device).ratio < 0.9
    found = search(calls, start, device, budget_s=60.0)
    assert any(
        s.calls_per_command > 1 or s.commands_in_flight > 1 for s in found.schedules()
    )


def test_an_overlap_breaking_a_dependence_is_refused(device):
    """Overlapping a KV write-then-read dependence across calls is refused before any build."""
    recording = _kv_recording()
    profile = Profile()
    profile.add_schedule(Schedule(version=recording.version, calls_overlapped=1))
    result = fit(profile, [Timed(recording)], device)
    assert not result.ok
    assert result.stage == "analysis"
    assert "depend" in (result.why or "") or "overlap" in (result.why or "")


def test_a_merge_breaking_a_dependence_is_refused(device):
    """Merging calls whose carried state the merge would reorder past a feedback cycle's initial values is refused before any build."""
    recording = _kv_recording()
    profile = Profile()
    profile.add_schedule(Schedule(version=recording.version, size="merged_broken"))
    result = fit(profile, [Timed(recording)], device)
    assert not result.ok
    assert result.stage == "analysis"
    assert "depend" in (result.why or "") or "merge" in (result.why or "")


@pytest.mark.parametrize(
    "device", [pytest.param("npu1", id="device_npu1")], indirect=True
)
def test_state_resident_across_a_teardown_is_refused(device):
    """State kept resident into a command that tears its configuration down is refused before any build, where the device's reset clears data memory (npu1).

    npu2's keeps it (``reset_keeps_data_memory``): there residency across
    a teardown builds.
    """
    recording = _kv_recording()
    profile = Profile()
    profile.add_schedule(Schedule(version=recording.version, calls_per_command=2))
    profile.add_entry(
        Entry(root=Configuration(parts=(), teardown=True, resident=("cache",)))
    )
    result = fit(profile, [Timed(recording)], device)
    assert not result.ok
    assert result.stage == "analysis"
    assert "teardown" in (result.why or "")


def _fit_many_calls(name: str) -> str:
    """Return how fit takes the decode toy as one command of 16 x 1024 calls on device ``name``: fits, refused and why, or waits and on what."""
    device = DEVICES[name]()
    recording = _decode_recording()
    profile = Profile()
    profile.add_schedule(
        Schedule(version=recording.version, calls_per_command=_DECODE_STEPS * 1024)
    )
    with aie_utils.set_current_device(device):
        try:
            result = fit(profile, [Timed(recording)], device)
        except NotImplementedError as e:
            return f"waits: {e}"
    return "fits" if result.ok else f"refused: {result.why}"


def test_a_command_of_many_calls_is_fitted_in_seconds_with_no_step_time_to_hold_it(
    device, request
):
    """A command of 16 x 1024 calls, with no step time cached to hold it to the driver's watchdog, is fitted in seconds, not hung.

    Its schedule's relations grow with its calls, not their square: about
    4 s on host 220. Fit runs in a child the bound kills, so a hang fails
    the test rather than the run; npu1, an xclbin a step, waits on a
    command of several calls.
    """
    said = hang.bounded(60, _fit_many_calls, request.node.callspec.params["device"])
    assert (
        said == "fits"
        or "the driver's watchdog" in said
        or "several calls a command" in said
    ), said


@pytest.mark.supported_devices("npu1", "npu2")
@pytest.mark.parametrize("packaging", [None, "xclbin"])
def test_a_command_longer_than_the_watchdog_is_refused(packaging, device):
    """A command of more calls than the driver's watchdog allows (IRON's preflight holds 2x the longest) is refused at the counts.

    Each step's standalone time is measured into the cost cache fit reads,
    packaged as the schedule runs it (npu1's default is an xclbin per step),
    and the command takes one call more than the watchdog allows at them.
    """
    limit = watchdog_s()
    if limit is None:
        pytest.skip(
            "the driver's watchdog is neither readable nor set where modprobe "
            "loads it, so fit holds no command to it"
        )
    recording = _decode_recording()
    cache = Cache.here()
    total_us = sum(
        time_steps(
            [step.op.resolved(device)],
            full_elf=device.can_dispatch_full_elf and packaging != "xclbin",
            timing=Timing(rounds=2, calls=8),
            values=dict(Timed(recording).values),
            cache=cache,
        )[0].t_step_us
        for step in recording.steps
    )
    calls = math.floor(limit / (WATCHDOG_HEADROOM * total_us / 1e6)) + 1
    profile = Profile()
    profile.add_schedule(
        Schedule(
            version=recording.version, calls_per_command=calls, packaging=packaging
        )
    )
    result = fit(profile, [Timed(recording)], device)
    assert not result.ok
    assert result.stage == "counts"
    assert "the driver's watchdog" in (result.why or "")
