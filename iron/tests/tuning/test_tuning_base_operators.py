# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""``Gather`` and ``flm.ProjectionGEMM`` beside the neighbour each feeds in a model.

An embedding lookup into its residual add, and a prompt projection into its
activation, each a two-step region the tuner proposes; a projection as wide
as the device leaves its activation no core.
"""

from __future__ import annotations

import pytest

from iron.common.declare import Profile
from iron.common.image.step import EdgeKind
from iron.operators import SiLU
from iron.operators.flm.gemm.design import compute_rows
from iron.tests.support.toys_base_operators import embedded, pair, projected
from iron.tune.autotune import Timed
from iron.tune.search import AddEntry, candidates, fit


@pytest.mark.parametrize(
    "record,output,input",
    [
        pytest.param(embedded, "y", "a", id="embedding_lookup_into_add"),
        pytest.param(projected, "C", "x", id="projection_into_silu"),
    ],
)
def test_a_base_operator_and_its_neighbour_are_proposed_as_a_region(
    record, output, input, device
):
    """``candidates`` proposes the two steps as one region, the producer's output staged into the neighbour."""
    recording = record()
    entry = pair(recording, output, input, EdgeKind.STAGED)
    assert any(
        isinstance(edit, AddEntry) and edit.entry == entry
        for edit in candidates([Timed(recording)], Profile(), device)
    )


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
