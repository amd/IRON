# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Transformation tests for scope and variants, which design applies where and when."""

import argparse
import dataclasses
import itertools
import json
import os
import subprocess
import sys

import numpy as np
import pytest
from aie.dialects.aie import get_target_model
from ml_dtypes import bfloat16
from safetensors.numpy import save_file

import iron
from iron import Carried, Precision, Scratchpad
from iron.applications.llama.model import Llama
from iron.common.declare import Profile
from iron.common.declare.composition import (
    Binding,
    Entry,
    Hold,
    Member,
    Refinement,
    Region,
    Schedule,
    Scope,
    StateLayout,
    Substitution,
    Variants,
    Version,
)
from iron.common.graph.fusion import composed
from iron.common.graph.record import Recording
from iron.common.image.packaging import SCRATCHPAD_WORDS
from iron.common.image.step import BufferRef, Edge, EdgeKind, SequenceStep
from iron.operators.copy import Copy
from iron.operators.elementwise_add import ElementwiseAdd
from iron.operators.gemm import GEMM
from iron.operators.gemv import GEMV
from iron.operators.layer_norm import LayerNorm
from iron.operators.relu import ReLU
from iron.operators.rms_norm import RMSNorm
from iron.operators.softmax import Softmax
from iron.tests.support import (
    sequences,
    toys_composition,
    toys_dataflow,
    toys_schedule,
)
from iron.tests.support.fusable import gemv_silu_mul, gemv_silu_mul_recording
from iron.tests.support.llama_model import SMALL, shapes
from iron.tests.support.tools import DEVICES
from iron.tests.support.toys_edges import member
from iron.tests.support.toys_settings import (
    BoundRows,
    RangedPair,
    coded_consumer_recording_with_weight,
    shared_kv_state,
    small_integer_weight,
)
from iron.tune.autotune import Point, Timed
from iron.tune.cli import scoped_to
from iron.tune.fusions import Applied
from iron.tune.search import (
    AddEntry,
    AddVariants,
    Balance,
    BindValue,
    CallTime,
    DepthEdge,
    Measured,
    Substitute,
    Switches,
    _range_tops,
    built_alike,
    candidates,
    check,
    fit,
    fixed_cost,
    measure,
    partition,
    pruned,
    search,
)

pytestmark = pytest.mark.usefixtures("device")

# A first round's edits fitted on a decoder's calls: each a placer verdict, about two seconds.
FIRST_EDITS = 6


class _Small(Llama):
    """Llama at ``SMALL``'s shape: a concrete ``Config``, so no config.json is read."""

    config = SMALL


def _split_at_256() -> Variants:
    """Return RangedPair's ``rows`` split at 256: GEMM at 256 rows below, at the full 2048 above."""
    small = Entry(root=Member(cls=GEMM, dims={"M": 256, "K": 256, "N": 256}))
    large = Entry(root=Member(cls=GEMM, dims={"M": 2048, "K": 256, "N": 256}))
    return Variants(
        values=("rows",), ranges=((((0, 256),), small), (((257, 2048),), large))
    )


def _gemv_decode(device):
    """Return a decode-sized GEMV's recording."""
    return Recording.of_step(GEMV(M=2048, K=2048).resolved(device))


class _Projection(iron.Graph):
    """One held weight's GEMV over a decode step's vector, or each row of a prompt chunk."""

    def __init__(self, M: int, K: int):
        self.w = iron.param(small_integer_weight((M, K), 0))

    def body(self, x):
        rows = x.shape[0] if len(x.shape) == 2 else None
        return GEMV.step(self.w, x, num_batches=rows, repeat=rows or 1)


def test_scope_entries_round_trip_by_version_occurrence_and_device_part(
    tmp_path, device
):
    """A ``Scope`` (versions, occurrences, device part) round-trips through the profile, and ``candidates`` proposes each."""
    decode_rec = _gemv_decode(device)
    member = Member(cls=GEMV, dims={"M": 2048, "K": 2048})
    by_version = Entry(
        root=member, scope=Scope(versions=frozenset({decode_rec.version}))
    )
    profile = Profile()
    profile.add_entry(by_version)
    profile.add_entry(Entry(root=member, scope=Scope(occurrences=(0,))))
    profile.add_entry(Entry(root=member, scope=Scope(device_part="strix-halo")))
    path = tmp_path / "profile.json"
    profile.save(path)
    loaded = Profile.load(path)
    assert loaded.entries() == profile.entries()
    found = list(candidates([Timed(decode_rec)], loaded, device))
    # Each held entry's root is proposed at each other scope, in its place.
    assert any(
        isinstance(e, AddEntry)
        and e.entry == by_version
        and e.replaces
        and all(r in loaded.entries() for r in e.replaces)
        and by_version in e.apply(loaded).entries()
        for e in found
    )


def test_a_shape_entry_s_versions_round_trip(tmp_path):
    """A shape entry scoped to graph versions keeps them through the profile's JSON, beside an unscoped one naming the same dims."""
    version = (("x", (8, 256), "bfloat16"),)
    profile = Profile()
    profile.add(GEMV, Scope(versions=frozenset({version})), M=256, tile_size_output=16)
    profile.add(GEMV, M=256, tile_size_output=32)
    path = tmp_path / "profile.json"
    profile.save(path)
    assert list(Profile.load(path)) == list(profile)


def test_what_no_call_runs_is_searched_over_by_none_and_kept_as_it_is(device):
    """Another graph's entry or shape entry, another version's and a value no call takes are set apart and returned after what the search keeps.

    A profile several graphs share (a model's 1B and 3B) holds them; ``fit``
    holds every entry to a call, so the search fits only what the calls run.
    """
    calls = [Timed(_gemv_decode(device))]
    other: Version = (("ids", (2048,), "int32"),)
    own = Entry(root=Region((Member(cls=GEMV, dims={"M": 2048, "K": 2048}),)))
    shape = Entry(root=Region((Member(cls=GEMV, dims={"M": 3072, "K": 3072}),)))
    scoped = dataclasses.replace(own, scope=Scope(versions=frozenset({other})))
    profile = Profile()
    for entry in (shape, own, scoped):
        profile.add_entry(entry)
    with pytest.raises(ValueError, match="matches none of the calls' steps"):
        fit(profile, calls, device)
    profile.add_schedule(Schedule(other, calls_per_command=2))
    profile.add_binding(Binding("rows", "runtime"))
    here = Scope(versions=frozenset({calls[0].recording.version}))
    profile.add(GEMV, M=2048, K=2048, tile_size_input=1)
    profile.add(GEMV, here, M=2048, K=2048, feed_b=True)
    profile.add(GEMV, M=3072, K=3072, tile_size_input=2)
    profile.add(GEMV, Scope(versions=frozenset({other})), feed_b=True)
    running, rest = partition(profile, calls, device)
    assert running.entries() == [own]
    assert not running.schedules() and not running.bindings()
    assert list(running) == [
        (GEMV, {"M": 2048, "K": 2048}, {"tile_size_input": 1}, Scope()),
        (GEMV, {"M": 2048, "K": 2048}, {"feed_b": True}, here),
    ]
    assert rest.entries() == [shape, scoped]
    assert rest.schedules() == profile.schedules()
    assert rest.bindings() == profile.bindings()
    assert list(rest) == [
        (GEMV, {"M": 3072, "K": 3072}, {"tile_size_input": 2}, Scope()),
        (GEMV, {}, {"feed_b": True}, Scope(versions=frozenset({other}))),
    ]
    assert fit(running, calls, device).ok
    assert search(calls, profile, device, budget_s=0.0) is profile
    joined = running.join(rest)
    assert joined.entries() == [own, shape, scoped]
    assert list(joined) == list(profile)


def test_a_first_round_s_edits_fit_on_a_decoder_s_tune_calls(tmp_path, device):
    """Each of the first edits ``candidates`` yields on a decoder's tune calls is fitted, refused or waits, and one fits.

    The small Llama's decode step and prompt chunk as its tune records them
    (``tune_calls``: drawn weights in a checkpoint of its shape, the draw rows
    Sample reads, the dimensions its fitted context sizes), from no profile:
    none raises, as an entry matching none of the calls would.
    """
    rng = np.random.default_rng(0)
    save_file(
        {
            name: (rng.standard_normal(shape) * 0.05).astype(bfloat16)
            for name, shape in shapes(SMALL).items()
        },
        tmp_path / "model.safetensors",
    )
    parser = argparse.ArgumentParser()
    _Small.tune_arguments(parser)
    args = parser.parse_args(
        ["--checkpoint", str(tmp_path), "--context", str(SMALL.prefill_chunk)]
    )
    calls = _Small.tune_calls(parser, args, Profile())
    assert [c.recording.version for c in calls] == [
        (),
        (("ids", (SMALL.prefill_chunk,), "int32"),),
    ]
    assert any(c.varying for c in calls)
    fitted = []
    for edit in itertools.islice(candidates(calls, Profile(), device), FIRST_EDITS):
        try:
            fitted.append(fit(edit.apply(Profile()), calls, device).ok)
        except NotImplementedError:
            fitted.append(None)
    assert len(fitted) == FIRST_EDITS
    assert any(fitted)


@pytest.mark.parametrize("other_k", [None, 256], ids=["alone", "beside_another_k"])
def test_a_member_names_no_dimension_a_host_sizes_where_the_rest_names_its_step_alone(
    other_k, device
):
    """A dimension a host sizes (``Timed.varying``: a model's fitted context) is left out of each member naming its step, so the entry applies at any context.

    It stays where the rest would name another step too: beside a GEMV of
    another K, a K-less member would match both.
    """
    ops = [GEMV(M=128, K=128).resolved(device)]
    if other_k is not None:
        ops.append(GEMV(M=128, K=other_k).resolved(device))
    steps = sequences.steps(
        *((op, f"A{i}", f"B{i}", f"C{i}") for i, op in enumerate(ops))
    )
    recording = Recording.of_steps(
        "sized",
        steps,
        [f"{x}{i}" for i in range(len(ops)) for x in "AB"],
        [f"C{i}" for i in range(len(ops))],
    )
    varying = {
        (type(op), tuple(Profile.dims(type(op), vars(op)).items())): frozenset({"K"})
        for op in ops
    }
    named = [
        m
        for e in candidates([Timed(recording, varying=varying)], Profile(), device)
        if isinstance(e, AddEntry)
        for m in e.entry.root.steps()
    ]
    assert named
    assert all(("K" in m.dims) == (other_k is not None) for m in named)


_DECODE: Version = ()
_PROMPT: Version = (("ids", (2048,), "int32"),)


def test_a_version_gaining_beyond_its_noise_gains_however_little_its_time_weighs():
    """A decode step 1% faster at four standard errors gains beside a prompt chunk fifty times longer, unchanged within its noise.

    Pooled by time the two run 0.9998 as long: a fixed share of the whole
    would keep nothing a decode step alone gains.
    """
    decode = CallTime(_DECODE, base_us=40_000.0, delta_us=-400.0, noise_us=100.0)
    prompt = CallTime(_PROMPT, base_us=2_000_000.0, delta_us=300.0, noise_us=2_000.0)
    measured = Measured(0.9998, 2.0397, 2.04, (decode, prompt))
    assert measured.gains
    assert measured.gaining == {_DECODE}
    assert measured.change < 0


def test_a_version_slower_beyond_its_noise_keeps_a_gain_elsewhere_from_counting():
    """A decode gain beside a prompt chunk slower beyond its noise does not gain; the decode step's version is the one it gains in."""
    decode = CallTime(_DECODE, base_us=40_000.0, delta_us=-4_000.0, noise_us=100.0)
    prompt = CallTime(_PROMPT, base_us=2_000_000.0, delta_us=10_000.0, noise_us=2_000.0)
    measured = Measured(1.003, 2.046, 2.04, (decode, prompt))
    assert not measured.gains
    assert measured.gaining == {_DECODE}


def test_a_call_built_alike_both_ways_is_not_timed(device):
    """``measure`` of a profile against itself: every call builds alike, so none is timed (no device runs) and none changes."""
    calls = [Timed(_gemv_decode(device))]
    measured = measure(Profile(), Profile(), calls, device)
    (call,) = measured.calls
    assert (call.delta_us, call.noise_us, call.base_us) == (0.0, 0.0, 0.0)
    assert not call.gains and not call.loses and not measured.gains
    assert measured.ratio == 1.0 and measured.seconds == 0.0


class _TwoBound(iron.Graph):
    """An add, then an add of that, over the first ``n`` rows: both steps' work follows ``n``."""

    def body(self, x, b, c, *, n: Scratchpad[np.int32]):
        y = ElementwiseAdd.step(x[:n], b[:n], tile_size=256)
        return ElementwiseAdd.step(y, c[:n], tile_size=256)


def test_a_fusion_of_steps_a_context_sizes_is_priced_at_every_point(device):
    """Fusing two steps the context sizes saves a round trip that grows with it, as deepening an edge of the fusion changes what grows: no fixed cost, though neither step's design changes; the shortest point is the least by value, wherever it is listed."""
    recording = _TwoBound().record(x=(64, 256), b=(64, 256), c=(64, 256))
    call = Timed(recording, points=(Point(0.5, {"n": 64}), Point(0.5, {"n": 2})))
    fusion = next(
        e
        for e in candidates([call], Profile(), device)
        if isinstance(e, AddEntry)
        and isinstance(e.entry.root, Region)
        and e.entry.root.edges
    )
    before, after = (
        Applied.of(call, p, device) for p in (Profile(), fusion.apply(Profile()))
    )
    assert [f.steps for f in after.fused] == [(0, 1)]
    assert fixed_cost(call, before, before, device)
    assert not fixed_cost(call, before, after, device)
    assert call.shortest().points == [Point(1.0, {"n": 2})]
    # A deeper edge in the kept fusion: the same steps fused, at another depth.
    kept = fusion.apply(Profile())
    deeper = next(
        Applied.of(call, e.apply(kept), device)
        for e in candidates([call], kept, device)
        if isinstance(e, DepthEdge)
    )
    assert [f.steps for f in deeper.fused] == [(0, 1)]
    assert not fixed_cost(call, after, deeper, device)


def test_an_edit_scoped_to_versions_is_known_by_one_repr_in_every_run():
    """An entry scoped to three versions, its edit's repr in runs hashing strings differently (``PYTHONHASHSEED``): one repr, so a hung edit kept by it is known on ``--resume``."""
    code = (
        "from iron.common.declare.composition import Entry, Member, Scope;"
        "from iron.operators import GEMV;"
        "from iron.tune.search import AddEntry;"
        "versions = frozenset(((('ids', (n,), 'int32'),) for n in (1, 64, 128)));"
        "print(repr(AddEntry(Entry(Member(GEMV, {'M': 256}), Scope(versions=versions)),"
        " frozenset({0}))))"
    )
    printed = {
        subprocess.run(
            [sys.executable, "-c", code],
            env=os.environ | {"PYTHONHASHSEED": seed},
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        for seed in ("1", "2", "3")
    }
    assert len(printed) == 1


def test_an_edit_that_timed_the_device_out_is_never_priced_again(tmp_path, device):
    """Every edit ``candidates`` offers, each kept as having timed the device out (``search``'s ``hung``): the search prices none, building nothing, and returns its start."""
    recording = gemv_silu_mul_recording(
        "hung", *(op.resolved(device) for op in gemv_silu_mul(256, 1, 64))
    )
    calls = [Timed(recording)]
    start = Profile()
    hung = tmp_path / "npu.found.hung.json"
    hung.write_text(
        "".join(json.dumps(repr(e)) + "\n" for e in candidates(calls, start, device))
    )
    assert search(calls, start, device, hung=hung) is start


def test_a_call_timed_once_neither_gains_nor_hides_a_loss():
    """With no noise to judge (one round), a faster call does not gain and a slower one loses."""
    faster = CallTime(_DECODE, base_us=100.0, delta_us=-50.0, noise_us=None)
    slower = CallTime(_DECODE, base_us=100.0, delta_us=1.0, noise_us=None)
    assert not faster.gains and not faster.loses
    assert slower.loses


def test_a_shape_a_host_sizes_that_an_entry_names_is_proposed_no_substitute(device):
    """Decode attention's K.q, Softmax and V.p held as a region, V.p's K a dimension the host sizes: its shape is named by the region, so no graph is proposed in its place, as with K unsized."""
    qk, softmax, pv = toys_composition.decode_attention_ops(128, 64, 32)
    recording = toys_composition.decode_attention_recording("sized", qk, softmax, pv)
    (region,) = [
        e
        for e in candidates([Timed(recording)], Profile(), device)
        if isinstance(e, AddEntry)
        and not isinstance(e, Balance)
        and isinstance(e.entry.root, Region)
        and [m.cls for m in e.entry.root.steps()] == [GEMV, Softmax, GEMV]
        and not any(m.tunables for m in e.entry.root.steps())
    ]
    resolved = recording.steps[2].op.resolved(device)
    sized = {
        (type(resolved), tuple(Profile.dims(type(resolved), vars(resolved)).items())): (
            frozenset({"K"})
        )
    }
    held = region.apply(Profile())
    calls = [Timed(recording, varying=sized)]
    assert not [e for e in candidates(calls, held, device) if isinstance(e, Substitute)]


def test_two_revisions_of_one_entry_in_a_round_give_way_to_the_first(device):
    """Two edits revising one held entry (a scope and another scope, as two widths would) never both apply: the second, applied after the first, gives way.

    The search prices each against the round's base and takes them in turn;
    one whose entry an earlier take replaced raises, so two revisions of one
    region are never kept together unpriced.
    """
    recording = toys_schedule.Alternating(2).record(x=(2048,))
    relu, tanh = (member(recording.steps[s].op) for s in (0, 1))
    held = Entry(
        root=Region(
            parts=(relu, tanh), edges=(Edge(0, "y", 1, "x", kind=EdgeKind.STREAM),)
        )
    )
    profile = Profile()
    profile.add_entry(held)
    first, second = itertools.islice(
        (
            e
            for e in candidates([Timed(recording)], profile, device)
            if isinstance(e, AddEntry) and e.replaces == (held,)
        ),
        2,
    )
    taken = first.apply(profile)
    assert taken.entries() == [first.entry]
    with pytest.raises(ValueError):
        second.apply(taken)


def test_entries_scoped_to_two_parts_are_each_fitted_on_their_part(device):
    """Two entries composing the same window, each scoped to its own device part: each part's build is fitted apart, and a refusal names its part.

    No build applies both, so their union is fitted by no part: the second,
    its GEMV wider than the device, is refused on its own part.
    """
    gemv, silu, mul = gemv_silu_mul(M=256, cols=4, tile=64)
    recording = gemv_silu_mul_recording("parts_fitted", gemv, silu, mul)
    edges = (
        Edge(0, "C", 1, "x", kind=EdgeKind.STREAM),
        Edge(1, "y", 2, "a", kind=EdgeKind.STREAM),
    )
    wider = 2 * get_target_model(device.resolve()).columns()
    fitting = Region(parts=(member(gemv), member(silu), member(mul)), edges=edges)
    too_wide = Region(
        parts=(
            dataclasses.replace(member(gemv), tunables={"num_aie_columns": wider}),
            member(silu),
            member(mul),
        ),
        edges=edges,
    )
    alone = Profile()
    alone.add_entry(Entry(root=fitting, scope=Scope(device_part="strix-halo")))
    assert fit(alone, [Timed(recording)], device).ok
    profile = Profile()
    profile.add_entry(Entry(root=fitting, scope=Scope(device_part="strix-halo")))
    profile.add_entry(Entry(root=too_wide, scope=Scope(device_part="krackan")))
    result = fit(profile, [Timed(recording)], device)
    assert not result.ok
    assert "on krackan" in (result.why or "")


@pytest.mark.supported_devices("npu1", "npu2")
def test_an_entry_scoped_to_one_run_composes_that_run_alone(device):
    """A region scoped to the last of its four runs (``Scope.occurrences``) fuses that run alone, the others as recorded, bit-identical to the untuned build."""
    recording = toys_schedule.Alternating(2).record(x=(2048,))
    relu, tanh = (member(recording.steps[s].op) for s in (0, 1))
    region = Region(
        parts=(relu, tanh), edges=(Edge(0, "y", 1, "x", kind=EdgeKind.STREAM),)
    )
    profile = Profile()
    profile.add_entry(Entry(root=region, scope=Scope(occurrences=(3,))))
    assert [f.steps for f in composed(recording, profile)[1]] == [(6, 7)]
    result = check(profile, Profile(), [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


def test_a_value_bound_at_compile_time_is_fixed_in_a_design_per_value(device):
    """``candidates`` binds a value taking three values at compile time, a design each; each fixes it, reading no word for it, but at 0, where the call idles.

    ``BoundRows``'s ``n`` takes 0, 1 or 2: the design at 1 and at 2 is the add
    over that many rows whole, and at 0 the add as recorded, ``n`` read per
    call so the call runs none of it (``Plan.idle``).
    """
    recording = BoundRows().record(x=(2, 256), b=(2, 256))
    (edit,) = itertools.islice(
        (
            e
            for e in candidates([Timed(recording)], Profile(), device)
            if isinstance(e, BindValue) and e.binding == Binding("n", "compile")
        ),
        1,
    )
    profile = edit.apply(Profile())
    assert profile.bindings() == [Binding("n", "compile")]
    (variants,) = profile.variants()
    assert [box for box, _ in variants.ranges] == [((0, 0),), ((1, 1),), ((2, 2),)]
    assert fit(profile, [Timed(recording, values={"n": 2})], device).ok
    for n, size, read in ((0, 512, ["valid"]), (1, 256, []), (2, 512, [])):
        design, chosen = recording.selected(profile, {"n": n})
        (step,) = design.steps
        assert step.op.size == size
        assert [v.name for v in step.op.values if v.name == "valid"] == read
        assert chosen.bindings() == []


@pytest.mark.supported_devices("npu1", "npu2")
def test_a_value_bound_at_compile_time_is_bit_identical_to_run_time(device):
    """``n`` bound at compile time, a design per value, is bit-identical to the one design reading it per call, at each value (0 idling)."""
    recording = BoundRows().record(x=(2, 256), b=(2, 256))
    entries = [
        Entry(root=Member(cls=ElementwiseAdd, dims={"size": size}))
        for size in (512, 256, 512)
    ]
    profile = Profile()
    profile.add_variants(
        Variants(
            values=("n",),
            ranges=tuple(
                (((n, n),), entry) for n, entry in zip(range(3), entries, strict=True)
            ),
        )
    )
    profile.add_binding(Binding("n", "compile"))
    for n in (2, 1, 0):
        call = Timed(recording, values={"n": n})
        result = check(profile, Profile(), [call], device, Refinement.EXACT)
        assert result.ok, f"n = {n}: {result.why}"


@pytest.mark.supported_devices("npu1", "npu2")
def test_a_step_bounded_to_nothing_is_not_dispatched_on_an_xclbin_per_step(device):
    """``BoundRows`` at ``n`` = 0, an xclbin per step, dispatches none of its add, as a full ELF idles its command: bit-identical to the untuned build.

    A dispatch at 0 rows would refuse its transfers' sizes.
    """
    recording = BoundRows().record(x=(2, 256), b=(2, 256))
    profile = Profile()
    profile.add_schedule(Schedule(version=recording.version, packaging="xclbin"))
    calls = [Timed(recording, values={"n": n}) for n in (0, 2)]
    result = check(profile, Profile(), calls, device, Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.supported_devices("npu1", "npu2")
def test_a_fused_dispatch_with_some_members_bounded_to_nothing_runs_on_an_xclbin_per_step(
    device,
):
    """Two bounded ``add -> mul`` chains fused in one region, an xclbin per step, one at 0 elements and one with work: bit-identical to the untuned build.

    It is one dispatch, and it cannot be skipped (84b364ee skips only one whose steps all
    idle); its transfers sized to nothing are mlir-aie's to skip (#26).
    """
    recording = toys_dataflow.TwoBoundedChains().record(
        a=(1024,), b=(1024,), c=(1024,), d=(1024,), e=(1024,), f=(1024,)
    )
    profile = Profile()
    profile.add_entry(
        Entry(
            Region(
                tuple(member(s.op) for s in recording.steps),
                (Edge(0, "y", 1, "a"), Edge(2, "y", 3, "a")),
            )
        )
    )
    profile.add_schedule(Schedule(version=recording.version, packaging="xclbin"))
    calls = [
        Timed(recording, values=values)
        for values in ({"n": 0, "m": 512}, {"n": 384, "m": 0}, {"n": 1024, "m": 128})
    ]
    result = check(profile, Profile(), calls, device, Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.supported_devices("npu1", "npu2")
def test_a_compiled_graph_runs_each_call_on_its_ranges_design(device):
    """``Graph.compile`` builds a design per range of a profile's variants and per value it binds at compile time: bit-identical to the graph compiled plain.

    Each call runs on its own range's design.

    ``BoundRows``' ``n`` bound at compile time (a design for 1, one for 2, and
    0 as recorded, idling), and ``RangedPair``'s ``rows`` split at 256.
    """
    rng = np.random.default_rng(0)
    entries = [
        Entry(root=Member(cls=ElementwiseAdd, dims={"size": size}))
        for size in (512, 256, 512)
    ]
    fixed = Profile()
    fixed.add_variants(
        Variants(
            values=("n",),
            ranges=tuple(
                (((n, n),), entry) for n, entry in zip(range(3), entries, strict=True)
            ),
        )
    )
    fixed.add_binding(Binding("n", "compile"))
    tuned, plain = BoundRows(), BoundRows()
    tuned.profile = fixed
    shapes = dict(x=(2, 256), b=(2, 256))
    version, alone = tuned.compile(**shapes), plain.compile(**shapes)
    assert len(version.ranged) == 2
    x, b = (small_integer_weight((2, 256), k) for k in (2, 3))
    for n in (2, 1, 0):
        got, want = version(x, b, n=n), alone(x, b, n=n)
        assert np.array_equal(
            np.asarray(got)[: n * 256].view(np.uint16),
            np.asarray(want)[: n * 256].view(np.uint16),
        ), f"n = {n}"
    split = Profile()
    split.add_variants(_split_at_256())
    tuned, plain = RangedPair(K=256, N=256), RangedPair(K=256, N=256)
    tuned.profile = split
    shapes = dict(x=(2048, 256), w=(256, 256), y=(2048,))
    version, alone = tuned.compile(**shapes), plain.compile(**shapes)
    assert len(version.ranged) == 1
    x = rng.standard_normal((2048, 256)).astype(np.float32).astype(bfloat16)
    w = rng.standard_normal((256, 256)).astype(np.float32).astype(bfloat16)
    y = rng.standard_normal(2048).astype(np.float32).astype(bfloat16)
    for rows in (128, 1024):
        got = version(x, w, y, rows=rows, valid=256)
        want = alone(x, w, y, rows=rows, valid=256)
        for g, e in zip(got, want, strict=True):
            assert np.array_equal(
                np.asarray(g)[:rows].view(np.uint16),
                np.asarray(e)[:rows].view(np.uint16),
            ), f"rows = {rows}"


def test_a_design_per_range_round_trips_as_variants(tmp_path, device):
    """A design per range of a per-call value (``Variants``), boundaries from a grid, round-trips and is proposed."""
    g = RangedPair(K=256, N=256)
    recording = g.record(x=(2048, 256), w=(256, 256), y=(2048,))
    small = Entry(root=Member(cls=GEMM, dims={"M": 256, "K": 256, "N": 256}))
    large = Entry(root=Member(cls=GEMM, dims={"M": 2048, "K": 256, "N": 256}))
    variants = Variants(
        values=("rows",),
        ranges=(
            (((0, 256),), small),
            (((257, 2048),), large),
        ),
    )
    profile = Profile()
    profile.add_variants(variants)
    path = tmp_path / "profile.json"
    profile.save(path)
    loaded = Profile.load(path)
    assert loaded.variants() == [variants]
    # Proposed from a profile varying nothing yet, each range's entry the GEMM
    # at its capacity, as candidates names a step (all of its dims).
    found = list(candidates([Timed(recording)], Profile(), device))
    assert any(
        isinstance(e, AddVariants)
        and e.variants.values == variants.values
        and [box for box, _ in e.variants.ranges] == [box for box, _ in variants.ranges]
        and [(r.root.cls, r.root.dims["M"]) for _, r in e.variants.ranges]
        == [(r.root.cls, r.root.dims["M"]) for _, r in variants.ranges]
        for e in found
    )


def test_a_binding_names_how_a_per_call_value_reaches_the_design(tmp_path, device):
    """A per-call value's binding (compile, runtime, per_range) round-trips, and ``candidates`` proposes each."""
    g = RangedPair(K=256, N=256)
    recording = g.record(x=(2048, 256), w=(256, 256), y=(2048,))
    compile_bound = Binding(value="rows", how="compile")
    runtime_bound = Binding(value="valid", how="runtime")
    profile = Profile()
    # A design per range of rows, which a per-range binding selects.
    profile.add_variants(_split_at_256())
    profile.add_binding(compile_bound)
    profile.add_binding(runtime_bound)
    path = tmp_path / "profile.json"
    profile.save(path)
    loaded = Profile.load(path)
    assert loaded.bindings() == [compile_bound, runtime_bound]
    found = list(candidates([Timed(recording)], loaded, device))
    assert any(
        Binding(value="rows", how="per_range") in e.apply(Profile()).bindings()
        for e in found
    )


@pytest.mark.supported_devices("npu1", "npu2")
def test_a_variant_is_bit_identical_to_the_untuned_build_on_both_sides_of_its_boundary(
    device,
):
    """A variant is bit-identical to the single bounded baseline at each side of its boundary.

    A call's ``values`` carries ``rows`` at one specific number: one call at 256 (the
    small variant's own range, the graph re-recorded at 256 rows of ``x``) and one at
    257 (the large variant's), both held to the one baseline design bounded at the full
    2048. ``valid``, which no variant is over, is at its full 256 in both.
    """
    g = RangedPair(K=256, N=256)
    recording = g.record(x=(2048, 256), w=(256, 256), y=(2048,))
    baseline = Profile()
    baseline.add(GEMM, M=2048, K=256, N=256, tile_m=64)
    small = Entry(root=Member(cls=GEMM, dims={"M": 256, "K": 256, "N": 256}))
    large = Entry(root=Member(cls=GEMM, dims={"M": 2048, "K": 256, "N": 256}))
    variants = Variants(
        values=("rows",), ranges=((((0, 256),), small), (((257, 2048),), large))
    )
    tuned = Profile()
    tuned.add_variants(variants)
    at_small = Timed(recording, values={"rows": 256, "valid": 256})
    at_large = Timed(recording, values={"rows": 257, "valid": 256})
    for call in (at_small, at_large):
        result = check(tuned, baseline, [call], device, refinement=Refinement.EXACT)
        assert result.ok, result.why


@pytest.mark.supported_devices("npu1", "npu2")
def test_a_derived_chunk_size_is_checked_against_its_base(device):
    """``Schedule.size`` naming a smaller derived chunk is bit-identical against the chunk's own base, run at the full length.

    Running fewer rows of a prompt chunk is a shorter call, not a reordered reduction, so
    this is held to bit identity. The half chunk is the graph re-recorded at four of the
    chunk's eight rows, run twice over them.
    """
    chunk = _Projection(2048, 2048).record(x=(8, 2048))
    base = Profile()
    derived = Profile()
    derived.add_schedule(Schedule(version=chunk.version, size="half_chunk"))
    result = check(derived, base, [Timed(chunk)], device, refinement=Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.extensive
@pytest.mark.supported_devices("npu1", "npu2")
def test_a_boundary_is_kept_only_where_its_saving_beats_a_switch_and_one_more_design(
    device,
):
    """The tuner keeps a boundary only where the calls it serves gain over the single bounded design plus a switch and a compile.

    The split is sized so that its small side is clearly faster than the single design
    bounded at the full 2048 (``measure``'s ratio under 0.95), so ``search`` must keep it.
    The call runs most of its points at 256 rows and some at 1024. ``search`` keeps
    the split over ``rows`` that pays most, at a power of two from 256 up so the
    256-row point runs on a design smaller than the bounded one: on npu2, at 1024,
    both points on its 1024-row design with no switch between calls.
    """
    g = RangedPair(K=256, N=256)
    recording = g.record(x=(2048, 256), w=(256, 256), y=(2048,))
    points = (Point(0.9, {"rows": 256}), Point(0.1, {"rows": 1024}))
    calls = [Timed(recording, values={"rows": 256, "valid": 256}, points=points)]
    start = Profile()
    with_entry = Profile()
    with_entry.add_variants(_split_at_256())
    ratio = measure(with_entry, start, calls, device).ratio
    assert ratio < 0.95
    # On a warm build cache search reaches and prices its splits in about 190 s.
    tuned = search(calls, start, device, budget_s=300.0)
    (kept,) = tuned.variants()
    assert kept.values == ("rows",)
    (((_, boundary),), _), _ = kept.ranges
    assert boundary in (256, 512, 1024)


@pytest.mark.parametrize(
    "order",
    [
        "read_before_last_write",
        "read_unwritten_part",
        "read_after_writes",
        "read_written_part_first",
        "unwritten_part_unread",
    ],
)
def test_an_output_read_where_a_call_has_not_written_it_breaks_a_merge(device, order):
    """A returned output written in parts outlasts the call where a step reads part of it this call has not yet written.

    Read before the write of its second half, or a half no step writes, each call reads
    what the call before left there, so merging calls is refused before any build.
    Read only where this call already wrote it, or with a half no step writes and none
    reads, it is the host's after each call, and the merge waits on what is not built
    rather than being refused.
    """
    add = ElementwiseAdd(size=256, tile_size=128, num_aie_columns=1)
    first, second = BufferRef("out", 0, 512), BufferRef("out", 512, 512)
    writes = [
        SequenceStep(add, (BufferRef("x"), BufferRef("x"), first)),
        SequenceStep(add, (BufferRef("x"), BufferRef("x"), second)),
    ]
    reads = SequenceStep(add, (BufferRef("x"), second, BufferRef("t")))
    reads_first = SequenceStep(add, (BufferRef("x"), first, BufferRef("t")))
    steps = {
        "read_before_last_write": [writes[0], reads, writes[1]],
        "read_unwritten_part": [writes[0], reads],
        "read_after_writes": [*writes, reads],
        "read_written_part_first": [writes[0], reads_first, writes[1]],
        "unwritten_part_unread": [writes[0], reads_first],
    }[order]
    recording = Recording.of_steps(
        "halves", steps, ["x"], ["out", "t"], pinned={"out": 1024}
    )
    profile = Profile()
    profile.add_schedule(Schedule(version=recording.version, size="merged_2x"))
    if order in (
        "read_after_writes",
        "read_written_part_first",
        "unwritten_part_unread",
    ):
        with pytest.raises(NotImplementedError, match="part of out"):
            fit(profile, [Timed(recording)], device)
        return
    result = fit(profile, [Timed(recording)], device)
    assert not result.ok
    assert result.stage == "analysis"
    assert "breaks a dependence" in (result.why or "")


def test_outputs_read_only_where_written_are_found_together(device):
    """Each returned output's reads are held to the bytes written before them, every output in one pass.

    ``out`` is written in two touching halves and then read across both, so
    its reads are covered; ``u`` is read before its one write.
    """
    add = ElementwiseAdd(size=256, tile_size=128, num_aie_columns=1)
    whole, first, second = (
        BufferRef("out", 256, 512),
        BufferRef("out", 0, 512),
        BufferRef("out", 512, 512),
    )
    steps = [
        SequenceStep(add, (BufferRef("x"), BufferRef("x"), first)),
        SequenceStep(add, (BufferRef("x"), BufferRef("u"), BufferRef("t"))),
        SequenceStep(add, (BufferRef("x"), BufferRef("x"), second)),
        SequenceStep(add, (whole, BufferRef("x"), BufferRef("u"))),
    ]
    recording = Recording.of_steps(
        "halves_and_late", steps, ["x"], ["out", "t", "u"], pinned={"out": 1024}
    )
    assert recording.reads_only_written({"out", "u"}) == {"out"}


def test_a_call_whose_points_span_more_than_one_range_is_refused_before_any_build(
    device,
):
    """A call at ``rows=256`` timed at 64 and at 1024 would run the 256-row design past its capacity: refused, not built."""
    g = RangedPair(K=256, N=256)
    recording = g.record(x=(2048, 256), w=(256, 256), y=(2048,))
    small = Entry(root=Member(cls=GEMM, dims={"M": 256, "K": 256, "N": 256}))
    large = Entry(root=Member(cls=GEMM, dims={"M": 2048, "K": 256, "N": 256}))
    tuned = Profile()
    tuned.add_variants(
        Variants(
            values=("rows",), ranges=((((0, 256),), small), (((257, 2048),), large))
        )
    )
    points = (Point(0.5, {"rows": 64}), Point(0.5, {"rows": 1024}))
    call = Timed(recording, values={"rows": 256, "valid": 256}, points=points)
    with pytest.raises(NotImplementedError, match="span more than one range"):
        Applied.of(call, tuned, device)
    within = Timed(recording, values={"rows": 256, "valid": 256}, points=points[:1])
    assert Applied.of(within, tuned, device).recording.steps[0].op.M == 256


def test_a_range_whose_capacity_the_graph_cannot_record_is_refused(device):
    """A range up to 100 rows records a GEMM of 100 rows, which GEMM refuses: a design not legal at that capacity, refused before any build."""
    g = RangedPair(K=256, N=256)
    recording = g.record(x=(2048, 256), w=(256, 256), y=(2048,))
    small = Entry(root=Member(cls=GEMM, dims={"M": 100, "K": 256, "N": 256}))
    large = Entry(root=Member(cls=GEMM, dims={"M": 2048, "K": 256, "N": 256}))
    profile = Profile()
    profile.add_variants(
        Variants(
            values=("rows",), ranges=((((0, 100),), small), (((101, 2048),), large))
        )
    )
    result = fit(profile, [Timed(recording)], device)
    assert not result.ok
    assert result.stage == "counts"
    assert "not legal" in (result.why or "")


def test_a_call_whose_points_span_more_than_one_range_fits(device):
    """A call timed at 64 and at 1024 runs each point on its own range's design, each fitted at its capacity, so ``fit`` admits it."""
    g = RangedPair(K=256, N=256)
    recording = g.record(x=(2048, 256), w=(256, 256), y=(2048,))
    tuned = Profile()
    tuned.add_variants(_split_at_256())
    points = (Point(0.5, {"rows": 64}), Point(0.5, {"rows": 1024}))
    call = Timed(recording, values={"rows": 256, "valid": 256}, points=points)
    assert fit(tuned, [call], device).ok
    bare = Timed(recording)
    with pytest.raises(NotImplementedError, match="does not give rows"):
        fit(tuned, [bare], device)


def test_a_split_both_versions_take_is_fitted_beside_what_only_one_takes(device):
    """Two versions split at 256 rows, the narrower one scheduled and its copy packed: each range's design takes what its own version does.

    The narrower version's schedule and pack name none of the wider one's
    steps, so the wider one's designs are fitted without them; the calls as a
    whole are still held to matching every entry.
    """
    g = RangedPair(K=256, N=256)
    wide = g.record(x=(2048, 256), w=(256, 256), y=(2048,))
    narrow = g.record(x=(2048, 256), w=(256, 256), y=(1024,))
    calls = [
        Timed(wide, values={"rows": 256, "valid": 256}),
        Timed(narrow, values={"rows": 256, "valid": 128}),
    ]
    profile = Profile()
    profile.add_variants(_split_at_256())
    profile.add_schedule(Schedule(version=narrow.version))
    profile.add_entry(Entry(Region(parts=(member(narrow.steps[1].op),))))
    result = fit(profile, calls, device)
    assert result.ok, result.why
    with pytest.raises(ValueError, match="matches none of the calls' steps"):
        fit(profile, calls[:1], device)


class _NormThenNorm(iron.Graph):
    """A norm over the first ``n`` rows of ``x`` on one lane, then a norm of those rows on the lanes its profile gives."""

    def body(self, x, *, n: Scratchpad[np.int32]):
        return LayerNorm.step(RMSNorm.step(x[:n], num_aie_columns=1))


def _norms_split_at(top: int) -> tuple[Recording, Profile]:
    """Return ``_NormThenNorm`` over 8 rows held in L1 8 deep, its second norm on one lane below ``top`` rows and on two from ``top`` up."""
    recording = _NormThenNorm().record(x=(8, 256))
    region = Region(
        tuple(member(s.op) for s in recording.steps), (Edge(0, "y", 1, "x"),)
    )
    below, full = (
        Profile.dims(LayerNorm, vars(r.steps[1].op))
        for r in (recording.at_capacity({"n": top - 1}), recording)
    )
    profile = Profile()
    profile.add(LayerNorm, num_aie_columns=1)
    profile.add_entry(Entry(region.held(0, Hold.L1).deepened(0, 8)))
    profile.add_variants(
        Variants(
            values=("n",),
            ranges=(
                (
                    ((0, top - 1),),
                    Entry(Member(LayerNorm, below, {"num_aie_columns": 1})),
                ),
                (((top, 8),), Entry(Member(LayerNorm, full, {"num_aie_columns": 2}))),
            ),
        )
    )
    return recording, profile


def test_a_shape_entry_every_range_overrides_is_fitted_as_the_ranges_designs(device):
    """The second norm's shape entry at three columns, which its rows do not split, under each range's pick: fit takes each range's design, as the build does.

    Each range picks one or two columns. A call its variants range over runs
    only its ranges' designs, each at its pick; the entry alone is never
    built.
    """
    recording = _NormThenNorm().record(x=(8, 256))
    below, full = (
        Profile.dims(LayerNorm, vars(r.steps[1].op))
        for r in (recording.at_capacity({"n": 3}), recording)
    )
    profile = Profile()
    profile.add(LayerNorm, num_aie_columns=3)
    profile.add_variants(
        Variants(
            values=("n",),
            ranges=(
                (((0, 3),), Entry(Member(LayerNorm, below, {"num_aie_columns": 1}))),
                (((4, 8),), Entry(Member(LayerNorm, full, {"num_aie_columns": 2}))),
            ),
        )
    )
    for n, widths in ((3, [1, 1]), (8, [1, 2])):
        result = fit(profile, [Timed(recording, {"n": n})], device)
        assert result.ok, result.why
        built = Applied.of(Timed(recording, {"n": n}), profile, device).recording
        assert [s.op.resolved(device).num_aie_columns for s in built.steps] == widths


def test_a_ranges_design_balances_only_at_its_own_values(device):
    """Split at 8 rows: the top design's second norm on two lanes balances only at an even ``n``, and runs at 8 alone.

    Below 8 the one-lane design runs, so nothing refuses the split at 1.
    Held 8 deep, the whole call one core runs in turn; what still waits is
    the top design's restage held in L1 under a bound, which ``Staging``
    does not plan.
    """
    recording, profile = _norms_split_at(8)
    with pytest.raises(NotImplementedError, match="Staging does not plan"):
        fit(profile, [Timed(recording, {"n": 8})], device)


def test_a_ranges_design_is_held_at_each_of_its_own_values(device):
    """Split at 7 rows: the top design runs at 7 and 8, and at 7 one of its two lanes waits on a row its producer never writes."""
    recording, profile = _norms_split_at(7)
    result = fit(profile, [Timed(recording, {"n": 8})], device)
    assert not result.ok
    assert result.stage == "analysis"
    assert "its range ((7, 8),): at n = 7," in (result.why or "")


class _PairWhole(iron.Graph):
    """``RangedPair``'s projection and copy with no per-call value."""

    def body(self, x, w, y):
        projected = GEMM.step(x, w, b_col_maj=True, precision=Precision.MEDIUM)
        return projected, Copy.step(y.reshape(y.shape[0] // 8, 8))


def test_a_ranges_design_takes_an_entry_another_call_names_where_its_capacity_matches(
    device,
):
    """A pack named at 256 rows, another call's own steps, beside a split at 256: the lower design, at 256 rows, takes it too, as its build does.

    Its GEMM reads ``rows`` at run time, a dispatch parameter on an xclbin
    per step, which a pack does not carry: the split is refused there.
    """
    ranged = RangedPair(K=256, N=256).record(x=(2048, 256), w=(256, 256), y=(2048,))
    whole = _PairWhole().record(x=(256, 256), w=(256, 256), y=(2048,))
    pack = Region(
        parts=(
            Member(cls=GEMM, dims={"M": 256, "K": 256, "N": 256}),
            Member(
                cls=Copy, dims={"input_buffer_size": 2048, "output_buffer_size": 2048}
            ),
        )
    )
    profile = Profile()
    profile.add_entry(Entry(root=pack))
    profile.add_binding(Binding(value="rows", how="runtime"))
    profile.add_schedule(Schedule(version=ranged.version, packaging="xclbin"))
    profile.add_variants(_split_at_256())
    calls = [Timed(ranged, values={"rows": 256, "valid": 256}), Timed(whole)]
    result = fit(profile, calls, device)
    assert not result.ok
    assert "its range ((0, 256),)" in (result.why or "")
    assert "which a pack does not carry" in (result.why or "")
    # Its steps alone are refused: no hold of its edges is a stepping stone.
    assert not result.held


def _packed(recording) -> Entry:
    """Return RangedPair's GEMM and copy as one pack (a region of no edges), named at the recording's shapes."""
    return Entry(Region(parts=tuple(member(s.op) for s in recording.steps)))


def test_a_value_compiled_in_another_version_is_read_at_run_time_by_a_pack(device):
    """``rows`` bound at compile time for another version alone: ``RangedPair``'s pack on an xclbin per step still reads it at run time, a dispatch parameter a pack does not carry."""
    ranged = RangedPair(K=256, N=256).record(x=(2048, 256), w=(256, 256), y=(2048,))
    whole = _PairWhole().record(x=(256, 256), w=(256, 256), y=(2048,))
    profile = Profile()
    profile.add_entry(_packed(ranged))
    profile.add_binding(
        Binding(value="rows", how="compile", versions=frozenset({whole.version}))
    )
    profile.add_schedule(Schedule(version=ranged.version, packaging="xclbin"))
    calls = [Timed(ranged, values={"rows": 256, "valid": 256}), Timed(whole)]
    result = fit(profile, calls, device)
    assert not result.ok
    assert "reads per-call value 'rows' at run time" in (result.why or "")


def test_a_design_per_range_keeps_what_the_profile_composes_at_its_capacity(device):
    """A pack naming the 2048-row GEMM is named again at 256 rows in the design below the boundary, so the range keeps it."""
    g = RangedPair(K=256, N=256)
    recording = g.record(x=(2048, 256), w=(256, 256), y=(2048,))
    profile = Profile()
    profile.add_entry(_packed(recording))
    profile.add_variants(_split_at_256())
    variant, chosen = recording.selected(profile, {"rows": 128, "valid": 256})
    (entry,) = chosen.entries()
    assert [m.dims["M"] for m in entry.root.steps() if m.cls is GEMM] == [256]
    assert variant.occurrences(entry) == ((0, 1),)
    full, kept = recording.selected(profile, {"rows": 1024, "valid": 256})
    assert full is recording and kept.entries() == profile.entries()


def test_pruning_keeps_an_entry_only_an_untimed_range_composes(device):
    """The pack named at 2048 rows, then at 256, beside the split at 256, the call timed at 128 rows alone: pruning keeps the pack at 2048, which the range above composes, and drops the one at 256.

    Below the boundary the pack at 2048 is named again at 256 rows, ahead of
    the one at 256, which composes nowhere there; above it, where no point is
    timed, the pack at 256 matches nothing and the pack at 2048 composes.
    """
    recording = RangedPair(K=256, N=256).record(x=(2048, 256), w=(256, 256), y=(2048,))
    copy = Member(
        cls=Copy, dims={"input_buffer_size": 2048, "output_buffer_size": 2048}
    )
    full, low = (
        Entry(Region(parts=(Member(cls=GEMM, dims={"M": M, "K": 256, "N": 256}), copy)))
        for M in (2048, 256)
    )
    profile = Profile()
    profile.add_entry(full)
    profile.add_entry(low)
    profile.add_variants(_split_at_256())
    timed = Timed(recording, values={"rows": 128, "valid": 256})
    kept = pruned(profile, [timed], device)
    assert kept.entries() == [full]
    above = Timed(recording, values={"rows": 1024, "valid": 256})
    assert built_alike(kept, profile, [timed], device)
    assert built_alike(kept, profile, [above], device)


class _TwoBounds(iron.Graph):
    """Two projections, ``rows`` bounding the first's input rows and ``cols`` the second's."""

    def body(
        self, x, w, z, v, *, rows: Scratchpad[np.int32], cols: Scratchpad[np.int32]
    ):
        a = GEMM.step(x[:rows], w, b_col_maj=True, precision=Precision.MEDIUM)
        b = GEMM.step(z[:cols], v, b_col_maj=True, precision=Precision.MEDIUM)
        return a, b


@pytest.mark.parametrize("second_rows", [1024, 512])
def test_pruning_keeps_a_pack_only_a_combination_of_two_sets_ranges_composes(
    device, second_rows
):
    """Rows split at 256 and 1024, cols at 256 and 512, the call timed at (128, 128): pruning keeps the pack of both projections named in their middle ranges, at 1024 rows and ``second_rows``.

    At 1024 the pack composes where the cols set's top range meets the rows
    set's middle one; at 512 only where both middle ranges meet, a design no
    one set's ranges reach with the other value at its top or its timed point.
    """
    recording = _TwoBounds().record(
        x=(2048, 256), w=(256, 256), z=(1024, 512), v=(256, 512)
    )

    def first(m):
        return Member(cls=GEMM, dims={"M": m, "K": 256, "N": 256})

    def second(m):
        return Member(cls=GEMM, dims={"M": m, "K": 512, "N": 256})

    pack = Entry(Region(parts=(first(1024), second(second_rows))))
    profile = Profile()
    profile.add_entry(pack)
    profile.add_variants(
        Variants(
            values=("rows",),
            ranges=tuple(
                (((lo, hi),), Entry(first(hi)))
                for lo, hi in ((0, 256), (257, 1024), (1025, 2048))
            ),
        )
    )
    profile.add_variants(
        Variants(
            values=("cols",),
            ranges=tuple(
                (((lo, hi),), Entry(second(hi)))
                for lo, hi in ((0, 256), (257, 512), (513, 1024))
            ),
        )
    )
    timed = Timed(recording, values={"rows": 128, "cols": 128})
    kept = pruned(profile, [timed], device)
    assert pack in kept.entries()
    middle = Timed(recording, values={"rows": 800, "cols": second_rows - 112})
    assert built_alike(kept, profile, [middle], device)


def _two_bounds_variants() -> list[Variants]:
    """Return ``_TwoBounds``' rows split at 256 and 1024 and its cols at 256 and 512, each range's projection named at its top."""
    return [
        Variants(
            values=(value,),
            ranges=tuple(
                (((lo, hi),), Entry(Member(cls=GEMM, dims={"M": hi, "K": k, "N": 256})))
                for lo, hi in spans
            ),
        )
        for value, k, spans in (
            ("rows", 256, ((0, 256), (257, 1024), (1025, 2048))),
            ("cols", 512, ((0, 256), (257, 512), (513, 1024))),
        )
    ]


@pytest.mark.parametrize(
    ("device", "wider"),
    [
        # npu1's 16 cores hold no pack of the two at their widths: refused there.
        pytest.param("npu2", False, id="device_npu2-fits"),
        *(pytest.param(d, True, id=f"device_{d}-too_wide") for d in sorted(DEVICES)),
    ],
    indirect=["device"],
)
def test_a_pack_only_a_combination_of_two_sets_ranges_composes_is_fitted_there(
    wider, device
):
    """Rows split at 256 and 1024, cols at 256 and 512: a pack of both projections named in their middle ranges is fitted at the design where both middle ranges meet, as its build picks them.

    No one set's ranges reach that design with the other value at its top.
    It fits on npu2; its first projection wider than the device, fit
    refuses it there, naming both ranges.
    """
    recording = _TwoBounds().record(
        x=(2048, 256), w=(256, 256), z=(1024, 512), v=(256, 512)
    )
    columns = get_target_model(device.resolve()).columns()
    pack = Entry(
        Region(
            parts=(
                Member(
                    cls=GEMM,
                    dims={"M": 1024, "K": 256, "N": 256},
                    tunables={"num_aie_columns": 2 * columns} if wider else None,
                ),
                Member(cls=GEMM, dims={"M": 512, "K": 512, "N": 256}),
            )
        )
    )
    profile = Profile()
    profile.add_entry(pack)
    for variants in _two_bounds_variants():
        profile.add_variants(variants)
    result = fit(profile, [Timed(recording, values={"rows": 128, "cols": 128})], device)
    if not wider:
        assert result.ok, result.why
        return
    assert not result.ok
    assert "its ranges ((257, 1024),) and ((257, 512),)" in (result.why or "")


def test_two_sets_of_three_ranges_hold_a_design_per_combination(device):
    """Two sets of three ranges, one over each value: the build holds a design per combination, nine, so a host holding eight images refuses them."""
    recording = _TwoBounds().record(
        x=(2048, 256), w=(256, 256), z=(1024, 512), v=(256, 512)
    )
    profile = Profile()
    for variants in _two_bounds_variants():
        profile.add_variants(variants)
    calls = [Timed(recording, values={"rows": 128, "cols": 128})]
    assert fit(profile, calls, device, max_images=9).ok
    result = fit(profile, calls, device, max_images=8)
    assert not result.ok
    assert "its calls hold 9 images at once" in (result.why or "")


def test_a_pack_and_a_split_are_past_npu1_s_memtiles():
    """On npu1 the pack below the split at 256 reads 25 fifo ends on memtiles, past its four's 24 input channels: fit refuses it at counts."""
    device = DEVICES["npu1"]()
    g = RangedPair(K=256, N=256)
    recording = g.record(x=(2048, 256), w=(256, 256), y=(2048,))
    tuned = Profile()
    tuned.add_entry(_packed(recording))
    tuned.add_variants(_split_at_256())
    points = (Point(0.5, {"rows": 128}), Point(0.5, {"rows": 1024}))
    call = Timed(recording, values={"rows": 128, "valid": 256}, points=points)
    result = fit(tuned, [call], device)
    assert not result.ok
    assert result.stage == "counts"
    assert "memtile DMA channels, past the" in (result.why or "")


# npu1's memtiles hold no placement of the pack below 256 (above).
@pytest.mark.supported_devices("npu2")
def test_a_pack_and_a_split_are_bit_identical_on_each_design(device):
    """The pack beside the split at 256, a call at 128 and at 1024: each point on its design, the pack named at that design's capacity."""
    g = RangedPair(K=256, N=256)
    recording = g.record(x=(2048, 256), w=(256, 256), y=(2048,))
    baseline = Profile()
    baseline.add(GEMM, M=2048, K=256, N=256, tile_m=64)
    tuned = Profile()
    tuned.add_entry(_packed(recording))
    tuned.add_variants(_split_at_256())
    points = (Point(0.5, {"rows": 128}), Point(0.5, {"rows": 1024}))
    call = Timed(recording, values={"rows": 128, "valid": 256}, points=points)
    result = check(tuned, baseline, [call], device, refinement=Refinement.EXACT)
    assert result.ok, result.why


class _Growing(iron.Graph):
    """A projection of ``x``'s first ``rows``, ``rows`` one more each call, as a decode position steps."""

    def body(self, x, w, *, rows: Carried[np.int32]):
        projected = GEMM.step(x[:rows], w, b_col_maj=True, precision=Precision.MEDIUM)
        return projected, iron.carry(rows=rows + 1)


def test_switches_follow_the_calls_order_where_the_varied_value_is_carried(device):
    """Carried one up a call from 200, the calls cross 256 once in their 1849 calls up to 2048, into the 2048-row design.

    With no order (RangedPair's ``rows`` is not carried), consecutive calls are taken as
    independent draws of the points: 90% at 256 and 10% at 1024 switch into each design
    0.9 x 0.1 of the time.
    """
    split = _split_at_256()
    profile = Profile()
    profile.add_variants(split)
    growing = _Growing().record(x=(2048, 256), w=(256, 256))
    ordered = Switches.of(Timed(growing, values={"rows": 200}), profile)
    small, large = ((box,) for box, _ in split.ranges)
    assert ordered.ordered
    assert ordered.rates[small] == 0
    assert ordered.rates[large] == pytest.approx(1 / 1849)
    assert ordered.at[large] == {"rows": 257}
    pair = RangedPair(K=256, N=256).record(x=(2048, 256), w=(256, 256), y=(2048,))
    points = (Point(0.9, {"rows": 256}), Point(0.1, {"rows": 1024}))
    drawn = Switches.of(
        Timed(pair, values={"rows": 256, "valid": 256}, points=points), profile
    )
    assert not drawn.ordered
    assert drawn.rates == {small: pytest.approx(0.09), large: pytest.approx(0.09)}


def test_switches_follow_the_calls_order_beside_a_split_scoped_to_another_version(
    device,
):
    """The carried ``rows`` split for every version, and split again at 512 for a wider version alone: the calls are still stepped in order, by the one split their version reads."""
    split = _split_at_256()
    growing = _Growing().record(x=(2048, 256), w=(256, 256))
    wider = _Growing().record(x=(4096, 256), w=(256, 256)).version
    small, large = split.ranges[0][1], split.ranges[1][1]
    profile = Profile()
    profile.add_variants(split)
    profile.add_variants(
        Variants(
            values=("rows",),
            ranges=((((0, 512),), small), (((513, 4096),), large)),
            versions=frozenset({wider}),
        )
    )
    ordered = Switches.of(Timed(growing, values={"rows": 200}), profile)
    assert ordered.ordered
    assert ordered.rates[(split.ranges[1][0],)] == pytest.approx(1 / 1849)


def test_one_value_varied_by_two_sets_of_variants_is_refused(device):
    """Two sets of variants over ``rows`` would each select a design for one call: refused before any build."""
    g = RangedPair(K=256, N=256)
    recording = g.record(x=(2048, 256), w=(256, 256), y=(2048,))
    profile = Profile()
    profile.add_variants(_split_at_256())
    profile.add_variants(_split_at_256())
    result = fit(
        profile, [Timed(recording, values={"rows": 256, "valid": 256})], device
    )
    assert not result.ok
    assert result.stage == "counts"
    assert "two sets of variants" in (result.why or "")


def test_candidates_split_a_bounding_value_at_powers_of_two_its_capacity_records(
    device,
):
    """``candidates`` splits ``rows`` at powers of two GEMM records, each range's entry the GEMM at its capacity.

    ``valid`` bounds no input's rows, so it is not split; nor is a value the profile
    already varies.
    """
    g = RangedPair(K=256, N=256)
    recording = g.record(x=(2048, 256), w=(256, 256), y=(2048,))
    found = [
        edit.variants
        for edit in candidates([Timed(recording)], Profile(), device)
        if isinstance(edit, AddVariants)
    ]
    assert {v.values for v in found} == {("rows",)}
    boundaries = [v.ranges[0][0][0][1] for v in found]
    assert 256 in boundaries
    assert all(b & (b - 1) == 0 and 0 < b < 2048 for b in boundaries)
    at_256 = found[boundaries.index(256)]
    assert [(r.root.cls, r.root.dims["M"]) for _, r in at_256.ranges] == [
        (GEMM, 256),
        (GEMM, 2048),
    ]
    assert at_256.ranges[1][0] == ((257, 2048),)
    varied = Profile()
    varied.add_variants(at_256)
    assert not any(
        isinstance(e, AddVariants)
        for e in candidates([Timed(recording)], varied, device)
    )


@pytest.mark.supported_devices("npu1", "npu2")
def test_a_call_whose_points_span_two_ranges_is_bit_identical_on_each_design(device):
    """A call at 128 and at 1024 runs 128 on the 256-row design and 1024 on the 2048-row one, each bit-identical to the single bounded baseline."""
    g = RangedPair(K=256, N=256)
    recording = g.record(x=(2048, 256), w=(256, 256), y=(2048,))
    baseline = Profile()
    baseline.add(GEMM, M=2048, K=256, N=256, tile_m=64)
    tuned = Profile()
    tuned.add_variants(_split_at_256())
    points = (Point(0.5, {"rows": 128}), Point(0.5, {"rows": 1024}))
    call = Timed(recording, values={"rows": 128, "valid": 256}, points=points)
    result = check(tuned, baseline, [call], device, refinement=Refinement.EXACT)
    assert result.ok, result.why


def test_a_half_chunk_of_a_graph_reading_a_coded_weight_waits(device):
    """A graph reading a coded weight, coded as a build codes it, splits into a half chunk not yet: it waits, and is not refused."""
    recording = coded_consumer_recording_with_weight(
        rows=1,
        num_aie_columns=1,
        weight=small_integer_weight((128, 128), 0),
        num_batches=2,
    )
    recording.code_weights()
    profile = Profile()
    profile.add_schedule(Schedule(version=recording.version, size="half_chunk"))
    with pytest.raises(NotImplementedError, match="a coded weight"):
        fit(profile, [Timed(recording)], device)


@pytest.mark.parametrize(
    "built, why",
    [
        ("of_steps", "built of steps"),
        ("lines", "not legal at that capacity"),
    ],
)
def test_a_half_chunk_no_graph_records_is_refused(built, why, device):
    """A half chunk of a recording built of steps, or of a ReLU whose half is no whole number of its lines: refused, not raised.

    192 rows of 64-element lines halve to 96.
    """
    relu = ReLU(size=192, tile_size=64, num_aie_columns=1, num_channels=1)
    recording = (
        Recording.of_steps(
            "relu_steps", sequences.steps((relu, "x", "y")), ["x"], ["y"]
        )
        if built == "of_steps"
        else toys_schedule.Lines(64).record(x=(192,))
    )
    profile = Profile()
    profile.add_schedule(Schedule(version=recording.version, size="half_chunk"))
    verdict = fit(profile, [Timed(recording)], device)
    assert not verdict.ok and verdict.stage == "counts"
    assert why in (verdict.why or "")


def test_a_malformed_range_entry_is_raised_not_refused_as_illegal(device):
    """An entry that names a step's tunable among its dims is an error in the profile, not a design illegal at its capacity."""
    g = RangedPair(K=256, N=256)
    recording = g.record(x=(2048, 256), w=(256, 256), y=(2048,))
    malformed = Entry(
        root=Member(cls=GEMM, dims={"M": 256, "K": 256, "N": 256, "tile_m": 64})
    )
    large = Entry(root=Member(cls=GEMM, dims={"M": 2048, "K": 256, "N": 256}))
    profile = Profile()
    profile.add_variants(
        Variants(
            values=("rows",), ranges=((((0, 256),), malformed), (((257, 2048),), large))
        )
    )
    with pytest.raises(ValueError, match="dims name its tunables"):
        fit(profile, [Timed(recording)], device)


def test_ranges_that_do_not_tile_the_value_space_are_refused(device):
    """Ranges that leave a gap in the per-call value's space are refused before any build."""
    g = RangedPair(K=256, N=256)
    recording = g.record(x=(2048, 256), w=(256, 256), y=(2048,))
    small = Entry(root=Member(cls=GEMM, dims={"M": 256, "K": 256, "N": 256}))
    large = Entry(root=Member(cls=GEMM, dims={"M": 2048, "K": 256, "N": 256}))
    gapped = Variants(
        values=("rows",),
        ranges=(
            (((0, 200),), small),
            (((400, 2048),), large),
        ),
    )
    profile = Profile()
    profile.add_variants(gapped)
    result = fit(profile, [Timed(recording)], device)
    assert not result.ok
    assert result.stage == "counts"
    assert "do not tile" in (result.why or "")


def test_a_design_not_legal_at_its_ranges_capacity_is_refused(device):
    """A range's entry naming a step its capacity does not record (512 rows where at most 256 run) is refused before any build."""
    g = RangedPair(K=256, N=256)
    recording = g.record(x=(2048, 256), w=(256, 256), y=(2048,))
    wrong = Entry(root=Member(cls=GEMM, dims={"M": 512, "K": 256, "N": 256}))
    large = Entry(root=Member(cls=GEMM, dims={"M": 2048, "K": 256, "N": 256}))
    profile = Profile()
    profile.add_variants(
        Variants(
            values=("rows",), ranges=((((0, 256),), wrong), (((257, 2048),), large))
        )
    )
    result = fit(profile, [Timed(recording)], device)
    assert not result.ok
    assert result.stage == "counts"
    assert "not legal" in (result.why or "")


def test_more_variants_than_the_hosts_image_budget_is_refused(device):
    """More variant designs than ``fit``'s ``max_images`` (one more resident image apiece) is refused before any build."""
    g = RangedPair(K=256, N=256)
    recording = g.record(x=(2048, 256), w=(256, 256), y=(2048,))
    ranges = tuple(
        (
            ((lo, 2048 if lo == 1984 else lo + 63),),
            Entry(root=Member(cls=GEMM, dims={"M": 64, "K": 256, "N": 256})),
        )
        for lo in range(0, 2048, 64)
    )
    profile = Profile()
    profile.add_variants(Variants(values=("rows",), ranges=ranges))
    result = fit(profile, [Timed(recording)], device, max_images=4)
    assert not result.ok
    assert result.stage == "counts"
    assert "images at once" in (result.why or "")


def test_more_runtime_parameters_than_a_calls_scratchpad_is_refused(device):
    """More run-time parameters than a call's scratchpad holds is refused before any build."""
    g = RangedPair(K=256, N=256)
    recording = g.record(x=(2048, 256), w=(256, 256), y=(2048,))
    profile = Profile()
    for i in range(SCRATCHPAD_WORDS + 1):
        profile.add_binding(Binding(value=f"v{i}", how="runtime"))
    result = fit(profile, [Timed(recording)], device)
    assert not result.ok
    assert result.stage == "counts"
    assert "scratchpad holds" in (result.why or "")


def test_each_version_s_runtime_parameters_are_counted_against_its_own_scratchpad(
    device,
):
    """A full scratchpad of run-time parameters for each of two versions, each set scoped to its own: no call's scratchpad is short, so fit counts on to the next check (these values no call gives)."""
    g = RangedPair(K=256, N=256)
    calls = [Timed(g.record(x=(2048, 256), w=(256, 256), y=(n,))) for n in (2048, 1024)]
    profile = Profile()
    for call in calls:
        for i in range(SCRATCHPAD_WORDS):
            profile.add_binding(
                Binding(
                    value=f"v{i}",
                    how="runtime",
                    versions=frozenset({call.recording.version}),
                )
            )
    with pytest.raises(ValueError, match="which no call gives"):
        fit(profile, calls, device)


def test_a_compile_time_value_that_varies_within_its_range_without_variants_is_refused(
    device,
):
    """A value bound ``compile`` that still varies within a range it is not given ``Variants`` over is refused before any build."""
    g = RangedPair(K=256, N=256)
    recording = g.record(x=(2048, 256), w=(256, 256), y=(2048,))
    profile = Profile()
    profile.add_binding(Binding(value="rows", how="compile"))
    result = fit(profile, [Timed(recording)], device)
    assert not result.ok
    assert result.stage == "counts"
    assert "compile time" in (result.why or "")


def test_a_runtime_parameter_in_a_pack_on_an_xclbin_is_refused(device):
    """A run-time-bound per-call parameter inside a pack (independent steps, no edges) is refused on an xclbin-per-step packaging before any build."""
    g = RangedPair(K=256, N=256)
    recording = g.record(x=(2048, 256), w=(256, 256), y=(2048,))
    pack = Region(
        parts=(
            Member(cls=GEMM, dims={"M": 2048, "K": 256, "N": 256}),
            Member(
                cls=Copy, dims={"input_buffer_size": 2048, "output_buffer_size": 2048}
            ),
        )
    )
    profile = Profile()
    profile.add_entry(Entry(root=pack))
    profile.add_binding(Binding(value="rows", how="runtime"))
    profile.add_schedule(Schedule(version=recording.version, packaging="xclbin"))
    result = fit(profile, [Timed(recording)], device)
    assert not result.ok
    assert result.stage == "analysis"
    assert "xclbin" in (result.why or "")


@pytest.mark.parametrize("kind", ["substitution", "variants", "binding", "layout"])
def test_a_tune_of_one_graph_leaves_another_s_choices_as_the_seed_gave_them(
    kind, device
):
    """Graph A's tune adds a substitution, a set of variants, a binding (with the designs per value it selects) or a state layout over a shape, value or buffer graph B has too: scoped to A's versions (``scoped_to``), B builds what the seed gave it, none of it applying there, and A builds what the tune found."""
    found = Profile()
    if kind == "substitution":
        _, _, gemv = toys_composition.decode_attention_ops(128, 64, 32)
        graph_a = Recording.of_step(gemv)
        graph_b = Recording.of_steps(
            "graph_b", sequences.steps((gemv, "W", "v", "o")), ["W", "v"], ["o"]
        )
        calls = [Timed(graph_a)], [Timed(graph_b)]
        found.add_substitution(Substitution(member(gemv), "gemm"))
    elif kind == "variants":
        g = RangedPair(K=256, N=256)
        values = {"rows": 256, "valid": 256}
        calls = (
            [Timed(g.record(x=(2048, 256), w=(256, 256), y=(2048,)), values=values)],
            [Timed(g.record(x=(2048, 256), w=(256, 256), y=(1024,)), values=values)],
        )
        found.add_variants(_split_at_256())
    elif kind == "binding":
        recording = BoundRows().record(x=(2, 256), b=(2, 256))
        calls = (
            [Timed(recording, values={"n": 2})],
            [Timed(BoundRows().record(x=(4, 256), b=(4, 256)), values={"n": 2})],
        )
        (edit,) = itertools.islice(
            (
                e
                for e in candidates(calls[0], Profile(), device)
                if isinstance(e, BindValue) and e.binding == Binding("n", "compile")
            ),
            1,
        )
        found = edit.apply(found)
    else:
        graph = shared_kv_state(tile=32, positions=4)
        other = shared_kv_state(size=1024, tile=32, positions=4)
        calls = (
            [Timed(graph.record(x=(256,))), Timed(graph.record(x=(512,)))],
            [Timed(other.record(x=(1024,))), Timed(other.record(x=(2048,)))],
        )
        found.add_state_layout(
            StateLayout(buffer="kv", order=("position", "element"), tile=(32,))
        )
    seed = Profile()
    every = frozenset(c.recording.version for c in calls[0])
    out = scoped_to(found, seed, every, every)
    for c in calls[1]:
        version = c.recording.version
        here, there = (
            (
                p.substitutions(),
                p.variants(),
                p.bindings(),
                p.state_layouts(),
            )
            for p in (found.for_version(version), out.for_version(version))
        )
        assert any(here) and not any(there)
        assert Applied.of(c, out, device).fingerprint(device) == Applied.of(
            c, seed, device
        ).fingerprint(device)
    for c in calls[0]:
        assert Applied.of(c, out, device).fingerprint(device) == Applied.of(
            c, found, device
        ).fingerprint(device)


def test_a_layout_scoped_to_one_graph_is_held_to_that_graph_s_state_shape(device):
    """``kv`` of four positions of 64 in one graph and of 256 in another, a layout scoped to the first graph's call: fit holds it to that call's shape alone, rather than refusing it for the other's."""
    graph = shared_kv_state(tile=32, positions=4)
    other = shared_kv_state(size=1024, tile=32, positions=4)
    calls = [Timed(graph.record(x=(256,))), Timed(other.record(x=(1024,)))]
    profile = Profile()
    profile.add_state_layout(
        StateLayout(
            buffer="kv",
            order=("position", "element"),
            tile=(32,),
            versions=frozenset({calls[0].recording.version}),
        )
    )
    verdict = fit(profile, calls, device)
    assert verdict.ok, verdict.why


def test_a_substitution_variants_binding_and_layout_round_trip_their_versions(
    tmp_path,
):
    """Each choice beside the entries scoped to graph versions keeps them through the profile's JSON, and applies in them alone (``Profile.for_version``), over one scoped to none for the same value or buffer."""
    here, there = (("x", (256,), "bfloat16"),), (("x", (512,), "bfloat16"),)
    only = frozenset({here})
    profile = Profile()
    profile.add_substitution(
        Substitution(Member(GEMV, {"M": 64, "K": 128}), "gemm", versions=only)
    )
    profile.add_variants(dataclasses.replace(_split_at_256(), versions=only))
    profile.add_binding(Binding("rows", "runtime"))
    profile.add_binding(Binding("rows", "compile", versions=only))
    layout = StateLayout(buffer="kv", order=("position", "element"), tile=(32,))
    profile.add_state_layout(layout)
    profile.add_state_layout(dataclasses.replace(layout, tile=(16,), versions=only))
    path = tmp_path / "profile.json"
    profile.save(path)
    loaded = Profile.load(path)
    assert loaded.dumps() == profile.dumps()
    assert loaded.bindings() == profile.bindings()
    assert loaded.for_version(here).bindings() == [
        Binding("rows", "compile", versions=only)
    ]
    assert loaded.for_version(there).bindings() == [Binding("rows", "runtime")]
    assert loaded.for_version(there).state_layouts() == [layout]
    assert not loaded.for_version(there).substitutions()
    assert not loaded.for_version(there).variants()


def test_an_entry_excepted_from_versions_round_trips_and_applies_in_the_rest(
    tmp_path, device
):
    """A composition entry and a shape entry each excepted from one version (``Scope.except_versions``): both round-trip through the profile's JSON, and neither applies in that version, each applying in any other."""
    recording = _gemv_decode(device)
    other: Version = (("ids", (2048,), "int32"),)
    excepted = Scope(except_versions=frozenset({recording.version}))
    entry = Entry(Member(cls=GEMV, dims={"M": 2048, "K": 2048}), excepted)
    profile = Profile()
    profile.add_entry(entry)
    profile.add(GEMV, excepted, M=2048, K=2048, tile_size_input=8)
    path = tmp_path / "profile.json"
    profile.save(path)
    loaded = Profile.load(path)
    assert loaded.entries() == [entry] and list(loaded) == list(profile)
    assert not recording.occurrences(entry)
    dims = {"M": 2048, "K": 2048}
    assert loaded.tunables_for(GEMV, dims, recording.version) == {}
    assert loaded.tunables_for(GEMV, dims, other) == {"tile_size_input": 8}


def test_a_set_of_variants_scoped_to_one_version_is_not_read_for_another(device):
    """A split of ``rows`` scoped to the wider version: ``candidates`` reads it for that version alone, proposing ``rows`` splits for the narrower version as for one with none, and none for the wider; fit's range tops and the switches priced follow it there alone."""
    g = RangedPair(K=256, N=256)
    values = {"rows": 256, "valid": 256}
    wide = Timed(g.record(x=(2048, 256), w=(256, 256), y=(2048,)), values=values)
    narrow = Timed(g.record(x=(2048, 256), w=(256, 256), y=(1024,)), values=values)
    profile = Profile()
    profile.add_variants(
        dataclasses.replace(
            _split_at_256(), versions=frozenset({wide.recording.version})
        )
    )
    splits = [
        [
            e
            for e in candidates([call], profile, device)
            if isinstance(e, AddVariants) and e.variants.values == ("rows",)
        ]
        for call in (wide, narrow)
    ]
    assert not splits[0] and splits[1]
    points = (Point(0.5, {"rows": 64}), Point(0.5, {"rows": 1024}))
    switching = [
        any(
            Switches.of(
                dataclasses.replace(call, points=points), profile
            ).rates.values()
        )
        for call in (wide, narrow)
    ]
    assert switching == [True, False]
    tops = [_range_tops(call.recording, profile, {}) for call in (wide, narrow)]
    assert len(tops[0]) == 2 and not tops[1]
