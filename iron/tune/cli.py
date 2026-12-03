# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Tuning on this NPU from the command line.

A model's profile is tuned by a module built on this one: it adds the
arguments its calls follow from and ``graph_arguments``, records the calls
(``autotune.Timed``) and passes them to ``tune`` with its profiles'
directory, whose ``<device>.json`` it rewrites, and its battery. An
application's is ``python -m iron.tune <application>`` (``iron.tune.__main__``).

One operator is timed at every setting it tunes to by this module's own
command line, its fields as a profile entry names them, and its call alone
(``Recording.of_step``) is then searched as a model's are
(``search.search``), the profile it keeps printed (and written with
``--out``):

```bash
python -m iron.tune.cli GEMV M=2048 K=8192
python -m iron.tune.cli Softmax rows=32 cols=2048 --value valid_cols=1500
```

Run with XRT sourced and the NPU otherwise idle.
"""

import argparse
import dataclasses
import functools
import json
import logging
import math
import time
from collections import Counter
from collections.abc import Callable, Hashable, Mapping, Sequence
from pathlib import Path
from typing import Any

import aie.utils as aie_utils
from aie.iron.device import Device, from_name
from aie.utils.benchmark import other_npu_users

from iron import operators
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
from iron.common.graph.record import Recording
from iron.common.image.packaging import require_device

from .autotune import Point, Shape, Timed, kernel_cycles, time_shape
from .ddr import Ceiling, step_bytes
from .failures import Ledger
from .fusions import NotBitIdentical
from .measure import (
    CPU_WAIT_TRIES,
    RESERVE_SHARE,
    SPENT,
    WATCHDOG,
    WATCHDOG_HEADROOM,
    Cache,
    CheckTooLong,
    CpuWaitRefused,
    NpuLock,
    Spent,
    Timing,
    pmode,
    watchdog_s,
)
from .measure import measure as measure_alone
from .pace import Pace
from .plan import seeded
from .search import (
    PRICING,
    CallTime,
    Edit,
    Headroom,
    Tally,
    built_alike,
    candidates,
    check,
    kind_of,
    measure,
    partition,
    search,
)
from .survey import step_points


def parser(description: str) -> argparse.ArgumentParser:
    """Build the arguments every tuning takes: how each setting is timed."""
    p = argparse.ArgumentParser(description=description)
    p.add_argument("--rounds", type=int, default=Timing.rounds)
    p.add_argument("--calls", type=int, default=Timing.calls)
    p.add_argument(
        "--cutoff",
        type=float,
        default=Timing.cutoff,
        help="a setting this many times the fastest's run time is timed no "
        f"further after --settle rounds; inf times every round (default: "
        f"{Timing.cutoff})",
    )
    p.add_argument("--settle", type=int, default=Timing.settle)
    p.add_argument(
        "--first-cutoff",
        type=float,
        default=Timing.first_cutoff,
        help="a setting whose step takes this many times the fastest's in the "
        f"first round, the fastest at least {Timing.first_floor_us:.0f} us, is "
        f"timed no further; inf times it on (default: {Timing.first_cutoff})",
    )
    p.add_argument(
        "--repeats",
        type=int,
        default=9,
        help="steps per long run; a step's time is the long run's excess over "
        "a run of one, per extra step (default: 9)",
    )
    p.add_argument(
        "--remeasure",
        action="store_true",
        help="time settings the cache already holds again",
    )
    p.add_argument(
        "--hold",
        action="append",
        default=[],
        choices=sorted(operators.CATALOG),
        metavar="OPERATOR",
        help="an operator class whose shapes the tunable search leaves at the "
        "profile's settings (repeatable), as while its design is still changing",
    )
    p.add_argument(
        "--budget",
        type=float,
        metavar="SECONDS",
        help="the tune's wall-clock time: past the first round of each search, "
        "a search stops once the time left is under the share kept back to "
        "finish (measure.RESERVE_SHARE), keeping what it found, which the tune "
        "then checks, verifies and validates (default: no limit)",
    )
    p.add_argument(
        "--record-failures",
        action="store_true",
        help="keep each failure tuning hits (a compiler crash, a build, a "
        "hang, a version not bit-identical) in this machine's ledger, with "
        "a repro (python -m iron.tune.failures lists and rechecks them)",
    )
    p.add_argument(
        "--npu-lock",
        type=NpuLock,
        metavar="PATH",
        help="flock PATH around each measurement, so another process taking "
        "the same lock never dispatches while this one's images are loaded "
        "(default: no lock); never one a wrapper of this process already holds",
    )
    return p


def graph_arguments(parser: argparse.ArgumentParser, profiles: Path) -> None:
    """Add the flags a graph's tune (``tune``) takes.

    Where it starts and writes (``profiles`` by default), its budget, how
    each edit is timed, and what it holds, locks and records.
    """
    parser.add_argument(
        "--profiles",
        type=Path,
        default=profiles,
        help="the profiles directory whose <device>.json the calls are "
        "recorded under and the tune starts from and rewrites; a copy of the "
        "graph's own tunes from it without touching it (default: %(default)s)",
    )
    start = parser.add_mutually_exclusive_group()
    start.add_argument(
        "--blank",
        action="store_true",
        help="start from no profile, the calls recorded under none; what "
        "<device>.json holds for other graphs and versions is kept",
    )
    parser.add_argument(
        "--dry-run",
        choices=("npu1", "npu2"),
        metavar="DEVICE",
        help="log what the tune's first round would take on DEVICE (npu1 or "
        "npu2), from the edits it proposes and the seconds earlier tunes took "
        "over each kind (the pace records under $NPU_CACHE_HOME/iron/pace), "
        "using no NPU and building, timing and writing nothing; run it with "
        "XRT sourced, as the tune runs, or the step times it caches are not "
        "found",
    )
    start.add_argument(
        "--resume",
        action="store_true",
        help="start from <device>.found.json, what an earlier tune found, held "
        "to the profile that tune began from (<device>.found.start.json)",
    )
    parser.add_argument(
        "--budget",
        type=float,
        metavar="SECONDS",
        help="the tune's wall-clock time: the search prices edits until "
        f"{100 * RESERVE_SHARE:.0f}%% of it is left, kept to check and validate "
        "what it found (default: no limit)",
    )
    parser.add_argument(
        "--rounds",
        type=int,
        default=PRICING.rounds,
        help="interleaved rounds each edit is timed in against what it joins "
        "(default: %(default)s)",
    )
    parser.add_argument(
        "--calls",
        type=int,
        default=PRICING.calls,
        help="runs a round (default: %(default)s)",
    )
    parser.add_argument(
        "--hold",
        action="append",
        default=[],
        choices=sorted(operators.CATALOG),
        metavar="OPERATOR",
        help="an operator class whose shapes' tunables the search leaves as the "
        "profile gives them (repeatable), as while its design is still changing",
    )
    parser.add_argument(
        "--npu-lock",
        type=Path,
        metavar="PATH",
        help="flock PATH around each run on the NPU, so another process taking "
        "the same lock never dispatches while this one's images are loaded "
        "(default: no lock); never one a wrapper of this process already holds",
    )
    parser.add_argument(
        "--record-failures",
        action="store_true",
        help="keep each edit that does not build, hangs or builds wrong in this "
        "machine's ledger, with its profile (python -m iron.tune.failures lists "
        "and rechecks them)",
    )


def _timing(args: argparse.Namespace) -> dict:
    return dict(
        timing=Timing(
            args.rounds, args.calls, args.settle, args.cutoff, args.first_cutoff
        ),
        repeats=args.repeats,
        cache=Cache.here(),
        remeasure=args.remeasure,
        lock=args.npu_lock,
        # Hours long and usually redirected: each line lands as it is logged.
        log=functools.partial(print, flush=True),
    )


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
    keep them. A timing the host refuses (``CpuWaitRefused``,
    ``CheckTooLong``) confirms nothing: the first refused, none of what
    ``found`` adds is kept; one after a give-up, the version is held slower
    still.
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
        args: The command line, with ``graph_arguments``.
        found_path: Where the tune writes its progress.
        shipped: The profile ``<device>.json`` holds.
        record: Records the calls under a profile.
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


def tune(
    args: argparse.Namespace,
    record: Callable[[Profile], Sequence[Timed]],
    profiles: Path,
    validate: Callable[[Profile, Profile], dict],
) -> Path | None:
    """Tune ``profiles/<device>.json`` for the calls ``record`` gives, and return its path; None for a dry run.

    Under ``--dry-run DEVICE``, log what its first round would take on
    ``DEVICE`` (``dry_run``) from where it would start, and nothing else: no
    NPU, no build, no timing, no file written.

    From ``<device>.json`` (``--profiles``), no profile (``--blank``) or
    what an earlier tune found (``--resume``), once the host passes the
    pre-flight (``preflight``): the calls are coded where that gains
    (``seeded``) and searched from there (``search``, its shapes' settings
    by share of the calls' time, costliest first) until ``--budget`` has
    ``RESERVE_SHARE`` left, writing what it has kept to
    ``<device>.found.json`` after each take, which ``--resume`` starts from
    should the tune stop (an edit that timed the device out is kept in
    ``<device>.found.hung.json``, never priced again, and stops the tune);
    an entry or shape setting it adds applies in the versions it searched
    alone, ahead of the profile's own entries, which another graph sharing
    the profile builds as it was (``scoped_to``). What it keeps is timed
    against the seed at every point of every call, and in a version slower
    with it, given up there, the last of what it adds first (``confirmed``).
    It is written to ``<device>.found.json``, then replaces
    ``<device>.json`` once ``validate`` holds it bit-identical
    to the profile the tune began from (``starts``; a resumed tune's, the
    one the tune it resumes began from), or, where it kept a change held no
    worse (``Refinement.NO_WORSE``), no worse than that profile;
    ``<device>.report.txt`` (and ``.json``) says what it added to and
    dropped from ``<device>.json``, each version's time and the search's
    edits by kind at each stage they reached (``Tally``). The search's
    lines go to stderr, each with its time, while it runs.

    Args:
        args: The command line, with ``graph_arguments``.
        record: The calls, every version, recorded under a profile.
        profiles: The directory whose ``<device>.json`` the tune starts from
            and rewrites.
        validate: The graph's battery, the profile the tune began from
            against the one to save, returning its report: whether the two
            are bit-identical (``bit_identical``) and, where not, the found
            one no worse (``no_worse``); it may raise where the profile must
            not be saved.

    Raises:
        NotBitIdentical: ``validate`` holds what the search found neither
            bit-identical nor, where it is held no worse, no worse;
            ``<device>.json`` stays as it was.
        SystemExit: Resuming, there is no progress or no start beside it.
    """
    log = functools.partial(print, flush=True)
    # Its own handler, for this tune alone: basicConfig does nothing where a
    # test set the root's.
    iron_log = logging.getLogger("iron")
    handler = logging.StreamHandler()
    # Timed, so a tune's log says where its hours went.
    handler.setFormatter(logging.Formatter("%(asctime)s " + logging.BASIC_FORMAT))
    iron_log.addHandler(handler)
    try:
        logging.getLogger("iron.tune.search").setLevel(logging.INFO)
        dev = (
            from_name(args.dry_run, n_cols=None)
            if args.dry_run is not None
            else require_device()
        )
        path = profiles / f"{dev.name}.json"
        found_path = path.with_suffix(".found.json")
        shipped = Profile.load(path) if path.exists() else Profile()
        if args.dry_run is not None:
            with aie_utils.set_current_device(dev):
                start = (
                    Profile.load(found_path)
                    if args.resume
                    else (
                        partition(shipped, record(Profile()), dev)[1]
                        if args.blank
                        else shipped
                    )
                )
                calls = record(start)
                ceiling = Ceiling.kept(dev.name)
                floors = [f"roofline: no DDR rates measured on {dev.name}'s part"]
                if ceiling is not None:
                    floors = roofline(calls, start, dev, ceiling, Cache.here())
                for line in floors:
                    log(line)
                for line in dry_run(
                    calls,
                    start,
                    dev,
                    Cache.here(),
                    Pace.load(dev.name),
                    args.budget,
                    frozenset(operators.CATALOG[n] for n in args.hold),
                ):
                    log(line)
            return None
        lock = None if args.npu_lock is None else NpuLock(args.npu_lock)
        try:
            start, origin = starts(args, found_path, shipped, record, dev)
        except FileNotFoundError as e:
            raise SystemExit(
                f"--resume: no {e.filename}, which the tune it resumes writes as "
                f"it begins"
            ) from e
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
        # Each edit's seconds on builds and timing, which its pace records.
        counted = SPENT.set(Spent())
        tally = Tally()
        try:
            found = search(
                calls,
                seed,
                dev,
                budget_s=None if left is None else max(left, 0.0),
                timing=Timing(rounds=args.rounds, calls=args.calls),
                hold=frozenset(operators.CATALOG[n] for n in args.hold),
                lock=lock,
                ledger=ledger,
                progress=found_path,
                by_share=True,
                hung=found_path.with_suffix(".hung.json"),
                pace=Pace.load(dev.name),
                tally=tally,
            )
        finally:
            SPENT.reset(counted)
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
        ceiling = Ceiling.stored(dev.name)
        floors = [f"no DDR rates measured on {dev.name}'s part in its power mode"]
        if ceiling is not None:
            floors = []
            for name, profile, measured in (
                ("seed", seed, {c.version: c.base_us for c in final}),
                ("found", found, {c.version: c.base_us + c.delta_us for c in final}),
            ):
                floors += [
                    f"{name}:",
                    *roofline(
                        calls,
                        partition(profile, calls, dev)[0],
                        dev,
                        ceiling,
                        Cache.here(),
                        measured,
                    ),
                ]
        for line in floors:
            log(line)
        report = {
            "profile": str(path),
            "start": "blank" if args.blank else "resumed" if args.resume else "shipped",
            "added": sorted(lines(found) - lines(shipped)),
            "dropped": sorted(lines(shipped) - lines(found)),
            "against the seed": [repr(c) for c in final],
            "roofline": floors,
            "edits by kind": {kind: dict(c) for kind, c in tally.counts.items()},
            "seconds": time.perf_counter() - begun,
            "budget": args.budget,
        }
        if found.dumps() == shipped.dumps():
            log(f"the tune kept nothing new; {path} stays as it was")
        elif found.dumps() == origin.dumps():
            log(f"the tune kept nothing beyond its start; {path} stays as it was")
        else:
            battery = validate(origin, found)
            report["validate"] = battery
            if not battery["bit_identical"]:
                # A change kept as bit-identical stays so; one kept no worse is
                # held no worse than the start on real weights.
                ran = partition(found, calls, dev)[0], partition(seed, calls, dev)[0]
                exact = check(*ran, calls, dev, Refinement.EXACT, lock=lock).ok
                if (
                    exact
                    or not check(*ran, calls, dev, Refinement.NO_WORSE, lock=lock).ok
                    or not battery["no_worse"]
                ):
                    raise NotBitIdentical(
                        f"{path}: the tuned profile is not bit-identical to its "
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
                + ["DDR floor, each version and shape:"]
                + [f"  {line}" for line in report["roofline"]]
                + ["edits by kind, at each stage they reached:"]
                + [f"  {line}" for line in tally.table()]
                + [f"{report['seconds']:.0f} s, budget {report['budget']}"]
            )
            + "\n"
        )
        log(f"wrote {path.with_suffix('.report.txt')}")
        return path
    finally:
        iron_log.removeHandler(handler)


def dry_run(
    calls: Sequence[Timed],
    start: Profile,
    device: Device,
    cache: Cache,
    pace: Pace,
    budget_s: float | None,
    hold: frozenset[type] = frozenset(),
) -> list[str]:
    """Return what a tune's first round from ``start`` would take on ``device``, building and timing nothing.

    Its edits (``search.candidates``), in the order the search takes them
    where ``cache`` holds the steps' times (``Headroom.cached``), else as
    proposed. Each edit is expected to take what ``pace``'s records alike
    took (``Pace.expected``): each kind's count, seconds and how many are
    timed rather than refused before, the round's seconds, the edit by
    which a composition is expected timed, and how many edits the search's
    share of ``budget_s`` reaches.

    Run it in the tune's own environment (XRT sourced, though it opens no
    NPU): a process without XRT hashes each design's artifact otherwise
    (``measure.Cache.key``), so it finds none of the step times the tune's
    survey cached, and orders the round as proposed.

    Args:
        calls: The graph's calls, every version.
        start: The profile the tune starts from.
        device: The device the tune runs on.
        cache: The cost cache the search's survey reads.
        pace: What earlier tunes took over each kind of edit on ``device``.
        budget_s: The tune's budget; None for none.
        hold: The operator classes whose shapes the search leaves as ``start`` gives them.
    """
    began = time.perf_counter()
    headroom = Headroom.cached(calls, start, device, cache)
    found: list[Edit] = []
    stopped = None
    try:
        for edit in candidates(calls, start, device, hold=hold, shares=headroom.shares):
            found.append(edit)
    except NotImplementedError as e:
        stopped = e
    proposed_s = time.perf_counter() - began
    ordered = headroom.order(found)
    steps = [r for runs in headroom.runs_us for r in runs]
    timed = sum(not math.isnan(r) for r in steps)
    lines = [
        f"dry run on {device.name}: {len(calls)} call(s), {len(ordered)} edits in "
        f"round 1, proposed in {proposed_s:.0f} s; "
        + (
            f"ordered by the most each can save, {timed} of {len(steps)} steps' "
            f"times cached (the rest the round times first)"
            if timed
            else "as proposed, no step's time cached (the round times them first)"
        )
    ]
    if stopped is not None:
        lines.append(f"proposing stopped there: {stopped}")
    kinds = Counter(kind_of(e) for e in ordered)
    if not pace.records:
        lines.append(
            f"pace: none recorded for {device.name}, so no seconds estimated; "
            f"by kind: " + ", ".join(f"{k} {n}" for k, n in kinds.most_common())
        )
        return lines
    graph = "/".join(sorted({c.recording.name for c in calls}))
    lines.append(
        f"pace: {len(pace.records)} records "
        + ("from the seed, none on this host yet" if pace.seeded else "on this host")
        + f", {sum(r.graph == graph for r in pace.records)} of them {graph}'s"
    )
    expected = [pace.expected(kind_of(e), len(e.touches), graph) for e in ordered]
    assert all(x is not None for x in expected), "records exist"
    for kind, n in kinds.most_common():
        mine = [x for e, x in zip(ordered, expected) if kind_of(e) == kind]
        wall = sum(x.wall_s for x in mine)
        timed = sum(x.timed for x in mine)
        alike = Counter(x.alike for x in mine)
        plan = sum(x.plan_s for x in mine)
        lines.append(
            f"  {kind}: {n} edits, about {wall / n:.1f} s each (fitting "
            f"{plan / n:.1f} s), {wall:.0f} s in all, about {timed:.0f} of them "
            f"timed (from records alike in "
            + ", ".join(f"{a} for {m}" for a, m in alike.most_common())
            + ")"
        )
    elapsed = 0.0
    priced = 0.0
    first: tuple[int, float] | None = None
    reach = (1 - RESERVE_SHARE) * budget_s if budget_s is not None else None
    reached = len(ordered)
    for k, (edit, x) in enumerate(zip(ordered, expected)):
        elapsed += x.wall_s
        if kind_of(edit) in ("AddEntry/Region", "AddEntry/Configuration"):
            priced += x.timed
            if first is None and priced >= 1:
                first = (k + 1, elapsed)
        if reach is not None and elapsed > reach and reached == len(ordered):
            reached = k
    lines.append(
        f"round 1: about {elapsed:.0f} s in all; "
        + (
            "no composition expected timed"
            if first is None
            else f"its first composition timed by about edit {first[0]}, at "
            f"about {first[1]:.0f} s"
        )
    )
    if reach is not None:
        lines.append(
            f"--budget {budget_s:.0f} s: about {reach:.0f} s searching "
            f"({100 * RESERVE_SHARE:.0f}% kept back) reaches about {reached} of "
            f"{len(ordered)} edits"
        )
    return lines


def roofline(
    calls: Sequence[Timed],
    profile: Profile,
    device: Device,
    ceiling: Ceiling,
    cache: Cache,
    measured: Mapping[Version, float] | None = None,
) -> list[str]:
    """Return each call's DDR floor under ``profile`` beside its time, and each shape's beside its steps' times alone where ``cache`` holds them.

    A floor is the least time the bytes the steps move as ``profile``
    builds them (``ddr.step_bytes``) take at the device's best measured
    rates (``Ceiling.floor_us``): how far a version, or a shape's steps,
    could still come down by moving bytes faster, and how near a modest
    win already is.

    Args:
        calls: The graph's calls, every version.
        profile: The profile they are built under.
        device: The device.
        ceiling: The device's measured DDR rates.
        cache: The cost cache the search's survey reads (``Headroom.cached``).
        measured: Each version's time a call under ``profile``, where
            measured.
    """
    runs_us = Headroom.cached(calls, profile, device, cache).runs_us
    reading, mixed = ceiling.peaks()
    gb_s = ceiling.core_mhz * 1e-3
    lines = [
        f"roofline: reads at most {reading * gb_s:.1f} GB/s, reads and writes "
        f"together {mixed * gb_s:.1f} GB/s (the measured DDR curves' best, at "
        f"{ceiling.core_mhz:.0f} MHz)"
    ]
    for call, runs in zip(calls, runs_us, strict=True):
        with aie_utils.set_current_device(device):
            built, fused, _ = call.under(profile, device)
        recording = built.recording
        moved = step_bytes(built, fused)
        read = sum(r for r, _ in moved)
        written = sum(w for _, w in moved)
        floor = ceiling.floor_us(read, written)
        version = recording.version
        line = (
            f"  {', '.join(f'{n} {shape}' for n, shape, _ in version) or 'no inputs'}"
            f": {read / 1e6:.3f} MB read and {written / 1e6:.3f} MB written a call, "
            f"floor {floor:.1f} us"
        )
        if measured is not None and version in measured and floor:
            line += (
                f"; {measured[version]:.1f} us measured, "
                f"{measured[version] / floor:.2f}x the floor"
            )
        lines.append(line)
        shapes: dict[Hashable, tuple[Shape, list[int]]] = {}
        for k, step in enumerate(recording.steps):
            shape = Shape(step.op)
            shapes.setdefault(shape.key, (shape, []))[1].append(k)
        floors = []
        for shape, steps in shapes.values():
            read = sum(moved[k][0] for k in steps)
            written = sum(moved[k][1] for k in steps)
            floors.append(
                (
                    ceiling.floor_us(read, written),
                    f"    {shape.cls.__name__} "
                    + " ".join(f"{n}={v}" for n, v in shape.dims.items())
                    + f": {len(steps)} step{'s' if len(steps) > 1 else ''}, "
                    f"{read / 1e6:.3f} MB read and "
                    f"{written / 1e6:.3f} MB written",
                    sum(runs[k] for k in steps),
                )
            )
        for floor, named, alone in sorted(floors, key=lambda f: -f[0]):
            lines.append(
                f"{named}, floor {floor:.1f} us"
                + (
                    ""
                    if math.isnan(alone) or not floor
                    else f"; {alone:.1f} us alone, {alone / floor:.2f}x the floor"
                )
            )
    return lines


def preflight(
    record: Callable[[Profile], Sequence[Timed]],
    profile: Profile,
    dev,
    *,
    timing: Timing,
    repeats: int,
    cache: Cache | None,
    log: Callable[[str], None] = print,
    lock: NpuLock | None = None,
    watchdog: Path = WATCHDOG,
) -> None:
    """Refuse, before any search, a tune this host cannot finish.

    The calls must record under ``profile`` (a model sizes them to hold two builds
    in memory, and raises where even one prompt chunk does not fit), the NPU must be
    idle (``other_npu_users``), the host idle enough that the steps' timings pass
    the CPU-wait guard (``CpuWaitRefused``), and the driver's watchdog (``watchdog_s``)
    must allow ``WATCHDOG_HEADROOM`` times the longest command a call issues at its
    last point: on a full ELF the whole call, else its longest step, each step's
    standalone time (``measure``, cached for the tune).

    Raises:
        SystemExit: Naming what to change.
    """
    try:
        calls = record(profile)
    except ValueError as e:
        raise SystemExit(
            f"pre-flight: the calls, sized to hold the two builds a tune checks, do "
            f"not record on this host: {e}"
        ) from e
    held = other_npu_users()
    if held:
        raise SystemExit(
            f"pre-flight: pid {sorted(held)} holds the NPU; tune with it otherwise idle"
        )
    full_elf = dev.can_dispatch_full_elf
    longest_us = 0.0
    try:
        for call in calls:
            last = [Point(1.0, call.points[-1].values)] if call.points else []
            at = dataclasses.replace(call, points=last)
            steps = [
                measure_alone(
                    [op],
                    full_elf=full_elf,
                    timing=timing,
                    repeats=repeats,
                    values=values,
                    inputs=inputs,
                    cache=cache,
                    log=log,
                    lock=lock,
                )[0].t_step_us
                for op, points, inputs in step_points(at, profile, dev)
                for _, values in points
            ]
            longest_us = max(longest_us, sum(steps) if full_elf else max(steps))
    except CpuWaitRefused as e:
        raise SystemExit(
            f"pre-flight: host busy, a step's timing refused {CPU_WAIT_TRIES} times "
            f"({e}); retry when quieter"
        ) from e
    limit = watchdog_s(watchdog)
    longest = (
        f"the longest command this tune issues takes about {longest_us / 1e6:.2f} s"
    )
    if limit is None:
        log(f"pre-flight: {watchdog} holds no readable watchdog; {longest}")
        return
    if limit < WATCHDOG_HEADROOM * longest_us / 1e6:
        raise SystemExit(
            f"pre-flight: the driver's watchdog is {limit:g} s and {longest}, "
            f"under {WATCHDOG_HEADROOM:g}x it; raise it (as root: echo "
            f"{math.ceil(WATCHDOG_HEADROOM * longest_us / 1e3)} > "
            f"{watchdog / 'tdr_timeout_ms'}, or timeout_in_sec on an older driver)"
        )
    log(f"pre-flight: watchdog {limit:g} s; {longest}")


def main() -> None:
    """Time one operator at each of its settings and print them, then search its call alone and print the profile kept."""
    p = parser(
        "Time one operator at every setting it tunes to, then search its call alone"
    )
    p.add_argument("operator", choices=operators.CATALOG)
    p.add_argument(
        "fields",
        nargs="*",
        metavar="NAME=VALUE",
        help="what the operator is made with, each value JSON or a bare "
        "string; a tunable given here is held, not searched",
    )
    p.add_argument(
        "--value",
        action="append",
        default=[],
        metavar="NAME=INT",
        help="a per-call value the operator is written at",
    )
    p.add_argument(
        "--out",
        type=Path,
        metavar="PATH",
        help="write the profile the search keeps to PATH (default: printed only)",
    )
    args = p.parse_args()
    fields = {}
    for item in args.fields:
        name, _, text = item.partition("=")
        try:
            fields[name] = json.loads(text)
        except json.JSONDecodeError:
            fields[name] = text
    values = {
        name: int(text) for name, _, text in (v.partition("=") for v in args.value)
    }

    cls = operators.CATALOG[args.operator]
    dev = require_device()
    op = cls(**fields)
    shape = Shape(op)
    shape.members.append((op, [(1.0, values)], {}))
    print(f"power mode: {pmode()}")
    tried = time_shape(
        shape,
        dev,
        full_elf=dev.can_dispatch_full_elf,
        cycles=kernel_cycles(dev),
        core_mhz=aie_utils.DefaultNPURuntime.core_mhz,
        ledger=Ledger() if args.record_failures else None,
        **_timing(args),
    )
    for t in sorted(tried, key=lambda t: t.delta_us):
        noise = "" if t.noise_us is None else f" ± {t.noise_us:.2f}"
        why = "" if t.refused is None else f"  refused: {t.refused}"
        mark = "  (recorded)" if t is tried[0] else ""
        print(f"{t.tunables}: {t.delta_us:+9.2f}{noise} us{mark}{why}")
    # The search logs each edit it prices.
    logging.basicConfig()
    logging.getLogger("iron.tune.search").setLevel(logging.INFO)
    call = Timed(
        Recording.of_step(op), values, points=[Point(1.0, values)] if values else ()
    )
    found = search(
        [call],
        Profile(),
        dev,
        budget_s=args.budget,
        timing=Timing(args.rounds, args.calls),
        hold=frozenset(operators.CATALOG[n] for n in args.hold),
        lock=args.npu_lock,
        ledger=Ledger() if args.record_failures else None,
        by_share=True,
    )
    print(found.dumps(), end="")
    if args.out is not None:
        found.save(args.out)
        print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
