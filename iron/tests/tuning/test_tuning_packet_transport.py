# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Packet transport: a window whose streams exceed the shim channels builds by sharing them."""

from __future__ import annotations

import dataclasses
import re

import pytest
from aie.iron import Program

from iron.common.declare.composition import Entry, Member, Refinement, Region
from iron.common.declare.operand import CoupledPacketFills
from iron.common.declare.profile import Profile
from iron.common.design import OperatorDesign
from iron.common.graph.fusion import composed
from iron.common.graph.record import Recording
from iron.common.image.compose import (
    fits,
    fused_configuration,
    packed_arrays,
    placement,
    placer_and_transport,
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

    A fill an operator's own sequence issues unmanaged (GEMV's A) is never
    freed, so its descriptors are never reused.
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
        [(False, 1), (True, 1)],
        lambda placer, packets, _: fits(designs, placer=placer, packets=packets),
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


def test_coupled_packet_fills_past_the_device_s_shim_channels_wait_naming_them(device):
    """Two adds chained on chip at the array's width, every fill over packets: their coupled lanes outnumber the shim channels, so the build waits naming both.

    Each coupled lane over packets takes a shim channel of its own. Fit waits
    at the placer in its own words, the composer's refusal inside.
    """
    kw = dict(size=8192 * device.cols, num_aie_columns=device.cols, tile_size=1024)
    first, second = ElementwiseAdd(**kw), ElementwiseAdd(**kw)
    recording = Recording.of_steps(
        "coupled_adds",
        sequences.steps((first, "a", "b", "y"), (second, "y", "c", "z")),
        ["a", "b", "c"],
        ["z"],
    )
    region = Region(
        parts=(member(first), member(second)),
        edges=(Edge(0, "y", 1, "a", kind=EdgeKind.STREAM),),
    )
    profile = Profile()
    profile.add_entry(Entry(root=region))
    _, (fusion,) = composed(recording, profile)
    designs = [OperatorDesign(recording.steps[j].op.resolved()) for j in fusion.steps]
    with pytest.raises(CoupledPacketFills, match="shim sending channels"):
        fused_configuration(
            "coupled_adds", dataclasses.replace(fusion, packets=True), designs
        )
    with pytest.raises(NotImplementedError, match="under every transport") as waited:
        fit(profile, [Timed(recording)], device)
    assert waited.type is NotImplementedError
    assert "shim sending channels" in str(waited.value)
