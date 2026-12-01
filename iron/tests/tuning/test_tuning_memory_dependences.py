# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Dependences through memory, no edge between the steps.

A KV-style write (a ``Copy`` at a per-call position) and a read of the cache
share one buffer in the recording; the dataflow analysis is what derives
their order (no ``Region`` field names it). Every check calls the
composition contract before any compile, build or device use; a test is ``@unbuilt`` while what it calls raises ``NotImplementedError`` (not built yet).
"""

from __future__ import annotations

import dataclasses
import re

import aie.utils as aie_utils
import numpy as np
import pytest
from aie import ir
from ml_dtypes import bfloat16

import iron
from iron import Scratchpad
from iron.common.declare import Profile
from iron.common.declare.composition import (
    Configuration,
    Entry,
    Hold,
    Refinement,
    Region,
    Schedule,
)
from iron.common.graph.compiled import unbuilt_image
from iron.common.graph.fusion import composed
from iron.common.graph.record import Recording
from iron.common.graph.sdf import Derivation
from iron.common.image.compose import Composition, phases, places
from iron.common.image.link import FullELF, FusedDesign, PerStep
from iron.common.image.packaging import plan
from iron.common.image.sequence import Image
from iron.common.image.step import Edge, EdgeKind, Fusion, FusionKind, HandOff
from iron.common.image.step import Edge as CompositionEdge
from iron.operators import GEMM
from iron.operators.copy import Copy
from iron.operators.elementwise_add import ElementwiseAdd
from iron.operators.gemm import Precision
from iron.operators.silu import SiLU
from iron.tests.support import sequences
from iron.tests.support.toys_edges import (
    cache_row_into_gemv,
    combination_toy,
    copies_through_memory,
    gemv_v_into_cache,
    interleaved_kv_write,
    kv_write_then_read,
    lane_counts,
    member,
    realize_helds,
    rope_row_into_cache,
)
from iron.tune.autotune import Timed
from iron.tune.fusions import Applied
from iron.tune.search import HoldEdge, candidates, check, fit, search

TABLE_ROWS = 8
POSITIONS = {
    "first": 0,
    "middle": TABLE_ROWS // 2,
    "last": TABLE_ROWS - 1,
}


def _region(position: int):
    """Return the write-then-read call at ``position``, its read bounded to the rows written so far, and its region."""
    recording, members = kv_write_then_read(position, table_rows=TABLE_ROWS)
    region = Region(members, ())
    return Timed(recording, values={"n": position + 1}), region


@pytest.mark.parametrize("position", sorted(POSITIONS))
def test_a_write_then_read_region_round_trips_at_every_position(
    position, tmp_path, device
):
    """A region holding the writer and the reader, sharing the cache buffer the analysis orders them by.

    Round-trips at the first, a middle and the last position.
    """
    call, region = _region(POSITIONS[position])
    entry = Entry(region)
    profile = Profile()
    profile.add_entry(entry)
    profile.save(tmp_path / f"kv_{position}.json")
    loaded = Profile.load(tmp_path / f"kv_{position}.json")
    assert loaded.entries() == [entry]
    start = Profile()
    assert any(
        entry in edit.apply(start).entries()
        for edit in candidates([call], start, device)
    )


@pytest.mark.parametrize(
    "footprint", ["lo", "lo_plus_one", "hi_minus_one", "hi", "recorded"]
)
def test_footprints_round_trip_at_the_boundary_positions_and_as_a_hull(
    footprint, tmp_path, device
):
    """Footprints checked at lo, lo+1, hi-1, hi, the recorded value, and as a hull over the whole per-call range."""
    at = {
        "lo": 0,
        "lo_plus_one": 1,
        "hi_minus_one": TABLE_ROWS - 2,
        "hi": TABLE_ROWS - 1,
        "recorded": TABLE_ROWS - 1,
    }[footprint]
    call, region = _region(at)
    entry = Entry(region)
    profile = Profile()
    profile.add_entry(entry)
    start = Profile()
    assert any(
        entry in edit.apply(start).entries()
        for edit in candidates([call], start, device)
    )


def test_two_interleaved_writers_round_trip_with_element_disjointness_named(device):
    """Paired K and V writers at interleaved elements: their hulls overlap, so disjointness is named element by element."""
    recording, members = interleaved_kv_write(position=1, table_rows=TABLE_ROWS)
    region = Region(members, ())
    entry = Entry(region)
    profile = Profile()
    profile.add_entry(entry)
    start = Profile()
    assert any(
        entry in edit.apply(start).entries()
        for edit in candidates([Timed(recording)], start, device)
    )


@pytest.mark.parametrize("position", sorted(POSITIONS))
@pytest.mark.supported_devices("npu1", "npu2")
def test_write_then_read_is_bit_identical_to_the_steps_run_apart(position, device):
    """The write-then-read region is bit-identical to the same steps run apart, at each position."""
    call, region = _region(POSITIONS[position])
    profile = Profile()
    profile.add_entry(Entry(region))
    base = Profile()
    result = check(profile, base, [call], device, Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.supported_devices("npu2")
def test_a_command_of_the_region_s_calls_configures_one_device(device):
    """Four calls a command of the write-then-read region configure one device, each call's sequences over it, bit-identical to the steps run apart.

    Each call's fusion reads its own per-call value, so its design is its own,
    but its members build the arrays the other calls' do.
    """
    call, region = _region(POSITIONS["middle"])
    profile = Profile()
    profile.add_entry(Entry(region))
    profile.add_schedule(Schedule(version=call.recording.version, calls_per_command=4))
    with aie_utils.set_current_device(device):
        applied = Applied.of(call, profile, device)
        planned = plan(device, applied.recording, fusions=applied.fused)
        text = Composition(
            unbuilt_image(
                applied.recording,
                planned,
                fusions=applied.fused,
                packing=applied.packing,
            )
        ).text()
    assert len(applied.fused) == 4
    assert len(re.findall(r"aiex\.configure @", text)) == 1
    assert len(re.findall(r"aiex\.run @", text)) == 8
    assert "iron.expand_load_pdis" not in text
    result = check(profile, Profile(), [call], device, Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.extensive
@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="the composer does not build steps that depend through memory with no edge yet",
)
@pytest.mark.supported_devices("npu1", "npu2")
def test_tuner_keeps_the_region_where_it_pays(device):
    """The tuner, on the write-then-read toy alone, keeps the region (no host round trip between the steps) where it pays."""
    call, _ = _region(POSITIONS["middle"])
    start = Profile()
    found = search([call], start, device, budget_s=60.0)
    assert any(
        isinstance(e.root, Region) and len(e.root.steps()) > 1 for e in found.entries()
    )


def test_two_configurations_sharing_a_memory_dependence_at_once_is_refused(device):
    """A writer and a reader of the same cache buffer, named concurrent across two configurations, are refused before any build.

    The dependence through the shared buffer is no longer a ``Region.order``
    choice to omit: it is the recording's own fact. Disregarding it (running
    the writer and the reader "at once" in ``Configuration.concurrent``
    slots, as if they were independent) is what the analysis refuses.
    """
    position = POSITIONS["middle"]
    recording, members = kv_write_then_read(position, table_rows=TABLE_ROWS)
    write, read = members
    profile = Profile()
    profile.add_entry(Entry(Configuration(parts=(write,), concurrent=1)))
    profile.add_entry(Entry(Configuration(parts=(read,), concurrent=1)))
    result = fit(profile, [Timed(recording, values={"n": position + 1})], device)
    assert not result.ok
    assert result.stage == "analysis"
    assert "independent" in (result.why or "") or "shared" in (result.why or "")


def _cached(device, shape: HandOff, helds: dict[int, str]):
    """Return the through-memory toy (a SiLU, a cache write and read, a SiLU) of ``shape``'s lanes, each named edge held as ``helds`` says."""
    _, recording, region, _ = combination_toy(
        device, shape, "through_memory", "memtile", "min", "same", "recorded"
    )
    edges, workers, phases = realize_helds(region.edges, helds)
    return recording, Region(region.parts, edges, workers=workers, phases=phases)


def test_a_cache_write_held_in_l1_dissolves_into_its_producer_s_drain(device):
    """The cache write held in L1 beside the SiLU writing it builds nothing: the SiLU's lanes drain straight into the cache.

    The write is a ``Copy`` of the whole buffer, so its producer's lanes land
    in the cache where they would in the buffer it copies; the read still
    reads the cache through a memtile, a phase later.
    """
    recording, region = _cached(device, HandOff.LAYOUT, {0: "l1", 1: "memtile"})
    profile = Profile()
    profile.add_entry(Entry(region))
    _, (fusion,) = composed(recording, profile)
    image = Image(recording, FullELF(), fusions=(fusion,))
    steps = image.steps
    assert fusion.dissolved([steps[j].op for j in fusion.steps]) == {fusion.edges[0]: 1}
    (cache,) = [ref.root for ref in steps[1].buffers[1:]]
    assert [ref.root for ref in fusion.host_refs(steps)] == [
        steps[0].buffers[0].root,
        cache,
        cache,
        steps[3].buffers[1].root,
    ]
    image._prepare()
    text = Composition(image).text()
    assert text.count("aie.objectfifo.link") == 1
    with ir.Context(), ir.Location.unknown():
        assert places(ir.Module.parse(text)) is None
    assert fit(profile, [Timed(recording)], device).ok


def test_a_bounded_cache_write_held_in_l1_dissolves_through_its_whole_buffer(device):
    """The through-memory toy bounded per call, its cache write held in L1 beside the SiLU: it dissolves, its bounded lanes draining into the cache as they are.

    The write's walk is its buffer whole. The analysis takes the dissolve,
    and the composed drains keep their per-call lengths.
    """
    _, recording, region, _ = combination_toy(
        device, HandOff.LAYOUT, "through_memory", "l1", "knee", "different", "smaller"
    )
    call = Timed(
        recording,
        values={
            v.name: limit.hi - 1 for v, limit in zip(recording.values, recording.limits)
        },
    )
    derivation = Derivation(region, recording, device, call.values)
    assert len(derivation.dissolved) == 1
    profile = Profile()
    profile.add_entry(Entry(region))
    _, (fusion,) = composed(recording, profile)
    image = Image(recording, FullELF(), fusions=(fusion,))
    image._prepare()
    assert "length_parameter" in Composition(image).text()


def _copies_held(device, steps: tuple[int, ...]) -> tuple[Recording, Region]:
    """Return the through-memory toy and a region of its ``steps``, the cache write into the read held in L1, a SiLU beside them staged.

    As ``candidates`` proposes them.
    """
    _, recording, _, _ = combination_toy(
        device, HandOff.EQUAL, "through_memory", "memtile", "min", "same", "recorded"
    )
    at = {s: k for k, s in enumerate(steps)}
    edges = tuple(
        CompositionEdge(
            at[p],
            "y",
            at[p + 1],
            "x",
            kind=EdgeKind.STREAM if p == 1 else EdgeKind.STAGED,
        )
        for p in (0, 1, 2)
        if p in at and p + 1 in at
    )
    region = Region(tuple(member(recording.steps[s].op) for s in steps), edges)
    held = [k for k, e in enumerate(edges) if e.kind is EdgeKind.STREAM]
    return recording, region.held(held[0], Hold.L1)


@pytest.mark.parametrize(
    "steps", [(1, 2), (1, 2, 3), (0, 1, 2)], ids=["copies", "then_silu", "after_silu"]
)
def test_a_copy_into_a_copy_held_in_l1_dissolves_one_into_the_other(steps, device):
    """The cache write into the cache read held in L1: neither computes, so the one on no other edge dissolves into the other, the write first.

    The copy left moves the write's input straight to the read's output (or
    the SiLU's lanes straight into it): no core, and nothing moves the
    cache.
    """
    recording, region = _copies_held(device, steps)
    profile = Profile()
    profile.add_entry(Entry(region))
    _, (fusion,) = composed(recording, profile)
    image = Image(recording, FullELF(), fusions=(fusion,))
    (cache,) = {r.root for r in recording.steps[1].refs()} & {
        r.root for r in recording.steps[2].refs()
    }
    assert cache not in {r.root for r in fusion.host_refs(image.steps)}
    assert fit(profile, [Timed(recording)], device).ok


def test_a_copy_into_a_copy_both_on_other_edges_waits(device):
    """The cache write into the read held in L1, a SiLU staged into the write and out of the read: dissolving either retargets a staged edge, not built yet."""
    recording, region = _copies_held(device, (0, 1, 2, 3))
    profile = Profile()
    profile.add_entry(Entry(region))
    with pytest.raises(NotImplementedError, match="dissolved into its neighbour's DMA"):
        fit(profile, [Timed(recording)], device)


def test_a_copy_into_a_kept_cache_held_in_l1_is_refused(device):
    """A copy into a cache the graph holds, read by a copy, the edge held in L1: no core holds it, and the cache must still be written, so neither dissolves."""
    cache = iron.state((1536,), bfloat16, name="cache")

    class _Kept(iron.Graph):
        def body(self, x):
            cache[:] = x
            return Copy.step(cache[:])

    recording = _Kept().record(x=(1536,))
    region = Region(
        tuple(member(s.op) for s in recording.steps), (CompositionEdge(0, "y", 1, "x"),)
    ).held(0, Hold.L1)
    profile = Profile()
    profile.add_entry(Entry(region))
    result = fit(profile, [Timed(recording)], device)
    assert not result.ok and result.stage == "analysis"
    assert "no core to hold it" in (result.why or "")


@pytest.mark.parametrize(
    "steps", [(1, 2), (1, 2, 3), (0, 1, 2)], ids=["copies", "then_silu", "after_silu"]
)
@pytest.mark.supported_devices("npu2")
def test_a_copy_into_a_copy_dissolved_is_bit_identical(steps, device):
    """The cache write into the cache read held in L1, one dissolved into the other: bit-identical to the steps run apart."""
    recording, region = _copies_held(device, steps)
    profile = Profile()
    profile.add_entry(Entry(region))
    result = check(profile, Profile(), [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


def test_candidates_hold_the_cache_write_in_l1_beside_its_producer(device):
    """From the cache write through a memtile, ``candidates`` proposes holding it in L1 beside the SiLU writing it.

    It fits: the write dissolves into the SiLU's drain.
    """
    recording, region = _cached(device, HandOff.LAYOUT, {0: "memtile", 1: "memtile"})
    start = Profile()
    start.add_entry(Entry(region))
    calls = [Timed(recording)]
    held = next(
        edit
        for edit in candidates(calls, start, device)
        if isinstance(edit, HoldEdge) and edit.index == 0 and edit.place is Hold.L1
    )
    assert fit(held.apply(start), calls, device).ok


def _write_held_in_l1(recording: Recording) -> Profile:
    profile = Profile()
    profile.add_entry(
        Entry(
            Region(
                tuple(member(step.op) for step in recording.steps),
                (CompositionEdge(0, "y", 1, "x"),),
            ).held(0, Hold.L1)
        )
    )
    return profile


def test_a_cache_write_bounded_beside_an_unbounded_producer_does_not_dissolve(device):
    """A cache write of a call's first rows beside a SiLU writing every row is no move of the SiLU's: held in L1 it does not dissolve, and fit waits.

    Dissolved, the SiLU's drain would write every row of the cache, past
    the rows the write moves.
    """
    size = 1536

    class _Rows(iron.Graph):
        def body(self, src, *, n: Scratchpad[np.int32]):
            pre = SiLU.step(src, size=size, num_aie_columns=1, tile_size=size)
            return Copy.step(pre.reshape(size // 8, 8)[:n], input_buffer_size=size)

    recording = _Rows().record(src=(size,))
    profile = _write_held_in_l1(recording)
    _, (fusion,) = composed(recording, profile)
    assert fusion.dissolved([step.op for step in recording.steps]) == {}
    with pytest.raises(NotImplementedError, match="not modelled yet"):
        fit(profile, [Timed(recording)], device)


@pytest.mark.parametrize("past", ["held", "aliased"])
def test_a_cache_write_whose_buffers_another_reads_waits(past, device):
    """A cache write held in L1 beside the SiLU writing it waits where its buffer is the host's too, or where the SiLU reads the cache it writes."""
    silu = SiLU(size=1536, num_aie_columns=1, tile_size=1536)
    write = Copy(input_buffer_size=1536)
    # Held, the host reads the SiLU's output too; aliased, the SiLU reads the
    # cache its write writes.
    recording = Recording.of_steps(
        f"cache_{past}",
        sequences.steps(
            (silu, "src" if past == "held" else "cache", "pre"),
            (write, "pre", "cache"),
        ),
        ["src" if past == "held" else "cache"],
        ["cache", "pre"] if past == "held" else ["cache"],
    )
    with pytest.raises(NotImplementedError, match="dissolved into its neighbour"):
        fit(_write_held_in_l1(recording), [Timed(recording)], device)


@pytest.mark.supported_devices("npu2")
def test_copies_through_memory_through_memtiles_are_bit_identical(device):
    """Four Copies moving a buffer through a cache, both edges through memtiles: bit-identical to the steps run apart."""
    recording, region = copies_through_memory(lane_counts(HandOff.SPLIT, device.cols))
    profile = Profile()
    profile.add_entry(Entry(region))
    result = check(profile, Profile(), [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.parametrize("shape", [HandOff.LAYOUT, HandOff.EQUAL], ids=str)
@pytest.mark.supported_devices("npu2")
def test_a_cache_written_and_read_by_steps_holding_it_in_l1_is_bit_identical(
    shape, device
):
    """The cache write and read each held in L1 beside the SiLU computing it, both dissolved into its DMA: bit-identical to the steps run apart."""
    recording, region = _cached(device, shape, {0: "l1", 1: "l1"})
    profile = Profile()
    profile.add_entry(Entry(region))
    result = check(profile, Profile(), [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


def test_a_rope_row_written_into_the_cache_at_a_per_call_position_dissolves(device):
    """A decode step's RoPE k into its KV cache, the write held in L1 beside the RoPE: the RoPE drains its rows straight into the cache.

    Each head's row lands a position's stride apart, past its values' slot,
    at the offset the call's position gives, the word the write would have
    taken.
    """
    recording, region = rope_row_into_cache()
    profile = Profile()
    profile.add_entry(Entry(region))
    _, (fusion,) = composed(recording, profile)
    image = Image(recording, FullELF(), fusions=(fusion,))
    image._prepare()
    text = Composition(image).text()
    (drain,) = [
        line for line in text.splitlines() if "sizes = [1, 1, 4, 64] strides" in line
    ]
    assert "strides = [0, 0, 128, 1]" in drain
    assert "out_offset_position" in drain
    calls = [Timed(recording, values={"position": 5})]
    if device.can_dispatch_full_elf:
        assert fit(profile, calls, device).ok
    else:
        with pytest.raises(NotImplementedError, match="per-call offset on an xclbin"):
            fit(profile, calls, device)


@pytest.mark.supported_devices("npu2")
def test_a_dissolve_at_a_fixed_offset_on_an_xclbin_per_step_is_bit_identical(device):
    """The RoPE row's write at a position fixed at build, dissolved on an xclbin per step, is bit-identical to the steps run apart.

    Its offset is the drain's own, no per-call value.
    """
    recording, region = rope_row_into_cache(at=3)
    profile = Profile()
    profile.add_entry(Entry(region))
    profile.add_schedule(Schedule(version=recording.version, packaging="xclbin"))
    _, (fusion,) = composed(recording, profile)
    assert fusion.dissolved([recording.steps[j].op for j in fusion.steps])
    result = check(profile, Profile(), [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


def test_a_dissolve_at_a_per_call_offset_waits_on_an_xclbin_per_step(device):
    """The RoPE row's write dissolved at the call's position, on an xclbin per step: fit waits, and so does its fused design.

    An xclbin's per-call values are its sequences' scalars, and the dissolved
    write runs no sequence to take its offset.
    """
    recording, region = rope_row_into_cache()
    profile = Profile()
    profile.add_entry(Entry(region))
    profile.add_schedule(Schedule(version=recording.version, packaging="xclbin"))
    with pytest.raises(NotImplementedError, match="per-call offset on an xclbin"):
        fit(profile, [Timed(recording, values={"position": 5})], device)
    _, (fusion,) = composed(recording, profile)
    image = Image(recording, PerStep(), fusions=(fusion,))
    image._prepare()
    with pytest.raises(NotImplementedError, match="per-call offset on an xclbin"):
        FusedDesign(fusion, [image.steps[j].op for j in fusion.steps])


@pytest.mark.parametrize("position", sorted(POSITIONS))
@pytest.mark.supported_devices("npu2")
def test_a_rope_row_written_into_the_cache_dissolved_is_bit_identical(position, device):
    """The RoPE k row written into the cache at each position, the write dissolved into the RoPE's drain: bit-identical to the steps run apart."""
    recording, region = rope_row_into_cache()
    profile = Profile()
    profile.add_entry(Entry(region))
    call = Timed(recording, values={"position": POSITIONS[position]})
    result = check(profile, Profile(), [call], device, Refinement.EXACT)
    assert result.ok, result.why


def test_a_gemv_v_written_into_the_cache_dissolves_into_its_own_sequence_s_drains(
    device,
):
    """A decode step's V projection into its KV cache, the write held in L1 beside the GEMV: its own sequence drains each lane into its head's values.

    Each lane's rows land in its head's row, past the keys' slot, at the
    offset the call's position gives, the word the write would have taken.
    """
    recording, region = gemv_v_into_cache()
    profile = Profile()
    profile.add_entry(Entry(region))
    _, (fusion,) = composed(recording, profile)
    assert fusion.dissolved([recording.steps[j].op for j in fusion.steps])
    image = Image(recording, FullELF(), fusions=(fusion,))
    image._prepare()
    drains = [
        line
        for line in Composition(image).text().splitlines()
        if "dma_bd" in line and "out_offset_position" in line
    ]
    (lane,) = {int(line.split("len = ")[1].split()[0]) for line in drains}
    starts = sorted(int(line.split("offset = ")[1].split()[0]) for line in drains)
    # Head h's values: 128 elements a head, its keys' 64 first (the word's 64).
    assert starts == [k * lane // 64 * 128 + k * lane % 64 for k in range(len(drains))]
    assert all("p64" in line for line in drains)
    if device.can_dispatch_full_elf:
        assert fit(profile, [Timed(recording, values={"position": 5})], device).ok


@pytest.mark.parametrize("position", sorted(POSITIONS))
@pytest.mark.supported_devices("npu2")
def test_a_gemv_v_written_into_the_cache_dissolved_is_bit_identical(position, device):
    """The GEMV's v row written into the cache at each position, the write dissolved into the GEMV's own drains: bit-identical to the steps run apart."""
    recording, region = gemv_v_into_cache()
    profile = Profile()
    profile.add_entry(Entry(region))
    call = Timed(recording, values={"position": POSITIONS[position]})
    result = check(profile, Profile(), [call], device, Refinement.EXACT)
    assert result.ok, result.why


def test_a_cache_row_dissolved_into_a_gemv_s_ridden_input_lands_through_its_view(
    device,
):
    """A cache row read into a GEMV, the read held in L1 beside it: the GEMV's sequence reads B, riding A's lanes, through the view.

    Each ridden fill walks each head's values, a head's 128 elements apart,
    at the offset word the read would have taken: the call's position.
    """
    recording, region = cache_row_into_gemv()
    profile = Profile()
    profile.add_entry(Entry(region))
    _, (fusion,) = composed(recording, profile)
    assert fusion.dissolved([recording.steps[j].op for j in fusion.steps])
    image = Image(recording, FullELF(), fusions=(fusion,))
    image._prepare()
    ridden = [
        line
        for line in Composition(image).text().splitlines()
        if "dma_bd" in line and "in_offset_position" in line
    ]
    assert ridden
    assert all("strides = [0, 0, 128, 1]" in line for line in ridden)


@pytest.mark.parametrize("position", sorted(POSITIONS))
@pytest.mark.supported_devices("npu2")
def test_a_cache_row_dissolved_into_a_gemv_s_ridden_input_is_bit_identical(
    position, device
):
    """The cache row read into the GEMV at each position, the read dissolved into the GEMV's ridden fills: bit-identical to the steps run apart."""
    recording, region = cache_row_into_gemv()
    profile = Profile()
    profile.add_entry(Entry(region))
    call = Timed(recording, values={"position": POSITIONS[position]})
    result = check(profile, Profile(), [call], device, Refinement.EXACT)
    assert result.ok, result.why


def _row_into_cache(groups: int, step) -> tuple[Recording, Region]:
    """Return ``step``'s row written into each head's key slot of a cache at a per-call position, and the region holding the write in L1 beside it."""
    cache = iron.state((8, groups, 2, 64), bfloat16, name="cache")

    class _Row(iron.Graph):
        def body(self, x, *, position: Scratchpad[np.int32]):
            cache[position, :, 0] = step(x).reshape(groups, 64)
            return Copy.step(cache[: position + 1])

    recording = _Row().record(x=(groups * 64,))
    region = Region(
        tuple(member(s.op) for s in recording.steps[:2]),
        (CompositionEdge(0, "y", 1, "x"),),
    ).held(0, Hold.L1)
    return recording, region


def test_a_joined_drain_lands_through_a_dissolved_write(device):
    """A SiLU's two lanes joined into one host lane land through the cache write's view: each object at its head's row, a position's stride apart."""
    recording, region = _row_into_cache(
        4, lambda x: SiLU.step(x, size=256, num_aie_columns=2, tile_size=64)
    )
    profile = Profile()
    profile.add_entry(Entry(region))
    _, (fusion,) = composed(recording, profile)
    image = Image(
        recording, FullELF(), fusions=(dataclasses.replace(fusion, drains=2),)
    )
    image._prepare()
    (drain,) = [
        line
        for line in Composition(image).text().splitlines()
        if "dma_bd" in line and "out_offset_position" in line
    ]
    assert "strides = [0, 128, 256, 1]" in drain


def test_a_drain_no_one_walk_lands_through_a_dissolved_write_is_refused_by_the_analysis(
    device,
):
    """A SiLU lane of 96 elements written into rows of 64 a position's stride apart lands in no one walk: the dataflow analysis refuses it, before any build."""
    recording, region = _row_into_cache(
        3, lambda x: SiLU.step(x, size=192, num_aie_columns=2, tile_size=96)
    )
    with pytest.raises(NotImplementedError, match="no one walk takes"):
        Derivation(region, recording, device, {"position": 3})


def test_chosen_phases_carry_a_dependence_through_memory_the_region_names_no_edge_for(
    device,
):
    """A copy through host memory into a cache write, the cache read after it, the read held a phase before its consumer: four phases.

    The read reads the cache the write wrote, through memory, no edge of the
    region naming it, so it runs a phase after the write, and its consumer,
    a phase later than it by its chosen gap, after that.
    """
    _, recording, region, _ = combination_toy(
        device, HandOff.EQUAL, "through_memory", "ddr", "min", "same", "recorded"
    )
    profile = Profile()
    profile.add_entry(Entry(region))
    _, (fusion,) = composed(recording, profile)
    assert fusion.phases == (0, 1, 2, 3)
    result = fit(profile, [Timed(recording)], device)
    assert result.ok, result.why


@pytest.mark.parametrize("overwritten", ["A", "B"])
def test_an_edge_s_consumer_overwriting_another_input_of_its_producer_waits(
    overwritten, device
):
    """``h = X @ W`` (or ``W @ X``) into ``X = h + X`` in place, ``C -> a`` staged: the add waits on the GEMM through ``X``.

    The edge carries ``h`` on chip, which orders the add's reads of ``h``
    after the GEMM's writes, not its writes of ``X`` after the GEMM's reads.
    The pair waits a phase, which a staged edge between them contradicts:
    fit refuses it as the composer does, and an image given the fusion
    without the wait refuses it too.
    """
    n = 64
    silu = SiLU(size=n * n, tile_size=256, num_aie_columns=1)
    gemm = GEMM(M=n, K=n, N=n, precision=Precision.MEDIUM)
    add = ElementwiseAdd(size=n * n, tile_size=256, num_aie_columns=1)
    other = "B" if overwritten == "A" else "A"
    recording = Recording.of_steps(
        "edge_joined_overwrite",
        sequences.steps(
            (silu, "x", overwritten),
            (gemm, "A", "B", "h"),
            (add, "h", overwritten, overwritten),
        ),
        ["x", other],
        [overwritten],
    )
    region = Region(
        (member(gemm), member(add)), (Edge(0, "C", 1, "a", kind=EdgeKind.STAGED),)
    )
    assert recording.memory_waits((1, 2), region.edges) == ((1, 2),)
    profile = Profile()
    profile.add_entry(Entry(region))
    verdict = fit(profile, [Timed(recording)], device)
    assert not verdict.ok and "runs in no phases" in (verdict.why or "")
    _, (fusion,) = composed(recording, profile)
    assert fusion.waits == ((1, 2),)
    with pytest.raises(ValueError, match="runs in no phases"):
        phases(fusion, {1: gemm, 2: add})
    # Built without the wait, the image refuses it all the same.
    unwaited = Fusion(FusionKind.STAGED, (1, 2), (Edge(1, "C", 2, "a"),))
    with pytest.raises(ValueError, match="share a root"):
        Image(recording, FullELF(), fusions=(unwaited,))._prepare()
