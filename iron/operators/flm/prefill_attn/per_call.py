# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Prefill attention whose token range is per-call words, so a full ELF carries it.

design.py's sequence loops over the rounds and sizes each round's k and v
to the keys it reaches, which takes dispatch-time values. Here every round
of a call streams the same keys, those of its first to last query (or
inside the window), so one task per head and stream serves the call: its
offset, length and repeat count are per-call words. Each core drops the
key blocks its round does not reach.
"""

from dataclasses import dataclass
from typing import Any, Callable

import numpy as np
from aie.dialects import arith
from aie.dialects._aie_enum_gen import AIETileType
from aie.dialects.aie import DMAChannelDir
from aie.extras import types as T
from aie.helpers.taplib import TensorAccessPattern
from aie.iron import (
    Buffer,
    DmaChannel,
    In,
    Lock,
    ObjectFifo,
    Out,
    TileDma,
    Worker,
    ceildiv,
)
from aie.iron.controlflow import range_
from aie.iron.dataflow import Flow
from aie.iron.device import Tile
from aie.utils.compile.jit.params import param, per_call
from ml_dtypes import bfloat16

from iron.common import Built, Rtp
from iron.operators.flm.dataflow import ping_pong
from iron.operators.flm.prefill_attn.design import (
    LK_MT,
    ROUND,
    Geometry,
    Variant,
    _no_unroll,
    _stage_kv_causal,
    _stage_kv_sliding,
    bf16,
)
from iron.operators.flm.prefill_attn.op import (
    PrefillAttention,
    PrefillSlidingAttention,
    _PrefillAttentionBase,
)


class _TileDmas(list):
    """The TileDmas design.py's k/v stagers add, as they add them to a Runtime."""

    def add_tile_dma(self, dma):
        self.append(dma)


def _int(op, name):
    """Return per-call value ``name`` of ``op`` as an int.

    A TypeError where it is symbolic (a form a graph evaluates later).
    """
    x = getattr(op, name)
    if not isinstance(x, (int, np.integer)):
        raise TypeError(f"{name} is symbolic here")
    return int(x)


def _token_range(op):
    """Return ``op``'s call's (L_begin, L_end, max_l), refusing one it cannot serve."""
    L_begin, L_end, max_l = (_int(op, n) for n in ("L_begin", "L_end", "max_l"))
    name = type(op).__name__
    checks = (
        (L_begin >= 0, "L_begin must be >= 0"),
        (L_begin % ROUND == 0, f"L_begin must be a multiple of {ROUND}"),
        (L_end % ROUND == 0, f"L_end must be a multiple of {ROUND}"),
        (L_end > L_begin, "L_end must exceed L_begin"),
        (L_end - L_begin <= op.max_q_rows, "L_end - L_begin exceeds max_q_rows"),
        (max_l <= op.max_context, "max_l exceeds max_context"),
        (L_end <= max_l, "L_end exceeds max_l"),
    )
    for ok, why in checks:
        if not ok:
            raise ValueError(f"{name}: {why} (L=[{L_begin},{L_end}) max_l={max_l})")
    return L_begin, L_end, max_l


def _kv_lo(op):
    """Return the first key any query of the call reads."""
    L_begin = _token_range(op)[0]
    return max(0, L_begin - op.window) if op.window is not None else 0


@dataclass(frozen=True, kw_only=True)
class _Built(Built):
    """``Built``, plus the shapes the runtime sequence reads."""

    g: Geometry
    v: Variant


def _build(op) -> _Built:
    """Place the cores and the q, o and k/v streams of ``op``'s variant.

    README.md has the layout of O, Q and KV. Each core reads its call's
    token range, block count and window from its RTP.
    """
    dev = op.dev
    v = op.variant
    kernel = op.kernel()
    g = Geometry.of(kernel)
    group_cols = dev.cols // v.num_cu
    passes = op.num_heads // v.num_cu
    # Query rows in a core's q object: the rows of both columns of a pair.
    lq_ct = 2 * g.lq
    # Query rows per memtile fifo half.
    lq_mt = 4 * g.lq
    # k (or v) chunks per key block.
    chunks = LK_MT // g.lk

    s_ty, q_ty, in_ty, m_ty, L_ty = kernel.attn_qk_chunk.arg_types()[:5]
    mv_ty, _, cv_ty, _, y_ty = kernel.attn_round_begin.arg_types()
    o_ty, l_bf16_ty, _, _ = kernel.attn_epilogue.arg_types()
    q_half_ty = np.ndarray[(lq_mt, g.dh), bf16]
    o_col_ty = np.ndarray[(lq_mt, g.dh), bf16]

    # The memtiles move q and o in 8x8 blocks.
    q_walk = TensorAccessPattern.full((lq_ct, g.dh)).tile((8, 8))
    o_walk = TensorAccessPattern.full((g.lq, g.dh)).tile((8, 8))

    # One logical shim, memtile and core per physical one, unplaced: IT[j]
    # and MT[j] say which streams share a tile, core (j, i) is the logical
    # column and row the kernel and the q and o fifos index, and the placer
    # picks where each lands. The causal k/v memtile reads the buffers of
    # the memtile to its left, which needs the two adjacent, so that pair
    # alone is placed.
    IT = [Tile(tile_type=dev.get_tile_type(j, 0)) for j in range(dev.cols)]
    MT = [Tile(tile_type=AIETileType.MemTile) for _ in range(dev.cols)]
    if not v.windowed:
        for j in (v.kv_memtile - 1, v.kv_memtile):
            MT[j] = Tile(j, 1, tile_type=AIETileType.MemTile)
    CT = {
        (j, i): Tile(tile_type=AIETileType.CoreTile)
        for j in range(dev.cols)
        for i in range(len(dev.core_rows))
    }

    # o: one fifo per memtile m. Memtile m joins the output of four cores:
    # rows 0 and 1 for an even m, rows 2 and 3 for an odd m, in columns
    # 2*(m//2) and 2*(m//2)+1.
    o_shim, o_prod = [], {}
    for m in range(dev.cols):
        of_o = ObjectFifo(o_col_ty, depth=2)
        o_shim.append(of_o.cons(tile=IT[m]))
        sub = of_o.prod().join(
            [g.lq * g.dh * i for i in range(4)],
            obj_types=[o_ty] * 4,
            names=[f"o{m}_{i}" for i in range(4)],
            from_stream=[o_walk] * 4,
            tile=MT[m],
        )
        base_row = 0 if m % 2 == 0 else 2
        for c in range(4):
            o_prod[(base_row + c // 2, 2 * (m // 2) + (c & 0x1))] = sub[c]

    # q: the mirror of o. The memtile of each column pair takes two halves on
    # two channels. Each half splits into two slices, one per row. The memtile
    # broadcasts each slice to both columns of the pair. Half 0 feeds rows 0
    # and 1.
    q_shim, q_cons = [], {}
    for p in range(dev.cols // 2):
        mt_idx = v.q_memtile(p)
        for half, rows in ((0, (0, 1)), (1, (2, 3))):
            of_q = ObjectFifo(q_half_ty, depth=2)
            q_shim.append(of_q.prod(tile=IT[mt_idx]))
            slices = of_q.cons().split(
                [lq_ct * g.dh * t for t in range(2)],
                obj_types=[q_ty] * 2,
                names=[f"q{mt_idx}_{half}_{t}" for t in range(2)],
                to_stream=[q_walk] * 2,
                depths=[1, 1],
                tile=MT[mt_idx],
            )
            for t, row in enumerate(rows):
                for col in (2 * p, 2 * p + 1):
                    q_cons[(row, col)] = slices[t]

    # k and v: two shim flows into the k/v memtile, and one broadcast from it
    # to every core. The compiler assigns their channels.
    dmas = _TileDmas()
    kv_mt = MT[v.kv_memtile]
    kv_flows = (Flow(IT[v.kv_memtile], kv_mt), Flow(IT[v.kv_memtile], kv_mt))
    kv_out = Flow(kv_mt, list(CT.values()))
    stage_kv = _stage_kv_sliding if v.windowed else _stage_kv_causal
    stage_kv(dmas, MT, v, g, *kv_flows, kv_out)

    # A core reads per_call(derive=...) values only: L_begin and L_end are
    # extents, so first and last copy them.
    names = ["first", "last", "kv_blocks"] + (["window_size"] if v.windowed else [])
    words = [op.value(n) for n in names]
    rtps = [Rtp(words) for _ in CT]
    zero = 0

    def make_core_fn(row, col):
        def core_fn(
            q_h,
            o_h,
            in0,
            in1,
            in_prod,
            in_cons,
            s,
            m,
            y,
            l_bf16,
            prev_m,
            new_m,
            cbuf,
            lbuf,
            lb,
            le,
            ws,
            n_buf,
            nb,
            nb0,
            rtp,
            rounds_k,
            round_begin_k,
            blocks_k,
            block_begin_k,
            qk_k,
            block_mid_k,
            fv_k,
            block_end_k,
            finalize_k,
            epilogue_k,
        ):
            read = rtp.read()
            lb[0] = read[words[0]]
            le[0] = read[words[1]]
            total = read[words[2]]
            # A window of L_end covers every key from token 0.
            ws[0] = read[words[3]] if v.windowed else read[words[1]]
            win = (lb, ws) if v.windowed else (lb,)
            rounds_k(lb, le, n_buf)
            blocks_k(*win, zero, nb0)

            def drop(n):
                # A block the round does not reach: its k and v chunks, taken
                # and freed unread.
                for _ in range_(n):
                    for _ in range_(2 * chunks):
                        in_cons.acquire(1)
                        in_prod.release(1)

            for _ in range_(passes):
                for i in range_(n_buf[0]):
                    q = q_h.acquire(1)
                    round_begin_k(prev_m, new_m, cbuf, lbuf, y)
                    blocks_k(*win, i, nb)
                    # Every round streams the call's kv_blocks blocks. Round i
                    # reads nb of them, starting i + nb0 - nb blocks in (the
                    # blocks the window has passed); the rest are past it.
                    r = arith.index_cast(T.i32(), i)
                    drop(r + nb0[0] - nb[0])
                    for b in range_(nb[0]):
                        block_begin_k(m, prev_m)
                        # k and then v arrive a chunk at a time, alternating
                        # between in0 and in1; a block holds an even number of
                        # chunks, so each loop starts at in0.
                        for j in range_(0, chunks, 2):
                            _no_unroll(j)
                            for chunk, jj in ((in0, j), (in1, j + 1)):
                                in_cons.acquire(1)
                                qk_k(s, q, chunk, m, lb, ws, row, col, i, b, jj)
                                in_prod.release(1)
                        block_mid_k(s, m, new_m, prev_m, cbuf, lbuf, y)
                        for j in range_(0, chunks, 2):
                            _no_unroll(j)
                            for chunk, jj in ((in0, j), (in1, j + 1)):
                                in_cons.acquire(1)
                                fv_k(y, s, chunk, jj)
                                in_prod.release(1)
                        block_end_k(prev_m, new_m)
                    drop(total - r - nb0[0])
                    finalize_k(lbuf, l_bf16)
                    if v.release_q_before_epilogue:
                        q_h.release(1)
                    for c in range_(g.lq * g.dh // 64):
                        o = o_h.acquire(1)
                        epilogue_k(o, l_bf16, y, c)
                        o_h.release(1)
                    if not v.release_q_before_epilogue:
                        q_h.release(1)

        return core_fn

    workers = []
    for k, ((j, i), tile) in enumerate(CT.items()):
        name = f"{i}_{j}"

        def buf(ty, key):
            return Buffer(type=ty, name=f"{key}_{name}", tile=tile)

        in_0, in_1 = buf(in_ty, "in_0"), buf(in_ty, "in_1")
        in_prod = Lock(tile=tile, init=2, name=f"in_prod_{name}")
        in_cons = Lock(tile=tile, init=0, name=f"in_cons_{name}")
        workers.append(
            Worker(
                make_core_fn(i, j % group_cols),
                [
                    q_cons[(i, j)].cons(),
                    o_prod[(i, j)].prod(),
                    in_0,
                    in_1,
                    in_prod,
                    in_cons,
                    buf(s_ty, "s"),
                    buf(m_ty, "m"),
                    buf(y_ty, "y"),
                    buf(l_bf16_ty, "l_bf16"),
                    buf(mv_ty, "prev_m"),
                    buf(mv_ty, "new_m"),
                    buf(cv_ty, "c"),
                    buf(cv_ty, "l"),
                    buf(L_ty, "lb"),
                    buf(L_ty, "le"),
                    buf(L_ty, "ws"),
                    buf(L_ty, "n_rounds"),
                    buf(L_ty, "n_blocks"),
                    buf(L_ty, "n_blocks0"),
                    rtps[k],
                    kernel.attn_rounds,
                    kernel.attn_round_begin,
                    kernel.attn_blocks,
                    kernel.attn_block_begin,
                    kernel.attn_qk_chunk,
                    kernel.attn_block_mid,
                    kernel.attn_fv_chunk,
                    kernel.attn_block_end,
                    kernel.attn_finalize,
                    kernel.attn_epilogue,
                ],
                tile=tile,
                while_true=True,
            )
        )
        dmas.append(
            TileDma(
                tile,
                [
                    DmaChannel(
                        DMAChannelDir.S2MM,
                        kv_out.endpoint(tile),
                        ping_pong(in_0, in_1, in_prod, in_cons),
                    )
                ],
            )
        )

    op.o.bind(o_shim)
    op.q.bind(q_shim)
    op.kv.bind(list(kv_flows))
    return _Built([*workers, *kv_flows, kv_out, *dmas], rtps, g=g, v=v)


def _sequence(op, rt):
    """Stream each head's rounds: one task per stream and head, sized per call.

    Each q and o task walks every round of the call (its repeat count a
    per-call word); each k and v task sends the same keys to every round,
    [kv_lo, L_end), its offset and length per-call words.
    """
    built = rt.built
    g, v = built.g, built.v
    H, G, D = op.num_heads, op.num_kv_heads, g.dh
    group_cols = op.dev.cols // v.num_cu
    gqa = H // G
    lq_mt = 4 * g.lq
    rounds = op.max_q_rows // ROUND
    blocks = op.max_context // LK_MT
    repeat = op.value("rounds_repeat")

    def all_rounds(block, head_off):
        # Query block ``block`` of round 0 and its successors, one per round.
        return TensorAccessPattern(
            (op.max_q_rows, H, D),
            (block * lq_mt * H + head_off) * D,
            [rounds, 1, lq_mt, D],
            [ROUND * H * D, 0, H * D, 1],
        )

    def keys(kv_head):
        # The call's keys of one KV head, again for every round.
        return TensorAccessPattern(
            (2 * op.max_context * G * D,),
            kv_head * D,
            [rounds, blocks, LK_MT, D],
            [0, LK_MT * G * D, G * D, 1],
        )

    for head in range(H // v.num_cu):
        o_tasks, rest = [], []
        for cu in range(v.num_cu):
            head_off = head * v.num_cu + cu
            for col in range(group_cols):
                o_tasks.append(
                    op.o.drain(
                        all_rounds(col, head_off),
                        lane=cu * group_cols + col,
                        wait=True,
                        repeat_parameter=repeat,
                        managed=False,
                    )
                )
            pairs = range(cu * group_cols // 2, (cu + 1) * group_cols // 2)
            for qi, (p, h) in enumerate((p, h) for p in pairs for h in (0, 1)):
                rest.append(
                    op.q.fill(
                        all_rounds(qi, head_off),
                        lane=2 * p + h,
                        wait=True,
                        repeat_parameter=repeat,
                        managed=False,
                    )
                )
        kv_head = head // (gqa // v.num_cu)
        for lane, offset in enumerate(("k_offset", "v_offset")):
            rest.append(
                op.kv.fill(
                    keys(kv_head),
                    lane=lane,
                    offset_parameter=op.value(offset),
                    length_parameter=op.value("kv_blocks"),
                    length_unit=LK_MT * D,
                    wait=True,
                    repeat_parameter=repeat,
                    managed=False,
                )
            )
        # Every task is awaited: the next head reuses its descriptors.
        for t in o_tasks + rest:
            t.await_()
            t.free()


class _PerCallBase(_PrefillAttentionBase):
    """The token range and the cache's row count as per-call words.

    The operator's own runtime sequence (README.md, "In a graph").
    """

    max_context: int = param()
    num_heads: int = param(array=True)
    head_dim: int = param(default=lambda op: op.head_dims[0], array=True)
    # The most query rows of a call: q and o hold this many token rows.
    max_q_rows: int = param(default=lambda op: op.max_context)
    # The shim columns q and o stream through, the device's.
    cols: int = param(default=8, repr=False)
    # The lanes k and v stream on, one each.
    kv_streams: int = param(derive=lambda op: 2, repr=False)
    # q's and o's elements: max_q_rows token rows (qo_len is max_context's).
    q_len: int = param(
        derive=lambda op: op.max_q_rows * op.num_heads * op.head_dim, repr=False
    )
    kv_len: int = param(
        derive=lambda op: 2 * op.max_context * op.num_kv_heads * op.head_dim,
        repr=False,
    )
    # What a core takes of each at once: four cores' query rows of one head,
    # and one block of keys.
    qo_obj: int = param(derive=lambda op: 4 * op.lq * op.head_dim, repr=False)
    kv_obj: int = param(derive=lambda op: LK_MT * op.head_dim, repr=False)

    o = Out(q_len, dtype=bfloat16, obj_shape=(qo_obj,), per=cols)
    q = In(q_len, dtype=bfloat16, obj_shape=(qo_obj,), per=cols)
    kv = In(kv_len, dtype=bfloat16, obj_shape=(kv_obj,), per=kv_streams)

    L_begin = per_call(bounds=max_context)
    L_end = per_call(bounds=max_context)
    max_l = per_call(bounds=max_context)
    # What the cores read: the range, the blocks every round streams and the
    # window.
    first = per_call(derive=lambda op: _token_range(op)[0])
    last = per_call(derive=lambda op: _token_range(op)[1])
    kv_blocks = per_call(derive=lambda op: (_token_range(op)[1] - _kv_lo(op)) // LK_MT)
    window_size = per_call(derive=lambda op: op.window or op.max_context)
    # What the sequence patches: the rounds less one (each stream's repeat
    # count), and where K and V begin.
    rounds_repeat = per_call(
        derive=lambda op: ceildiv(_token_range(op)[1] - _token_range(op)[0], ROUND) - 1
    )
    k_offset = per_call(derive=lambda op: _kv_lo(op) * op.num_kv_heads * op.head_dim)
    v_offset = per_call(
        derive=lambda op: (_token_range(op)[2] + _kv_lo(op))
        * op.num_kv_heads
        * op.head_dim
    )

    @property
    def lq(self) -> int:
        """Return the query rows per core of the kernel build (its ``PrefillGeom``)."""
        return 8 if self.head_dim == 512 else 16

    def validate(self) -> None:
        super().validate()
        name = type(self).__name__
        if self.max_q_rows > self.max_context:
            raise ValueError(
                f"{name}: max_q_rows ({self.max_q_rows}) exceeds max_context ({self.max_context})"
            )
        if self.max_q_rows % ROUND:
            raise ValueError(
                f"{name}: max_q_rows ({self.max_q_rows}) must be a multiple of {ROUND}"
            )

    def resolve(self, dev):
        return super().resolve(dev).replace(cols=dev.cols)

    def exported_design(self) -> Callable[..., Any] | None:
        return None

    def build(self) -> _Built:
        return _build(self)

    def sequence(self, rt):
        _sequence(self, rt)


class PrefillAttentionPerCall(_PerCallBase, PrefillAttention):
    """``PrefillAttention`` with its token range in per-call words: it runs in a full ELF."""


class PrefillSlidingAttentionPerCall(_PerCallBase, PrefillSlidingAttention):
    """``PrefillSlidingAttention`` with its token range in per-call words: it runs in a full ELF."""
