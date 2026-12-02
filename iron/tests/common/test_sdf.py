# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""One call of actors replaying their objectFIFO accesses: balance, deadlock and the smallest depths."""

import random
from fractions import Fraction

import numpy as np
import pytest
from aie.helpers.taplib import Affine, PerCall

from iron.common.graph.sdf import Channel, Event, Flow, _priced, changes
from iron.common.image.packaging import Kind


def test_a_two_to_three_edge_needs_p_plus_q_minus_their_gcd():
    """Three firings writing two objects into two reading three: depth 2 + 3 - gcd(2, 3) = 4."""
    write = [Event(0, True, True, 2), Event(0, True, False, 2)]
    read = [Event(0, False, True, 3), Event(0, False, False, 3)]
    flow = Flow([Channel(0, 1)], [write * 3, read * 2])
    assert flow.balance() is None
    assert flow.minimum_depths() == ({0: 4}, None)
    assert flow.runs({0: 3}) is not None


def test_a_one_to_one_chain_runs_one_object_deep():
    """A middle core holding its input while it takes an output slot still needs one object an edge."""
    middle = [
        Event(0, False, True, 1),
        Event(1, True, True, 1),
        Event(0, False, False, 1),
        Event(1, True, False, 1),
    ]
    flow = Flow(
        [Channel(0, 1), Channel(1, 2)],
        [
            [Event(0, True, True, 1), Event(0, True, False, 1)] * 4,
            middle * 4,
            [Event(1, False, True, 1), Event(1, False, False, 1)] * 4,
        ],
    )
    assert flow.minimum_depths() == ({0: 1, 1: 1}, None)


def test_a_carried_value_held_while_its_slot_is_taken_needs_two():
    """A core reading its carried value and taking the slot for the next before freeing the first needs two objects; freeing first needs one."""
    held = [
        Event(0, False, True, 1),
        Event(0, True, True, 1),
        Event(0, False, False, 1),
        Event(0, True, False, 1),
    ]
    freed_first = [
        Event(0, False, True, 1),
        Event(0, False, False, 1),
        Event(0, True, True, 1),
        Event(0, True, False, 1),
    ]
    assert Flow([Channel(0, 0, initial=1)], [held * 4]).minimum_depths() == (
        {0: 2},
        None,
    )
    assert Flow([Channel(0, 0, initial=1)], [freed_first * 4]).minimum_depths() == (
        {0: 1},
        None,
    )
    depths, why = Flow([Channel(0, 0)], [held * 4]).minimum_depths()
    assert depths == {}
    assert why is not None and "actor 0 at access 0 of 16" in why


def test_each_edge_s_minimum_depth_is_the_least_a_scan_of_every_depth_runs_at():
    """On 300 random flows that complete, each edge's minimum depth is the least depth a replay completes at, from one up.

    Every other edge is as deep as a call fills it. Every depth past it runs
    too, which bounding the search by the room a replay took relies on.
    """
    rng = random.Random(1)
    searched = 0
    for _ in range(300):
        actors = rng.randint(2, 4)
        channels, programs = [], [[] for _ in range(actors)]
        for e in range(rng.randint(1, 4)):
            producer, consumer = rng.sample(range(actors), 2)
            channels.append(
                Channel(
                    producer,
                    consumer,
                    initial=rng.choice([0, 0, 1]),
                    phase=rng.choice([0, 0, 1]),
                )
            )
            for _ in range(rng.randint(1, 6)):
                n = rng.randint(1, 3)
                programs[producer].append(
                    [Event(e, True, True, n), Event(e, True, False, n)]
                )
                programs[consumer].append(
                    [Event(e, False, True, n), Event(e, False, False, n)]
                )
        for program in programs:
            if rng.random() < 0.5:
                rng.shuffle(program)
        flow = Flow(
            channels, [[ev for pair in program for ev in pair] for program in programs]
        )
        depths, why = flow.minimum_depths()
        if why is not None:
            continue
        searched += 1
        ceiling = flow.ceiling()
        for e, depth in depths.items():
            runs_at = [
                m
                for m in range(1, ceiling[e] + 1)
                if flow.runs({**ceiling, e: m}) is None
            ]
            assert runs_at == list(range(depth, ceiling[e] + 1)), (channels, e)
    assert searched > 100


def test_rates_that_do_not_balance_name_the_edge():
    """Six objects written a call and four read leave the edge unbalanced."""
    flow = Flow(
        [Channel(0, 1)],
        [
            [Event(0, True, True, 2), Event(0, True, False, 2)] * 3,
            [Event(0, False, True, 1), Event(0, False, False, 1)] * 4,
        ],
    )
    why = flow.balance()
    assert why is not None and "6 objects written a call, 4 read" in why


def test_a_sliding_window_needs_its_window_deep():
    """DepthwiseConv1d's core as recorded: ramp up holding one to four rows, then hold five releasing one a row, then drop four.

    Five deep is the least that runs, and four deadlocks.
    """
    rows, taps = 12, 5
    out = [Event(1, True, True, 1), Event(1, True, False, 1)]
    ramp = [e for held in range(1, taps) for e in [Event(0, False, True, held), *out]]
    window = [
        Event(0, False, True, taps),
        Event(1, True, True, 1),
        Event(0, False, False, 1),
        Event(1, True, False, 1),
    ]
    conv = ramp + window * (rows - (taps - 1)) + [Event(0, False, False, taps - 1)]
    flow = Flow(
        [Channel(0, 1), Channel(1, 2)],
        [
            [Event(0, True, True, 1), Event(0, True, False, 1)] * rows,
            conv,
            [Event(1, False, True, 1), Event(1, False, False, 1)] * rows,
        ],
    )
    assert flow.balance() is None
    assert flow.minimum_depths() == ({0: taps, 1: 1}, None)
    assert flow.runs({0: taps - 1, 1: 1}) is not None


def _diamond(skip_phase: int) -> Flow:
    """Return a producer feeding a two-step path and, by a skip edge, the step joining them, four objects a call."""
    return Flow(
        [Channel(0, 1), Channel(1, 2), Channel(2, 3), Channel(0, 3, phase=skip_phase)],
        [
            [
                Event(0, True, True, 1),
                Event(3, True, True, 1),
                Event(0, True, False, 1),
                Event(3, True, False, 1),
            ]
            * 4,
            [
                Event(0, False, True, 1),
                Event(1, True, True, 1),
                Event(0, False, False, 1),
                Event(1, True, False, 1),
            ]
            * 4,
            [
                Event(1, False, True, 1),
                Event(2, True, True, 1),
                Event(1, False, False, 1),
                Event(2, True, False, 1),
            ]
            * 4,
            [
                Event(2, False, True, 1),
                Event(3, False, True, 1),
                Event(2, False, False, 1),
                Event(3, False, False, 1),
            ]
            * 4,
        ],
    )


def test_a_diamond_in_one_phase_runs_one_object_deep():
    """Each step waits on the one before it, so the skip edge's reader drains it before the producer writes again."""
    assert _diamond(skip_phase=0).minimum_depths() == ({0: 1, 1: 1, 2: 1, 3: 1}, None)


def test_a_skip_edge_read_a_phase_later_holds_the_whole_call():
    """Its reader starts only once the earlier phase has written everything, so the skip edge and the join's other input each hold all four objects."""
    flow = _diamond(skip_phase=1)
    assert flow.minimum_depths() == ({0: 1, 1: 1, 2: 4, 3: 4}, None)
    assert flow.runs({0: 1, 1: 1, 2: 4, 3: 3}) is not None


def test_a_fixed_edge_is_held_at_its_depth_and_not_searched():
    """An operator's own fifo, held at the depth its build chose, is left out of the search and constrains the rest."""
    flow = _diamond(skip_phase=1)
    assert flow.minimum_depths(fixed={3: 4}) == ({0: 1, 1: 1, 2: 4}, None)
    depths, why = flow.minimum_depths(fixed={3: 3})
    assert depths == {} and why is not None


def _timed_pair(objects: int = 4) -> tuple[Flow, list[list[Fraction]]]:
    """Return a producer spending two before each object it writes and a consumer spending three before each it frees."""
    write = [Event(0, True, True, 1), Event(0, True, False, 1)]
    read = [Event(0, False, True, 1), Event(0, False, False, 1)]
    flow = Flow([Channel(0, 1)], [write * objects, read * objects])
    costs = [
        [Fraction(0), Fraction(2)] * objects,
        [Fraction(0), Fraction(3)] * objects,
    ]
    return flow, costs


def test_one_object_deep_the_two_ends_take_turns():
    """One deep, the producer cannot write the next object until the consumer frees the last: five an object, twenty a call."""
    flow, costs = _timed_pair()
    assert flow.period({0: 1}, costs) == 20


def test_two_objects_deep_the_slower_end_sets_the_period():
    """Two deep, the producer works while the consumer does: the consumer's three an object, twelve a call, and no deeper is faster."""
    flow, costs = _timed_pair()
    assert flow.period({0: 2}, costs) == 12
    assert flow.period({0: 4}, costs) == 12


def test_a_deadlocking_depth_has_no_period():
    """A writer acquiring two objects at once on an edge one deep never proceeds."""
    flow = Flow(
        [Channel(0, 1)],
        [
            [Event(0, True, True, 2), Event(0, True, False, 2)],
            [Event(0, False, True, 2), Event(0, False, False, 2)],
        ],
    )
    costs = [[Fraction(1), Fraction(1)], [Fraction(1), Fraction(1)]]
    assert flow.period({0: 1}, costs) is None


def test_a_later_phase_starts_once_the_earlier_one_has_finished():
    """A host drain after the producer, then a host fill before the consumer a phase later: the call is the two phases end to end, once.

    The producer writes four objects at two each, drained at one each; the
    fill, a phase later, writes them at one each, read at three each.
    """
    write = [Event(0, True, True, 1), Event(0, True, False, 1)] * 4
    drain = [Event(0, False, True, 1), Event(0, False, False, 1)] * 4
    fill = [Event(1, True, True, 1), Event(1, True, False, 1)] * 4
    read = [Event(1, False, True, 1), Event(1, False, False, 1)] * 4
    flow = Flow(
        [Channel(0, 1), Channel(2, 3, phase=1)],
        [write, drain, fill, read],
        phases=[[0] * 8, [0] * 8, [1] * 8, [1] * 8],
    )
    costs = [[Fraction(0), Fraction(c)] * 4 for c in (2, 1, 1, 3)]
    assert flow.period({0: 2, 1: 2}, costs) == (2 * 4 + 1) + (1 + 3 * 4)


def test_a_core_running_steps_of_two_phases_takes_each_step_s_accesses_in_its_phase():
    """A core writes four objects, drained by the host, then reads four the host fills a phase later: its reads wait on the drain, as a later phase's actor would.

    The core writes at two each and reads at three each; the drain and the
    fill move one each.
    """
    write = [Event(0, True, True, 1), Event(0, True, False, 1)] * 4
    drain = [Event(0, False, True, 1), Event(0, False, False, 1)] * 4
    fill = [Event(1, True, True, 1), Event(1, True, False, 1)] * 4
    read = [Event(1, False, True, 1), Event(1, False, False, 1)] * 4
    flow = Flow(
        [Channel(0, 1), Channel(2, 0, phase=1)],
        [write + read, drain, fill],
        phases=[[0] * 8 + [1] * 8, [0] * 8, [1] * 8],
    )
    costs = [
        [Fraction(0), Fraction(2)] * 4 + [Fraction(0), Fraction(3)] * 4,
        [Fraction(0), Fraction(1)] * 4,
        [Fraction(0), Fraction(1)] * 4,
    ]
    assert flow.period({0: 2, 1: 2}, costs) == (2 * 4 + 1) + (1 + 3 * 4)


def test_edges_of_a_later_phase_without_the_actors_phases_are_not_timed():
    flow = Flow([Channel(0, 1, phase=1)], _timed_pair()[0].programs)
    with pytest.raises(NotImplementedError, match="the composer does not group"):
        flow.period({0: 2}, _timed_pair()[1])


def test_calls_after_the_last_access_of_a_programs_work_are_priced_with_it():
    """A kernel called after a program's last work access (a state update, or a joined worker's last member) is priced with that access, not dropped."""
    call = [((0, (n,)),) for n in range(4)]
    # Accesses 0..4; its work at 1 and 3; calls at 1, 2, 3 and after 3 (4).
    spans = [(), call[0], call[1], call[2], call[3]]
    assert _priced(spans, [1, 3]) == [call[0], call[1] + call[2] + call[3]]


def test_a_span_not_read_leaves_its_work_access_unpriced():
    """A work access with a span its program does not read among its calls is priced as the operator says (None), not by the calls read around it."""
    spans = [((0, (1,)),), None, ((0, (2,)),)]
    assert _priced(spans, [0, 2]) == [((0, (1,)),), None]


def test_a_form_changes_exactly_where_a_scan_of_every_value_finds_it():
    """On 2000 random forms of a per-call value, ``changes`` gives each value in ``(lo, hi]`` where the form differs from the value before, as a scan of every one does."""
    rng = random.Random(2)
    n = PerCall("n", Kind.SCRATCHPAD, np.int32)
    for _ in range(2000):
        form = Affine(
            n,
            scale=rng.choice([-3, -1, 0, 1, 2, 5]),
            bias=rng.randint(-40, 40),
            down=rng.randint(0, 6),
            mul=rng.choice([-2, -1, 0, 1, 3]),
            add=rng.randint(-5, 5),
            lo=rng.choice([None, rng.randint(-10, 10)]),
            hi=rng.choice([None, rng.randint(0, 30)]),
            mod=rng.choice([None, None, rng.randint(1, 7)]),
            post=rng.randint(0, 3),
        )
        lo = rng.randint(-20, 20)
        hi = lo + rng.randint(0, 300)
        scanned = [
            v
            for v in range(lo + 1, hi + 1)
            if form.evaluate({"n": v}) != form.evaluate({"n": v - 1})
        ]
        assert changes(form, lo, hi, 10**6) == scanned, form
        assert changes(form, lo, hi, 0) in (None, []), form
