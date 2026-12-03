# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Transformation tests for shared persistent state across versions (the KV cache, an SSM state)."""

import re

import aie.utils as aie_utils
import numpy as np
import pytest
from aie.helpers.taplib import TensorAccessPattern

import iron
from iron import Scratchpad
from iron.common.declare import Profile
from iron.common.declare.composition import Entry, Refinement, Region, StateLayout
from iron.common.design.runtime import laid_out
from iron.common.graph.compiled import unbuilt_image
from iron.common.image.compose import Composition
from iron.common.image.packaging import Plan
from iron.operators.copy import Copy
from iron.operators.softmax import Softmax
from iron.tests.support.build import generated_sequence
from iron.tests.support.toys_edges import member
from iron.tests.support.toys_settings import (
    kv_rows,
    mirrored_cache,
    shared_kv_state,
)
from iron.tune.autotune import Timed
from iron.tune.fusions import Applied
from iron.tune.search import (
    LayOutState,
    ScheduleVersion,
    candidates,
    check,
    fit,
    measure,
    search,
)

pytestmark = pytest.mark.usefixtures("device")


def test_a_state_layout_round_trips_and_applies_to_every_version(tmp_path, device):
    """One ``StateLayout`` for the persistent buffer every version that writes or reads it round-trips, and ``candidates`` proposes it.

    The layout reorders ``kv``'s four positions of 64: its elements in runs of
    32, the object every step reading or writing it moves, each run of every
    position together.
    """
    graph = shared_kv_state(tile=32, positions=4)
    prefill = graph.record(x=(256,))
    decode = graph.record(x=(512,))
    assert prefill.residents["kv"] == decode.residents["kv"]
    layout = StateLayout(buffer="kv", order=("position", "element"), tile=(32,))
    assert not layout.kept((4, 64))
    profile = Profile()
    profile.add_state_layout(layout)
    path = tmp_path / "profile.json"
    profile.save(path)
    loaded = Profile.load(path)
    assert loaded.state_layouts() == [layout]
    # Proposed for a profile not holding it yet: one holding it gets the others.
    found_prefill = list(candidates([Timed(prefill)], Profile(), device))
    found_decode = list(candidates([Timed(decode)], Profile(), device))
    assert any(layout in e.apply(Profile()).state_layouts() for e in found_prefill)
    assert any(layout in e.apply(Profile()).state_layouts() for e in found_decode)


@pytest.mark.supported_devices("npu1", "npu2")
def test_the_layout_holds_end_to_end_over_prefill_then_decode(device):
    """A layout that reorders the state is bit-identical to the untuned build over one real prefill-then-decode call sequence, state carried between them.

    ``check`` takes the graph's calls in order, state carried between them, so the real
    two-version graph's prefill call and its decode call are held to the untuned build in
    one end-to-end check rather than apart. ``kv``'s four positions of 64 lie
    in runs of 32 elements, each run of every position together, not as recorded.
    """
    graph = shared_kv_state(tile=32, positions=4)
    prefill = graph.record(x=(256,))
    decode = graph.record(x=(512,))
    layout = StateLayout(buffer="kv", order=("position", "element"), tile=(32,))
    assert not layout.kept((4, 64))
    base = Profile()
    tuned = Profile()
    tuned.add_state_layout(layout)
    result = check(
        tuned,
        base,
        [Timed(prefill), Timed(decode)],
        device,
        refinement=Refinement.EXACT,
    )
    assert result.ok, result.why


@pytest.mark.extensive
@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="candidates does not propose state layouts yet",
)
@pytest.mark.supported_devices("npu1", "npu2")
def test_the_tuner_prices_both_versions_jointly_and_keeps_one_layout_for_both(device):
    """The tuner, searching over the prefill and decode calls together, keeps one ``StateLayout`` for ``kv``.

    The joint search serves both versions, no worse than where it started.
    ``kv`` holds four positions, so a layout can reorder it.
    """
    graph = shared_kv_state(tile=32, positions=4)
    prefill = graph.record(x=(256,))
    decode = graph.record(x=(512,))
    start = Profile()
    calls = [Timed(prefill), Timed(decode)]
    tuned = search(calls, start, device, budget_s=5.0)
    kv_layouts = [layout for layout in tuned.state_layouts() if layout.buffer == "kv"]
    assert len(kv_layouts) == 1
    assert check(tuned, start, calls, device, refinement=Refinement.NO_WORSE).ok
    assert measure(tuned, start, calls, device).ratio < 1.05


def test_a_layout_is_proposed_once_for_both_versions_and_fits_both(device):
    """Over prefill and decode together, ``candidates`` proposes each layout reordering ``kv`` once, one for both versions, and each fits both."""
    graph = shared_kv_state(tile=32, positions=4)
    calls = [Timed(graph.record(x=(256,))), Timed(graph.record(x=(512,)))]
    proposed = [
        edit
        for edit in candidates(calls, Profile(), device)
        if isinstance(edit, LayOutState)
    ]
    layouts = [edit.layout for edit in proposed]
    assert layouts and all(layout.buffer == "kv" for layout in layouts)
    assert len(set(layouts)) == len(layouts)
    for edit in proposed:
        assert fit(edit.apply(Profile()), calls, device).ok


def test_a_layout_is_proposed_before_the_schedules(device):
    """``candidates`` yields each layout reordering ``kv`` before any schedule edit, so a search's budget reaches it beside the compositions."""
    graph = shared_kv_state(tile=32, positions=4)
    calls = [Timed(graph.record(x=(256,))), Timed(graph.record(x=(512,)))]
    kinds = [type(edit) for edit in candidates(calls, Profile(), device)]
    assert LayOutState in kinds and ScheduleVersion in kinds
    assert kinds.index(ScheduleVersion) > max(
        k for k, kind in enumerate(kinds) if kind is LayOutState
    )


def test_a_layout_held_by_every_version_but_one_is_still_proposed_for_that_one(device):
    """A profile holding a layout of ``kv`` for every version and another scoped to prefill alone still proposes the first: prefill holds the other.

    Each call's version reads the layouts it takes (``Profile.for_version``),
    not the last the profile holds for ``kv``.
    """
    graph = shared_kv_state(tile=32, positions=4)
    prefill = graph.record(x=(256,))
    decode = graph.record(x=(512,))
    every = StateLayout(buffer="kv", order=("position", "element"), tile=(32,))
    profile = Profile()
    profile.add_state_layout(
        StateLayout(
            buffer="kv",
            order=("element", "position"),
            tile=(32,),
            versions=frozenset({prefill.version}),
        )
    )
    profile.add_state_layout(every)
    proposed = [
        edit.layout
        for edit in candidates([Timed(prefill), Timed(decode)], profile, device)
        if isinstance(edit, LayOutState)
    ]
    assert every in proposed


def test_a_reordering_layout_walks_each_lane_through_the_buffer_so_laid_out():
    """A walk of ``kv``'s four positions of 64 in order, laid out in runs of 32, steps position by position within a run.

    Each run of every position lies together.
    """
    layout = StateLayout(buffer="kv", order=("position", "element"), tile=(32,))
    place = np.empty(256, dtype=np.int64)
    place[layout.arrangement((4, 64))] = np.arange(256)
    whole = laid_out(TensorAccessPattern((256,), 0, [256], [1]), place, 2)
    assert (whole.offset, list(whole.sizes), list(whole.strides)) == (
        0,
        [4, 2, 32],
        [32, 128, 1],
    )
    second = laid_out(TensorAccessPattern((256,), 32, [32], [1]), place, 2)
    assert (second.offset, list(second.sizes)) == (128, [32])


def test_each_step_walks_the_state_as_laid_out(device):
    """Built under the reordering layout, each step's walks of ``kv`` move each run to its place in the layout, and every other walk as recorded.

    What the end-to-end check runs: a device ignoring the layout would leave
    ``kv`` as recorded, which the host, reading it through the layout, would
    not match.
    """
    graph = shared_kv_state(tile=32, positions=4)
    prefill = graph.record(x=(256,))
    layout = StateLayout(buffer="kv", order=("position", "element"), tile=(32,))
    tuned = Profile()
    tuned.add_state_layout(layout)
    place = np.empty(256, dtype=np.int64)
    place[layout.arrangement((4, 64))] = np.arange(256)
    walks = []
    for profile in (Profile(), tuned):
        applied = Applied.of(Timed(prefill), profile, device)
        image = unbuilt_image(
            applied.recording,
            Plan(full_elf=True, reasons=[], values=[]),
            fusions=applied.fused,
        )
        # Each design's sequence: its walks, in order.
        walks.append(
            [
                [
                    (arg, int(offset))
                    for arg, offset in re.findall(
                        r"aie\.dma_bd\((%arg\d+) [^)]*?offset = (\d+)", block
                    )
                ]
                for block in Composition(image).text().split("aie.runtime_sequence")
                if "aie.dma_bd(" in block
            ]
        )
    (plain,), laid = walks
    # The two adds, one design as recorded, each a design of its own laid out.
    assert len(laid) == 2
    for walked in laid:
        assert len(walked) == len(plain)
        moved = [(o, p) for (_, o), (_, p) in zip(plain, walked) if o != p]
        assert moved
        assert all(p == place[o] for o, p in moved)


@pytest.mark.supported_devices("npu1", "npu2")
def test_a_row_written_at_a_per_call_position_holds_laid_out(device):
    """A decode step's row written at the call's position into a cache laid out in runs of 32, then read back sized per call: bit-identical.

    Against the cache as recorded, at the first position, a middle one and
    the last.
    """
    graph = kv_rows()
    recording = graph.record(x=(64,))
    tuned = Profile()
    tuned.add_state_layout(
        StateLayout(buffer="cache", order=("position", "element"), tile=(32,))
    )
    for pos in (0, 3, 7):
        call = Timed(recording, values={"pos": pos, "n": pos + 1})
        result = check(tuned, Profile(), [call], device, refinement=Refinement.EXACT)
        assert result.ok, f"pos = {pos}: {result.why}"


@pytest.mark.supported_devices("npu1", "npu2")
def test_a_host_step_reads_and_writes_states_laid_out(device):
    """A host step reversing a cache's rows into a mirror, both laid out in runs of 32, sees them as recorded: bit-identical to the states as recorded.

    Reversed as laid out in memory, the rows would not match.
    """
    recording = mirrored_cache().record(x=(256,))
    tuned = Profile()
    for name in ("cache", "mirror"):
        tuned.add_state_layout(
            StateLayout(buffer=name, order=("position", "element"), tile=(32,))
        )
    result = check(
        tuned, Profile(), [Timed(recording)], device, refinement=Refinement.EXACT
    )
    assert result.ok, result.why


def test_a_row_placed_per_call_moves_by_whole_positions_so_laid_out(device):
    """The word placing a row per call is rescaled to the layout (``pos * 32`` for runs of 32), and the read sized per call keeps whole positions outermost."""
    recording = kv_rows().record(x=(64,))
    tuned = Profile()
    tuned.add_state_layout(
        StateLayout(buffer="cache", order=("position", "element"), tile=(32,))
    )
    applied = Applied.of(Timed(recording, values={"pos": 3, "n": 4}), tuned, device)
    (offset,) = [b for b in applied.recording.bindings if b.member.name == "out_offset"]
    assert (offset.expression.scale, offset.expression.bias) == (32, 0)


def test_a_place_moved_within_a_position_waits(device):
    """A row written at an element offset the call moves (not whole positions) of a cache laid out in runs of 32 waits, naming why."""
    cache = iron.state((8, 64), name="cache")

    class Within(iron.Graph):
        def body(self, x, *, at: Scratchpad[np.int32]):
            cache.reshape(512)[at : at + 32] = x
            return Copy.step(cache.reshape(512))

    recording = Within().record(x=(32,))
    profile = Profile()
    profile.add_state_layout(
        StateLayout(buffer="cache", order=("position", "element"), tile=(32,))
    )
    with pytest.raises(NotImplementedError, match="whole positions"):
        fit(profile, [Timed(recording, values={"at": 32})], device)


def test_a_walk_sized_per_call_in_units_inside_a_run_waits(device):
    """A read of a cache laid out in runs of 32, sized per call in rows of 8 (inside a run), waits in fit, as the build would.

    No dimension of the walk so laid out moves whole rows of 8 outermost.
    """
    cache = iron.state((8, 64), name="cache")

    class Rows8(iron.Graph):
        def body(self, x, *, pos: Scratchpad[np.int32], n: Scratchpad[np.int32]):
            cache[pos] = x
            return Copy.step(cache.reshape(64, 8)[:n])

    recording = Rows8().record(x=(64,))
    profile = Profile()
    profile.add_state_layout(
        StateLayout(buffer="cache", order=("position", "element"), tile=(32,))
    )
    with pytest.raises(NotImplementedError, match="keeps no dimension of them"):
        fit(profile, [Timed(recording, values={"pos": 0, "n": 8})], device)


def test_a_laid_walk_no_descriptor_takes_is_refused(device):
    """A cache of rows of 4096 laid out in runs of 2, its rows read back sized per call: the laid walk is past one descriptor, so fit refuses it.

    As the build would: a walk sized per call must fit one buffer
    descriptor (its ``ValueError``), not escape fit.
    """
    cache = iron.state((8, 4096), name="cache")

    class Long(iron.Graph):
        def body(self, x, *, pos: Scratchpad[np.int32], n: Scratchpad[np.int32]):
            cache[pos] = x
            return Copy.step(cache[:n])

    recording = Long().record(x=(4096,))
    profile = Profile()
    profile.add_state_layout(
        StateLayout(buffer="cache", order=("position", "element"), tile=(2,))
    )
    result = fit(profile, [Timed(recording, values={"pos": 0, "n": 8})], device)
    assert not result.ok and result.stage == "counts"
    assert "fit one buffer descriptor" in (result.why or "")


class _UnnamedLane(Copy):
    """Copy whose sequence fills its two-lane ``x`` naming no lane: a bug in an operator's own sequence."""

    def sequence(self, rt):
        self.x.fill()


def test_a_sequence_bug_walking_a_laid_state_escapes_fit(device):
    """A ValueError of an operator's own sequence, walking a state laid out otherwise, escapes fit.

    Only a walk no descriptor takes (``DescriptorRefused``) is a refusal.
    """
    cache = iron.state((8, 64), name="cache")

    class Rows(iron.Graph):
        def body(self, x, *, pos: Scratchpad[np.int32], n: Scratchpad[np.int32]):
            cache[pos] = x
            return _UnnamedLane.step(cache[:n], num_channels=2)

    recording = Rows().record(x=(64,))
    profile = Profile()
    profile.add_state_layout(
        StateLayout(buffer="cache", order=("position", "element"), tile=(32,))
    )
    with pytest.raises(ValueError, match="name a lane"):
        fit(profile, [Timed(recording, values={"pos": 0, "n": 8})], device)


def test_a_copy_bounded_below_a_descriptor_wrap_is_refused_not_raised(device):
    """A region over a copy into a cache, its source bounded per call below a descriptor dimension of 1-element units, is a refusal (``DescriptorRefused``), not an escape."""
    cache = iron.state((16, 4, 256), name="cache")

    class G(iron.Graph):
        def body(self, x, *, n: Scratchpad[np.int32], pos: Scratchpad[np.int32]):
            Copy.step(Softmax.step(x[:, :n]), cache[:, pos])

    recording = G().record(x=(16, 256))
    (copy,) = [s.op for s in recording.steps if isinstance(s.op, Copy)]
    profile = Profile()
    profile.add_entry(Entry(Region((member(copy),))))
    result = fit(profile, [Timed(recording, values={"n": 100, "pos": 0})], device)
    assert not result.ok and result.stage == "analysis"
    assert "has no descriptor dimension of 1-element units below the iteration" in (
        result.why or ""
    )


def test_a_walk_of_runs_of_positions_sized_per_call_waits_in_either_packaging(device):
    """A float32 cache laid out elements then positions in runs of 2, read sized per call in positions, waits on a full ELF and an xclbin.

    No descriptor dimension holds whole positions outermost. On an xclbin, sizing the runs' dimension while the blocks above it still
    iterate would read ``n`` positions from every block, not the first ``n``.
    """
    cache = iron.state((8, 64), dtype=np.float32, name="cache")

    class Runs(iron.Graph):
        def body(self, x, *, n: Scratchpad[np.int32]):
            return Copy.step(cache[:n], dtype=np.float32)

    recording = Runs().record(x=((4,), np.float32))
    layout = StateLayout(buffer="cache", order=("element", "position"), tile=(2,))
    with aie_utils.set_current_device(device):
        (op,) = [s.op for s in recording.laid([layout]).steps if s.op.relaid]
        for full_elf in (True, False):
            with pytest.raises(NotImplementedError, match="keeps no dimension"):
                generated_sequence(op, full_elf=full_elf)


def test_a_layout_of_runs_short_of_a_word_is_refused(device):
    """``kv`` transposed, each element alone between positions: runs of 2 bytes, where the shim's DMA moves whole 4-byte words, refused by the counts."""
    graph = shared_kv_state(tile=32, positions=4)
    prefill = graph.record(x=(256,))
    profile = Profile()
    profile.add_state_layout(StateLayout(buffer="kv", order=("element", "position")))
    result = fit(profile, [Timed(prefill)], device)
    assert not result.ok
    assert result.stage == "counts"
    assert "4-byte words" in (result.why or "")


def test_two_layouts_naming_one_buffer_are_refused(tmp_path):
    """Two layouts naming one persistent buffer are refused on save, naming the buffer: every version shares one."""
    profile = Profile()
    profile.add_state_layout(StateLayout(buffer="kv", order=("position", "element")))
    profile.add_state_layout(StateLayout(buffer="kv", order=("element", "position")))
    with pytest.raises(ValueError, match="'kv'"):
        profile.save(tmp_path / "profile.json")
