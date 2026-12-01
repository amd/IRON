# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Tune a model's profile on this NPU.

``python -m iron.lm.tune <application>`` codes its calls' weights where
that gains (``iron.tune.plan.seeded``), searches their compositions from
there (``iron.tune.search.search``) and rewrites ``profiles/<device>.json``
with the fastest profile found that its battery holds bit-identical;
review and commit the change with ``git diff``.
"""

import argparse
import dataclasses
import functools
import json
import logging
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from aie.iron.device import Device

from iron.common.declare import Profile
from iron.common.declare.composition import (
    Binding,
    Entry,
    Refinement,
    Scope,
    StateLayout,
    Substitution,
    Variants,
    Version,
)
from iron.common.graph.record import version_key
from iron.common.image.packaging import require_device
from iron.operators import CATALOG
from iron.operators.sample import Sample
from iron.tune.autotune import Point, Shape, Timed
from iron.tune.cli import preflight
from iron.tune.failures import Ledger
from iron.tune.fusions import NotBitIdentical
from iron.tune.measure import (
    RESERVE_SHARE,
    Cache,
    CheckTooLong,
    CpuWaitRefused,
    NpuLock,
    Timing,
    pmode,
)
from iron.tune.plan import seeded
from iron.tune.search import (
    PRICING,
    CallTime,
    built_alike,
    check,
    measure,
    partition,
    search,
)

from .causal import CausalLM
from .cli import application_model, config_argument, parse_args, sampling_arguments
from .generation import Sampler
from .validate import no_worse, validate

VERSIONS = ("decode", "prompt")


def contexts(low: int, high: int, count: int, unit: int) -> list[tuple[float, int]]:
    """Return ``count`` contexts from ``low`` to ``high``, each weighted, ascending.

    Every doubling counts alike: the span splits into ``count`` bands of equal
    log-width (small, medium and large for three), each timed at its geometric
    centre rounded to a multiple of ``unit`` and weighted by its share, so the
    weights sum to 1. Bands that round to one context share it.
    """
    found: dict[int, float] = {}
    for k in range(count):
        centre = low * (high / low) ** ((k + 0.5) / count)
        c = min(high, max(low, unit * max(1, round(centre / unit))))
        found[c] = found.get(c, 0.0) + 1 / count
    return [(w, c) for c, w in sorted(found.items())]


def arguments(parser: argparse.ArgumentParser) -> None:
    """Add the flags a decoder's ``calls`` follow from.

    The checkpoint whose header gives the weights' shapes, the contexts
    attention over the cache is timed at, and the sampling Sample is
    timed at.
    """
    parser.add_argument(
        "--checkpoint",
        type=Path,
        required=True,
        help="the checkpoint directory, as Model.load takes it, whose weights "
        "the calls are recorded on",
    )
    parser.add_argument(
        "--position",
        type=int,
        default=256,
        help="the decode position the decode step's designs are timed at: "
        "what their per-call values follow from (default: 256)",
    )
    parser.add_argument(
        "--token",
        type=int,
        default=0,
        help="the token the step embeds (default: 0)",
    )
    parser.add_argument(
        "--context",
        type=int,
        default=None,
        help="the longest context a design whose work follows it is timed "
        "at, a multiple of the prompt chunk (default: the model's max_seq_len)",
    )
    parser.add_argument(
        "--points",
        type=int,
        default=3,
        help="how many contexts, every doubling up to --context counting alike, "
        "it is timed at: small, medium and large by default; their cost grows "
        "with it (default: 3)",
    )
    parser.add_argument(
        "--versions",
        nargs="+",
        choices=VERSIONS,
        default=list(VERSIONS),
        help="the versions whose calls are tuned; a profile entry only the "
        "others' shapes match is kept as it is (default: both)",
    )
    sampling_arguments(parser)
    config_argument(parser)


def calls(
    model: CausalLM,
    position: int,
    token: int,
    context: int,
    points: int,
    sampler: Sampler,
    sibling: CausalLM | None = None,
    versions: Sequence[str] = VERSIONS,
) -> list[Timed]:
    """Return the calls a decoder's designs are timed in.

    The decode step and the prompt chunk, each over ``contexts`` up to ``context``,
    ``points`` of them with every doubling counting alike (the decode step's from
    ``position``, the prompt chunk's from one chunk), and Sample on the draw rows
    ``sampler`` gives. Each names every version of ``model`` (``Timed.versions``),
    those ``versions`` leaves out too.

    Args:
        model: The decoder whose versions are timed.
        position: The decode position its designs are timed at; the decode
            step's shortest context is the one past it.
        token: The token the step embeds.
        context: The longest context a design whose work follows it is timed at.
        points: How many contexts up to ``context`` it is timed at.
        sampler: The sampling Sample is timed at.
        sibling: ``model`` at another ``max_seq_len``: a dimension whose
            value differs between their recordings is one a host's fitted
            context sizes (``Timed.varying``).
        versions: Which of ``VERSIONS`` to time.
    """
    L, C = model.config.max_seq_len, model.config.prefill_chunk
    decode_shapes, prompt_shapes = model.shapes()
    planned = [
        (
            "decode",
            decode_shapes,
            dict(position=position, token=token),
            [
                Point(w, dict(position=c - 1, token=token))
                for w, c in contexts(position + 1, context, points, 1)
            ],
        ),
        (
            "prompt",
            prompt_shapes,
            dict(
                position=C - 1,
                token=token,
                start=0,
                rows=C,
                rope_start=model.rope_row(C, 0),
            ),
            [
                Point(
                    w,
                    dict(
                        position=c - 1,
                        token=token,
                        start=c - C,
                        rows=C,
                        rope_start=model.rope_row(c, c - C),
                    ),
                )
                for w, c in contexts(C, context, points, C)
            ],
        ),
    ]
    every = frozenset(version_key(s) for s in model.shapes())
    out = []
    for label, shapes, values, timed in planned:
        if label not in versions:
            continue
        recording = model.record(**shapes)
        # Sample's work follows its draw row's temperature and top-k: measure
        # it at the rows generation writes, not at random words.
        [k_max] = {s.op.k_max for s in recording.steps if isinstance(s.op, Sample)}
        _, draws = recording.states[id(model.draws)]
        rows = sampler.rows(L, k_max)
        varying: dict[Any, frozenset[str]] = {}
        if sibling is not None:
            other = sibling.record(**shapes)
            assert len(other.steps) == len(recording.steps), "context sizes no step"
            for step, twin in zip(recording.steps, other.steps):
                here, there = Shape(step.op.resolved()), Shape(twin.op.resolved())
                moved = {n for n, v in here.dims.items() if there.dims.get(n) != v}
                varying[here.key] = varying.get(here.key, frozenset()) | moved
        out.append(Timed(recording, values, {draws.name: rows}, timed, varying, every))
    return out


def tune_parser(name: str, model: Any) -> argparse.ArgumentParser:
    """Return the command line that tunes ``name``'s profile.

    The flags ``model``'s calls follow from (``tune_arguments``), where the
    tune starts and writes, its budget, how each edit is timed, and what it
    holds, locks and records.
    """
    out = argparse.ArgumentParser(description=f"Tune {name}'s profile")
    if model.profile is None:
        out.error(f"{name} has no profiles directory to tune into")
    model.tune_arguments(out)
    out.add_argument(
        "--profiles",
        type=Path,
        default=Path(model.profile),
        help="the profiles directory whose <device>.json the calls are "
        "recorded under and the tune starts from and rewrites; a copy of the "
        "model's own tunes from it without touching it (default: the "
        "model's own)",
    )
    start = out.add_mutually_exclusive_group()
    start.add_argument(
        "--blank",
        action="store_true",
        help="start from no profile, the calls recorded under none; what "
        "<device>.json holds for other graphs and versions is kept",
    )
    start.add_argument(
        "--resume",
        action="store_true",
        help="start from <device>.found.json, what an earlier tune found, held "
        "to the profile that tune began from (<device>.found.start.json)",
    )
    out.add_argument(
        "--budget",
        type=float,
        metavar="SECONDS",
        help="the tune's wall-clock time: the search prices edits until "
        f"{100 * RESERVE_SHARE:.0f}%% of it is left, kept to check and validate "
        "what it found (default: no limit)",
    )
    out.add_argument(
        "--rounds",
        type=int,
        default=PRICING.rounds,
        help="interleaved rounds each edit is timed in against what it joins "
        "(default: %(default)s)",
    )
    out.add_argument(
        "--calls",
        type=int,
        default=PRICING.calls,
        help="runs a round (default: %(default)s)",
    )
    out.add_argument(
        "--hold",
        action="append",
        default=[],
        choices=sorted(CATALOG),
        metavar="OPERATOR",
        help="an operator class whose shapes' tunables the search leaves as the "
        "profile gives them (repeatable), as while its design is still changing",
    )
    out.add_argument(
        "--npu-lock",
        type=Path,
        metavar="PATH",
        help="flock PATH around each run on the NPU, so another process taking "
        "the same lock never dispatches while this one's images are loaded "
        "(default: no lock); never one a wrapper of this process already holds",
    )
    out.add_argument(
        "--record-failures",
        action="store_true",
        help="keep each edit that does not build, hangs or builds wrong in this "
        "machine's ledger, with its profile (python -m iron.tune.failures lists "
        "and rechecks them)",
    )
    return out


def lines(profile: Profile) -> set[str]:
    """Return ``profile``'s choices, one line each, for a report's diff.

    Its shape entries, then each composition entry, schedule, set of
    variants, binding, state layout and substitution.
    """
    out = {
        f"tunables {cls.__name__} {json.dumps(dims, default=str, sort_keys=True)} "
        f"{json.dumps(tunables, default=str, sort_keys=True)}"
        + ("" if scope.versions is None else f" in {sorted(scope.versions)}")
        for cls, dims, tunables, scope in profile
    }
    return out | {
        repr(choice)
        for choice in (
            *profile.entries(),
            *profile.schedules(),
            *profile.variants(),
            *profile.bindings(),
            *profile.state_layouts(),
            *profile.substitutions(),
        )
    }


# What a tune adds to its seed: a composition entry, a shape entry, or a
# choice beside them that a graph's versions scope.
Addition = (
    Entry
    | tuple[type, dict[str, Any], dict[str, Any], Scope]
    | Substitution
    | Variants
    | Binding
    | StateLayout
)


def additions(found: Profile, seed: Profile) -> list[Addition]:
    """Return what ``found`` adds to ``seed``: each shape entry it holds that ``seed`` does not, then each composition entry (not one of ``seed``'s excepted from some versions, ``scoped_to``), then each substitution, set of variants, binding and state layout, each in ``found``'s order."""
    held = list(seed)
    own = [
        (e.root, dataclasses.replace(e.scope, except_versions=None))
        for e in seed.entries()
    ]
    return [
        *(e for e in found if e not in held),
        *(
            e
            for e in found.entries()
            if (e.root, dataclasses.replace(e.scope, except_versions=None)) not in own
        ),
        *(c for c in found.substitutions() if c not in seed.substitutions()),
        *(c for c in found.variants() if c not in seed.variants()),
        *(c for c in found.bindings() if c not in seed.bindings()),
        *(c for c in found.state_layouts() if c not in seed.state_layouts()),
    ]


def given_up(
    found: Profile,
    seed: Profile,
    addition: Addition,
    kept: frozenset[Version],
    every: frozenset[Version],
) -> Profile:
    """Return ``found`` with ``addition`` (one of ``additions``) applying in ``kept`` alone of where it applied.

    Where it applied is its scope's versions, ``every`` where it names
    none; none left removes it. A state layout is one in every version
    touching its buffer: given up in one, it is given up in all. Each
    entry of ``seed``'s that ``found`` lacks (one the addition replaced or
    displaced) naming a step the addition names applies again where the
    addition does not, as ``seed`` gave it; a choice of ``seed``'s scoped
    to no versions for the same shape, values, value or buffer, which
    ``scoped_to`` keeps, gives way to the addition where the addition
    applies (``Profile.for_version``) and applies elsewhere. A
    shape entry ``seed`` holds at the same dims and scope keeps its own
    tunables as they were, and those the addition changes apply in what is
    left.
    """
    out = found.copy()
    if isinstance(addition, (Substitution, Variants, Binding, StateLayout)):
        span = addition.versions or every
        left = span & kept
        if isinstance(addition, StateLayout) and left != span:
            left = frozenset()
        if left == addition.versions:
            return out
        remove, add = next(
            (r, a)
            for kind, r, a in (
                (Substitution, out.remove_substitution, out.add_substitution),
                (Variants, out.remove_variants, out.add_variants),
                (Binding, out.remove_binding, out.add_binding),
                (StateLayout, out.remove_state_layout, out.add_state_layout),
            )
            if isinstance(addition, kind)
        )
        remove(addition)
        if left:
            add(dataclasses.replace(addition, versions=left))
        return out
    if isinstance(addition, Entry):
        scope = addition.scope
        left = (scope.versions or every) & kept
        if left != scope.versions:
            if not left:
                out.remove_entry(addition)
            else:
                out.replace_entry(
                    addition,
                    dataclasses.replace(
                        addition, scope=dataclasses.replace(scope, versions=left)
                    ),
                )
        away = every - left
        for held in seed.entries():
            if held in found.entries() or not any(
                m.cls is n.cls
                and (Profile.matches(m.dims, n.dims) or Profile.matches(n.dims, m.dims))
                for m in addition.root.steps()
                for n in held.root.steps()
            ):
                continue
            back = (held.scope.versions or every) & away
            # The seed's own excepted where the tune priced it away, back for
            # another addition, or the addition itself where it differs from
            # it in its versions alone.
            restored = next(
                (
                    e
                    for e in out.entries()
                    if e.root == held.root
                    and dataclasses.replace(
                        e.scope, versions=None, except_versions=None
                    )
                    == dataclasses.replace(
                        held.scope, versions=None, except_versions=None
                    )
                ),
                None,
            )
            if restored is None:
                if back:
                    out.add_entry(
                        dataclasses.replace(
                            held, scope=dataclasses.replace(held.scope, versions=back)
                        )
                    )
                continue
            scope = restored.scope
            if scope.versions != held.scope.versions:
                widened = (scope.versions or every) | back
                scope = dataclasses.replace(
                    scope, versions=None if widened >= every else widened
                )
            excepted = (scope.except_versions or frozenset()) - away
            out.replace_entry(
                restored,
                dataclasses.replace(
                    restored,
                    scope=dataclasses.replace(scope, except_versions=excepted or None),
                ),
            )
        return out
    cls, dims, tunables, scope = addition
    left = (scope.versions or every) & kept
    if left == scope.versions:
        return out
    given = next(
        (
            t
            for c, d, t, at in seed
            if c is cls
            and at == scope
            and d.keys() == dims.keys()
            and Profile.matches(d, dims)
        ),
        {},
    )
    out.remove(cls, dims, scope)
    if given:
        out.add(cls, scope, **dims, **given)
    changed = {n: v for n, v in tunables.items() if given.get(n) != v}
    if left and changed:
        out.put(cls, Scope(versions=left), **dims, **changed)
    return out


def scoped_to(
    found: Profile,
    seed: Profile,
    versions: frozenset[Version],
    every: frozenset[Version],
) -> Profile:
    """Return what a tune of one graph found, as a profile other graphs share: what it adds to ``seed`` applying in ``versions`` alone, ahead of ``seed``'s own entries.

    ``every`` is the tuned graph's versions. Each composition entry
    ``found`` adds is scoped to ``versions`` and put first, so in those
    versions it builds the steps it names (the first entry naming a step
    builds it) and elsewhere it is inert. Each of ``seed``'s composition
    entries is kept, one ``found`` replaced or displaced (merged, narrowed
    in its scope, or pruned by a take) applying in every version but
    ``versions`` (``Scope.except_versions``): another graph still builds
    it, and this one builds what the search priced. A shape setting
    ``found`` changes applies in ``versions``, outranking ``seed``'s at the
    same dims there, which keeps its own tunables (``given_up``). A
    substitution, set of variants or binding ``found`` adds applies in
    ``versions``, a state layout in ``every`` (one in every version that
    touches its buffer), each in place of ``seed``'s for the same shape,
    values, value or buffer there (``Profile.for_version``); ``seed``'s are
    kept as its entries are. Another graph then builds what ``seed`` gave
    it, and a version giving an addition up builds what ``seed`` gives it.
    """
    out = found.copy()
    for addition in additions(found, seed):
        if isinstance(addition, tuple):
            out = given_up(out, seed, addition, versions, every)
    added = [
        dataclasses.replace(e, scope=dataclasses.replace(e.scope, versions=left))
        for e in found.entries()
        if e not in seed.entries()
        and (left := (e.scope.versions or versions) & versions)
    ]
    kept = []
    for e in seed.entries():
        if e in found.entries():
            kept.append(e)
            continue
        # Replaced or displaced where the tune priced it: none of it there.
        excepted = (e.scope.except_versions or frozenset()) | versions
        if e.scope.versions is None or not e.scope.versions <= excepted:
            kept.append(
                dataclasses.replace(
                    e, scope=dataclasses.replace(e.scope, except_versions=excepted)
                )
            )
    for entry in out.entries():
        out.remove_entry(entry)
    for entry in (*added, *kept):
        out.add_entry(entry)
    # A state layout is one in every version touching its buffer: the graph's.
    for held, own, remove, add, span in (
        (
            found.substitutions(),
            seed.substitutions(),
            out.remove_substitution,
            out.add_substitution,
            versions,
        ),
        (
            found.variants(),
            seed.variants(),
            out.remove_variants,
            out.add_variants,
            versions,
        ),
        (
            found.bindings(),
            seed.bindings(),
            out.remove_binding,
            out.add_binding,
            versions,
        ),
        (
            found.state_layouts(),
            seed.state_layouts(),
            out.remove_state_layout,
            out.add_state_layout,
            every,
        ),
    ):
        for choice in held:
            remove(choice)
        for choice in (
            *(
                dataclasses.replace(c, versions=left)
                for c in held
                if c not in own and (left := (c.versions or span) & span)
            ),
            *(
                c
                for c in own
                if c in held or c.versions is None or not c.versions <= every
            ),
        ):
            add(choice)
    return out


def confirmed(
    found: Profile,
    seed: Profile,
    calls: Sequence[Timed],
    dev: Device,
    *,
    lock: NpuLock | None,
    log: Callable[[str], None],
) -> tuple[Profile, tuple[CallTime, ...]]:
    """Return ``found`` with what makes a version slower end to end given up in that version, and each call's time against ``seed`` then.

    Each call timed against ``seed`` at every point (``measure``), its
    outputs held by the search's checks and the battery, not here: a change
    kept no worse is not bit-identical. In a version slower beyond the
    noise, ``found``'s ``additions``, the last first, give that version up
    (``given_up``) one at a time, each that changes how it builds timed
    there again, until it is no slower or none is left. The other versions
    keep them, as the staged tuner confirmed what it took version by
    version (``confirm_fusions``). A timing the host refuses
    (``CpuWaitRefused``, ``CheckTooLong``) confirms nothing, as there: the
    first refused, none of what ``found`` adds is kept; one after a
    give-up, the version is held slower still.
    """
    every = frozenset().union(*({c.recording.version, *c.versions} for c in calls))
    timing = Timing(rounds=3, calls=10)
    try:
        final = list(
            measure(
                partition(found, calls, dev)[0],
                partition(seed, calls, dev)[0],
                calls,
                dev,
                timing=timing,
                refinement=Refinement.NO_WORSE,
                lock=lock,
            ).calls
        )
    except (CpuWaitRefused, CheckTooLong) as e:
        log(f"not confirmed, its timing refused, so none of what it added: {e}")
        for addition in reversed(additions(found, seed)):
            found = given_up(found, seed, addition, frozenset(), every)
        return found, ()
    for version in dict.fromkeys(c.version for c in final if c.loses):
        at = [k for k, c in enumerate(calls) if c.recording.version == version]
        mine = [calls[k] for k in at]
        for addition in reversed(additions(found, seed)):
            without = given_up(found, seed, addition, every - {version}, every)
            if built_alike(
                partition(without, mine, dev)[0],
                partition(found, mine, dev)[0],
                mine,
                dev,
            ):
                continue
            found = without
            log(f"given up where it is slower: {addition}")
            try:
                again = measure(
                    partition(found, mine, dev)[0],
                    partition(seed, mine, dev)[0],
                    mine,
                    dev,
                    timing=timing,
                    refinement=Refinement.NO_WORSE,
                    lock=lock,
                ).calls
            except (CpuWaitRefused, CheckTooLong) as e:
                log(f"its timing refused, held slower still: {e}")
                continue
            for k, c in zip(at, again, strict=True):
                final[k] = c
            if not any(c.loses for c in again):
                break
    return found, tuple(final)


def starts(
    args: argparse.Namespace,
    found_path: Path,
    shipped: Profile,
    record: Callable[[Profile], list[Timed]],
    dev: Device,
) -> tuple[Profile, Profile]:
    """Return the profile a tune searches from and the one it is validated against.

    ``shipped`` (``<device>.json``) by default; under ``--blank``, what it
    holds for the graphs and versions these calls never run
    (``partition``). Either is both, written beside the progress
    (``<device>.found.start.json``) as what the tune began from. Under
    ``--resume``, the search starts from the progress (``found_path``),
    validated against the start the tune it resumes wrote.

    Args:
        args: The command line (``tune_parser``).
        found_path: Where the tune writes its progress.
        shipped: The profile ``<device>.json`` holds.
        record: Records the calls under a profile (``tune_calls``).
        dev: The device.

    Raises:
        FileNotFoundError: Resuming, there is no progress or no start beside
            it.
    """
    began = found_path.with_suffix(".start.json")
    if args.resume:
        return Profile.load(found_path), Profile.load(began)
    start = partition(shipped, record(Profile()), dev)[1] if args.blank else shipped
    began.parent.mkdir(parents=True, exist_ok=True)
    start.save(began)
    return start, start


def main(name: str, model: Any, argv: Sequence[str] | None = None) -> None:
    """Run the command line that tunes ``name``'s profile.

    From ``<device>.json`` in its profiles directory (``--profiles``), no
    profile (``--blank``) or what an earlier tune found (``--resume``), once
    the host passes the pre-flight (``preflight``): the calls ``model``
    plans (``tune_calls``) are coded where that gains (``seeded``) and
    searched from there (``search``, its shapes' settings by share of the
    calls' time, costliest first) until ``--budget`` has
    ``RESERVE_SHARE`` left, writing what it has kept to
    ``<device>.found.json`` after each take, which ``--resume`` starts from
    should the tune stop (an edit that timed the device out is kept in
    ``<device>.found.hung.json``, never priced again, and stops the tune);
    an entry or shape setting it adds applies in the versions it searched
    alone (``--versions``), ahead of the profile's own entries, which another
    graph sharing the profile builds as it was (``scoped_to``). What it keeps
    is timed against the seed at every point of every call, and in a
    version slower with it, given up there, the last of what it adds first
    (``confirmed``). It is written to ``<device>.found.json``, then replaces ``<device>.json`` once the
    model's battery (``validate``) holds it bit-identical to the profile the
    tune began from (``starts``; a resumed tune's, the one the tune it
    resumes began from), or, where it kept a change held no worse
    (``Refinement.NO_WORSE``), no worse than that profile (``no_worse``): a
    decoder's accuracy against its golden, another model's outputs against
    each version's reference; ``<device>.report.txt`` (and ``.json``) says
    what it added to and dropped from ``<device>.json`` and each version's
    time.

    Raises:
        NotBitIdentical: The battery holds what the search found neither
            bit-identical nor, where it is held no worse, no worse;
            ``<device>.json`` stays as it was.
    """
    command = tune_parser(name, model)
    args = parse_args(command, argv)
    log = functools.partial(print, flush=True)
    # The search logs each edit it prices: hours long, and usually redirected.
    # Its own handler, for this tune alone: basicConfig does nothing where a
    # test set the root's.
    iron_log = logging.getLogger("iron")
    handler = logging.StreamHandler()
    # Timed, so a tune's log says where its hours went.
    handler.setFormatter(logging.Formatter("%(asctime)s " + logging.BASIC_FORMAT))
    iron_log.addHandler(handler)
    try:
        logging.getLogger("iron.tune.search").setLevel(logging.INFO)
        dev = require_device()
        path = args.profiles / f"{dev.name}.json"
        found_path = path.with_suffix(".found.json")
        shipped = Profile.load(path) if path.exists() else Profile()
        lock = None if args.npu_lock is None else NpuLock(args.npu_lock)

        def record(profile: Profile) -> list[Timed]:
            return model.tune_calls(command, args, profile)

        try:
            start, origin = starts(args, found_path, shipped, record, dev)
        except FileNotFoundError as e:
            command.error(
                f"--resume: no {e.filename}, which the tune it resumes writes as it begins"
            )

        log(f"power mode: {pmode()}")
        preflight(
            record,
            start,
            dev,
            timing=Timing(),
            repeats=9,
            cache=Cache.here(),
            log=log,
            lock=lock,
        )
        begun = time.perf_counter()
        ledger = Ledger() if args.record_failures else None
        seed = seeded(record, dev, start, lock=lock, log=log, ledger=ledger)
        calls = record(seed)
        left = (
            None
            if args.budget is None
            else (1 - RESERVE_SHARE) * args.budget - (time.perf_counter() - begun)
        )
        found = search(
            calls,
            seed,
            dev,
            budget_s=None if left is None else max(left, 0.0),
            timing=Timing(rounds=args.rounds, calls=args.calls),
            hold=frozenset(CATALOG[n] for n in args.hold),
            lock=lock,
            ledger=ledger,
            progress=found_path,
            by_share=True,
            hung=found_path.with_suffix(".hung.json"),
        )
        final: tuple[CallTime, ...] = ()
        # What it adds to where it began (a resumed tune's earlier progress too,
        # though this run keeps nothing more) applies in the versions it priced
        # alone, ahead of the start's entries, which other graphs keep.
        searched = frozenset(c.recording.version for c in calls)
        every = frozenset().union(searched, *(c.versions for c in calls))
        scoped = scoped_to(found, origin, searched, every)
        if found is not seed:
            scoped, final = confirmed(scoped, seed, calls, dev, lock=lock, log=log)
            for c in final:
                log(f"against the seed: {c}")
        found = scoped
        path.parent.mkdir(parents=True, exist_ok=True)
        found.save(found_path)
        log(f"wrote {found_path}")
        report = {
            "profile": str(path),
            "start": "blank" if args.blank else "resumed" if args.resume else "shipped",
            "added": sorted(lines(found) - lines(shipped)),
            "dropped": sorted(lines(shipped) - lines(found)),
            "against the seed": [repr(c) for c in final],
            "seconds": time.perf_counter() - begun,
            "budget": args.budget,
        }
        if found.dumps() == shipped.dumps():
            log(f"the tune kept nothing new; {path} stays as it was")
        elif found.dumps() == origin.dumps():
            log(f"the tune kept nothing beyond its start; {path} stays as it was")
        else:
            battery = validate(
                model,
                args.checkpoint,
                found,
                origin,
                config=dict(args.config),
                exact=False,
            )
            report["validate"] = battery
            if not battery["bit_identical"]:
                # A change kept as bit-identical stays so; one kept no worse is
                # held no worse than the start on real weights.
                ran = partition(found, calls, dev)[0], partition(seed, calls, dev)[0]
                exact = check(*ran, calls, dev, Refinement.EXACT, lock=lock).ok
                if (
                    exact
                    or not check(*ran, calls, dev, Refinement.NO_WORSE, lock=lock).ok
                    or not no_worse(battery)
                ):
                    raise NotBitIdentical(
                        f"{name}: the tuned profile is not bit-identical to its "
                        f"start's"
                        + ("" if exact else ", nor no worse than it")
                        + f"; it stays in {found_path}"
                    )
                report["held"] = "no worse"
            found.save(path)
            log(f"wrote {path}")
        path.with_suffix(".report.json").write_text(
            json.dumps(report, indent=2, default=str) + "\n"
        )
        path.with_suffix(".report.txt").write_text(
            "\n".join(
                [f"tune of {path}, from the {report['start']} profile", "", "added:"]
                + [f"  {line}" for line in report["added"]]
                + ["dropped:"]
                + [f"  {line}" for line in report["dropped"]]
                + ["against the seed, each version:"]
                + [f"  {line}" for line in report["against the seed"]]
                + [f"{report['seconds']:.0f} s, budget {report['budget']}"]
            )
            + "\n"
        )
        log(f"wrote {path.with_suffix('.report.txt')}")
    finally:
        iron_log.removeHandler(handler)


def cli() -> None:
    """``python -m iron.lm.tune <application>``: tune ``<application>``'s profile.

    Tunes with ``main``, its model found by ``application_model``;
    ``--help`` after ``<application>`` lists the rest of its flags.
    """
    # No -h here: an unresolved --help passes through to main's parser,
    # which knows application's own flags.
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument(
        "application",
        help="dotted under iron.applications (e.g. llama, embedding_gemma2); "
        "the model its package exports is tuned",
    )
    args, rest = parser.parse_known_args()
    try:
        model = application_model(args.application)
    except ValueError as e:
        parser.error(str(e))
    main(args.application, model, rest)


if __name__ == "__main__":
    cli()
