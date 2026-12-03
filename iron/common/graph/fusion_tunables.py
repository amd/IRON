# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Rebuilding a recording's steps at the tunables a region or a configuration gives them.

A profile matches a shape by its dims alone, so a step inside a region that needs
tunables different from the same shape outside it can only say so in its member, not
by moving the shape's own entry.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping
from typing import Any

from ..declare.operator import coding_tunables
from .record import Recording


def rebuild(
    recording: Recording, tunables: Mapping[int, Mapping[str, Any]], dev
) -> Recording:
    """Return ``recording`` with each step ``tunables`` names, by index, rebuilt at its tunables there.

    The per-call values bound to its operator bound to the rebuilt one. A flag that
    reads an operand coded (``In(coded=)``) keeps its recorded value: the step's slot
    already holds the weight coded or plain (``Recording.code_weights``).
    """
    steps = list(recording.steps)
    rebuilt: dict[int, list] = {}
    for i, t in tunables.items():
        op = recording.steps[i].op
        coding = coding_tunables(type(op))
        # From the recorded operator: a tunable resolved at its old widths
        # resolves again at the new ones.
        narrowed = op._with_tunables(
            **{n: v for n, v in t.items() if n not in coding}
        ).resolved(dev)
        rebuilt.setdefault(id(recording.steps[i].op), []).append(narrowed)
        steps[i] = dataclasses.replace(steps[i], op=narrowed)
    if not rebuilt:
        return recording
    result = dataclasses.replace(recording, steps=steps)
    result.rebind(rebuilt)
    return result
