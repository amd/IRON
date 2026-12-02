# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Packet transport: a window whose streams exceed the shim channels builds by sharing them."""

from __future__ import annotations

import dataclasses
import re
from collections import Counter

import numpy as np
import pytest
from aie.iron import Program

import iron
from iron import Scratchpad
from iron.common.declare.composition import Entry, Member, Refinement, Region
from iron.common.declare.operand import CoupledPacketFills
from iron.common.declare.profile import Profile
from iron.common.design import OperatorDesign
from iron.common.graph.fusion import composed
from iron.common.graph.record import Recording
from iron.common.image.compose import (
    _FIT_PIPELINE,
    ANNEALED,
    CHAINED,
    CROSSED,
    SEQUENTIAL,
    UNTRACED,
    crossed_ports,
    fits,
    fused_configuration,
    packed_arrays,
    placement,
    placer_and_transport,
    places,
    run_placement,
    stamp_chains,
)
from iron.common.image.step import Edge, EdgeKind, HandOff
from iron.operators.elementwise_add import ElementwiseAdd
from iron.tests.support import sequences, toys_composition, toys_schedule
from iron.tests.support.toys_base_operators import embedded
from iron.tests.support.toys_edges import combination_toy, member
from iron.tune.autotune import Timed
from iron.tune.fusions import group_fit_verdict
from iron.tune.search import check, fit


def _packet_window(device):
    """Return a norm feeding two equal GEMVs at half the array's columns, two channels each (npu2's 4x2 window).

    Their weights and the norm's input want one stream more than the shim
    has channels.
    """
    columns = device.cols // 2
    norm, gate, up = toys_schedule.two_gemv_window(columns=columns, channels=2)
    widths = {"num_aie_columns": columns, "num_channels": 2}
    members = (
        Member(type(norm), {"rows": norm.rows}),
        Member(type(gate), {"M": gate.M, "K": gate.K}, widths),
        Member(type(up), {"M": up.M, "K": up.K}, widths),
    )
    edges = (
        Edge(0, "y", 1, "B", kind=EdgeKind.STREAM),
        Edge(0, "y", 2, "B", kind=EdgeKind.STREAM),
    )
    region = Region(parts=members, edges=edges)
    recording = toys_schedule.two_gemv_window_recording("packet_window", norm, gate, up)
    return region, recording


@pytest.mark.supported_devices("npu2")
def test_the_window_past_the_shim_builds_with_packet_transport_and_is_bit_identical(
    device,
):
    """The window past the shim, built requesting packet transport on the placer's channel verdict, is bit-identical to its steps apart.

    This settles whether the shim channel limit is the compiler's or the
    array's: the budget met by sharing through packets rather than one stream
    each.
    """
    region, recording = _packet_window(device)
    profile = Profile()
    profile.add_entry(Entry(root=region))
    result = check(profile, Profile(), [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.supported_devices("npu2")
def test_the_window_past_the_shim_is_bit_identical_across_repeated_runs(device):
    """Repeated runs of the packet-transport window agree bit for bit with each other, not only with the reference."""
    region, recording = _packet_window(device)
    profile = Profile()
    profile.add_entry(Entry(root=region))
    first = check(profile, profile, [Timed(recording)], device, Refinement.EXACT)
    second = check(profile, profile, [Timed(recording)], device, Refinement.EXACT)
    assert first.ok and second.ok, (first.why, second.why)


@pytest.mark.supported_devices("npu2")
def test_the_window_past_the_shim_does_not_hang(device):
    """The window fits the shim's channel budget by sharing, so static fit accepts it (no refusal, and no build to hang)."""
    region, recording = _packet_window(device)
    profile = Profile()
    profile.add_entry(Entry(root=region))
    result = fit(profile, [Timed(recording)], device)
    assert result.ok, result.why


@pytest.mark.parametrize(
    "device", [pytest.param("npu2", id="device_npu2")], indirect=True
)
def test_a_fill_on_a_shared_shim_channel_is_awaited_before_its_descriptor_is_freed(
    device,
):
    """Each host fill riding a packet flow that the sequence frees is awaited first: no drain's progress proves it done, its route having several sources.

    A fill an operator's own sequence issues unmanaged (GEMV's A) on a
    packet flow carries a token, awaited after its drains; on a circuit it is
    freed once an awaited drain proves it done.
    """
    region, recording = _packet_window(device)
    profile = Profile()
    profile.add_entry(Entry(root=region))
    _, (fusion,) = composed(recording, profile)
    designs = [OperatorDesign(recording.steps[s].op.resolved()) for s in fusion.steps]
    configured, _ = fused_configuration(
        "window", dataclasses.replace(fusion, packets=True), designs
    )
    module = Program.compose([configured], entry=configured.runtimes[0])
    text = str(module.resolve_program())
    packeted = re.findall(
        r"aie\.objectfifo @(\w+)\(%logical_shim\w*, [^\n]*"
        r"transport = #aie\.transport<dma, packet",
        text,
    )
    tasks = {
        name: task
        for task, name in re.findall(
            r"(%\w+) = aiex\.dma_configure_task_for @(\w+) ", text
        )
    }
    freed = set(re.findall(r"aiex\.dma_free_task\((%\w+)\)", text))
    awaited = set(re.findall(r"aiex\.dma_await_task\((%\w+)\)", text))
    checked = [name for name in packeted if tasks.get(name) in freed]
    assert checked
    for name in checked:
        assert tasks[name] in awaited, name


def test_more_packet_shared_fills_of_one_operator_than_a_shim_sends_wait(device):
    """A decode MHA's three host fills over packet flows: each pins a shim sending channel of its own, and a shim has two, so two of one core's would share one, a whole call after the other, and deadlock; its array waits, naming it."""
    mha = toys_composition.decode_attention_operator(128, 64, 32).resolved(device)
    with pytest.raises(NotImplementedError, match="sending channels: two of one core"):
        packed_arrays({"0": OperatorDesign(mha)}, packets=True)


def test_a_pack_whose_packet_fills_pass_a_shim_is_fitted_as_the_build_places_it(
    device, tmp_path
):
    """A pack whose packet transport waits on one operator's fills: fit tries the next placer as the build does, and the two agree.

    A lookup, a decode MHA's three fills and an add's run the shims' channels
    short as circuits. Fit waits naming the fills where no placer places the
    pack; the build's chooser (``compose.placement`` over ``compose.fits``)
    refuses it so.
    """
    ops = [
        embedded().steps[0].op,
        toys_composition.decode_attention_operator(128, 64, 32),
        ElementwiseAdd(
            size=4096 * device.cols,
            num_aie_columns=device.cols,
            num_channels=1,
            tile_size=512,
        ),
    ]
    designs = {str(i): OperatorDesign(op.resolved(device)) for i, op in enumerate(ops)}
    built = placement(
        [(False, 1, 1), (True, 1, 1)],
        lambda placer, packets, *_: fits(designs, placer=placer, packets=packets),
        device,
    )
    if isinstance(built, str):
        assert "sending channels: two of one core" in built
        with pytest.raises(NotImplementedError, match="sending channels: two of one"):
            group_fit_verdict(ops, tmp_path)
    else:
        assert group_fit_verdict(ops, tmp_path) is None


@pytest.mark.parametrize(
    "device", [pytest.param("npu2", id="device_npu2")], indirect=True
)
def test_coupled_steps_whose_packet_fills_each_land_a_call_build_over_packets(device):
    """A ratio held in L1 fanning in, bit-identical on npu2 over packets: its coupled steps' fills each land a call, so the build takes packets.

    An edge couples its steps past its depth, but each host fill over
    packets lands a whole call in its fifo, waiting behind no other's.
    """
    _, recording, region, _ = combination_toy(
        device, HandOff.RATIO, "fan_in", "l1", "more", "same", "recorded"
    )
    profile = Profile()
    profile.add_entry(Entry(root=region))
    _, (fusion,) = composed(recording, profile)
    designs = [OperatorDesign(recording.steps[j].op.resolved()) for j in fusion.steps]
    _, chosen, refused = placer_and_transport(fusion, designs)
    assert refused is None, refused
    assert chosen.packets


def _coupled_adds(device, adds=2, columns=None, channels=1):
    """Return ``adds`` adds chained on chip, and their region.

    At ``columns`` (the array's width) and ``channels`` streams a column,
    every lane moving more objects a call than its reader holds.
    """
    columns = device.cols if columns is None else columns
    kw = dict(
        size=8192 * columns * channels,
        num_aie_columns=columns,
        num_channels=channels,
        tile_size=1024,
    )
    ops = [ElementwiseAdd(**kw) for _ in range(adds)]
    names = ["a", *(f"y{k}" for k in range(adds - 1))]
    recording = Recording.of_steps(
        "coupled_adds",
        sequences.steps(
            *(
                (op, names[k], f"b{k}", names[k + 1] if k + 1 < adds else "z")
                for k, op in enumerate(ops)
            )
        ),
        ["a", *(f"b{k}" for k in range(adds))],
        ["z"],
    )
    region = Region(
        parts=tuple(member(op) for op in ops),
        edges=tuple(
            Edge(k, "y", k + 1, "a", kind=EdgeKind.STREAM) for k in range(adds - 1)
        ),
    )
    return recording, region


def test_coupled_packet_fills_share_shim_channels_in_chains(device):
    """Two adds chained on chip at the array's width, every fill over packets: their coupled lanes, more than the shims' channels, share them in chains.

    Add 0's core k feeds add 1's core k alone, so each core's lanes advance
    apart from the others': a channel carries lanes of several, each later
    in lane order, as the sequence issues them.
    """
    recording, region = _coupled_adds(device)
    profile = Profile()
    profile.add_entry(Entry(root=region))
    _, (fusion,) = composed(recording, profile)
    designs = [OperatorDesign(recording.steps[j].op.resolved()) for j in fusion.steps]
    configured, _ = fused_configuration(
        "coupled_adds", dataclasses.replace(fusion, packets=True), designs
    )
    text = str(
        Program.compose([configured], entry=configured.runtimes[0]).resolve_program()
    )
    shims = dict(
        re.findall(
            r"(%logical_shim_noc\w*) = aie\.logical_tile<ShimNOCTile>\(([^)]*)\)", text
        )
    )
    sends = Counter(
        (shims[tile], channel)
        for tile, channel in re.findall(
            r"aie\.objectfifo @\w+\((%logical_shim_noc\w*), \{[^}]*\}, [^)]*\) "
            r"\{prod_port = #aie\.end_port<DMA : (\d)>",
            text,
        )
    )
    assert max(sends.values()) == 2, sends
    assert fit(profile, [Timed(recording)], device).ok


@pytest.mark.parametrize(
    "device", [pytest.param("npu2", id="device_npu2")], indirect=True
)
def test_chained_fills_of_several_components_a_column_cross_on_no_switch_port(
    device,
):
    """Two adds at four columns, two streams a column, fills over packets: no routed port crosses two components' chains.

    Two components' cores share a column, their lanes in chains on shared
    shim channels, and no switch port either placer routes carries two
    components' lanes off two channels.
    """
    recording, region = _coupled_adds(device, columns=4, channels=2)
    profile = Profile()
    profile.add_entry(Entry(root=region))
    _, (fusion,) = composed(recording, profile)
    designs = [OperatorDesign(recording.steps[j].op.resolved()) for j in fusion.steps]
    configured, fused = fused_configuration(
        "column_adds", dataclasses.replace(fusion, packets=True), designs
    )
    module = Program.compose(
        [configured], entry=configured.runtimes[0]
    ).resolve_program()
    stamp_chains(module, dict(zip(fusion.steps, fused, strict=True)))
    assert CHAINED in str(module)
    for placer in (SEQUENTIAL, ANNEALED):
        assert places(module, placer) is None, placer
    assert fit(profile, [Timed(recording)], device).ok


def test_a_switch_port_carrying_two_components_off_two_shim_channels_is_refused():
    """One switch port carrying chained fills of two components off two shim channels is refused.

    One component's, or one channel's, is not.
    """
    routed = """module attributes {{iron.chained_fills = {{made_0 = 0 : i32, made_1 = {other} : i32}}}} {{
  aie.device(npu2) @routed {{
    %shim_noc_tile_0_0 = aie.tile(0, 0)
    %switchbox_0_0 = aie.switchbox(%shim_noc_tile_0_0) {{
      %0 = aie.amsel<0> (0)
      %1 = aie.masterset(North : 0, %0)
      aie.packet_rules(South : 3) {{
        aie.rule(31, 0, %0)
      }}
      aie.packet_rules(South : {second}) {{
        aie.rule(31, 1, %0)
      }}
    }}
    %shim_mux_0_0 = aie.shim_mux(%shim_noc_tile_0_0) {{
      aie.connect<DMA : 0, North : 3>
      aie.connect<DMA : 1, North : 7>
    }}
    aie.shim_dma_allocation @made_0__shim_alloc(%shim_noc_tile_0_0, MM2S, 0, <pkt_id = 0>)
    aie.shim_dma_allocation @made_1__shim_alloc(%shim_noc_tile_0_0, MM2S, {channel}, <pkt_id = 1>)
  }}
}}
"""
    crossed = crossed_ports(routed.format(other=1, second=7, channel=1))
    assert crossed is not None and CROSSED in crossed, crossed
    assert crossed_ports(routed.format(other=0, second=7, channel=1)) is None
    assert crossed_ports(routed.format(other=1, second=3, channel=0)) is None


def test_a_crossing_reached_over_a_switchbox_s_circuit_is_refused():
    """Two components' chained fills off two shim channels, crossing one switchbox on circuits, meeting on a port past it: refused."""
    routed = """module attributes {iron.chained_fills = {made_0 = 0 : i32, made_1 = 1 : i32}} {
  aie.device(npu2) @routed {
    %shim_noc_tile_0_0 = aie.tile(0, 0)
    %switchbox_0_0 = aie.switchbox(%shim_noc_tile_0_0) {
      %0 = aie.amsel<0> (0)
      %1 = aie.amsel<1> (0)
      %2 = aie.masterset(North : 0, %0)
      %3 = aie.masterset(North : 1, %1)
      aie.packet_rules(South : 3) {
        aie.rule(31, 0, %0)
      }
      aie.packet_rules(South : 7) {
        aie.rule(31, 1, %1)
      }
    }
    %switchbox_0_1 = aie.switchbox(%mem_tile_0_1) {
      aie.connect<South : 0, North : 0>
      aie.connect<South : 1, North : 1>
    }
    %switchbox_0_2 = aie.switchbox(%tile_0_2) {
      %0 = aie.amsel<0> (0)
      %1 = aie.masterset(DMA : 0, %0)
      aie.packet_rules(South : 0) {
        aie.rule(31, 0, %0)
      }
      aie.packet_rules(South : 1) {
        aie.rule(31, 1, %0)
      }
    }
    %shim_mux_0_0 = aie.shim_mux(%shim_noc_tile_0_0) {
      aie.connect<DMA : 0, North : 3>
      aie.connect<DMA : 1, North : 7>
    }
    aie.shim_dma_allocation @made_0__shim_alloc(%shim_noc_tile_0_0, MM2S, 0, <pkt_id = 0>)
    aie.shim_dma_allocation @made_1__shim_alloc(%shim_noc_tile_0_0, MM2S, 1, <pkt_id = 1>)
  }
}
"""
    crossed = crossed_ports(routed)
    assert crossed is not None and "(0, 2)'s DMA : 0" in crossed, crossed


class _TwoAddsBounded(iron.Graph):
    """An add, then an add of that, over the first ``n`` rows."""

    def body(self, x, b, c, *, n: Scratchpad[np.int32]):
        y = ElementwiseAdd.step(x[:n], b[:n], tile_size=256)
        return ElementwiseAdd.step(y, c[:n], tile_size=256)


@pytest.mark.supported_devices("npu2")
def test_chained_fills_a_per_call_value_bounds_are_bit_identical(device):
    """Two adds over the first ``n`` rows at npu2's width, their 24 lanes in chains, are bit-identical to the adds run apart (COMPILER-FAILURES #29).

    Each BD takes its length from ``n``. The router keeps a lane of one add
    and the lane of the other its core waits on off a shared arbiter only
    where it counts those lengths at their largest; counted at 0, they shared
    one and a 512 KB packet held it, which hung the device.
    """
    recording = _TwoAddsBounded().record(x=(8192, 256), b=(8192, 256), c=(8192, 256))
    region = Region(
        parts=tuple(member(s.op) for s in recording.steps),
        edges=(Edge(0, "y", 1, "a", kind=EdgeKind.STREAM),),
    )
    profile = Profile()
    profile.add_entry(Entry(root=region))
    call = Timed(recording, values={"n": 8192})
    verdict = fit(profile, [call], device)
    assert verdict.ok, verdict.why
    result = check(profile, Profile(), [call], device, Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.parametrize(
    "device", [pytest.param("npu2", id="device_npu2")], indirect=True
)
def test_chained_fills_a_per_call_value_bounds_never_share_an_arbiter_off_two_channels(
    device,
):
    """The bounded adds' chained fills, routed as fit places them: no switch arbiter takes one chain's lanes off two shim channels (COMPILER-FAILURES #29).

    A packet holds its arbiter until its last word, so two lanes of one
    chain off two channels on one arbiter wait on each other once a lane
    outruns the buffers. The router keeps them apart only where it counts
    each runtime length at its largest; counted at 0, it shared one, which
    hung the device at n = 8192. Each fill is followed from its shim
    channel through the routed switches, its arbiter at each packet rule.
    """
    recording = _TwoAddsBounded().record(x=(8192, 256), b=(8192, 256), c=(8192, 256))
    region = Region(
        parts=tuple(member(s.op) for s in recording.steps),
        edges=(Edge(0, "y", 1, "a", kind=EdgeKind.STREAM),),
    )
    profile = Profile()
    profile.add_entry(Entry(root=region))
    _, (fusion,) = composed(recording, profile)
    designs = [OperatorDesign(recording.steps[j].op.resolved()) for j in fusion.steps]
    configured, fused = fused_configuration(
        "two_adds", dataclasses.replace(fusion, packets=True), designs
    )
    module = Program.compose(
        [configured], entry=configured.runtimes[0]
    ).resolve_program()
    stamp_chains(module, dict(zip(fusion.steps, fused, strict=True)))
    assert CHAINED in str(module)
    outcome, routed = run_placement(
        str(module), _FIT_PIPELINE.format(placer=SEQUENTIAL, streams="false")
    )
    assert outcome == "fits", routed
    (marked,) = re.findall(rf"{CHAINED} = \{{([^}}]*)\}}", routed)
    chain = {name: int(c) for name, c in re.findall(r"(\w+) = (\d+) : i32", marked)}
    device_text = next(
        d for d in routed.split("aie.device(") if "shim_dma_allocation" in d
    )
    entered = {
        (int(column), int(channel)): f"South : {port}"
        for column, body in re.findall(
            r"%shim_mux_(\d+)_0 = aie\.shim_mux\(%\w+\) \{(.*?)\n    \}",
            device_text,
            re.S,
        )
        for channel, port in re.findall(
            r"aie\.connect<DMA : (\d+), North : (\d+)>", body
        )
    }
    # Per switchbox, each rule: its slave port, mask, packet id, arbiter (none
    # for a circuit) and master ports.
    rules = {}
    for column, row, body in re.findall(
        r"%switchbox_(\d+)_(\d+) = aie\.switchbox\(%\w+\) \{(.*?)\n    \}",
        device_text,
        re.S,
    ):
        arbiter = dict(re.findall(r"(%\d+) = aie\.amsel<(\d+)>", body))
        masters = {}
        for port, amsels in re.findall(r"aie\.masterset\((\w+ : \d+), ([^)]*)\)", body):
            for amsel in amsels.split(","):
                masters.setdefault(amsel.strip(), []).append(port)
        rules[(int(column), int(row))] = [
            (slave, 0, 0, None, [master])
            for slave, master in re.findall(
                r"aie\.connect<(\w+ : \d+), (\w+ : \d+)>", body
            )
        ] + [
            (slave, int(mask), int(pkt), arbiter[amsel], masters.get(amsel, []))
            for slave, block in re.findall(
                r"aie\.packet_rules\((\w+ : \d+)\) \{(.*?)\}", body, re.S
            )
            for mask, pkt, amsel in re.findall(
                r"aie\.rule\((\d+), (\d+), (%\d+)\)", block
            )
        ]
    onward = {
        "North": (0, 1, "South"),
        "South": (0, -1, "North"),
        "East": (1, 0, "West"),
        "West": (-1, 0, "East"),
    }
    # Each arbiter's chains, by the shim channels their lanes leave.
    taken = {}
    for name, column, channel, pkt in re.findall(
        r"aie\.shim_dma_allocation @(\w+)__shim_alloc\(%\w+_(\d+)_0, MM2S, "
        r"(\d+), <pkt_id = (\d+)>\)",
        device_text,
    ):
        sent = (int(column), int(channel))
        reach, seen = [((sent[0], 0), entered[sent])], set()
        while reach:
            at, slave = reach.pop()
            if (at, slave) in seen:
                continue
            seen.add((at, slave))
            for into, mask, rule, arbiter, ports in rules.get(at, []):
                if into != slave or int(pkt) & mask != rule & mask:
                    continue
                if arbiter is not None and name in chain:
                    taken.setdefault((at, arbiter, chain[name]), set()).add(sent)
                for port in ports:
                    bundle, number = port.split(" : ")
                    if bundle in onward:
                        dx, dy, back = onward[bundle]
                        reach.append(((at[0] + dx, at[1] + dy), f"{back} : {number}"))
    assert taken
    shared = {key: sorted(off) for key, off in taken.items() if len(off) > 1}
    assert not shared, shared


def test_a_chained_fill_whose_s2mm_takes_another_packet_flow_is_refused():
    """A chained fill whose receiving S2MM another packet flow also feeds is refused, naming the S2MM: no route check follows that flow."""
    routed = """module attributes {iron.chained_fills = {made_0 = 0 : i32, made_1 = 1 : i32}} {
  aie.device(npu2) @routed {
    %shim_noc_tile_0_0 = aie.tile(0, 0)
    %switchbox_0_0 = aie.switchbox(%shim_noc_tile_0_0) {
      %0 = aie.amsel<0> (0)
      %1 = aie.amsel<1> (0)
      %2 = aie.masterset(DMA : 0, %0)
      %3 = aie.masterset(DMA : 1, %1)
      aie.packet_rules(South : 3) {
        aie.rule(31, 0, %0)
      }
      aie.packet_rules(South : 7) {
        aie.rule(31, 1, %1)
      }
      aie.packet_rules(North : 0) {
        aie.rule({mask}, 2, %0)
      }
    }
    %shim_mux_0_0 = aie.shim_mux(%shim_noc_tile_0_0) {
      aie.connect<DMA : 0, North : 3>
      aie.connect<DMA : 1, North : 7>
    }
    aie.shim_dma_allocation @made_0__shim_alloc(%shim_noc_tile_0_0, MM2S, 0, <pkt_id = 0>)
    aie.shim_dma_allocation @made_1__shim_alloc(%shim_noc_tile_0_0, MM2S, 1, <pkt_id = 1>)
  }
}
"""
    refused = crossed_ports(routed.replace("{mask}", "31"))
    assert refused is not None and UNTRACED in refused and "DMA : 0" in refused
    assert (
        crossed_ports(
            routed.replace(
                "      aie.packet_rules(North : 0) {\n        aie.rule({mask}, 2, %0)\n      }\n",
                "",
            )
        )
        is None
    )


def test_a_memtile_s_packet_flow_crossing_a_chain_of_another_component_is_refused():
    """A memtile's MM2S packet flow of one component and a chained shim fill of another, meeting on one port: refused, the memtile's flow followed from its own channel."""
    routed = """module attributes {iron.chained_fills = {made_0 = 0 : i32, fifo_1 = {other} : i32}} {
  aie.device(npu2) @routed {
    %shim_noc_tile_0_0 = aie.tile(0, 0)
    %switchbox_0_0 = aie.switchbox(%shim_noc_tile_0_0) {
      %0 = aie.amsel<0> (0)
      %1 = aie.masterset(North : 0, %0)
      aie.packet_rules(South : 3) {
        aie.rule(31, 0, %0)
      }
    }
    %switchbox_0_1 = aie.switchbox(%mem_tile_0_1) {
      %0 = aie.amsel<0> (0)
      %1 = aie.masterset(North : 0, %0)
      aie.packet_rules(South : 0) {
        aie.rule(31, 0, %0)
      }
      aie.packet_rules(DMA : 0) {
        aie.rule(31, 5, %0)
      }
    }
    %shim_mux_0_0 = aie.shim_mux(%shim_noc_tile_0_0) {
      aie.connect<DMA : 0, North : 3>
    }
    %memtile_dma_0_1 = aie.memtile_dma(%mem_tile_0_1) {
      %0 = aie.dma_start(MM2S, 0, ^bb1, ^bb2)
    ^bb1:
      aie.dma_bd_packet(0, 5)
      aie.dma_bd(%fifo_1__buf0 : memref<64xbf16> offset = 0 len = 64)
      aie.next_bd ^bb1
    ^bb2:
      aie.end
    }
    aie.shim_dma_allocation @made_0__shim_alloc(%shim_noc_tile_0_0, MM2S, 0, <pkt_id = 0>)
  }
}
"""
    crossed = crossed_ports(routed.replace("{other}", "1"))
    assert crossed is not None and CROSSED in crossed and "fifo_1" in crossed, crossed
    assert crossed_ports(routed.replace("{other}", "0")) is None


def test_a_trace_stream_merging_onto_a_chained_lane_s_way_is_refused():
    """A trace stream's packets merging onto a switch port a chained fill holds, short of any S2MM: refused, as no check follows that stream."""
    routed = """module attributes {iron.chained_fills = {made_0 = 0 : i32}} {
  aie.device(npu2) @routed {
    %shim_noc_tile_0_0 = aie.tile(0, 0)
    %switchbox_0_0 = aie.switchbox(%shim_noc_tile_0_0) {
      %0 = aie.amsel<0> (0)
      %1 = aie.masterset(North : 0, %0)
      aie.packet_rules(South : 3) {
        aie.rule(31, 0, %0)
      }
      {trace}
    }
    %switchbox_0_1 = aie.switchbox(%mem_tile_0_1) {
      aie.connect<South : 0, North : 0>
    }
    %switchbox_0_2 = aie.switchbox(%tile_0_2) {
      %0 = aie.amsel<0> (0)
      %1 = aie.masterset(DMA : 0, %0)
      aie.packet_rules(South : 0) {
        aie.rule(31, 0, %0)
      }
    }
    %shim_mux_0_0 = aie.shim_mux(%shim_noc_tile_0_0) {
      aie.connect<DMA : 0, North : 3>
    }
    aie.shim_dma_allocation @made_0__shim_alloc(%shim_noc_tile_0_0, MM2S, 0, <pkt_id = 0>)
  }
}
"""
    trace = "aie.packet_rules(Trace : 0) {\n        aie.rule(31, 9, %0)\n      }"
    refused = crossed_ports(routed.replace("{trace}", trace))
    assert refused is not None and UNTRACED in refused and "North : 0" in refused
    assert crossed_ports(routed.replace("{trace}", "")) is None


def test_coupled_packet_fills_past_a_chain_s_queue_wait_naming_the_channels(device):
    """Eight adds chained on chip at the array's width: their coupled lanes over packets, nine operands of them, need chains longer than a channel's task queue, so the composer waits naming the channels.

    Pushed past its queue, a channel would hold the sequence before it
    issues a lane its head waits on. Fit refuses the eight adds' cores by
    its counts first.
    """
    recording, region = _coupled_adds(device, adds=8)
    profile = Profile()
    profile.add_entry(Entry(root=region))
    _, (fusion,) = composed(recording, profile)
    designs = [OperatorDesign(recording.steps[j].op.resolved()) for j in fusion.steps]
    with pytest.raises(CoupledPacketFills, match="at most 4 a channel"):
        fused_configuration(
            "coupled_adds", dataclasses.replace(fusion, packets=True), designs
        )


@pytest.mark.supported_devices("npu2")
def test_chained_fills_of_several_components_a_column_are_bit_identical(device):
    """Two adds at four columns, two streams a column, lanes in chains: bit-identical.

    Their coupled lanes over packets share shim channels in chains, two
    components' cores a column, against the steps apart.
    """
    recording, region = _coupled_adds(device, columns=4, channels=2)
    profile = Profile()
    profile.add_entry(Entry(root=region))
    result = check(profile, Profile(), [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.supported_devices("npu2")
def test_coupled_packet_fills_sharing_shim_channels_in_chains_are_bit_identical(
    device,
):
    """Two adds chained on chip at npu2's width, their 24 coupled lanes over packets in chains on its 16 shim channels: bit-identical to the steps apart."""
    recording, region = _coupled_adds(device)
    profile = Profile()
    profile.add_entry(Entry(root=region))
    result = check(profile, Profile(), [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why
