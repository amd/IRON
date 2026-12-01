# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Carried values, on a device, with no host between the steps.

The graph walks a linked list and records each node in a state at the step
count. Its first version is seeded by the host: it jumps into the list
through a table it takes as input, at a plain per-call value. Every later
step is the body version, which takes nothing from the host: its Emit writes
the next run's scratchpad from the node it gathered and the step count it
started from. A step that read a stale or misplaced word leaves the cycle or
records at the wrong index, and the trail shows where.
"""

import time

import numpy as np
import pytest
from ml_dtypes import bfloat16

import iron
from iron.operators.relu import ReLU
from iron.tests.support.graphs import Trail

N = 64
STEPS = 3 * N


def _expected(successor, start):
    trail = [start]
    for _ in range(STEPS):
        trail.append(successor[trail[-1]])
    return np.array(trail, dtype=np.int32)


@pytest.mark.supported_devices("npu2")
@pytest.mark.parametrize("depth", [1, 2, 3])
def test_a_carried_loop_walks_a_linked_list_on_the_device(depth):
    rng = np.random.default_rng(depth)
    successor = rng.permutation(N).astype(np.int32)
    jump = rng.permutation(N).astype(np.int32)
    walk = Trail(successor, STEPS)
    body = walk.compile()
    first = walk.compile(jump=((N,), np.int32), feeds=body)
    assert body.plan.full_elf and first.plan.full_elf
    assert [p.kind for p in body.parameters] == ["addr", "addr"]

    loop = iron.CarriedLoop(first, body, depth=depth)
    for skip in (5, 40):
        t0 = time.perf_counter()
        done = list(loop.run(STEPS, jump, node=0, steps=0, skip=skip))
        elapsed = time.perf_counter() - t0
        assert done == list(range(STEPS))
        # first ran once and is dead now: its ctrlcode heap copy is freed
        # (not held for the loop's life), each run recreating it the same.
        assert first.callable._run is None
        got = body.read(walk.trail)
        want = _expected(successor, jump[skip])
        wrong = np.flatnonzero(got != want)
        assert not wrong.size, f"skip {skip}: first wrong step {wrong[0]}: {got[:8]}"
        # The carry holds what a next step would start from: the last node.
        planes = body.read(walk._carry)
        assert planes[0].tolist() == [want[-1], STEPS + 1], planes
        print(f"depth {depth}: {elapsed / (STEPS + 1) * 1e6:.1f} us/step")

    # The host path of the same versions still works, carry and all.
    nxt = body(node=int(want[-1]), steps=7, skip=0)
    assert dict(nxt) == {"node": successor[want[-1]], "steps": 8}
    assert body.read(walk.trail)[7] == successor[want[-1]]


class _Rectified(iron.Graph):
    """ReLU on a vector, a version taking a tensor each call and keeping nothing."""

    def body(self, x):
        return ReLU.step(x, num_aie_columns=1)


@pytest.mark.supported_devices("npu2")
@pytest.mark.parametrize("depth", [1, 2, 3])
def test_a_batch_of_calls_in_flight_each_reads_and_returns_its_own(depth):
    """Calls of a version taking a tensor, ``depth`` in flight, each return ReLU of their own input.

    Each runs in its run's own input and output buffers, so none reads or
    returns a neighbour's.
    """
    version = _Rectified().compile(x=((2048,), bfloat16))
    rng = np.random.default_rng(depth)
    inputs = [rng.standard_normal(2048).astype(bfloat16) for _ in range(2 * depth + 1)]
    loop = iron.CarriedLoop(version, version, depth=depth)
    results = loop.calls([((x,), {}) for x in inputs])
    assert len(results) == len(inputs)
    for k, (x, got) in enumerate(zip(inputs, results, strict=True)):
        (out,) = got.values()
        want = np.maximum(x, bfloat16(0))
        assert np.array_equal(out.view(np.uint16), want.view(np.uint16)), k


class _SliceOfRectified(iron.Graph):
    """ReLU of the first half of a ReLU: the inner one's output is pinned, which ``Recording.carried`` holds from one call to the next."""

    def body(self, x):
        return ReLU.step(ReLU.step(x, num_aie_columns=1)[:1024], num_aie_columns=1)


@pytest.mark.supported_devices("npu2")
def test_an_xclbin_per_step_in_flight_refuses_a_buffer_it_carries_by_name():
    """An xclbin per step's loop of 2 in flight is refused where a step writes a buffer that outlasts the call, naming it; one at a time it runs."""
    version = _SliceOfRectified().compile(x=((2048,), bfloat16), full_elf=False)
    assert not version.plan.full_elf
    with pytest.raises(NotImplementedError, match="holding relu0, which step 0"):
        iron.CarriedLoop(version, version, depth=2)
    x = np.random.default_rng(0).standard_normal(2048).astype(bfloat16)
    (got,) = iron.CarriedLoop(version, version, depth=1).calls([((x,), {})])
    (out,) = got.values()
    want = np.maximum(x[:1024], bfloat16(0))
    assert np.array_equal(out.view(np.uint16), want.view(np.uint16))
