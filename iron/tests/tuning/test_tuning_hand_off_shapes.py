# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Hand-off shapes: how a producer's lanes map onto a consumer's.

Every ``HandOff`` value, both directions where a direction is meaningful, over
the stream window's chains. A toy realizes its named shape with real lane
counts; the dataflow analysis is what derives that the hand-off is this
shape (``Analysis.hand_off``), never the toy. Every check calls the
composition contract before any compile, build or device use; a test is ``@unbuilt`` while what it calls raises ``NotImplementedError`` (not built yet).
"""

from __future__ import annotations

import dataclasses
import re

import numpy as np
import pytest
from aie import ir
from aie.dialects.aie import WireBundle, get_target_model
from aie.iron import Program
from aie.passmanager import PassManager

from iron.common.declare import Profile
from iron.common.declare.composition import Entry, Hold, Refinement, Region
from iron.common.declare.operand import Staging
from iron.common.design import BuiltArray, OperatorDesign
from iron.common.graph.fusion import composed
from iron.common.graph.record import Recording
from iron.common.graph.sdf import analyze
from iron.common.image.compose import (
    Composition,
    core_counts,
    fits,
    fused_configuration,
    placer_and_transport,
)
from iron.common.image.link import FullELF
from iron.common.image.sequence import Image
from iron.common.image.step import Edge, EdgeKind, Fusion, FusionKind, HandOff
from iron.operators.relu import ReLU
from iron.operators.silu import SiLU
from iron.tests.support import sequences, toys_dataflow
from iron.tests.support.tools import DEVICES
from iron.tests.support.toys_edges import (
    broadcast_weight_to_columns,
    fan_out_norm_qkv,
    gemm_tiles_into_norm_rows,
    halves_in_one_object,
    held_in_l1,
    join_in_pairs,
    join_of_sums_into_one,
    join_of_two_streams,
    join_rows_after_rows,
    join_rows_into_one,
    kept_split_beside_a_deep_join,
    layout_transpose,
    member,
    ratio_rows,
    ratio_three_into_two,
    ratio_three_into_two_from_a_multiply,
    ratio_two_into_three,
    ratio_two_into_three_rows,
    ratio_two_into_three_sliced_too,
    rows_into_rope,
    slices_qkv,
    split_in_two,
    split_into_rows,
    split_into_rows_and_a_memtile_split,
    split_into_rows_read_elsewhere,
    strided_state_written_then_read,
)
from iron.tests.support.tuning import split_core_counts, unbuilt
from iron.tune.autotune import Timed
from iron.tune.search import candidates, check, fit, search

SHAPES = {
    "join_in_pairs": join_in_pairs,
    "split_in_two": split_in_two,
    "ratio_two_into_three": ratio_two_into_three,
    "ratio_three_into_two": ratio_three_into_two,
    "broadcast": broadcast_weight_to_columns,
    "slices_qkv": slices_qkv,
    "layout_transpose": layout_transpose,
}

# The toys whose lane counts are the device's columns', so take the device.
SIZED = {
    "join_in_pairs",
    "split_in_two",
    "ratio_two_into_three",
    "ratio_three_into_two",
    "broadcast",
}

# A name's edges and the HandOff every one of them realizes.
_REALIZES = {
    "join_in_pairs": HandOff.JOIN,
    "split_in_two": HandOff.SPLIT,
    "ratio_two_into_three": HandOff.RATIO,
    "ratio_three_into_two": HandOff.RATIO,
    "broadcast": HandOff.BROADCAST,
    "slices_qkv": HandOff.SLICES,
    "layout_transpose": HandOff.LAYOUT,
}

# Any ratio and broadcast are representable gaps today (operand.py:260-299):
# searchable, strict xfail, compiler-failure entries once the hardware could
# run them and the compiler refuses.
REPRESENTABLE_GAPS = {"ratio_two_into_three", "ratio_three_into_two", "broadcast"}


@pytest.mark.parametrize("shape", sorted(SHAPES))
@pytest.mark.usefixtures("device")
def test_a_hand_off_shape_round_trips_through_the_profile(shape, tmp_path, device):
    """Each hand-off shape round-trips through the profile, and ``candidates`` proposes it."""
    recording, region = SHAPES[shape](device) if shape in SIZED else SHAPES[shape]()
    entry = Entry(region)
    profile = Profile()
    profile.add_entry(entry)
    profile.save(tmp_path / f"handoff_{shape}.json")
    loaded = Profile.load(tmp_path / f"handoff_{shape}.json")
    assert loaded.entries() == [entry]
    start = Profile()
    assert any(
        entry in edit.apply(start).entries()
        for edit in candidates([Timed(recording)], start, device)
    )


@pytest.mark.usefixtures("device")
@pytest.mark.parametrize("shape", sorted(SHAPES))
def test_the_analysis_derives_the_named_hand_off(shape, device):
    """The dataflow analysis derives every edge of each toy as the hand-off its lane counts realize; the toy never states it."""
    recording, region = SHAPES[shape](device) if shape in SIZED else SHAPES[shape]()
    analysis = analyze(region, recording, device)
    assert all(analysis.hand_off[edge] is _REALIZES[shape] for edge in region.edges)


@pytest.mark.parametrize("shape", sorted(SHAPES))
@pytest.mark.supported_devices("npu1", "npu2")
def test_a_hand_off_shape_is_bit_identical_to_the_steps_run_apart(shape, device):
    """Each hand-off shape is bit-identical to the same steps run apart."""
    recording, region = SHAPES[shape](device) if shape in SIZED else SHAPES[shape]()
    profile = Profile()
    profile.add_entry(Entry(region))
    base = Profile()
    result = check(profile, base, [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.supported_devices("npu1", "npu2")
def test_a_split_into_every_column_builds_correctly_or_is_refused_statically_never_hangs(
    device,
):
    """A split from half the columns into all of them (npu2's 4 -> 8, which once hung) either builds correctly or ``fit`` refuses it before any build."""
    recording, region = split_in_two(device)
    profile = Profile()
    profile.add_entry(Entry(region))
    verdict = fit(profile, [Timed(recording)], device)
    if verdict.ok:
        base = Profile()
        result = check(profile, base, [Timed(recording)], device, Refinement.EXACT)
        assert result.ok, result.why


@pytest.mark.extensive
@pytest.mark.supported_devices("npu1", "npu2")
def test_tuner_keeps_the_shape_that_pays_against_narrowing_to_equal_lanes(device):
    """The tuner keeps the join/split shape where it pays, priced against narrowing to equal lanes."""
    recording, _ = join_in_pairs(device)
    start = Profile()
    found = search([Timed(recording)], start, device, budget_s=60.0)
    assert any(isinstance(e.root, Region) and e.root.edges for e in found.entries())


def test_slices_leaving_the_end_of_their_buffer_unread_wait(device):
    """GEMV's ``[q|k|v]`` fused with q's and k's readers alone: not built yet, so ``fit`` waits before any build.

    One memtile split sends each slice on to the next's start and the last
    on to the buffer's end, so v's third, read off the chip, would reach
    k's reader too.
    """
    recording, region = slices_qkv()
    profile = Profile()
    profile.add_entry(Entry(Region(region.parts[:3], region.edges[:2])))
    with pytest.raises(NotImplementedError, match="do not cover"):
        fit(profile, [Timed(recording)], device)


def test_a_restage_over_a_memtiles_memory_is_refused_before_any_build(device):
    """A join restaged through a memtile and held deeper than the memtile's memory is refused before any build."""
    recording, region = join_in_pairs(device)
    (edge,) = region.edges
    region = dataclasses.replace(
        region,
        edges=(dataclasses.replace(edge, kind=EdgeKind.STAGED, depth=1 << 10),),
    )
    profile = Profile()
    profile.add_entry(Entry(region))
    result = fit(profile, [Timed(recording)], device)
    assert not result.ok
    assert result.stage == "counts"
    assert "memtile" in (result.why or "")


def _memtile_receives(device) -> int:
    """Return the lanes one of ``device``'s memtiles receives: its stream switch's DMA destinations."""
    model = get_target_model(device.resolve())
    row = next(r for r in range(model.rows()) if model.is_mem_tile(0, r))
    return model.get_num_dest_switchbox_connections(0, row, WireBundle.DMA)


# The devices where a GEMV at the array's full width drains more lanes than a
# memtile receives.
PAST_A_MEMTILE = [
    pytest.param(name, id=f"device_{name}")
    for name in sorted(DEVICES)
    if DEVICES[name]().cols > _memtile_receives(DEVICES[name]())
]


@pytest.mark.parametrize("device", PAST_A_MEMTILE, indirect=True)
def test_a_restage_over_a_memtiles_channels_is_refused_before_any_build(device):
    """A drain join restages a projection's lanes through a memtile, which joins only as many as it receives.

    All of a full-width projection's lanes joined into one are refused
    before any build; the build joins its drains in runs within them.
    """
    recording, _ = fan_out_norm_qkv(columns=(device.cols,) * 3)
    designs = [OperatorDesign(step.op.resolved()) for step in recording.steps]
    fusion = Fusion(
        FusionKind.STREAM,
        (0, 1, 2, 3),
        tuple(Edge(0, "y", c, "B") for c in (1, 2, 3)),
        packets=True,
    )
    members = {str(j): d for j, d in enumerate(designs)}
    refused = fits(members, fusion=dataclasses.replace(fusion, drains=device.cols))
    assert refused is not None and "MemTile" in refused
    assert (
        1 < placer_and_transport(fusion, designs)[1].drains <= _memtile_receives(device)
    )


@pytest.mark.parametrize("shape", sorted(REPRESENTABLE_GAPS))
def test_any_ratio_and_broadcast_are_representable_but_unbuilt(shape, device):
    """Any-ratio and broadcast hand-offs round-trip and are proposed (searchable), but IRON does not build them yet."""
    recording, region = SHAPES[shape](device) if shape in SIZED else SHAPES[shape]()
    entry = Entry(region)
    profile = Profile()
    profile.add_entry(entry)
    start = Profile()
    assert any(
        entry in edit.apply(start).entries()
        for edit in candidates([Timed(recording)], start, device)
    )


@pytest.mark.supported_devices("npu1", "npu2")
def test_feed_refuses_a_held_input_broadcast_flips_it(device):
    """Broadcast flips ``test_operand_lanes.py``'s ``feed_refuses_a_held_input``: a replicated input is fed where a plain stream is refused."""
    recording, region = broadcast_weight_to_columns(device)
    profile = Profile()
    profile.add_entry(Entry(region))
    base = Profile()
    result = check(profile, base, [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


# Hand-off shapes held in L1, restaged on the cores their two steps share,
# each step taking one input, so each restage fits a core. GEMM's tiles join
# their cores in a memtile, so its layout held in L1 is RMSNorm spliced into
# GEMM's cores; slices held in L1 are views of one core's buffer.
HELD_IN_L1 = {
    "halves_in_one_object": halves_in_one_object,
    "join_rows_into_one": join_rows_into_one,
    "split_into_rows": split_into_rows,
    "split_into_four_rows": lambda: split_into_rows(size=64, rows=4),
    "ratio_two_into_three_rows": ratio_two_into_three_rows,
    "layout_transpose": layout_transpose,
    "gemm_tiles_into_norm_rows": gemm_tiles_into_norm_rows,
}

# Each device's L1-held shapes the composer builds bit-identical there.
_BUILT_IN_L1: dict[str, set[str]] = {
    "npu1": {
        "halves_in_one_object",
        "join_rows_into_one",
        "ratio_two_into_three_rows",
        "split_into_rows",
        "split_into_four_rows",
    },
    "npu2": {
        "halves_in_one_object",
        "join_rows_into_one",
        "ratio_two_into_three_rows",
        "split_into_rows",
        # Its three pieces leaving the SiLU's core share one output channel.
        "split_into_four_rows",
        # GEMM's cores' tiles join on a free core tile beside RMSNorm's core,
        # which drains their rows there in place.
        "layout_transpose",
        "gemm_tiles_into_norm_rows",
    },
}

# Each device's L1-held shapes fit refuses by a core tile's budget, and the
# budget: npu1's chained de-block of each GEMM tile takes more descriptors
# than a core has.
_REFUSED_IN_L1: dict[str, dict[str, str]] = {
    "npu1": {
        "layout_transpose": "takes 22 buffer descriptors on core 0",
        "gemm_tiles_into_norm_rows": "takes 22 buffer descriptors on core 0",
    },
    "npu2": {},
}


@pytest.mark.parametrize(
    ("device", "shape"),
    [
        pytest.param(
            name,
            s,
            id=f"device_{name}-shape_{s}",
            marks=(
                () if s in _BUILT_IN_L1[name] | _REFUSED_IN_L1[name].keys() else unbuilt
            ),
        )
        for name in sorted(DEVICES)
        for s in sorted(HELD_IN_L1)
    ],
    indirect=["device"],
)
@pytest.mark.supported_devices("npu1", "npu2")
def test_a_hand_off_shape_held_in_l1_is_bit_identical_to_the_steps_run_apart(
    shape, device
):
    """Each hand-off shape held in L1, on the cores its steps share, is bit-identical to the steps run apart, or refused by the budget it is past."""
    recording, region = held_in_l1(*HELD_IN_L1[shape]())
    profile = Profile()
    profile.add_entry(Entry(region))
    refused = _REFUSED_IN_L1[device.name].get(shape)
    if refused is not None:
        verdict = fit(profile, [Timed(recording)], device)
        assert not verdict.ok and verdict.stage == "counts", verdict
        assert refused in (verdict.why or ""), verdict.why
        return
    base = Profile()
    result = check(profile, base, [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


def _refused_in_l1(recording, region, device, past):
    """Assert ``fit`` refuses ``region`` by the counts, a restage held in L1 ``past`` a core tile's budget."""
    profile = Profile()
    profile.add_entry(Entry(region))
    result = fit(profile, [Timed(recording)], device)
    assert not result.ok
    assert result.stage == "counts"
    assert "restaged in L1" in (result.why or "")
    assert past in (result.why or "")


def test_slices_held_in_l1_sharing_a_core_s_output_channel_are_refused_by_its_descriptors(
    device,
):
    """GEMV's ``[q|k|v]`` held in L1 drains q, k and v from one core: refused by its buffer descriptors.

    Two of the drains share its output channel, each holding a call, past a
    core tile's descriptors.
    """
    recording, region = held_in_l1(*slices_qkv())
    profile = Profile()
    profile.add_entry(Entry(region))
    result = fit(profile, [Timed(recording)], device)
    assert not result.ok
    assert result.stage == "counts"
    assert "a buffer descriptor each" in (result.why or "")


@pytest.mark.supported_devices("npu1", "npu2")
def test_a_restage_held_in_l1_on_a_core_taking_three_inputs_is_bit_identical(device):
    """A ratio held in L1 whose joining core takes three inputs of its own is bit-identical to its steps run apart.

    The core runs GEMV's first core and the multiply's first lane: GEMV's
    ``A`` and ``B`` and the multiply's ``b`` each reach it by DMA. ``A``
    shared a call deep is past a memtile's descriptors, so ``B``, a host
    fill every GEMV core reads, shares a channel with ``b`` instead: a
    memtile broadcasts it out of order onto each reader's input channel 0.
    """
    recording, region = held_in_l1(*ratio_two_into_three(device))
    profile = Profile()
    profile.add_entry(Entry(region))
    result = check(profile, Profile(), [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


def test_a_fill_every_core_reads_shares_each_reader_s_channel_out_of_order(device):
    """The ratio held in L1, its joining core taking three inputs: GEMV's ``B``, every core's, fits broadcast out of order onto each reader's input channel 0.

    Fit counts it shared on core 0 beside the multiply's ``b``, ``A`` alone
    on the other channel, and the build broadcasts it from a memtile so.
    """
    recording, region = held_in_l1(*ratio_two_into_three(device))
    profile = Profile()
    profile.add_entry(Entry(region))
    result = fit(profile, [Timed(recording)], device)
    assert result.ok, result.why
    (fusion,) = result.fused
    designs = [OperatorDesign(recording.steps[s].op.resolved()) for s in fusion.steps]
    _, fusion, refused = placer_and_transport(fusion, designs)
    assert refused is None, refused
    configured, _ = fused_configuration("ratio", fusion, designs)
    text = str(
        Program.compose([configured], entry=configured.runtimes[0]).resolve_program()
    )
    assert re.search(
        r"cons_ports = \[#aie\.end_port<DMA : 0>(, #aie\.end_port<DMA : 0>)+\], "
        r"transport = #aie\.transport<dma, packet = #aie\.packet_info<>, "
        r"out_of_order = true>",
        text,
    )


def test_an_output_a_slice_reads_too_delivers_no_slot_to_its_join_in_l1(device):
    """The ratio held in L1, its GEMV's output read in part by a SiLU too: no lane delivers its slot, in fit as in the composer, so both wait on the slot gap."""
    recording, region = ratio_two_into_three_sliced_too(device)
    profile = Profile()
    profile.add_entry(Entry(region))
    with pytest.raises(NotImplementedError, match="slot of several objects"):
        fit(profile, [Timed(recording)], device)
    _, (fusion,) = composed(recording, profile)
    designs = [OperatorDesign(recording.steps[s].op.resolved()) for s in fusion.steps]
    with pytest.raises(NotImplementedError, match="slot of several objects"):
        fused_configuration("sliced_too", fusion, designs)


def test_a_restage_held_in_l1_past_a_cores_memory_is_refused_before_any_build(
    device,
):
    """A join held in L1 whose rounds, deep enough, outgrow the joining core's memory is refused before any build.

    Homed on its other lane's core instead, the pool outgrows that core's
    memory too.
    """
    _refused_in_l1(
        *held_in_l1(*join_rows_into_one(size=1024), depth=16), device, "bytes"
    )


# A split as wide as npu2's array.
WIDE = [pytest.param("npu2", id="device_npu2")]


@pytest.mark.parametrize("device", WIDE, indirect=True)
def test_a_split_held_in_l1_past_a_cores_buffer_descriptors_is_refused_however_its_pieces_share_a_channel(
    device,
):
    """One lane split into eight held in L1: its seven pieces could share an output channel by packets, but their descriptors are past a core's."""
    _refused_in_l1(
        *held_in_l1(*split_into_rows(size=64, rows=8)), device, "buffer descriptors"
    )


def test_a_split_held_in_l1_past_a_cores_output_channels_shares_one_by_packets(
    device,
):
    """One lane split into four held in L1 sends three pieces, past a core's output channels on circuits: fit counts them one packet-shared channel."""
    recording, region = held_in_l1(*split_into_rows(size=64, rows=4))
    profile = Profile()
    profile.add_entry(Entry(region))
    result = fit(profile, [Timed(recording)], device)
    assert result.ok, result.why


# Ratios held in L1 whose circuits run a core short of channels: three
# pieces leaving a producer core that runs no consumer lane, and a join on
# a core reading the multiply's two inputs too.
SHARING_IN_L1 = {
    "three_into_five_rows": ratio_rows,
    "three_into_two_from_a_multiply": ratio_three_into_two_from_a_multiply,
}


@pytest.mark.parametrize("device", WIDE, indirect=True)
@pytest.mark.parametrize("shape", sorted(SHARING_IN_L1))
def test_a_ratio_held_in_l1_past_a_cores_channels_fits_as_the_build_shares_them(
    shape, device
):
    """Fit counts a core's channels as the build shares them, on any core.

    The lone core's pieces are pushed on one output channel; the joining
    core's inputs a call deep arrive out of order with its pieces on one.
    """
    recording, region = held_in_l1(*SHARING_IN_L1[shape]())
    profile = Profile()
    profile.add_entry(Entry(region))
    result = fit(profile, [Timed(recording)], device)
    assert result.ok, result.why


@pytest.mark.supported_devices("npu2")
@pytest.mark.parametrize("shape", sorted(SHARING_IN_L1))
def test_a_ratio_held_in_l1_sharing_a_cores_channel_is_bit_identical(shape, device):
    """Each ratio held in L1 sharing a core's channel is bit-identical to the steps run apart."""
    recording, region = held_in_l1(*SHARING_IN_L1[shape]())
    profile = Profile()
    profile.add_entry(Entry(region))
    result = check(profile, Profile(), [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


def test_a_join_held_in_l1_past_a_cores_buffer_descriptors_is_refused_before_any_build(
    device,
):
    """Three lanes joined into one held in L1, deep: the lanes arriving by DMA take a buffer descriptor a round, past the core's.

    Homed on another lane's core instead, the third lane still lands there by
    DMA, past that core's too.
    """
    _refused_in_l1(
        *held_in_l1(*join_rows_into_one(size=64, rows=3), depth=16),
        device,
        "buffer descriptors",
    )


@pytest.mark.parametrize("depth", [3, 13])
def test_a_join_between_two_cores_is_homed_where_the_counts_fit(device, depth):
    """Two lanes joined into one held in L1 keep the join on the joining core where it fits there, and home it on the other lane's core where it does not.

    Three deep, the joining core takes its lane's pieces by DMA within its
    descriptors; thirteen deep it would take 17, so the join's pool goes to
    the other lane's core, which writes it in place and the joining core
    reads it there, neither by DMA.
    """
    recording, region = held_in_l1(*join_rows_into_one(size=64), depth=depth)
    profile = Profile()
    profile.add_entry(Entry(region))
    verdict = fit(profile, [Timed(recording)], device)
    assert verdict.ok, verdict.why
    _, (fusion,) = composed(recording, profile)
    designs = [OperatorDesign(recording.steps[s].op.resolved()) for s in fusion.steps]
    configured, _ = fused_configuration("l1", fusion, designs)
    module = Program.compose(
        [configured], entry=configured.runtimes[0]
    ).resolve_program()
    text = str(module)
    (other,) = re.findall(r"aie\.objectfifo @made_4\((%\w+),", text)
    homes = set(re.findall(r"aie\.objectfifo\.allocate @\w+\((%\w+)\)", text))
    assert (homes == {other}) == (depth == 13), (depth, homes, other)
    model = get_target_model(device.resolve())
    row = next(r for r in range(model.rows()) if model.is_core_tile(0, r))
    assert all(
        c.bds <= model.get_num_bds(0, row) for c in core_counts(module, device).values()
    )


def test_a_join_past_its_cores_memory_alone_is_homed_on_the_other_lanes_core(device):
    """Two lanes of 2048 joined in L1 six deep: the joining core's memory alone is past, so the join's pool goes to the other lane's core.

    The joining core's locks and descriptors fit. Kept on it, the pool and
    that core's own fifos take 74760 bytes, past 65536; homed, the other
    lane's core takes 58372.
    """
    recording, region = held_in_l1(*join_rows_into_one(size=2048), depth=6)
    profile = Profile()
    profile.add_entry(Entry(region))
    verdict = fit(profile, [Timed(recording)], device)
    assert verdict.ok, verdict.why
    _, (fusion,) = composed(recording, profile)
    designs = [OperatorDesign(recording.steps[s].op.resolved()) for s in fusion.steps]
    configured, _ = fused_configuration("l1", fusion, designs)
    module = Program.compose(
        [configured], entry=configured.runtimes[0]
    ).resolve_program()
    text = str(module)
    (other,) = re.findall(r"aie\.objectfifo @made_4\((%\w+),", text)
    assert set(re.findall(r"aie\.objectfifo\.allocate @\w+\((%\w+)\)", text)) == {other}
    memory = get_target_model(device.resolve()).get_local_memory_size()
    assert all(c.bytes <= memory for c in core_counts(module, device).values())


def test_core_counts_agree_with_the_split_pools_of_a_join_kept_on_its_core(device):
    """Two lanes joined into one held in L1 three deep, kept on the joining core: each core's DMA locks and descriptors are the split's (``split_core_counts``).

    The other lane's piece, given no depth at its writer and linked through
    the joining core's DMA, is a pool of the writer's largest acquire and one
    more there.
    """
    recording, region = held_in_l1(*join_rows_into_one(size=64), depth=3)
    profile = Profile()
    profile.add_entry(Entry(region))
    _, (fusion,) = composed(recording, profile)
    designs = [OperatorDesign(recording.steps[s].op.resolved()) for s in fusion.steps]
    configured, _ = fused_configuration("l1", fusion, designs)
    module = Program.compose(
        [configured], entry=configured.runtimes[0]
    ).resolve_program()
    assert re.search(r"aie\.objectfifo @made_4\([^\n]*\[0 : i32", str(module))
    assert split_core_counts(str(module)) == sorted(
        (c.locks, c.bds)
        for c in core_counts(module, device).values()
        if c.locks or c.bds
    )


def test_core_counts_take_a_homed_join_s_pool_at_its_deepest_end(device):
    """Three lanes joined in L1 one deep, homed on the second lane's core: the pool is as deep as the end reading it there.

    The joining core reads it two deep, so the third lane lands two rounds
    in it by DMA, as the split lays it (``split_core_counts``).
    """
    recording, region = held_in_l1(*join_rows_into_one(size=64, rows=3), depth=1)
    profile = Profile()
    profile.add_entry(Entry(region))
    _, (fusion,) = composed(recording, profile)
    designs = [OperatorDesign(recording.steps[s].op.resolved()) for s in fusion.steps]
    configured, _ = fused_configuration(
        "l1", fusion, designs, homed={(1, "x"): {("join", 0): 1}}
    )
    module = Program.compose(
        [configured], entry=configured.runtimes[0]
    ).resolve_program()
    assert re.search(r"aie\.objectfifo @fifo\([^\n]*\[1 : i32, 2 : i32\]", str(module))
    assert split_core_counts(str(module)) == sorted(
        (c.locks, c.bds)
        for c in core_counts(module, device).values()
        if c.locks or c.bds
    )


@pytest.mark.supported_devices("npu1", "npu2")
def test_a_join_homed_on_its_other_lanes_core_is_bit_identical(device):
    """Two lanes joined into one held in L1 thirteen deep, its pool homed on the other lane's core, is bit-identical to the steps run apart."""
    recording, region = held_in_l1(*join_rows_into_one(size=64), depth=13)
    profile = Profile()
    profile.add_entry(Entry(region))
    result = check(profile, Profile(), [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


def _composed_in_l1(recording, region):
    """Compose ``region``'s one fusion as the build does; return its arrays."""
    profile = Profile()
    profile.add_entry(Entry(region))
    _, (fusion,) = composed(recording, profile)
    designs = [OperatorDesign(recording.steps[s].op.resolved()) for s in fusion.steps]
    _, arrays = fused_configuration("l1", fusion, designs)
    return arrays


def test_halves_held_in_l1_compose_their_split_on_the_source_lane_s_core(device):
    """Two halves of one object held in L1 compose: the slices' split links on the source lane's core, which no homing moves."""
    recording, region = held_in_l1(*halves_in_one_object())
    profile = Profile()
    profile.add_entry(Entry(region))
    _, (fusion,) = composed(recording, profile)
    assert fusion.slices
    designs = [OperatorDesign(recording.steps[s].op.resolved()) for s in fusion.steps]
    configured, _ = fused_configuration("l1", fusion, designs)
    text = str(
        Program.compose([configured], entry=configured.runtimes[0]).resolve_program()
    )
    assert re.search(r"aie\.objectfifo\.link \[@\w+\] -> \[@\w+, @\w+\]", text)


def test_a_restage_held_in_l1_is_as_deep_as_its_chosen_depth(device):
    """A join held in L1 three deep builds its pool three rounds deep, as fit counts it."""
    recording, region = held_in_l1(*join_rows_into_one(), depth=3)
    arrays = _composed_in_l1(recording, region)
    (sink,) = [b for b in arrays[1].op.buffers if b.name == "x"]
    assert [f.depth for f in sink.staged] == [3]


def test_a_restage_held_in_l1_links_on_the_core_its_reader_runs_on(device):
    """A join held in L1 whose producer shares its cores with an earlier step links on the core the three run on, whichever body leads it."""
    recording, region = held_in_l1(*join_rows_after_rows())
    arrays = _composed_in_l1(recording, region)
    (sink,) = [b for b in arrays[2].op.buffers if b.name == "x"]
    (fifo,) = sink.staged
    (core,) = [
        w
        for a in arrays
        for w in a.workers
        if any(h.object_fifo is fifo for h in w.fifos)
    ]
    assert fifo.delegate_tile is core.tile


def test_a_restage_held_in_l1_counts_no_channel_for_edges_on_chip(device):
    """An add fed core to core by two SiLUs, its lanes joined in L1: the add's streamed inputs may be its neighbours' memory, so the counts do not refuse it."""
    recording, region = join_of_two_streams()
    profile = Profile()
    profile.add_entry(Entry(region))
    try:
        result = fit(profile, [Timed(recording)], device)
    except NotImplementedError as e:
        assert "restage held in L1" not in str(e)
        return
    assert result.ok, result.why


def test_a_split_held_in_l1_of_an_output_read_elsewhere_too_is_its_lanes_pool(
    device,
):
    """A split held in L1 of an output a third step reads too keeps the SiLU's lane as the split's pool on its core, and places.

    The other SiLU drains a whole-object segment of that pool, in place
    beside it or by a broadcast, so nothing moves back into the core.
    """
    recording, region = split_into_rows_read_elsewhere()
    profile = Profile()
    profile.add_entry(Entry(region.held(0, Hold.L1).deepened(0, 2)))
    _, (fusion,) = composed(recording, profile)
    designs = [OperatorDesign(recording.steps[s].op.resolved()) for s in fusion.steps]
    _, chosen, refused = placer_and_transport(fusion, designs)
    assert refused is None, refused
    _, arrays = fused_configuration("l1", chosen, designs)
    (source,) = [b for b in arrays[0].op.buffers if b.name == "y"]
    (lane,) = source.lane_fifos
    (writer,) = [
        w for w in arrays[0].workers if any(h.object_fifo is lane for h in w.fifos)
    ]
    assert lane.delegate_tile is writer.tile


def test_a_lane_two_links_read_whose_pools_it_owns_is_kept_in_place_for_neither(
    device,
):
    """A SiLU's lane split held in L1 for one RMSNorm and through a memtile for another: two distributes read it, each pool its own.

    The allocate takes the lane for one of them at most, so it is kept in
    place for neither: the held split's pool is filled from it by DMA, and
    the region places.
    """
    recording, region = split_into_rows_and_a_memtile_split()
    profile = Profile()
    profile.add_entry(Entry(region.held(0, Hold.L1).deepened(0, 2)))
    _, (fusion,) = composed(recording, profile)
    designs = [OperatorDesign(recording.steps[s].op.resolved()) for s in fusion.steps]
    _, chosen, refused = placer_and_transport(fusion, designs)
    assert refused is None, refused
    _, arrays = fused_configuration("l1", chosen, designs)
    (source,) = [b for b in arrays[0].op.buffers if b.name == "y"]
    (lane,) = source.lane_fifos
    reading = [link for link in lane.links if link.srcs[0].object_fifo is lane]
    assert [len(link.dsts) for link in reading] == [2, 2]
    assert lane.delegate_tile is None


def _read_elsewhere_all_held() -> tuple[Recording, Region]:
    """Return the split read elsewhere with both edges held in L1: the three steps on one worker."""
    recording, region = split_into_rows_read_elsewhere()
    return recording, region.held(0, Hold.L1).deepened(0, 2).held(1, Hold.L1).deepened(
        1, 2
    )


def test_a_split_read_elsewhere_on_one_worker_with_its_reader_builds(device):
    """Every edge of the read-elsewhere split held in L1 puts the reading SiLU on the split's core.

    It reads the lane through its own end there, beside the split's.
    """
    recording, region = _read_elsewhere_all_held()
    profile = Profile()
    profile.add_entry(Entry(region))
    verdict = fit(profile, [Timed(recording)], device)
    assert verdict.ok, verdict.why
    _, (fusion,) = composed(recording, profile)
    designs = [OperatorDesign(recording.steps[s].op.resolved()) for s in fusion.steps]
    _, chosen, refused = placer_and_transport(fusion, designs)
    assert refused is None, refused
    configured, _ = fused_configuration("l1", chosen, designs)
    Program.compose([configured], entry=configured.runtimes[0]).resolve_program()


@pytest.mark.supported_devices("npu2")
def test_a_split_read_elsewhere_on_one_worker_with_its_reader_is_bit_identical(
    device,
):
    """The read-elsewhere split with every edge held in L1, three steps on one worker, is bit-identical to the steps run apart."""
    recording, region = _read_elsewhere_all_held()
    profile = Profile()
    profile.add_entry(Entry(region))
    result = check(profile, Profile(), [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.supported_devices("npu2")
def test_a_restage_held_in_l1_of_an_output_read_elsewhere_too_is_bit_identical(
    device,
):
    """A split held in L1 of an output a third step reads too is bit-identical to the steps run apart.

    The SiLU's lane is the split's pool on its own core, the other SiLU
    draining a whole-object segment of it, and its core's outputs, the
    split's pieces and its row's drain, share one output channel by
    packets.
    """
    recording, region = split_into_rows_read_elsewhere()
    profile = Profile()
    profile.add_entry(Entry(region.held(0, Hold.L1).deepened(0, 2)))
    result = check(profile, Profile(), [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


def test_a_restage_held_in_l1_of_an_output_kept_too_waits(device):
    """A split held in L1 of an output the host also drains is not built yet: fit waits rather than counting it."""
    recording, region = held_in_l1(*split_into_rows(keep=True))
    profile = Profile()
    profile.add_entry(Entry(region))
    with pytest.raises(NotImplementedError, match="read elsewhere too"):
        fit(profile, [Timed(recording)], device)


def test_gemm_cores_restaged_on_their_reader_s_core_join_beside_it(device):
    """GEMM's tiles held in L1 as RMSNorm's rows: GEMM's cores' tiles join on a free core tile beside RMSNorm's core, whose rows it drains there in place.

    RMSNorm is no splice, so GEMM's cores are restaged on its core, each
    de-blocking its tiles as their join would (a chain of four descriptors
    a tile). Every tile lands by DMA, so the join's pool sits beside the
    core RMSNorm shares with GEMM's first, which reads each row of it in
    place, a piece of the round's object at a time.
    """
    arrays = _composed_in_l1(*held_in_l1(*layout_transpose()))
    (sink,) = [b for b in arrays[1].op.buffers if b.name == "x"]
    (fifo,) = sink.staged
    (core,) = [
        w
        for a in arrays
        for w in a.workers
        if any(h.object_fifo is fifo for h in w.fifos)
    ]
    assert fifo.delegate_tile is not None and fifo.delegate_tile is not core.tile
    assert all(fifo.delegate_tile is not w.tile for a in arrays for w in a.workers)
    assert fifo.consumer_obj_type != fifo.obj_type


def test_gemm_cores_held_on_their_reader_s_core_are_the_restage_s_lanes(device):
    """The analysis takes GEMM's two cores, not its one joined lane, as what RMSNorm's lane restaged in L1 reads: two lanes joined into one."""
    recording, region = held_in_l1(*layout_transpose())
    (edge,) = region.edges
    assert analyze(region, recording, device).hand_off[edge] is HandOff.JOIN


@pytest.mark.parametrize(
    "device", [pytest.param("npu1", id="device_npu1")], indirect=True
)
def test_a_joined_core_s_own_fifo_is_counted_as_deep_as_its_join_keeps_it(device):
    """GEMM's cores into two norm rows held in L1 one deep: each core's own fifo is two deep all the same, as GEMM's join keeps it.

    So on npu1 its chained de-block takes 2 x 8 descriptors, and core 0's 22
    are past its 16 (its row's landing is the free core tile's beside it).
    """
    recording, region = held_in_l1(*gemm_tiles_into_norm_rows(), depth=1)
    profile = Profile()
    profile.add_entry(Entry(region))
    result = fit(profile, [Timed(recording)], device)
    assert not result.ok and result.stage == "counts", result
    assert "takes 22 buffer descriptors on core 0" in (result.why or "")


@pytest.mark.parametrize("lanes", [2, 3])
def test_a_join_held_in_l1_shares_an_input_channel_with_its_core_s_own_inputs(
    lanes, device
):
    """An add's lanes joined into one held in L1: the other lanes, whole, share an input channel with the add's own two.

    The add's own two inputs, filled from the host a call deep, share one of
    the joining core's input channels (``compose.call_ends``), and each
    other lane joins over an out-of-order packet flow with them
    (``Staging.whole_joined``), so fit counts them within a core tile's two
    and places it.
    """
    recording, region = held_in_l1(*join_of_sums_into_one(lanes=lanes))
    profile = Profile()
    profile.add_entry(Entry(region))
    result = fit(profile, [Timed(recording)], device)
    assert result.ok, result.why


@pytest.mark.supported_devices("npu2")
@pytest.mark.parametrize("lanes", [2, 3])
def test_a_join_held_in_l1_sharing_its_core_s_inputs_is_bit_identical(lanes, device):
    """The add's lanes joined into one held in L1, sharing the joining core's input channel, are bit-identical to the steps run apart.

    The other lanes ride out-of-order flows onto that channel, whole.
    """
    recording, region = held_in_l1(*join_of_sums_into_one(lanes=lanes))
    profile = Profile()
    profile.add_entry(Entry(region))
    result = check(profile, Profile(), [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


def _lowered(recording, region) -> str:
    """Return ``region``'s composed module as aie-opt places it and lowers its objectfifos."""
    profile = Profile()
    profile.add_entry(Entry(region))
    _, fused = composed(recording, profile)
    image = Image(recording, FullELF(), fusions=fused)
    image._prepare()
    with ir.Context(), ir.Location.unknown():
        module = ir.Module.parse(Composition(image).text())
        PassManager.parse(
            "builtin.module(aie-canonicalize-device,aie-place-tiles,aie.device("
            "aie-assign-lock-ids,aie-objectFifo-stateful-transform))"
        ).run(module.operation)
        return str(module)


def _core_bytes(recording, region, device) -> dict[tuple[int, int], int]:
    """Return each core tile's bytes in ``region``'s composed module as aie-opt places and lowers it: its buffers (fifos', words') and its core's stack."""
    default = get_target_model(device.resolve()).get_default_core_stack_size()
    held: dict[tuple[int, int], int] = {}
    with ir.Context(), ir.Location.unknown():
        module = ir.Module.parse(_lowered(recording, region))
        # Each configuration's device; the one holding the runtime has no cores.
        for op in (
            op
            for device_op in module.body.operations
            if device_op.operation.name == "aie.device"
            for op in device_op.regions[0].blocks[0].operations
        ):
            if op.operation.name not in ("aie.buffer", "aie.core"):
                continue
            tile = op.operands[0].owner
            at = (
                ir.IntegerAttr(tile.attributes["col"]).value,
                ir.IntegerAttr(tile.attributes["row"]).value,
            )
            if op.operation.name == "aie.core":
                held[at] = held.get(at, 0) + (
                    ir.IntegerAttr(op.attributes["stack_size"]).value
                    if "stack_size" in op.attributes
                    else default
                )
                continue
            memref = ir.MemRefType(op.result.type)
            held[at] = held.get(at, 0) + int(
                np.prod(memref.shape) * memref.element_type.width // 8
            )
    return held


def _restage_bds(text: str) -> list[int]:
    """Return each memtile's descriptors moving a restage's own fifos (the ones a composition names ``fifo_*``) in lowered module ``text``, sorted."""
    memtiles = set(re.findall(r"(%\w+) = aie\.tile\(\d+, 1\)", text))
    counts: dict[str, int] = {}
    tile = None
    for line in text.splitlines():
        opened = re.search(r"aie\.memtile_dma\((%\w+)\)", line)
        if opened:
            tile = opened.group(1) if opened.group(1) in memtiles else None
        elif tile is not None and re.search(r"aie\.dma_bd\(%fifo_", line):
            counts[tile] = counts.get(tile, 0) + 1
        elif line.startswith("    }"):
            tile = None
    return sorted(counts.values())


@pytest.mark.parametrize("device", WIDE, indirect=True)
def test_a_staged_round_read_by_a_memtile_walk_fits_and_builds_as_its_chain(device):
    """GEMM's two column lanes into RMSNorm's 128 rows through memtiles: each round is joined on one and read off another by the chain its walk lowers to.

    The walk's outermost 128 rows sit in a memtile descriptor's last field,
    so the chain is one descriptor a round. Fit counts each memtile's
    descriptors as the composed module lays them out, its pools two rounds
    deep: the join's two lanes in and two slots out, 8; the walk's one in
    and its chain out, 4.
    """
    recording, region = layout_transpose(rows=128, columns=2)
    profile = Profile()
    profile.add_entry(Entry(region))
    result = fit(profile, [Timed(recording)], device)
    assert result.ok, result.why
    text = _lowered(recording, region)
    gemm, norm = (step.op.resolved(device) for step in recording.steps)
    (made,) = [b for b in BuiltArray(OperatorDesign(gemm)).op.buffers if b.name == "C"]
    plan = Staging(made, norm.x)
    ((sizes, strides),) = {(w.sizes, w.strides) for w in plan.walks}
    walked = re.findall(
        rf"aie\.dma_bd\([^)]*sizes = \[{', '.join(map(str, sizes))}\] "
        rf"strides = \[{', '.join(map(str, strides))}\]",
        text,
    )
    assert len(walked) == 2 * plan.round_bds[0] == 2
    assert _restage_bds(text) == [4, 8]
    assert plan.descriptors([1]) == max(_restage_bds(text))


@pytest.mark.parametrize("device", WIDE, indirect=True)
@pytest.mark.supported_devices("npu2")
def test_a_staged_round_read_by_a_memtile_chain_is_bit_identical_to_the_steps_run_apart(
    device,
):
    """GEMM's two column lanes into RMSNorm's 128 rows, each round read off the memtile by the chain its walk lowers to, match the steps run apart."""
    recording, region = layout_transpose(rows=128, columns=2)
    profile = Profile()
    profile.add_entry(Entry(region))
    result = check(profile, Profile(), [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.parametrize("device", WIDE, indirect=True)
def test_a_line_held_in_l1_as_rank_two_rows_reads_its_pool_by_dma_beside_its_inputs(
    device,
):
    """A SiLU's line held in L1 as RoPE's one row: RoPE's read of the pool by DMA takes an input channel beside the core's own inputs.

    Restaged for their object types alone, RoPE reads the pool as its own
    rank-2 rows, by DMA on a channel of its own. The SiLU's and RoPE's host
    inputs, a call deep, share the core's other one (``compose.call_ends``),
    so fit counts two input channels, a core tile's, and places it.
    """
    recording, region = held_in_l1(*rows_into_rope())
    profile = Profile()
    profile.add_entry(Entry(region))
    result = fit(profile, [Timed(recording)], device)
    assert result.ok, result.why


@pytest.mark.supported_devices("npu2")
def test_a_line_held_in_l1_as_rank_two_rows_is_bit_identical(device):
    """RoPE reading a SiLU's held line by DMA as its rank-2 rows, beside its own inputs sharing a channel, is bit-identical to the steps run apart."""
    recording, region = held_in_l1(*rows_into_rope())
    profile = Profile()
    profile.add_entry(Entry(region))
    result = check(profile, Profile(), [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.parametrize("device", WIDE, indirect=True)
def test_fit_counts_a_rank_two_reader_s_end_as_the_composed_module_allocates(device):
    """RoPE reading a held line's pool by DMA into rank-2 rows of its own: fit counts the core's bytes as the composed module lays them out.

    Its fifos, its cores' words and its stack: so 4096 columns held three
    deep are past a core's memory, by the bytes the module takes, and 2048
    are not.
    """
    for cols, past in ((2048, False), (4096, True)):
        recording, region = rows_into_rope(cols, streamed=True)
        region = region.held(1, Hold.L1).deepened(1, 3)
        allocated = max(_core_bytes(recording, region, device).values())
        profile = Profile()
        profile.add_entry(Entry(region))
        result = fit(profile, [Timed(recording)], device)
        if not past:
            assert result.ok, result.why
            continue
        assert not result.ok
        assert result.stage == "counts"
        assert f"takes {allocated} bytes" in (result.why or "")


def test_a_ratio_pool_takes_a_descriptor_for_each_end_in_and_out_a_round(device):
    """Two lanes restaged into three: joined on one memtile and split on another, each counted against its own.

    The join takes a descriptor a round for each of its two ends in and each
    slot it sends on, the split one for each slot it takes in and each of
    its three ends out: 6 a round on the split's memtile, the most.
    """
    recording, _ = ratio_two_into_three_rows()
    source, sink = (step.op.resolved(device) for step in recording.steps)
    (made,) = [
        b for b in BuiltArray(OperatorDesign(source)).op.buffers if b.name == "y"
    ]
    (taken,) = [b for b in BuiltArray(OperatorDesign(sink)).op.buffers if b.name == "x"]
    staging = Staging(made, taken)
    ((ins, _, outs, _),) = staging.groups
    assert (len(ins), len(outs)) == (2, 3)
    # One round deep is a pool of the two a round fits.
    assert staging.descriptors([1]) == 2 * 6
    assert staging.descriptors([4]) == 4 * 6


@pytest.mark.parametrize("depth", [1, 2, 3])
def test_a_direct_split_counts_the_rounds_its_lane_end_holds(depth, device):
    """SiLU's one object a call split into ReLU's two lanes: the split's pool is the lane's end on the memtile, as deep as the edge chose.

    Each round takes a descriptor for each slot in and each end out, four,
    the lowered module's own: at depth 1, one round, not two rounds' eight.
    """
    silu = SiLU(size=4096, tile_size=4096, num_aie_columns=1)
    relu = ReLU(size=4096, tile_size=64, num_aie_columns=2)
    recording = Recording.of_steps(
        "direct_split",
        sequences.steps((silu, "x", "y"), (relu, "y", "z")),
        ["x"],
        ["z"],
    )
    region = Region(
        (member(silu), member(relu)),
        (Edge(0, "y", 1, "x", kind=EdgeKind.STAGED, depth=depth),),
    )
    made, read = (step.op.resolved(device) for step in recording.steps)
    (source,) = [b for b in made.buffers if b.name == "y"]
    (sink,) = [b for b in read.buffers if b.name == "x"]
    staging = Staging(source, sink)
    assert staging.direct(0)
    text = _lowered(recording, region)
    memtiles = set(re.findall(r"(%\w+) = aie\.tile\(\d+, 1\)", text))
    lowered = 0
    tile = None
    for line in text.splitlines():
        opened = re.search(r"aie\.memtile_dma\((%\w+)\)", line)
        if opened:
            tile = opened.group(1) if opened.group(1) in memtiles else None
        elif tile is not None and "aie.dma_bd(" in line:
            lowered += 1
        elif line.startswith("    }"):
            tile = None
    assert staging.descriptors(staging.pooled(depth)) == lowered == 4 * depth


def test_a_restage_past_a_core_is_refused_though_an_earlier_one_waits(device):
    """A join held in L1 forty rounds deep, past a core tile's buffer descriptors, is refused though a restage before it waits.

    A refusal anywhere in a region wins over what is not built yet.
    """
    recording, region = kept_split_beside_a_deep_join()
    profile = Profile()
    profile.add_entry(Entry(region))
    result = fit(profile, [Timed(recording)], device)
    assert not result.ok
    assert result.stage == "counts"
    assert "buffer descriptors on core" in (result.why or "")


@pytest.mark.parametrize(
    "device",
    [pytest.param("npu2", id="device_npu2")],
    indirect=True,
)
@pytest.mark.supported_devices("npu2")
def test_a_gemms_output_streams_into_anothers_a(device):
    """One GEMM's C streamed into another's A, tile for tile, is bit-identical to the two run apart.

    The consumer's memtile splits the producer's lanes through their bound
    ends, so no end of theirs is left without a reader.
    """
    producer, consumer = toys_dataflow.gemm_into_gemm(
        device, M=256, width=64, producer_tile=64, consumer_tile=64
    )
    recording = toys_dataflow.gemm_into_gemm_recording(
        "gemm_into_gemm", producer, consumer
    )
    profile = Profile()
    profile.add_entry(Entry(toys_dataflow.gemm_into_gemm_region(producer, consumer)))
    result = check(profile, Profile(), [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


def test_a_strided_part_of_a_state_restaged_into_wider_objects_is_slices(device):
    """A state's first 32 elements a position, written in objects of 32 and read in objects of 1024, restage as slices.

    The analysis maps them by the state's own elements, past the count moved.
    """
    recording, region = strided_state_written_then_read()
    (edge,) = region.edges
    assert analyze(region, recording, device).hand_off[edge] is HandOff.SLICES


def test_a_reader_of_more_of_a_state_than_its_writer_moves_waits(device):
    """A state's first 32 elements a position written and its first 64 read: the analysis waits, naming the elements no lane moves.

    It does not map them to no lane.
    """
    recording, region = strided_state_written_then_read(read=64)
    with pytest.raises(NotImplementedError, match="do not move this call"):
        analyze(region, recording, device)


def test_a_strided_part_of_a_state_restaged_waits_where_staging_plans_none(device):
    """The same edge composed: ``Staging`` plans no restage of lanes writing part of a buffer, so fit waits, naming it, rather than raising."""
    recording, region = strided_state_written_then_read()
    profile = Profile()
    profile.add_entry(Entry(region))
    with pytest.raises(NotImplementedError, match="visit each element once"):
        fit(profile, [Timed(recording)], device)
