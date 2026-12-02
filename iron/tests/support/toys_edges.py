# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Toy graphs, real IRON operators at small sizes, over the composition contract's edge axes."""

from __future__ import annotations

import dataclasses
import itertools
import math
from typing import Any, Mapping

import aie.utils as aie_utils
import numpy as np
from aie.helpers.taplib import TensorAccessPattern
from aie.iron.device import Device
from aie.iron.kernels import sample as sample_kernels
from ml_dtypes import bfloat16

import iron
from iron import Carried, Precision, Scratchpad
from iron.common.declare import Profile
from iron.common.declare.composition import Hold, Inflow, Member, Region
from iron.common.graph.record import Recording
from iron.common.image.step import BufferRef, Edge, EdgeKind, HandOff
from iron.operators.clamp import Clamp
from iron.operators.copy import Copy
from iron.operators.elementwise_add import ElementwiseAdd, RowwiseAdd
from iron.operators.elementwise_mul import ElementwiseMul, RowwiseMul
from iron.operators.gelu import GELU
from iron.operators.gemm import GEMM
from iron.operators.gemv import GEMV
from iron.operators.layer_norm import LayerNorm
from iron.operators.log import Log
from iron.operators.magnitude import Magnitude
from iron.operators.resample.op import SIDE, PatchPositions, Resample, ResampleTaps
from iron.operators.rms_norm import RMSNorm
from iron.operators.rope import RoPE
from iron.operators.sample import Sample
from iron.operators.selective_scan import SelectiveScan
from iron.operators.silu import SiLU
from iron.operators.state_slices import SLICE
from iron.tests.support import sequences
from iron.tests.support.graphs import Trail

HELDS = ("l1", "memtile", "ddr", "later_phase")


def member(op: Any) -> Member:
    """Return the ``Member`` naming ``op``'s shape as ``candidates`` does: its dims collected as a profile entry's are, and no tunables."""
    return Member(type(op), Profile.dims(type(op), vars(op)))


def realize_helds(
    edges: tuple[Edge, ...], helds: Mapping[int, str]
) -> tuple[tuple[Edge, ...], tuple[tuple[int, ...], ...], tuple[int, ...] | None]:
    """Return ``edges`` with each named index's held place realized, plus the region's ``workers`` and ``phases``.

    ``helds`` maps an edge's index to where its value waits, a ``Hold``'s
    value, each applied by ``Region.held``; an index it leaves out keeps its
    edge's given ``kind``.
    """
    region = Region((), edges)
    for index, place in helds.items():
        region = region.held(index, Hold(place))
    return region.edges, region.workers, region.phases


# ---------------------------------------------------------------------------
# Stream window: chains and topologies.
# ---------------------------------------------------------------------------


def chain(cols=(1, 1, 1), size=256):
    """Add -> RMSNorm -> ElementwiseMul: a plain three-step chain, every hand-off equal lanes."""
    add_cols, norm_cols, mul_cols = cols
    add = ElementwiseAdd(size=size, num_aie_columns=add_cols, tile_size=size)
    norm = RMSNorm(rows=1, tile_size=size, num_aie_columns=norm_cols)
    mul = ElementwiseMul(
        size=size, num_aie_columns=mul_cols, tile_size=size // mul_cols
    )
    steps = sequences.steps(
        (add, "a", "b", "h"), (norm, "h", "n"), (mul, "n", "up", "out")
    )
    recording = Recording.of_steps("toy_chain", steps, ["a", "b", "up"], ["out"])
    region = Region(
        (member(add), member(norm), member(mul)),
        (Edge(0, "y", 1, "x"), Edge(1, "y", 2, "a")),
    )
    return recording, region


def fan_in_gate_up_mul(size=256):
    """Return the MLP's gate and up projections into one multiply, the stream window's fan-in."""
    gate = GEMV(M=size, K=size, num_aie_columns=1, num_channels=1)
    up = GEMV(M=size, K=size, num_aie_columns=1, num_channels=1)
    mul = ElementwiseMul(size=size, num_aie_columns=1, tile_size=size)
    steps = sequences.steps(
        (gate, "Wg", "x", "g"), (up, "Wu", "x", "u"), (mul, "g", "u", "out")
    )
    recording = Recording.of_steps("toy_fan_in", steps, ["Wg", "Wu", "x"], ["out"])
    region = Region(
        (member(gate), member(up), member(mul)),
        # The GEMVs' 2-element output objects restage into the multiply's 256.
        (
            Edge(0, "C", 2, "a", kind=EdgeKind.STAGED),
            Edge(1, "C", 2, "b", kind=EdgeKind.STAGED),
        ),
    )
    return recording, region


def fan_out_norm_qkv(columns=(1, 1, 1), size=256):
    """RMSNorm fanned into Q, K and V projections, the stream window's fan-out."""
    qc, kc, vc = columns
    norm = RMSNorm(rows=1, tile_size=size)
    q = GEMV(M=size, K=size, feed_b=True, num_aie_columns=qc)
    k = GEMV(M=size // 4, K=size, feed_b=True, num_aie_columns=kc)
    v = GEMV(M=size // 4, K=size, feed_b=True, num_aie_columns=vc)
    steps = sequences.steps(
        (norm, "x", "n"),
        (q, "Aq", "n", "oq"),
        (k, "Ak", "n", "ok"),
        (v, "Av", "n", "ov"),
    )
    recording = Recording.of_steps(
        "toy_fan_out", steps, ["x", "Aq", "Ak", "Av"], ["oq", "ok", "ov"]
    )
    region = Region(
        (member(norm), member(q), member(k), member(v)),
        (Edge(0, "y", 1, "B"), Edge(0, "y", 2, "B"), Edge(0, "y", 3, "B")),
    )
    return recording, region


def fan_out_norm_projections(count, size=256):
    """RMSNorm fanned into ``count`` one-column projections, each output drained on one lane of its own."""
    norm = RMSNorm(rows=1, tile_size=size)
    projections = [
        GEMV(M=size // 4, K=size, feed_b=True, num_aie_columns=1) for _ in range(count)
    ]
    steps = sequences.steps(
        (norm, "x", "n"),
        *((p, f"A{i}", "n", f"o{i}") for i, p in enumerate(projections)),
    )
    recording = Recording.of_steps(
        "toy_fan_out_wide",
        steps,
        ["x", *(f"A{i}" for i in range(count))],
        [f"o{i}" for i in range(count)],
    )
    region = Region(
        (member(norm), *(member(p) for p in projections)),
        tuple(Edge(0, "y", i + 1, "B") for i in range(count)),
    )
    return recording, region


def window_with_outside_reader(size=256):
    """Add -> RMSNorm -> GEMV -> Add: the first add's row is also the window's own second input and final residual.

    Covers an intermediate also read outside the window, plus the final
    output, and is the skip connection's toy once the skip edge's depth and
    held place are named (``skip_edge``).
    """
    add = ElementwiseAdd(size=size, num_aie_columns=1, tile_size=size)
    norm = RMSNorm(rows=1, tile_size=size)
    proj = GEMV(M=size, K=size, feed_b=True, num_aie_columns=1)
    add2 = ElementwiseAdd(size=size, num_aie_columns=1, tile_size=size)
    steps = sequences.steps(
        (add, "a", "b", "h"),
        (norm, "h", "n"),
        (proj, "W", "n", "g"),
        (add2, "g", "h", "out"),
    )
    recording = Recording.of_steps(
        "toy_outside_reader", steps, ["a", "b", "W"], ["out"]
    )
    # The projection's 2-element output objects restage into the add's 256.
    forward_edges = (
        Edge(0, "y", 1, "x"),
        Edge(1, "y", 2, "B"),
        Edge(2, "C", 3, "a", kind=EdgeKind.STAGED),
    )
    return (
        recording,
        (member(add), member(norm), member(proj), member(add2)),
        forward_edges,
    )


def skip_edge(depth: int | None = None) -> Edge:
    """Return the residual edge from ``window_with_outside_reader``'s add into its own last add.

    Names only the choice of depth; where its value waits (L1, a memtile, DDR
    or a later phase) is for a caller to realize structurally on the region
    holding it, with ``realize_helds``.
    """
    return Edge(0, "y", 3, "b", depth=depth)


def skip_add_gemv_add(size=256):
    """Add -> GEMV -> Add: the residual skip over one step, held on a broadcast edge.

    A skip edge held shallow enough to deadlock hangs the device; a skip
    held 4 deep runs where a 2-deep hold deadlocks.
    """
    add = ElementwiseAdd(size=size, num_aie_columns=1, tile_size=size)
    proj = GEMV(M=size, K=size, feed_b=True, num_aie_columns=1)
    add2 = ElementwiseAdd(size=size, num_aie_columns=1, tile_size=size)
    steps = sequences.steps(
        (add, "a", "b", "h"), (proj, "W", "h", "g"), (add2, "g", "h", "out")
    )
    recording = Recording.of_steps(
        "toy_skip_add_gemv_add", steps, ["a", "b", "W"], ["out"]
    )
    members = (member(add), member(proj), member(add2))
    forward = (Edge(0, "y", 1, "B"), Edge(1, "C", 2, "a"))
    return recording, members, forward


def skip_add_gemv_add_edge(depth: int | None = None) -> Edge:
    """Return the skip edge of ``skip_add_gemv_add``, from the first add into the second."""
    return Edge(0, "y", 2, "b", depth=depth)


def shared_input_two_reads(size=256):
    """One outside input, read twice by two independent members (no on-chip edge names it)."""
    add1 = ElementwiseAdd(size=size, num_aie_columns=1, tile_size=size)
    add2 = ElementwiseMul(size=size, num_aie_columns=1, tile_size=size)
    steps = sequences.steps((add1, "x", "b1", "o1"), (add2, "x", "b2", "o2"))
    recording = Recording.of_steps(
        "toy_shared_input", steps, ["x", "b1", "b2"], ["o1", "o2"]
    )
    region = Region((member(add1), member(add2)), ())
    return recording, region


def shared_input_read_once(size=256):
    """``shared_input_two_reads``' outside input read once, its stream fed on chip to both members (``Inflow``)."""
    recording, region = shared_input_two_reads(size)
    inflows = (Inflow("x", 0, "a"), Inflow("x", 1, "a"))
    return recording, dataclasses.replace(region, inflows=inflows)


def shared_input_read_once_joined(size=256, depth=None):
    """One outside input read once by an add and by the multiply reading the add's sum: readers a path joins, its stream fed on chip to both.

    ``depth`` holds the multiply's end of the stream that deep (``Inflow.depth``).
    """
    add = ElementwiseAdd(size=size, num_aie_columns=1, tile_size=size // 4)
    mul = ElementwiseMul(size=size, num_aie_columns=1, tile_size=size // 4)
    steps = sequences.steps((add, "x", "b", "h"), (mul, "x", "h", "y"))
    recording = Recording.of_steps("toy_shared_input_joined", steps, ["x", "b"], ["y"])
    region = Region(
        (member(add), member(mul)),
        (Edge(0, "y", 1, "b"),),
        (Inflow("x", 0, "a"), Inflow("x", 1, "a", depth=depth)),
    )
    return recording, region


def shared_input_read_once_restaged(size=512):
    """One outside input read once by an add over two columns and a multiply over one: the multiply's lanes take the add's stream restaged through a memtile."""
    add = ElementwiseAdd(size=size, num_aie_columns=2, tile_size=size // 2)
    mul = ElementwiseMul(size=size, num_aie_columns=1, tile_size=size)
    steps = sequences.steps((add, "x", "b1", "o1"), (mul, "x", "b2", "o2"))
    recording = Recording.of_steps(
        "toy_shared_input_restaged", steps, ["x", "b1", "b2"], ["o1", "o2"]
    )
    region = Region(
        (member(add), member(mul)),
        inflows=(Inflow("x", 0, "a"), Inflow("x", 1, "a", EdgeKind.STAGED)),
    )
    return recording, region


def _pair(name, first, second, kind=EdgeKind.STREAM):
    """Return ``first`` -> ``second``, each ``(op, *buffers)``, recorded, and their region.

    The recording is over the buffers ``first`` does not make; the region's
    one edge is ``first``'s output into ``second``'s input of that buffer.
    """
    steps = sequences.steps(first, second)
    made = first[-1]
    inputs = sorted({b for s in (first, second) for b in s[1:-1]} - {made})
    recording = Recording.of_steps(name, steps, inputs, [second[-1]])
    (output,) = [b.name for b in first[0].buffers if b.drains]
    (input,) = [
        b.name for b, n in zip(second[0].buffers, second[1:]) if b.fills and n == made
    ]
    region = Region(
        (member(first[0]), member(second[0])), (Edge(0, output, 1, input, kind=kind),)
    )
    return recording, region


def add_into_clamp(size=2048):
    """Return a residual add clamped: ``Clamp`` reading the add's sum on chip."""
    return _pair(
        "toy_add_clamp",
        (ElementwiseAdd(size=size, tile_size=256, num_aie_columns=1), "a", "b", "h"),
        (
            Clamp(size=size, low=-1.0, high=1.0, tile_size=256, num_aie_columns=1),
            "h",
            "y",
        ),
    )


def gemv_into_gelu(M=256):
    """Return an MLP's up projection into its ``GELU``."""
    gemv = GEMV(M=M, K=M, tile_size_input=4, tile_size_output=64, num_aie_columns=1)
    return _pair(
        "toy_gemv_gelu",
        (gemv, "A", "x", "h"),
        (GELU(size=M, tile_size=64, num_aie_columns=1), "h", "y"),
    )


def magnitude_into_log(rows=64, width=640):
    """Return a spectrum's magnitudes into their ``Log``, float32 between, as log-mel computes them."""
    return _pair(
        "toy_magnitude_log",
        (Magnitude(rows=rows, width=width, num_aie_columns=1), "x", "h"),
        (
            Log(size=rows * width // 2, tile_size=width // 2, num_aie_columns=1),
            "h",
            "y",
        ),
    )


def layer_norm_into_gemv(size=256):
    """Return a ``LayerNorm``'s row into the projection reading it (its ``B``, streamed when fed)."""
    gemv = GEMV(
        M=size, K=size, tile_size_input=4, tile_size_output=64, num_aie_columns=1
    )
    return _pair(
        "toy_layer_norm_gemv",
        (LayerNorm(rows=1, tile_size=size, num_aie_columns=1), "x", "h"),
        (gemv, "A", "h", "y"),
    )


def rms_norm_into_rowwise_mul(rows=8, size=256):
    """Return an ``RMSNorm``'s rows times its weight row (``RowwiseMul``), the norm's learned scale."""
    return _pair(
        "toy_rms_norm_rowwise_mul",
        (RMSNorm(rows=rows, tile_size=size, num_aie_columns=1), "x", "h"),
        (RowwiseMul(rows=rows, tile_size=size, num_aie_columns=1), "h", "w", "y"),
    )


def gemm_into_rowwise_add(M=64, K=64, N=256):
    """Return a projection's rows plus its bias row (``RowwiseAdd``): the GEMM's tiles restaged into the add's rows.

    The GEMM at the bound device's full width, but one column on npu1,
    all of whose sixteen cores its full width would take.
    """
    npu1 = aie_utils.get_current_device().resolve().name == "npu1"
    gemm = GEMM(
        M=M, K=K, N=N, precision=Precision.MEDIUM, num_aie_columns=1 if npu1 else None
    )
    return _pair(
        "toy_gemm_rowwise_add",
        (gemm, "A", "B", "h"),
        (RowwiseAdd(rows=M, tile_size=N, num_aie_columns=1), "h", "bias", "y"),
        kind=EdgeKind.STAGED,
    )


def _image_patches(columns=2):
    """Return ``ImagePatches``' ``Resample`` at ``columns`` columns, its two ``ResampleTaps`` and its ``PatchPositions``, a 37x53 image to 96x144."""
    resample = Resample(
        height=37, width=53, out_height=96, out_width=144, num_aie_columns=columns
    )
    taps = dict(words=resample.words, slots=SIDE, num_aie_columns=columns)
    return (
        resample,
        ResampleTaps(in_size=53, out_size=144, chunks=resample.width_chunks, **taps),
        ResampleTaps(in_size=37, out_size=96, chunks=resample.height_chunks, **taps),
        PatchPositions(rows=256, out_height=96, out_width=144),
    )


def resample_taps_at_once():
    """Return ``ImagePatches``' width and height tables computed at once: two ``ResampleTaps`` beside each other, no data shared."""
    _, taps_w, taps_h, _ = _image_patches()
    steps = sequences.steps((taps_w, "taps_w"), (taps_h, "taps_h"))
    recording = Recording.of_steps("toy_resample_taps", steps, [], ["taps_w", "taps_h"])
    return recording, Region((member(taps_w), member(taps_h)))


def resample_beside_patch_positions():
    """Return ``ImagePatches``' resize and its patches' positions computed at once: ``Resample`` and ``PatchPositions``, no data shared.

    Run at once, not fed: Resample's cores loop as many times as their own
    kernel works out from the call's sizes, which the dataflow analysis of
    an edge into or out of it cannot settle.
    """
    resample, _, _, positions = _image_patches()
    steps = sequences.steps(
        (resample, "image", "taps_w", "taps_h", "patches"),
        (positions, "xy", "position_ids", "order"),
    )
    recording = Recording.of_steps(
        "toy_resample_positions",
        steps,
        ["image", "taps_w", "taps_h"],
        ["patches", "xy", "position_ids", "order"],
    )
    return recording, Region((member(resample), member(positions)))


def scan_with_state_output(heads=2, head_dim=16, state_size=16):
    """SelectiveScan, an operator with two outputs (``y`` and ``final``), into a downstream multiply on ``y``."""
    scan = SelectiveScan(rows=2, heads=heads, head_dim=head_dim, state_size=state_size)
    size = scan.rows * heads * head_dim
    mul = ElementwiseMul(size=size, num_aie_columns=1, tile_size=size)
    steps = sequences.steps(
        (scan, "xbc", "head", "dt", "state", "y", "final"), (mul, "y", "up", "out")
    )
    recording = Recording.of_steps(
        "toy_scan_output", steps, ["xbc", "head", "dt", "state", "up"], ["final", "out"]
    )
    region = Region(
        (member(scan), member(mul)), (Edge(0, "y", 1, "a", kind=EdgeKind.STAGED),)
    )
    return recording, region


def diamond_qkv_merge(size=256):
    """RMSNorm fans into Q and K, which rejoin into an Add: a reconvergent diamond.

    Stands in for attention's head merge: no head-merge operator exists in
    ``iron.operators`` yet (MHA as a graph is not built), so the merge is a
    plain add of the two projections.
    """
    norm = RMSNorm(rows=1, tile_size=size)
    q = GEMV(M=size, K=size, feed_b=True, num_aie_columns=1)
    k = GEMV(M=size, K=size, feed_b=True, num_aie_columns=1)
    merge = ElementwiseAdd(size=size, num_aie_columns=1, tile_size=size)
    steps = sequences.steps(
        (norm, "x", "n"),
        (q, "Aq", "n", "oq"),
        (k, "Ak", "n", "ok"),
        (merge, "oq", "ok", "out"),
    )
    recording = Recording.of_steps("toy_diamond", steps, ["x", "Aq", "Ak"], ["out"])
    region = Region(
        (member(norm), member(q), member(k), member(merge)),
        (
            Edge(0, "y", 1, "B"),
            Edge(0, "y", 2, "B"),
            # The projections' 2-element output objects restage into the add's.
            Edge(1, "C", 3, "a", kind=EdgeKind.STAGED),
            Edge(2, "C", 3, "b", kind=EdgeKind.STAGED),
        ),
    )
    return recording, region


def wide_mlp_window(dev: Device):
    """Return a gate/up/SiLU/multiply window at the widest tunables ``dev`` takes, an over-budget window.

    At Llama decode's recorded widths this window demands 40 cores, 24
    shim-in and 8 shim-out channels, and fits npu2 only at 4 columns; this
    toy keeps the same shape (gate, up, SiLU, multiply), each member at
    every column, the GEMVs at two channels a column, so its members take
    six cores a column, more than a column has (48 of npu2's 32).
    """
    gc = uc = sc = mc = dev.cols
    gate = GEMV(M=2048, K=2048, num_aie_columns=gc, num_channels=2)
    up = GEMV(M=2048, K=2048, num_aie_columns=uc, num_channels=2)
    silu = SiLU(size=2048, num_aie_columns=sc, tile_size=256)
    mul = ElementwiseMul(size=2048, num_aie_columns=mc, tile_size=256)
    steps = sequences.steps(
        (gate, "Wg", "x", "g"),
        (up, "Wu", "x", "u"),
        (silu, "g", "s"),
        (mul, "s", "u", "out"),
    )
    recording = Recording.of_steps("toy_wide_window", steps, ["Wg", "Wu", "x"], ["out"])
    region = Region(
        (member(gate), member(up), member(silu), member(mul)),
        (Edge(0, "C", 2, "x"), Edge(1, "C", 3, "b"), Edge(2, "y", 3, "a")),
    )
    return recording, region


# ---------------------------------------------------------------------------
# Dependences through memory: a KV-style write then read, ordered by the
# recording's shared buffer, which the dataflow analysis is to derive (no
# ``Region`` field names it).
# ---------------------------------------------------------------------------


def kv_write_then_read(position: int, table_rows: int = 8, row: int = 8):
    """Return a write of row ``position`` into a cache, then a read of its first ``n`` rows, sharing that cache buffer.

    Both are ``Copy``: the write puts one row at ``position``, and the read,
    bounded per call, gathers the rows written so far (``n`` is
    ``position + 1`` in a decode).
    """
    cache = iron.state((table_rows, row), np.int32, name="cache")

    class _KV(iron.Graph):
        def body(self, new_row, *, n: Scratchpad[np.int32]):
            Copy.step(new_row, cache[position : position + 1], dtype=np.int32)
            return Copy.step(cache[:n], dtype=np.int32)

    recording = dataclasses.replace(
        _KV().record(new_row=((1, row), np.int32)), name="toy_kv_write_read"
    )
    return recording, tuple(member(s.op) for s in recording.steps)


def rope_row_into_cache(
    table_rows: int = 8, groups: int = 4, head_dim: int = 64, at: int | None = None
):
    """Return a decode step's RoPE k into its KV cache: the rotated row written at a per-call position, each head's keys' slot, then the cache read up to it.

    The write is a ``Copy`` into ``cache[position, :, 0]``, a view at a
    per-call offset striding past each head's values, as a decoder's
    ``KVCache.attend`` writes it; the region holds the RoPE and the write,
    the edge between them in L1. Given ``at``, the position is that one,
    fixed at build.
    """
    cache = iron.state((table_rows, groups, 2, head_dim), bfloat16, name="cache")

    class _RopeIntoCache(iron.Graph):
        def body(self, x, angles, *, position: Scratchpad[np.int32]):
            cache[position, :, 0] = RoPE.step(
                x, angles, rows=groups, cols=head_dim, angle_rows=1
            )
            return Copy.step(cache[: position + 1])

    class _RopeIntoCacheAt(iron.Graph):
        def body(self, x, angles):
            cache[at, :, 0] = RoPE.step(
                x, angles, rows=groups, cols=head_dim, angle_rows=1
            )
            return Copy.step(cache[: at + 1])

    graph = _RopeIntoCache() if at is None else _RopeIntoCacheAt()
    recording = dataclasses.replace(
        graph.record(x=(groups, head_dim), angles=(1, head_dim)),
        name="toy_rope_into_cache" if at is None else f"toy_rope_into_cache_at_{at}",
    )
    region = Region(
        tuple(member(s.op) for s in recording.steps[:2]), (Edge(0, "y", 1, "x"),)
    ).held(0, Hold.L1)
    return recording, region


def angles_row_into_ropes(
    table_rows: int = 8, groups: int = 4, head_dim: int = 64, readers: int = 2
):
    """Return a decode step's RoPE angles row, copied from its table at a per-call position into the q and k RoPEs, and the region of the copy and q's.

    ``readers`` 1 leaves the k RoPE out.

    As a decoder's ``Rope.rows`` reads it for q and k: k's RoPE reads the
    copy outside the region.
    """
    rng = np.random.default_rng(0)
    table = rng.uniform(-1, 1, (table_rows, head_dim)).astype(bfloat16)

    class _AnglesIntoRope(iron.Graph):
        def __init__(self):
            self.table = iron.weight(table)

        def body(self, q, *, position: Scratchpad[np.int32]):
            angles = Copy.step(self.table[position]).reshape(1, head_dim)
            return RoPE.step(q, angles, rows=groups, cols=head_dim, angle_rows=1)

    class _AnglesIntoRopes(_AnglesIntoRope):
        def body(self, q, k, *, position: Scratchpad[np.int32]):
            angles = Copy.step(self.table[position]).reshape(1, head_dim)
            return tuple(
                RoPE.step(x, angles, rows=groups, cols=head_dim, angle_rows=1)
                for x in (q, k)
            )

    shapes = {name: (groups, head_dim) for name in ("q", "k")[:readers]}
    graph = _AnglesIntoRope() if readers == 1 else _AnglesIntoRopes()
    recording = dataclasses.replace(
        graph.record(**shapes), name=f"toy_angles_into_{readers}_ropes"
    )
    region = Region(
        tuple(member(s.op) for s in recording.steps[:2]),
        (Edge(0, "y", 1, "angles"),),
    )
    return recording, region


def gemv_v_into_cache(
    table_rows: int = 8, groups: int = 4, head_dim: int = 64, hidden: int = 256
):
    """Return a decode step's V projection into its KV cache, at a per-call position, then the cache read up to it.

    The write is a ``Copy`` into ``cache[position, :, 1]``, each head's
    values' slot, as a decoder's ``KVCache.attend`` writes ``v``; the region
    holds the GEMV, whose own sequence drains its output, and the write, the
    edge between them in L1.
    """
    cache = iron.state((table_rows, groups, 2, head_dim), bfloat16, name="cache")
    rng = np.random.default_rng(0)
    weight = rng.standard_normal((groups * head_dim, hidden)).astype(bfloat16)

    class _VIntoCache(iron.Graph):
        def __init__(self):
            self.w = iron.param(weight)

        def body(self, x, *, position: Scratchpad[np.int32]):
            cache[position, :, 1] = GEMV.step(self.w, x).reshape(groups, head_dim)
            return Copy.step(cache[: position + 1])

    recording = dataclasses.replace(
        _VIntoCache().record(x=(hidden,)), name="toy_gemv_v_into_cache"
    )
    region = Region(
        tuple(member(s.op) for s in recording.steps[:2]), (Edge(0, "C", 1, "x"),)
    ).held(0, Hold.L1)
    return recording, region


def cache_row_into_gemv(table_rows: int = 8, groups: int = 4, head_dim: int = 64):
    """Return a row written into a cache's values at a per-call position, read back and projected by a GEMV.

    The read is a ``Copy`` of ``cache[position, :, 1]``; the region holds it
    and the GEMV, the edge between them in L1. The GEMV's own sequence moves
    its ``B`` riding its ``A`` lanes (``fill(source=B)``).
    """
    cache = iron.state((table_rows, groups, 2, head_dim), bfloat16, name="cache")
    width = groups * head_dim
    weight = np.random.default_rng(0).standard_normal((width, width)).astype(bfloat16)

    class _RowIntoGemv(iron.Graph):
        def __init__(self):
            self.w = iron.param(weight)

        def body(self, x, *, position: Scratchpad[np.int32]):
            cache[position, :, 1] = x.reshape(groups, head_dim)
            return GEMV.step(self.w, Copy.step(cache[position, :, 1]).reshape(width))

    recording = dataclasses.replace(
        _RowIntoGemv().record(x=(width,)), name="toy_cache_row_into_gemv"
    )
    region = Region(
        tuple(member(s.op) for s in recording.steps[1:3]), (Edge(0, "y", 1, "B"),)
    ).held(0, Hold.L1)
    return recording, region


def interleaved_kv_write(position: int, table_rows: int = 8, row: int = 8):
    """Two writers (K and V) of one cache at interleaved elements: each writes every other row."""
    k_write = Copy(
        input_buffer_size=row,
        src=TensorAccessPattern((row,), 0, [1, 1, 1, row], [0, 0, 0, 1]),
        output_buffer_size=table_rows * row,
        dst=TensorAccessPattern(
            (table_rows * row,), 2 * position * row, [1, 1, 1, row], [0, 0, 0, 1]
        ),
        dtype=np.int32,
    )
    v_write = Copy(
        input_buffer_size=row,
        src=TensorAccessPattern((row,), 0, [1, 1, 1, row], [0, 0, 0, 1]),
        output_buffer_size=table_rows * row,
        dst=TensorAccessPattern(
            (table_rows * row,), (2 * position + 1) * row, [1, 1, 1, row], [0, 0, 0, 1]
        ),
        dtype=np.int32,
    )
    steps = sequences.steps((k_write, "k_row", "cache"), (v_write, "v_row", "cache"))
    recording = Recording.of_steps(
        "toy_interleaved_write", steps, ["k_row", "v_row", "cache"], ["cache"]
    )
    return recording, (member(k_write), member(v_write))


# ---------------------------------------------------------------------------
# Feedback loops: cycles carried by initial values, within and across calls.
# ---------------------------------------------------------------------------


def scan_state_cycle(heads=2, head_dim=16, state_size=16):
    """Return a running state updated every firing within a call: ``SelectiveScan``'s own recurrence, named as a self-loop edge.

    Its state is both the scan's own input and output, so the edge's
    ``producer`` and ``consumer`` are the same part; the initial tokens on it
    are the recording's and the operator's own, which the dataflow analysis
    derives.
    """
    scan = SelectiveScan(rows=4, heads=heads, head_dim=head_dim, state_size=state_size)
    size = scan.rows * heads * head_dim
    mul = ElementwiseMul(size=size, num_aie_columns=1, tile_size=size)
    steps = sequences.steps(
        (scan, "xbc", "head", "dt", "state", "y", "state"), (mul, "y", "up", "out")
    )
    recording = Recording.of_steps(
        "toy_scan_cycle",
        steps,
        ["xbc", "head", "dt", "up"],
        ["out"],
        feedback=["state"],
    )
    members = (member(scan), member(mul))
    cycle = Edge(0, "final", 0, "state")
    # The scan's lanes join into the multiply's one, through a memtile.
    forward = (Edge(0, "y", 1, "a", kind=EdgeKind.STAGED),)
    return recording, members, forward, cycle


def scan_bounded(rows=8, block_rows=2) -> tuple[Recording, Region]:
    """Return ``SelectiveScan`` over ``rows`` rows, ``xbc`` and ``dt`` bounded per call to ``n``, ``block_rows`` a kernel call, and its region.

    Each core computes a block's live rows from ``n`` as it runs: the
    kernel's ``valid`` scalar, ``clamp(n - b * block_rows, 0, block_rows)``.
    """
    shape = dict(
        rows=rows,
        heads=2,
        head_dim=16,
        state_size=16,
        columns=1,
        block=block_rows * SLICE,
    )
    scan = SelectiveScan(**shape)

    class _Bounded(iron.Graph):
        def body(self, xbc, dt, head, state, *, n: Scratchpad[np.int32]):
            return SelectiveScan.step(xbc[:n], dt[:n], head, state, **shape)

    recording = _Bounded().record(
        xbc=(scan.rows, scan.width),
        dt=(scan.rows, scan.heads),
        head=((scan.heads, 3), np.float32),
        state=((scan.heads, scan.head_dim, scan.state_size), np.float32),
    )
    return recording, Region((member(scan),))


def racing_skip(rounds: int, tile: int = 256) -> tuple[Recording, Region]:
    """Return SiLU's eight lanes, bounded per call, held in L1 into Mul's two and restaged through memtiles, one deep, into Add's two.

    Bounded, each lane moves its ``rounds`` tiles of ``tile`` round-robin, so
    each four-lane join takes ``rounds`` rounds a call. Over packets, three
    lanes of each ride out of order into Mul's join, and so into Add's
    memtile join too.
    """
    size = 8 * tile * rounds

    class _RacingSkip(iron.Graph):
        def body(self, x, up, *, n: Scratchpad[np.int32]):
            y = SiLU.step(x[:n], tile_size=tile, num_aie_columns=8)
            m = ElementwiseMul.step(y, up, tile_size=4 * tile, num_aie_columns=2)
            return ElementwiseAdd.step(m, y, tile_size=4 * tile, num_aie_columns=2)

    recording = _RacingSkip().record(x=(size,), up=(size,))
    region = Region(
        (Member(SiLU, {}), Member(ElementwiseMul, {}), Member(ElementwiseAdd, {})),
        (
            Edge(0, "y", 1, "a"),
            Edge(0, "y", 2, "b", kind=EdgeKind.STAGED, depth=1),
            Edge(1, "y", 2, "a"),
        ),
        workers=((0, 1, 2),),
    )
    return recording, region


def join_read_first_outside_its_group() -> tuple[Recording, Region]:
    """Return Add's eight lanes joined in L1 for RMSNorm, in Add's worker group, after a step outside it restages them through memtiles.

    The output's first reader, the second Add, runs before RMSNorm and in no
    worker group, so its staged edge has no chosen depth.
    """
    add = ElementwiseAdd(size=1536, num_aie_columns=8, tile_size=96)
    add2 = ElementwiseAdd(size=1536, num_aie_columns=2, tile_size=768)
    norm = RMSNorm(rows=1, tile_size=1536, num_aie_columns=1)
    steps = sequences.steps(
        (add, "a", "b", "h"), (add2, "c", "h", "s"), (norm, "h", "n")
    )
    recording = Recording.of_steps(
        "join_read_first_outside", steps, ["a", "b", "c"], ["s", "n"]
    )
    region = Region(
        (member(add), member(add2), member(norm)),
        (Edge(0, "y", 1, "b", kind=EdgeKind.STAGED), Edge(0, "y", 2, "x")),
        workers=((0, 2),),
    )
    return recording, region


def sample_token_cycle(
    size=256, vocab=256, positions=4
) -> tuple[Recording, tuple[Member, ...], tuple[Edge, ...]]:
    """Return a decode step as Llama's records it: the token drawn in a call is the next call's, through Sample.

    The carried ``token``'s embedding row is looked up and written to a
    cache at the carried ``position`` (``Copy``), projected to logits
    (``GEMV``), and ``Sample`` draws from them into its ``draws`` and
    ``drawn`` states, the drawn token carried with the next position
    (``iron.carry``). Returns the recording, the projection's and the
    draw's members, and the edge staging the logits into the draw.
    """
    rows = sample_kernels.ROW_WORDS

    class _DecodeDraw(iron.Graph):
        def __init__(self):
            self.cache = iron.state((positions, size))
            self.draws = iron.state((positions, rows), np.int32)
            self.drawn = iron.state((positions,), np.int32)

        def body(self, E, A, *, token: Carried[np.int32], position: Carried[np.int32]):
            x = Copy.step(E[token])
            Copy.step(x, self.cache[position])
            logits = GEMV.step(A, x.reshape(size), num_aie_columns=1)
            _, drawn = Sample.step(
                logits,
                self.draws,
                self.drawn,
                row=position * rows,
                at=position,
                k_max=4,
                cores=1,
            )
            return iron.carry(token=drawn, position=position + 1)

    recording = _DecodeDraw().record(E=(vocab, size), A=(vocab, size))
    project, draw = (s.op for s in recording.steps[2:])
    members = (member(project), member(draw))
    return recording, members, (Edge(0, "C", 1, "logits", kind=EdgeKind.STAGED),)


def cross_call_trail(successor_len=8, steps=4):
    """``Trail``'s body version: a node gathered and recorded each call, the next call's node and step count its own carry.

    No ``Region``/``Edge`` field names this cycle: ``Trail`` threads it
    through ``iron.carry``, a graph-level mechanism outside the Region's
    parts and edges (a gap the report calls out).
    """
    successor = np.random.default_rng(0).permutation(successor_len).astype(np.int32)
    trail = Trail(successor, steps)
    recording = trail.record()
    region = Region(tuple(member(s.op) for s in recording.steps))
    return recording, region


# ---------------------------------------------------------------------------
# Hand-off shapes: both directions over the stream window's chains. Each
# toy realizes its named ``HandOff`` with real lane counts; the dataflow
# analysis is what derives that the hand-off is this shape, never the toy.
# ---------------------------------------------------------------------------


def join_in_pairs(dev: Device, size=2048):
    """ElementwiseAdd at every column of ``dev`` joined in pairs into RMSNorm at half of them (8 into 4 on npu2): realizes ``HandOff.JOIN``."""
    add = ElementwiseAdd(size=dev.cols * size, num_aie_columns=dev.cols, tile_size=size)
    norm = RMSNorm(rows=dev.cols, tile_size=size, num_aie_columns=dev.cols // 2)
    steps = sequences.steps((add, "a", "b", "mid"), (norm, "mid", "out"))
    recording = Recording.of_steps("toy_join", steps, ["a", "b"], ["out"])
    region = Region(
        (member(add), member(norm)), (Edge(0, "y", 1, "x", kind=EdgeKind.STAGED),)
    )
    return recording, region


def split_in_two(dev: Device, size=2048):
    """GEMV at half of ``dev``'s columns, each lane split in two into SiLU at all: realizes ``HandOff.SPLIT`` (npu2's 4 -> 8 split once hung)."""
    gemv = GEMV(M=size, K=size, num_aie_columns=dev.cols // 2, feed_b=True)
    silu = SiLU(size=size, num_aie_columns=dev.cols, tile_size=size // dev.cols)
    steps = sequences.steps((gemv, "A", "B", "mid"), (silu, "mid", "out"))
    recording = Recording.of_steps("toy_split", steps, ["A", "B"], ["out"])
    region = Region(
        (member(gemv), member(silu)), (Edge(0, "C", 1, "x", kind=EdgeKind.STAGED),)
    )
    return recording, region


def strided_state_written_then_read(
    positions=64, row=128, run=32, tile=1024, read=None
):
    """Return a write of each position's first ``run`` elements of a state in objects of ``run``, read back in objects of ``tile``, and the region over both.

    The staged edge carries part of the state's elements, restaged as
    slices. The reader takes each position's first ``read`` elements, ``run``
    unless given.
    """
    kv = iron.state((positions, row), name="kv")

    class StridedWriteRead(iron.Graph):
        def body(self, x):
            Copy.step(x, kv[:, :run], tile_size=run, num_channels=1)
            return Copy.step(kv[:, : read or run], tile_size=tile, num_channels=1)

    recording = StridedWriteRead().record(x=(positions, run))
    write, reader = (s.op for s in recording.steps)
    region = Region(
        (member(write), member(reader)),
        (Edge(0, "y", 1, "x", kind=EdgeKind.STAGED),),
    )
    return recording, region


def broadcast_weight_to_columns(dev: Device, size=2048):
    """One vector read by every column of a GEMV at half of ``dev``'s columns: realizes ``HandOff.BROADCAST``."""
    add = ElementwiseAdd(size=size, num_aie_columns=1, tile_size=size)
    gemv = GEMV(M=size, K=size, num_aie_columns=dev.cols // 2, feed_b=True)
    steps = sequences.steps((add, "a", "b", "mid"), (gemv, "A", "mid", "out"))
    recording = Recording.of_steps("toy_broadcast", steps, ["a", "b", "A"], ["out"])
    region = Region((member(add), member(gemv)), (Edge(0, "y", 1, "B"),))
    return recording, region


def slices_qkv(size=2048):
    """One GEMV computing ``[q|k|v]`` into one buffer, each third read by its own consumer: realizes ``HandOff.SLICES``.

    A consumer reading part of a stream takes it off a memtile: the edges are staged.
    """
    qkv = GEMV(M=3 * size, K=size, num_aie_columns=1, feed_b=True)
    third = size * np.dtype(bfloat16).itemsize
    readers = [SiLU(size=size, num_aie_columns=1) for _ in range(3)]
    steps = sequences.steps(
        (qkv, "A", "x", "qkv"),
        *(
            (silu, BufferRef("qkv", k * third, third), name)
            for k, (silu, name) in enumerate(zip(readers, ("q", "k", "v")))
        ),
    )
    recording = Recording.of_steps("toy_slices", steps, ["A", "x"], ["q", "k", "v"])
    region = Region(
        tuple(member(s.op) for s in recording.steps),
        tuple(Edge(0, "C", k, "x", kind=EdgeKind.STAGED) for k in (1, 2, 3)),
    )
    return recording, region


def halves_in_one_object(size=512):
    """An add writing ``[p|q]`` as its one object a call, each half read whole by its own SiLU: ``HandOff.SLICES`` a core can hold.

    Held in L1, the two SiLUs read their halves in place on the add's core,
    the second through an alias of the add's buffer at its offset: one core's
    two drains and two fills, within a core tile's channels.
    """
    add = ElementwiseAdd(size=2 * size, num_aie_columns=1, tile_size=2 * size)
    half = size * np.dtype(bfloat16).itemsize
    readers = [SiLU(size=size, num_aie_columns=1, tile_size=size) for _ in range(2)]
    steps = sequences.steps(
        (add, "a", "b", "pq"),
        *(
            (silu, BufferRef("pq", k * half, half), name)
            for k, (silu, name) in enumerate(zip(readers, ("p", "q")))
        ),
    )
    recording = Recording.of_steps("toy_halves", steps, ["a", "b"], ["p", "q"])
    region = Region(
        tuple(member(s.op) for s in recording.steps),
        tuple(Edge(0, "y", k, "x", kind=EdgeKind.STAGED) for k in (1, 2)),
    )
    return recording, region


def ratio_two_into_three(dev: Device, size=288):
    """GEMV at half of ``dev``'s columns into a multiply at three quarters (4 into 6 on npu2): realizes ``HandOff.RATIO``.

    A consumer lane takes parts of two producer lanes.
    """
    producers, consumers = lane_counts(HandOff.RATIO, dev.cols)
    gemv = GEMV(M=size, K=size, num_aie_columns=producers, feed_b=True)
    mul = ElementwiseMul(
        size=size, num_aie_columns=consumers, tile_size=size // consumers
    )
    steps = sequences.steps((gemv, "A", "B", "mid"), (mul, "mid", "up", "out"))
    recording = Recording.of_steps("toy_ratio", steps, ["A", "B", "up"], ["out"])
    region = Region(
        (member(gemv), member(mul)), (Edge(0, "C", 1, "a", kind=EdgeKind.STAGED),)
    )
    return recording, region


def ratio_two_into_three_sliced_too(dev: Device, size=384):
    """``ratio_two_into_three``, held in L1, its GEMV's output also read in halves by two SiLUs, off a memtile."""
    producers, consumers = lane_counts(HandOff.RATIO, dev.cols)
    gemv = GEMV(M=size, K=size, num_aie_columns=producers, feed_b=True)
    mul = ElementwiseMul(
        size=size, num_aie_columns=consumers, tile_size=size // consumers
    )
    halves = [
        SiLU(size=size // 2, num_aie_columns=1, tile_size=size // 2) for _ in range(2)
    ]
    half = size // 2 * np.dtype(bfloat16).itemsize
    steps = sequences.steps(
        (gemv, "A", "B", "mid"),
        (mul, "mid", "up", "out"),
        *(
            (silu, BufferRef("mid", k * half, half), name)
            for k, (silu, name) in enumerate(zip(halves, ("head", "tail")))
        ),
    )
    recording = Recording.of_steps(
        "toy_ratio_sliced_too", steps, ["A", "B", "up"], ["out", "head", "tail"]
    )
    region = (
        Region(
            (member(gemv), member(mul), *(member(silu) for silu in halves)),
            (
                Edge(0, "C", 1, "a", kind=EdgeKind.STAGED),
                Edge(0, "C", 2, "x", kind=EdgeKind.STAGED),
                Edge(0, "C", 3, "x", kind=EdgeKind.STAGED),
            ),
        )
        .held(0, Hold.L1)
        .deepened(0, 2)
    )
    return recording, region


def ratio_three_into_two(dev: Device, size=288):
    """Return the reverse of ``ratio_two_into_three``: a multiply at three quarters of ``dev``'s columns into an add at half.

    Each of the add's lanes takes parts of two of the multiply's.
    """
    consumers, producers = lane_counts(HandOff.RATIO, dev.cols)
    mul = ElementwiseMul(
        size=size, num_aie_columns=producers, tile_size=size // producers
    )
    add = ElementwiseAdd(
        size=size, num_aie_columns=consumers, tile_size=size // consumers
    )
    steps = sequences.steps((mul, "a", "b", "mid"), (add, "mid", "c", "out"))
    recording = Recording.of_steps("toy_ratio_reverse", steps, ["a", "b", "c"], ["out"])
    region = Region(
        tuple(member(s.op) for s in recording.steps),
        (Edge(0, "y", 1, "a", kind=EdgeKind.STAGED),),
    )
    return recording, region


def layout_transpose(rows=64, cols=128, tile=32, columns=1):
    """GEMM's ``tile`` x ``tile`` output tiles read by RMSNorm as whole rows: realizes ``HandOff.LAYOUT``.

    A tile narrower than a row is not a run of whole rows, so the rows a
    norm reads need the tiles' elements reordered on the way. GEMM runs on
    ``columns`` columns, a lane each.
    """
    gemm = GEMM(
        M=rows,
        K=rows,
        N=cols,
        precision=Precision.MEDIUM,
        num_aie_columns=columns,
        tile_m=tile,
        tile_n=tile,
    )
    norm = RMSNorm(rows=rows, tile_size=cols, num_aie_columns=1)
    steps = sequences.steps((gemm, "A", "B", "mid"), (norm, "mid", "out"))
    recording = Recording.of_steps("toy_layout", steps, ["A", "B"], ["out"])
    region = Region(
        tuple(member(s.op) for s in recording.steps),
        (Edge(0, "C", 1, "x", kind=EdgeKind.STAGED),),
    )
    return recording, region


def gemm_tiles_into_norm_rows(tile=32):
    """Return GEMM's two cores' ``tile`` x ``tile`` output tiles read by RMSNorm's two lanes, each tile one row: lanes meeting core for core, in order.

    The two row-block cores' tiles are the output's two halves, each a
    lane's row of ``tile * tile``, so the cores hand off ``HandOff.EQUAL``.
    """
    gemm = GEMM(
        M=2 * tile,
        K=2 * tile,
        N=tile,
        precision=Precision.MEDIUM,
        num_aie_columns=1,
        tile_m=tile,
        tile_n=tile,
    )
    norm = RMSNorm(rows=2, tile_size=tile * tile, num_aie_columns=2)
    steps = sequences.steps((gemm, "A", "B", "mid"), (norm, "mid", "out"))
    recording = Recording.of_steps("toy_tiles_into_rows", steps, ["A", "B"], ["out"])
    region = Region(
        tuple(member(s.op) for s in recording.steps), (Edge(0, "C", 1, "x"),)
    )
    return recording, region


def held_in_l1(
    recording: Recording, region: Region, depth: int = 2
) -> tuple[Recording, Region]:
    """Return ``recording`` and ``region`` with every edge held in L1 ``depth`` deep, its two steps on one worker (``Region.held``).

    A chosen depth keeps the composer's join of the steps' cores rather than
    IRON's fold of them (``composed_folds``).
    """
    for index in range(len(region.edges)):
        region = region.held(index, Hold.L1).deepened(index, depth)
    return recording, region


def join_rows_into_one(size=256, rows=2):
    """RMSNorm's ``rows`` row lanes joined into one SiLU lane: ``HandOff.JOIN`` with each step taking one input."""
    norm = RMSNorm(rows=rows, tile_size=size, num_aie_columns=rows)
    silu = SiLU(size=rows * size, num_aie_columns=1, tile_size=rows * size)
    steps = sequences.steps((norm, "x", "mid"), (silu, "mid", "out"))
    recording = Recording.of_steps("toy_join_rows", steps, ["x"], ["out"])
    region = Region((member(norm), member(silu)), (Edge(0, "y", 1, "x"),))
    return recording, region


def split_into_rows(size=256, rows=2, keep=False):
    """One SiLU lane split into RMSNorm's ``rows`` row lanes: ``HandOff.SPLIT`` with each step taking one input.

    ``keep`` drains the SiLU's output to the host too.
    """
    silu = SiLU(size=rows * size, num_aie_columns=1, tile_size=rows * size)
    norm = RMSNorm(rows=rows, tile_size=size, num_aie_columns=rows)
    steps = sequences.steps((silu, "x", "mid"), (norm, "mid", "out"))
    recording = Recording.of_steps(
        "toy_split_rows", steps, ["x"], ["out", "mid"] if keep else ["out"]
    )
    region = Region((member(silu), member(norm)), (Edge(0, "y", 1, "x"),))
    return recording, region


def split_into_rows_read_elsewhere(size=256, rows=2):
    """One SiLU lane split into RMSNorm's ``rows`` row lanes, its output read whole by a second SiLU too: ``HandOff.SPLIT`` of an output read elsewhere."""
    silu = SiLU(size=rows * size, num_aie_columns=1, tile_size=rows * size)
    norm = RMSNorm(rows=rows, tile_size=size, num_aie_columns=rows)
    other = SiLU(size=rows * size, num_aie_columns=1, tile_size=rows * size)
    steps = sequences.steps(
        (silu, "x", "mid"), (norm, "mid", "out"), (other, "mid", "out2")
    )
    recording = Recording.of_steps(
        "toy_split_rows_read_elsewhere", steps, ["x"], ["out", "out2"]
    )
    region = Region(
        (member(silu), member(norm), member(other)),
        (Edge(0, "y", 1, "x"), Edge(0, "y", 2, "x")),
    )
    return recording, region


def split_into_rows_and_a_memtile_split(size=256, rows=2):
    """One SiLU lane split into one RMSNorm's ``rows`` row lanes, and through a memtile into another's: two links read the lane, each pool its own."""
    silu = SiLU(size=rows * size, num_aie_columns=1, tile_size=rows * size)
    norm = RMSNorm(rows=rows, tile_size=size, num_aie_columns=rows)
    other = RMSNorm(rows=rows, tile_size=size, num_aie_columns=rows)
    steps = sequences.steps(
        (silu, "x", "mid"), (norm, "mid", "out"), (other, "mid", "out2")
    )
    recording = Recording.of_steps(
        "toy_split_rows_and_a_memtile_split", steps, ["x"], ["out", "out2"]
    )
    region = Region(
        (member(silu), member(norm), member(other)),
        (Edge(0, "y", 1, "x"), Edge(0, "y", 2, "x", kind=EdgeKind.STAGED)),
    )
    return recording, region


def kept_split_beside_a_deep_join(size=128, depth=40):
    """Two restages held in L1 in one region: a split the host drains too, then a join ``depth`` rounds deep.

    SiLU's lane splits into RMSNorm's two rows, not built yet (an output read
    elsewhere too); another RMSNorm's three rows join into a SiLU lane, whose
    pool takes a buffer descriptor a round on its core, past a core tile's at
    the default ``depth``, as on another row's core, where the third lands by
    DMA too.
    """
    split = SiLU(size=2 * size, num_aie_columns=1, tile_size=2 * size)
    rows = RMSNorm(rows=2, tile_size=size, num_aie_columns=2)
    norm = RMSNorm(rows=3, tile_size=size, num_aie_columns=3)
    join = SiLU(size=3 * size, num_aie_columns=1, tile_size=3 * size)
    steps = sequences.steps(
        (split, "x", "mid"), (rows, "mid", "out"), (norm, "u", "v"), (join, "v", "w")
    )
    recording = Recording.of_steps(
        "toy_kept_split_beside_a_deep_join", steps, ["x", "u"], ["out", "mid", "w"]
    )
    region = Region(
        (member(split), member(rows), member(norm), member(join)),
        (Edge(0, "y", 1, "x"), Edge(2, "y", 3, "x")),
    )
    region = region.held(0, Hold.L1).held(1, Hold.L1).deepened(1, depth)
    return recording, region


def join_rows_after_rows(size=256):
    """SiLU's two lanes into RMSNorm's two rows, joined into one SiLU lane: a join whose producer is not first on its cores, held in L1 with its input."""
    first = SiLU(size=2 * size, num_aie_columns=2, tile_size=size)
    norm = RMSNorm(rows=2, tile_size=size, num_aie_columns=2)
    last = SiLU(size=2 * size, num_aie_columns=1, tile_size=2 * size)
    steps = sequences.steps((first, "x", "h"), (norm, "h", "mid"), (last, "mid", "out"))
    recording = Recording.of_steps("toy_join_after_rows", steps, ["x"], ["out"])
    region = Region(
        (member(first), member(norm), member(last)),
        (Edge(0, "y", 1, "x"), Edge(1, "y", 2, "x")),
    )
    return recording, region


def rows_into_rope(cols=256, streamed=False):
    """Return a SiLU's line read by RoPE as one row of ``cols``: one lane each, in order, in RoPE's rank-2 objects.

    ``streamed`` makes the SiLU read a first SiLU's output on chip rather
    than from the host. Held in L1 the line is still restaged, its pool read
    by DMA as RoPE's own type.
    """
    silu = SiLU(size=cols, num_aie_columns=1, tile_size=cols)
    rope = RoPE(rows=1, cols=cols, num_aie_columns=1)
    named = [(silu, "x", "mid"), (rope, "mid", "angles", "out")]
    if streamed:
        first = SiLU(size=cols, num_aie_columns=1, tile_size=cols)
        named = [(first, "x", "h"), (silu, "h", "mid"), (rope, "mid", "angles", "out")]
    steps = sequences.steps(*named)
    recording = Recording.of_steps(
        "toy_rows_into_rope", steps, ["x", "angles"], ["out"]
    )
    ops = [n[0] for n in named]
    edges = tuple(Edge(k, "y", k + 1, "x") for k in range(len(ops) - 1))
    return recording, Region(tuple(member(op) for op in ops), edges)


def join_of_sums_into_one(size=256, lanes=2):
    """Return an add's ``lanes`` lanes joined into one SiLU lane: the add's own two host inputs take both of the joining core's input channels."""
    add = ElementwiseAdd(size=lanes * size, num_aie_columns=lanes, tile_size=size)
    silu = SiLU(size=lanes * size, num_aie_columns=1, tile_size=lanes * size)
    steps = sequences.steps((add, "a", "b", "mid"), (silu, "mid", "out"))
    recording = Recording.of_steps("toy_join_of_sums", steps, ["a", "b"], ["out"])
    region = Region((member(add), member(silu)), (Edge(0, "y", 1, "x"),))
    return recording, region


def join_of_two_streams(size=256):
    """Two SiLUs streamed core to core into an add's two inputs, the add's two lanes joined into one SiLU lane: the add takes no input from off the array."""
    left = SiLU(size=2 * size, num_aie_columns=2, tile_size=size)
    right = SiLU(size=2 * size, num_aie_columns=2, tile_size=size)
    add = ElementwiseAdd(size=2 * size, num_aie_columns=2, tile_size=size)
    last = SiLU(size=2 * size, num_aie_columns=1, tile_size=2 * size)
    steps = sequences.steps(
        (left, "p", "a"), (right, "q", "b"), (add, "a", "b", "h"), (last, "h", "out")
    )
    recording = Recording.of_steps("toy_join_of_streams", steps, ["p", "q"], ["out"])
    region = Region(
        tuple(member(s.op) for s in recording.steps),
        (
            Edge(0, "y", 2, "a"),
            Edge(1, "y", 2, "b"),
            Edge(2, "y", 3, "x", kind=EdgeKind.STREAM, depth=2),
        ),
    ).held(2, Hold.L1)
    return recording, region


def ratio_two_into_three_rows(size=96):
    """SiLU at two columns into SiLU at three: ``HandOff.RATIO`` with each step taking one input."""
    first = SiLU(size=6 * size, num_aie_columns=2, tile_size=3 * size)
    second = SiLU(size=6 * size, num_aie_columns=3, tile_size=2 * size)
    steps = sequences.steps((first, "x", "mid"), (second, "mid", "out"))
    recording = Recording.of_steps("toy_ratio_rows", steps, ["x"], ["out"])
    region = Region((member(first), member(second)), (Edge(0, "y", 1, "x"),))
    return recording, region


def ratio_rows(producers=3, consumers=5, size=64):
    """SiLU at ``producers`` columns into SiLU at ``consumers``: ``HandOff.RATIO`` with each step taking one input.

    Three into five, the second producer lane leads no consumer lane, so
    its core runs no consumer: it sends its three pieces alone, while the
    first lane's core sends one beside its consumer's drain.
    """
    first = SiLU(
        size=producers * consumers * size,
        num_aie_columns=producers,
        tile_size=consumers * size,
    )
    second = SiLU(
        size=producers * consumers * size,
        num_aie_columns=consumers,
        tile_size=producers * size,
    )
    steps = sequences.steps((first, "x", "mid"), (second, "mid", "out"))
    recording = Recording.of_steps("toy_ratio_rows", steps, ["x"], ["out"])
    region = Region((member(first), member(second)), (Edge(0, "y", 1, "x"),))
    return recording, region


def ratio_three_into_two_from_a_multiply(size=96):
    """Return a multiply at three columns into SiLU at two: ``HandOff.RATIO`` whose first SiLU lane joins on a core reading the multiply's two inputs too."""
    mul = ElementwiseMul(size=6 * size, num_aie_columns=3, tile_size=2 * size)
    silu = SiLU(size=6 * size, num_aie_columns=2, tile_size=3 * size)
    steps = sequences.steps((mul, "x", "w", "mid"), (silu, "mid", "out"))
    recording = Recording.of_steps("toy_ratio_mul", steps, ["x", "w"], ["out"])
    region = Region((member(mul), member(silu)), (Edge(0, "y", 1, "x"),))
    return recording, region


# ---------------------------------------------------------------------------
# Combinations: one builder over the edge axes.
# ---------------------------------------------------------------------------

SHAPES = (
    HandOff.EQUAL,
    HandOff.JOIN,
    HandOff.SPLIT,
    HandOff.RATIO,
    HandOff.BROADCAST,
    HandOff.SLICES,
    HandOff.LAYOUT,
)
ROLES = (
    "chain",
    "fan_out",
    "fan_in",
    "skip",
    "diamond",
    "through_memory",
    "feedback",
)
DEPTHS = ("min_minus_one", "min", "knee", "more")
RATES = ("same", "different")
SIZES = ("recorded", "smaller")

_EDGE_SIZE = 1536


def lane_counts(shape: HandOff, columns: int) -> tuple[int, int]:
    """Return the (producer, consumer) lane counts standing in for ``shape`` on an array ``columns`` wide.

    A plain count ratio stands in for the shape's real routing pattern
    (BROADCAST, SLICES and LAYOUT are really about which elements a lane
    reads, not how many); the full, per-pattern realization of every shape
    is ``test_tuning_hand_off_shapes.py``'s job, one toy per shape with no
    role or held place crossed in. A join and a split span the array; a
    ratio is half its columns against three quarters (4 and 6 on npu2, 2 and
    3 on npu1).
    """
    half = columns // 2
    return {
        HandOff.EQUAL: (2, 2),
        HandOff.JOIN: (columns, 2),
        HandOff.SPLIT: (2, columns),
        HandOff.RATIO: (half, half + half // 2),
        HandOff.BROADCAST: (1, 4),
        HandOff.SLICES: (1, 3),
        HandOff.LAYOUT: (4, 1),
    }[shape]


def _next(values: tuple, value) -> Any:
    """Return the value after ``value`` in ``values``, cyclically (never ``value`` itself)."""
    return values[(values.index(value) + 1) % len(values)]


def min_depth(rate_pair: tuple[int, int]) -> int:
    """Return the minimum deadlock-free depth of an edge at ``rate_pair``: ``p + c - gcd(p, c)``."""
    p, c = rate_pair
    return p + c - math.gcd(p, c)


def depth_from_bounds(depth: str, minimum: int, knee: int) -> int:
    """Return the depth ``depth`` (min−1, min, knee or more) names, given ``minimum`` and ``knee``."""
    return {
        "min_minus_one": minimum - 1,
        "min": minimum,
        "knee": knee,
        "more": knee + 1,
    }[depth]


def with_resolved_depth(region: Region, index: int, depth: int) -> Region:
    """Return ``region`` with its edge at ``index`` set to the concrete depth ``depth`` (``Region.deepened``).

    Used once a test has resolved a combination toy's symbolic depth name
    (min−1, min, knee, more) against ``iron.common.graph.sdf.analyze``'s real
    ``min_depth``/``knee_depth`` for that edge.
    """
    return region.deepened(index, depth)


def _chain_combo(lanes, held, rate, bounded):
    """Add -> RMSNorm -> ElementwiseMul, the distinguished edge Add -> RMSNorm."""
    p_cols, c_cols = lanes
    mult = 2 if rate == "different" else 1
    add = ElementwiseAdd(
        size=_EDGE_SIZE, num_aie_columns=p_cols, tile_size=_EDGE_SIZE // (p_cols * mult)
    )
    norm = RMSNorm(rows=c_cols, tile_size=_EDGE_SIZE // c_cols, num_aie_columns=c_cols)
    mul = ElementwiseMul(size=_EDGE_SIZE, num_aie_columns=1, tile_size=_EDGE_SIZE)
    if bounded:
        recording = _chain_bounded_recording(add, norm, mul)
    else:
        steps = sequences.steps(
            (add, "a", "b", "h"), (norm, "h", "n"), (mul, "n", "up", "out")
        )
        recording = Recording.of_steps("combo_chain", steps, ["a", "b", "up"], ["out"])
    edges = (Edge(0, "y", 1, "x"), Edge(1, "y", 2, "a"))
    edges, workers, phases = realize_helds(edges, {0: held, 1: _next(HELDS, held)})
    region = Region(
        (member(add), member(norm), member(mul)), edges, workers=workers, phases=phases
    )
    return recording, region, 0


def _chain_bounded_recording(
    add: ElementwiseAdd, norm: RMSNorm, mul: ElementwiseMul
) -> Recording:
    """Return ``add``, ``norm``, ``mul`` wired as ``_chain_combo`` does, the multiply's ``up`` bound per call to ``n``."""

    class _Chain(iron.Graph):
        def body(self, a, b, up, *, n: Scratchpad[np.int32]):
            h = ElementwiseAdd.step(
                a,
                b,
                size=add.size,
                num_aie_columns=add.num_aie_columns,
                tile_size=add.tile_size,
            )
            normed = RMSNorm.step(
                h.reshape(norm.rows, norm.tile_size),
                rows=norm.rows,
                tile_size=norm.tile_size,
                num_aie_columns=norm.num_aie_columns,
            )
            return ElementwiseMul.step(
                normed.reshape(mul.size),
                up[:n],
                size=mul.size,
                num_aie_columns=mul.num_aie_columns,
                tile_size=mul.tile_size,
            )

    recording = _Chain().record(a=(add.size,), b=(add.size,), up=(mul.size,))
    return dataclasses.replace(recording, name="combo_chain_bounded")


def _fan_out_combo(lanes, held, rate, bounded):
    """RMSNorm fanned into Q, K and V, then a tail add on Q's lane; the distinguished edge is the one into Q."""
    p_cols, c_cols = lanes
    mult = 2 if rate == "different" else 1
    norm = RMSNorm(rows=p_cols, tile_size=_EDGE_SIZE // p_cols, num_aie_columns=p_cols)
    q = GEMV(
        M=_EDGE_SIZE,
        K=_EDGE_SIZE,
        feed_b=True,
        num_aie_columns=c_cols,
        tile_size_output=_EDGE_SIZE // (c_cols * mult),
    )
    k = GEMV(M=_EDGE_SIZE // 4, K=_EDGE_SIZE, feed_b=True, num_aie_columns=1)
    v = GEMV(M=_EDGE_SIZE // 4, K=_EDGE_SIZE, feed_b=True, num_aie_columns=1)
    tail = ElementwiseAdd(size=_EDGE_SIZE, num_aie_columns=1, tile_size=_EDGE_SIZE)
    if bounded:
        recording = _fan_out_bounded_recording(norm, q, k, v, tail)
    else:
        steps = sequences.steps(
            (norm, "x", "n"),
            (q, "Aq", "n", "oq"),
            (k, "Ak", "n", "ok"),
            (v, "Av", "n", "ov"),
            (tail, "oq", "tail_in", "tailed"),
        )
        recording = Recording.of_steps(
            "combo_fan_out",
            steps,
            ["x", "Aq", "Ak", "Av", "tail_in"],
            ["tailed", "ok", "ov"],
        )
    edges = (
        Edge(0, "y", 1, "B"),
        Edge(0, "y", 2, "B"),
        Edge(0, "y", 3, "B"),
        Edge(1, "C", 4, "a"),
    )
    other = _next(HELDS, held)
    edges, workers, phases = realize_helds(
        edges, {0: held, 1: other, 2: other, 3: other}
    )
    region = Region(
        (member(norm), member(q), member(k), member(v), member(tail)),
        edges,
        workers=workers,
        phases=phases,
    )
    return recording, region, 0


def _fan_out_bounded_recording(
    norm: RMSNorm, q: GEMV, k: GEMV, v: GEMV, tail: ElementwiseAdd
) -> Recording:
    """Return ``norm``, ``q``, ``k``, ``v`` and ``tail`` wired as ``_fan_out_combo`` does, the tail's ``tail_in`` bound per call to ``n``."""

    class _FanOut(iron.Graph):
        def body(self, x, aq, ak, av, tail_in, *, n: Scratchpad[np.int32]):
            normed = RMSNorm.step(
                x,
                rows=norm.rows,
                tile_size=norm.tile_size,
                num_aie_columns=norm.num_aie_columns,
            ).reshape(q.K)
            oq = GEMV.step(
                aq,
                normed,
                M=q.M,
                K=q.K,
                feed_b=True,
                num_aie_columns=q.num_aie_columns,
                tile_size_output=q.tile_size_output,
            )
            ok = GEMV.step(
                ak, normed, M=k.M, K=k.K, feed_b=True, num_aie_columns=k.num_aie_columns
            )
            ov = GEMV.step(
                av, normed, M=v.M, K=v.K, feed_b=True, num_aie_columns=v.num_aie_columns
            )
            tailed = ElementwiseAdd.step(
                oq,
                tail_in[:n],
                size=tail.size,
                num_aie_columns=tail.num_aie_columns,
                tile_size=tail.tile_size,
            )
            return tailed, ok, ov

    recording = _FanOut().record(
        x=(norm.rows, norm.tile_size),
        aq=(q.M, q.K),
        ak=(k.M, k.K),
        av=(v.M, v.K),
        tail_in=(tail.size,),
    )
    return dataclasses.replace(recording, name="combo_fan_out_bounded")


def _fan_in_combo(lanes, held, rate, bounded):
    """Gate and up projections into one multiply, then a tail add; the distinguished edge is gate -> multiply."""
    p_cols, c_cols = lanes
    mult = 2 if rate == "different" else 1
    gate = GEMV(
        M=_EDGE_SIZE,
        K=_EDGE_SIZE,
        num_aie_columns=p_cols,
        num_channels=1,
        tile_size_output=_EDGE_SIZE // (p_cols * mult),
    )
    up = GEMV(M=_EDGE_SIZE, K=_EDGE_SIZE, num_aie_columns=1, num_channels=1)
    mul = ElementwiseMul(
        size=_EDGE_SIZE, num_aie_columns=c_cols, tile_size=_EDGE_SIZE // c_cols
    )
    tail = ElementwiseAdd(size=_EDGE_SIZE, num_aie_columns=1, tile_size=_EDGE_SIZE)
    if bounded:
        recording = _fan_in_bounded_recording(gate, up, mul, tail)
    else:
        steps = sequences.steps(
            (gate, "Wg", "x", "g"),
            (up, "Wu", "x", "u"),
            (mul, "g", "u", "m"),
            (tail, "m", "tail_in", "out"),
        )
        recording = Recording.of_steps(
            "combo_fan_in", steps, ["Wg", "Wu", "x", "tail_in"], ["out"]
        )
    edges = (Edge(0, "C", 2, "a"), Edge(1, "C", 2, "b"), Edge(2, "y", 3, "a"))
    other = _next(HELDS, held)
    edges, workers, phases = realize_helds(edges, {0: held, 1: other, 2: other})
    region = Region(
        (member(gate), member(up), member(mul), member(tail)),
        edges,
        workers=workers,
        phases=phases,
    )
    return recording, region, 0


def _fan_in_bounded_recording(
    gate: GEMV, up: GEMV, mul: ElementwiseMul, tail: ElementwiseAdd
) -> Recording:
    """Return ``gate``, ``up``, ``mul`` and ``tail`` wired as ``_fan_in_combo`` does, the tail's ``tail_in`` bound per call to ``n``."""

    class _FanIn(iron.Graph):
        def body(self, wg, wu, x, tail_in, *, n: Scratchpad[np.int32]):
            g = GEMV.step(
                wg,
                x,
                M=gate.M,
                K=gate.K,
                num_aie_columns=gate.num_aie_columns,
                num_channels=gate.num_channels,
                tile_size_output=gate.tile_size_output,
            )
            u = GEMV.step(
                wu,
                x,
                M=up.M,
                K=up.K,
                num_aie_columns=up.num_aie_columns,
                num_channels=up.num_channels,
            )
            m = ElementwiseMul.step(
                g,
                u,
                size=mul.size,
                num_aie_columns=mul.num_aie_columns,
                tile_size=mul.tile_size,
            )
            return ElementwiseAdd.step(
                m,
                tail_in[:n],
                size=tail.size,
                num_aie_columns=tail.num_aie_columns,
                tile_size=tail.tile_size,
            )

    recording = _FanIn().record(
        wg=(gate.M, gate.K), wu=(up.M, up.K), x=(gate.K,), tail_in=(tail.size,)
    )
    return dataclasses.replace(recording, name="combo_fan_in_bounded")


def _skip_combo(lanes, held, rate, bounded):
    """Add -> RMSNorm -> GEMV -> Add -> tail add, the distinguished edge the residual skip into the second add."""
    p_cols, c_cols = lanes
    mult = 2 if rate == "different" else 1
    add = ElementwiseAdd(
        size=_EDGE_SIZE, num_aie_columns=p_cols, tile_size=_EDGE_SIZE // (p_cols * mult)
    )
    norm = RMSNorm(rows=1, tile_size=_EDGE_SIZE, num_aie_columns=1)
    proj = GEMV(M=_EDGE_SIZE, K=_EDGE_SIZE, feed_b=True, num_aie_columns=1)
    add2 = ElementwiseAdd(
        size=_EDGE_SIZE, num_aie_columns=c_cols, tile_size=_EDGE_SIZE // c_cols
    )
    tail = ElementwiseAdd(size=_EDGE_SIZE, num_aie_columns=1, tile_size=_EDGE_SIZE)
    if bounded:
        recording = _skip_bounded_recording(add, norm, proj, add2, tail)
    else:
        steps = sequences.steps(
            (add, "a", "b", "h"),
            (norm, "h", "n"),
            (proj, "W", "n", "g"),
            (add2, "g", "h", "s"),
            (tail, "s", "tail_in", "out"),
        )
        recording = Recording.of_steps(
            "combo_skip", steps, ["a", "b", "W", "tail_in"], ["out"]
        )
    # By producer, then consumer, as candidates orders a region's edges.
    edges = (
        Edge(0, "y", 1, "x"),
        Edge(0, "y", 3, "b"),
        Edge(1, "y", 2, "B"),
        Edge(2, "C", 3, "a"),
        Edge(3, "y", 4, "a"),
    )
    other = _next(HELDS, held)
    edges, workers, phases = realize_helds(
        edges, {0: other, 1: held, 2: other, 3: other, 4: other}
    )
    region = Region(
        (member(add), member(norm), member(proj), member(add2), member(tail)),
        edges,
        workers=workers,
        phases=phases,
    )
    return recording, region, 1


def _skip_bounded_recording(
    add: ElementwiseAdd,
    norm: RMSNorm,
    proj: GEMV,
    add2: ElementwiseAdd,
    tail: ElementwiseAdd,
) -> Recording:
    """Return ``add``, ``norm``, ``proj``, ``add2`` and ``tail`` wired as ``_skip_combo`` does, the tail's ``tail_in`` bound per call to ``n``."""

    class _Skip(iron.Graph):
        def body(self, a, b, w, tail_in, *, n: Scratchpad[np.int32]):
            h = ElementwiseAdd.step(
                a,
                b,
                size=add.size,
                num_aie_columns=add.num_aie_columns,
                tile_size=add.tile_size,
            )
            normed = RMSNorm.step(
                h.reshape(norm.rows, norm.tile_size),
                rows=norm.rows,
                tile_size=norm.tile_size,
                num_aie_columns=norm.num_aie_columns,
            )
            g = GEMV.step(
                w,
                normed.reshape(proj.K),
                M=proj.M,
                K=proj.K,
                feed_b=True,
                num_aie_columns=proj.num_aie_columns,
            )
            s = ElementwiseAdd.step(
                g,
                h,
                size=add2.size,
                num_aie_columns=add2.num_aie_columns,
                tile_size=add2.tile_size,
            )
            return ElementwiseAdd.step(
                s,
                tail_in[:n],
                size=tail.size,
                num_aie_columns=tail.num_aie_columns,
                tile_size=tail.tile_size,
            )

    recording = _Skip().record(
        a=(add.size,), b=(add.size,), w=(proj.M, proj.K), tail_in=(tail.size,)
    )
    return dataclasses.replace(recording, name="combo_skip_bounded")


def _diamond_combo(lanes, held, rate, bounded):
    """RMSNorm fans into Q and K, rejoining into an Add, then a tail add; the distinguished edge is Q -> the merge."""
    p_cols, c_cols = lanes
    mult = 2 if rate == "different" else 1
    norm = RMSNorm(rows=1, tile_size=_EDGE_SIZE, num_aie_columns=1)
    q = GEMV(
        M=_EDGE_SIZE,
        K=_EDGE_SIZE,
        feed_b=True,
        num_aie_columns=p_cols,
        tile_size_output=_EDGE_SIZE // (p_cols * mult),
    )
    k = GEMV(M=_EDGE_SIZE, K=_EDGE_SIZE, feed_b=True, num_aie_columns=1)
    merge = ElementwiseAdd(
        size=_EDGE_SIZE, num_aie_columns=c_cols, tile_size=_EDGE_SIZE // c_cols
    )
    tail = ElementwiseAdd(size=_EDGE_SIZE, num_aie_columns=1, tile_size=_EDGE_SIZE)
    if bounded:
        recording = _diamond_bounded_recording(norm, q, k, merge, tail)
    else:
        steps = sequences.steps(
            (norm, "x", "n"),
            (q, "Aq", "n", "oq"),
            (k, "Ak", "n", "ok"),
            (merge, "oq", "ok", "m"),
            (tail, "m", "tail_in", "out"),
        )
        recording = Recording.of_steps(
            "combo_diamond", steps, ["x", "Aq", "Ak", "tail_in"], ["out"]
        )
    edges = (
        Edge(0, "y", 1, "B"),
        Edge(0, "y", 2, "B"),
        Edge(1, "C", 3, "a"),
        Edge(2, "C", 3, "b"),
        Edge(3, "y", 4, "a"),
    )
    other = _next(HELDS, held)
    edges, workers, phases = realize_helds(
        edges, {0: other, 1: other, 2: held, 3: other, 4: other}
    )
    region = Region(
        (member(norm), member(q), member(k), member(merge), member(tail)),
        edges,
        workers=workers,
        phases=phases,
    )
    return recording, region, 2


def _diamond_bounded_recording(
    norm: RMSNorm, q: GEMV, k: GEMV, merge: ElementwiseAdd, tail: ElementwiseAdd
) -> Recording:
    """Return ``norm``, ``q``, ``k``, ``merge`` and ``tail`` wired as ``_diamond_combo`` does, the tail's ``tail_in`` bound per call to ``n``."""

    class _Diamond(iron.Graph):
        def body(self, x, aq, ak, tail_in, *, n: Scratchpad[np.int32]):
            normed = RMSNorm.step(
                x,
                rows=norm.rows,
                tile_size=norm.tile_size,
                num_aie_columns=norm.num_aie_columns,
            ).reshape(q.K)
            oq = GEMV.step(
                aq,
                normed,
                M=q.M,
                K=q.K,
                feed_b=True,
                num_aie_columns=q.num_aie_columns,
                tile_size_output=q.tile_size_output,
            )
            ok = GEMV.step(
                ak, normed, M=k.M, K=k.K, feed_b=True, num_aie_columns=k.num_aie_columns
            )
            m = ElementwiseAdd.step(
                oq,
                ok,
                size=merge.size,
                num_aie_columns=merge.num_aie_columns,
                tile_size=merge.tile_size,
            )
            return ElementwiseAdd.step(
                m,
                tail_in[:n],
                size=tail.size,
                num_aie_columns=tail.num_aie_columns,
                tile_size=tail.tile_size,
            )

    recording = _Diamond().record(
        x=(norm.rows, norm.tile_size),
        aq=(q.M, q.K),
        ak=(k.M, k.K),
        tail_in=(tail.size,),
    )
    return dataclasses.replace(recording, name="combo_diamond_bounded")


def _through_memory_combo(lanes, held, rate, bounded):
    """Return a producer streaming into a cache write, the write ordered before a read, the read feeding a consumer.

    The distinguished edge is the producer -> write edge; the write -> read
    dependence (through the shared cache buffer, no edge) is left for the
    dataflow analysis to derive from the recording. Producer and consumer
    compute (SiLU), so an L1 hold has a core to hold on; the cache write and
    read are Copies, which an L1 hold dissolves into their neighbour's DMA.
    ``lanes`` is realized as a column-count pair; ``rate`` as the producer's
    tile, half as wide so it fires twice.
    """
    p_cols, c_cols = lanes
    mult = 2 if rate == "different" else 1
    producer = SiLU(
        size=_EDGE_SIZE,
        num_aie_columns=p_cols,
        tile_size=_EDGE_SIZE // (p_cols * mult),
    )
    write = Copy(input_buffer_size=_EDGE_SIZE)
    read = Copy(input_buffer_size=_EDGE_SIZE)
    consumer = SiLU(
        size=_EDGE_SIZE, num_aie_columns=c_cols, tile_size=_EDGE_SIZE // c_cols
    )
    if bounded:
        recording = _through_memory_bounded_recording(producer, write, read, consumer)
    else:
        steps = sequences.steps(
            (producer, "src", "pre"),
            (write, "pre", "cache"),
            (read, "cache", "post"),
            (consumer, "post", "out"),
        )
        recording = Recording.of_steps("combo_through_memory", steps, ["src"], ["out"])
    edges = (Edge(0, "y", 1, "x"), Edge(2, "y", 3, "x"))
    edges, workers, phases = realize_helds(edges, {0: held, 1: _next(HELDS, held)})
    region = Region(
        tuple(member(s.op) for s in recording.steps),
        edges,
        workers=workers,
        phases=phases,
    )
    return recording, region, 0


def _through_memory_bounded_recording(
    producer: SiLU, write: Copy, read: Copy, consumer: SiLU
) -> Recording:
    """Return ``producer``, ``write``, ``read`` and ``consumer`` wired as ``_through_memory_combo`` does, the producer's input bound per call.

    Bound to ``n`` rows of the producer's tile, which carry through the
    copies to the consumer, reading each row in whole tiles its columns
    divide its size by: every edge moves whole tiles each call.
    """
    row = producer.tile_size
    tile = math.gcd(row, consumer.size // consumer.num_aie_columns)

    class _ThroughMemory(iron.Graph):
        def body(self, src, *, n: Scratchpad[np.int32]):
            pre = SiLU.step(
                src.reshape(producer.size // row, row)[:n],
                size=producer.size,
                num_aie_columns=producer.num_aie_columns,
                tile_size=row,
            )
            cache = Copy.step(pre, input_buffer_size=write.input_buffer_size)
            post = Copy.step(cache, input_buffer_size=read.input_buffer_size)
            return SiLU.step(
                post,
                size=consumer.size,
                num_aie_columns=consumer.num_aie_columns,
                tile_size=tile,
            )

    recording = _ThroughMemory().record(src=(producer.size,))
    return dataclasses.replace(recording, name="combo_through_memory_bounded")


def copies_through_memory(lanes: tuple[int, int]) -> tuple[Recording, Region]:
    """Return four Copies moving a buffer through a cache, a write ordered before a read, at ``lanes`` channels at either end.

    The through-memory toy as data movers alone, its two edges through
    memtiles: no step computes, so no hold in L1 has a core to hold on.
    """
    p_cols, c_cols = lanes
    producer = Copy(input_buffer_size=_EDGE_SIZE, dtype=np.int32, num_channels=p_cols)
    write = Copy(input_buffer_size=_EDGE_SIZE, dtype=np.int32)
    read = Copy(input_buffer_size=_EDGE_SIZE, dtype=np.int32)
    consumer = Copy(input_buffer_size=_EDGE_SIZE, dtype=np.int32, num_channels=c_cols)
    steps = sequences.steps(
        (producer, "src", "pre"),
        (write, "pre", "cache"),
        (read, "cache", "post"),
        (consumer, "post", "out"),
    )
    recording = Recording.of_steps("copies_through_memory", steps, ["src"], ["out"])
    edges, workers, phases = realize_helds(
        (Edge(0, "y", 1, "x"), Edge(2, "y", 3, "x")), {0: "memtile", 1: "memtile"}
    )
    region = Region(
        tuple(member(s.op) for s in recording.steps),
        edges,
        workers=workers,
        phases=phases,
    )
    return recording, region


def _feedback_combo(lanes, held, rate, bounded):
    """Return a carried accumulator (``acc = acc + x``) into a multiply; the distinguished edge is the accumulator's own self-loop."""
    p_cols, c_cols = lanes
    mult = 2 if rate == "different" else 1
    add = ElementwiseAdd(
        size=_EDGE_SIZE, num_aie_columns=p_cols, tile_size=_EDGE_SIZE // (p_cols * mult)
    )
    mul = ElementwiseMul(
        size=_EDGE_SIZE, num_aie_columns=c_cols, tile_size=_EDGE_SIZE // c_cols
    )
    if bounded:
        recording = _feedback_bounded_recording(add, mul)
    else:
        steps = sequences.steps((add, "acc", "x", "acc"), (mul, "acc", "up", "out"))
        recording = Recording.of_steps(
            "combo_feedback", steps, ["x", "up"], ["out"], feedback=["acc"]
        )
    edges = (Edge(0, "y", 0, "a"), Edge(0, "y", 1, "a"))
    edges, workers, phases = realize_helds(edges, {0: held, 1: _next(HELDS, held)})
    region = Region((member(add), member(mul)), edges, workers=workers, phases=phases)
    return recording, region, 0


def _feedback_bounded_recording(add: ElementwiseAdd, mul: ElementwiseMul) -> Recording:
    """Return ``add``'s self-loop into ``mul`` wired as ``_feedback_combo`` does, the multiply's ``up`` bound per call to ``n``.

    The accumulator is state the graph holds, so the add writes back into the
    buffer it reads, as the unbounded toy's recorded ``acc`` does.
    """
    acc = iron.state((add.size,), name="acc")

    class _Feedback(iron.Graph):
        def body(self, x, up, *, n: Scratchpad[np.int32]):
            ElementwiseAdd.step(
                acc,
                x,
                acc,
                size=add.size,
                num_aie_columns=add.num_aie_columns,
                tile_size=add.tile_size,
            )
            return ElementwiseMul.step(
                acc,
                up[:n],
                size=mul.size,
                num_aie_columns=mul.num_aie_columns,
                tile_size=mul.tile_size,
            )

    return dataclasses.replace(
        _Feedback().record(x=(add.size,), up=(mul.size,)),
        name="combo_feedback_bounded",
    )


_ROLE_BUILDERS = {
    "chain": _chain_combo,
    "fan_out": _fan_out_combo,
    "fan_in": _fan_in_combo,
    "skip": _skip_combo,
    "diamond": _diamond_combo,
    "through_memory": _through_memory_combo,
    "feedback": _feedback_combo,
}


def combination_toy(
    dev: Device,
    shape: HandOff,
    role: str,
    held: str,
    depth: str,
    rate: str,
    size: str,
) -> tuple[str, Recording, Region, int]:
    """Return ``(name, Recording, Region, distinguished_edge_index)`` for one cell of the all-pairs cover, on ``dev``.

    ``role`` picks the topology; the distinguished edge's two members take
    real lane counts on ``dev``'s array (``lane_counts``, and, for ``rate``,
    a tile-size split) realizing ``shape`` and ``rate``; every edge's held place (``held`` on the
    distinguished one, the next of ``HELDS`` on the rest) is realized
    structurally (``realize_helds``). ``depth`` is named only: its real
    value is resolved from ``iron.common.graph.sdf.analyze`` inside a test,
    never here, so the returned region's distinguished edge carries
    ``depth=None`` (the analysis's own minimum) until a test calls
    ``with_resolved_depth``.
    """
    recording, region, index = _ROLE_BUILDERS[role](
        lane_counts(shape, dev.cols), held, rate, size == "smaller"
    )
    name = f"{role}_{shape.value}_{held}_{depth}_{rate}_{size}"
    return name, recording, region, index


def all_combinations() -> list[tuple[HandOff, str, str, str, str, str]]:
    """Return an all-pairs cover of the edge axes (shape, role, held, depth, rate, size), plus the skip x split x held-in-L1 triple.

    Every pair of values from two different axes appears in at least one
    combo (a greedy pairwise cover); known-dangerous triples are added
    explicitly.
    """
    axes = [SHAPES, ROLES, HELDS, DEPTHS, RATES, SIZES]
    seen_pairs: set[tuple[int, int, Any, Any]] = set()
    chosen: list[tuple] = []
    pool = list(itertools.product(*axes))
    while True:
        best, best_new = None, -1
        for combo in pool:
            new = sum(
                1
                for i in range(len(axes))
                for j in range(i + 1, len(axes))
                if (i, j, combo[i], combo[j]) not in seen_pairs
            )
            if new > best_new:
                best, best_new = combo, new
        if best_new <= 0:
            break
        chosen.append(best)
        for i in range(len(axes)):
            for j in range(i + 1, len(axes)):
                seen_pairs.add((i, j, best[i], best[j]))
    triple = (HandOff.SPLIT, "skip", "l1", "min", "same", "recorded")
    if triple not in chosen:
        chosen.append(triple)
    return chosen
