# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Each design of a call's version timed alone, as its steps run it.

What a search's survey weighs each shape by (``step_times``), and where each
step is timed and what it reads (``step_points``), as a profile builds the
version.
"""

from __future__ import annotations

import collections
from collections.abc import Callable
from typing import Any

from iron.common.declare import Operator, Profile
from iron.common.design import OperatorDesign

from .autotune import Timed
from .measure import Cache, NpuLock, Timing, measure


def step_times(
    call: Timed,
    profile: Profile,
    dev,
    *,
    full_elf: bool,
    timing: Timing,
    repeats: int,
    cache: Cache | None,
    log: Callable[[str], None] = print,
    lock: NpuLock | None = None,
) -> dict[str, float]:
    """Each design of ``call``'s version under ``profile``, by name.

    Its standalone step time summed over the steps running it, weighted over the call's
    points (``measure``, cached), each step where ``step_points`` puts it.
    """
    out: dict[str, float] = collections.defaultdict(float)
    for op, points, inputs in step_points(call, profile, dev):
        name = OperatorDesign(op).name
        for weight, values in points:
            ran = measure(
                [op],
                full_elf=full_elf,
                timing=timing,
                repeats=repeats,
                values=values,
                inputs=inputs,
                cache=cache,
                log=log,
                lock=lock,
            )
            out[name] += weight * ran[0].t_step_us
    return dict(out)


def step_points(
    call: Timed, profile: Profile, dev
) -> list[tuple[Operator, list[tuple[float, dict[str, int]]], dict[str, Any]]]:
    """Each step of ``call``'s version as ``profile`` builds it: its operator resolved, where it is timed and what it reads.

    Asked of the version as built, whose bindings follow the steps a packing or fold
    rebuilds; the recorded call holds none for them.
    """
    built, _, _ = call.under(profile, dev)
    return [
        (step.op.resolved(dev), built.op_points(step.op), built.op_inputs(step.op))
        for step in built.recording.steps
    ]
