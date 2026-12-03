# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Section-10 example: tuning a toy graph's profile with ``iron.tune.cli.tune``.

``MiniMLP`` is SwiGLU's shape (Section 9) at a size small enough to tune in a
couple of minutes: two GEMVs, SiLU and a multiply. ``record`` and
``validate`` are the two callables a model's own tune (``python -m iron.tune``)
passes for a decoder: its calls under a profile, and its battery. ``main``
passes them to ``iron.tune.cli.tune`` directly, so it searches
``MiniMLP``'s settings and the compositions its steps admit, and writes a
profile and a report the same way.
"""

import argparse
import tempfile
from pathlib import Path

import numpy as np
from aie.utils.verify import Verdict, compare
from ml_dtypes import bfloat16

import iron
from iron.common.declare import Profile
from iron.operators import GEMV, SiLU
from iron.tune import cli as tune_cli
from iron.tune.autotune import Timed

HIDDEN, INTERMEDIATE = 64, 256


class MiniMLP(iron.Graph):
    """``silu(w_gate @ x) * (w_up @ x)``, SwiGLU's shape (Section 9) sized to tune quickly."""

    def __init__(self, w_gate, w_up):
        self.w_gate, self.w_up = iron.param(w_gate), iron.param(w_up)

    def body(self, x):
        gate = GEMV.step(self.w_gate, x)
        up = GEMV.step(self.w_up, x)
        return SiLU.step(gate) * up


def weights(seed: int = 0) -> tuple[np.ndarray, np.ndarray]:
    """Return ``MiniMLP``'s two weights, drawn at ``seed``."""
    rng = np.random.default_rng(seed)
    scale = 1 / np.sqrt(HIDDEN)
    shape = (INTERMEDIATE, HIDDEN)
    w_gate = (rng.standard_normal(shape) * scale).astype(bfloat16)
    w_up = (rng.standard_normal(shape) * scale).astype(bfloat16)
    return w_gate, w_up


def record(profile: Profile) -> list[Timed]:
    """Return ``MiniMLP``'s one call, recorded under ``profile``.

    The same shape of callable a model's ``tune_calls`` returns: what
    ``iron.tune.cli.tune`` times, prices and checks.
    """
    w_gate, w_up = weights()
    graph = MiniMLP(w_gate, w_up)
    graph.profile = profile
    return [Timed(graph.record(x=(HIDDEN,)))]


def checked(profile: Profile) -> tuple[np.ndarray, Verdict]:
    """Return ``MiniMLP``'s output under ``profile`` on the device, and its verdict against ``graph.reference()``."""
    graph = MiniMLP(*weights())
    graph.profile = profile
    x = np.random.default_rng(1).standard_normal(HIDDEN).astype(bfloat16)
    graph.compile(x=(HIDDEN,))
    result = np.asarray(graph(x))
    op = graph.record(x=(HIDDEN,)).steps[0].op
    return result, compare(result, graph.reference(x), op.resolved().tolerance())


def validate(origin: Profile, found: Profile) -> dict:
    """Return the battery ``iron.tune.cli.tune`` holds ``found`` to before writing it.

    ``found``'s output against ``origin``'s on the device, bit for bit, and
    against ``graph.reference()``.
    """
    before, _ = checked(origin)
    after, verdict = checked(found)
    return {
        "bit_identical": np.array_equal(before.view(np.uint16), after.view(np.uint16)),
        "no_worse": bool(verdict),
    }


def main(argv=None):
    with tempfile.TemporaryDirectory() as scratch:
        parser = argparse.ArgumentParser(description="Section 10: tuning a toy graph")
        tune_cli.graph_arguments(parser, Path(scratch))
        args = parser.parse_args(argv)
        path = tune_cli.tune(args, record, args.profiles, validate)
        if path is None:
            return  # a dry run: what the tune would take is logged
        print(path.with_suffix(".report.txt").read_text())
        tuned = Profile.load(path)
    _, verdict = checked(tuned)
    print(f"tuned profile vs. graph.reference(): {verdict.detail}")
    assert verdict, verdict.detail
    print("PASS!")


if __name__ == "__main__":
    main()
