# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""The turns fit credits a core's channel, read off the placer's own decision for the core (``core_turn_savings``) on real designs."""

import pytest

from iron.common.declare import Profile
from iron.common.declare.composition import Edge, Entry, Region
from iron.common.graph.record import Recording
from iron.operators import ElementwiseAdd
from iron.tests.support import sequences
from iron.tests.support.declare import Forwarded
from iron.tests.support.toys_edges import member
from iron.tune.autotune import Timed
from iron.tune.search import fit


@pytest.mark.parametrize("burst", [2, 2100], ids=["one_period", "past_a_period"])
def test_a_core_s_inputs_past_its_channels_take_turns_where_the_placer_gives_them(
    burst, device
):
    """A core forwarding its two inputs through memtiles, an add on it bringing a third: past its two channels unless the two take turns.

    Read two of ``a`` to each ``b``, the core's period is one the placer
    reads, so the two take turns on one channel across their memtiles,
    which the placer then puts on one tile (it groups forwards to memtiles
    not placed yet as one peer, COMPILER-FAILURES #20), and the region fits. Read 2100
    of ``a`` to each, the period is past what the placer reads
    (``core_turn_savings``), so fit counts three input channels and waits
    there, naming why the placer gives them no turns.
    """
    tile = 16 if burst > 2 else 1024
    forwarded = Forwarded(tiles=4, burst=burst, tile=tile)
    add = ElementwiseAdd(size=4 * tile, tile_size=tile, num_aie_columns=1)
    recording = Recording.of_steps(
        "forwarded_add",
        sequences.steps((forwarded, "a", "b", "y"), (add, "y", "r", "out")),
        ["a", "b", "r"],
        ["out"],
    )
    region = Region(
        (member(forwarded), member(add)), (Edge(0, "y", 1, "a"),), workers=((0, 1),)
    )
    profile = Profile()
    profile.add_entry(Entry(region))
    if burst == 2:
        result = fit(profile, [Timed(recording)], device)
        assert result.ok, result.why
        return
    with pytest.raises(NotImplementedError) as refused:
        fit(profile, [Timed(recording)], device)
    assert "takes 3 input channels" in str(refused.value)
    assert "too many times" in str(refused.value)
