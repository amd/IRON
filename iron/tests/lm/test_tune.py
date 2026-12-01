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
import logging
from pathlib import Path

import numpy as np
import pytest
from ml_dtypes import bfloat16
from safetensors.numpy import save_file

import iron
from iron import Profile, Scratchpad
from iron.applications.llama.model import Llama
from iron.common.declare.composition import (
    Binding,
    Configuration,
    Entry,
    Member,
    Region,
    Schedule,
    Scope,
    StateLayout,
)
from iron.common.graph.record import Recording
from iron.lm.tune import (
    additions,
    given_up,
    lines,
    main,
    scoped_to,
    starts,
    tune_parser,
)
from iron.operators.copy import Copy
from iron.operators.gemv import GEMV
from iron.operators.silu import SiLU
from iron.tests.support import sequences
from iron.tests.support.fusable import gemv_silu_mul, gemv_silu_mul_recording
from iron.tests.support.llama_model import PROFILE, SMALL, shapes
from iron.tests.support.toys_edges import member
from iron.tests.support.toys_settings import shared_kv_state
from iron.tune.autotune import Timed
from iron.tune.fusions import Applied
from iron.tune.search import AddEntry, candidates, fit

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


def test_the_search_s_lines_reach_stderr_once_however_often_a_tune_runs(
    tmp_path, capsys
):
    """Under pytest, whose root handlers leave basicConfig nothing to do: each tune (here two, refused for a missing --resume progress) leaves one handler of its own on ``iron``, which writes the search's lines to stderr once."""
    argv = ["--checkpoint", str(tmp_path), "--profiles", str(tmp_path), "--resume"]
    for _ in range(2):
        with pytest.raises(SystemExit):
            main("llama", Small, argv)
    capsys.readouterr()
    logging.getLogger("iron.tune.search").info("search: priced")
    assert capsys.readouterr().err.count("INFO:iron.tune.search:search: priced") == 1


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


def test_what_a_tune_replaced_still_builds_where_its_replacement_does_not():
    """Two seed configurations merged into one: the merge applies in the searched version, ahead of the seed's two, which apply in every other version (another graph's included); a version giving the merge up builds the seed's there again, a seed configuration scoped to the graph too."""
    decode, prompt = (("ids", (1,), "int32"),), (("ids", (64,), "int32"),)
    every = frozenset({decode, prompt})
    here = Scope(versions=frozenset({decode}))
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
    out = scoped_to(found, seed, frozenset({decode}), every)
    away = Scope(except_versions=frozenset({decode}))
    assert out.entries() == [
        dataclasses.replace(merged, scope=here),
        dataclasses.replace(first, scope=away),
        dataclasses.replace(second, scope=away),
    ]
    (addition,) = additions(out, seed)
    assert given_up(out, seed, addition, frozenset(), every).entries() == [
        first,
        second,
    ]
    mine = dataclasses.replace(second, scope=Scope(versions=every))
    owned = Profile()
    owned.add_entry(first)
    owned.add_entry(mine)
    found = owned.copy()
    found.replace_entry(first, merged)
    found.remove_entry(mine)
    out = scoped_to(found, owned, frozenset({decode}), every)
    assert out.entries() == [
        dataclasses.replace(merged, scope=here),
        dataclasses.replace(first, scope=away),
        dataclasses.replace(
            mine, scope=Scope(versions=every, except_versions=frozenset({decode}))
        ),
    ]
    (addition,) = additions(out, owned)
    gave = given_up(out, owned, addition, frozenset(), every)
    assert gave.entries() == [first, mine]


def test_a_tune_of_one_graph_leaves_another_sharing_the_profile_as_it_was(npu2):
    """Graphs A and B share a profile and its two configurations; A's tune merges them: B builds what the seed gave it, whether A's tune kept the merge in every version of A, in one of them (``--versions``), or then gave it up, or a resumed tune scopes the progress against where the tune began; A builds the merge where kept and the seed's where given up."""
    gemv, silu, mul = (op.resolved(npu2) for op in gemv_silu_mul(256, 1, 64))
    graph_a = gemv_silu_mul_recording("graph_a", gemv, silu, mul)
    graph_b = Recording.of_steps(
        "graph_b",
        sequences.steps(
            (gemv, "W", "v", "m1"), (silu, "m1", "m2"), (mul, "m2", "u", "o")
        ),
        ["W", "v", "u"],
        ["o"],
    )
    prompt = (("A", (512, 256), "bfloat16"),)
    every = frozenset({graph_a.version, prompt})
    first = Entry(Configuration((member(gemv), member(silu))))
    second = Entry(Configuration((member(mul),)))
    seed = Profile()
    seed.add_entry(first)
    seed.add_entry(second)
    calls = [Timed(graph_a, versions=every)]
    merge = next(
        e
        for e in candidates(calls, seed, npu2)
        if isinstance(e, AddEntry) and e.replaces == (first, second)
    )
    found = merge.apply(seed)
    for searched in (every, frozenset({graph_a.version})):
        out = scoped_to(found, seed, searched, every)
        (addition,) = additions(out, seed)
        gave = given_up(out, seed, addition, frozenset(), every)
        built = {
            (graph.name, label): Applied.of(Timed(graph), profile, npu2).fingerprint(
                npu2
            )
            for graph in (graph_a, graph_b)
            for label, profile in (
                ("seed", seed),
                ("found", found),
                ("kept", out),
                ("given up", gave),
            )
        }
        for label in ("kept", "given up"):
            assert built["graph_b", label] == built["graph_b", "seed"]
        assert built["graph_a", "kept"] == built["graph_a", "found"]
        assert built["graph_a", "given up"] == built["graph_a", "seed"]
    # Resuming, the start is the progress; only the tune's origin keeps B at the seed's.
    progress = found
    leaked, resumed = (
        Applied.of(Timed(graph_b), scoped_to(progress, held, every, every), npu2)
        for held in (progress, seed)
    )
    seeded = Applied.of(Timed(graph_b), seed, npu2)
    assert leaked.fingerprint(npu2) != seeded.fingerprint(npu2)
    assert resumed.fingerprint(npu2) == seeded.fingerprint(npu2)


def test_fit_lays_each_version_s_state_as_its_build_does(npu2):
    """The tune's layout of ``kv`` added ahead of the seed's, which keeps each element alone (runs short of a word, refused): fit lays the tune's, as each version's build does, and so fits."""
    graph = shared_kv_state(tile=32, positions=4)
    calls = [Timed(graph.record(x=(256,))), Timed(graph.record(x=(512,)))]
    every = frozenset(c.recording.version for c in calls)
    seed = Profile()
    seed.add_state_layout(StateLayout(buffer="kv", order=("element", "position")))
    found = Profile()
    found.add_state_layout(
        StateLayout(buffer="kv", order=("position", "element"), tile=(32,))
    )
    out = scoped_to(found, seed, every, every)
    assert [layout.versions is None for layout in out.state_layouts()] == [
        False,
        True,
    ]
    assert "4-byte words" in (fit(seed, calls, npu2).why or "")
    verdict = fit(out, calls, npu2)
    assert verdict.ok, verdict.why


def test_fit_walks_each_version_s_state_as_its_build_lays_it(npu2):
    """A row written at an element offset into ``cache``, which the seed lays in runs of 32 (a wait: the place moves inside a position) and the tune keeps as recorded: fit walks it as recorded, as the build lays it, and so fits."""
    cache = iron.state((8, 64), name="cache")

    class Within(iron.Graph):
        def body(self, x, *, at: Scratchpad[np.int32]):
            cache.reshape(512)[at : at + 32] = x
            return Copy.step(cache.reshape(512))

    calls = [Timed(Within().record(x=(32,)), values={"at": 32})]
    every = frozenset({calls[0].recording.version})
    seed = Profile()
    seed.add_state_layout(
        StateLayout(buffer="cache", order=("position", "element"), tile=(32,))
    )
    found = Profile()
    found.add_state_layout(StateLayout(buffer="cache", order=("position", "element")))
    out = scoped_to(found, seed, every, every)
    with pytest.raises(NotImplementedError, match="whole positions"):
        fit(seed, calls, npu2)
    verdict = fit(out, calls, npu2)
    assert verdict.ok, verdict.why


def test_a_choice_given_up_applies_in_the_other_versions_and_a_layout_in_none():
    """A binding and a state layout a tune adds, scoped to its graph beside the seed's binding: a version giving the binding up keeps it in the others and falls back to the seed's; one giving the layout up gives it up in every version, since its versions share the buffer."""
    decode, prompt = (("ids", (1,), "int32"),), (("ids", (64,), "int32"),)
    every = frozenset({decode, prompt})
    seed = Profile()
    seed.add_binding(Binding("position", "runtime"))
    found = Profile()
    found.add_binding(Binding("position", "compile"))
    found.add_state_layout(
        StateLayout(buffer="kv", order=("position", "element"), tile=(32,))
    )
    out = scoped_to(found, seed, every, every)
    assert out.bindings() == [
        Binding("position", "compile", versions=every),
        Binding("position", "runtime"),
    ]
    binding, layout = additions(out, seed)
    gave = given_up(out, seed, binding, frozenset({prompt}), every)
    assert gave.for_version(prompt).bindings() == [
        Binding("position", "compile", versions=frozenset({prompt}))
    ]
    assert gave.for_version(decode).bindings() == [Binding("position", "runtime")]
    assert not given_up(out, seed, layout, frozenset({prompt}), every).state_layouts()


@pytest.mark.parametrize(
    "narrowed",
    [
        "versions",
        "occurrences",
        "device_part",
    ],
)
def test_a_seed_entry_a_tune_narrowed_builds_as_priced_and_as_it_was_elsewhere(
    narrowed, npu2
):
    """A seed configuration of GEMV and SiLU the search narrowed (to decode, to a run, to a device part): the tuned graph builds as the search priced it, the narrowing where it applies and the configuration nowhere else; another graph sharing the profile builds the configuration; given up, the tuned graph builds the seed again."""
    gemv, silu, mul = (op.resolved(npu2) for op in gemv_silu_mul(256, 1, 64))
    decode = gemv_silu_mul_recording("decode", gemv, silu, mul)
    prompt, graph_b = (
        Recording.of_steps(
            name,
            sequences.steps(
                (gemv, f"W{name}", "v", "m1"), (silu, "m1", "m2"), (mul, "m2", "u", "o")
            ),
            [f"W{name}", "v", "u"],
            ["o"],
        )
        for name in ("prompt", "graph_b")
    )
    every = frozenset({decode.version, prompt.version})
    held = Entry(Configuration((member(gemv), member(silu))))
    seed = Profile()
    seed.add_entry(held)
    scope = {
        "versions": Scope(versions=frozenset({decode.version})),
        "occurrences": Scope(occurrences=(0,)),
        "device_part": Scope(device_part="another part"),
    }[narrowed]
    found = seed.copy()
    found.replace_entry(held, dataclasses.replace(held, scope=scope))
    out = scoped_to(found, seed, every, every)
    (addition,) = additions(out, seed)
    gave = given_up(out, seed, addition, frozenset(), every)
    built = {
        (graph.name, label): Applied.of(Timed(graph), profile, npu2).fingerprint(npu2)
        for graph in (decode, prompt, graph_b)
        for label, profile in (
            ("seed", seed),
            ("found", found),
            ("kept", out),
            ("given up", gave),
        )
    }
    for name in ("decode", "prompt"):
        assert built[name, "kept"] == built[name, "found"]
        assert built[name, "given up"] == built[name, "seed"]
    assert built["graph_b", "kept"] == built["graph_b", "seed"]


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
