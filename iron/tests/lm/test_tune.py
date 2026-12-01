# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""``python -m iron.lm.tune``: a decoder's calls searched (``iron.tune.search``), device-free.

The command line, the report's lines, and the profile a take writes, on
the small Llama's tune calls recorded on a synthetic checkpoint of
``SMALL``'s shape under a bound npu2 and its test profile.
"""

import argparse
import dataclasses
import functools
from pathlib import Path

import numpy as np
import pytest
from ml_dtypes import bfloat16
from safetensors.numpy import save_file

from iron import Profile
from iron.applications.llama.model import Llama
from iron.common.declare.composition import (
    Configuration,
    Entry,
    Member,
    Region,
    Schedule,
    Scope,
)
from iron.lm.tune import additions, given_up, lines, scoped_to, starts, tune_parser
from iron.operators.gemv import GEMV
from iron.operators.silu import SiLU
from iron.tests.support.llama_model import PROFILE, SMALL, shapes
from iron.tune.autotune import Timed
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


def test_a_report_lists_each_choice_a_profile_holds_once():
    """Shape entries and every kind of composition choice are each a line, so two profiles' difference is what a tune added and dropped."""
    before = Profile()
    before.add(GEMV, M=2048, K=2048, tile_size_input=4)
    after = before.copy()
    after.add(SiLU, size=8192, tile_size=1024)
    region = Entry(Region((Member(GEMV, {"M": 2048, "K": 2048}),)))
    after.add_entry(region)
    after.add_schedule(Schedule((), commands_in_flight=2))
    added = lines(after) - lines(before)
    assert len(added) == 3
    assert any(line.startswith("tunables SiLU") for line in added)
    assert repr(region) in added
    assert not lines(before) - lines(after)


def test_what_a_tune_adds_applies_in_the_versions_it_searched_alone():
    """Tuning some versions (``--versions``), a shape setting and an entry the search added apply in those alone; what the seed gave at the same dims stays in every version."""
    decode, prompt = (("ids", (1,), "int32"),), (("ids", (64,), "int32"),)
    every = frozenset({decode, prompt})
    seed = Profile()
    seed.add(GEMV, M=2048, K=2048, tile_size_input=4)
    found = seed.copy()
    found.put(GEMV, M=2048, K=2048, tile_size_input=8, feed_b=True)
    found.add(SiLU, size=8192, tile_size=1024)
    region = Entry(Region((Member(GEMV, {"M": 2048, "K": 2048}),)))
    found.add_entry(region)
    only = Scope(versions=frozenset({decode}))
    out = scoped_to(found, seed, frozenset({decode}), every)
    assert list(out) == [
        (GEMV, {"M": 2048, "K": 2048}, {"tile_size_input": 4}, Scope()),
        (GEMV, {"M": 2048, "K": 2048}, {"tile_size_input": 8, "feed_b": True}, only),
        (SiLU, {"size": 8192}, {"tile_size": 1024}, only),
    ]
    assert out.entries() == [dataclasses.replace(region, scope=only)]
    assert list(scoped_to(seed, seed, frozenset({decode}), every)) == list(seed)


def test_what_a_tune_replaced_applies_again_where_its_replacement_does_not():
    """Two seed configurations merged into one, and one scoped to the searched version: in the version left out, the seed's own configurations apply as it gave them, and in a version that gives the merge up, there too."""
    decode, prompt = (("ids", (1,), "int32"),), (("ids", (64,), "int32"),)
    every = frozenset({decode, prompt})
    gemv = Member(GEMV, {"M": 2048, "K": 2048})
    silu = Member(SiLU, {"size": 8192})
    first, second = Entry(Configuration((gemv,))), Entry(Configuration((silu,)))
    seed = Profile()
    seed.add_entry(first)
    seed.add_entry(second)
    merged = Entry(Configuration((gemv, silu)))
    found = seed.copy()
    found.replace_entry(first, merged)
    found.remove_entry(second)
    only = frozenset({prompt})
    restored = [
        dataclasses.replace(e, scope=Scope(versions=only)) for e in (first, second)
    ]
    out = scoped_to(found, seed, frozenset({decode}), every)
    assert out.entries() == [
        dataclasses.replace(merged, scope=Scope(versions=frozenset({decode}))),
        *restored,
    ]
    (addition,) = additions(found, seed)
    gave = given_up(found, seed, addition, frozenset({decode}), every)
    assert gave.entries()[1:] == restored
    revised = seed.copy()
    revised.replace_entry(
        first, dataclasses.replace(first, scope=Scope(versions=frozenset({decode})))
    )
    assert scoped_to(revised, seed, frozenset({decode}), every).entries() == [
        first,
        second,
    ]


def test_what_a_version_gives_up_applies_in_the_others_alone():
    """A version slower with what a tune adds gives it up (``given_up``): a region then applies in the other version, a retuned shape's change too while the seed's own tunables stay in both, and what applied in that version alone goes."""
    decode, prompt = (("ids", (1,), "int32"),), (("ids", (64,), "int32"),)
    every = frozenset({decode, prompt})
    seed = Profile()
    seed.add(GEMV, M=2048, K=2048, tile_size_input=4)
    found = seed.copy()
    found.put(GEMV, M=2048, K=2048, tile_size_input=8)
    region = Entry(Region((Member(GEMV, {"M": 2048, "K": 2048}),)))
    found.add_entry(region)
    shape, entry = additions(found, seed)
    assert entry == region
    only = Scope(versions=frozenset({prompt}))
    out = given_up(
        given_up(found, seed, shape, every - {decode}, every),
        seed,
        entry,
        every - {decode},
        every,
    )
    assert list(out) == [
        (GEMV, {"M": 2048, "K": 2048}, {"tile_size_input": 4}, Scope()),
        (GEMV, {"M": 2048, "K": 2048}, {"tile_size_input": 8}, only),
    ]
    assert out.entries() == [dataclasses.replace(region, scope=only)]
    (scoped,) = out.entries()
    assert not given_up(out, seed, scoped, every - {prompt}, every).entries()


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
