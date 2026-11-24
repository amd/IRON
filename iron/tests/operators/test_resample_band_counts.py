# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Resample's cores loop by the counts ``vision.resize_counts`` works out, read off the program.

Host-only: each band's image chunks are decoded on the cores from the
words the host writes (``Resample.band_rows``), and the dataflow analysis
reads the loops' trips off the built program, at the call's sizes.
"""

import pytest
from aie.iron.kernels import vision
from aie.iron.trace import Scope

from iron.common.declare.composition import Region
from iron.common.graph.record import Recording
from iron.common.graph.sdf import Derivation
from iron.operators.resample.op import Resample
from iron.tests.support import sequences
from iron.tests.support.toys_edges import member


@pytest.mark.parametrize("device", ["npu1", "npu2"])
@pytest.mark.parametrize(
    "sizes",
    [
        dict(height=3024, width=4032, out_height=672, out_width=912),
        dict(height=480, width=640, out_height=480, out_width=1008),
        # 16 * 37 / 96 rows a band: no whole number.
        dict(height=37, width=53, out_height=96, out_width=144),
        dict(height=6000, width=500, out_height=672, out_width=432),
    ],
    ids=["3024_to_672", "480_to_480", "37_to_96", "6000_to_672"],
)
def test_each_band_reads_the_image_chunks_resize_counts_gives_it(
    sizes, device, request
):
    dev = request.getfixturevalue(device)
    op = Resample(**sizes).resolved(dev)
    recording = Recording.of_steps(
        "resample",
        sequences.steps((op, "image", "taps_w", "taps_h", "patches")),
        ["image", "taps_w", "taps_h"],
        ["patches"],
    )
    region = Region((member(op),))
    derivation = Derivation(region, recording, dev)
    counts = vision.resize_counts(
        op.height,
        op.width,
        op.out_height,
        op.out_width,
        words=op.words,
        chunk=op.chunk,
        cores=op.cores,
    )
    (_, recorded), *_ = derivation.recorded
    core = recorded.cores[0]
    _, bands, *_ = [s for s in core.body if isinstance(s, Scope)]
    needs, _ = [s for s in bands.body if isinstance(s, Scope)]
    read = derivation.read[id(needs)]
    assert (read if isinstance(read, tuple) else (read,) * counts.bands) == counts.needs
    assert derivation.analysis().consistent
