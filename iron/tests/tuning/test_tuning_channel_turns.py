# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""The turns fit credits a core's channel, read off the placer's own rule (``core_turns_refusal``) on real designs."""

import numpy as np
import pytest
from aie.iron import ObjectFifo, Program, Runtime, Worker
from aie.iron.controlflow import if_, range_
from aie.iron.device import NPU2Col1

from iron.common.declare import Profile
from iron.common.declare.composition import Edge, Entry, Region
from iron.common.graph.record import Recording
from iron.operators import ElementwiseAdd
from iron.tests.support import sequences
from iron.tests.support.declare import Forwarded
from iron.tests.support.toys_edges import member
from iron.tune.autotune import Timed
from iron.tune.search import _acquirers, _refuses_turns, _turn_blocks, fit

_OBJECT = np.ndarray[(16,), np.dtype[np.int32]]
_HOST = np.ndarray[(128,), np.dtype[np.int32]]


def _core(branching: bool, a_at_once: int = 1):
    """Return a Worker's design reading fifos ``a``, ``b`` and ``c``, each forwarded through a memtile, and the three fifos.

    Each round it reads ``a`` (``a_at_once`` objects at once), ``b``, and
    ``c``, or ``c`` only where ``a``'s first object is positive
    (``branching``). The module owns the fifos' ops: keep it while they are
    used.
    """
    sources = [ObjectFifo(_OBJECT, depth=2, name=f"{n}_in") for n in "abc"]
    a, b, c = (s.cons().forward(depth=2, name=n) for s, n in zip(sources, "abc"))

    def body(a, b, c):
        for _ in range_(8):
            held = a.acquire(a_at_once)
            b.acquire(1)
            b.release(1)
            if branching:
                with if_((held[0] if a_at_once > 1 else held)[0] > 0):
                    c.acquire(1)
                    c.release(1)
            else:
                c.acquire(1)
                c.release(1)
            a.release(a_at_once)

    worker = Worker(body, fn_args=[a.cons(), b.cons(), c.cons()])

    def sequence(x, y, z, a_in, b_in, c_in):
        a_in.fill(x)
        b_in.fill(y)
        c_in.fill(z)

    rt = Runtime(sequence, [_HOST] * 3 + [s.prod() for s in sources])
    module = Program(NPU2Col1(), rt, workers=[worker]).resolve_program()
    return module, (a, b, c)


def test_a_core_reading_its_fifos_in_one_order_gives_them_turns():
    """A core reading ``a``, ``b`` and ``c`` each round in one order: one channel serves all three in turn, freeing two."""
    module, (a, b, c) = _core(branching=False)
    acquirers = _acquirers([module])
    ends = [(a, 2), (b, 2), (c, 2)]
    assert not _refuses_turns(ends, True, acquirers)
    assert _turn_blocks(ends, True, 2, acquirers) == [[0, 1, 2]]


def test_a_core_reading_one_fifo_where_its_data_says_turns_the_others():
    """A core reading ``c`` only where ``a``'s data says is refused turns over all three; ``a`` and ``b``, read each round in one order, take turns.

    The partition matters: the one block of all three frees nothing, and
    ``a`` and ``b`` apart from ``c`` free one channel.
    """
    module, (a, b, c) = _core(branching=True)
    acquirers = _acquirers([module])
    ends = [(a, 2), (b, 2), (c, 2)]
    assert _refuses_turns(ends, True, acquirers)
    assert not _refuses_turns(ends[:2], True, acquirers)
    assert _turn_blocks(ends, True, 2, acquirers) == [[0, 1]]


def test_turns_are_never_refused_at_depths_the_placer_lowers_otherwise():
    """A core taking ``a`` two objects at once lowers its pool three deep (``dmaDepth``); read at the fifo's two, the turns are not refused."""
    module, (a, b, c) = _core(branching=True, a_at_once=2)
    assert not _refuses_turns([(a, 2), (b, 2), (c, 2)], True, _acquirers([module]))


@pytest.mark.parametrize("burst", [2, 2100], ids=["one_period", "past_a_period"])
def test_a_core_s_inputs_past_its_channels_are_counted_without_the_turns_its_order_refuses(
    burst, device
):
    """A core forwarding its two inputs through memtiles, an add on it bringing a third: past its two channels unless the two take turns.

    Read two of ``a`` to each ``b``, the core's period is one the placer
    reads, so the count credits the turns and leaves the placing to the
    placer. Read 2100 of ``a`` to each, the period is past what the placer
    reads (``core_turns_refusal``), so fit counts three input channels and
    waits there.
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
    with pytest.raises(NotImplementedError) as refused:
        fit(profile, [Timed(recording)], device)
    counted = "takes 3 input channels" in str(refused.value)
    assert counted == (burst > 2)
