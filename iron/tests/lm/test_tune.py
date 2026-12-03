# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""``python -m iron.tune``: a decoder's calls tuned (``iron.tune.cli.tune``), device-free.

The command line, where a tune starts, and the profile a take writes, on
the small Llama's tune calls recorded on a synthetic checkpoint of
``SMALL``'s shape under a bound npu2 and its test profile.
"""

import argparse
import functools
import logging
from pathlib import Path

import numpy as np
import pytest
from ml_dtypes import bfloat16
from safetensors.numpy import save_file

from iron import Profile
from iron.applications.llama.model import Llama
from iron.operators.gemv import GEMV
from iron.operators.silu import SiLU
from iron.tests.support.llama_model import PROFILE, SMALL, shapes
from iron.tune.__main__ import main, tune_parser
from iron.tune.autotune import Timed
from iron.tune.cli import starts
from iron.tune.fusions import Applied
from iron.tune.search import candidates, fit

pytestmark = pytest.mark.usefixtures("npu2")


class Small(Llama):
    """Llama at ``SMALL``'s shape: a concrete ``Config``, so no config.json is read."""

    config = SMALL


def test_the_command_line_takes_the_model_s_flags_and_the_search_s(tmp_path):
    command = tune_parser("llama", Small)
    assert "--budget SECONDS" in command.format_help()
    args = command.parse_args(
        ["--checkpoint", str(tmp_path), "--budget", "3600", "--versions", "decode"]
        + ["--blank", "--hold", "GEMV", "--hold", "MHA", "--npu-lock", "lock"]
        + ["--record-failures", "--rounds", "6", "--calls", "20"]
    )
    assert args.budget == 3600.0 and args.versions == ["decode"]
    assert args.blank and not args.resume
    assert args.hold == ["GEMV", "MHA"]
    assert args.npu_lock == Path("lock") and args.record_failures
    assert (args.rounds, args.calls) == (6, 20)
    assert args.profiles == Path(Small.profile)
    with pytest.raises(SystemExit):
        command.parse_args(["--checkpoint", str(tmp_path), "--blank", "--resume"])


def test_a_tune_s_handler_on_iron_ends_with_it(tmp_path):
    """Each tune (here two, refused for a missing --resume progress) gives ``iron`` a handler of its own for its run, in place of basicConfig's, which pytest's root handlers leave doing nothing, and removes it on return: none is left behind holding a stale stderr."""
    held = list(logging.getLogger("iron").handlers)
    argv = ["--checkpoint", str(tmp_path), "--profiles", str(tmp_path), "--resume"]
    for _ in range(2):
        with pytest.raises(SystemExit):
            main("llama", Small, argv)
    assert logging.getLogger("iron").handlers == held


def test_a_resumed_tune_is_held_to_the_profile_the_tune_it_resumes_began_from(
    tmp_path, npu2
):
    """A tune writes what it begins from beside its progress; resuming searches from the progress and is validated against that start, and refuses to resume without it."""
    command = tune_parser("llama", Small)
    found_path = tmp_path / "npu2.found.json"
    shipped = Profile()
    shipped.add(GEMV, M=2048, K=2048, tile_size_input=4)
    fresh = command.parse_args(["--checkpoint", str(tmp_path)])
    record = functools.partial(Small.tune_calls, command, fresh)
    start, origin = starts(fresh, found_path, shipped, record, npu2)
    assert start.dumps() == origin.dumps() == shipped.dumps()
    progress = shipped.copy()
    progress.add(SiLU, size=8192, tile_size=1024)
    progress.save(found_path)
    resumed = command.parse_args(["--checkpoint", str(tmp_path), "--resume"])
    start, origin = starts(resumed, found_path, Profile(), record, npu2)
    assert start.dumps() == progress.dumps()
    assert origin.dumps() == shipped.dumps()
    found_path.with_suffix(".start.json").unlink()
    with pytest.raises(FileNotFoundError):
        starts(resumed, found_path, Profile(), record, npu2)


def test_a_fitted_edit_s_profile_is_written_loaded_and_built_as_fitted(tmp_path, npu2):
    """The profile a take writes loads back to what was fitted, and builds each decoder call as the fitted one does, which differs from the start's."""
    rng = np.random.default_rng(0)
    save_file(
        {
            name: (rng.standard_normal(shape) * 0.05).astype(bfloat16)
            for name, shape in shapes(SMALL).items()
        },
        tmp_path / "model.safetensors",
    )
    parser = argparse.ArgumentParser()
    Small.tune_arguments(parser)
    args = parser.parse_args(
        ["--checkpoint", str(tmp_path), "--context", str(SMALL.prefill_chunk)]
    )
    calls: list[Timed] = Small.tune_calls(parser, args, PROFILE)
    edited = None
    for edit in candidates(calls, PROFILE, npu2):
        try:
            if fit(edit.apply(PROFILE), calls, npu2).ok:
                edited = edit.apply(PROFILE)
                break
        except NotImplementedError:
            continue
    assert edited is not None
    path = tmp_path / "npu2.json"
    edited.save(path)
    loaded = Profile.load(path)
    assert loaded.dumps() == edited.dumps()
    built = [
        tuple(
            Applied.of(c, p, npu2).fingerprint(npu2) for p in (PROFILE, edited, loaded)
        )
        for c in calls
    ]
    assert all(was_fitted == as_loaded for _, was_fitted, as_loaded in built)
    assert any(start != was_fitted for start, was_fitted, _ in built)
