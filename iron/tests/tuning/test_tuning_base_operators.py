# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""``Gather`` and ``flm.ProjectionGEMM`` beside the neighbour each feeds in a model.

An embedding lookup into its residual add, and a prompt projection into its
activation, each a two-step region the tuner proposes; a projection as wide
as the device leaves its activation no core, so the tuner narrows the two.
"""

from __future__ import annotations

import dataclasses
import re
from collections import Counter

import pytest

from iron.common.declare import Profile
from iron.common.declare.composition import (
    Configuration,
    Edge,
    Entry,
    Hold,
    Refinement,
    Region,
    Schedule,
)
from iron.common.design import OperatorDesign
from iron.common.graph.sdf import least_depths
from iron.common.image.compose import fits, placement
from iron.common.image.step import EdgeKind
from iron.operators import SiLU
from iron.operators.flm.gemm.design import compute_rows
from iron.tests.support.llama_model import small
from iron.tests.support.tools import DEVICES
from iron.tests.support.toys_base_operators import (
    beside,
    beside_chain,
    embedded,
    embedded_after_an_activation,
    pair,
    projected,
    projected_norm,
)
from iron.tests.support.toys_edges import member
from iron.tune.autotune import Timed
from iron.tune.fusions import Applied
from iron.tune.search import AddEntry, HoldEdge, candidates, check, fit


@pytest.mark.parametrize(
    "record,output,input,kind",
    [
        pytest.param(embedded, "y", "a", EdgeKind.DDR, id="embedding_lookup_into_add"),
        pytest.param(projected, "C", "x", EdgeKind.STAGED, id="projection_into_silu"),
    ],
)
def test_a_base_operator_and_its_neighbour_are_proposed_as_a_region(
    record, output, input, kind, device
):
    """``candidates`` proposes the two steps as one region: the projection's output staged into its activation, the lookup's rows, which its build drains on shim channels it pins, through host memory."""
    recording = record()
    entry = pair(recording, output, input, kind)
    assert any(
        isinstance(edit, AddEntry) and edit.entry == entry
        for edit in candidates([Timed(recording)], Profile(), device)
    )


def test_a_lookup_held_in_ddr_is_offered_no_hold_on_chip(device):
    """From the lookup held in host memory into its add, ``candidates`` offers no hold of that edge on chip, where the lookup's rows, drained on shim channels its build pins, never go."""
    recording = embedded()
    profile = Profile()
    profile.add_entry(pair(recording, "y", "a", EdgeKind.DDR))
    holds = {
        edit.place
        for edit in candidates([Timed(recording)], profile, device)
        if isinstance(edit, HoldEdge)
    }
    assert holds <= {Hold.MEMORY}


def test_a_lookup_held_in_ddr_after_a_step_run_again_is_offered_no_hold_on_chip(
    device,
):
    """The lookup held in host memory into its add, a SiLU recorded before it run again after: read where the schedule runs it, no hold on chip is offered."""
    recording = embedded_after_an_activation()
    gather, add = (recording.steps[s].op for s in (1, 2))
    profile = Profile()
    profile.add_schedule(
        Schedule(
            version=recording.version,
            recompute=(recording.steps[0].outputs[0].ref().root,),
        )
    )
    entry = Entry(
        Region(
            (member(gather), member(add)), (Edge(0, "y", 1, "a", kind=EdgeKind.DDR),)
        )
    )
    profile.add_entry(entry)
    assert recording.ordered(profile).occurrences(entry) == ((0, 1),)
    holds = {
        edit.place
        for edit in candidates([Timed(recording)], profile, device)
        if isinstance(edit, HoldEdge)
    }
    assert holds <= {Hold.MEMORY}


def test_an_embedding_lookup_and_its_add_are_proposed_as_a_region_that_fits(device):
    """From a blank profile, the first region ``candidates`` proposes over the lookup and its add fits: a search reaches it."""
    recording = embedded()
    calls = [Timed(recording)]
    edit = next(
        edit
        for edit in candidates(calls, Profile(), device)
        if isinstance(edit, AddEntry)
        and isinstance(edit.entry.root, Region)
        and len(edit.entry.root.steps()) == 2
    )
    assert [e.kind for e in edit.entry.root.edges] == [EdgeKind.DDR]
    assert fit(edit.apply(Profile()), calls, device).ok


@pytest.mark.parametrize(
    "device", [pytest.param("npu2", id="device_npu2")], indirect=True
)
@pytest.mark.parametrize(
    "place", [Hold.DDR, Hold.L1, Hold.MEMORY], ids=["ddr", "spliced", "memory"]
)
def test_the_tuner_proposes_a_narrowed_projection_into_its_activation_that_fits(
    place, device
):
    """``candidates`` proposes the projection and its SiLU at half the device's columns, and each hold of C it proposes there fits.

    The projection's width is its ``num_aie_columns``, as every narrowed
    operator's is, so the region follows at each width both members take.
    """
    recording = projected()
    calls = [Timed(recording)]
    width = {"num_aie_columns": device.cols // 2}
    narrowed = next(
        edit
        for edit in candidates(calls, Profile(), device)
        if isinstance(edit, AddEntry)
        and [m.tunables for m in edit.entry.root.steps()] == [width, width]
    ).apply(Profile())
    held = next(
        edit
        for edit in candidates(calls, narrowed, device)
        if isinstance(edit, HoldEdge) and edit.place is place
    ).apply(narrowed)
    result = fit(held, calls, device)
    assert result.ok, result.why


# npu1's four columns hold the projection alone, and two of them too few of
# its A forwards (refused by the counts).
@pytest.mark.parametrize(
    "device", [pytest.param("npu2", id="device_npu2")], indirect=True
)
def test_prefill_s_norm_into_its_projection_held_in_ddr_fits_and_builds(device):
    """Prefill's RMSNorm into its first projection, at four columns, the norm's rows held in host memory: fit admits it and aiecc builds it.

    The projection's sequence repeats each lane's fill of A over the row
    blocks a call's row bound reaches, a per-call repeat count, which the
    analysis counts as the fill's walk once more than the count.
    """
    model = small()
    model.profile = Profile()
    _, prefill = model.shapes()
    recording = model.record(**prefill)
    width = {"num_aie_columns": 4}
    norm, gemm = (
        dataclasses.replace(member(recording.steps[k].op), tunables=width)
        for k in (2, 3)
    )
    profile = Profile()
    profile.add_entry(
        Entry(
            Region((norm, gemm), (Edge(0, "y", 1, "A", kind=EdgeKind.STAGED),)).held(
                0, Hold.DDR
            )
        )
    )
    calls = [Timed(recording)]
    result = fit(profile, calls, device)
    assert result.ok, result.why
    built = Applied.of(calls[0], profile, device).built(device)
    assert built.sequence.fusions


# npu1's columns hold the projection alone at the width both members take.
@pytest.mark.parametrize(
    "device", [pytest.param("npu2", id="device_npu2")], indirect=True
)
def test_a_projection_cascaded_into_its_activation_waits_on_the_layout_its_join_restores(
    device,
):
    """The projection's C on the cascade into its SiLU, both at four columns: fit waits, naming the layout the projection's join restores (``Join.from_streams``), which no receiving core reads."""
    recording = projected()
    width = {"num_aie_columns": 4}
    gemm, silu = (
        dataclasses.replace(member(step.op), tunables=width) for step in recording.steps
    )
    profile = Profile()
    profile.add_entry(
        Entry(
            Region((gemm, silu), (Edge(0, "C", 1, "x", kind=EdgeKind.STAGED),)).held(
                0, Hold.CASCADE
            )
        )
    )
    with pytest.raises(NotImplementedError, match="a cascade from cores whose join"):
        fit(profile, [Timed(recording)], device)


def test_a_projection_s_norm_held_on_its_cores_waits_on_the_layout_its_join_restores(
    device,
):
    """The projection's rows into an RMSNorm held on the projection's worker: fit and the build (``Applied.of``) both wait.

    The norm is not spliced into the projection's cores, so it would restage
    their own fifos. Each core writes its objects in a layout the
    projection's join restores (``Join.from_streams``), which no core's walk
    reads.
    """
    recording = projected_norm()
    gemm, norm = (member(step.op) for step in recording.steps)
    region = Region(
        (
            dataclasses.replace(gemm, tunables={"num_aie_columns": 4}),
            dataclasses.replace(norm, tunables={"num_aie_columns": 4}),
        ),
        (Edge(0, "C", 1, "x", kind=EdgeKind.STAGED),),
    ).held(0, Hold.L1)
    profile = Profile()
    profile.add_entry(Entry(region))
    with pytest.raises(NotImplementedError, match="from_streams"):
        fit(profile, [Timed(recording)], device)
    with pytest.raises(NotImplementedError, match="from_streams"):
        Applied.of(Timed(recording), profile, device)


def test_a_projection_as_wide_as_the_device_leaves_its_activation_no_core(device):
    """A projection at the device's width takes every compute core, so a region with its SiLU on one column is refused.

    The true lower bound: the projection's rows times the device's columns,
    every compute core, and the one core SiLU takes at its narrowest.
    """
    narrowest = Profile()
    narrowest.add(SiLU, num_aie_columns=1)
    recording = projected(profile=narrowest)
    gemm = recording.steps[0].op.resolved(device)
    cores = compute_rows(device) * device.cols
    assert gemm.rows * gemm.num_aie_columns == cores
    profile = Profile()
    profile.add_entry(pair(recording, "C", "x", EdgeKind.STAGED))
    result = fit(profile, [Timed(recording)], device)
    assert not result.ok
    assert result.stage == "counts"
    assert f"take {cores + 1} cores" in (result.why or ""), result.why


def test_an_embedding_lookup_held_in_ddr_into_its_add_fits_and_builds(device):
    """The embedding lookup's rows held in DDR into the residual add, one configuration: fit admits it and aiecc builds its full ELF.

    Gather's reservation of its feed shims' descriptor ids ends with its own
    phase, so the add's fill on a feed shim takes them after it.
    """
    recording = embedded()
    profile = Profile()
    profile.add_entry(
        Entry(pair(recording, "y", "a", EdgeKind.STAGED).root.held(0, Hold.DDR))
    )
    calls = [Timed(recording)]
    assert fit(profile, calls, device).ok
    built = Applied.of(calls[0], profile, device).built(device)
    assert built.sequence.fusions


@pytest.mark.parametrize(
    "rows, table_rows, row",
    [
        pytest.param(64, 1024, 256, id="four_pairs"),
        pytest.param(2048, 2048, 2048, id="prompt_chunk"),
    ],
)
def test_an_embedding_lookup_and_its_add_as_one_configuration_fit_and_build(
    rows, table_rows, row, device
):
    """Gather's pinned sends and its add's fills as one configuration: past the shims' output channels as circuits, the add's fills ride packet flows, and fit and aiecc's build both take it.

    A pack short of the shims' channels shares its members' host fills
    over packet flows, as a fusion's transports do.
    """
    recording = embedded(rows, table_rows, row)
    gather, add = (member(step.op) for step in recording.steps)
    profile = Profile()
    profile.add_entry(Entry(Configuration((gather, add))))
    calls = [Timed(recording)]
    result = fit(profile, calls, device)
    assert result.ok, result.why
    Applied.of(calls[0], profile, device, required=True).built(device)


@pytest.mark.supported_devices("npu2")
@pytest.mark.parametrize("packaging", ["full_elf", "xclbin"])
def test_gather_and_an_add_as_one_configuration_over_packet_fills_is_bit_identical(
    packaging, device
):
    """The embedding lookup and its add as one configuration, the add's fills over packet flows: bit-identical to the two steps apart, in a full ELF and as one xclbin's run.

    Gather's pinned sends leave the shims too few output channels for the
    add's fills as circuits, so the build places the pack as fit does: its
    host fills over packets (``compose.placement``), a core's two fills on
    channels of their own, several cores' fills sharing one in the order the
    sequence issues them.
    """
    recording = embedded()
    designs = {
        str(i): OperatorDesign(s.op.resolved(device))
        for i, s in enumerate(recording.steps)
    }
    chosen = placement(
        [(False, 1, 1), (True, 1, 1)],
        lambda placer, packets, *_: fits(designs, placer=placer, packets=packets),
        device,
    )
    assert not isinstance(chosen, str) and chosen[1], chosen
    schedule = Schedule(version=recording.version, packaging=packaging)
    profile, base = Profile(), Profile()
    profile.add_entry(
        Entry(Configuration(tuple(member(s.op) for s in recording.steps)))
    )
    for p in (profile, base):
        p.add_schedule(schedule)
    calls = [Timed(recording)]
    assert fit(profile, calls, device).ok
    built = Applied.of(calls[0], profile, device, required=True).built(device)
    # Its built image's fills over packets, by the core output each feeds.
    entries = [built.artifacts.entry, *(d.entry for d in built.artifacts.designs)]
    lowered = {e.lowered_mlir for e in entries if e is not None and e.lowered_mlir}
    by_core: dict[tuple[str, str], list[tuple[str, str]]] = {}
    for path in lowered:
        for shim, channel, output in re.findall(
            r"shim_dma_allocation @\w+\(%(\w+), MM2S, (\d+), <pkt_id = \d+>\) "
            r"\{consumed_by = \[#aie\.consumed_by<output = @(\w+)",
            path.read_text(),
        ):
            by_core.setdefault((path.name, output), []).append((shim, channel))
    sends = Counter(c for channels in by_core.values() for c in channels)
    assert max(len(channels) for channels in by_core.values()) == 2, by_core
    assert all(len(set(c)) == len(c) for c in by_core.values()), by_core
    assert max(sends.values()) > 1, sends
    result = check(profile, base, calls, device, Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.parametrize(
    "gather_last", [False, True], ids=["gather_first", "add_first"]
)
@pytest.mark.parametrize("shape", ["pack", "concurrent"])
def test_a_gather_beside_another_step_in_one_phase_fits_and_builds(
    shape, gather_last, device
):
    """Gather and an add reading none of its rows, in one phase (a region with no edge, or configurations run at once), either recorded first: fit admits it and aiecc builds it.

    Gather's sequence runs first in the phase, so it reserves its feed shims'
    descriptor ids before another member's task holds one, and releases them
    once its last feed is synced (``aiex.release_bd_ids``), so the add's
    tasks may take them after it.
    """
    recording = beside(gather_last=gather_last)
    members = tuple(member(step.op) for step in recording.steps)
    profile = Profile()
    if shape == "pack":
        profile.add_entry(Entry(Region(members)))
    else:
        for m in members:
            profile.add_entry(Entry(Configuration((m,), concurrent=0)))
    calls = [Timed(recording)]
    result = fit(profile, calls, device)
    assert result.ok, result.why
    Applied.of(calls[0], profile, device).built(device)


def test_gather_s_host_lanes_gate_no_edge_of_a_phased_region(device):
    """Gather in the first phase beside an add whose rows a multiply reads a phase later: the edge's least depth is the add's alone.

    Gather's lanes are shim channels only the host reads or writes, no actor
    of the analysis. A phase waiting on them only waits longer; no edge's
    producer writes more for it, so no least depth changes.
    """
    recording = beside_chain()
    gather, add, mul = (member(step.op) for step in recording.steps)
    joined = Region(
        (gather, add, mul), (Edge(1, "y", 2, "a", kind=EdgeKind.STAGED),)
    ).held(0, Hold.LATER_PHASE)
    alone = Region((add, mul), (Edge(0, "y", 1, "a", kind=EdgeKind.STAGED),)).held(
        0, Hold.LATER_PHASE
    )
    beside = list(least_depths(joined, recording, device).values())
    assert beside == list(least_depths(alone, recording, device).values())
    assert beside and beside[0] > 1


@pytest.mark.parametrize("norm", [False, True], ids=["beside_its_copy", "and_its_norm"])
def test_prefill_s_lookup_beside_the_rotary_table_s_copy_fits(norm, device):
    """Prefill's embedding lookup beside the rotary table's copy, which reads none of its rows (and its norm a phase later, through host memory): fit admits it.

    Gather releases its feed shims' descriptor ids once its feeds are synced
    (COMPILER-FAILURES #23).
    """
    model = small()
    model.profile = Profile()
    _, prefill = model.shapes()
    recording = model.record(**prefill)
    gather, copy, rmsnorm = (member(step.op) for step in recording.steps[:3])
    profile = Profile()
    if norm:
        region = Region(
            (gather, copy, rmsnorm), (Edge(0, "y", 2, "x", kind=EdgeKind.DDR),)
        )
    else:
        region = Region((gather, copy))
    profile.add_entry(Entry(region))
    result = fit(profile, [Timed(recording)], device)
    assert result.ok, result.why


@pytest.mark.supported_devices("npu1", "npu2")
@pytest.mark.parametrize(
    "device",
    [
        # Passes on npu2; npu1's runs only on host 203.
        pytest.param(
            d,
            id=f"device_{d}",
            marks=(
                pytest.mark.xfail(
                    strict=True,
                    reason="fits and builds device-free; its bit-identity run waits "
                    "on the NPU, unmarked once it passes",
                )
                if d != "npu2"
                else ()
            ),
        )
        for d in sorted(DEVICES)
    ],
    indirect=True,
)
def test_an_embedding_lookup_held_in_ddr_into_its_add_is_bit_identical(device):
    """The embedding lookup's rows, held in DDR into the residual add (a hold ``candidates`` proposes), run bit-identical to the two steps apart.

    Its rows drain on pinned shim channels, no fifo a core could read, so
    the staged form waits; held in DDR the add reads them a phase later.
    Gather reserves its feed shims' descriptor ids, which its control
    packets write, for its own phase: the add's fill takes them after.
    """
    recording = embedded()
    staged = pair(recording, "y", "a", EdgeKind.STAGED)
    held = Entry(staged.root.held(0, Hold.DDR))
    reached = Profile()
    reached.add_entry(staged)
    reached = next(
        edit
        for edit in candidates([Timed(recording)], reached, device)
        if isinstance(edit, HoldEdge) and edit.place is Hold.DDR
    ).apply(reached)
    assert reached.entries() == [held]
    calls = [Timed(recording)]
    assert fit(reached, calls, device).ok
    result = check(reached, Profile(), calls, device, Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.supported_devices("npu2")
def test_a_narrowed_projection_and_its_activation_in_one_configuration_are_bit_identical(
    device,
):
    """A projection at half the device's width and its SiLU at one column, loaded as one configuration, run bit-identical to the two steps apart."""
    recording = projected()
    gemm, silu = (member(step.op) for step in recording.steps)
    configuration = Configuration(
        (
            dataclasses.replace(gemm, tunables={"num_aie_columns": device.cols // 2}),
            dataclasses.replace(silu, tunables={"num_aie_columns": 1}),
        )
    )
    profile = Profile()
    profile.add_entry(Entry(configuration))
    calls = [Timed(recording)]
    assert fit(profile, calls, device).ok
    result = check(profile, Profile(), calls, device, Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.supported_devices("npu2")
@pytest.mark.parametrize("place", [Hold.DDR, Hold.L1], ids=["ddr", "spliced"])
def test_a_narrowed_projection_held_into_its_activation_is_bit_identical(place, device):
    """flm.ProjectionGEMM at half the device's columns, its C held into SiLU in DDR or L1, is bit-identical to the two steps apart.

    Each hold is one ``candidates`` proposes. In L1, SiLU is spliced into the projection's cores, on each core's C
    tiles in their blocked layout before the memtile join restores it, each
    core fifo holding the core's whole pass (the stage runs after it). The
    analysis reads the loops its cores bound by their own column, and the
    forward that re-blocks A and the join that gathers C. Staged on chip,
    C's column-block lanes need a restage into SiLU's row runs that one
    memtile walk does not read.
    """
    recording = projected()
    staged = pair(recording, "C", "x", EdgeKind.STAGED)
    gemm, silu = staged.root.parts
    narrowed = Entry(
        dataclasses.replace(
            staged.root,
            parts=(
                dataclasses.replace(
                    gemm, tunables={"num_aie_columns": device.cols // 2}
                ),
                silu,
            ),
        )
    )
    reached = Profile()
    reached.add_entry(narrowed)
    reached = next(
        edit
        for edit in candidates([Timed(recording)], reached, device)
        if isinstance(edit, HoldEdge) and edit.place is place
    ).apply(reached)
    calls = [Timed(recording)]
    assert fit(reached, calls, device).ok
    result = check(reached, Profile(), calls, device, Refinement.EXACT)
    assert result.ok, result.why
