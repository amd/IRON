# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Toy graphs and recordings for the schedule, configuration, width, transport and across-call tuning tests."""

from __future__ import annotations

import ml_dtypes
from aie.helpers.taplib import TensorAccessPattern

import iron
from iron import Precision
from iron.common.graph.record import Recording
from iron.operators.copy import Copy
from iron.operators.elementwise_add import ElementwiseAdd
from iron.operators.elementwise_mul import ElementwiseMul
from iron.operators.gemm import GEMM
from iron.operators.gemv import GEMV
from iron.operators.relu import ReLU
from iron.operators.rms_norm import RMSNorm
from iron.operators.silu import SiLU
from iron.tests.support import sequences


def skip() -> tuple[ElementwiseAdd, RMSNorm, GEMV, ElementwiseAdd]:
    """Return a residual add held past RMSNorm and a GEMV, joined by a second add."""
    add = ElementwiseAdd(size=2048, num_aie_columns=2, tile_size=256)
    norm = RMSNorm(rows=1, tile_size=2048)
    proj = GEMV(M=2048, K=2048, feed_b=True, num_aie_columns=2)
    add2 = ElementwiseAdd(size=2048, num_aie_columns=2, tile_size=256)
    return add, norm, proj, add2


def skip_recording(name, add, norm, proj, add2) -> Recording:
    steps = sequences.steps(
        (add, "a", "b", "h"),
        (norm, "h", "n"),
        (proj, "W", "n", "g"),
        (add2, "g", "h", "out"),
    )
    return Recording.of_steps(name, steps, ["a", "b", "W"], ["out"])


def two_gemv_window(columns=4, channels=2) -> tuple[RMSNorm, GEMV, GEMV]:
    """Return decode's ``RMSNorm -> gate, up`` pair (HEADROOM.md's E2): a norm feeding two equal GEMVs streaming their weights at once."""
    norm = RMSNorm(rows=1, tile_size=2048)
    gate = GEMV(
        M=8192, K=2048, feed_b=True, num_aie_columns=columns, num_channels=channels
    )
    up = GEMV(
        M=8192, K=2048, feed_b=True, num_aie_columns=columns, num_channels=channels
    )
    return norm, gate, up


def two_gemv_window_recording(name, norm, gate, up) -> Recording:
    steps = sequences.steps(
        (norm, "x", "n"), (gate, "Wg", "n", "g"), (up, "Wu", "n", "u")
    )
    return Recording.of_steps(name, steps, ["x", "Wg", "Wu"], ["g", "u"])


def gemv_into_gemv(
    rows_a_tile=8, first_columns=None, columns=8, rows=1024
) -> tuple[GEMV, GEMV]:
    """Return a 1024x1024 GEMV and a ``rows``x1024 one, the second fed the first's output as its vector (``feed_b``): a phase boundary.

    The second reads its weight ``rows_a_tile`` rows an object on
    ``columns`` lanes, each lane's call ``rows`` / ``columns`` rows; the
    first runs ``first_columns`` wide, else as wide as the second.
    """
    first = GEMV(
        M=1024, K=1024, num_aie_columns=first_columns or columns, num_channels=1
    )
    second = GEMV(
        M=rows,
        K=1024,
        num_aie_columns=columns,
        num_channels=1,
        feed_b=True,
        tile_size_input=rows_a_tile,
        tile_size_output=rows // columns,
    )
    return first, second


def gemv_into_gemv_recording(name, first, second) -> Recording:
    steps = sequences.steps((first, "W1", "x", "y"), (second, "W2", "y", "out"))
    return Recording.of_steps(name, steps, ["W1", "x", "W2"], ["out"])


class StridedGEMVs(iron.Graph):
    """A GEMV on one column fed into a second GEMV's vector (a phase boundary), the second reading its weight through a view of short runs.

    The second's 1024x1024 weight is ``run`` elements of every ``2 * run``
    of a 1024x2048 one (``Handle.at``): from DDR, its lanes walk runs of
    ``run`` elements. Fetched in the phase before, a memtile pool takes them
    gathered, and the second's cores read it as one walk.

    Args:
        run: The elements of each run of the second's weight.
        columns: The second's columns, the array's width on the device tuned.
    """

    def __init__(self, run: int = 16, columns: int = 8) -> None:
        self.run = run
        self.columns = columns

    def body(self, w1, x, w2):
        y = GEMV.step(w1, x, num_aie_columns=1, num_channels=1)
        runs = TensorAccessPattern(
            (1024, 2048), 0, [1024, 1024 // self.run, self.run], [2048, 2 * self.run, 1]
        )
        return GEMV.step(
            w2.at(runs, (1024, 1024)),
            y,
            num_aie_columns=self.columns,
            num_channels=1,
            feed_b=True,
            tile_size_input=8,
            tile_size_output=1024 // self.columns,
        )

    def recording(self) -> Recording:
        """Return the graph's one call, recorded."""
        bf16 = ml_dtypes.bfloat16
        return self.record(
            w1=((1024, 1024), bf16), x=((1024,), bf16), w2=((1024, 2048), bf16)
        )


class Alternating(iron.Graph):
    """ReLU and Tanh in turn, eight steps at ``columns`` columns: every step a switch apart (ported from ``test_tune_packings.py``).

    Args:
        columns: Each step's columns, the array's width on the device tuned.
    """

    def __init__(self, columns: int) -> None:
        self.columns = columns

    def body(self, x):
        from iron.operators.relu import ReLU
        from iron.operators.tanh import Tanh

        for _ in range(4):
            x = Tanh.step(
                ReLU.step(x, num_aie_columns=self.columns),
                num_aie_columns=self.columns,
            )
        return x


class Wide(iron.Graph):
    """ReLU, Tanh and Sigmoid at ``columns`` columns and two channels, twice: six cores a column, so packed only narrowed.

    Ported from ``test_tune_packings.py``.

    Args:
        columns: Each step's columns, the array's width on the device tuned.
    """

    def __init__(self, columns: int) -> None:
        self.columns = columns

    def body(self, x):
        from iron.operators.relu import ReLU
        from iron.operators.sigmoid import Sigmoid
        from iron.operators.tanh import Tanh

        for _ in range(2):
            for op in (ReLU, Tanh, Sigmoid):
                x = op.step(x, num_aie_columns=self.columns, num_channels=2)
        return x


class Lines(iron.Graph):
    """A ReLU over ``tile``-element lines on one core: a call's rows are whole lines, or the ReLU refuses them.

    Args:
        tile: The ReLU's tile, one line.
    """

    def __init__(self, tile: int) -> None:
        self.tile = tile

    def body(self, x):
        return ReLU.step(x, tile_size=self.tile, num_aie_columns=1, num_channels=1)


class PreNormMLP(iron.Graph):
    """A transformer's pre-norm MLP: ``x + down(silu(up(rms_norm(x))))``.

    Its two projections share one GEMM array (the same tiles and columns at
    other shapes), so four arrays serve its five steps, each a switch apart
    run alone; a region over all five holds the GEMM's cores once a
    projection.

    Args:
        hidden: The model's width, ``x``'s last axis and ``down``'s output.
        ffn: The MLP's width, ``up``'s output.
        columns: The GEMMs' columns, and the elementwise steps'.
        tile: The GEMMs' ``tile_m``, ``tile_k`` and ``tile_n``.
    """

    def __init__(self, hidden: int, ffn: int, columns: int, tile: int = 64) -> None:
        self.hidden = hidden
        self.ffn = ffn
        self.columns = columns
        self.tile = tile

    def body(self, x, up, down):
        tiles = dict(
            tile_m=self.tile,
            tile_k=self.tile,
            tile_n=self.tile,
            num_aie_columns=self.columns,
            precision=Precision.MEDIUM,
        )
        h = RMSNorm.step(x, num_aie_columns=self.columns)
        h = SiLU.step(GEMM.step(h, up, **tiles), num_aie_columns=self.columns)
        h = GEMM.step(h, down, **tiles)
        return ElementwiseAdd.step(h, x, num_aie_columns=self.columns)


def decode_step(add_cols=2) -> tuple[GEMV, ElementwiseAdd]:
    """Return one decode step a call-schedule toy repeats: a projection and its residual add."""
    gemv = GEMV(M=2048, K=2048, tile_size_input=4, tile_size_output=256)
    add = ElementwiseAdd(size=2048, num_aie_columns=add_cols, tile_size=256)
    return gemv, add


def decode_step_recording(name, gemv, add) -> Recording:
    steps = sequences.steps((gemv, "A", "x", "mid"), (add, "r", "mid", "out"))
    return Recording.of_steps(name, steps, ["A", "x", "r"], ["out"])


def projection_step(size=1024) -> GEMV:
    """Return one call a call-schedule toy repeats: a projection alone, which no region joins and no merge takes.

    Its call is short enough that a dispatch is much of it.
    """
    return GEMV(M=size, K=size, tile_size_input=4, tile_size_output=32)


def projection_step_recording(name, gemv) -> Recording:
    return Recording.of_steps(
        name, sequences.steps((gemv, "A", "x", "y")), ["A", "x"], ["y"]
    )


def residual_step(cols=2) -> tuple[ElementwiseAdd, ElementwiseMul]:
    """Return a step merged calls stack: elementwise throughout, so ``k`` calls are one call at ``k`` times the size."""
    add = ElementwiseAdd(size=2048, num_aie_columns=cols, tile_size=256)
    mul = ElementwiseMul(size=2048, num_aie_columns=cols, tile_size=256)
    return add, mul


def residual_step_recording(name, add, mul) -> Recording:
    steps = sequences.steps((add, "x", "r", "h"), (mul, "h", "g", "out"))
    return Recording.of_steps(name, steps, ["x", "r", "g"], ["out"])


def kv_write_read(width=64) -> tuple[Copy, Copy]:
    """Return a KV-cache-like write then read through one shared buffer, a row's worth of words each."""
    write = Copy(input_buffer_size=width, output_buffer_size=width)
    read = Copy(input_buffer_size=width, output_buffer_size=width)
    return write, read


def kv_write_read_recording(name, write, read) -> Recording:
    steps = sequences.steps((write, "k", "cache"), (read, "cache", "out"))
    return Recording.of_steps(name, steps, ["k", "cache"], ["out"])
