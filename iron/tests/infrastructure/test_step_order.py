# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Which operators share an array, and the order steps of one array run in (no device)."""

from types import SimpleNamespace

import aie.utils as aie_utils
import pytest
from aie.iron.device import NPU1, NPU2

from iron.common.image import order
from iron.common.image.step import BufferRef
from iron.operators import Clamp, ReLU


def _step(name, reads=(), writes=()):
    buffers = [SimpleNamespace(drains=False)] * len(reads)
    buffers += [SimpleNamespace(drains=True)] * len(writes)
    refs = tuple(r if isinstance(r, BufferRef) else BufferRef(r) for r in reads)
    refs += tuple(w if isinstance(w, BufferRef) else BufferRef(w) for w in writes)
    return SimpleNamespace(
        op=SimpleNamespace(array=name, buffers=buffers), refs=lambda: refs
    )


@pytest.fixture
def named_arrays(monkeypatch):
    monkeypatch.setattr(order, "array_key", lambda op: op.array)


def _names(steps):
    return [s.op.array for s in steps]


def test_independent_steps_of_one_array_run_together(named_arrays):
    steps = [_step(a, ["x"], [f"y{i}"]) for i, a in enumerate("ABAB")]
    assert _names(order.fewest_loads(steps)) == ["A", "A", "B", "B"]


@pytest.mark.parametrize(
    "first, second",
    [
        (dict(writes=["t"]), dict(reads=["t"])),
        (dict(reads=["t"]), dict(writes=["t"])),
        (dict(writes=["t"]), dict(writes=["t"])),
    ],
    ids=["read_after_write", "write_after_read", "write_after_write"],
)
def test_a_step_keeps_its_place_after_one_it_shares_bytes_with(
    named_arrays, first, second
):
    steps = [_step("A"), _step("B", **first), _step("A", **second)]
    assert order.fewest_loads(steps) == steps


def test_disjoint_parts_of_a_buffer_are_independent(named_arrays):
    low, high = BufferRef("t", 0, 64), BufferRef("t", 64, 64)
    steps = [_step("A"), _step("B", writes=[low]), _step("A", writes=[high])]
    assert _names(order.fewest_loads(steps)) == ["A", "A", "B"]
    steps = [_step("A"), _step("B", writes=[low]), _step("A", reads=["t"])]
    assert order.fewest_loads(steps) == steps


@pytest.mark.parametrize("device", [NPU1, NPU2])
def test_operators_apart_only_in_their_stream_share_an_array(monkeypatch, device):
    dev = device()
    monkeypatch.setattr(aie_utils, "ensure_current_device", lambda: dev)

    def key(op):
        return order.array_key(op.resolved(dev))

    clamp = key(Clamp(size=4096, low=-1.0, high=1.0))
    assert clamp is not None
    assert clamp == key(Clamp(size=4096, low=-2.0, high=3.0))
    assert clamp != key(ReLU(size=4096))
