# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Split decode's walks on the host, with the operator's own patterns (device-free, npu1 and npu2).

Q and a pad fill a lane's first object, its keys are every n-th block of each pass's heads, and O's walk takes each packed row back to its head.
"""

import aie.utils as aie_utils
import numpy as np
import pytest
from aie.iron.device import from_name

from iron.operators.mha import MHA

# Each device with its pipelines per npu1 pipeline: npu1 takes two lanes a
# column, npu2 one, so both run the same lanes.
DEVICES = {
    "npu1": (from_name("npu1", n_cols=4), 1),
    "npu2": (from_name("npu2", n_cols=8), 2),
}

CASES = [
    # Llama 3.2 1B's and 3B's, Granite's group of 5, Qwen3's of 2 at d=64,
    # MHA's of 1; Gemma 3's and Gemma 4's MQA at d=256, two lanes.
    (32, 8, 64, 4),
    (24, 8, 128, 4),
    (40, 8, 64, 4),
    (16, 8, 64, 4),
    (8, 8, 64, 4),
    (4, 1, 256, 1),
    (8, 1, 256, 1),
]


def _split(device, heads, kv_heads, d, pipelines, kv_len=4096):
    dev, per = DEVICES[device]
    with aie_utils.set_current_device(dev):
        return MHA(
            num_heads=heads,
            num_KV_heads=kv_heads,
            d=d,
            seq_len=1,
            kv_len=kv_len,
            heads_interleaved=True,
            kv_paired=True,
            num_pipelines=pipelines * per,
            cores_per_block=1,
        ).resolved(dev)


@pytest.mark.parametrize("device", DEVICES)
@pytest.mark.parametrize("heads,kv_heads,d,pipelines", CASES)
def test_q_and_its_pad_are_one_key_block(device, heads, kv_heads, d, pipelines):
    """A lane's first object is every query head flat, in order, then any keys up to one key block's object."""
    op = _split(device, heads, kv_heads, d, pipelines)
    q = np.arange(heads * d).reshape(op.Q.shape)
    assert np.array_equal(op.split_q().gather(q), np.arange(heads * d))
    obj = op.B_kv * op.lane_heads * 2 * d
    assert heads * d + op.split_pad().sizes[0] == obj


@pytest.mark.parametrize("device", DEVICES)
@pytest.mark.parametrize("heads,kv_heads,d,pipelines", CASES)
def test_a_lane_streams_every_nth_block_of_each_pass(
    device, heads, kv_heads, d, pipelines
):
    """Lane ``l``'s descriptor gives each pass's KV heads, key blocks ``l``, ``l + n``, ... at their positions, K row then V row a head."""
    op = _split(device, heads, kv_heads, d, pipelines)
    shape = op.KV.shape
    kv = np.arange(np.prod(shape)).reshape(shape)
    G, B, lanes, lh = kv_heads, op.B_kv, op.kv_lanes, op.lane_heads
    blocks = op.split_keys(0).sizes[1]
    for lane in range(lanes):
        got = op.split_keys(lane).gather(kv).reshape(G // lh, blocks, B, lh, 2, d)
        for p in range(G // lh):
            for b in range(blocks):
                keys = (lane + b * lanes) * B + np.arange(B)
                pass_heads = p * lh + np.arange(lh)
                want = kv[keys][:, pass_heads]
                assert np.array_equal(got[p, b], want), (lane, p, b)


@pytest.mark.parametrize("device", DEVICES)
@pytest.mark.parametrize("heads,kv_heads,d,pipelines", CASES)
def test_o_streams_each_packed_row_back_to_its_head(
    device, heads, kv_heads, d, pipelines
):
    """mha.cc's take_q packs rows ``i`` and ``i + 4`` from neighbouring heads of the group; the memtile's walk off the merging core's objects and the shim's take each row back to its head.

    The memtile holds two objects, a KV group's each, and walks each in its
    own slot. An even group streams rows ``a * 4 + c`` once each (a lone
    head its one row), which one walk over every group drains, so every
    element of O is written once; an odd group's repeats stream too, a walk
    a group writing them again with the same values.
    """
    op = _split(device, heads, kv_heads, d, pipelines)
    dev, _ = DEVICES[device]
    g, B_q = heads // kv_heads, op.B_q
    pairs = 1 if g == 1 else g - 1 if g % 2 else g // 2
    step = 0 if g == 1 else 1 if g % 2 else 2
    packed = [step * (i % pairs) + (j and g > 1) for j in (0, 1) for i in range(4)]
    assert sorted(set(packed)) == list(range(g))
    with aie_utils.set_current_device(dev):
        kernel = op.fused_kernel(dev, B_q, op.B_kv, 1, op.lane_heads)
    o_tiled = kernel.contract.layouts[2].stream
    # Where rescale_O puts each element of its rows, row by row.
    at = o_tiled.gather(np.arange(B_q * d).reshape(o_tiled.tensor_dims))
    rows = op.split_rows(o_tiled)
    places = np.arange(heads * d).reshape(op.O.shape)
    o = np.full(heads * d, -1)
    written = np.zeros(heads * d, dtype=int)
    streamed = [a * 4 + c for a in range(min(g, 2)) for c in range(max(g // 2, 1))]
    stream = []
    for kv_head in range(kv_heads):
        slots = np.full((2, B_q * d), -2)
        head = kv_head * g + np.array(packed)
        slots[kv_head % 2, at] = (head[:, None] * d + np.arange(d)).ravel()
        stream.append(
            rows.gather(slots.reshape(2 * B_q, d)).reshape(2, -1)[kv_head % 2]
        )
        assert stream[-1].size == op.O.obj_shape[0] * d
        if g % 2 == 0 or g == 1:
            assert np.array_equal(stream[-1].reshape(-1, d)[:, 0] // d, head[streamed])
    drains = [tap.gather(places) for tap in op.split_out()]
    assert len(drains) == (kv_heads if g % 2 and g > 1 else 1)
    drain = np.concatenate(drains)
    o[drain] = np.concatenate(stream)
    np.add.at(written, drain, 1)
    assert np.array_equal(o, np.arange(heads * d))
    if g % 2 == 0 or g == 1:
        assert (written == 1).all()
