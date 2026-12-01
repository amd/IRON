# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Transformation tests for operator tunables, every operator in the catalog at a small size."""

import dataclasses
import itertools

import aie.utils as aie_utils
import numpy as np
import pytest
from aie.utils.compile.jit.operator import Unresolvable
from aie.utils.verify import compare
from ml_dtypes import bfloat16

from iron.common.declare import Profile
from iron.common.declare.composition import (
    Edge,
    Entry,
    Refinement,
    Region,
    Scope,
    Substitution,
    refinement,
)
from iron.common.declare.operand import DescriptorRefused
from iron.common.declare.operator import coding_tunables
from iron.common.design import OperatorDesign
from iron.common.graph.compiled import image_recording
from iron.common.graph.record import Recording
from iron.common.image.step import BufferRef, EdgeKind, SequenceStep
from iron.operators.elementwise_add import ElementwiseAdd
from iron.operators.gemm import GEMM, Precision
from iron.operators.gemv import GEMV
from iron.operators.sample import Sample
from iron.tests.support import sequences
from iron.tests.support.declared import declared
from iron.tests.support.fusable import gemv_silu_mul, gemv_silu_mul_recording
from iron.tests.support.tools import DEVICES
from iron.tests.support.toys_base_operators import alone
from iron.tests.support.toys_composition import decode_attention_ops
from iron.tests.support.toys_edges import member
from iron.tests.support.toys_schedule import StridedGEMVs
from iron.tests.support.tuning import unbuilt
from iron.tune.autotune import Shape, Timed, settings, shapes
from iron.tune.fusions import Applied
from iron.tune.packings import width_tunables
from iron.tune.search import (
    AddEntry,
    Screens,
    SetTunables,
    Substitute,
    _alone,
    candidates,
    check,
    fit,
    measure,
    search,
)

pytestmark = pytest.mark.usefixtures("device")


def _smallest_cases(device_name):
    """Return each catalog operator's own first case declared for ``device_name``, its smallest by convention."""
    found = {}
    for name, cls, case in declared(DEVICES[device_name]()):
        found.setdefault(cls, (name, case))
    return found


# Each device's cases, the device passed to the ``device`` fixture.
_PARAMS = [
    pytest.param(device_name, cls, case, id=f"{device_name}-{name}")
    for device_name in sorted(DEVICES)
    for cls, (name, case) in sorted(
        _smallest_cases(device_name).items(), key=lambda kv: kv[1][0]
    )
]
_PARAMS_WITH_TUNABLES = [p for p in _PARAMS if p.values[1].declaration.tunables]


def _dims_only(cls, kwargs):
    """Return ``kwargs`` with the tunable fields dropped, so ``resolve()`` fills them unpinned."""
    tunables = set(cls.declaration.tunables)
    return {name: value for name, value in kwargs.items() if name not in tunables}


@pytest.mark.parametrize("device,cls,case", _PARAMS, indirect=["device"])
def test_declared_domains_are_resolvable_candidates(cls, case, tmp_path, device):
    """Every distinct design an operator's declared domains resolve to is a candidate, its coding as resolved.

    The designs are found here by brute force over the domains' product:
    each combination that resolves and whose transfers fit their
    descriptors, kept once per design. A domain value no combination
    resolves at this shape is no design, so it is not asked for. A coding
    tunable is held: coding is a recording's, decided before the search.
    """
    try:
        op = cls(**_dims_only(cls, case.kwargs)).resolved(device)
    except DescriptorRefused:
        raise
    except Unresolvable as e:  # a kernel this device's ISA has not
        pytest.skip(str(e))
    recording = alone(op)
    # Coding is a recording's, decided before the search: held as resolved.
    domains = {
        n: v for n, v in op._domains(device).items() if n not in coding_tunables(cls)
    }
    profile = Profile()
    if cls.declaration.tunables:
        given = {n: vars(op)[n] for n in cls.declaration.tunables}
        profile.add(cls, **given)
        path = tmp_path / "profile.json"
        profile.save(path)
        loaded = Profile.load(path)
        assert loaded.tunables_for(cls, _dims_only(cls, case.kwargs)) == given
        profile = loaded
    designs = set()
    for combo in itertools.product(*domains.values()):
        try:
            moved = op._with_tunables(**dict(zip(domains, combo))).resolved(device)
            if not moved.has_sequence_override():
                for buf in moved.buffers:
                    buf.transfers(device)
        except ValueError:
            continue
        designs.add(OperatorDesign(moved).identity)
    remaining = set(designs)
    # The recorded setting is the design the profile already builds.
    remaining.discard(OperatorDesign(op).identity)
    for edit in candidates([Timed(recording)], profile, device):
        if isinstance(edit, SetTunables) and edit.touches == frozenset({0}):
            tuned = op._with_tunables(**edit.tunables)
            remaining.discard(OperatorDesign(tuned.resolved(device)).identity)
        if not remaining:
            break
    assert not remaining, f"{len(remaining)} of {len(designs)} designs not proposed"


def test_a_small_m_may_resolve_to_gemv_or_gemm(device):
    """A step's implementation domain, at a small ``M``, holds both ``GEMV`` and ``GEMM``.

    ``M`` rows of activations against one matrix are a ``GEMV``'s batches; a
    substitution runs them as one ``GEMM`` instead. A single row has no GEMM
    form: GEMM's rows fill its mac block.
    """
    gemv = GEMV(M=128, K=128, num_batches=16, repeat=16).resolved(device)
    recording = Recording.of_step(gemv)
    profile = Profile()
    implementations = {type(step.op) for step in recording.steps}
    for edit in candidates([Timed(recording)], profile, device):
        if isinstance(edit, Substitute):
            substituted = recording.substituted(edit.apply(profile))
            implementations |= {type(step.op) for step in substituted.steps}
        if {GEMV, GEMM} <= implementations:
            break
    assert {GEMV, GEMM} <= implementations


@pytest.mark.supported_devices("npu1", "npu2")
def test_a_gemv_run_as_gemm_is_held_to_its_reference(device):
    """Decode attention's P.V, a GEMV over one matrix, run as GEMM fits and is refused as worse against the GEMV's reference.

    The GEMV's float32 sums round to its bf16 output as its reference's do,
    so its error is its rounding alone; GEMM sums in float32 in another
    order, and where that rounds an output the other way it is worse.
    """
    _, _, gemv = decode_attention_ops()
    recording = Recording.of_step(gemv)
    profile = Profile()
    profile.add_substitution(Substitution(member(gemv), "gemm"))
    calls = [Timed(recording)]
    assert fit(profile, calls, device).ok
    result = check(profile, Profile(), calls, device, refinement=Refinement.NO_WORSE)
    assert not result.ok
    assert "worse" in (result.why or "")


def test_a_gemv_past_a_core_is_proposed_as_its_k_split_alone():
    """A GEMV whose K a core cannot hold has no design of its own: its K splits are proposed as they are, beside composed; one that runs declares none."""
    held = GEMV(M=256, K=32768)
    recording = Recording.of_steps(
        "past_a_core", sequences.steps((held, "A", "B", "C")), ["A", "B"], ["C"]
    )
    bare = {
        edit.substitution.by
        for edit in _substitutes_until_configurations(recording)
        if not edit.entries
    }
    assert {"k_split_2", "k_split_4", "k_split_8"} <= bare
    assert not GEMV(M=256, K=2048).equivalents()


def test_a_k_split_reads_its_windows_as_views_within_the_gemv_s_tolerance():
    """Each window's GEMV reads its K out of A's wider rows itself, no copy between, and the split's own reference is within the GEMV's tolerance of its."""
    held = GEMV(M=256, K=32768, num_batches=2, repeat=2)
    recording = Recording.of_steps(
        "windows", sequences.steps((held, "A", "B", "C")), ["A", "B"], ["C"]
    )
    profile = Profile()
    profile.add_substitution(Substitution(member(held), "k_split_4"))
    with aie_utils.set_current_device(DEVICES["npu2"]()):
        split = recording.substituted(profile)
    windows = [step.op for step in split.steps if isinstance(step.op, GEMV)]
    assert [(w.K, w.A.shape, w.B.shape) for w in windows] == [
        (8192, (1, 256, 32768), (2, 32768))
    ] * 4
    assert not [s for s in split.steps if type(s.op).__name__ == "Copy"]
    rng = np.random.default_rng(0)
    A = rng.standard_normal(held.A.shape).astype(bfloat16)
    B = rng.standard_normal(held.B.shape).astype(bfloat16)
    (got,), _ = split.reference({"A": A, "B": B}, {})
    verdict = compare(np.asarray(got), held.reference(A, B), held.tolerance())
    assert verdict, verdict.detail


def test_a_deep_cache_s_p_v_past_a_core_fits_as_its_k_split_on_npu1():
    """Decode's P.V over a 32704-key cache, a GEMV whose rows no npu1 core holds, is refused alone and declares its K splits: seven windows fit, two do not."""
    _, _, pv = decode_attention_ops(32704, 64, 32)
    recording = Recording.of_steps(
        "deep_pv", sequences.steps((pv, "P", "V", "O")), ["P", "V"], ["O"]
    )
    device = DEVICES["npu1"]()
    with aie_utils.set_current_device(device):
        with pytest.raises(ValueError, match="past its 65536"):
            pv.resolved(device)
        assert {"k_split_2", "k_split_7"} <= set(pv.equivalents())
        fitted = {}
        for name in ("k_split_2", "k_split_7"):
            profile = Profile()
            profile.add_substitution(Substitution(member(pv), name))
            fitted[name] = fit(profile, [Timed(recording)], device)
    assert fitted["k_split_7"].ok, fitted["k_split_7"].why
    assert not fitted["k_split_2"].ok
    assert "past its 65536" in (fitted["k_split_2"].why or "")


def test_each_lane_walk_of_an_8192_wide_window_fits_a_descriptor():
    """A K split's 8192-wide window of 32768-wide rows: each lane's walk fits one shim descriptor, its run split as a bounded lane's is."""
    held = GEMV(M=256, K=32768)
    recording = Recording.of_steps(
        "wide_window", sequences.steps((held, "A", "B", "C")), ["A", "B"], ["C"]
    )
    profile = Profile()
    profile.add_substitution(Substitution(member(held), "k_split_4"))
    device = DEVICES["npu2"]()
    with aie_utils.set_current_device(device):
        window = next(
            s.op for s in recording.substituted(profile).steps if isinstance(s.op, GEMV)
        ).resolved(device)
        walks = [tap for _, tap, _, _ in window.A.transfers(device)]
        assert all(window.A.fits(tap, device) for tap in walks)
    assert max(tap.sizes[-1] for tap in walks) < 8192


@pytest.mark.parametrize("bound", [None, "npu1"], ids=["none_bound", "npu1_bound"])
def test_a_k_split_composed_fits_on_the_device_given_whatever_is_bound(bound):
    """Each K split composed over its windows, fitted on npu2, walks its views by npu2's descriptors, whatever device is bound."""
    held = GEMV(M=256, K=32768)
    recording = Recording.of_steps(
        "split_composed", sequences.steps((held, "A", "B", "C")), ["A", "B"], ["C"]
    )
    npu2 = DEVICES["npu2"]()
    with aie_utils.set_current_device(npu2):
        composed = [
            edit
            for edit in _substitutes_until_configurations(recording)
            if edit.entries and edit.substitution.by == "k_split_4"
        ]
        want = [fit(e.apply(Profile()), [Timed(recording)], npu2) for e in composed]
    assert any(verdict.ok for verdict in want)
    other = None if bound is None else DEVICES[bound]()
    with aie_utils.set_current_device(other):
        got = [fit(e.apply(Profile()), [Timed(recording)], npu2) for e in composed]
    assert [(v.ok, v.stage, v.why) for v in got] == [
        (v.ok, v.stage, v.why) for v in want
    ]


def test_a_step_substituted_in_an_ordered_recording_keeps_its_place():
    """Ordered around a region over the adds, a GEMV run as its K split: its graph's steps take its place in recorded order, in turn."""
    add = ElementwiseAdd(size=2048, num_aie_columns=1, tile_size=256)
    held = GEMV(M=256, K=32768)
    again = ElementwiseAdd(size=2048, num_aie_columns=1, tile_size=256)
    recording = Recording.of_steps(
        "ordered_split",
        sequences.steps(
            (add, "x", "r", "h"), (held, "A", "B", "C"), (again, "h", "z", "out")
        ),
        ["x", "r", "A", "B", "z"],
        ["C", "out"],
    )
    profile = Profile()
    profile.add_entry(
        Entry(
            Region(
                (member(add), member(again)),
                (Edge(0, "y", 1, "a", kind=EdgeKind.STREAM),),
            )
        )
    )
    profile.add_substitution(Substitution(member(held), "k_split_4"))
    with aie_utils.set_current_device(DEVICES["npu2"]()):
        ordered = recording.ordered(profile)
        split = ordered.substituted(profile)
    assert ordered.recorded_order == (0, 2, 1)
    assert split.recorded_order == (0, 9, *range(1, 9))


def _substitutes_until_configurations(recording: Recording) -> list[Substitute]:
    """Return the ``Substitute`` edits ``candidates`` yields on ``recording`` (npu2), up to its configurations."""
    device = DEVICES["npu2"]()
    found = []
    with aie_utils.set_current_device(device):
        for edit in candidates([Timed(recording)], Profile(), device):
            if isinstance(edit, Substitute):
                found.append(edit)
            elif found:
                break
    return found


@pytest.mark.supported_devices("npu2")
def test_a_gemv_past_a_core_runs_as_its_k_split_within_its_tolerance(device):
    """A GEMV whose K (32768) a core cannot hold runs as its K split, within the GEMV's own tolerance of its reference.

    Four windows, each a GEMV reading its K out of A's and B's wider rows,
    their float32 partials summed in float32 and rounded once, as the GEMV
    would round its float32 sums.
    """
    held = GEMV(M=256, K=32768)
    recording = Recording.of_steps(
        "past_a_core", sequences.steps((held, "A", "B", "C")), ["A", "B"], ["C"]
    )
    profile = Profile()
    profile.add_substitution(Substitution(member(held), "k_split_4"))
    call = Timed(recording)
    assert fit(profile, [call], device).ok
    rng = np.random.default_rng(0)
    A = rng.standard_normal((256, 32768)).astype(bfloat16)
    B = rng.standard_normal(32768).astype(bfloat16)
    graph = Applied.of(call, profile, device).built(device)
    try:
        graph(A, B)
        (C,) = recording.returned
        got = np.array(graph.read(C))
    finally:
        graph.release()
    verdict = compare(got, held.reference(A, B), held.tolerance())
    assert verdict, verdict.detail


def test_a_tunable_is_exact_unless_declared_otherwise():
    """``refinement`` reads ``tunable(exact=)``: GEMV's ``tile_size_output``, the default, is ``EXACT``; a non-tunable is refused."""
    assert refinement(GEMV, "tile_size_output") is Refinement.EXACT
    with pytest.raises(ValueError, match="no tunable"):
        refinement(GEMV, "M")


def test_a_resolve_derived_tunable_is_never_a_width(device):
    """``a_depth``, filled by ``resolve()``, is never among a ``GEMV``'s width tunables."""
    op = GEMV(M=128, K=128).resolved(device)
    assert "a_depth" not in width_tunables(op)


@pytest.mark.extensive
@pytest.mark.parametrize(
    "device,cls,case",
    [
        # npu1's Decode has not run on its device yet.
        pytest.param(*p.values, id=p.id, marks=unbuilt if p.id == "npu1-Decode" else ())
        for p in _PARAMS_WITH_TUNABLES
    ],
    indirect=["device"],
)
@pytest.mark.supported_devices("npu1", "npu2")
def test_each_tunable_moved_alone_is_held_to_its_own_refinement(cls, case, device):
    """Each tunable moved alone off the recorded setting, where the others take it, is held to its own ``refinement``; the tuner's pick fits.

    An exact tunable is bit-identical at every value; a move of one declared
    ``exact=False`` is checked no worse, and taken or refused as worse.
    """
    try:
        recorded = cls(**case.kwargs).resolved(device)
    except DescriptorRefused:
        raise
    except Unresolvable as e:  # a kernel this device's ISA has not
        pytest.skip(str(e))
    recording = alone(recorded)
    given = {n: vars(recorded)[n] for n in cls.declaration.tunables}
    base = Profile()
    base.add(cls, **given)
    domains = recorded._domains(device)
    for name in cls.declaration.tunables:
        rule = refinement(cls, name)
        for value in domains.get(name, ()):
            if value == given.get(name):
                continue
            moved = Profile()
            moved.add_entry(
                Entry(
                    Region(
                        (dataclasses.replace(member(recorded), tunables={name: value}),)
                    )
                )
            )
            if not fit(moved, [Timed(recording)], device).ok:
                continue  # refused beside the recorded others: no setting
            result = check(moved, base, [Timed(recording)], device, refinement=rule)
            # An exact tunable holds at every value; another may be worse.
            assert result.ok or (
                rule is Refinement.NO_WORSE and "worse" in (result.why or "")
            ), result.why
    calls = [Timed(recording)]
    tuned = search(calls, base, device, budget_s=1.0)
    assert check(tuned, base, calls, device, refinement=Refinement.NO_WORSE).ok
    assert measure(tuned, base, calls, device).ratio < 1.05


@pytest.mark.extensive
@pytest.mark.supported_devices("npu1", "npu2")
def test_search_keeps_the_fastest_setting_it_measured_on_the_one_operator_toy(device):
    """The tuner, on the one-operator toy, keeps the fastest setting it measured, never asserting which one."""
    op = GEMV(M=128, K=128).resolved(device)
    recording = Recording.of_step(op)
    start = Profile()
    calls = [Timed(recording)]
    tuned = search(calls, start, device, budget_s=5.0)
    assert check(tuned, start, calls, device, refinement=Refinement.NO_WORSE).ok
    assert measure(tuned, start, calls, device).ratio < 1.05


def test_a_held_class_s_tunables_are_left_as_the_profile_gives_them(device):
    """``hold`` leaves GEMV's settings out of the edits, while SiLU's and the multiply's stay, and GEMV still composes into regions."""
    recording = gemv_silu_mul_recording(
        "held", *(op.resolved(device) for op in gemv_silu_mul(256, 1, 64))
    )
    calls = [Timed(recording)]
    tuned: dict[frozenset[type], set[type]] = {}
    composed: dict[frozenset[type], set[type]] = {}
    for held in (frozenset(), frozenset({GEMV})):
        edits = list(candidates(calls, Profile(), device, hold=held))
        tuned[held] = {e.cls for e in edits if isinstance(e, SetTunables)}
        composed[held] = {
            m.cls
            for e in edits
            if isinstance(e, AddEntry) and len(e.entry.root.steps()) > 1
            for m in e.entry.root.steps()
        }
    assert GEMV in tuned[frozenset()]
    assert tuned[frozenset({GEMV})] and GEMV not in tuned[frozenset({GEMV})]
    assert GEMV in composed[frozenset({GEMV})]


def _gemv_tunable_and_fusion(device) -> tuple[list[Timed], SetTunables, AddEntry]:
    """Return GEMV -> SiLU -> mul's call, a shape entry streaming GEMV's ``B`` (``feed_b``, recorded off), and the stream region of GEMV into SiLU, both as candidates yields them."""
    recording = gemv_silu_mul_recording(
        "composed", *(op.resolved(device) for op in gemv_silu_mul(256, 1, 64))
    )
    calls = [Timed(recording)]
    edits = list(candidates(calls, Profile(), device))
    tunable = next(
        e
        for e in edits
        if isinstance(e, SetTunables)
        and e.cls is GEMV
        and e.tunables.get("feed_b") is True
    )
    fusion = next(
        e
        for e in edits
        if isinstance(e, AddEntry)
        and e.touches == frozenset({0, 1})
        and e.entry.root.edges
        and not e.entry.root.workers
    )
    return calls, tunable, fusion


@pytest.mark.parametrize("tunable_first", [True, False], ids=["tunable", "fusion"])
def test_a_shape_s_tunables_and_a_fusion_over_it_compose_whichever_is_taken_first(
    tunable_first, device
):
    """A shape entry and a region over its step both build, whichever the search keeps first: the region builds the step at the entry's tunables."""
    calls, tunable, fusion = _gemv_tunable_and_fusion(device)
    first, second = (tunable, fusion) if tunable_first else (fusion, tunable)
    both = second.apply(first.apply(Profile()))
    assert fit(both, calls, device).ok
    applied = Applied.of(calls[0], both, device)
    assert [f.steps for f in applied.fused] == [(0, 1)]
    assert applied.recording.steps[0].op.feed_b is True
    alone = Applied.of(calls[0], first.apply(Profile()), device)
    assert applied.fingerprint(device) != alone.fingerprint(device)


def test_a_region_s_member_tunable_wins_over_its_shape_s_entry(device):
    """A region naming a step's tunable builds it so, whatever its shape's entry gives (``Profile.as_built``)."""
    calls, tunable, fusion = _gemv_tunable_and_fusion(device)
    gemv, silu = fusion.entry.root.steps()
    plain = dataclasses.replace(
        fusion.entry,
        root=dataclasses.replace(
            fusion.entry.root,
            parts=(dataclasses.replace(gemv, tunables={"feed_b": False}), silu),
        ),
    )
    profile = tunable.apply(Profile())
    profile.add_entry(plain)
    applied = Applied.of(calls[0], profile, device)
    assert [f.steps for f in applied.fused] == [(0, 1)]
    assert applied.recording.steps[0].op.feed_b is False


def test_no_candidate_moves_a_coding_tunable(device):
    """Coding is a recording's, decided before the search: no shape entry candidates yields gives ``coded_a``, and no region member does."""
    calls, _, _ = _gemv_tunable_and_fusion(device)
    edits = list(candidates(calls, Profile(), device))
    assert any(isinstance(e, SetTunables) and e.cls is GEMV for e in edits)
    assert not any(
        isinstance(e, SetTunables) and "coded_a" in e.tunables for e in edits
    )
    assert not any(
        "coded_a" in (m.tunables or {})
        for e in edits
        if isinstance(e, AddEntry)
        for m in e.entry.root.steps()
    )


def test_a_shape_s_entry_names_a_default_dimension_where_another_shape_differs_by_it(
    device,
):
    """A GEMV beside one of two batches: each shape's settings name the dimensions that tell it from the other, its default batch count too, so each entry tunes its own step alone."""
    plain = GEMV(M=256, K=256, tile_size_input=4, tile_size_output=64)
    batched = GEMV(
        M=256, K=256, tile_size_input=4, tile_size_output=64, num_batches=2, repeat=2
    )
    recording = Recording.of_steps(
        "two_gemvs",
        sequences.steps((plain, "A", "x", "y"), (batched, "B", "xs", "z")),
        ["A", "x", "B", "xs"],
        ["y", "z"],
    )
    tuned = {
        e.touches: {
            k
            for k, step in enumerate(recording.steps)
            if Profile.matches(e.dims, Profile.dims(type(step.op), vars(step.op)))
        }
        for e in candidates([Timed(recording)], Profile(), device)
        if isinstance(e, SetTunables)
    }
    assert tuned == {frozenset({0}): {0}, frozenset({1}): {1}}


@pytest.mark.parametrize("scoped", [True, False], ids=["one_version", "every"])
@pytest.mark.parametrize("tunable_first", [True, False], ids=["tunable", "fusion"])
def test_a_shape_s_setting_scoped_to_a_version_composes_with_a_fusion_there_alone(
    scoped, tunable_first, device
):
    """A shape entry scoped to one version and a region over its step compose whichever is kept first: the region builds the step at the entry's tunables in that version alone, and in every version unscoped."""
    calls, tunable, fusion = _gemv_tunable_and_fusion(device)
    here = calls[0].recording
    gemv, silu, mul = (step.op for step in here.steps)
    beside = ElementwiseAdd(size=512, tile_size=64, num_aie_columns=1).resolved(device)
    other = Recording.of_steps(
        here.name,
        sequences.steps(
            (gemv, "A", "B", "mid1"),
            (silu, "mid1", "mid2"),
            (mul, "mid2", "up", "out"),
            (beside, "e", "g", "f"),
        ),
        ["A", "B", "up", "e", "g"],
        ["out", "f"],
    )
    calls = [*calls, Timed(other)]
    if scoped:
        tunable = dataclasses.replace(
            tunable, scope=Scope(versions=frozenset({here.version}))
        )
    first, second = (tunable, fusion) if tunable_first else (fusion, tunable)
    both = second.apply(first.apply(Profile()))
    assert fit(both, calls, device).ok
    for call, streamed in zip(calls, (True, not scoped), strict=True):
        applied = Applied.of(call, both, device)
        assert [f.steps for f in applied.fused] == [(0, 1)]
        assert applied.recording.steps[0].op.feed_b is streamed


def test_a_shape_s_setting_a_kept_fusion_covers_is_priced_in_place(device):
    """A shape whose step a kept fusion takes may gain only fused: its setting is never passed over by its time alone, nor timed alone for it."""
    calls, tunable, fusion = _gemv_tunable_and_fusion(device)
    screens = Screens()
    with aie_utils.set_current_device(device):
        known = shapes(calls, device)
    kept = fusion.apply(Profile())
    judged = _alone(tunable, kept, calls, known, device, screens, None, None)
    assert judged.gain_us is None and not judged.later
    assert not screens.trials


def test_a_shape_s_setting_a_composition_covers_as_fit_composes_it_is_priced_in_place(
    device,
):
    """A kept fold, then a staged region over the GEMV it folds into and the multiply: the region matches only the folded recording fit composes, and there it covers the multiply, whose setting is priced in place."""
    calls, _, _ = _gemv_tunable_and_fusion(device)
    recording = calls[0].recording
    fold = next(
        e
        for e in candidates(calls, Profile(), device)
        if isinstance(e, AddEntry)
        and isinstance(e.entry.root, Region)
        and e.entry.root.workers
        and e.touches == frozenset({0, 1})
    )
    kept = fold.apply(Profile())
    with aie_utils.set_current_device(device):
        gemv, mul = (s.op for s in image_recording(recording, kept).steps)
    region = Entry(
        Region(
            (member(gemv), member(mul)),
            (Edge(0, "C", 1, "a", kind=EdgeKind.STAGED),),
        )
    )
    kept.add_entry(region)
    assert not recording.runs(region)
    assert fit(kept, calls, device).ok
    setting = next(
        e
        for e in candidates(calls, kept, device)
        if isinstance(e, SetTunables) and e.cls is type(mul)
    )
    screens = Screens()
    with aie_utils.set_current_device(device):
        known = shapes(calls, device)
    judged = _alone(setting, kept, calls, known, device, screens, None, None)
    assert judged.gain_us is None and not judged.later
    assert not screens.trials


def test_one_operator_s_call_alone_is_searched_over_its_settings_and_compositions(
    device,
):
    """What ``python -m iron.tune.cli GEMV M=2048 K=8192`` searches: the operator's call alone (``Recording.of_step``), offered its settings and one-step compositions, a setting fitting."""
    call = Timed(Recording.of_step(GEMV(M=2048, K=8192)))
    edits = list(candidates([call], Profile(), device))
    assert {SetTunables, AddEntry} <= {type(e) for e in edits}
    setting = next(e for e in edits if isinstance(e, SetTunables))
    assert fit(setting.apply(Profile()), [call], device).ok


def test_shape_settings_come_first_by_share_where_shares_are_given(device):
    """Given each shape's share of the calls' time, its settings come before any composition, the costliest shape's first; given none, after the regions, as recorded."""
    recording = gemv_silu_mul_recording(
        "shares", *(op.resolved(device) for op in gemv_silu_mul(256, 1, 64))
    )
    calls = [Timed(recording)]
    keys = [Shape(step.op).key for step in recording.steps]
    plain = list(candidates(calls, Profile(), device))
    assert not isinstance(plain[0], SetTunables)
    # SiLU's one setting is its own: GEMV's and the multiply's are tried.
    for gemv, mul in ((0.1, 0.3), (0.6, 0.3)):
        shares = dict(zip(keys, (gemv, 0.5, mul)))
        ordered = list(candidates(calls, Profile(), device, shares=shares))
        first = next(k for k, e in enumerate(ordered) if not isinstance(e, SetTunables))
        classes = list(dict.fromkeys(e.cls for e in ordered[:first]))
        expected = [type(recording.steps[k].op) for k in (0, 2)]
        assert classes == (expected if gemv > mul else expected[::-1])
        assert {repr(e) for e in plain} == {repr(e) for e in ordered}


def test_a_setting_the_array_cannot_hold_is_refused_before_any_build(device):
    """A setting the array can't hold (more columns than the device) is refused by ``fit`` before any build."""
    op = GEMV(M=128, K=128).resolved(device)
    recording = Recording.of_step(op)
    profile = Profile()
    profile.add(GEMV, M=128, K=128, num_aie_columns=device.cols * 2)
    result = fit(profile, [Timed(recording)], device)
    assert not result.ok
    assert result.stage == "counts"


def _logits_into_sample(precision: Precision) -> Recording:
    """Return a GEMM at ``precision`` writing 4096 logits, which a ``Sample`` draws a token from.

    Four K tiles of 64, so ``MEDIUM``'s partial sums round between them.
    """
    gemm = GEMM(M=32, K=256, N=128, b_col_maj=True, precision=precision)
    sample = Sample(vocab=4096, cores=1, steps=1)
    steps = [
        SequenceStep(gemm, tuple(BufferRef(n) for n in ("A", "B", "logits"))),
        SequenceStep(
            sample,
            tuple(BufferRef(n) for n in ("logits", "draws", "tokens", "token")),
        ),
    ]
    return Recording.of_steps(
        "logits_into_sample", steps, ["A", "B", "draws"], ["tokens", "token"]
    )


@pytest.mark.supported_devices("npu1", "npu2")
def test_a_no_worse_change_upstream_of_a_selection_step_is_refused(device):
    """A GEMM's logits moved from ``MEDIUM`` to ``HIGHEST`` precision, upstream of a ``Sample``: refused, since the logits it selects from differ.

    ``MEDIUM`` rounds its partial sums per K tile, and emulates bf16 through
    bfp16 where the device has bfp16 macs (npu2); ``HIGHEST`` rounds once and
    is no worse against the reference, so without the selection no-worse
    would take it.
    """
    result = check(
        Profile(),
        Profile(),
        [Timed(_logits_into_sample(Precision.HIGHEST))],
        device,
        refinement=Refinement.NO_WORSE,
        base_calls=[Timed(_logits_into_sample(Precision.MEDIUM))],
    )
    assert not result.ok
    assert "selects" in (result.why or "")


def test_a_setting_not_built_yet_is_dropped_from_the_shape_s_settings(device):
    """A GEMV reading its weight through a view has no coded setting (its build waits): ``settings`` drops it, as one it cannot resolve, rather than raising out of ``candidates``."""
    recording = StridedGEMVs(columns=device.cols).recording()
    viewed = recording.steps[1].op
    found = settings(viewed, device)
    assert found and not any(s.get("coded_a") for s in found)


def test_a_split_of_a_view_of_a_wider_buffer_waits(device):
    """A GEMV reading its weight through a view, split along K by fission, waits, naming the view, rather than raising."""
    recording = StridedGEMVs(columns=device.cols).recording()
    (split,) = [
        e
        for e in candidates([Timed(recording)], Profile(), device)
        if isinstance(e, AddEntry)
        and isinstance(e.entry.root, Region)
        and {m.part for m in e.entry.root.parts} >= {("K", 0, 512), ("K", 512, 1024)}
        and e.touches == frozenset({1})
    ]
    with pytest.raises(NotImplementedError, match="a view of a wider buffer"):
        fit(split.apply(Profile()), [Timed(recording)], device)
