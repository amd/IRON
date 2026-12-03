# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Configurations: what is loaded together, and how a call switches between them."""

from __future__ import annotations

import dataclasses
import logging
import random
import re
import struct
import time
from collections import Counter
from pathlib import Path

import aie.utils as aie_utils
import numpy as np
import pytest
from aie.dialects.aie import get_target_model
from aie.iron.device import from_name
from aie.utils import txn_trace
from aie.utils.trace import TraceConfig

import iron
from iron.common.declare import Operator
from iron.common.declare.composition import (
    Configuration,
    Entry,
    Member,
    Refinement,
    Region,
    RuntimePlan,
    Schedule,
    Scope,
    Switch,
    Variants,
)
from iron.common.declare.composition import (
    Edge as CompositionEdge,
)
from iron.common.declare.profile import Profile
from iron.common.design import OperatorDesign
from iron.common.graph.compiled import apply_profile, packaged, unbuilt_image
from iron.common.graph.fusion import composed, in_turn
from iron.common.graph.record import (
    NoMemtileHolds,
    Recording,
    kept_on_chip,
    pinned,
)
from iron.common.image.compose import Composition
from iron.common.image.link import FullELF
from iron.common.image.packaging import Plan
from iron.common.image.sequence import Image
from iron.common.image.step import EdgeKind, HandOff
from iron.operators import GEMV, SiLU
from iron.operators.copy import Copy
from iron.operators.elementwise_add import ElementwiseAdd
from iron.operators.elementwise_mul import ElementwiseMul
from iron.operators.gelu import GELU
from iron.operators.relu import ReLU
from iron.operators.sigmoid import Sigmoid
from iron.operators.tanh import Tanh
from iron.tests.support import llama_model, sequences, toys_edges, toys_schedule
from iron.tests.support.fusable import gemv_silu_mul, gemv_silu_mul_recording
from iron.tests.support.llama_model import small
from iron.tests.support.tools import DEVICES
from iron.tests.support.toys_composition import independent_regions_recording
from iron.tests.support.toys_edges import combination_toy, member
from iron.tests.support.toys_settings import small_integer_weight
from iron.tests.support.tuning import reached_by_candidates, unbuilt
from iron.tune.autotune import Shape, Timed
from iron.tune.fusions import Applied, compare_graphs
from iron.tune.measure import Timing
from iron.tune.search import (
    JOINED_CONFIGURATIONS,
    AddEntry,
    ConfigureEntries,
    DepthEdge,
    HoldEdge,
    Retile,
    ScheduleVersion,
    _reconfigures,
    candidates,
    check,
    fit,
    joined,
    search,
    switch_features,
)

# A full ELF's configurations (kept on chip, entered by a reload), which npu1
# does not dispatch.
_FULL_ELF = pytest.mark.parametrize(
    "device", [pytest.param("npu2", id="device_npu2")], indirect=True
)


def _alternating_configuration(device) -> tuple[Configuration, object]:
    size = 2048
    members = tuple(
        Member(cls, {"size": size}, {"num_aie_columns": device.cols})
        for cls in (ReLU, Tanh, ReLU, Tanh, ReLU, Tanh, ReLU, Tanh)
    )
    configuration = Configuration(parts=members)
    recording = toys_schedule.Alternating(device.cols).record(x=(size,))
    return configuration, recording


def _alternating_configurations(device, **fields) -> tuple[Profile, Recording]:
    """Return a profile giving the Alternating toy's ReLU and Tanh a configuration each, every step a switch apart, and its recording.

    Each entry takes ``fields`` (a ``Configuration``'s switch, teardown).
    """
    size = 2048
    profile = Profile()
    for cls in (ReLU, Tanh):
        member_ = Member(cls, {"size": size}, {"num_aie_columns": device.cols})
        profile.add_entry(Entry(root=Configuration(parts=(member_,), **fields)))
    return profile, toys_schedule.Alternating(device.cols).record(x=(size,))


def _independent_pair_recording(name: str, gemv, mul) -> Recording:
    """Return ``gemv`` then ``mul`` on other inputs: neither reads the other."""
    return Recording.of_steps(
        name,
        sequences.steps((gemv, "A", "B", "y"), (mul, "a", "b", "z")),
        ["A", "B", "a", "b"],
        ["y", "z"],
    )


def _wide_configuration(device) -> tuple[Configuration, object]:
    size = 8192
    members = tuple(
        Member(cls, {"size": size}, {"num_aie_columns": device.cols, "num_channels": 2})
        for cls in (ReLU, Tanh, Sigmoid, ReLU, Tanh, Sigmoid)
    )
    configuration = Configuration(parts=members)
    recording = toys_schedule.Wide(device.cols).record(x=(size,))
    return configuration, recording


def _decode_shapes(layers: int) -> tuple[Recording, list[Member]]:
    """Return the small Llama's decode step at ``layers`` layers, recorded under no profile, and a member for each shape it runs, in recorded order, the residual add's at one column."""
    model = small(num_hidden_layers=layers)
    model.profile = Profile()
    recording = model.record(**model.shapes()[0])
    named: list[tuple[type, dict]] = []
    for step in recording.steps:
        shape = (type(step.op), Profile.dims(type(step.op), vars(step.op)))
        if shape not in named:
            named.append(shape)
    narrow = {"num_aie_columns": 1, "num_channels": 1}
    return recording, [
        Member(cls, dims, narrow if cls is ElementwiseAdd else None)
        for cls, dims in named
    ]


def test_members_whose_runs_overlap_each_take_a_run_of_their_own(device):
    """GEMV named by M alone runs twice, beside a GEMV named whole that runs once, the first of those: the whole one takes its run and the other the second, so it fits rather than being refused."""
    a = GEMV(M=256, K=256, tile_size_input=4, tile_size_output=64)
    b = GEMV(M=256, K=512, tile_size_input=4, tile_size_output=64)
    recording = Recording.of_steps(
        "overlap",
        sequences.steps((a, "A", "x", "y"), (b, "B", "z", "w")),
        ["A", "x", "B", "z"],
        ["y", "w"],
    )
    entry = Entry(Configuration((Member(GEMV, {"M": 256}), member(a))))
    assert recording.runs(entry) == ((0, 1), (0,))
    assert recording.occurrences(entry) == ((1, 0),)
    profile = Profile()
    profile.add_entry(entry)
    assert fit(profile, [Timed(recording)], device).ok


def test_a_configuration_naming_a_shape_that_runs_nowhere_here_orders_only_its_runs(
    device,
):
    """A configuration naming designs, one of a shape this call runs nowhere, beside a step of its own: its parts are the steps that run, ordered.

    A model's profile names its other versions' shapes so. An empty part had
    no first step to order by: candidates raised (``min()`` of nothing), as
    Llama 3.2 1B's dry run did.
    """
    a = GEMV(M=256, K=256, tile_size_input=4, tile_size_output=64)
    b = GEMV(M=256, K=512, tile_size_input=4, tile_size_output=64)
    recording = Recording.of_steps(
        "elsewhere",
        sequences.steps((a, "A", "x", "y"), (b, "B", "z", "w")),
        ["A", "x", "B", "z"],
        ["y", "w"],
    )
    elsewhere = Member(GEMV, {"M": 512, "K": 1024})
    profile = Profile()
    profile.add_entry(Entry(Configuration((member(a), elsewhere))))
    profile.add_entry(Entry(Region((member(b),))))
    assert recording.parts(profile) == [((0,), (0,)), ((1,), (1,))]
    orders = [
        edit
        for edit in candidates([Timed(recording)], profile, device)
        if isinstance(edit, ScheduleVersion) and edit.field == "order"
    ]
    assert [edit.value for edit in orders] == [((1, 0),)]


def test_a_window_of_a_kept_configuration_s_steps_is_offered_fused_within_it(device):
    """GEMV, SiLU and the multiply loaded as one configuration, each run once in a row: SiLU -> multiply and GEMV -> SiLU are each offered as a region among its parts in place of their members, and fit takes them."""
    gemv, silu, mul = gemv_silu_mul(M=256, cols=4, tile=64)
    recording = gemv_silu_mul_recording("fused_within", gemv, silu, mul)
    kept = Entry(Configuration((member(gemv), member(silu), member(mul))))
    profile = Profile()
    profile.add_entry(kept)
    calls = [Timed(recording)]
    within = [
        e
        for e in candidates(calls, profile, device)
        if isinstance(e, AddEntry)
        and e.replaces == (kept,)
        and isinstance(e.entry.root, Configuration)
        and any(isinstance(p, Region) for p in e.entry.root.parts)
    ]
    shapes = {
        tuple(
            (
                (p.cls.__name__,)
                if isinstance(p, Member)
                else tuple(m.cls.__name__ for m in p.steps())
            )
            for p in e.entry.root.parts
        )
        for e in within
    }
    assert (("GEMV",), ("SiLU", "ElementwiseMul")) in shapes, shapes
    assert (("GEMV", "SiLU"), ("ElementwiseMul",)) in shapes, shapes
    assert all(e.touches == frozenset({0, 1, 2}) for e in within)
    fused = next(
        e
        for e in within
        if isinstance(e.entry.root.parts[1], Region) and len(e.entry.root.parts) == 2
    )
    verdict = fit(fused.apply(profile), calls, device)
    assert verdict.ok, verdict.why


def test_a_region_a_kept_configuration_holds_has_its_edges_held_and_deepened(device):
    """GEMV, then SiLU -> multiply as one region, loaded as one configuration: the region's edge is held at each other place and deepened from its analysis minimum, each edit naming the part, and applied it revises that part alone."""
    gemv, silu, mul = gemv_silu_mul(M=256, cols=4, tile=64)
    recording = gemv_silu_mul_recording("part_edges", gemv, silu, mul)
    region = Region((member(silu), member(mul)), (CompositionEdge(0, "y", 1, "a"),))
    entry = Entry(Configuration((member(gemv), region)))
    profile = Profile()
    profile.add_entry(entry)
    edits = list(candidates([Timed(recording)], profile, device))
    holds = [e for e in edits if isinstance(e, HoldEdge) and e.entry == entry]
    depths = [e for e in edits if isinstance(e, DepthEdge) and e.entry == entry]
    assert holds and all(e.part == 1 and e.index == 0 for e in holds), holds
    assert depths and all(e.part == 1 and e.index == 0 for e in depths), depths
    for edit in (holds[0], depths[0]):
        (revised,) = [
            e
            for e in edit.apply(profile).entries()
            if isinstance(e.root, Configuration)
        ]
        assert revised.root.parts[0] == member(gemv)
        assert revised.root.parts[1] != region
    (deepened,) = [
        e
        for e in depths[0].apply(profile).entries()
        if isinstance(e.root, Configuration)
    ]
    assert deepened.root.parts[1] == region.deepened(0, depths[0].depth)


@pytest.mark.parametrize("named", ["whole", "partly"])
def test_a_configuration_naming_a_shape_past_its_runs_is_refused_by_name(named, device):
    """A configuration of steps names a design for each run of a shape: GEMV named twice where it runs once, the second time by its dims or by fewer, is refused by the counts, naming it, not raised."""
    gemv, silu, mul = gemv_silu_mul(M=256, cols=4, tile=64)
    recording = gemv_silu_mul_recording("named_twice", gemv, silu, mul)
    first = member(gemv) if named == "whole" else Member(GEMV, {"M": gemv.M})
    profile = Profile()
    profile.add_entry(Entry(Configuration((first, member(gemv), member(silu)))))
    result = fit(profile, [Timed(recording)], device)
    assert not result.ok and result.stage == "counts"
    assert "GEMV" in result.why and "take every run" in result.why


@pytest.mark.parametrize("layers", [1, 2, 3])
def test_a_configuration_of_steps_gives_each_its_tunables_at_every_run_of_its_shape(
    layers, device
):
    """A configuration of steps names designs: each step's member at every run of its shape, unordered, all its designs loaded together.

    The small Llama's decode step, each shape it runs a member: every residual
    add of every layer is narrowed, the last layer's too, which no member
    after it in recorded order could reach.
    """
    recording, members = _decode_shapes(layers)
    entry = Entry(root=Configuration(parts=tuple(members)))
    profile = Profile()
    profile.add_entry(entry)
    assert len(recording.occurrences(entry)) == 1
    call = Timed(recording)
    applied = Applied.of(call, profile, device)
    adds = [s.op for s in applied.recording.steps if isinstance(s.op, ElementwiseAdd)]
    assert len(adds) == 2 * layers
    assert all(vars(op)["num_aie_columns"] == 1 for op in adds)
    with aie_utils.set_current_device(device):
        designs = {
            OperatorDesign(s.op.resolved(device)).name for s in applied.recording.steps
        }
    assert [set(g) for g in applied.packing.groups] == [designs]


def test_a_configuration_of_steps_loads_those_a_version_runs(device):
    """A step whose shape a version does not run loads nothing there; the rest load together.

    The small Llama's decode shapes in its prompt chunk, which runs only some
    of them (its last row's norm and head, say): one match over those.
    """
    recording, members = _decode_shapes(1)
    model = small(num_hidden_layers=1)
    model.profile = Profile()
    prompt = model.record(**model.shapes()[1])
    entry = Entry(root=Configuration(parts=tuple(members)))
    runs = prompt.runs(entry)
    assert 0 < sum(1 for r in runs if r) < len(members)
    (match,) = prompt.occurrences(entry)
    assert len(match) == len(entry.root.present(runs).parts)
    profile = Profile()
    profile.add_entry(entry)
    applied = Applied.of(Timed(prompt), profile, device)
    assert [len(g) for g in applied.packing.groups] == [len(match)]


class _TwoLayers(iron.Graph):
    """Two GEMV layers of one shape, each its own weight, a residual add after each."""

    def __init__(self, M: int):
        self.w0 = iron.param(small_integer_weight((M, M), 0))
        self.w1 = iron.param(small_integer_weight((M, M), 1))

    def body(self, x):
        y = GEMV.step(self.w0, x, tile_size_input=4, tile_size_output=64)
        h = ElementwiseAdd.step(y, x)
        z = GEMV.step(self.w1, h, tile_size_input=4, tile_size_output=64)
        return ElementwiseAdd.step(z, h)


def _two_layers(per_command: int) -> tuple[Recording, Entry, Profile]:
    """Return ``_TwoLayers``' recording, a configuration of its GEMV's shape, and a profile holding it, ``per_command`` calls a command."""
    recording = _TwoLayers(256).record(x=(256,))
    entry = Entry(root=Configuration(parts=(member(recording.steps[0].op),)))
    profile = Profile()
    profile.add_entry(entry)
    profile.add_schedule(
        Schedule(version=recording.version, calls_per_command=per_command)
    )
    return recording, entry, profile


def test_a_weight_only_a_later_run_reads_is_proposed_kept_on_chip(device):
    """A configuration of a shape two layers run, each reading its own weight: each weight is proposed kept on chip, the second read by the second run alone."""
    recording, entry, profile = _two_layers(per_command=2)
    assert recording.runs(entry) == ((0, 2),)
    kept = [
        edit.value
        for edit in candidates([Timed(recording)], profile, device)
        if isinstance(edit, ConfigureEntries) and edit.field == "resident"
    ]
    assert kept == [("w0",), ("w1",)]


def test_a_configuration_of_steps_is_fitted_with_every_design_its_runs_load(device):
    """ReLU, Tanh and Sigmoid run narrow, then the same shapes wide (their calls give their widths): a configuration of the shapes loads all six designs, so it is fitted with all six and refused by the counts, as its build is refused placing them."""
    classes = (ReLU, Tanh, Sigmoid)
    narrow = [
        c(size=8192, tile_size=256, num_aie_columns=1, num_channels=1) for c in classes
    ]
    wide = [
        c(size=8192, tile_size=256, num_aie_columns=device.cols, num_channels=2)
        for c in classes
    ]
    recording = Recording.of_steps(
        "shape_two_widths",
        sequences.steps(
            *((op, f"x{i}", f"x{i + 1}") for i, op in enumerate(narrow + wide))
        ),
        ["x0"],
        [f"x{len(classes) * 2}"],
    )
    profile = Profile()
    profile.add_entry(
        Entry(root=Configuration(parts=tuple(member(op) for op in narrow)))
    )
    fitted = fit(profile, [Timed(recording)], device)
    assert not fitted.ok and fitted.stage == "counts"
    assert "cores" in (fitted.why or "")


@_FULL_ELF
def test_a_buffer_only_a_later_run_reads_is_kept_on_chip_at_that_run(device):
    """A configuration of a GEMV shape two layers run keeps the second layer's weight on chip: it fits, and the build reads it from there at the run reading it, every run at the settings that keep it."""
    recording, entry, profile = _two_layers(per_command=2)
    kept = Profile()
    kept.add_entry(
        dataclasses.replace(
            entry, root=dataclasses.replace(entry.root, resident=("w1",))
        )
    )
    for schedule in profile.schedules():
        kept.add_schedule(schedule)
    assert fit(kept, [Timed(recording)], device).ok
    applied = Applied.of(Timed(recording), kept, device)
    gemvs = [s.op for s in applied.recording.steps if isinstance(s.op, GEMV)]
    assert [bool(op.resident) for op in gemvs] == [False, True] * 2
    assert all(op.feed_b for op in gemvs)


def test_a_configuration_of_steps_is_offered_at_its_first_run_and_its_last(device):
    """A configuration of a GEMV and an add two layers run matches once, and is offered at each step's first run alone and its last, as one matched at each run was."""
    recording = _TwoLayers(256).record(x=(256,))
    parts = (member(recording.steps[0].op), member(recording.steps[1].op))
    profile = Profile()
    profile.add_entry(Entry(root=Configuration(parts=parts)))
    scopes = [
        edit.entry.scope.occurrences
        for edit in candidates([Timed(recording)], profile, device)
        if isinstance(edit, AddEntry) and isinstance(edit.entry.root, Configuration)
    ]
    assert (0,) in scopes and (1,) in scopes
    first = Entry(root=Configuration(parts=parts), scope=Scope(occurrences=(1,)))
    assert recording.runs(first) == ((2,), (3,))


def test_a_configuration_of_steps_beside_a_fold_of_some_of_them_is_fitted(device):
    """A fold of the small Llama's first residual add into its GEMV beside a configuration of every decode shape: the configuration loads the steps the fold leaves, the add's first run now after members later in recorded order, and is fitted at them (it raised, matching no region)."""
    recording, members = _decode_shapes(1)
    calls = [Timed(recording)]
    fold = next(
        e
        for e in candidates(calls, Profile(), device)
        if isinstance(e, AddEntry)
        and isinstance(e.entry.root, Region)
        and e.entry.root.workers
        and [m.cls for m in e.entry.root.steps()] == [GEMV, ElementwiseAdd]
    )
    profile = fold.apply(Profile())
    profile.add_entry(Entry(root=Configuration(parts=tuple(members))))
    try:
        fitted = fit(profile, calls, device)
    except NotImplementedError:
        return
    assert fitted.stage != "analysis" or "matches none" not in (fitted.why or "")


def test_a_configuration_of_steps_matches_once_however_many_layers_run_its_shapes(
    device,
):
    """One match covers every run of its steps' shapes, found without enumerating their orders: a sixteen-layer decode step's in well under a second."""
    recording, members = _decode_shapes(16)
    entry = Entry(root=Configuration(parts=tuple(members)))
    began = time.perf_counter()
    found = recording.occurrences(entry)
    runs = recording.runs(entry)
    assert time.perf_counter() - began < 1.0
    assert len(found) == 1
    assert sorted(s for run in runs for s in run) == list(range(len(recording.steps)))


def test_membership_as_one_design_round_trips_and_is_proposed(tmp_path, device):
    """A single design's membership round-trips through a profile and is a candidate."""
    gemv, silu, mul = gemv_silu_mul(M=256, cols=4, tile=64)
    entry = Entry(root=Configuration(parts=(member(gemv),)))
    profile = Profile()
    profile.add_entry(entry)
    profile.save(tmp_path / "membership_single.json")
    loaded = Profile.load(tmp_path / "membership_single.json")
    assert loaded.entries() == [entry]
    recording = gemv_silu_mul_recording("config_single", gemv, silu, mul)
    start = Profile()
    assert any(
        entry in edit.apply(start).entries()
        for edit in candidates([Timed(recording)], start, device)
    )


def test_region_as_one_packing_piece_round_trips_and_is_proposed(tmp_path, device):
    """A region nested as one piece of a configuration's packing round-trips and is a candidate."""
    gemv, silu, mul = gemv_silu_mul(M=256, cols=4, tile=64)
    region = Region(
        parts=(member(gemv), member(silu)),
        edges=(CompositionEdge(0, "C", 1, "x", kind=EdgeKind.STREAM),),
    )
    configuration = Configuration(parts=(region, member(mul)))
    entry = Entry(root=configuration)
    profile = Profile()
    profile.add_entry(entry)
    profile.save(tmp_path / "region_in_configuration.json")
    loaded = Profile.load(tmp_path / "region_in_configuration.json")
    assert loaded.entries() == [entry]
    recording = gemv_silu_mul_recording("config_region_piece", gemv, silu, mul)
    calls = [Timed(recording)]
    reached = reached_by_candidates(region, calls, device)
    assert any(
        isinstance(edit, AddEntry) and edit.entry == entry
        for edit in candidates(calls, reached, device)
    )


def test_several_regions_in_one_packing_round_trip_and_are_proposed(tmp_path, device):
    """Several regions sharing one configuration (two independent windows) round-trip and are a candidate.

    Regions the profile holds: the first window's, reached by candidates, and
    the last step's own (a region of one step, as one choosing its runtime
    plan is).
    """
    gemv1, silu1, mul1 = gemv_silu_mul(M=256, cols=4, tile=64)
    region1 = Region(
        parts=(member(gemv1), member(silu1)),
        edges=(CompositionEdge(0, "C", 1, "x", kind=EdgeKind.STREAM),),
    )
    recording = gemv_silu_mul_recording("config_several_regions", gemv1, silu1, mul1)
    calls = [Timed(recording)]
    start = reached_by_candidates(region1, calls, device)
    own = Region((member(mul1),))
    start.add_entry(Entry(root=own))
    configuration = Configuration(parts=(region1, own))
    entry = Entry(root=configuration)
    profile = Profile()
    profile.add_entry(entry)
    profile.save(tmp_path / "several_regions.json")
    loaded = Profile.load(tmp_path / "several_regions.json")
    assert loaded.entries() == [entry]
    assert any(
        isinstance(edit, AddEntry) and edit.entry == entry
        for edit in candidates(calls, start, device)
    )


@pytest.mark.supported_devices("npu2")
def test_several_regions_in_one_configuration_are_bit_identical(device):
    """Two regions, each a GEMV streamed into its SiLU, loaded together in one configuration and run in turn.

    Bit-identical to every step in a configuration of its own.
    """
    recording = independent_regions_recording("config_two_regions")
    ops = [step.op for step in recording.steps]
    regions = tuple(
        Region(
            parts=(member(gemv), member(silu)),
            edges=(CompositionEdge(0, "C", 1, "x", kind=EdgeKind.STREAM),),
        )
        for gemv, silu in (ops[:2], ops[2:])
    )
    profile = Profile()
    profile.add_entry(Entry(root=Configuration(parts=regions)))
    base = Profile()
    for op in ops:
        base.add_entry(Entry(root=Configuration(parts=(member(op),))))
    assert fit(profile, [Timed(recording)], device).ok
    result = check(profile, base, [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


def test_nesting_a_region_inside_a_region_round_trips_and_is_proposed(tmp_path, device):
    """A region nested inside a region round-trips and is a candidate.

    The Alternating toy's ReLU -> Tanh, streamed, beside a ReLU of the same
    input that neither reads: two regions run at once, one region over both.
    """
    size = 2048
    first = ReLU(size=size, num_aie_columns=device.cols)
    middle = Tanh(size=size, num_aie_columns=device.cols)
    last = ReLU(size=size, num_aie_columns=device.cols)
    recording = Recording.of_steps(
        "config_nested",
        sequences.steps((first, "x", "a"), (middle, "a", "b"), (last, "x", "y")),
        ["x"],
        ["b", "y"],
    )
    inner = Region(
        parts=(member(first), member(middle)),
        edges=(CompositionEdge(0, "y", 1, "x", kind=EdgeKind.STREAM),),
    )
    outer = Region(parts=(inner, Region(parts=(member(last),))))
    entry = Entry(root=outer)
    profile = Profile()
    profile.add_entry(entry)
    profile.save(tmp_path / "nested_region.json")
    loaded = Profile.load(tmp_path / "nested_region.json")
    assert loaded.entries() == [entry]
    start = Profile()
    assert any(
        entry in edit.apply(start).entries()
        for edit in candidates([Timed(recording)], start, device)
    )


@pytest.mark.supported_devices("npu1", "npu2")
def test_concurrency_one_after_another_is_bit_identical(device):
    """The Alternating toy's eight steps, loaded one after another, are bit-identical to every step in a configuration of its own."""
    configuration, recording = _alternating_configuration(device)
    profile = Profile()
    profile.add_entry(Entry(root=configuration))
    base = Profile()
    for part in configuration.parts:
        base.add_entry(Entry(root=Configuration(parts=(part,))))
    result = check(profile, base, [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.supported_devices("npu1", "npu2")
def test_concurrency_at_once_with_no_shared_data_is_bit_identical(device):
    """Independent steps sharing a configuration concurrently (``Configuration.concurrent``) are bit-identical to each loaded alone.

    The two chains' projections share no data: neither reaches the other.
    """
    recording = independent_regions_recording("config_concurrent")
    members = tuple(member(recording.steps[s].op) for s in (0, 2))
    configuration = Configuration(parts=members, concurrent=1)
    profile = Profile()
    profile.add_entry(Entry(root=configuration))
    base = Profile()
    for part in members:
        base.add_entry(Entry(root=Configuration(parts=(part,))))
    result = check(profile, base, [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.supported_devices("npu1", "npu2")
def test_concurrency_at_once_of_consecutive_steps_is_bit_identical(device):
    """Two configurations concurrent under one id run at once as one pack, bit-identical to each loaded alone.

    A step each, the two consecutive and independent.
    """
    gemv, _, mul = gemv_silu_mul(M=256, cols=2, tile=64)
    recording = _independent_pair_recording("config_at_once_consecutive", gemv, mul)
    profile = Profile()
    base = Profile()
    for op in (gemv, mul):
        profile.add_entry(Entry(root=Configuration(parts=(member(op),), concurrent=1)))
        base.add_entry(Entry(root=Configuration(parts=(member(op),))))
    assert fit(profile, [Timed(recording)], device).ok
    result = check(profile, base, [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


def test_a_configuration_is_placed_only_by_the_placers_its_fit_may_try(device):
    """A configuration fits under the sequential placer; asked to try only a placer the build does not take, it waits rather than place under another.

    fit's placements bound the placers a configuration's placement tries,
    as they bound a region's.
    """
    gemv, _, mul = gemv_silu_mul(M=256, cols=2, tile=64)
    recording = _independent_pair_recording("config_placed_as_asked", gemv, mul)
    profile = Profile()
    profile.add_entry(Entry(root=Configuration(parts=(member(gemv), member(mul)))))
    calls = [Timed(recording)]
    assert fit(profile, calls, device, placements=("sequential",)).ok
    with pytest.raises(NotImplementedError, match="placing it under sa:2"):
        fit(profile, calls, device, placements=("sa:2",))


def test_concurrent_configurations_a_region_holds_give_way(device, caplog):
    """A GEMV and the SiLU reading it, concurrent: refused alone, as they depend; after the region of both, their pack gives way to it, logged."""
    recording = independent_regions_recording("config_concurrent_held")
    gemv, silu = (member(step.op) for step in recording.steps[:2])
    at_once = [
        Entry(root=Configuration(parts=(m,), concurrent=1)) for m in (gemv, silu)
    ]
    alone = Profile()
    for entry in at_once:
        alone.add_entry(entry)
    verdict = fit(alone, [Timed(recording)], device)
    assert not verdict.ok and "must be independent" in (verdict.why or "")
    profile = Profile()
    profile.add_entry(
        Entry(root=Region((gemv, silu), (CompositionEdge(0, "C", 1, "x"),)))
    )
    for entry in at_once:
        profile.add_entry(entry)
    assert fit(profile, [Timed(recording)], device).ok
    with caplog.at_level(logging.INFO, logger="iron.common.graph.fusion"):
        _, fused = composed(recording.ordered(profile), profile)
    assert [f.steps for f in fused] == [(0, 1), (2, 3)]
    assert "give way to the regions holding" in caplog.text


def test_a_later_match_depending_on_another_concurrent_step_is_refused(device):
    """A SiLU, a GEMV and a SiLU of its output, the SiLUs and the GEMV concurrent: refused, though the first matches are independent.

    Every match runs at once in one pack, the second SiLU's reading the GEMV.
    """
    first, second = SiLU(size=64, tile_size=32), SiLU(size=64, tile_size=32)
    gemv = GEMV(M=64, K=64, tile_size_input=4, tile_size_output=32)
    recording = Recording.of_steps(
        "config_concurrent_later_match",
        sequences.steps((first, "u", "p"), (gemv, "A", "B", "q"), (second, "q", "r")),
        ["u", "A", "B"],
        ["p", "r"],
    )
    profile = Profile()
    for op in (gemv, first):
        profile.add_entry(Entry(root=Configuration(parts=(member(op),), concurrent=1)))
    verdict = fit(profile, [Timed(recording)], device)
    assert not verdict.ok and verdict.stage == "analysis"
    assert "must be independent" in (verdict.why or "")


@pytest.mark.supported_devices("npu1", "npu2")
def test_disjoint_columns_concurrency_is_bit_identical(device):
    """Two designs on disjoint columns at once (``Configuration.concurrent`` with a ``columns`` width each) are bit-identical to each alone."""
    gemv, silu, mul = gemv_silu_mul(M=256, cols=2, tile=64)
    left = Configuration(
        parts=(Member(type(gemv), {"M": gemv.M, "K": gemv.K}),), columns=2, concurrent=1
    )
    right = Configuration(
        parts=(Member(type(mul), {"size": mul.size}),), columns=2, concurrent=1
    )
    profile = Profile()
    profile.add_entry(Entry(root=left))
    profile.add_entry(Entry(root=right))
    base = Profile()
    base.add_entry(
        Entry(
            root=Configuration(parts=(Member(type(gemv), {"M": gemv.M, "K": gemv.K}),))
        )
    )
    base.add_entry(
        Entry(root=Configuration(parts=(Member(type(mul), {"size": mul.size}),)))
    )
    recording = _independent_pair_recording("config_disjoint_columns", gemv, mul)
    result = check(profile, base, [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.supported_devices("npu1", "npu2")
def test_width_partial_columns_is_bit_identical(device):
    """``Configuration.columns`` (a partial width) is bit-identical to the full-width configuration."""
    gemv, silu, mul = gemv_silu_mul(M=256, cols=4, tile=64)
    full = Configuration(parts=(Member(type(gemv), {"M": gemv.M, "K": gemv.K}),))
    narrow = Configuration(
        parts=(Member(type(gemv), {"M": gemv.M, "K": gemv.K}),), columns=2
    )
    base = Profile()
    base.add_entry(Entry(root=full))
    profile = Profile()
    profile.add_entry(Entry(root=narrow))
    recording = gemv_silu_mul_recording("config_width", gemv, silu, mul)
    result = check(profile, base, [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


@_FULL_ELF
def test_the_alternating_configurations_switch_at_every_step(device):
    """ReLU and Tanh in a configuration each compose a configure point a step, their loads expanded: the switch-kind tests' toy switches."""
    profile, recording = _alternating_configurations(device)
    with aie_utils.set_current_device(device):
        applied, fused, packing = apply_profile(recording, profile, device)
        image = unbuilt_image(
            applied,
            Plan(full_elf=True, reasons=[], values=[]),
            fusions=fused,
            packing=packing,
        )
        text = Composition(image).text()
    assert len(re.findall(r"aiex\.configure @", text)) == 8
    assert "iron.expand_load_pdis = true" in text


@pytest.mark.supported_devices("npu2")
@_FULL_ELF
def test_a_reload_switch_is_bit_identical(device):
    """Configurations entered by a firmware reload (``Switch.RELOAD``) are bit-identical to the expanded loads the build otherwise issues."""
    base, recording = _alternating_configurations(device)
    profile, _ = _alternating_configurations(device, switch=Switch.RELOAD)
    result = check(profile, base, [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


@_FULL_ELF
def test_a_reload_switch_loads_each_configuration_by_the_firmware(device):
    """Configurations entered by a reload package their image unexpanded, each PDI the firmware's to load.

    Two configurations otherwise expand their loads.
    """
    texts = []
    for switch in (None, Switch.RELOAD):
        recording, profile = _two_adds(switch, None)
        with aie_utils.set_current_device(device):
            applied, fused, packing = apply_profile(recording, profile, device)
            _, _, entered = packaged(applied, profile)
            image = unbuilt_image(
                applied,
                Plan(full_elf=True, reasons=[], values=[], switch=entered),
                fusions=fused,
                packing=packing,
            )
            texts.append(Composition(image))
    expanded, reloaded = texts
    assert expanded.expands and not reloaded.expands
    assert "iron.expand_load_pdis = true" in expanded.text()
    assert "iron.expand_load_pdis" not in reloaded.text()


def test_changed_cores_untorn_down_is_refused(device):
    """A configuration entered by its changed cores, not torn down, is refused before any build.

    A reset between configurations leaves no core's program to keep.
    """
    profile, recording = _alternating_configurations(
        device, switch=Switch.CHANGED_CORES
    )
    result = fit(profile, [Timed(recording)], device)
    assert not result.ok and result.stage == "analysis"
    assert "only a teardown" in (result.why or "")


@_FULL_ELF
def test_a_reload_is_offered_where_not_torn_down_and_control_packets_either_way(
    device,
):
    """``candidates`` offers a configuration not torn down a firmware reload, and any configuration control packets; never its changed cores.

    Changed cores build as the teardown alone until the cores two
    configurations share are pinned to one tile, so they would add nothing
    a teardown does not.
    """
    configuration, recording = _alternating_configuration(device)
    calls = [Timed(recording)]
    for teardown, offered in (
        (True, [Switch.CONTROL_PACKETS]),
        (False, [Switch.RELOAD, Switch.CONTROL_PACKETS]),
    ):
        profile = Profile()
        profile.add_entry(
            Entry(root=Configuration(parts=configuration.parts, teardown=teardown))
        )
        switches = [
            edit.value
            for edit in candidates(calls, profile, device)
            if isinstance(edit, ConfigureEntries) and edit.field == "switch"
        ]
        assert switches == offered
        for switch in switches:
            edited = ConfigureEntries(
                tuple(profile.entries()), "switch", switch, frozenset()
            ).apply(profile)
            assert fit(edited, calls, device).ok


def _two_adds(
    switch: Switch | None, teardown: bool | None
) -> tuple[Recording, Profile]:
    """Return two adds whose arrays differ (one and two columns), and a profile entering each configuration by ``switch``."""
    small = ElementwiseAdd(size=2048, tile_size=256, num_aie_columns=1)
    large = ElementwiseAdd(size=4096, tile_size=256, num_aie_columns=2)
    recording = Recording.of_steps(
        "config_two_adds",
        sequences.steps((small, "a", "b", "c"), (large, "d", "e", "f")),
        ["a", "b", "d", "e"],
        ["c", "f"],
    )
    profile = Profile()
    for op in (small, large):
        profile.add_entry(
            Entry(
                root=Configuration(
                    parts=(member(op),), switch=switch, teardown=teardown
                )
            )
        )
    return recording, profile


@_FULL_ELF
def test_changed_cores_compose_their_image_torn_down(device):
    """Two configurations entered by their changed cores compose one image whose loads expand and tear down.

    mlir-aie writes each configuration a teardown precedes ``after`` the one
    before, keeping a core's program memory where its ELF matches.
    """
    recording, profile = _two_adds(Switch.CHANGED_CORES, True)
    assert fit(profile, [Timed(recording)], device).ok
    with aie_utils.set_current_device(device):
        applied, fused, packing = apply_profile(recording, profile, device)
        full_elf, teardown, entered = packaged(applied, profile)
        image = unbuilt_image(
            applied,
            Plan(
                full_elf=True,
                reasons=[],
                values=[],
                teardown=teardown,
                switch=entered,
            ),
            fusions=fused,
            packing=packing,
        )
        text = Composition(image).text()
    assert (full_elf, teardown, entered) == (None, True, Switch.CHANGED_CORES)
    assert "iron.reconfig_teardown = true" in text
    assert "iron.expand_load_pdis = true" in text
    assert len(re.findall(r"aiex\.configure @", text)) == 2


@_FULL_ELF
@pytest.mark.supported_devices("npu2")
def test_changed_cores_are_bit_identical_to_a_reload(device):
    """Two configurations entered by their changed cores, torn down, are bit-identical to each reloaded whole."""
    recording, profile = _two_adds(Switch.CHANGED_CORES, True)
    _, base = _two_adds(Switch.RELOAD, None)
    result = check(profile, base, [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


def _alternating(
    first: Operator, second: Operator, switch: Switch | None, teardown: bool | None
) -> tuple[Recording, Profile]:
    """Return ``first`` and ``second`` alternating twice, and a profile entering each one's configuration by ``switch``.

    A configuration of steps names their shape's every run, so where the two
    share a shape (one GELU at two widths) each entry keeps its own runs.
    """
    recording = Recording.of_steps(
        "config_alternating",
        sequences.steps(
            (first, "x0", "x1"),
            (second, "x1", "x2"),
            (first, "x2", "x3"),
            (second, "x3", "x4"),
        ),
        ["x0"],
        ["x4"],
    )
    profile = Profile()
    for own, op in (((0, 2), first), ((1, 3), second)):
        part = member(op)
        runs = [
            s
            for s, step in enumerate(recording.steps)
            if isinstance(step.op, part.cls)
            and Profile.matches(part.dims, Profile.dims(type(step.op), vars(step.op)))
        ]
        profile.add_entry(
            Entry(
                root=Configuration(parts=(part,), switch=switch, teardown=teardown),
                scope=Scope(
                    occurrences=tuple(k for k, s in enumerate(runs) if s in own)
                ),
            )
        )
    return recording, profile


# Both widths of GELU place their first core on one tile running one program
# (1392 bytes of .text); only the wider has a second core.
_NARROW = GELU(size=4096, tile_size=256, num_aie_columns=1)
_WIDE = GELU(size=4096, tile_size=256, num_aie_columns=2)


def _program_loads(elf: Path, device) -> Counter[tuple[int, int]]:
    """Return how many times the entry command of a full ELF (``main``'s ``sequence``) loads each core's program memory.

    The ELF names each kernel (``_Z4mainPcPcPc``), then its instances; each
    instance signs the section group holding its ``.ctrltext``.
    """
    model = get_target_model(device.resolve())
    rows = (1 << (model.get_column_shift() - model.get_row_shift())) - 1
    data = elf.read_bytes()
    (table,) = struct.unpack_from("<I", data, 0x20)
    size, count = struct.unpack_from("<HH", data, 0x2E)
    sections = [
        struct.unpack_from("<IIIIIIIIII", data, table + k * size) for k in range(count)
    ]
    # (name, type, flags, address, offset, size, link, info, align, entry size)
    (symbols,) = [h for h in sections if h[1] == 2]  # SHT_SYMTAB
    strings = sections[symbols[6]][4]
    entry, kernel = None, None
    for k in range(symbols[5] // 16):
        name_at, _, _, info = struct.unpack_from("<IIIB", data, symbols[4] + 16 * k)
        name = data[strings + name_at : data.index(b"\0", strings + name_at)]
        if info & 0xF == 2:  # STT_FUNC: a kernel
            kernel = name
        elif kernel == b"_Z4mainPcPcPc" and name == b"sequence":
            entry = k
    (group,) = [h for h in sections if h[1] == 17 and h[7] == entry]  # SHT_GROUP
    (member,) = struct.unpack_from("<I", data, group[4] + 4)
    _, _, _, _, offset, length, *_ = sections[member]
    words = np.frombuffer(data[offset : offset + length], dtype=np.uint32)
    loads: Counter[tuple[int, int]] = Counter()
    for op in txn_trace.decode(words):
        col = op.addr >> model.get_column_shift()
        row = (op.addr >> model.get_row_shift()) & rows
        if (
            op.kind in ("blockwrite", "write32")
            and model.is_core_tile(col, row)
            and op.addr & ((1 << model.get_row_shift()) - 1)
            == model.get_program_memory_address()
        ):
            loads[(col, row)] += 1
    return loads


def _built_loads(
    recording: Recording, profile: Profile, device
) -> tuple[Counter[tuple[int, int]], list[set[tuple[int, int]]]]:
    """Return how many times the built image's entry command loads each core's program (``_program_loads``), and each configuration's cores, fewest first."""
    with aie_utils.set_current_device(device):
        applied, fused, packing = apply_profile(recording, profile, device)
        _, torn, entered = packaged(applied, profile)
        image = unbuilt_image(
            applied,
            Plan(
                full_elf=True,
                reasons=[],
                values=[],
                teardown=torn,
                switch=entered,
            ),
            fusions=fused,
            packing=packing,
        )
        image.compile()
    built = Path(image.packaging.design.get_cache_entry().directory)
    lowered = (built / "input_with_addresses.mlir").read_text()
    tiles = [
        {
            (int(c), int(r))
            for c, r in re.findall(r"= aie\.core\(%tile_(\d+)_(\d+)\)", block)
        }
        for block in re.split(r"\n  aie\.device\(", lowered)[1:]
    ]
    return _program_loads(built / "design.elf", device), sorted(
        (t for t in tiles if t), key=len
    )


@_FULL_ELF
def test_changed_cores_load_the_program_a_core_shares_once_a_command(device):
    """GELU at one column and two, alternating twice: the program both widths' first core runs loads once a command.

    The wider's second core, which the narrower lacks, loads each time the
    wider is entered.
    """
    recording, profile = _alternating(_NARROW, _WIDE, Switch.CHANGED_CORES, True)
    loads, (narrow, wide) = _built_loads(recording, profile, device)
    assert {tile: loads[tile] for tile in wide} == {
        tile: 1 if tile in narrow else 2 for tile in wide
    }


@_FULL_ELF
def test_changed_cores_load_two_programs_on_one_tile_each_entry(device):
    """GELU and SiLU at one column, alternating twice, torn down: their programs differ, so their one tile loads one at every entry."""
    silu = SiLU(size=4096, tile_size=256, num_aie_columns=1)
    recording, profile = _alternating(_NARROW, silu, Switch.CHANGED_CORES, True)
    loads, (first, second) = _built_loads(recording, profile, device)
    assert first == second
    assert {tile: loads[tile] for tile in first} == {tile: 4 for tile in first}


@_FULL_ELF
@pytest.mark.supported_devices("npu2")
def test_changed_cores_sharing_a_program_are_bit_identical(device, record_property):
    """GELU at one column and two, alternating, entered by their changed cores: bit-identical to each loaded whole after a reset.

    The time either way is recorded. The program kept saves three loads of 1392 bytes a command, likely
    within the timing's noise: the load count holds what is kept
    (``test_changed_cores_load_the_program_a_core_shares_once_a_command``).
    """
    recording, changed = _alternating(_NARROW, _WIDE, Switch.CHANGED_CORES, True)
    _, whole = _alternating(_NARROW, _WIDE, None, None)
    call = Timed(recording)
    delta, error = compare_graphs(
        call,
        Applied.of(call, whole, device).built(device),
        Applied.of(call, changed, device).built(device),
        timing=Timing(rounds=5, calls=20),
    )
    record_property("changed_cores_delta_s", delta)
    record_property("changed_cores_delta_error_s", error)


@_FULL_ELF
@pytest.mark.parametrize("teardown", [None, True], ids=["kept", "torn_down"])
def test_a_control_packets_switch_streams_each_configuration(teardown, device):
    """Two configurations entered as control packets compose one image whose loads stream, not expand, torn down only where asked.

    aiecc tears control-packet loads down unless told not to, so an image not
    torn down says so.
    """
    recording, profile = _two_adds(Switch.CONTROL_PACKETS, teardown)
    with aie_utils.set_current_device(device):
        applied, fused, packing = apply_profile(recording, profile, device)
        _, torn, entered = packaged(applied, profile)
        image = unbuilt_image(
            applied,
            Plan(
                full_elf=True,
                reasons=[],
                values=[],
                teardown=torn,
                switch=entered,
            ),
            fusions=fused,
            packing=packing,
        )
        composition = Composition(image)
        text = composition.text()
    assert composition.streams and not composition.expands
    assert "iron.load_pdi_to_ctrl_pkt = true" in text
    assert "iron.expand_load_pdis" not in text
    assert f"iron.reconfig_teardown = {'true' if teardown else 'false'}" in text


@_FULL_ELF
def test_a_switch_one_entry_names_enters_every_configuration(device):
    """One add's configuration entered as control packets, the other's naming no switch: the image streams both, as aiecc loads every one alike."""
    recording, profile = _two_adds(None, None)
    first, second = profile.entries()
    mixed = Profile()
    mixed.add_entry(
        dataclasses.replace(
            first, root=dataclasses.replace(first.root, switch=Switch.CONTROL_PACKETS)
        )
    )
    mixed.add_entry(second)
    with aie_utils.set_current_device(device):
        applied, fused, packing = apply_profile(recording, mixed, device)
        _, torn, entered = packaged(applied, mixed)
        composition = Composition(
            unbuilt_image(
                applied,
                Plan(
                    full_elf=True,
                    reasons=[],
                    values=[],
                    teardown=torn,
                    switch=entered,
                ),
                fusions=fused,
                packing=packing,
            )
        )
    assert entered is Switch.CONTROL_PACKETS and composition.streams
    assert len(re.findall(r"aiex\.configure @", composition.text())) == 2


@_FULL_ELF
def test_fit_streams_loads_only_where_the_image_reconfigures(device):
    """The control overlay is placed only where the composer streams loads: two adds' image does, one design's does not, unless traced.

    An image of one design is configured by its first dispatch alone. Read
    on the device fitted, whatever is bound (none, here).
    """
    for traced, reconfigures in ((None, False), (TraceConfig(8192), True)):
        relu = ReLU(size=2048, tile_size=256, num_aie_columns=1, trace=traced)
        alone = Recording.of_steps(
            "config_one_design", sequences.steps((relu, "x", "y")), ["x"], ["y"]
        )
        profile = Profile()
        profile.add_entry(
            Entry(Configuration(parts=(member(relu),), switch=Switch.CONTROL_PACKETS))
        )
        with aie_utils.set_current_device(None):
            assert _reconfigures(Timed(alone), profile, device) is reconfigures
    recording, two = _two_adds(Switch.CONTROL_PACKETS, None)
    with aie_utils.set_current_device(None):
        assert _reconfigures(Timed(recording), two, device)
        assert fit(two, [Timed(recording)], device).ok


@_FULL_ELF
def test_fit_waits_where_applying_the_profile_to_stream_its_loads_waits(device):
    """Two adds entered as control packets, their calls overlapped in a command: fit waits on applying it, as the build does, to read whether it streams."""
    recording, profile = _two_adds(Switch.CONTROL_PACKETS, None)
    profile.add_schedule(Schedule(version=recording.version, calls_overlapped=1))
    with pytest.raises(NotImplementedError, match="schedules beyond their order"):
        fit(profile, [Timed(recording)], device)


@_FULL_ELF
def test_whether_an_image_streams_is_read_on_the_design_its_build_selects(device):
    """Another call's variants, which applying the profile does not build, are selected away first, as the build selects them: two adds still stream."""
    recording, profile = _two_adds(Switch.CONTROL_PACKETS, None)
    small = recording.steps[0].op
    profile.add_variants(
        Variants(values=("n",), ranges=((((0, 2),), Entry(root=member(small))),))
    )
    with aie_utils.set_current_device(device):
        with pytest.raises(NotImplementedError, match="variants"):
            apply_profile(recording, profile, device)
    assert _reconfigures(Timed(recording), profile, device)


@pytest.mark.parametrize("packaging", [None, "xclbin"])
def test_a_control_packets_switch_without_a_full_elf_is_refused(packaging, device):
    """Control packets load a full ELF's configurations: refused before any build where none is built (npu1, or an xclbin per step), fitted where one is."""
    recording, profile = _two_adds(Switch.CONTROL_PACKETS, None)
    profile.add_schedule(Schedule(version=recording.version, packaging=packaging))
    result = fit(profile, [Timed(recording)], device)
    if device.can_dispatch_full_elf and packaging is None:
        assert result.ok, result.why
        return
    assert not result.ok and result.stage == "analysis"
    assert "which loads none" in (result.why or "")


@_FULL_ELF
def test_a_control_packets_switch_compiles(device):
    """Two configurations entered as control packets compile into one full ELF, without a device."""
    recording, profile = _two_adds(Switch.CONTROL_PACKETS, None)
    with aie_utils.set_current_device(device):
        applied, fused, packing = apply_profile(recording, profile, device)
        _, torn, entered = packaged(applied, profile)
        image = unbuilt_image(
            applied,
            Plan(
                full_elf=True,
                reasons=[],
                values=[],
                teardown=torn,
                switch=entered,
            ),
            fusions=fused,
            packing=packing,
        )
        image.compile()


@_FULL_ELF
@pytest.mark.supported_devices("npu2")
def test_a_control_packets_switch_is_bit_identical_to_a_reload(device):
    """Two configurations entered as control packets are bit-identical to each reloaded whole."""
    recording, profile = _two_adds(Switch.CONTROL_PACKETS, None)
    _, base = _two_adds(Switch.RELOAD, None)
    result = check(profile, base, [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


def test_a_reload_beside_a_teardown_is_refused(device):
    """A configuration entered by a firmware reload beside one torn down after use is refused before any build.

    The reload resets the array the teardown would undo.
    """
    gemv, silu, mul = gemv_silu_mul(M=256, cols=4, tile=64)
    profile = Profile()
    profile.add_entry(
        Entry(
            root=Configuration(
                parts=(Member(type(gemv), {"M": gemv.M, "K": gemv.K}),),
                switch=Switch.RELOAD,
            )
        )
    )
    profile.add_entry(
        Entry(
            root=Configuration(
                parts=(Member(type(mul), {"size": mul.size}),), teardown=True
            )
        )
    )
    recording = gemv_silu_mul_recording("config_reload_teardown", gemv, silu, mul)
    result = fit(profile, [Timed(recording)], device)
    assert not result.ok and result.stage == "analysis"
    assert "the reload resets the array" in (result.why or "")


@pytest.mark.extensive
@pytest.mark.parametrize(
    "device",
    [
        pytest.param(name, id=f"device_{name}", marks=() if name == "npu2" else unbuilt)
        for name in sorted(DEVICES)
    ],
    indirect=True,
)
@pytest.mark.supported_devices("npu1", "npu2")
def test_switch_kinds_are_bit_identical_and_priced_per_core(device):
    """Every ``Switch`` kind (RELOAD, CHANGED_CORES, CONTROL_PACKETS) is bit-identical; (c) the tuner prices the switch per core and keeps what pays.

    ReLU and Tanh each take a configuration, so each of the eight steps switches.
    """
    base, recording = _alternating_configurations(device, switch=Switch.RELOAD)
    for switch in (Switch.CHANGED_CORES, Switch.CONTROL_PACKETS):
        # Changed cores keep what the configuration before leaves: torn down.
        profile, _ = _alternating_configurations(
            device, switch=switch, teardown=switch is Switch.CHANGED_CORES or None
        )
        result = check(profile, base, [Timed(recording)], device, Refinement.EXACT)
        assert result.ok, result.why
    found = search([Timed(recording)], base, device, budget_s=60.0)
    assert any(
        isinstance(e.root, Configuration) and e.root.switch is not None
        for e in found.entries()
    )


@pytest.mark.supported_devices("npu1", "npu2")
def test_teardown_true_and_false_are_bit_identical(device):
    """``Configuration.teardown`` (True or False) is bit-identical to the build's own default.

    Where a full ELF is dispatched: npu1's xclbin per step runs only False
    (``test_a_teardown_on_npu1_is_refused``). ReLU and Tanh each take a
    configuration, so a teardown undoes one at each step.
    """
    base, recording = _alternating_configurations(device)
    for teardown in (True, False) if device.can_dispatch_full_elf else (False,):
        profile, _ = _alternating_configurations(device, teardown=teardown)
        result = check(profile, base, [Timed(recording)], device, Refinement.EXACT)
        assert result.ok, result.why


def test_a_teardown_on_npu1_is_refused():
    """npu1's xclbin per step leaves no configuration for a teardown to undo: fit refuses it before the build does."""
    device = DEVICES["npu1"]()
    profile, recording = _alternating_configurations(device, teardown=True)
    verdict = fit(profile, [Timed(recording)], device)
    assert not verdict.ok and verdict.stage == "analysis"
    assert "no configuration to undo" in (verdict.why or "")


@pytest.mark.parametrize(
    ("device", "switch"),
    [
        *(
            pytest.param(
                name,
                None,
                id=f"device_{name}",
                marks=() if name == "npu2" else unbuilt,
            )
            for name in sorted(DEVICES)
        ),
        # Control packets load only a full ELF's configurations.
        pytest.param("npu2", Switch.CONTROL_PACKETS, id="device_npu2-control_packets"),
    ],
    indirect=["device"],
)
@pytest.mark.supported_devices("npu1", "npu2")
def test_residency_keeps_a_buffer_on_chip_and_is_bit_identical(device, switch):
    """``Configuration.resident`` (weights kept on chip into the next configuration) is bit-identical to reloading them.

    Each configuration is loaded as ``switch`` enters it.
    """
    gemv, silu, mul = gemv_silu_mul(M=256, cols=4, tile=64)
    base = Profile()
    base.add_entry(
        Entry(
            root=Configuration(parts=(Member(type(gemv), {"M": gemv.M, "K": gemv.K}),))
        )
    )
    base.add_entry(
        Entry(root=Configuration(parts=(Member(type(mul), {"size": mul.size}),)))
    )
    profile = Profile()
    profile.add_entry(
        Entry(
            root=Configuration(
                parts=(Member(type(gemv), {"M": gemv.M, "K": gemv.K}),),
                resident=("A",),
                switch=switch,
            )
        )
    )
    profile.add_entry(
        Entry(
            root=Configuration(
                parts=(Member(type(mul), {"size": mul.size}),), switch=switch
            )
        )
    )
    recording = gemv_silu_mul_recording("config_resident", gemv, silu, mul)
    result = check(profile, base, [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.supported_devices("npu2")
@_FULL_ELF
def test_packaging_full_elf_and_xclbin_per_step_are_bit_identical(device):
    """A configuration built as a full ELF and as an xclbin per step are bit-identical."""
    configuration, recording = _alternating_configuration(device)
    full_elf = Profile()
    full_elf.add_entry(Entry(root=configuration))
    full_elf.add_schedule(Schedule(version=recording.version, packaging="full_elf"))
    xclbin = Profile()
    xclbin.add_entry(Entry(root=configuration))
    xclbin.add_schedule(Schedule(version=recording.version, packaging="xclbin"))
    result = check(xclbin, full_elf, [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


def test_a_full_elf_schedule_is_refused_on_npu1():
    """npu1 dispatches no full ELF: a schedule packaging one is refused at the counts."""
    device = DEVICES["npu1"]()
    configuration, recording = _alternating_configuration(device)
    profile = Profile()
    profile.add_entry(Entry(root=configuration))
    profile.add_schedule(Schedule(version=recording.version, packaging="full_elf"))
    verdict = fit(profile, [Timed(recording)], device)
    assert not verdict.ok and verdict.stage == "counts"
    assert "no full-ELF dispatch" in (verdict.why or "")


_CONFIGURATION_PAYS = [
    pytest.param(name, id=f"device_{name}") for name in sorted(DEVICES)
]

# The search on npu2 prices the configuration that pays 21 to 49 s in and
# ends at 41 to 123 s (warm and cold compile caches); with margin.
_CONFIGURATION_BUDGET_S = 300.0


@pytest.mark.extensive
@pytest.mark.parametrize("device", _CONFIGURATION_PAYS, indirect=True)
@pytest.mark.supported_devices("npu1", "npu2")
def test_tuner_keeps_the_configuration_that_pays(device):
    """The tuner, on the pre-norm MLP toy alone, keeps the configuration (narrowed to co-reside) that pays.

    Its two projections share one GEMM array, so its four arrays loaded
    together serve all five steps, where a region holds the GEMM's cores
    once a projection. On the Wide toy a one-column stream region beats
    every configuration, so the search rightly keeps none there.
    """
    recording = toys_schedule.PreNormMLP(512, 1024, device.cols).record(
        x=(256, 512), up=(512, 1024), down=(1024, 512)
    )
    found = search(
        [Timed(recording)], Profile(), device, budget_s=_CONFIGURATION_BUDGET_S
    )
    assert any(isinstance(e.root, Configuration) for e in found.entries())


def test_the_designs_saving_most_switches_are_proposed_first_narrowed_to_co_reside(
    device,
):
    """On the Wide toy, its three designs loaded together save the most switches: the first configuration proposed.

    Narrowed until their cores fit the array, which ``fit`` accepts.
    """
    _, recording = _wide_configuration(device)
    calls = [Timed(recording)]
    first = next(
        edit
        for edit in candidates(calls, Profile(), device)
        if isinstance(edit, AddEntry) and isinstance(edit.entry.root, Configuration)
    )
    parts = first.entry.root.parts
    assert [m.cls for m in parts] == [ReLU, Tanh, Sigmoid]
    assert all(m.tunables["num_aie_columns"] < device.cols for m in parts)
    assert fit(first.apply(Profile()), calls, device).ok


def test_each_array_of_one_shape_is_proposed_by_its_shape(device):
    """The through-memory toy's SiLUs share one shape on arrays of other widths: each configuration proposed names some of the toy's shapes, and fits or is refused."""
    _, recording, _, _ = combination_toy(
        device, HandOff.SPLIT, "through_memory", "memtile", "min", "same", "recorded"
    )
    calls = [Timed(recording)]
    proposed = [
        edit
        for edit in candidates(calls, Profile(), device)
        if isinstance(edit, AddEntry) and isinstance(edit.entry.root, Configuration)
    ]
    assert proposed
    shapes = [member(step.op) for step in recording.steps]
    for edit in proposed:
        parts = edit.entry.root.parts
        assert parts and all(part in shapes for part in parts)
        fit(edit.apply(Profile()), calls, device)


def test_a_configuration_over_the_arrays_cores_is_refused(device):
    """The Wide toy's six cores a column, over the array's, are refused by counts before any build."""
    configuration, recording = _wide_configuration(device)
    # Three distinct arrays (ReLU, Tanh, Sigmoid), each two cores a column
    # (two channels) at every column: more than the array's cores.
    model = get_target_model(device.resolve())
    cores = model.columns() * sum(
        model.is_core_tile(0, row) for row in range(model.rows())
    )
    assert 3 * device.cols * 2 > cores
    profile = Profile()
    profile.add_entry(Entry(root=configuration))
    result = fit(profile, [Timed(recording)], device)
    assert not result.ok
    assert result.stage == "counts"
    assert "cores" in (result.why or "")


def test_members_running_at_once_sharing_written_data_is_refused(device):
    """Two members of one configuration sharing written data while run at once (``Configuration.concurrent``) is refused before any build."""
    gemv, silu, mul = gemv_silu_mul(M=256, cols=2, tile=64)
    members = (
        Member(type(gemv), {"M": gemv.M, "K": gemv.K}),
        Member(type(silu), {"size": silu.size}),
    )
    # An edge between concurrent members: they are not independent, so
    # running them "at once" with no edge (PACK's rule) is a hazard.
    configuration = Configuration(parts=members, concurrent=1)
    recording = gemv_silu_mul_recording("config_shared_concurrent", gemv, silu, mul)
    profile = Profile()
    profile.add_entry(Entry(root=configuration))
    profile.add_entry(
        Entry(
            root=Region(
                parts=members,
                edges=(CompositionEdge(0, "C", 1, "x", kind=EdgeKind.STAGED),),
            )
        )
    )
    result = fit(profile, [Timed(recording)], device)
    assert not result.ok
    assert result.stage == "analysis"
    assert "independent" in (result.why or "") or "shared" in (result.why or "")


def test_a_member_given_more_columns_than_its_configuration_is_refused(device):
    """A configuration at a partial width narrows its members to fit; one given a wider width itself is refused by counts, before any build."""
    gemv, silu, mul = gemv_silu_mul(M=256, cols=4, tile=64)
    profile = Profile()
    profile.add_entry(
        Entry(
            root=Configuration(
                parts=(
                    Member(
                        type(gemv), {"M": gemv.M, "K": gemv.K}, {"num_aie_columns": 4}
                    ),
                ),
                columns=2,
            )
        )
    )
    recording = gemv_silu_mul_recording("config_member_too_wide", gemv, silu, mul)
    result = fit(profile, [Timed(recording)], device)
    assert not result.ok
    assert result.stage == "counts"
    assert "columns" in (result.why or "")


def test_a_part_whose_regions_choose_two_runtime_plans_is_refused(device):
    """A configuration's part nesting ``mul`` beside ``add -> norm``, each region choosing its own tasks in flight, is refused.

    One region of steps runs one plan.
    """
    recording, _ = toys_edges.chain()
    add, norm, mul = (step.op for step in recording.steps)
    part = Region(
        (
            Region(
                (member(add), member(norm)),
                (CompositionEdge(0, "y", 1, "x"),),
                runtime=RuntimePlan(in_flight=1),
            ),
            Region((member(mul),), runtime=RuntimePlan(in_flight=2)),
        )
    )
    profile = Profile()
    profile.add_entry(Entry(root=Configuration(parts=(part,))))
    result = fit(profile, [Timed(recording)], device)
    assert not result.ok
    assert result.stage == "analysis"
    assert "one region of steps runs one plan" in (result.why or "")


def _kept_through_a_teardown(gemv, mul) -> Profile:
    """Return GEMV's configuration keeping ``A`` on chip and torn down after use, then the multiply's."""
    profile = Profile()
    profile.add_entry(
        Entry(
            root=Configuration(
                parts=(Member(type(gemv), {"M": gemv.M, "K": gemv.K}),),
                teardown=True,
                resident=("A",),
            )
        )
    )
    profile.add_entry(
        Entry(root=Configuration(parts=(Member(type(mul), {"size": mul.size}),)))
    )
    return profile


@pytest.mark.parametrize(
    "device", [pytest.param("npu1", id="device_npu1")], indirect=True
)
def test_residency_across_a_teardown_is_refused(device):
    """A buffer named resident into a configuration torn down before it is refused before any build, where the device's reset clears data memory (npu1)."""
    gemv, silu, mul = gemv_silu_mul(M=256, cols=4, tile=64)
    recording = gemv_silu_mul_recording("config_resident_teardown", gemv, silu, mul)
    result = fit(_kept_through_a_teardown(gemv, mul), [Timed(recording)], device)
    assert not result.ok
    assert result.stage == "analysis"
    assert "teardown" in (result.why or "")


def _gemv_kept_through_a_teardown(name: str):
    """Return a GEMV alone, its configuration torn down after use keeping ``A`` on chip, as a recording and a profile."""
    gemv, _, _ = gemv_silu_mul(M=256, cols=4, tile=64)
    recording = Recording.of_steps(
        name, sequences.steps((gemv, "A", "B", "out")), ["A", "B"], ["out"]
    )
    profile = Profile()
    profile.add_entry(
        Entry(
            root=Configuration(
                parts=(Member(type(gemv), {"M": gemv.M, "K": gemv.K}),),
                teardown=True,
                resident=("A",),
            )
        )
    )
    return recording, profile


@_FULL_ELF
def test_residency_across_a_teardown_fits_where_the_reset_keeps_data(device):
    """npu2's reset keeps data memory (its target model's ``reset_keeps_data_memory``): a buffer kept on chip in a configuration marked torn down fits, its image one configuration that tears none down between."""
    recording, profile = _gemv_kept_through_a_teardown("config_resident_teardown")
    result = fit(profile, [Timed(recording)], device)
    assert result.ok, result.why


@_FULL_ELF
@pytest.mark.parametrize("torn_by", ["its_own", "another"])
def test_residency_in_an_image_torn_down_between_configurations_waits(torn_by, device):
    """A buffer kept on chip in an image torn down between its configurations, its own configuration or another asking: fit waits, naming it, as the build runs it wrong.

    The image tears every configuration down where any asks (``packaged``).
    """
    gemv, silu, mul = gemv_silu_mul(M=256, cols=4, tile=64)
    recording = gemv_silu_mul_recording("config_resident_teardown", gemv, silu, mul)
    own = torn_by == "its_own"
    profile = Profile()
    profile.add_entry(
        Entry(
            root=Configuration(
                parts=(Member(type(gemv), {"M": gemv.M, "K": gemv.K}),),
                teardown=True if own else None,
                resident=("A",),
            )
        )
    )
    profile.add_entry(
        Entry(
            root=Configuration(
                parts=(Member(type(mul), {"size": mul.size}),),
                teardown=None if own else True,
            )
        )
    )
    with pytest.raises(
        NotImplementedError, match="torn down between its configurations"
    ):
        fit(profile, [Timed(recording)], device)


@_FULL_ELF
@pytest.mark.supported_devices("npu2")
def test_residency_through_a_teardown_is_bit_identical(device):
    """GEMV's ``A`` kept on chip in its configuration marked torn down, its image one configuration, is bit-identical to reloading it."""
    recording, kept = _gemv_kept_through_a_teardown("config_resident_teardown")
    result = check(kept, Profile(), [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


def _kept_on_chip(gemv, mul, buffer="A", tunables=None) -> Profile:
    """Return GEMV's configuration keeping ``buffer`` on chip, then the multiply's."""
    profile = Profile()
    profile.add_entry(
        Entry(
            root=Configuration(
                parts=(Member(type(gemv), {"M": gemv.M, "K": gemv.K}, tunables),),
                resident=(buffer,),
            )
        )
    )
    profile.add_entry(
        Entry(root=Configuration(parts=(Member(type(mul), {"size": mul.size}),)))
    )
    return profile


@_FULL_ELF
def test_a_buffer_kept_on_chip_is_filled_before_its_reader_each_command(device):
    """GEMV's ``A`` kept on chip: memtiles send its lanes, which a configuration of its own fills first in each command, and GEMV's sequence fills no ``A``.

    GEMV reads ``A`` alone on its lanes once B is a stream of its own
    (``feed_b``, ``GEMV.resident_settings``).
    """
    gemv, silu, mul = gemv_silu_mul(M=256, cols=4, tile=64)
    recording = gemv_silu_mul_recording("config_kept", gemv, silu, mul)
    with aie_utils.set_current_device(device):
        applied, fused, packing = apply_profile(
            recording, _kept_on_chip(gemv, mul), device
        )
        composition = Composition(
            Image(applied, FullELF(packing=packing), fusions=fused).prepare()
        )
        text = composition.text()
    reader = applied.steps[0].op
    assert reader.feed_b
    ((name, symbol, counts, columns),) = reader.resident
    assert (name, counts) == ("A", (16384,) * 4) and symbol.startswith("kept_A_")
    # Each 32 KiB lane on its own column's memtile.
    assert columns == (0, 1, 2, 3)
    configured = re.findall(r"aiex\.configure @(\w+)", text)
    assert configured[:2] == [Composition.kept_device, composition.steps[0][0]]
    assert f"@{symbol}_3" in text and "@A_0" not in text
    # The fill writes each lane on the memtile its reader sends from.
    memtiles = {
        device: re.findall(r"logical_tile<MemTile>\((\d+), (\d+)\)", block)
        for device, block in re.findall(
            r"(?ms)^  aie\.device\(\w+\) @(\w+) \{(.*?)^  \}", text
        )
    }
    pinned_at = {(str(c), "1") for c in columns}
    assert set(memtiles[Composition.kept_device]) == pinned_at
    assert set(memtiles[composition.steps[0][0]]) == pinned_at


@pytest.mark.parametrize("entered", [False, True], ids=["alone", "configured"])
def test_a_configuration_needing_a_kept_lanes_memtile_is_refused_beside_it(entered):
    """GEMV keeps A's 384 KiB lane on npu2's one memtile; a Copy keeping nothing needs 256 KiB there: fit refuses it, as the build's allocator would.

    Every configuration holds each kept lane it does not read (``compose.hold``),
    so the Copy's pool meets the lane's bytes in fit too, whether it is a
    configuration of its own or one an entry names.
    """
    npu2 = from_name("npu2", n_cols=1)
    gemv = GEMV(
        M=768,
        K=256,
        tile_size_input=4,
        tile_size_output=64,
        num_aie_columns=1,
        feed_b=True,
    )
    copy = Copy(input_buffer_size=1 << 18, tile_size=1 << 17)
    recording = Recording.of_steps(
        "config_kept_beside",
        sequences.steps((gemv, "A", "B", "C"), (copy, "D", "E")),
        ["A", "B", "D"],
        ["C", "E"],
    )
    profile = Profile()
    profile.add_entry(Entry(Configuration(parts=(member(gemv),), resident=("A",))))
    if entered:
        profile.add_entry(Entry(Configuration(parts=(member(copy),))))
    # The sequential placer's verdict alone: the others are not built.
    result = fit(profile, [Timed(recording)], npu2, placements=("sequential",))
    assert not result.ok and result.stage == "placer"
    assert "could not place buffers" in (result.why or "")
    roomy = Copy(input_buffer_size=1 << 18, tile_size=1 << 16)
    recording = Recording.of_steps(
        "config_kept_beside_roomy",
        sequences.steps((gemv, "A", "B", "C"), (roomy, "D", "E")),
        ["A", "B", "D"],
        ["C", "E"],
    )
    assert fit(profile, [Timed(recording)], npu2, placements=("sequential",)).ok


def test_a_staged_edge_is_held_in_what_a_kept_lane_leaves_of_its_memtile():
    """GEMV keeps A's 384 KiB lane on npu2's one memtile; a staged edge 17 objects of 8 KiB deep is past the 128 KiB left beside it.

    SiLU's 8 KiB objects restaged into Tanh's 4 KiB ones are held on the
    memtile; without the lane the same edge fits, placer and all.
    """
    npu2 = from_name("npu2", n_cols=1)
    gemv = GEMV(
        M=768,
        K=256,
        tile_size_input=4,
        tile_size_output=64,
        num_aie_columns=1,
        feed_b=True,
    )
    first = SiLU(size=1 << 16, tile_size=1 << 12, num_aie_columns=1)
    second = Tanh(size=1 << 16, tile_size=1 << 11, num_aie_columns=1)
    recording = Recording.of_steps(
        "staged_beside_kept",
        sequences.steps((gemv, "A", "B", "C"), (first, "D", "H"), (second, "H", "E")),
        ["A", "B", "D"],
        ["C", "E"],
    )
    staged = Entry(
        Region(
            parts=(member(first), member(second)),
            edges=(CompositionEdge(0, "y", 1, "x", kind=EdgeKind.STAGED, depth=17),),
        )
    )
    alone = Profile()
    alone.add_entry(staged)
    result = fit(alone, [Timed(recording)], npu2, placements=("sequential",))
    assert result.ok, result.why
    beside = Profile()
    beside.add_entry(Entry(Configuration(parts=(member(gemv),), resident=("A",))))
    beside.add_entry(staged)
    result = fit(beside, [Timed(recording)], npu2, placements=("sequential",))
    assert not result.ok and result.stage == "counts"
    assert "a memtile beside the lanes kept on chip holds 131072" in (result.why or "")


def test_kept_lanes_spread_one_to_a_column_and_share_only_where_they_must():
    """``pinned`` puts each lane on its own column's memtile, or the one with the most room, and packs only where spreading cannot hold them.

    A GEMV's four lanes take a column each; three buffers' four lanes take
    a memtile each. Eight 256 KiB lanes and four of 300 KiB on npu2's eight
    memtiles do not spread one to a memtile: the 300s keep their columns
    and the 256s pair on the others. Five 300s leave room for only six
    256s; a memtile sends one configuration as many lanes as it has
    channels; each lane counts at its aligned size; and a search no
    assignment ends returns at once. A buffer's two 300 KiB lanes and one
    of 100 KiB on two columns: the 300s take a column each, though the
    first's own column is the last.
    """
    npu2 = from_name("npu2", n_cols=8)
    four = from_name("npu2", n_cols=4)
    two = from_name("npu2", n_cols=2)
    one = from_name("npu2", n_cols=1)
    model = get_target_model(npu2.resolve())
    assert pinned({"A": [32 << 10] * 4}, four) == {"A": (0, 1, 2, 3)}
    pins = pinned({"v": [256 << 10, 256 << 10, 64 << 10], "w": [384 << 10]}, four)
    assert sorted(c for columns in pins.values() for c in columns) == [0, 1, 2, 3]
    lanes = {"a": [256 << 10] * 8, "b": [300 << 10] * 4}
    pins = pinned(lanes, npu2)
    held = Counter()
    for root, columns in pins.items():
        for k, column in enumerate(columns):
            held[column] += lanes[root][k]
    assert pins["b"] == (0, 1, 2, 3)
    assert max(held.values()) <= model.get_mem_tile_size()
    assert pinned({"A": [1024] * 4, "B": [1024] * 4}, one, [{"A"}, {"B"}])
    assert pinned({"A": [(256 << 10) - 64, (256 << 10) + 64]}, one)
    _, *wide = pinned({"B": [100 << 10, 300 << 10, 300 << 10]}, two)["B"]
    assert sorted(wide) == [0, 1]
    tight = {f"b{j}": [(175 + j * 7 % 16) << 10] for j in range(17)}
    # Near full, many lanes of few sizes: a buffer's lanes searched in one
    # order pin at once; past its steps, the search waits.
    many = {
        f"w{j}": [kib << 10] * n
        for j, (n, kib) in enumerate(
            [(2, 170), (8, 108), (8, 167), (4, 73), (8, 114), (2, 146)]
        )
    }
    assert sorted(len(columns) for columns in pinned(many, npu2).values()) == [
        2,
        2,
        4,
        8,
        8,
        8,
    ]
    rng = random.Random(4)
    sizes = [rng.uniform(0.5, 1.5) for _ in range(24)]
    full = {
        f"b{j}": [int(r * 0.97 * (512 << 10) * 8 / sum(sizes)) // 64 * 64]
        for j, r in enumerate(sizes)
    }
    with pytest.raises(NotImplementedError, match="not searched further yet"):
        pinned(full, npu2)
    for refused, device, together in (
        ({"a": [256 << 10] * 8, "b": [300 << 10] * 5}, npu2, ()),
        ({"A": [1024] * 4, "B": [1024] * 4}, one, [{"A", "B"}]),
        ({"A": [(256 << 10) - 32, (256 << 10) + 32]}, one, ()),
        (tight, npu2, ()),
    ):
        with pytest.raises(NoMemtileHolds, match="no memtile assignment holds"):
            pinned(refused, device, together)


def test_lanes_sharing_a_memtile_fill_over_one_route():
    """Two GEMVs on npu2's one column each keep a 128 KiB ``A``, read by configurations of their own: both on its memtile, filled over one route.

    The lanes fill in turn. Each configuration reads one lane, well within the memtile's sending
    channels, so fit admits it.
    """
    npu2 = from_name("npu2", n_cols=1)
    tall, wide = (
        GEMV(
            M=m,
            K=k,
            tile_size_input=4,
            tile_size_output=64,
            num_aie_columns=1,
            feed_b=True,
        )
        for m, k in ((256, 256), (128, 512))
    )
    recording = Recording.of_steps(
        "config_kept_shared_memtile",
        sequences.steps((tall, "A", "B", "C"), (wide, "D", "E", "F")),
        ["A", "B", "D", "E"],
        ["C", "F"],
    )
    profile = Profile()
    for op, kept in ((tall, "A"), (wide, "D")):
        profile.add_entry(Entry(Configuration(parts=(member(op),), resident=(kept,))))
    assert fit(profile, [Timed(recording)], npu2, placements=("sequential",)).ok
    with aie_utils.set_current_device(npu2):
        applied, fused, packing = apply_profile(recording, profile, npu2)
        text = Composition(
            Image(applied, FullELF(packing=packing), fusions=fused).prepare()
        ).text()
    assert [s.op.resident[0][3] for s in applied.steps] == [(0,), (0,)]
    (fill,) = re.findall(
        rf"(?ms)^  aie\.device\(\w+\) @{Composition.kept_device} \{{(.*?)^  \}}",
        text,
    )
    assert len(re.findall(r"aie\.route from", fill)) == 1
    assert len(re.findall(r"_fill = aie\.buffer", fill)) == 2


def _kept_gemvs(sharing: str) -> tuple[Recording, Profile, Profile]:
    """Return GEMVs keeping their ``A`` on npu2's memtiles, more lanes than memtiles, with the profile keeping them and one reading them from host memory.

    ``"runtimes"``: two 8-column GEMVs, a lane of each on every memtile,
    their two fills over each memtile's route. ``"lanes"``: one GEMV on 7
    columns x 2 channels, two of its 14 lanes on each of six memtiles, one
    fill over each route.
    """
    if sharing == "runtimes":
        ops = [
            GEMV(
                M=512,
                K=k,
                tile_size_input=4,
                tile_size_output=64,
                num_aie_columns=8,
                feed_b=True,
            )
            for k in (512, 256)
        ]
        steps = sequences.steps((ops[0], "A", "B", "C"), (ops[1], "D", "E", "F"))
        recording = Recording.of_steps(
            "config_kept_runtimes", steps, ["A", "B", "D", "E"], ["C", "F"]
        )
        kept = ("A", "D")
    else:
        ops = [
            GEMV(
                M=896,
                K=256,
                tile_size_input=4,
                tile_size_output=64,
                num_aie_columns=7,
                num_channels=2,
                feed_b=True,
            )
        ]
        steps = sequences.steps((ops[0], "A", "B", "C"))
        recording = Recording.of_steps("config_kept_lanes", steps, ["A", "B"], ["C"])
        kept = ("A",)
    profile, base = Profile(), Profile()
    for op, buffer in zip(ops, kept, strict=True):
        profile.add_entry(Entry(Configuration(parts=(member(op),), resident=(buffer,))))
        base.add_entry(Entry(Configuration(parts=(member(op),))))
    return recording, profile, base


@_FULL_ELF
@pytest.mark.parametrize(
    ("sharing", "stashes", "runtimes"), [("runtimes", 16, 2), ("lanes", 14, 1)]
)
def test_lanes_past_the_memtiles_share_each_memtiles_one_route(
    sharing, stashes, runtimes, device
):
    """More lanes kept than memtiles: each memtile's lanes fill over its one route, from one fill per buffer."""
    recording, profile, _ = _kept_gemvs(sharing)
    assert fit(profile, [Timed(recording)], device).ok
    with aie_utils.set_current_device(device):
        applied, fused, packing = apply_profile(recording, profile, device)
        text = Composition(
            Image(applied, FullELF(packing=packing), fusions=fused).prepare()
        ).text()
    (fill,) = re.findall(
        rf"(?ms)^  aie\.device\(\w+\) @{Composition.kept_device} \{{(.*?)^  \}}",
        text,
    )
    assert len(re.findall(r"aie\.route from", fill)) == device.cols
    assert len(re.findall(r"_fill = aie\.buffer", fill)) == stashes
    assert len(re.findall(r"aie\.runtime_sequence", fill)) == runtimes


@_FULL_ELF
@pytest.mark.parametrize("sharing", ["runtimes", "lanes"])
@pytest.mark.supported_devices("npu2")
def test_lanes_sharing_a_route_are_bit_identical(sharing, device):
    """GEMVs keeping more lanes of ``A`` than npu2 has memtiles are bit-identical to reading ``A`` from host memory."""
    recording, profile, base = _kept_gemvs(sharing)
    result = check(profile, base, [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


def test_lanes_no_memtile_assignment_holds_are_refused_by_fit_and_the_build():
    """Two GEMVs each keep their own 384 KiB ``A`` on npu2's one memtile: fit refuses at the counts, and the build raises, alike."""
    npu2 = from_name("npu2", n_cols=1)
    tall = GEMV(M=768, K=256, tile_size_input=4, tile_size_output=64, num_aie_columns=1)
    wide = GEMV(M=256, K=768, tile_size_input=4, tile_size_output=64, num_aie_columns=1)
    recording = Recording.of_steps(
        "config_kept_unpinned",
        sequences.steps((tall, "A", "B", "C"), (wide, "D", "E", "F")),
        ["A", "B", "D", "E"],
        ["C", "F"],
    )
    profile = Profile()
    for op, kept in ((tall, "A"), (wide, "D")):
        profile.add_entry(Entry(Configuration(parts=(member(op),), resident=(kept,))))
    result = fit(profile, [Timed(recording)], npu2)
    assert not result.ok and result.stage == "counts"
    assert "no memtile assignment holds" in (result.why or "")
    with aie_utils.set_current_device(npu2):
        with pytest.raises(NoMemtileHolds, match="no memtile assignment holds"):
            apply_profile(recording, profile, npu2)


@_FULL_ELF
def test_a_kept_lane_past_a_memtile_counts_its_stream_and_is_refused(device):
    """A batched GEMV kept on chip holds its lane's four batches' stream, 1 MiB, past a 512 KiB memtile: refused by the counts.

    It re-sends its matrix every batch, though its share of ``A`` is 256 KiB.
    """
    gemv = GEMV(
        M=1024,
        K=1024,
        tile_size_input=4,
        tile_size_output=128,
        num_aie_columns=8,
        num_batches=4,
        repeat=4,
    )
    recording = Recording.of_steps(
        "config_kept_batched", sequences.steps((gemv, "A", "B", "C")), ["A", "B"], ["C"]
    )
    profile = Profile()
    profile.add_entry(Entry(Configuration(parts=(member(gemv),), resident=("A",))))
    result = fit(profile, [Timed(recording)], device)
    assert not result.ok and result.stage == "counts"
    assert "no memtile assignment holds" in (result.why or "")
    assert "the largest 1048576" in (result.why or "")


def test_a_resident_configuration_member_s_coding_tunable_is_left_at_its_recorded_value():
    """A kept ``A`` whose member sets ``coded_a`` true, the ``GEMV`` recorded plain, is pinned at its plain, larger bytes.

    Coding is decided per array before the search: a configuration member, as
    a region member's (``Region.step_tunables``), leaves it at its recorded
    value. The member's coded bytes (487424) would fit npu2's one 512 KiB
    memtile; its plain, recorded bytes (557056) do not, so fit refuses it the
    same as an unset member's.
    """
    npu2 = from_name("npu2", n_cols=1)
    gemv = GEMV(
        M=1088, K=256, tile_size_input=4, tile_size_output=1088, num_aie_columns=1
    )
    recording = Recording.of_steps(
        "config_resident_coded",
        sequences.steps((gemv, "A", "B", "C")),
        ["A", "B"],
        ["C"],
    )
    profile = Profile()
    profile.add_entry(
        Entry(
            Configuration(
                parts=(dataclasses.replace(member(gemv), tunables={"coded_a": True}),),
                resident=("A",),
            )
        )
    )
    result = fit(profile, [Timed(recording)], npu2, placements=("sequential",))
    assert not result.ok and result.stage == "counts"
    assert "no memtile assignment holds" in (result.why or "")


def test_a_packed_region_member_s_coding_tunable_is_left_at_its_recorded_value():
    """A packing's region member setting ``coded_a`` illegal for its real ``K`` does not stop ``candidates`` proposing it.

    ``K`` (224) is not a multiple of 64, illegal for ``coded_a=True``: resolving
    the member's raw tunable would raise, silently dropping the whole packing
    candidate. Left at its recorded (plain, legal) value, as a region member's
    (``Region.step_tunables``), it resolves and prices the plain array's cores,
    so the packing is still proposed.
    """
    npu2 = from_name("npu2", n_cols=4)
    with aie_utils.set_current_device(npu2):
        gemv = GEMV(
            M=256, K=224, tile_size_input=4, tile_size_output=64, num_aie_columns=4
        )
        silu = SiLU(size=256, tile_size=64, num_aie_columns=4)
        mul = ElementwiseMul(size=256, tile_size=64, num_aie_columns=4)
        coded = dataclasses.replace(member(gemv), tunables={"coded_a": True})
        region = Region(
            parts=(coded, member(silu)),
            edges=(CompositionEdge(0, "C", 1, "x", kind=EdgeKind.STREAM),),
        )
        entry = Entry(Configuration(parts=(region, member(mul))))
        recording = gemv_silu_mul_recording("config_region_coded", gemv, silu, mul)
        calls = [Timed(recording)]
        reached = Profile()
        reached.add_entry(Entry(region))
        assert any(
            isinstance(edit, AddEntry) and edit.entry == entry
            for edit in candidates(calls, reached, npu2)
        )


def test_a_narrowed_configuration_member_s_coding_tunable_is_left_at_its_recorded_value():
    """A member of a configuration narrowed to 2 columns setting ``coded_a`` illegal for its ``K`` (224) is narrowed, fitted and built as at its recorded plain value."""
    npu2 = from_name("npu2", n_cols=4)
    with aie_utils.set_current_device(npu2):
        gemv = GEMV(
            M=256, K=224, tile_size_input=4, tile_size_output=64, num_aie_columns=4
        )
        mul = ElementwiseMul(size=256, tile_size=64, num_aie_columns=4)
        recording = Recording.of_steps(
            "narrowed_coded",
            sequences.steps((gemv, "A", "B", "C"), (mul, "C", "u", "out")),
            ["A", "B", "u"],
            ["out"],
        )
        verdicts, built = [], []
        for tunables in ({"coded_a": True}, None):
            part = dataclasses.replace(member(gemv), tunables=tunables)
            profile = Profile()
            profile.add_entry(
                Entry(Configuration(parts=(part, member(mul)), columns=2))
            )
            verdicts.append(
                fit(profile, [Timed(recording)], npu2, placements=("sequential",)).ok
            )
            graph, _, _ = apply_profile(recording, profile, npu2)
            built.append(
                [
                    (vars(s.op).get("num_aie_columns"), vars(s.op).get("coded_a"))
                    for s in graph.steps
                ]
            )
    assert verdicts == [True, True]
    assert built[0] == built[1] == [(2, False), (2, None)]


def test_a_concurrent_configuration_member_s_coding_tunable_is_left_at_its_recorded_value():
    """Two GEMVs (``K`` 224) as configurations running at once, one member setting ``coded_a`` illegal for its ``K``: fitted and built as at its recorded plain value."""
    npu2 = from_name("npu2", n_cols=4)
    with aie_utils.set_current_device(npu2):
        gemvs = [
            GEMV(
                M=256, K=224, tile_size_input=4, tile_size_output=64, num_aie_columns=2
            )
            for _ in range(2)
        ]
        recording = Recording.of_steps(
            "concurrent_coded",
            sequences.steps((gemvs[0], "A0", "B0", "C0"), (gemvs[1], "A1", "B1", "C1")),
            ["A0", "B0", "A1", "B1"],
            ["C0", "C1"],
        )
        verdicts, built = [], []
        for tunables in ({"coded_a": True}, None):
            first = dataclasses.replace(member(gemvs[0]), tunables=tunables)
            profile = Profile()
            profile.add_entry(Entry(Configuration(parts=(first,), concurrent=1)))
            profile.add_entry(
                Entry(Configuration(parts=(member(gemvs[1]),), concurrent=1))
            )
            verdicts.append(
                fit(profile, [Timed(recording)], npu2, placements=("sequential",)).ok
            )
            graph, _, _ = apply_profile(recording, profile, npu2)
            built.append([vars(s.op).get("coded_a") for s in graph.steps])
    assert verdicts == [True, True]
    assert built[0] == built[1] == [False, False]


@_FULL_ELF
def test_buffers_whose_names_spell_one_symbol_are_kept_apart(device):
    """``a.b`` and ``a_b``, spelled alike as symbols, keep each its own resident data."""
    gemv = GEMV(M=256, K=256, tile_size_input=4, tile_size_output=64, feed_b=True)
    with aie_utils.set_current_device(device):
        op = gemv.resolved(device)
        dotted, underscored = (
            kept_on_chip(op, {"A": root}).resident[0][1] for root in ("a.b", "a_b")
        )
    assert dotted != underscored


@_FULL_ELF
def test_a_buffer_kept_on_chip_whose_readers_lanes_carry_another_waits(device):
    """GEMV given ``feed_b=False`` sends B's head on A's lanes, which keeping ``A`` on chip would freeze: fit waits."""
    gemv, silu, mul = gemv_silu_mul(M=256, cols=4, tile=64)
    recording = gemv_silu_mul_recording("config_kept_mixed", gemv, silu, mul)
    profile = _kept_on_chip(gemv, mul, tunables={"feed_b": False})
    with pytest.raises(NotImplementedError, match="its lanes also carry B"):
        fit(profile, [Timed(recording)], device)


@_FULL_ELF
def test_a_buffer_kept_on_chip_that_a_step_writes_waits(device):
    """GEMV's output kept on chip, a buffer a step writes (a state's or a carry's kind), is not built: fit waits."""
    gemv, silu, mul = gemv_silu_mul(M=256, cols=4, tile=64)
    recording = gemv_silu_mul_recording("config_kept_written", gemv, silu, mul)
    with pytest.raises(NotImplementedError, match="mid1, which step 0 writes"):
        fit(_kept_on_chip(gemv, mul, buffer="mid1"), [Timed(recording)], device)


def _kept_edits(calls, profile, device) -> list[ConfigureEntries]:
    """Return the edits ``candidates`` yields keeping a buffer on chip."""
    return [
        edit
        for edit in candidates(calls, profile, device)
        if isinstance(edit, ConfigureEntries) and edit.field == "resident"
    ]


class _Projection(iron.Graph):
    """One held weight's GEMV: what a decode step's projection reads each call."""

    def __init__(self, M: int, K: int):
        self.w = iron.param(small_integer_weight((M, K), 0))

    def body(self, x):
        return GEMV.step(self.w, x, tile_size_input=4, tile_size_output=64)


@_FULL_ELF
@pytest.mark.supported_devices("npu2")
def test_a_weight_kept_on_chip_over_a_commands_calls_is_bit_identical(device):
    """A weight kept on chip, filled once a command of two calls, is bit-identical to each call reading it from DDR."""
    recording = _Projection(256, 256).record(x=(256,))
    (weight,) = (h.name for _, h in recording.weights.values())
    profiles = []
    for resident in ((), (weight,)):
        profile = Profile()
        profile.add_entry(
            Entry(
                Configuration(parts=(member(recording.steps[0].op),), resident=resident)
            )
        )
        profile.add_schedule(Schedule(version=recording.version, calls_per_command=2))
        profiles.append(profile)
    base, kept = profiles
    result = check(kept, base, [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.parametrize(
    "device", [pytest.param("npu1", id="device_npu1")], indirect=True
)
def test_a_buffer_kept_on_chip_where_the_reset_clears_data_memory_waits(device):
    """npu1's reset clears data memory (its target model's ``reset_keeps_data_memory``): keeping ``A`` on chip waits."""
    gemv, silu, mul = gemv_silu_mul(M=256, cols=4, tile=64)
    recording = gemv_silu_mul_recording("config_kept_npu1", gemv, silu, mul)
    with pytest.raises(NotImplementedError, match="whose reset clears data memory"):
        fit(_kept_on_chip(gemv, mul), [Timed(recording)], device)


@_FULL_ELF
def test_a_weight_read_by_each_call_of_a_command_is_proposed_kept_on_chip(device):
    """A weight is proposed kept on chip where a command reads it twice (two calls), and not where once."""
    recording = _Projection(256, 256).record(x=(256,))
    (weight,) = (h.name for _, h in recording.weights.values())
    profile = Profile()
    profile.add_entry(Entry(Configuration(parts=(member(recording.steps[0].op),))))
    calls = [Timed(recording)]
    assert _kept_edits(calls, profile, device) == []
    profile.add_schedule(Schedule(version=recording.version, calls_per_command=2))
    kept = _kept_edits(calls, profile, device)
    assert [edit.value for edit in kept] == [(weight,)]
    assert fit(kept[0].apply(profile), calls, device).ok


@_FULL_ELF
def test_a_buffer_kept_on_chip_on_an_xclbin_per_step_is_refused(device):
    """A configuration keeping a buffer on chip, its version packaged an xclbin per step, is refused before any build: each step loads its own."""
    gemv, silu, mul = gemv_silu_mul(M=256, cols=4, tile=64)
    recording = gemv_silu_mul_recording("config_kept_xclbin", gemv, silu, mul)
    profile = _kept_on_chip(gemv, mul)
    profile.add_schedule(Schedule(version=recording.version, packaging="xclbin"))
    result = fit(profile, [Timed(recording)], device)
    assert not result.ok
    assert result.stage == "analysis"
    assert "each load their own" in (result.why or "")


def test_a_part_runs_after_the_last_step_recorded_of_the_part_before():
    """Crossed pairs nested in one part (``{a, d}`` and ``{b, c}``): the next part waits on ``d``, recorded last, not ``c``, last depth-first."""
    a, d, b, c, e = (
        Member(cls, {"size": 2048}) for cls in (ReLU, Tanh, Sigmoid, ReLU, Tanh)
    )
    crossed = Region(parts=(Region(parts=(a, d)), Region(parts=(b, c))))
    configuration = Configuration(parts=(crossed, e))
    _, turns = in_turn(configuration, (0, 3, 1, 2, 4))
    assert turns == ((1, 4),)
    _, depth_first = in_turn(configuration)
    assert depth_first == ((3, 4),)


def test_overlapping_columns_at_once_is_refused(device):
    """Two configurations claiming overlapping columns while concurrent is refused before any build.

    Each claims three quarters of the array's columns, so the two cannot be
    disjoint, while each member fits its own claim.
    """
    gemv, silu, mul = gemv_silu_mul(M=256, cols=device.cols // 2, tile=64)
    claimed = device.cols * 3 // 4
    left = Configuration(
        parts=(Member(type(gemv), {"M": gemv.M, "K": gemv.K}),),
        columns=claimed,
        concurrent=1,
    )
    right = Configuration(
        parts=(Member(type(mul), {"size": mul.size}),), columns=claimed, concurrent=1
    )
    recording = _independent_pair_recording("config_overlapping_columns", gemv, mul)
    profile = Profile()
    profile.add_entry(Entry(root=left))
    profile.add_entry(Entry(root=right))
    result = fit(profile, [Timed(recording)], device)
    assert not result.ok
    assert result.stage == "placer"
    assert "column" in (result.why or "") or "disjoint" in (result.why or "")


def _phased_on_an_xclbin(name: str) -> tuple[Profile, Recording]:
    """Return a profile running a GEMV into a SiLU a phase later on an xclbin per step, and its recording."""
    gemv, silu, mul = gemv_silu_mul(M=256, cols=4, tile=64)
    region = Region(
        parts=(
            Member(type(gemv), {"M": gemv.M, "K": gemv.K}),
            Member(type(silu), {"size": silu.size}),
        ),
        edges=(CompositionEdge(0, "C", 1, "x", kind=EdgeKind.STAGED),),
        phases=(1,),
    )
    recording = gemv_silu_mul_recording(name, gemv, silu, mul)
    profile = Profile()
    profile.add_entry(Entry(root=region))
    profile.add_schedule(Schedule(version=recording.version, packaging="xclbin"))
    return profile, recording


def test_a_phased_region_on_an_xclbin_fits(device):
    """A phased region named on an xclbin-per-step packaging fits: its phases are the xclbin's entries, dispatched in turn."""
    profile, recording = _phased_on_an_xclbin("config_phased_xclbin")
    result = fit(profile, [Timed(recording)], device)
    assert result.ok, result.why


@pytest.mark.supported_devices("npu2")
def test_a_phased_region_on_an_xclbin_is_bit_identical(device):
    """A phased region on an xclbin per step, a dispatch a phase, is bit-identical to the steps apart."""
    profile, recording = _phased_on_an_xclbin("config_phased_xclbin_check")
    result = check(profile, Profile(), [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


def _fold_beside_a_multiply(device):
    """Return GEMV -> SiLU -> mul's call and the fold of GEMV with SiLU, as ``candidates`` offers it."""
    recording = gemv_silu_mul_recording(
        "fold_then_configure",
        *(op.resolved(device) for op in gemv_silu_mul(256, 1, 64)),
    )
    calls = [Timed(recording)]
    fold = next(
        e
        for e in candidates(calls, Profile(), device)
        if isinstance(e, AddEntry)
        and isinstance(e.entry.root, Region)
        and e.entry.root.workers
        and e.touches == frozenset({0, 1})
    )
    return calls, fold


def test_a_configuration_over_a_kept_fold_names_what_it_folds_into(device):
    """A kept fold runs as the operator it folds into, which a build configures: ``candidates`` offers a configuration naming that operator beside the multiply, touching every step, and it fits and loads both together."""
    calls, fold = _fold_beside_a_multiply(device)
    kept = fold.apply(Profile())
    offer = next(
        e
        for e in candidates(calls, kept, device)
        if isinstance(e, AddEntry)
        and isinstance(e.entry.root, Configuration)
        and len(e.entry.root.steps()) == 2
    )
    assert offer.touches == frozenset({0, 1, 2})
    both = offer.apply(kept)
    assert fit(both, calls, device).ok
    applied = Applied.of(calls[0], both, device)
    assert len(applied.recording.steps) == 2
    assert [len(g) for g in applied.packing.groups] == [2]


def test_a_fold_is_priced_again_with_each_configuration_loading_what_it_folds_into(
    device,
):
    """A fold that does not gain alone may with the configuration its operator loads in (``joined``): each edit adds the fold, then a configuration over the folded recording that takes all its steps, held no worse where either part is."""
    calls, fold = _fold_beside_a_multiply(device)
    edits = joined(fold, Profile(), calls, device)
    assert edits and len(edits) <= JOINED_CONFIGURATIONS
    for edit in edits:
        first, then = edit.entries
        assert first == fold.entry and isinstance(then.root, Configuration)
        assert fold.touches <= edit.touches
        assert edit.refinement is Refinement.EXACT
    assert fit(edits[0].apply(Profile()), calls, device).ok
    # A part held no worse holds the pair no worse: exact would refuse it.
    loose = dataclasses.replace(fold, refinement=Refinement.NO_WORSE)
    assert all(
        e.refinement is Refinement.NO_WORSE
        for e in joined(loose, Profile(), calls, device)
    )


def test_two_kept_configurations_are_offered_merged_in_place_of_both(device):
    """Two kept configurations of other designs, GEMV with SiLU and the multiply alone: ``candidates`` offers them as one, in place of both, which fits and loads all three together."""
    recording = gemv_silu_mul_recording(
        "merged", *(op.resolved(device) for op in gemv_silu_mul(256, 1, 64))
    )
    gemv, silu, mul = (s.op for s in recording.steps)
    first = Entry(Configuration((member(gemv), member(silu))))
    second = Entry(Configuration((member(mul),)))
    profile = Profile()
    profile.add_entry(first)
    profile.add_entry(second)
    calls = [Timed(recording)]
    merge = next(
        e
        for e in candidates(calls, profile, device)
        if isinstance(e, AddEntry) and e.replaces == (first, second)
    )
    assert [m.cls for m in merge.entry.root.steps()] == [
        type(gemv),
        type(silu),
        type(mul),
    ]
    merged = merge.apply(profile)
    assert merged.entries() == [merge.entry]
    assert fit(merged, calls, device).ok
    groups = Applied.of(calls[0], merged, device).packing.groups
    assert [len(g) for g in groups] == [3]


def test_a_member_a_kept_configuration_narrows_is_offered_its_tiles_at_that_width(
    device,
):
    """A GEMV narrowed to one column in a kept configuration: ``candidates`` offers each other setting of its tunables at that width, in place of the entry, the width and the other member kept; the first fits."""
    gemv, silu = GEMV(M=256, K=256), SiLU(size=256)
    recording = Recording.of_steps(
        "retile",
        sequences.steps((gemv, "A", "x", "y"), (silu, "y", "z")),
        ["A", "x"],
        ["z"],
    )
    narrow = dataclasses.replace(member(gemv), tunables={"num_aie_columns": 1})
    entry = Entry(Configuration((narrow, member(silu))))
    profile = Profile()
    profile.add_entry(entry)
    calls = [Timed(recording)]
    retiles = [
        e
        for e in candidates(calls, profile, device)
        if isinstance(e, AddEntry)
        and e.replaces == (entry,)
        and set(e.entry.root.parts[0].tunables) > {"num_aie_columns"}
    ]
    assert retiles
    for e in retiles:
        retiled, kept = e.entry.root.parts
        assert retiled.tunables["num_aie_columns"] == 1 and kept == member(silu)
    assert fit(retiles[0].apply(profile), calls, device).ok


def test_a_configuration_of_every_design_is_one_switch_into_them_all(device):
    """What the cost model is refitted on (``switch_features``): each step on its own, a switch into each design; one configuration of all three, one switch into the same cores, every step packed."""
    recording = gemv_silu_mul_recording(
        "features", *(op.resolved(device) for op in gemv_silu_mul(256, 1, 64))
    )
    gemv, silu, mul = (s.op for s in recording.steps)
    call = Timed(recording)
    alone = switch_features(Applied.of(call, Profile(), device), device)
    profile = Profile()
    profile.add_entry(Entry(Configuration((member(gemv), member(silu), member(mul)))))
    together = switch_features(Applied.of(call, profile, device), device)
    assert (alone["switches"], alone["packed_steps"]) == (3, 0)
    assert (together["switches"], together["packed_steps"]) == (1, 3)
    assert together["switch_cores"] == alone["switch_cores"] > 0
    assert together["dispatches"] <= alone["dispatches"]


def test_retiles_come_by_their_member_s_share_of_the_calls_time(device):
    """GEMV and SiLU each narrowed to one column in a kept configuration: given each shape's share, the retiles of the costlier shape's member come first, the other's after; reversed shares reverse them."""
    gemv, silu = GEMV(M=256, K=256), SiLU(size=256)
    recording = Recording.of_steps(
        "retile_order",
        sequences.steps((gemv, "A", "x", "y"), (silu, "y", "z")),
        ["A", "x"],
        ["z"],
    )
    narrow = {"num_aie_columns": 1}
    entry = Entry(
        Configuration(
            tuple(
                dataclasses.replace(member(op), tunables=narrow) for op in (gemv, silu)
            )
        )
    )
    profile = Profile()
    profile.add_entry(entry)
    calls = [Timed(recording)]
    keys = [Shape(step.op).key for step in recording.steps]
    for costly in (0, 1):
        shares = {key: 0.9 if k == costly else 0.1 for k, key in enumerate(keys)}
        order = [
            e.member
            for e in candidates(calls, profile, device, shares=shares)
            if isinstance(e, Retile)
        ]
        assert set(order) == {0, 1}
        assert order[: order.count(costly)] == [costly] * order.count(costly)


def test_a_region_over_a_kept_configuration_s_steps_is_fitted_at_the_widths_the_build_gives_them(
    npu2,
):
    """SMALL's decode with round 1's kept configuration first, then a region over 15 of its steps naming no tunables.

    The build gives each step the first entry's widths that name it, the
    configuration's 4 columns, so the region takes 50 cores of npu2's 32:
    fit refuses it at the counts, as the placer refuses the build. Without
    the region, the kept profile fits.
    """
    model = small(max_seq_len=4096)
    call = Timed(model.record(**model.shapes()[0]))
    joined = Profile.load(
        Path(llama_model.__file__).with_name("llama_small_take_placement.json")
    )
    verdict = fit(joined, [call], npu2)
    assert not verdict.ok and verdict.stage == "counts"
    assert "take 50 cores" in verdict.why
    kept = joined.copy()
    kept.remove_entry(kept.entries()[-1])
    assert fit(kept, [call], npu2).ok
