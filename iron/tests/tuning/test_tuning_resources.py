# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Resources a token pattern needs: locks, DMA buffer descriptors and memory banks, from the target model."""

import dataclasses
import re

import aie.utils as aie_utils
import numpy as np
import pytest
from aie import ir
from aie.dialects.aie import get_target_model
from aie.iron import ObjectFifo, Program, Runtime, Worker
from aie.iron.device import NPU2, NPU2Col1, NPU2Col2, from_name

from iron.common.declare import Profile
from iron.common.declare.composition import Entry, Member, Refinement, Region
from iron.common.design import OperatorDesign
from iron.common.graph.compiled import CompiledGraph, _step_words, apply_profile
from iron.common.graph.fusion import composed
from iron.common.graph.record import Recording
from iron.common.image.compose import (
    CORE_NEIGHBOURS,
    CORE_PAST,
    SHIM_SHORT,
    Composition,
    core_shortfall,
    fits,
    fused_configuration,
    placer_and_transport,
    places,
)
from iron.common.image.link import FullELF
from iron.common.image.packaging import plan
from iron.common.image.sequence import Image
from iron.common.image.step import Edge, EdgeKind
from iron.operators.elementwise_add import ElementwiseAdd
from iron.operators.gemv import GEMV
from iron.operators.relu import ReLU
from iron.operators.silu import SiLU
from iron.tests.support import sequences
from iron.tests.support import toys_dataflow as toys
from iron.tests.support.fusable import gemv_add_recording
from iron.tests.support.toys_edges import member
from iron.tune.autotune import Timed
from iron.tune.fusions import (
    MEMTILE_PAST,
    compare_graphs,
    group_fit_verdict,
    memtile_shortfall,
)
from iron.tune.measure import Timing
from iron.tune.search import check, fit

pytestmark = pytest.mark.usefixtures("device")


def test_a_deep_buffer_within_the_memtile_budget_is_counted_and_fits(device):
    """A staged edge held a few objects deep, well inside the memtile banks the target model reports: ``fit`` counts it and does not refuse it."""
    gemv = GEMV(M=256, K=256, tile_size_input=4, tile_size_output=256)
    add = ElementwiseAdd(size=256, tile_size=256)
    region = Region(
        parts=(
            Member(cls=GEMV, dims={"M": gemv.M, "K": gemv.K}),
            Member(cls=ElementwiseAdd, dims={"size": add.size}),
        ),
        edges=(Edge(0, "C", 1, "b", kind=EdgeKind.STAGED, depth=4),),
    )
    profile = Profile()
    profile.add_entry(Entry(root=region))
    recording = gemv_add_recording("fits", gemv, add)
    result = fit(profile, [Timed(recording)], device)
    assert result.ok


def _pooled(rounds: int) -> tuple[Profile, Recording]:
    """Return GEMV's two-element objects staged into an add's 256-element tiles, ``rounds`` of its tiles deep, and its recording."""
    gemv = GEMV(M=2048, K=256, num_aie_columns=1)
    add = ElementwiseAdd(size=2048, num_aie_columns=1, tile_size=256)
    region = Region(
        parts=(
            Member(cls=GEMV, dims={"M": gemv.M, "K": gemv.K}),
            Member(cls=ElementwiseAdd, dims={"size": add.size}),
        ),
        edges=(Edge(0, "C", 1, "b", kind=EdgeKind.STAGED, depth=128 * rounds),),
    )
    profile = Profile()
    profile.add_entry(Entry(root=region))
    return profile, gemv_add_recording("pooled", gemv, add)


def _memtile_bds(device) -> int:
    target = get_target_model(device.resolve())
    row = next(r for r in range(target.rows()) if target.is_mem_tile(0, r))
    return target.get_num_bds(0, row)


def test_a_staged_edge_counts_the_rounds_its_memtile_pools(device):
    """GEMV's two-element objects into an add's 256-element tiles: the memtile pools as many of the add's tiles as the edge's depth takes.

    A round is 128 of GEMV's objects, two buffer descriptors. As many rounds
    as half a memtile's descriptors fit; one more is refused, naming its
    descriptors.
    """
    rounds = _memtile_bds(device) // 2
    profile, recording = _pooled(rounds)
    result = fit(profile, [Timed(recording)], device)
    assert result.ok, result.why
    profile, recording = _pooled(rounds + 1)
    result = fit(profile, [Timed(recording)], device)
    assert not result.ok
    assert result.stage == "counts"
    assert f"{2 * (rounds + 1)} buffer descriptors" in (result.why or "")


@pytest.mark.parametrize("rounds", ["eight", "every_descriptor"])
@pytest.mark.supported_devices("npu2")
def test_a_staged_edge_its_memtile_pools_deep_is_bit_identical(rounds, device):
    """The staged edge held eight rounds deep, and as deep as a memtile's descriptors hold, pools that many rounds: bit-identical to the steps run apart."""
    profile, recording = _pooled(8 if rounds == "eight" else _memtile_bds(device) // 2)
    result = check(profile, Profile(), [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


def test_a_strided_token_pattern_counts_its_buffer_descriptors(device):
    """A row-tiled edge counts the buffer descriptors its stride needs, with the rest of its core's.

    A real 16-row tile (``tile_m = 16``) into a per-row consumer, so
    neither end moves whole rows a firing as a contiguous edge would.
    ``M = 48`` keeps the row split each device's array resolves at one, so the
    real per-firing count is ``tile_m`` alone. At depth 16 the norm's core
    holds a whole tile, a row an object and a buffer descriptor each, read
    from GEMM's memtile, and drains its own rows past them: past a core
    tile's descriptors, refused before any build.
    """
    gemm, norm = toys.gemm_rowwise(device, M=48, row_tile=16)
    assert gemm.n_aie_rows == 1
    region = toys.gemm_rowwise_region(gemm, norm, depth=16)
    profile = Profile()
    profile.add_entry(Entry(root=region))
    recording = toys.gemm_rowwise_recording("strided", gemm, norm)
    result = fit(profile, [Timed(recording)], device)
    target = get_target_model(device.resolve())
    assert target is not None
    core_row = next(r for r in range(target.rows()) if target.is_core_tile(0, r))
    assert not result.ok
    assert result.stage == "counts"
    assert "step 1 (RMSNorm)'s core 0 moves" in result.why
    assert f"a core tile has {target.get_num_bds(0, core_row)}" in result.why


@pytest.mark.supported_devices("npu1", "npu2")
def test_a_core_using_every_buffer_descriptor_is_bit_identical(device):
    """The strided edge at the deepest its norm's core holds fits, and one object deeper is refused at the counts.

    The count is the placer's own: at the deepest depth ``fit`` takes, the
    norm's core uses every buffer descriptor a core tile has, and the fused
    build runs bit-identical to the steps apart.
    """
    target = get_target_model(device.resolve())
    assert target is not None
    core_row = next(r for r in range(target.rows()) if target.is_core_tile(0, r))
    bds = target.get_num_bds(0, core_row)
    gemm, norm = toys.gemm_rowwise(device, M=48, row_tile=16)
    recording = toys.gemm_rowwise_recording("every-descriptor", gemm, norm)
    profiles = {}
    for depth in range(bds, 0, -1):
        profiles[depth] = Profile()
        profiles[depth].add_entry(
            Entry(root=toys.gemm_rowwise_region(gemm, norm, depth=depth))
        )
        if fit(profiles[depth], [Timed(recording)], device).ok:
            break
    refused = fit(profiles[depth + 1], [Timed(recording)], device)
    assert not refused.ok
    assert refused.stage == "counts"
    assert f"moves {bds + 1} objects by DMA" in refused.why
    result = check(
        profiles[depth], Profile(), [Timed(recording)], device, Refinement.EXACT
    )
    assert result.ok, result.why


@pytest.mark.parametrize("columns", [(2, 1), (1, 2)], ids=["join", "split"])
def test_a_staged_round_past_one_buffer_descriptor_fits_as_a_descriptor_chain(
    columns, device
):
    """Two columns' contiguous halves restaged to or from one column: the only round in the lanes' order is the whole call.

    At ``1 << 18`` bfloat16 a memtile holds that round, but one buffer
    descriptor moves less than all of it. A join reads each half into the
    memtile as a descriptor of its own; a split takes the whole round in as
    one object, which the memtile moves as a chain of descriptors under one
    lock. Both fit, the placer's verdict included.
    """
    size = 1 << 18
    first = SiLU(size=size, tile_size=128, num_aie_columns=columns[0])
    second = SiLU(size=size, tile_size=128, num_aie_columns=columns[1])
    recording = Recording.of_steps(
        "past-a-descriptor",
        sequences.steps((first, "x", "h"), (second, "h", "y")),
        ["x"],
        ["y"],
    )
    region = Region(
        parts=(member(first), member(second)),
        edges=(Edge(0, "y", 1, "x", kind=EdgeKind.STAGED),),
    )
    profile = Profile()
    profile.add_entry(Entry(root=region))
    result = fit(profile, [Timed(recording)], device)
    assert result.ok, result.why


def test_more_buffer_descriptors_than_a_tile_holds_is_refused_before_any_build(device):
    """A buffer descriptor count past the target model's per-tile limit.

    An implausibly deep, implausibly strided edge: refused by ``fit`` at
    stage ``"counts"``, before any build.
    """
    gemv = GEMV(M=2048, K=2048, tile_size_input=4, tile_size_output=256)
    add = ElementwiseAdd(size=2048, tile_size=256)
    region = Region(
        parts=(
            Member(cls=GEMV, dims={"M": gemv.M, "K": gemv.K}),
            Member(cls=ElementwiseAdd, dims={"size": add.size}),
        ),
        edges=(Edge(0, "C", 1, "b", kind=EdgeKind.STAGED, depth=1 << 16),),
    )
    profile = Profile()
    profile.add_entry(Entry(root=region))
    recording = gemv_add_recording("too-many-bds", gemv, add)
    result = fit(profile, [Timed(recording)], device)
    assert not result.ok
    assert result.stage == "counts"


@pytest.mark.parametrize("depth,fits", [(32, True), (40, False)])
def test_a_split_pool_s_ends_fit_their_channels_descriptor_ids(depth, fits, device):
    """SiLU's one lane into ReLU's eight, split in two parts of four: each part's pool takes its end in four descriptors a round and each end out one.

    A memtile's even channels submit one half of its descriptor ids and its
    odd ones the other, three channels a direction each. Four rounds deep
    (depth 32) the end in takes 16 and one end out 4 in one half, the other
    three ends out 12 in the other: it fits. Five (depth 40) take 20 and 5
    each: 40 descriptors, under 48, but no choice of channels holds them,
    so the count refuses what every placer would.
    """
    lanes = 8
    if device.cols < lanes:
        pytest.skip(f"{device.resolve()} has fewer than {lanes} columns")
    size = lanes * 4096
    silu = SiLU(size=size, tile_size=4096, num_aie_columns=1)
    relu = ReLU(size=size, tile_size=4096, num_aie_columns=lanes)
    recording = Recording.of_steps(
        "split_in_parts",
        sequences.steps((silu, "x", "y"), (relu, "y", "z")),
        ["x"],
        ["z"],
    )
    region = Region(
        (member(silu), member(relu)),
        (Edge(0, "y", 1, "x", kind=EdgeKind.STAGED, depth=depth),),
    )
    profile = Profile()
    profile.add_entry(Entry(region))
    result = fit(profile, [Timed(recording)], device)
    if fits:
        assert result.ok, result.why
        return
    assert not result.ok and result.stage == "counts"
    assert "more than their channels' descriptor ids hold" in (result.why or "")


def test_a_join_in_parts_counts_the_pools_it_builds(device):
    """Eight lanes joined into one, seven rounds deep, join in two parts of four first: the parts pool their least, the last join the seven.

    The memtile taking most is the last join's, two parts in and each slot
    sent on, seven rounds deep: 28 descriptors, within a memtile's 48, so it
    fits.
    """
    lanes = 8
    if device.cols < lanes:
        pytest.skip(f"{device.resolve()} has fewer than {lanes} columns")
    size = lanes * 4096
    silu = SiLU(size=size, tile_size=4096, num_aie_columns=lanes)
    relu = ReLU(size=size, tile_size=4096, num_aie_columns=1)
    recording = Recording.of_steps(
        "join_in_parts",
        sequences.steps((silu, "x", "y"), (relu, "y", "z")),
        ["x"],
        ["z"],
    )
    # A round is a call: 4096 elements a lane, one object each.
    region = Region(
        (member(silu), member(relu)),
        (Edge(0, "y", 1, "x", kind=EdgeKind.STAGED, depth=7),),
    )
    profile = Profile()
    profile.add_entry(Entry(root=region))
    _, (fusion,) = composed(recording, profile)
    image = Image(recording, FullELF(), fusions=(fusion,))
    image._prepare()
    # Each memtile pool: a fifo a memtile produces, its producer's depth first.
    pools = sorted(
        int(depth)
        for depth in re.findall(
            r"aie\.objectfifo @\w+\(%logical_mem\w*, \{[^}]*\}, \[?(\d+) : i32",
            Composition(image).text(),
        )
    )
    assert pools == [2, 2, 7]
    result = fit(profile, [Timed(recording)], device)
    assert result.ok, result.why


@pytest.mark.parametrize("rounds", [8, 9])
def test_a_ratio_restage_counts_both_sides_of_its_pool(rounds, device):
    """Two SiLU lanes restaged into three ReLU lanes, joined then split: fit counts each memtile's pool as the placer does.

    The join takes a descriptor a round for each end in and each slot it
    sends on, 2 + 2; the split one for each slot in and each end out, 3 + 3.
    Eight rounds take 48, a memtile's all, and fit; nine take 54 and are
    refused at the count.
    """
    size = 6 * 64 * 16
    silu = SiLU(size=size, tile_size=64, num_aie_columns=2)
    relu = ReLU(size=size, tile_size=64, num_aie_columns=3)
    recording = Recording.of_steps(
        "ratio_pool", sequences.steps((silu, "x", "y"), (relu, "y", "z")), ["x"], ["z"]
    )
    # A round is each lane's whole call, 3072 elements, 48 of its objects.
    region = Region(
        (member(silu), member(relu)),
        (Edge(0, "y", 1, "x", kind=EdgeKind.STAGED, depth=48 * rounds),),
    )
    profile = Profile()
    profile.add_entry(Entry(root=region))
    result = fit(profile, [Timed(recording)], device)
    if rounds == 8:
        assert result.ok, result.why
        return
    assert not result.ok and result.stage == "counts"
    assert "54 buffer descriptors" in (result.why or "")


def test_resource_limits_come_from_the_target_model_not_a_constant(device):
    """The budget ``fit`` holds a design to is the target model's own.

    Not a number this test hardcodes; a toy that fits on npu2's eight
    columns may not on a four-column device.
    """
    target = get_target_model(device.resolve())
    gemv = GEMV(M=256, K=256, tile_size_input=4, tile_size_output=256)
    add = ElementwiseAdd(size=256, tile_size=256)
    region = Region(
        parts=(
            Member(cls=GEMV, dims={"M": gemv.M, "K": gemv.K}),
            Member(cls=ElementwiseAdd, dims={"size": add.size}),
        ),
        edges=(Edge(0, "C", 1, "b", kind=EdgeKind.STAGED, depth=4),),
    )
    profile = Profile()
    profile.add_entry(Entry(root=region))
    recording = gemv_add_recording("model-derived", gemv, add)
    result = fit(profile, [Timed(recording)], device)
    assert target is not None
    assert result.ok


_TURN = np.ndarray[(64,), np.dtype[np.int32]]


def _touch(of):
    of.acquire(1)
    of.release(1)


def _one_column(shape: str) -> ir.Module:
    """Return a program on one npu2 column whose memtile takes seven fifo ends one way: a merge's, a dispatch's, or seven forwards'."""
    workers, fills, drains = [], [], []
    if shape == "merge":
        out = ObjectFifo(_TURN, name="out")
        for f in out.prod().merge(7, names=[f"in{k}" for k in range(7)]):
            workers.append(Worker(_touch, [f.prod()]))
        drains.append(out.cons())
    elif shape == "dispatch":
        x = ObjectFifo(_TURN, name="x")
        for f in x.cons().dispatch(7, names=[f"out{k}" for k in range(7)]):
            workers.append(Worker(_touch, [f.cons()]))
        fills.append(x.prod())
    else:
        for k in range(7):
            into = ObjectFifo(_TURN, name=f"into{k}")
            workers.append(Worker(_touch, [into.prod()]))
            drains.append(into.cons().forward(name=f"back{k}").cons())
    ends = fills + drains

    def sequence(*args):
        for buffer, handle in zip(args[: len(ends)], args[len(ends) :]):
            if handle in fills:
                handle.fill(buffer)
            else:
                handle.drain(buffer, wait=True)

    runtime = Runtime(sequence, [*[_TURN] * len(ends), *ends])
    return Program(NPU2Col1(), runtime, workers=workers).resolve_program()


@pytest.mark.parametrize("shape", ["merge", "dispatch"])
def test_a_time_link_s_turns_take_one_memtile_channel(shape):
    """A merge's seven inputs fill its link point's one channel, a dispatch's seven outputs drain one: within one memtile's six."""
    device = NPU2Col1()
    with aie_utils.set_current_device(device):
        assert memtile_shortfall(_one_column(shape), device) is None


def test_seven_forwards_out_of_one_memtile_are_past_its_channels():
    """Seven forwards each drain their own channel out of the one memtile: past its six, refused before any placement."""
    device = NPU2Col1()
    with aie_utils.set_current_device(device):
        why = memtile_shortfall(_one_column("forwards"), device)
    assert MEMTILE_PAST in (why or "")


def test_fifos_over_packets_into_a_memtile_share_its_channel():
    """Seven fifos over packets joined in one memtile may share its one channel: within its six."""
    cores = "\n".join(f"    %c{k} = aie.logical_tile<CoreTile>(?, ?)" for k in range(7))
    ins = "\n".join(
        f"    aie.objectfifo @in{k}(%c{k}, {{%mem}}, 2 : i32) "
        f"{{transport = #aie.transport<dma, packet = #aie.packet_info<>>}} : "
        f"!aie.objectfifo<memref<64xi32>>"
        for k in range(7)
    )
    names = ", ".join(f"@in{k}" for k in range(7))
    offsets = ", ".join(str(64 * k) for k in range(7))
    text = f"""module {{
  aie.device(npu2_1col) {{
{cores}
    %mem = aie.logical_tile<MemTile>(?, ?)
    %shim = aie.logical_tile<ShimNOCTile>(?, ?)
    aie.objectfifo @out(%mem, {{%shim}}, 2 : i32) : !aie.objectfifo<memref<448xi32>>
{ins}
    aie.objectfifo.link [{names}] -> [@out]([{offsets}] [])
  }}
}}"""
    device = NPU2Col1()
    with ir.Context(), ir.Location.unknown():
        assert memtile_shortfall(ir.Module.parse(text), device) is None


def test_a_core_s_own_dma_past_its_locks_refuses_where_a_shim_feeds_it_and_waits_where_cores_do():
    """Nine packet flows into a core tile hold nine lock pairs there, past 16: off a shim it refuses, off a core it waits, the refusal first.

    A core tile's DMA uses only its own locks, a pair a pool it fills, and a
    descriptor an object. Ends whose other ends are all cores move by DMA
    only as composed: their pools homed on the other core's tile would not.
    """
    flows = "\n".join(
        f"    aie.objectfifo @{name}{k}(%{source}, {{%{sink}}}, 2 : i32) {{transport = "
        f"#aie.transport<dma, packet = #aie.packet_info<>>}} : "
        f"!aie.objectfifo<memref<64xbf16>>"
        for name, source, sink in (("c", "a", "b"), ("h", "shim", "d"))
        for k in range(9)
    )
    device = NPU2()
    for kept in ("c", "h", "ch"):
        text = f"""module {{
  aie.device(npu2) {{
    %a = aie.logical_tile<CoreTile>(?, ?)
    %b = aie.logical_tile<CoreTile>(?, ?)
    %d = aie.logical_tile<CoreTile>(?, ?)
    %shim = aie.logical_tile<ShimNOCTile>(?, ?)
{chr(10).join(line for line in flows.splitlines() if line.split("@")[1][0] in kept)}
  }}
}}"""
        with ir.Context(), ir.Location.unknown():
            why = core_shortfall(ir.Module.parse(text), device)
        assert why is not None and "take 18 locks" in why, why
        assert (CORE_PAST in why) == ("h" in kept), why
        assert (CORE_NEIGHBOURS in why) == (kept == "c"), why


def test_a_fifo_in_two_time_links_takes_one_channel_at_each():
    """Seven fifos a dispatch writes on one memtile and a merge reads on another take one output channel there and one input channel here: within one memtile's six."""
    names = ", ".join(f"@m{k}" for k in range(7))
    mids = "\n".join(
        f"    aie.objectfifo @m{k}(%a, {{%b}}, 2 : i32) : "
        f"!aie.objectfifo<memref<64xi32>>"
        for k in range(7)
    )
    text = f"""module {{
  aie.device(npu2_1col) {{
    %shim = aie.logical_tile<ShimNOCTile>(?, ?)
    %a = aie.logical_tile<MemTile>(?, ?)
    %b = aie.logical_tile<MemTile>(?, ?)
    aie.objectfifo @x(%shim, {{%a}}, 2 : i32) : !aie.objectfifo<memref<64xi32>>
{mids}
    aie.objectfifo @y(%b, {{%shim}}, 2 : i32) : !aie.objectfifo<memref<64xi32>>
    aie.objectfifo.link [@x] -> [{names}]([] []) {{mode = #aie.link_mode<time>}}
    aie.objectfifo.link [{names}] -> [@y]([] []) {{mode = #aie.link_mode<time>}}
  }}
}}"""
    device = NPU2Col1()
    with ir.Context(), ir.Location.unknown():
        assert memtile_shortfall(ir.Module.parse(text), device) is None


@pytest.mark.parametrize("pinned", [True, False])
def test_packets_into_two_memtiles_share_a_channel_only_on_one(pinned):
    """Fifos over packets into two memtiles take a channel on each where pinned to both, past two memtiles' twelve beside eleven plain reading ends; unplaced, they may share one, within it."""
    at = [f"({c}, 1)" if pinned else "(?, ?)" for c in range(2)]
    tiles = "\n".join(
        [f"    %c{k} = aie.logical_tile<CoreTile>(?, ?)" for k in range(13)]
        + [f"    %mem{c} = aie.logical_tile<MemTile>{at[c]}" for c in range(2)]
    )
    packet = "{transport = #aie.transport<dma, packet = #aie.packet_info<>>} "
    fifos = "\n".join(
        f"    aie.objectfifo @f{k}(%c{k}, {{%mem{k % 2}}}, 2 : i32) "
        f"{packet if k < 2 else ''}: !aie.objectfifo<memref<64xi32>>"
        for k in range(13)
    )
    text = f"""module {{
  aie.device(npu2_2col) {{
{tiles}
{fifos}
  }}
}}"""
    device = NPU2Col2()
    with ir.Context(), ir.Location.unknown():
        why = memtile_shortfall(ir.Module.parse(text), device)
    assert (MEMTILE_PAST in (why or "")) is pinned


def _add_into_relu() -> tuple[Recording, Region]:
    """Return a two-lane add streaming into a two-lane ReLU, held together: the add's two inputs filled from the host, two lanes each."""
    add = ElementwiseAdd(size=2048, tile_size=256, num_aie_columns=2)
    relu = ReLU(size=2048, tile_size=256, num_aie_columns=2)
    steps = sequences.steps((add, "a", "b", "y"), (relu, "y", "z"))
    recording = Recording.of_steps("fill_join", steps, ["a", "b"], ["z"])
    region = Region((member(add), member(relu)), (Edge(0, "y", 1, "x"),))
    return recording, region


def test_a_fill_joined_takes_one_shim_lane_a_memtile_splits(device):
    """Each of the add's two-lane inputs, its fills joined two to a host lane, is one shim fill a memtile splits into its lanes, an object of each a round."""
    recording, region = _add_into_relu()
    profile = Profile()
    profile.add_entry(Entry(root=region))
    _, (fusion,) = composed(recording, profile)
    designs = [OperatorDesign(recording.steps[s].op.resolved()) for s in fusion.steps]
    configured, _ = fused_configuration(
        "joined", dataclasses.replace(fusion, fills=2), designs
    )
    module = Program.compose(
        [configured], entry=configured.runtimes[0]
    ).resolve_program()
    text = str(module)
    assert len(re.findall(r"aie\.objectfifo @\w+\(%logical_shim\w*, ", text)) == 2
    splits = re.findall(r"aie\.objectfifo\.link \[@\w+\] -> \[@\w+, @\w+\]", text)
    assert len(splits) == 2, splits
    assert places(module) is None


@pytest.mark.supported_devices("npu1", "npu2")
def test_a_fill_joined_is_bit_identical(device):
    """The add into the ReLU with the add's fills joined two to a host lane is bit-identical to the two steps run apart."""
    recording, region = _add_into_relu()
    profile = Profile()
    profile.add_entry(Entry(root=region))
    call = Timed(recording)
    versions = []
    joined = []
    for given, fills in ((Profile(), None), (profile, 2)):
        steps, fused, packing = apply_profile(call.recording, given, device)
        fused = tuple(dataclasses.replace(f, fills=fills) for f in fused)
        joined += [f.fills for f in fused]
        chosen = plan(
            device,
            steps,
            device.can_dispatch_full_elf,
            step_words=_step_words(steps),
            fusions=fused,
        )
        versions.append(CompiledGraph(steps, chosen, fusions=fused, packing=packing))
    assert joined == [2], joined
    compare_graphs(call, *versions, timing=Timing(rounds=1, calls=1))


def _two_adds_on_two_columns() -> tuple[Recording, Region]:
    """Return two two-lane adds chained on two columns, held together: three inputs filled from the host, two lanes each."""
    add = ElementwiseAdd(size=2048, tile_size=256, num_aie_columns=2)
    then = ElementwiseAdd(size=2048, tile_size=256, num_aie_columns=2)
    steps = sequences.steps((add, "a", "b", "y"), (then, "y", "c", "z"))
    recording = Recording.of_steps("fills_joined", steps, ["a", "b", "c"], ["z"])
    region = Region((member(add), member(then)), (Edge(0, "y", 1, "a"),))
    return recording, region


def test_a_fusion_on_circuits_past_the_shims_sending_channels_places_with_its_fills_joined(
    device,
):
    """Two two-lane adds chained on two columns place with their host fills joined two to a host lane.

    On circuits their six host lanes are past the shims' four sending
    channels; the three joined fills take three.
    """
    dev = from_name(device.resolve().name, n_cols=2)
    with aie_utils.set_current_device(dev):
        recording, region = _two_adds_on_two_columns()
        profile = Profile()
        profile.add_entry(Entry(root=region))
        _, (fusion,) = composed(recording, profile)
        fusion = dataclasses.replace(fusion, packets=False)
        designs = [
            OperatorDesign(recording.steps[s].op.resolved(dev)) for s in fusion.steps
        ]
        apart = fits(
            dict(zip((str(j) for j in fusion.steps), designs, strict=True)),
            fusion=dataclasses.replace(fusion, drains=1, fills=1),
        )
        _, chosen, refused = placer_and_transport(fusion, designs)
    assert apart is not None and SHIM_SHORT in apart, apart
    assert refused is None, refused
    assert (chosen.packets, chosen.drains, chosen.fills) == (False, 1, 2)


@pytest.mark.supported_devices("npu1", "npu2")
def test_a_fusion_with_its_fills_joined_on_two_columns_is_bit_identical(device):
    """The two chained adds as the build places them on two columns, fills joined two to a host lane, are bit-identical to the steps run apart there."""
    dev = from_name(device.resolve().name, n_cols=2)
    with aie_utils.set_current_device(dev):
        recording, region = _two_adds_on_two_columns()
        profile = Profile()
        profile.add_entry(Entry(root=region))
        call = Timed(recording)
        versions = []
        for given, joined in ((Profile(), False), (profile, True)):
            steps, fused, packing = apply_profile(call.recording, given, dev)
            if joined:
                fused = tuple(
                    dataclasses.replace(f, packets=False, drains=1, fills=2)
                    for f in fused
                )
            chosen = plan(
                dev,
                steps,
                dev.can_dispatch_full_elf,
                step_words=_step_words(steps),
                fusions=fused,
            )
            versions.append(
                CompiledGraph(steps, chosen, fusions=fused, packing=packing)
            )
        compare_graphs(call, *versions, timing=Timing(rounds=1, calls=1))


@pytest.mark.parametrize(
    "device", [pytest.param("npu2", id="device_npu2")], indirect=True
)
def test_a_fill_joined_past_a_memtile_s_channels_is_refused_and_fit_and_the_build_take_a_shorter_run(
    device, tmp_path
):
    """Two eight-lane adds chained on npu2: joined eight to a host lane, a memtile would split each fill into eight, past its six sending channels.

    The placer refuses that run (a module-wide memtile count does not: it
    sums every memtile's channels), and fit and the build, trying the same
    transports, both place the chain at a shorter one: packet fills each
    lane on its own, or over circuits, fills joined two to a host lane.
    """
    add = ElementwiseAdd(size=8192, tile_size=256, num_aie_columns=8)
    then = ElementwiseAdd(size=8192, tile_size=256, num_aie_columns=8)
    steps = sequences.steps((add, "a", "b", "y"), (then, "y", "c", "z"))
    recording = Recording.of_steps("fills_past", steps, ["a", "b", "c"], ["z"])
    region = Region((member(add), member(then)), (Edge(0, "y", 1, "a"),))
    profile = Profile()
    profile.add_entry(Entry(root=region))
    _, (fusion,) = composed(recording, profile)
    designs = [OperatorDesign(recording.steps[s].op.resolved()) for s in fusion.steps]
    members = dict(zip((str(j) for j in fusion.steps), designs, strict=True))
    past = dataclasses.replace(fusion, packets=False, drains=1, fills=8)
    configured, _ = fused_configuration("past", past, designs)
    module = Program.compose(
        [configured], entry=configured.runtimes[0]
    ).resolve_program()
    refused = fits(members, fusion=past)
    assert refused is not None and "1 input/8 output DMA channel(s) free" in refused
    assert memtile_shortfall(module, device) is None
    _, chosen, built = placer_and_transport(fusion, designs)
    assert built is None and (chosen.packets, chosen.fills) == (True, 1), chosen
    circuits = dataclasses.replace(fusion, packets=False)
    _, chosen, built = placer_and_transport(circuits, designs)
    assert built is None and (chosen.packets, chosen.fills) == (False, 2), chosen
    assert (
        group_fit_verdict(
            [recording.steps[s].op for s in fusion.steps],
            tmp_path,
            kind=fusion.kind,
            edges=fusion.edges,
            workers=fusion.workers,
        )
        is None
    )


def _two_adds_on_one_worker() -> tuple[Recording, Region]:
    """Return two two-lane adds chained on one worker: each core runs both, its three host fills past its two input channels."""
    add = ElementwiseAdd(size=2048, tile_size=256, num_aie_columns=2)
    then = ElementwiseAdd(size=2048, tile_size=256, num_aie_columns=2)
    steps = sequences.steps((add, "a", "b", "y"), (then, "y", "c", "z"))
    recording = Recording.of_steps("shared_joined", steps, ["a", "b", "c"], ["z"])
    region = Region(
        (member(add), member(then)), (Edge(0, "y", 1, "a"),), workers=((0, 1),)
    )
    return recording, region


def test_fills_sharing_their_cores_channel_joined_split_in_a_memtile_out_of_order(
    device,
):
    """Two adds on one worker over packets, fills joined two to a host lane: three shim fills, each split in a memtile, the shared ones arriving out of order.

    Each core's three fills share its input channels (``short_channels``);
    joined, a shared fill's host lane lands in a memtile pool a call deep
    that splits it onto each lane's core channel 0.
    """
    recording, region = _two_adds_on_one_worker()
    profile = Profile()
    profile.add_entry(Entry(root=region))
    _, (fusion,) = composed(recording, profile)
    designs = [OperatorDesign(recording.steps[s].op.resolved()) for s in fusion.steps]
    joined = dataclasses.replace(fusion, packets=True, drains=1, fills=2)
    configured, _ = fused_configuration("joined", joined, designs)
    text = str(
        Program.compose([configured], entry=configured.runtimes[0]).resolve_program()
    )
    assert len(re.findall(r"aie\.objectfifo @\w+\(%logical_shim\w*, ", text)) == 3
    assert (
        len(re.findall(r"aie\.objectfifo\.link \[@\w+\] -> \[@\w+, @\w+\]", text)) == 3
    )
    assert "out_of_order = true" in text
    members = dict(zip((str(j) for j in fusion.steps), designs, strict=True))
    assert fits(members, fusion=joined) is None


@pytest.mark.supported_devices("npu1", "npu2")
def test_fills_sharing_their_cores_channel_joined_are_bit_identical(device):
    """Two adds on one worker over packets, fills joined two to a host lane, are bit-identical to the steps run apart.

    The fills sharing their cores' channel arrive out of order from their
    memtile split.
    """
    recording, region = _two_adds_on_one_worker()
    profile = Profile()
    profile.add_entry(Entry(root=region))
    call = Timed(recording)
    versions = []
    for given, joined in ((Profile(), False), (profile, True)):
        steps, fused, packing = apply_profile(call.recording, given, device)
        if joined:
            fused = tuple(
                dataclasses.replace(f, packets=True, drains=1, fills=2) for f in fused
            )
        chosen = plan(
            device,
            steps,
            device.can_dispatch_full_elf,
            step_words=_step_words(steps),
            fusions=fused,
        )
        versions.append(CompiledGraph(steps, chosen, fusions=fused, packing=packing))
    compare_graphs(call, *versions, timing=Timing(rounds=1, calls=1))
