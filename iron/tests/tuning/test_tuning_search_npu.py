# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""What search prices, checks and keeps for each gap it closed, on the NPU.

Each edit held to the untuned build (``check``) and timed against its base
(``measure``): a shape setting scoped to one version, a fusion of steps a
context sizes, a fold with the configuration it enables, two configurations
merged, a narrowed member retiled, the cost model refitted, a version
confirmed, the seed's coding, the lock held around each, and a timing a
busy host refuses.
"""

import dataclasses
import fcntl
import logging
import logging.handlers
import math
import queue
import threading
from pathlib import Path

import aie.utils as aie_utils
import numpy as np
import pytest
from ml_dtypes import bfloat16

import iron
from iron import Scratchpad
from iron.common.declare import Profile
from iron.common.declare.composition import (
    Configuration,
    Entry,
    Refinement,
    Region,
    Scope,
)
from iron.common.graph.record import Recording
from iron.operators.elementwise_add import ElementwiseAdd
from iron.operators.gemv import GEMV
from iron.operators.mha import MHA
from iron.operators.silu import SiLU
from iron.tests.support import sequences
from iron.tests.support.busy_host import BusyHost, in_child
from iron.tests.support.fusable import gemv_silu_mul, gemv_silu_mul_recording
from iron.tests.support.toys_composition import prefill_attention_operator_recording
from iron.tests.support.toys_edges import member
from iron.tests.support.tuning import unbuilt
from iron.tune.autotune import Point, Timed, shapes
from iron.tune.cli import additions, confirmed, preflight
from iron.tune.costmodel import PRIOR, CostModel
from iron.tune.failures import Kind, Ledger
from iron.tune.fusions import Applied
from iron.tune.measure import NpuLock, Timing
from iron.tune.plan import seeded
from iron.tune.search import (
    PRICING,
    SETTINGS_A_ROUND,
    AddEntry,
    Alone,
    Retile,
    Screens,
    SetTunables,
    _alone,
    _retile_alone,
    candidates,
    check,
    joined,
    measure,
    search,
)

pytestmark = [
    pytest.mark.usefixtures("device"),
    pytest.mark.supported_devices("npu2"),
]


def _gemv_silu_mul(device, name):
    """Return GEMV -> SiLU -> mul, resolved, recorded as ``name``."""
    return gemv_silu_mul_recording(
        name, *(op.resolved(device) for op in gemv_silu_mul(256, 1, 64))
    )


def _fold(calls, device):
    """Return the fold of GEMV with SiLU ``candidates`` offers over ``calls``."""
    return next(
        e
        for e in candidates(calls, Profile(), device)
        if isinstance(e, AddEntry)
        and isinstance(e.entry.root, Region)
        and e.entry.root.workers
        and e.touches == frozenset({0, 1})
    )


def _held_and_timed(edited, base, calls, device, refinement):
    """Assert ``edited`` holds to ``base`` as ``refinement`` says and times finitely against it; return the times."""
    held = check(edited, base, calls, device, refinement)
    assert held.ok, held.why
    measured = measure(edited, base, calls, device, timing=PRICING, curtail=True)
    assert all(math.isfinite(c.delta_us) for c in measured.calls)
    return measured


class _TwoBound(iron.Graph):
    """An add, then an add of that, over the first ``n`` rows: both steps' work follows ``n``."""

    def body(self, x, b, c, *, n: Scratchpad[np.int32]):
        y = ElementwiseAdd.step(x[:n], b[:n], tile_size=256)
        return ElementwiseAdd.step(y, c[:n], tile_size=256)


def test_a_shape_setting_scoped_to_one_version_is_timed_there_alone(device):
    """GEMV streaming its ``B`` in one of two versions: held exact there, timed there, and the other version, built alike, not timed."""
    here = _gemv_silu_mul(device, "scoped")
    gemv, silu, mul = (step.op for step in here.steps)
    beside = ElementwiseAdd(size=512, tile_size=64, num_aie_columns=1).resolved(device)
    other = Recording.of_steps(
        "scoped",
        sequences.steps(
            (gemv, "A", "B", "mid1"),
            (silu, "mid1", "mid2"),
            (mul, "mid2", "up", "out"),
            (beside, "e", "g", "f"),
        ),
        ["A", "B", "up", "e", "g"],
        ["out", "f"],
    )
    calls = [Timed(here), Timed(other)]
    tunable = next(
        e
        for e in candidates(calls[:1], Profile(), device)
        if isinstance(e, SetTunables)
        and e.cls is GEMV
        and e.tunables.get("feed_b") is True
    )
    scoped = dataclasses.replace(
        tunable, scope=Scope(versions=frozenset({here.version}))
    )
    measured = _held_and_timed(
        scoped.apply(Profile()), Profile(), calls, device, scoped.refinement
    )
    timed, untimed = measured.calls
    assert timed.base_us > 0
    assert (untimed.base_us, untimed.delta_us) == (0.0, 0.0)


@unbuilt.with_args(
    reason="sharing a shim channel among coupled lanes in one common chain order is "
    "not built yet"
)
def test_a_fusion_of_steps_a_context_sizes_is_timed_at_every_point(device):
    """A stream region over two adds of the first ``n`` rows, priced cheaply: timed at both of its points, not the shortest alone, its base their weighted mean as each point timed on its own gives it."""
    recording = _TwoBound().record(x=(8192, 256), b=(8192, 256), c=(8192, 256))
    long, short = (Point(1.0, {"n": 8192}), Point(1.0, {"n": 2}))
    call = Timed(recording, points=(Point(0.5, long.values), Point(0.5, short.values)))
    fusion = next(
        e
        for e in candidates([call], Profile(), device)
        if isinstance(e, AddEntry)
        and isinstance(e.entry.root, Region)
        and e.entry.root.edges
    )
    edited = fusion.apply(Profile())
    every = _held_and_timed(edited, Profile(), [call], device, fusion.refinement)
    alone = [
        measure(
            edited,
            Profile(),
            [dataclasses.replace(call, points=(point,))],
            device,
            timing=PRICING,
        )
        .calls[0]
        .base_us
        for point in (long, short)
    ]
    assert alone[0] > 1.3 * alone[1]
    assert every.calls[0].base_us == pytest.approx(sum(alone) / 2, rel=0.2)


def test_a_fold_with_the_configuration_it_enables_is_held_and_timed(device):
    """GEMV folded with SiLU, then configured beside the multiply (``joined``): held exact and timed as one edit."""
    calls = [Timed(_gemv_silu_mul(device, "joined"))]
    edit, *_ = joined(_fold(calls, device), Profile(), calls, device)
    _held_and_timed(edit.apply(Profile()), Profile(), calls, device, edit.refinement)


def test_two_configurations_merged_are_held_and_timed(device):
    """GEMV with SiLU and the multiply alone, kept as two configurations, merged into one: held exact and timed against the two."""
    recording = _gemv_silu_mul(device, "merged")
    gemv, silu, mul = (s.op for s in recording.steps)
    first = Entry(Configuration((member(gemv), member(silu))))
    second = Entry(Configuration((member(mul),)))
    profile = Profile()
    profile.add_entry(first)
    profile.add_entry(second)
    calls = [Timed(recording)]
    merge = next(
        e
        for e in candidates(calls, profile, device)
        if isinstance(e, AddEntry) and e.replaces == (first, second)
    )
    _held_and_timed(merge.apply(profile), profile, calls, device, merge.refinement)


def test_a_member_retiled_at_its_narrowed_width_is_held_and_timed(device):
    """GEMV narrowed to one column beside SiLU, at another setting there: held to the untuned build and timed against the configuration as kept."""
    gemv, silu = GEMV(M=256, K=256), SiLU(size=256)
    recording = Recording.of_steps(
        "retile",
        sequences.steps((gemv, "A", "x", "y"), (silu, "y", "z")),
        ["A", "x"],
        ["z"],
    )
    narrow = dataclasses.replace(member(gemv), tunables={"num_aie_columns": 1})
    entry = Entry(Configuration((narrow, member(silu))))
    profile = Profile()
    profile.add_entry(entry)
    calls = [Timed(recording)]
    retile = next(
        e
        for e in candidates(calls, profile, device)
        if isinstance(e, AddEntry)
        and e.replaces == (entry,)
        and set(e.entry.root.parts[0].tunables) > {"num_aie_columns"}
    )
    edited = retile.apply(profile)
    held = check(edited, Profile(), calls, device, retile.refinement)
    assert held.ok, held.why
    measured = measure(edited, profile, calls, device, timing=PRICING, curtail=True)
    assert all(math.isfinite(c.delta_us) for c in measured.calls)


def test_retiles_are_screened_by_their_standalone_time_at_their_width(device):
    """GEMV narrowed to one column beside SiLU: its settings at one column timed alone once, each retile judged against the setting it replaces there, a decision for each."""
    gemv, silu = GEMV(M=256, K=256), SiLU(size=256)
    recording = Recording.of_steps(
        "retile_screen",
        sequences.steps((gemv, "A", "x", "y"), (silu, "y", "z")),
        ["A", "x"],
        ["z"],
    )
    narrow = dataclasses.replace(member(gemv), tunables={"num_aie_columns": 1})
    profile = Profile()
    profile.add_entry(Entry(Configuration((narrow, member(silu)))))
    calls = [Timed(recording)]
    retiles = [e for e in candidates(calls, profile, device) if isinstance(e, Retile)]
    screens = Screens()
    decided = [
        _retile_alone(e, calls, device, screens, None, None) for e in retiles[:8]
    ]
    assert len(screens.trials) == 1 and len(next(iter(screens.trials.values()))) > 1
    assert all(isinstance(d, Alone) for d in decided)


def _silu_held_narrow() -> tuple[list[Timed], Profile]:
    """Return one SiLU of 65536 elements, called alone, and a profile holding it to half the columns, tiles of 512."""
    start = Profile()
    start.put(SiLU, size=65536, num_aie_columns=2, tile_size=256)
    return [Timed(Recording.of_step(SiLU(size=65536)))], start


def test_a_shape_s_settings_fastest_alone_are_priced_first_the_rest_next_round(
    device, caplog
):
    """One SiLU held to half the columns, searched by share: round 1 prices the two settings its screen finds fastest alone and leaves the rest of what it passes to come, which round 2 takes up again."""
    calls, start = _silu_held_narrow()
    settings = [
        e for e in candidates(calls, start, device) if isinstance(e, SetTunables)
    ]
    with caplog.at_level(logging.INFO, logger="iron.tune.search"):
        search(calls, start, device, by_share=True)
    lines = [r.getMessage() for r in caplog.records if r.name == "iron.tune.search"]
    ends = [k for k, m in enumerate(lines) if m.startswith("search: round ")]
    first = [e for e in settings if any(f" for {e!r};" in m for m in lines[: ends[0]])]
    with aie_utils.set_current_device(device):
        known = shapes(calls, device)
    screens = Screens()
    gains = sorted(
        (judged.gain_us, repr(e))
        for e in settings
        if (
            judged := _alone(e, start, calls, known, device, screens, None, None)
        ).gain_us
        is not None
        and not judged.slower
    )
    assert len(gains) > SETTINGS_A_ROUND
    assert {repr(e) for e in first} == {r for _, r in gains[-SETTINGS_A_ROUND:]}
    left = [lines[k].rsplit("left to come: ", 1)[1] for k in ends[:2]]
    counts = [0 if n == "none" else int(n.split(" of ")[0]) for n in left]
    assert counts[0] > 0 and counts[1] < counts[0]


def test_a_search_capped_a_round_keeps_what_one_uncapped_keeps_or_one_within_noise(
    device,
):
    """One SiLU held to half the columns, searched by share with no budget twice: two settings priced a round and one batch screened a round, or every setting at once. The first keeps what the second keeps, or a setting neither faster nor slower than it in place.

    Two schedules (four calls a command, or merged four times) gain alike
    on it, so which each search keeps is a draw; a timing run slow
    throughout on the device can read one 1.7x slower once. A difference
    is one both orders of the pairing show, each the other's mirror.
    """
    calls, start = _silu_held_narrow()
    capped = search(
        calls, start, device, budget_s=3600, by_share=True, screen_share=1e-9
    )
    whole = search(
        calls, start, device, by_share=True, settings_a_round=None, screen_share=None
    )
    if capped.dumps() != whole.dumps():
        one = measure(capped, whole, calls, device, timing=PRICING)
        other = measure(whole, capped, calls, device, timing=PRICING)
        slower = any(c.loses for c in one.calls) and other.gains
        faster = one.gains and any(c.loses for c in other.calls)
        assert not slower and not faster, (capped.dumps(), whole.dumps(), one, other)


def test_a_change_of_configurations_refits_the_cost_model(tmp_path, device):
    """GEMV, SiLU and the multiply configured as one, priced: the cost model takes one sample, its terms move off their prior, and it saves and loads back."""
    recording = _gemv_silu_mul(device, "refit")
    gemv, silu, mul = (s.op for s in recording.steps)
    profile = Profile()
    profile.add_entry(Entry(Configuration((member(gemv), member(silu), member(mul)))))
    model = CostModel()
    measure(
        profile,
        Profile(),
        [Timed(recording)],
        device,
        timing=PRICING,
        curtail=True,
        model=model,
    )
    assert len(model.samples) == 1 and model.terms != PRIOR
    model.save(device.name, tmp_path)
    loaded = CostModel.load(device.name, tmp_path)
    assert loaded is not None and loaded.samples == model.samples


def test_a_version_slower_with_what_a_tune_found_gives_it_up(device):
    """A 2048 by 2048 GEMV held to one column, slower than at its own width in both versions: confirmed gives it up in each, and neither is slower then."""
    gemv = GEMV(M=2048, K=2048, tile_size_input=4)
    alone = Recording.of_step(gemv)
    beside = ElementwiseAdd(size=512, tile_size=64, num_aie_columns=1)
    two = Recording.of_steps(
        "two",
        sequences.steps((gemv, "A", "B", "C"), (beside, "e", "g", "f")),
        ["A", "B", "e", "g"],
        ["C", "f"],
    )
    calls = [Timed(alone), Timed(two)]
    found = Profile()
    found.put(GEMV, M=2048, K=2048, num_aie_columns=1)
    kept, times = confirmed(found, Profile(), calls, device, lock=None, log=print)
    for call in calls:
        assert "num_aie_columns" not in kept.moved(
            call.recording.steps[0].op, call.recording.version
        )
    assert not any(c.loses for c in times)


def test_a_version_confirmed_with_a_change_kept_no_worse_is_timed(device):
    """An MHA's query block moved, a change held no worse and not bit-identical: confirmed times it against the seed rather than holding it bit-identical, and leaves no version slower."""
    mha = MHA(num_heads=1, d=64, seq_len=128, kv_len=128)
    recording = prefill_attention_operator_recording("no_worse", mha)
    calls = [Timed(recording)]
    held = recording.steps[0].op.resolved(device).B_q
    edit = next(
        e
        for e in candidates(calls, Profile(), device)
        if isinstance(e, SetTunables)
        and e.cls is MHA
        and e.refinement is Refinement.NO_WORSE
        and e.tunables.get("B_q", held) != held
    )
    found = edit.apply(Profile())
    _, times = confirmed(found, Profile(), calls, device, lock=None, log=print)
    (time,) = times
    assert math.isfinite(time.delta_us) and not time.loses


def test_each_measurement_holds_the_npu_lock_and_leaves_it_free(tmp_path, device):
    """A check and a measurement under an ``NpuLock``: another opening of its file cannot take it while they run on the NPU, and can once they return."""
    path = tmp_path / "npu.lock"
    lock = NpuLock(path)
    calls = [Timed(_gemv_silu_mul(device, "locked"))]
    fold = _fold(calls, device)
    edited = fold.apply(Profile())
    refused = threading.Event()
    done = threading.Event()

    def watch() -> None:
        while not done.is_set():
            with open(path, "a+") as f:
                try:
                    fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    refused.set()
                else:
                    fcntl.flock(f.fileno(), fcntl.LOCK_UN)
            done.wait(0.005)

    path.touch()
    watcher = threading.Thread(target=watch)
    watcher.start()
    try:
        assert check(edited, Profile(), calls, device, fold.refinement, lock=lock).ok
        measure(edited, Profile(), calls, device, timing=PRICING, lock=lock)
    finally:
        done.set()
        watcher.join()
    assert refused.is_set()
    assert lock.depth == 0
    with open(path, "a+") as f:
        fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)


def _search_and_confirmation_on_a_busy_host(tmp: Path) -> dict:
    """``in_child``'s: search and confirmed over GEMV -> SiLU -> mul from a blank profile, timed on a busy host."""
    device = aie_utils.get_current_device()
    calls = [Timed(_gemv_silu_mul(device, "busy"))]
    first = next(candidates(calls, Profile(), device))
    found = first.apply(Profile())
    # Compiled before pinning: a compile pinned would share the busy CPU.
    for profile in (found, Profile()):
        Applied.of(calls[0], profile, device).built(device)
    ledger = Ledger(tmp)
    warned: queue.SimpleQueue[logging.LogRecord] = queue.SimpleQueue()
    logging.getLogger("iron.tune.search").addHandler(
        logging.handlers.QueueHandler(warned)
    )
    with BusyHost():
        searched = search(calls, Profile(), device, budget_s=1, ledger=ledger)
        refusals = [warned.get().getMessage() for _ in range(warned.qsize())]
        kept, times = confirmed(found, Profile(), calls, device, lock=None, log=print)
    return {
        "first": str(first),
        "refusals": refusals,
        "added": [len(additions(p, Profile())) for p in (searched, kept)],
        "ledger": len(ledger.entries()),
        "times": len(times),
    }


def test_a_timing_a_busy_host_refuses_is_no_gain_and_confirms_nothing(tmp_path, device):
    """Timed on a busy host, in a child process: measure's CPU-wait guard refuses, so search passes its first edit over without filing it as a build failure, and confirmed keeps none of what that edit adds."""
    got = in_child(
        "iron.tests.tuning.test_tuning_search_npu:"
        "_search_and_confirmation_on_a_busy_host",
        tmp_path,
    )
    refused = f"search: not priced, its timing refused: {got['first']}: "
    assert got["refusals"][0].startswith(refused)
    assert all("not priced, its timing refused" in m for m in got["refusals"])
    assert got["added"] == [0, 0]
    assert (got["ledger"], got["times"]) == (0, 0)


class _Wide(iron.Graph):
    """One 4096 by 2048 GEMV over a held weight, a decode step's batch of one."""

    def __init__(self, weight):
        self.weight = iron.param(weight)

    def body(self, x):
        return GEMV.step(self.weight, x, tile_size_input=4, num_batches=1)


def test_the_seed_codes_a_weight_only_where_it_holds_bit_identical(tmp_path, device):
    """The coded seed of one wide GEMV, timed against its plain start: whatever it keeps, no coded build was other than bit-identical (the ledger records none)."""
    rng = np.random.default_rng(0)
    graph = _Wide((rng.standard_normal((4096, 2048)) * 0.05).astype(bfloat16))

    def record(profile: Profile) -> list[Timed]:
        graph.profile = profile
        return [Timed(graph.record(x=(1, 2048)))]

    ledger = Ledger(tmp_path)
    kept = seeded(record, device, Profile(), ledger=ledger)
    assert not [e for e in ledger.entries() if e.kind == Kind.MISMATCH.value]
    assert all(c is GEMV for c, _, _, _ in kept)


def _coded_seed_on_a_busy_host(tmp: Path) -> dict:
    """``in_child``'s: the wide GEMV's coded seed, seeded once to compile its builds, then timed on a busy host."""
    device = aie_utils.get_current_device()
    rng = np.random.default_rng(0)
    graph = _Wide((rng.standard_normal((4096, 2048)) * 0.05).astype(bfloat16))

    def record(profile: Profile) -> list[Timed]:
        graph.profile = profile
        return [Timed(graph.record(x=(1, 2048)))]

    seeded(record, device, Profile(), log=lambda _: None)
    logged: list[str] = []
    with BusyHost():
        kept = seeded(record, device, Profile(), log=logged.append)
    return {"logged": logged, "plain": kept.dumps() == Profile().dumps()}


def test_a_coded_seed_a_busy_host_refuses_to_time_is_not_kept(tmp_path, device):
    """The wide GEMV's coded seed timed on a busy host, in a child process: the guard refuses it, so its coding is taken back and the tune starts plain."""
    got = in_child(
        "iron.tests.tuning.test_tuning_search_npu:_coded_seed_on_a_busy_host",
        tmp_path,
    )
    assert any("not confirmed, its timing refused" in line for line in got["logged"])
    assert got["plain"]


def _survey_on_a_busy_host(tmp: Path) -> dict:
    """``in_child``'s, on a cold cache: a search by share over one add, its round's survey timed on a busy host."""
    device = aie_utils.get_current_device()
    add = ElementwiseAdd(size=512, tile_size=64, num_aie_columns=1).resolved(device)
    warned: queue.SimpleQueue[logging.LogRecord] = queue.SimpleQueue()
    logging.getLogger("iron.tune.search").addHandler(
        logging.handlers.QueueHandler(warned)
    )
    with BusyHost():
        searched = search(
            [Timed(Recording.of_step(add))],
            Profile(),
            device,
            budget_s=5,
            by_share=True,
        )
    return {
        "warned": [warned.get().getMessage() for _ in range(warned.qsize())],
        "added": len(additions(searched, Profile())),
    }


def test_a_survey_a_busy_host_refuses_leaves_the_round_unsurveyed(tmp_path, device):
    """A search by share in a child process on a cold cache (``NPU_CACHE_HOME`` a fresh directory), its survey timed on a busy host: the round goes on unsurveyed rather than stopping the search."""
    got = in_child(
        "iron.tests.tuning.test_tuning_search_npu:_survey_on_a_busy_host",
        tmp_path,
        env={"NPU_CACHE_HOME": str(tmp_path / "cache")},
    )
    assert any("not surveyed, its timing refused" in m for m in got["warned"])
    assert got["added"] == 0


def _preflight_on_a_busy_host(tmp: Path) -> dict:
    """``in_child``'s: the pre-flight of GEMV -> SiLU -> mul, its steps timed uncached on a busy host."""
    device = aie_utils.get_current_device()
    recording = _gemv_silu_mul(device, "preflight")
    with BusyHost():
        try:
            preflight(
                lambda profile: [Timed(recording)],
                Profile(),
                device,
                timing=Timing(),
                repeats=9,
                cache=None,
                log=lambda _: None,
            )
        except SystemExit as e:
            return {"exit": str(e)}
    return {"exit": None}


def test_a_pre_flight_a_busy_host_refuses_says_so(tmp_path, device):
    """The pre-flight's step timings refused on a busy host, in a child process: it stops the tune saying the host is busy, not with the guard's traceback."""
    got = in_child(
        "iron.tests.tuning.test_tuning_search_npu:_preflight_on_a_busy_host",
        tmp_path,
    )
    assert "host busy" in got["exit"] and "retry when quieter" in got["exit"]


def _round_one_on_a_cold_cache(tmp: Path) -> dict:
    """``in_child``'s, on a cold cache: GEMV -> SiLU -> mul searched by share under a budget, what round 1 priced."""
    device = aie_utils.get_current_device()
    priced: queue.SimpleQueue[logging.LogRecord] = queue.SimpleQueue()
    searching = logging.getLogger("iron.tune.search")
    searching.setLevel(logging.INFO)
    searching.addHandler(logging.handlers.QueueHandler(priced))
    search(
        [Timed(_gemv_silu_mul(device, "cold"))],
        Profile(),
        device,
        budget_s=150,
        by_share=True,
    )
    lines = [priced.get().getMessage() for _ in range(priced.qsize())]
    end = next(k for k, m in enumerate(lines) if m.startswith("search: round 1 "))
    return {
        "priced": [
            m.split(" for ", 1)[1].split("(", 1)[0]
            + (" " + m.split("root=", 1)[1].split("(", 1)[0] if "root=" in m else "")
            for m in lines[:end]
            if m.startswith("search: ") and m.split(" ")[1][:1].isdigit()
        ]
    }


def test_a_round_on_a_cold_cache_prices_a_composition_within_its_budget(
    tmp_path, device
):
    """GEMV -> SiLU -> mul searched by share in a child process on a cold cache (``NPU_CACHE_HOME`` a fresh directory), 150 s budgeted: round 1 times shapes' settings alone for its share of the budget, the shapes it does not reach left to the next round, and prices a region or a configuration."""
    got = in_child(
        "iron.tests.tuning.test_tuning_search_npu:_round_one_on_a_cold_cache",
        tmp_path,
        env={"NPU_CACHE_HOME": str(tmp_path / "cache")},
        timeout_s=480,
    )
    assert any(
        p in ("AddEntry Region", "AddEntry Configuration") or p.startswith("AddEntries")
        for p in got["priced"]
    ), got
