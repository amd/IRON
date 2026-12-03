# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Two actors on one core, over the composition contract."""

from __future__ import annotations

import dataclasses
import logging
import re
from collections import Counter

import numpy as np
import pytest
from aie import ir
from aie.dialects.aie import WireBundle, get_target_model
from aie.iron import Port, Program
from aie.iron.dataflow.objectfifo import ObjectFifoHandle
from aie.utils import set_current_device
from ml_dtypes import bfloat16

from iron.common.declare.composition import (
    Edge as CompositionEdge,
)
from iron.common.declare.composition import (
    Entry,
    Hold,
    Member,
    Refinement,
    Region,
)
from iron.common.declare.profile import Profile
from iron.common.design import OperatorDesign
from iron.common.design.design import BuiltArray
from iron.common.graph.fold import composed_folds
from iron.common.graph.fusion import composed
from iron.common.graph.record import Recording
from iron.common.graph.sdf import Derivation
from iron.common.image.compose import (
    ANNEALED,
    SEQUENTIAL,
    call_ends,
    core_short,
    fits,
    fused_configuration,
    placer_and_transport,
    places,
)
from iron.common.image.step import HandOff
from iron.operators import (
    GEMV,
    Copy,
    ElementwiseAdd,
    ElementwiseMul,
    RoPE,
    SiLU,
    Softmax,
)
from iron.operators.elementwise_add import RowwiseAdd
from iron.operators.relu import ReLU
from iron.tests.support import sequences, toys_schedule
from iron.tests.support import toys_composition as toys
from iron.tests.support.tools import DEVICES
from iron.tests.support.toys_edges import combination_toy, member
from iron.tests.support.tuning import reached_by_candidates
from iron.tune.autotune import Timed
from iron.tune.search import (
    BUILT_PLACERS,
    AddEntry,
    HoldEdge,
    candidates,
    check,
    fit,
    measure,
    search,
)

pytestmark = pytest.mark.usefixtures("device")

M = 64


# (producer dims, consumer dims), producer output, consumer input: the fold hook
# replacements, each its own toy (``iron.tests.support.toys_composition.PAIR_TOYS``).
def _joined_region(
    producer: Member, consumer: Member, output: str, input: str
) -> Region:
    return Region(
        parts=(producer, consumer),
        edges=(CompositionEdge(0, output, 1, input),),
        workers=((0, 1),),
    )


def _named_region_and_recording(name: str) -> tuple[Region, object]:
    pair_fn, recording_fn, output, input = toys.PAIR_TOYS[name]
    producer, consumer = pair_fn()
    region = _joined_region(member(producer), member(consumer), output, input)
    recording = recording_fn(name, producer, consumer)
    return region, recording


def test_a_fold_is_fitted_on_the_device_given_with_none_bound(device):
    """IRON's fold of a ReLU into a Tanh, each at the array's width and two channels, is fitted on the device ``fit`` is given, none bound as current."""
    recording = toys_schedule.Wide(device.cols).record(x=(8192,))
    relu, tanh = (recording.steps[s].op for s in (0, 1))
    profile = Profile()
    profile.add_entry(Entry(_joined_region(member(relu), member(tanh), "y", "x")))
    with set_current_device(None):
        assert fit(profile, [Timed(recording)], device).ok


def test_a_fold_reads_its_producers_tile_in_its_type(device):
    """A Convert reads float32: it folds into a float32 sum, whose output takes its bf16, and not into a SiLU's bf16 tile."""
    add, convert = toys.add_f32_convert_pair()
    folded = add.resolved(device).fold(convert, 0)
    assert folded is not None
    assert np.dtype(folded.outputs[0].dtype) == np.dtype(bfloat16)
    silu = SiLU(size=2048, tile_size=256, num_aie_columns=1).resolved(device)
    assert silu.fold(convert, 0) is None


def test_a_float32_sum_folds_no_sum_its_tile_would_carry(device):
    """A second float32 sum's other input would ride the first's tile, which a finish reads as bf16: no fold, so the composer joins their cores."""
    first, second = (
        ElementwiseAdd(
            size=1024,
            dtype=np.float32,
            tile_size=1024,
            num_aie_columns=1,
            num_channels=1,
        )
        for _ in range(2)
    )
    assert first.resolved(device).fold(second, 0) is None
    recording = Recording.of_steps(
        "float32_sums",
        sequences.steps((first, "a", "b", "s"), (second, "s", "c", "t")),
        ["a", "b", "c"],
        ["t"],
    )
    profile = Profile()
    profile.add_entry(Entry(_joined_region(member(first), member(second), "y", "a")))
    with set_current_device(device):
        assert composed_folds(recording, profile) == ()


@pytest.mark.parametrize("name", toys.PAIR_TOYS)
def test_two_actors_on_one_core_round_trip_as_an_entry(name, tmp_path, device):
    """Two actors on one core round-trip, and composing ``candidates``' edits reaches them: the region, then its edge held in L1."""
    region, recording = _named_region_and_recording(name)
    entry = Entry(root=region)
    profile = Profile()
    profile.add_entry(entry)
    profile.save(tmp_path / "profile.json")
    loaded = Profile.load(tmp_path / "profile.json")
    assert loaded.entries() == profile.entries()
    reached = reached_by_candidates(region, [Timed(recording)], device)
    assert reached.entries() == [entry]


@pytest.mark.parametrize(
    "recording_fn, topology",
    [
        (lambda: toys.fan_in_recording("fan_in"), "fan-in"),
        (lambda: toys.fan_out_recording("fan_out"), "fan-out"),
        (
            lambda: toys.partner_and_outside_recording("partner_outside"),
            "partner-and-outside",
        ),
        (
            lambda: toys.output_also_read_outside_recording("output_outside"),
            "output-also-outside",
        ),
        (lambda: toys.multi_output_recording("multi_output"), "multi-output"),
    ],
    ids=[
        "fan_in",
        "fan_out",
        "partner_and_outside",
        "output_also_outside",
        "multi_output",
    ],
)
def test_every_topology_is_proposed_on_its_producer_s_core(
    recording_fn, topology, device
):
    """Each topology's region, its producer and a consumer then held on one core (an L1 hold), is an edit ``candidates`` yields."""
    calls = [Timed(recording_fn())]
    profile = Profile()
    for edit in candidates(calls, profile, device):
        if (
            isinstance(edit, AddEntry)
            and isinstance(edit.entry.root, Region)
            and edit.entry.root.edges
            and not edit.entry.root.workers
        ):
            profile = edit.apply(profile)
            break
    assert any(
        toys.has_worker_group(e)
        for edit in candidates(calls, profile, device)
        if isinstance(edit, HoldEdge) and edit.place is Hold.L1
        for e in edit.apply(profile).entries()
    )


@pytest.mark.supported_devices("npu1", "npu2")
@pytest.mark.parametrize(
    ("name", "device"),
    [
        pytest.param(n, d, id=f"device_{d}-name_{n}")
        for n in toys.PAIR_TOYS
        for d in sorted(DEVICES)
    ],
    indirect=["device"],
)
def test_two_actors_on_one_core_is_bit_identical_to_the_steps_run_apart(name, device):
    region, recording = _named_region_and_recording(name)
    profile, base = Profile(), Profile()
    profile.add_entry(Entry(root=region))
    result = check(profile, base, [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.supported_devices("npu1", "npu2")
def test_a_per_call_size_below_the_recorded_one_still_runs_on_one_core(device):
    """A valid KV length or a partial prompt chunk below the recorded size still joins."""
    small = _joined_region(
        Member(ElementwiseAdd, dict(size=16 * 64)),
        Member(Softmax, dict(rows=16, cols=64)),
        "y",
        "x",
    )
    add, softmax = toys.add_softmax_pair(rows=16, cols=64)
    recording = toys.add_softmax_recording("small_call", add, softmax)
    profile, base = Profile(), Profile()
    profile.add_entry(Entry(root=small))
    result = check(profile, base, [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.extensive
@pytest.mark.supported_devices("npu1", "npu2")
@pytest.mark.parametrize(
    ("name", "device"),
    [
        pytest.param(n, d, id=f"device_{d}-name_{n}")
        for n in toys.PAIR_TOYS
        for d in sorted(DEVICES)
    ],
    indirect=["device"],
)
def test_search_keeps_the_pair_joined_where_it_pays(name, device):
    region, recording = _named_region_and_recording(name)
    entry = Entry(root=region)
    calls = [Timed(recording)]
    start = Profile()
    with_entry = Profile()
    with_entry.add_entry(entry)
    ratio = measure(with_entry, start, calls, device).ratio
    tuned = search(calls, start, device)
    # Where the pair joined pays, what search keeps is at least as fast (it may
    # join the pair otherwise, as a stream window, and pass this one over).
    if ratio < 0.95:
        assert measure(tuned, with_entry, calls, device).ratio < 1.05
    if ratio > 1.05:
        assert entry not in tuned.entries()
    result = check(tuned, start, calls, device, Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.extensive
@pytest.mark.supported_devices("npu2")
def test_search_prices_a_hold_on_the_window_it_took(device, caplog):
    """A hold names an edge of a region the profile holds: search prices one only in a round after it takes the GEMV -> SiLU window."""
    _, recording = _named_region_and_recording("gemv_silu")
    with caplog.at_level(logging.INFO, logger="iron.tune.search"):
        tuned = search([Timed(recording)], Profile(), device)
    assert any(isinstance(e.root, Region) for e in tuned.entries())
    assert any(
        r.getMessage().startswith("search: ") and "HoldEdge(" in r.getMessage()
        for r in caplog.records
    )


@pytest.mark.supported_devices("npu1", "npu2")
def test_a_pair_over_a_core_s_memory_is_refused(device):
    """A GEMV and a SiLU that each fit a core's memory alone, but not together on one worker.

    On one worker the SiLU folds into the GEMV, its kernel run on each
    1024-element output tile. The GEMV alone holds 64640 of a core's 65536
    bytes, npu1's and npu2's alike (one A tile of 4 rows of 5952, a line, its double-buffered output
    and the stack) and builds; the fold's scratch tile adds 2048.
    """
    gemv = GEMV(M=6144, K=5952, tile_size_input=4, tile_size_output=1024)
    silu = SiLU(size=6144, tile_size=1024)
    region = _joined_region(member(gemv), member(silu), "C", "x")
    profile = Profile()
    profile.add_entry(Entry(root=region))
    recording = Recording.of_steps(
        "oversized",
        sequences.steps((gemv, "A", "B", "mid"), (silu, "mid", "out")),
        ["A", "B"],
        ["out"],
    )
    verdict = fit(profile, [Timed(recording)], device)
    assert not verdict.ok and verdict.stage == "counts"


@pytest.mark.supported_devices("npu1", "npu2")
def test_mismatched_tile_sizes_are_refused(device):
    """AXPY's kernel takes tiles of a multiple of 64; a GEMV writing 2 at a time cannot carry it onto one worker."""
    recording = toys.mismatched_tile_recording("mismatched")
    composed = [
        edit.apply(Profile())
        for edit in candidates([Timed(recording)], Profile(), device)
    ]
    assert not any(
        toys.has_worker_group(e) for profile in composed for e in profile.entries()
    )


def _rope_into_rope() -> tuple[Recording, RoPE, RoPE]:
    """Return a RoPE into a second RoPE, each with angles of its own, and the recording of the two."""
    producer = RoPE(rows=1, cols=M, angle_rows=1)
    consumer = RoPE(rows=1, cols=M, angle_rows=1)
    recording = Recording.of_steps(
        "no_channel",
        sequences.steps(
            (producer, "x", "angles", "r"), (consumer, "r", "angles2", "out")
        ),
        ["x", "angles", "angles2"],
        ["out"],
    )
    return recording, producer, consumer


def test_more_than_a_core_s_two_input_channels_share_one_by_packets(device):
    """A consumer on its producer's core needing more input channels than the core has fits, two of its inputs sharing one channel by packets.

    RoPE has no fold hook, so a second RoPE on its core runs as an actor of
    its own there: the first reads ``x`` and ``angles``, and the second its
    own angles, one input more than the target model gives a core; each
    holds a call within the core, so two share one channel out of order,
    each through a memtile. Each on a core of its own, the pair fits.
    """
    model = get_target_model(device.resolve())
    row = next(r for r in range(model.rows()) if model.is_core_tile(0, r))
    channels = model.get_num_dest_switchbox_connections(0, row, WireBundle.DMA)
    recording, producer, consumer = _rope_into_rope()
    assert producer.fold(consumer, 0) is None
    assert channels < 3
    calls = [Timed(recording)]
    apart = Profile()
    apart.add_entry(
        Entry(
            root=Region(
                parts=(member(producer), member(consumer)),
                edges=(CompositionEdge(0, "y", 1, "x"),),
            )
        )
    )
    assert fit(apart, calls, device, placements=tuple(BUILT_PLACERS)).ok
    joined = Profile()
    joined.add_entry(
        Entry(root=_joined_region(member(producer), member(consumer), "y", "x"))
    )
    verdict = fit(joined, calls, device, placements=tuple(BUILT_PLACERS))
    assert verdict.ok, verdict.why
    _, (fusion,) = composed(recording, joined)
    designs = [OperatorDesign(recording.steps[s].op.resolved()) for s in fusion.steps]
    _, arrays = fused_configuration(
        "joined", dataclasses.replace(fusion, packets=True), designs
    )
    (core,) = [w for array in arrays for w in array.workers]
    shared = [
        h
        for h in core.fifos
        if isinstance(h, ObjectFifoHandle)
        and h.handle_type == "cons"
        and h.port == Port.dma(0)
        and h.object_fifo.transport is not None
        and h.object_fifo.transport.out_of_order
    ]
    assert len(shared) == 2


def _copy_into_rope_pair() -> tuple[Recording, Region]:
    """Return a Copy into a RoPE into a second RoPE, the three on one worker.

    The Copy dissolves into the first RoPE's fill, and the core's three
    inputs share a channel by packets.
    """
    copy = Copy(input_buffer_size=M)
    first = RoPE(rows=1, cols=M, angle_rows=1)
    second = RoPE(rows=1, cols=M, angle_rows=1)
    recording = Recording.of_steps(
        "copy_into_rope_pair",
        sequences.steps(
            (copy, "x", "c"),
            (first, "c", "angles", "r"),
            (second, "r", "angles2", "out"),
        ),
        ["x", "angles", "angles2"],
        ["out"],
    )
    region = Region(
        parts=(member(copy), member(first), member(second)),
        edges=(CompositionEdge(0, "y", 1, "x"), CompositionEdge(1, "y", 2, "x")),
        workers=((0, 1, 2),),
    )
    return recording, region


def test_a_copy_dissolved_beside_a_core_sharing_its_channel_stays_dissolved(device):
    """A Copy dissolved into the first of two RoPEs on one core whose three inputs share a channel by packets builds with the share, the Copy still dissolved.

    The build retries with the inputs shared (``short_channels``) on the
    whole fusion, so the Copy builds nothing and the first RoPE's ``x``
    lands through its walk. The bytes a call the share counts for that end
    (``call_ends``, on the circuits it starts from) are those its landed
    transfers move: the Copy's whole buffer.
    """
    recording, region = _copy_into_rope_pair()
    profile = Profile()
    profile.add_entry(Entry(root=region))
    assert fit(profile, [Timed(recording)], device, placements=tuple(BUILT_PLACERS)).ok
    _, (fusion,) = composed(recording, profile)
    designs = [OperatorDesign(recording.steps[s].op.resolved()) for s in fusion.steps]
    by_circuit, by_packet = (
        fused_configuration(
            "dissolved_shared", dataclasses.replace(fusion, packets=packets), designs
        )[1]
        for packets in (False, True)
    )
    copied, first, _ = by_packet
    assert not copied.workers
    (core,) = [w for array in by_packet for w in array.workers]
    shared = [
        h
        for h in core.fifos
        if isinstance(h, ObjectFifoHandle)
        and h.handle_type == "cons"
        and h.object_fifo.transport is not None
        and h.object_fifo.transport.out_of_order
    ]
    assert len(shared) == 2
    (landed,) = [b for b in first.op.buffers if b.name == "x"]
    assert landed.through is not None
    (circuit,) = [w for array in by_circuit for w in array.workers]
    on_cores = Counter(
        id(h.object_fifo) for h in circuit.fifos if isinstance(h, ObjectFifoHandle)
    )
    (counted,) = [
        size
        for b, _, side, size in call_ends(by_circuit[1], on_cores, (), device)
        if (b.name, side) == ("x", "cons")
    ]
    (moved,) = [b for b in by_circuit[1].op.buffers if b.name == "x"]
    item = np.dtype(bfloat16).itemsize
    assert counted == sum(moved.moved_per_lane(device).values()) * item == M * item


@pytest.mark.supported_devices("npu2")
def test_a_copy_dissolved_beside_a_core_sharing_its_channel_is_bit_identical(device):
    """The Copy dissolved beside the RoPE pair sharing a channel by packets runs bit-identical to the three steps apart."""
    recording, region = _copy_into_rope_pair()
    profile = Profile()
    profile.add_entry(Entry(root=region))
    result = check(profile, Profile(), [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


def test_a_core_past_its_channels_is_a_core_s_shortfall_under_either_placer(device):
    """The RoPE pair on one core as circuits: each placer's refusal names a core tile short of channels, which the build and fit retry with packets."""
    recording, producer, consumer = _rope_into_rope()
    joined = Profile()
    joined.add_entry(
        Entry(root=_joined_region(member(producer), member(consumer), "y", "x"))
    )
    _, (fusion,) = composed(recording, joined)
    circuits = dataclasses.replace(fusion, packets=False)
    members = {
        str(s): OperatorDesign(recording.steps[s].op.resolved()) for s in fusion.steps
    }
    for placer in (SEQUENTIAL, ANNEALED):
        refused = fits(members, fusion=circuits, placer=placer)
        assert refused is not None and core_short(refused, device), refused


# A core constrained to column 0 takes two fills; its peer, constrained to
# column 5, is no neighbour, so their fifo needs a third input channel.
_CONSTRAINED_PEER = """
module {
  aie.device(npu2) {
    %s0 = aie.logical_tile<ShimNOCTile>(?, ?)
    %s1 = aie.logical_tile<ShimNOCTile>(?, ?)
    %s2 = aie.logical_tile<ShimNOCTile>(?, ?)
    %b = aie.logical_tile<CoreTile>(5, ?)
    %a = aie.logical_tile<CoreTile>(0, ?)
    aie.objectfifo @x2 (%s2, {%b}, 2 : i32) : !aie.objectfifo<memref<16xi32>>
    aie.objectfifo @x0 (%s0, {%a}, 2 : i32) : !aie.objectfifo<memref<16xi32>>
    aie.objectfifo @x1 (%s1, {%a}, 2 : i32) : !aie.objectfifo<memref<16xi32>>
    aie.objectfifo @p (%b, {%a}, 2 : i32) : !aie.objectfifo<memref<16xi32>>
  }
}
"""


@pytest.mark.parametrize(
    "device", [pytest.param("npu2", id="device_npu2")], indirect=True
)
def test_a_constrained_core_past_its_peers_channels_is_a_core_s_shortfall(device):
    """A constrained core whose compute peer leaves it no channel is a core's shortfall, which the build and fit retry."""
    refused = places(ir.Module.parse(_CONSTRAINED_PEER, ir.Context()), SEQUENTIAL)
    assert refused is not None and "matching constraint" in refused
    assert core_short(refused, device), refused


# A memtile distributing to seven cores: one past its six sending channels.
_MEMTILE_SHORT = """module {
  aie.device(npu2_1col) {
    %s = aie.tile(0, 0)
    %m = aie.tile(0, 1)
    %c2 = aie.tile(0, 2)
    %c3 = aie.tile(0, 3)
    %c4 = aie.tile(0, 4)
    %c5 = aie.tile(0, 5)
    aie.objectfifo @in (%s, {%m}, 2 : i32) : !aie.objectfifo<memref<112xi32>>
    aie.objectfifo @o0 (%m, {%c2}, 2 : i32) : !aie.objectfifo<memref<16xi32>>
    aie.objectfifo @o1 (%m, {%c2}, 2 : i32) : !aie.objectfifo<memref<16xi32>>
    aie.objectfifo @o2 (%m, {%c3}, 2 : i32) : !aie.objectfifo<memref<16xi32>>
    aie.objectfifo @o3 (%m, {%c3}, 2 : i32) : !aie.objectfifo<memref<16xi32>>
    aie.objectfifo @o4 (%m, {%c4}, 2 : i32) : !aie.objectfifo<memref<16xi32>>
    aie.objectfifo @o5 (%m, {%c4}, 2 : i32) : !aie.objectfifo<memref<16xi32>>
    aie.objectfifo @o6 (%m, {%c5}, 2 : i32) : !aie.objectfifo<memref<16xi32>>
    aie.objectfifo.link [@in] -> [@o0, @o1, @o2, @o3, @o4, @o5, @o6] ([] [0, 16, 32, 48, 64, 80, 96])
    aie.core(%c2) {
      %o0e = aie.objectfifo.acquire @o0(Consume, 1) : memref<16xi32>
      aie.objectfifo.release @o0(Consume, 1)
      %o1e = aie.objectfifo.acquire @o1(Consume, 1) : memref<16xi32>
      aie.objectfifo.release @o1(Consume, 1)
      aie.end
    }
    aie.core(%c3) {
      %o2e = aie.objectfifo.acquire @o2(Consume, 1) : memref<16xi32>
      aie.objectfifo.release @o2(Consume, 1)
      %o3e = aie.objectfifo.acquire @o3(Consume, 1) : memref<16xi32>
      aie.objectfifo.release @o3(Consume, 1)
      aie.end
    }
    aie.core(%c4) {
      %o4e = aie.objectfifo.acquire @o4(Consume, 1) : memref<16xi32>
      aie.objectfifo.release @o4(Consume, 1)
      %o5e = aie.objectfifo.acquire @o5(Consume, 1) : memref<16xi32>
      aie.objectfifo.release @o5(Consume, 1)
      aie.end
    }
    aie.core(%c5) {
      %o6e = aie.objectfifo.acquire @o6(Consume, 1) : memref<16xi32>
      aie.objectfifo.release @o6(Consume, 1)
      aie.end
    }
  }
}
"""


@pytest.mark.parametrize(
    "device", [pytest.param("npu2", id="device_npu2")], indirect=True
)
def test_a_memtile_past_its_channels_is_no_core_s_shortfall(device):
    """The allocator's refusal of a memtile past its sending channels names the memtile in a note, so sharing a core's channel is not retried for it."""
    refused = places(ir.Module.parse(_MEMTILE_SHORT, ir.Context()), SEQUENTIAL)
    assert refused is not None and "DMA channel exceeded" in refused
    assert not core_short(refused, device), refused


def test_a_held_line_read_by_its_lane_s_readers_is_an_end_a_call_deep(device):
    """RowwiseAdd's held row, built with a reader a core (``fifos(readers=)``), is an end that may share its core's channel.

    ``fifos()`` shares it as a broadcast out of order onto each reader's
    input channel 0.
    """
    array = BuiltArray(
        OperatorDesign(
            RowwiseAdd(
                rows=1, num_aie_columns=1, num_channels=1, tile_size=2048
            ).resolved()
        )
    )
    on_cores = Counter(
        id(h.object_fifo)
        for w in array.workers
        for h in w.fifos
        if isinstance(h, ObjectFifoHandle)
    )
    names = {b.name for b, *_ in call_ends(array, on_cores, (), device)}
    assert "row" in names


def test_fit_and_the_build_take_one_placer_and_transport(device):
    """Fit and the build choose a fusion's placer and transport alike (``compose.placement``): the RoPE pair on one core places only as packets."""
    recording, producer, consumer = _rope_into_rope()
    joined = Profile()
    joined.add_entry(
        Entry(root=_joined_region(member(producer), member(consumer), "y", "x"))
    )
    _, (fusion,) = composed(recording, joined)
    designs = [OperatorDesign(recording.steps[s].op.resolved()) for s in fusion.steps]
    placer, chosen, refused = placer_and_transport(fusion, designs)
    assert refused is None and chosen.packets
    built = fits(
        {str(s): d for s, d in zip(fusion.steps, designs)},
        fusion=chosen,
        placer=placer,
    )
    assert built is None, built


def _ropes_on_one_core(n: int) -> tuple[Recording, Region]:
    """Return ``n`` RoPEs in a chain, each with angles of its own, on one worker."""
    ropes = [RoPE(rows=1, cols=M, angle_rows=1) for _ in range(n)]
    names = ["x", *(f"r{i}" for i in range(1, n)), "out"]
    recording = Recording.of_steps(
        "ropes_on_one_core",
        sequences.steps(
            *((r, names[i], f"angles{i}", names[i + 1]) for i, r in enumerate(ropes))
        ),
        ["x", *(f"angles{i}" for i in range(n))],
        ["out"],
    )
    region = Region(
        parts=tuple(member(r) for r in ropes),
        edges=tuple(CompositionEdge(i, "y", i + 1, "x") for i in range(n - 1)),
        workers=(tuple(range(n)),),
    )
    return recording, region


def test_three_ropes_on_one_core_fit_behind_one_barrier(device):
    """Three RoPEs on one core fit: one barrier, not one a step, beside their seven pools."""
    recording, region = _ropes_on_one_core(3)
    profile = Profile()
    profile.add_entry(Entry(region))
    verdict = fit(profile, [Timed(recording)], device)
    assert verdict.ok, verdict.why


def test_four_ropes_on_one_core_place_their_core_only_locks_on_a_free_tile(device):
    """Four RoPEs on one core fit, the lock pairs only the core touches homed on a free core tile beside it.

    The pools their DMAs fill or drain hold 12 locks and the barrier one,
    within a core tile's 16; the three lanes between the steps, filled and
    drained by the core alone, take 6 more, which the placer homes on a
    core tile it declares (COMPILER-FAILURES #24).
    """
    recording, region = _ropes_on_one_core(4)
    profile = Profile()
    profile.add_entry(Entry(region))
    verdict = fit(
        profile, [Timed(recording)], device, placements=("sequential", "sa:1")
    )
    assert verdict.ok, verdict.why


@pytest.mark.supported_devices("npu2")
def test_three_ropes_on_one_core_are_bit_identical(device):
    """Three RoPEs on one core, behind one barrier, are bit-identical to the steps run apart."""
    recording, region = _ropes_on_one_core(3)
    profile = Profile()
    profile.add_entry(Entry(region))
    result = check(profile, Profile(), [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.parametrize(
    ("phases", "barriers"), [(None, 1), ((0, 1), 2)], ids=["one_phase", "two_phases"]
)
def test_steps_on_one_core_read_their_words_behind_one_barrier_a_phase(
    phases, barriers, device
):
    """The RoPE pair on one core takes one barrier lock a phase, not a step, opened once the phase's words are all written."""
    recording, producer, consumer = _rope_into_rope()
    joined = Profile()
    joined.add_entry(
        Entry(root=_joined_region(member(producer), member(consumer), "y", "x"))
    )
    _, (fusion,) = composed(recording, joined)
    if phases is not None:
        fusion = dataclasses.replace(fusion, phased=True, phases=phases)
    designs = [OperatorDesign(recording.steps[s].op.resolved()) for s in fusion.steps]
    configured, _ = fused_configuration("joined", fusion, designs)
    text = str(
        Program.compose([configured], entry=configured.runtimes[0]).resolve_program()
    )
    sequence = text[text.index("aie.runtime_sequence") :]
    assert sequence.count("aiex.set_lock") == barriers
    assert sequence.index("aiex.npu.rtp_write(@buffer_1") < sequence.rindex(
        "aiex.set_lock"
    )


@pytest.mark.supported_devices("npu2")
def test_more_than_a_core_s_two_input_channels_sharing_one_is_bit_identical(device):
    """The RoPE into RoPE on one core, two of its three inputs sharing one channel by packets, is bit-identical to the two run apart."""
    recording, producer, consumer = _rope_into_rope()
    joined = Profile()
    joined.add_entry(
        Entry(root=_joined_region(member(producer), member(consumer), "y", "x"))
    )
    result = check(joined, Profile(), [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.supported_devices("npu2")
def test_a_fan_in_consumer_on_its_producer_s_core_rides_its_input_and_is_bit_identical(
    device,
):
    """``gate`` and the multiply joined, ``up`` recorded between them, are bit-identical to the steps apart.

    Gathered, the multiply folds into ``gate``'s GEMV, ``up``'s output its
    extra input.
    """
    region = _joined_region(
        Member(GEMV, dict(M=M, K=M)),
        Member(ElementwiseMul, dict(size=M)),
        "C",
        "a",
    )
    profile = Profile()
    profile.add_entry(Entry(root=region))
    recording = toys.fan_in_recording("fan_in_rides")
    assert fit(profile, [Timed(recording)], device).ok
    result = check(profile, Profile(), [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.supported_devices("npu1", "npu2")
def test_a_consumer_on_a_repeating_gemv_s_cores_is_bit_identical(device):
    """A consumer on a GEMV's cores under ``repeat`` is bit-identical to the two steps apart.

    ``repeat`` re-reads one matrix of A for each batch it serves, in batch
    order, so GEMV's lanes write C as a batched GEMV's do.
    """
    region = _joined_region(
        Member(GEMV, dict(M=2048, K=2048, repeat=2)),
        Member(ElementwiseAdd, dict(size=2 * 2048)),
        "C",
        "b",
    )
    profile = Profile()
    profile.add_entry(Entry(root=region))
    recording = toys.gemv_add_recording("repeat_folded", M=2048, K=2048, repeat=2)
    calls = [Timed(recording)]
    assert fit(profile, calls, device).ok
    result = check(profile, Profile(), calls, device, Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.supported_devices("npu2")
def test_a_consumer_spliced_into_a_gemms_cores_is_bit_identical(device):
    """A SiLU spliced into a GEMM's cores, each core running it on its own tiles before the memtile joins them, is bit-identical to the two steps run apart."""
    recording, region = toys.gemm_silu_splice("gemm_silu_splice")
    profile = Profile()
    profile.add_entry(Entry(root=region))
    result = check(profile, Profile(), [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.parametrize(
    "size,depth,refused",
    [
        (4096, None, None),
        (4096, 6, "moves 20 objects by DMA"),
        (24576, None, "a buffer descriptor each"),
        (40960, None, "81920 bytes at the least"),
    ],
    ids=["4k", "4k_6_deep", "24k", "40k"],
)
def test_a_chain_s_kept_outputs_on_one_core_wait_or_are_refused_before_placement(
    size, depth, refused, device
):
    """A chain on one core reads two kept outputs beside their writers by DMA and drains three: past its channels, it waits or is refused by the counts.

    Its readers beside their writers take an input channel each, shared by
    none (``compose.call_ends``), so only the host fill may share: too few,
    it waits where the pools a share holds fit, and past a core's
    descriptors or memory the core is refused. A reader beside its writer
    holds the edge's depth, or its fifo's own where it chooses none, as its
    build binds it.
    """
    recording, region = toys.kept_outputs_on_one_core("kept_chain", size, False)
    if depth is not None:
        region = region.deepened(0, depth)
    profile = Profile()
    profile.add_entry(Entry(root=region))
    if refused is None:
        with pytest.raises(NotImplementedError, match="a fill not from the host"):
            fit(profile, [Timed(recording)], device)
        return
    verdict = fit(profile, [Timed(recording)], device)
    assert not verdict.ok and verdict.stage == "counts"
    assert refused in (verdict.why or "")


@pytest.mark.parametrize(
    "columns,paired",
    [((2, 2), [(0, 0), (1, 1)]), ((1, 4), [(0, 0)]), ((2, 4), [(0, 0), (1, 2)])],
    ids=["two_into_two", "one_into_four", "two_into_four"],
)
def test_a_reader_s_lanes_beside_their_writer_are_those_its_cores_join(
    columns, paired, device
):
    """A SiLU and an add on one worker: each SiLU lane's core joins the add lane starting where it starts; the others run on cores of their own.

    Only the joined lanes are read beside their writer: fit keeps their ends
    alone (``compose.call_ends``) and lets the rest share, as the composer
    marks the lanes read on their writer's tile.
    """
    silu = SiLU(size=8192, tile_size=256, num_aie_columns=columns[0])
    add = ElementwiseAdd(size=8192, tile_size=256, num_aie_columns=columns[1])
    recording = Recording.of_steps(
        "pairs",
        sequences.steps((silu, "x", "y"), (add, "y", "r", "z")),
        ["x", "r"],
        ["z"],
    )
    region = Region(
        (member(silu), member(add)),
        (CompositionEdge(0, "y", 1, "a"),),
        workers=((0, 1),),
    )
    derivation = Derivation(region, recording, device)
    ((edge, p, c),) = derivation.wired
    outs, ins = derivation.lanes[p][edge.output], derivation.lanes[c][edge.input]
    assert [
        (outs.index(made), ins.index(read))
        for made, read in derivation.pairs(edge, p, c)
    ] == paired


def test_a_lane_read_beside_its_writer_still_shares_its_other_reader_s_end(device):
    """A SiLU's output read beside it by a ReLU and, on a core of its own, by an add that runs out of inputs: the add's end of it shares the add's channel.

    The add's worker also reads, beside the add, its kept output by DMA, so
    of its four inputs only the SiLU's lane and its two host fills share; a
    reader beside its writer keeps its own end alone (``compose.call_ends``),
    so the composer and fit both share the add's, and it places.
    """
    size, tile = 2048, 1024
    silu = SiLU(size=size, tile_size=tile, num_aie_columns=1)
    relu = ReLU(size=size, tile_size=tile, num_aie_columns=1)
    add, then = (
        ElementwiseAdd(size=size, tile_size=tile, num_aie_columns=1) for _ in range(2)
    )
    outside = ReLU(size=size, tile_size=tile, num_aie_columns=1)
    recording = Recording.of_steps(
        "lane_read_beside_and_apart",
        sequences.steps(
            (silu, "x", "a"),
            (relu, "a", "b"),
            (add, "a", "r", "c"),
            (then, "c", "s", "d"),
            (outside, "c", "e"),
        ),
        ["x", "r", "s"],
        ["b", "d", "e"],
    )
    region = Region(
        parts=(member(silu), member(relu), member(add), member(then)),
        edges=(
            CompositionEdge(0, "y", 1, "x"),
            CompositionEdge(0, "y", 2, "a"),
            CompositionEdge(2, "y", 3, "a"),
        ),
        workers=((0, 1), (2, 3)),
    )
    profile = Profile()
    profile.add_entry(Entry(root=region))
    verdict = fit(profile, [Timed(recording)], device, placements=tuple(BUILT_PLACERS))
    assert verdict.ok, verdict.why


def test_two_steps_reading_one_output_on_its_core_read_it_through_a_pool(device):
    """A SiLU read by a ReLU and a Tanh on its own core: its fifo is a pool there, a whole-object segment and a drains endpoint each, at either transport, and fit takes it.

    One fifo end serves one reader on a core, so the fifo lowers to a pool
    on the core's tile (``ObjectFifo``): the SiLU fills both segments, and
    each reader drains its own under its own lock pair.
    """
    recording, region = toys.fan_out_on_one_core("fan_out_on_one_core", 4096)
    profile = Profile()
    profile.add_entry(Entry(root=region))
    _, fused = composed(recording, profile)
    (fusion,) = [f for f in fused if len(f.steps) > 1]
    designs = [OperatorDesign(recording.steps[s].op.resolved()) for s in fusion.steps]
    for packets in (False, True):
        configured, _ = fused_configuration(
            "fan_out_on_one_core", dataclasses.replace(fusion, packets=packets), designs
        )
        text = str(
            Program.compose(
                [configured], entry=configured.runtimes[0]
            ).resolve_program()
        )
        (pool,) = re.findall(r"aie\.objectfifo\.pool @(\w+)\(%(\w+)\)", text)
        segments = re.findall(
            rf"aie\.objectfifo\.segment @{pool[0]}_s\d+ {{offset = 0 : i32, "
            rf"size = 1024 : i32}}",
            text,
        )
        assert len(segments) == 2, text
        ends = re.findall(
            rf"aie\.objectfifo\.core_endpoint @\w+\(%{pool[1]}\) (fills|drains) "
            rf"@{pool[0]} ",
            text,
        )
        assert sorted(ends) == ["drains", "drains", "fills"], ends
    verdict = fit(profile, [Timed(recording)], device)
    assert verdict.ok, verdict.why


def test_two_steps_reading_one_output_on_its_core_and_one_elsewhere_wait_naming_them(
    device,
):
    """diamond equal later_phase: K and Q's first core read RMSNorm's lane on its core, Q's others apart: the build waits naming them, at either transport.

    Read twice on its writer's core, a fifo is a pool there, which no other
    core reaches.
    """
    _, recording, region, _ = combination_toy(
        device, HandOff.EQUAL, "diamond", "later_phase", "min", "same", "recorded"
    )
    profile = Profile()
    profile.add_entry(Entry(region))
    _, fused = composed(recording, profile)
    (fusion,) = [f for f in fused if len(f.steps) > 1]
    designs = [OperatorDesign(recording.steps[s].op.resolved()) for s in fusion.steps]
    for packets in (False, True):
        with pytest.raises(
            NotImplementedError, match="on one core, and step 1 on another"
        ):
            fused_configuration(
                "diamond", dataclasses.replace(fusion, packets=packets), designs
            )


def test_a_consumer_of_two_producers_on_one_worker_counts_all_three_on_its_core(
    device,
):
    """An add reading a SiLU and a ReLU, the three on one worker, runs on one core: its ends are counted there, past its descriptors.

    The ends it shares hold a call each, as the build shares them.
    """
    recording, region = toys.kept_outputs_on_one_core("kept_fan_in", 24576, True)
    profile = Profile()
    profile.add_entry(Entry(root=region))
    verdict = fit(profile, [Timed(recording)], device)
    assert not verdict.ok and verdict.stage == "counts"
    assert "2 (ElementwiseAdd)'s core" in (verdict.why or "")


@pytest.mark.supported_devices("npu2")
def test_a_residual_add_spliced_into_a_gemm_s_core_takes_turns_and_is_bit_identical(
    device,
):
    """A residual add spliced into a one-core GEMM reads three inputs from memtiles on a core with two channels: two take turns on one, and it is bit-identical.

    Fit counts the add's residual on the GEMM's core, and credits the turns
    the placer gives, so it does not wait.
    """
    recording, region = toys.gemm_residual_splice("gemm_residual_splice")
    profile = Profile()
    profile.add_entry(Entry(root=region))
    result = check(profile, Profile(), [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why
