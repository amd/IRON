# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""The turns fit credits a core's channel, read off the placer's own decision for the core (``core_turn_savings``) on real designs."""

import pytest
from aie.dialects.aie import get_target_model

from iron.common.declare import Profile
from iron.common.declare.composition import Edge, Entry, Region
from iron.common.graph.record import Recording
from iron.common.graph.sdf import Derivation
from iron.operators import ElementwiseAdd
from iron.tests.support import sequences
from iron.tests.support.declare import Forwarded
from iron.tests.support.toys_edges import member
from iron.tune.autotune import Timed
from iron.tune.search import _locks_past, fit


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


def test_a_core_within_its_locks_but_for_its_lanes_between_steps_waits(device):
    """Forwarded's two memtile forwards past a period the placer reads, and four adds on its core: its channels wait on sharing, and so do its locks.

    The channel count waits ("sharing a core's channel with a count only
    the call knows"). The pools the core's DMAs fill or drain and its
    barrier hold 15 locks, within a core tile's 16; the four lanes between
    its steps, filled and drained by the core alone, take 8 more, which the
    lock allocator places only on core tiles the module declares
    (COMPILER-FAILURES #24): 23 on the region's one, a wait, not a refusal.
    """
    tile = 16
    forwarded = Forwarded(tiles=4, burst=2100, tile=tile)
    adds = [
        ElementwiseAdd(size=4 * tile, tile_size=tile, num_aie_columns=1)
        for _ in range(4)
    ]
    recording = Recording.of_steps(
        "forwarded_adds",
        sequences.steps(
            (forwarded, "a", "b", "y0"),
            *((add, f"y{k}", f"r{k}", f"y{k + 1}") for k, add in enumerate(adds)),
        ),
        ["a", "b", *(f"r{k}" for k in range(4))],
        ["y4"],
    )
    region = Region(
        (member(forwarded), *(member(add) for add in adds)),
        tuple(Edge(k, "y", k + 1, "a") for k in range(4)),
        workers=(tuple(range(5)),),
    )
    profile = Profile()
    profile.add_entry(Entry(region))
    with pytest.raises(NotImplementedError, match="input channels by DMA"):
        fit(profile, [Timed(recording)], device)
    derivation = Derivation(region, recording, device, Timed(recording).values)
    model = get_target_model(device.resolve())
    row = next(r for r in range(model.rows()) if model.is_core_tile(0, r))
    with pytest.raises(NotImplementedError, match="hold 23 locks"):
        _locks_past(derivation, model.get_num_locks(0, row))
