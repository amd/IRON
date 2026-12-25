# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Which operators run on one array, and the step order that reconfigures it least.

On a chain of xclbins a step whose array differs from the last one's loads its
own first, which costs more than many steps take to run.
"""

import hashlib
from collections import defaultdict
from typing import Any

import aie.utils as aie_utils

from ..declare import Operator
from ..design import OperatorDesign

_arrays: dict[Any, str | None] = {}


def _array_text(module: str) -> str:
    """Return a module's text without its runtime sequence."""
    kept, depth = [], 0
    for line in module.splitlines():
        if depth == 0 and "aie.runtime_sequence" not in line:
            kept.append(line)
            continue
        # The sequence's own line opens its body.
        depth += line.count("{") - line.count("}")
    if depth:
        raise ValueError("the runtime sequence's braces do not balance")
    return "\n".join(kept)


def array_key(op: Operator) -> str | None:
    """Return the identity of the array ``op`` configures, None if it is its own.

    Operators of equal keys generate one module but for the runtime sequence,
    so each runs its own instruction stream on either's xclbin.
    """
    if op.external is not None or op.exported_design() is not None:
        return None
    key = (str(aie_utils.ensure_current_device()), op.design_key())
    if key not in _arrays:
        design = OperatorDesign(op, full_elf=False)
        # What a per-call value is does not reach the array.
        text = str(design.module(**{v.symbol: v.dtype(1) for v in design.op.values}))
        text = f"{len(design.op.buffers)}\n{_array_text(text)}"
        _arrays[key] = hashlib.sha256(text.encode()).hexdigest()
    return _arrays[key]


def _dependencies(steps) -> list[set[int]]:
    """Return the earlier steps each step must follow, by the bytes they share."""
    after: list[set[int]] = [set() for _ in steps]
    uses: dict[str, list[tuple[int, int, float, bool]]] = defaultdict(list)
    for i, step in enumerate(steps):
        now = []
        for ref, b in zip(step.refs(), step.op.buffers):
            end = float("inf") if ref.nbytes is None else ref.start + ref.nbytes
            now.append((ref.root, (i, ref.start, end, bool(b.drains))))
        for root, (_, start, end, writes) in now:
            for j, start_j, end_j, writes_j in uses[root]:
                if (writes or writes_j) and start < end_j and start_j < end:
                    after[i].add(j)
        for root, use in now:
            uses[root].append(use)
    return after


def fewest_loads(steps: list) -> list:
    """Return ``steps`` reordered so that those of one array run together.

    From the earliest step that can run, every step of its array that can.
    """
    keys = [array_key(s.op) or i for i, s in enumerate(steps)]
    after = _dependencies(steps)
    waiting = [len(a) for a in after]
    unblocks: list[list[int]] = [[] for _ in steps]
    for i, a in enumerate(after):
        for j in a:
            unblocks[j].append(i)
    ready = {i for i, n in enumerate(waiting) if n == 0}
    order: list[int] = []
    while ready:
        key = keys[min(ready)]
        while same := [i for i in ready if keys[i] == key]:
            i = min(same)
            ready.remove(i)
            order.append(i)
            for k in unblocks[i]:
                waiting[k] -= 1
                if waiting[k] == 0:
                    ready.add(k)
    assert len(order) == len(steps)
    return [steps[i] for i in order]
