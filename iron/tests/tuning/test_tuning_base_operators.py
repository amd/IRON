# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""``Gather`` and ``flm.ProjectionGEMM`` beside the neighbour each feeds in a model.

An embedding lookup into its residual add, and a prompt projection into its
activation, each a two-step region the tuner proposes; a projection as wide
as the device leaves its activation no core.
"""

from __future__ import annotations

import dataclasses

import pytest

from iron.common.declare import Profile
from iron.common.declare.composition import (
    Configuration,
    Entry,
    Hold,
    Refinement,
    Region,
)
from iron.common.image.step import EdgeKind
from iron.operators import SiLU
from iron.operators.flm.gemm.design import compute_rows
from iron.tests.support.toys_base_operators import beside, embedded, pair, projected
from iron.tests.support.tools import DEVICES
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
    assert gemm.rows * gemm.cols == cores
    profile = Profile()
    profile.add_entry(pair(recording, "C", "x", EdgeKind.STAGED))
    result = fit(profile, [Timed(recording)], device)
    assert not result.ok
    assert result.stage == "counts"
    assert f"take {cores + 1} cores" in (result.why or ""), result.why


@pytest.mark.parametrize(
    "device",
    [
        pytest.param(
            name,
            id=f"device_{name}",
            marks=(
                ()
                if name == "npu2"
                else pytest.mark.xfail(
                    strict=True,
                    raises=ValueError,
                    reason="npu1 builds a phased fusion as an xclbin per step on "
                    "tuning-tests (47ae6eb7), not merged here",
                )
            ),
        )
        for name in sorted(DEVICES)
    ],
    indirect=True,
)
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


@pytest.mark.parametrize("shape", ["pack", "concurrent"])
def test_a_gather_beside_another_step_in_one_phase_waits(shape, device):
    """Gather and an add reading none of its rows, in one phase (a region with no edge, or configurations run at once): fit waits.

    Gather's sequence reserves its feed shims' descriptor ids for the phase,
    and the placer puts the add's tasks on those shims, which aiecc refuses.
    """
    recording = beside()
    gather, add = (member(step.op) for step in recording.steps)
    profile = Profile()
    if shape == "pack":
        profile.add_entry(Entry(Region((gather, add))))
    else:
        profile.add_entry(Entry(Configuration((gather,), concurrent=0)))
        profile.add_entry(Entry(Configuration((add,), concurrent=0)))
    with pytest.raises(NotImplementedError, match="reserves its shims' buffer"):
        fit(profile, [Timed(recording)], device)


@pytest.mark.xfail(
    strict=True,
    reason="fits and builds device-free; its bit-identity run waits on the NPU, "
    "unmarked once it passes",
)
@pytest.mark.supported_devices("npu1", "npu2")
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
            dataclasses.replace(gemm, tunables={"cols": device.cols // 2}),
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
                dataclasses.replace(gemm, tunables={"cols": device.cols // 2}),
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
