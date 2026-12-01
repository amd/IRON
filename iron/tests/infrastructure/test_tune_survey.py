# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Each design of a call's version timed alone (``iron.tune.survey``).

No NPU above ``# On the device``.
"""

import aie.utils as aie_utils
import pytest

from iron import Profile
from iron.lm.generation import Sampler
from iron.lm.tune import calls
from iron.operators.gemm import GEMM
from iron.operators.gemv import GEMV
from iron.operators.mha import MHA
from iron.operators.relu import ReLU
from iron.tests.support.llama_model import small
from iron.tune.autotune import Shape, Timed, merged, settings, shapes
from iron.tune.measure import LONG_STEP_US, MIN_CALLS, Timing, measure
from iron.tune.survey import step_points

pytestmark = pytest.mark.usefixtures("npu2")

# Bytes per us a weight-reading design is given: 50 GB/s.
READ = 50_000


def test_a_tuned_attention_entry_applies_to_the_calls_it_was_tuned_for():
    """The decode step's and the prompt chunk's MHA differ only in what their calls derive; each entry names what its calls gave."""
    dev = aie_utils.ensure_current_device()
    model = small()
    model.profile = Profile()
    C = model.config.prefill_chunk
    decode, prompt = model.shapes()
    calls = [
        Timed(model.record(**decode), dict(position=0, token=0)),
        Timed(
            model.record(**prompt),
            dict(
                position=C - 1,
                token=0,
                start=0,
                rows=C,
                rope_start=model.rope_row(C, 0),
            ),
        ),
    ]
    resolved = [s.op.resolved(dev) for c in calls for s in c.recording.steps]
    found = [s for s in shapes(calls, dev) if s.cls is MHA]
    assert len(found) == 2
    for shape in found:
        recorded, *others = settings(shape.members[0][0], dev, shape.pinned)
        moved = next(s for s in others if s != recorded)
        model.profile = merged(
            Profile(), [(MHA, shape.entry([], frozenset(), resolved), moved)]
        )
        again = [
            s.op
            for shapes_ in model.shapes()
            for s in model.record(**shapes_).steps
            if isinstance(s.op, MHA)
        ]
        mine = [op for op in again if Shape(op).key == shape.key]
        assert mine and all(vars(op)[k] == v for op in mine for k, v in moved.items())
        assert all(
            any(vars(op)[k] != v for k, v in moved.items())
            for op in again
            if Shape(op).key != shape.key
        )


# ---------------------------------------------------------------------------
# On the device
# ---------------------------------------------------------------------------


def test_a_packed_version_s_steps_are_timed_where_its_calls_run(npu2):
    """A packing rebuilds its steps at its members' tunables; each is timed at its call's points, not the recorded call's (``KeyError: 'kv_valid'``)."""
    model = small()
    decode, _ = calls(model, 0, 0, 256, 1, Sampler(0.7, 50), small(max_seq_len=512))
    assert decode.points
    profile = Profile()
    profile.add_packing(
        [(MHA, None, {"num_pipelines": 1}), (GEMV, None, {"num_aie_columns": 4})]
    )
    timed = step_points(decode, profile, npu2)
    rebuilt = [(op, points) for op, points, _ in timed if isinstance(op, MHA)]
    assert rebuilt and all(op.num_pipelines == 1 for op, _ in rebuilt)
    for op, points in rebuilt:
        assert all(set(op.bound_extents) <= values.keys() for _, values in points)


@pytest.mark.supported_devices("npu2")
def test_a_long_step_is_timed_in_fewer_calls_a_round():
    """A survey times a prompt chunk's steps, hundreds of ms each.

    A round of one is sized by its duration, not a fixed call count.
    """
    timing = Timing(rounds=2)
    [long_step] = measure([ReLU(size=2**27)], full_elf=True, timing=timing).values()
    [short_step] = measure([ReLU(size=2**12)], full_elf=True, timing=timing).values()
    assert MIN_CALLS <= long_step.calls < timing.calls == short_step.calls


@pytest.mark.supported_devices("npu2")
def test_a_long_step_is_the_excess_of_two_runs_over_one():
    """A step past ``LONG_STEP_US`` dwarfs the dispatch the repeats cancel: its probes are two runs, not nine."""
    logged: list[str] = []
    op = GEMM(M=2048, K=4096, N=4096, precision="highest", num_aie_columns=1)
    [step] = measure(
        [op], full_elf=True, timing=Timing(rounds=2), log=logged.append
    ).values()
    assert any("probes of 2 runs" in line for line in logged), logged
    assert step.t_step_us > LONG_STEP_US / 2
