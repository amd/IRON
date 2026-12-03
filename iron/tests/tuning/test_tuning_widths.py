# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Widths: per-member core and stream counts, fit before any build, placement left to the placer."""

from __future__ import annotations

import dataclasses

import pytest
from aie.dialects.aie import get_target_model
from aie.utils import set_current_device

from iron.common.declare.composition import (
    Configuration,
    Entry,
    Member,
    Refinement,
    Region,
    Schedule,
    Scope,
)
from iron.common.declare.composition import Edge as CompositionEdge
from iron.common.declare.profile import Profile
from iron.common.design import OperatorDesign
from iron.common.graph.fusion import composed
from iron.common.graph.record import Recording
from iron.common.image.compose import SHIM_SHORT, fits, fused_configuration
from iron.common.image.step import Edge, EdgeKind, Fusion, FusionKind
from iron.operators.elementwise_add import ElementwiseAdd
from iron.operators.elementwise_mul import ElementwiseMul
from iron.operators.gemv import GEMV
from iron.operators.rms_norm import RMSNorm
from iron.operators.silu import SiLU
from iron.tests.support import sequences, toys_edges, toys_schedule
from iron.tests.support import toys_dataflow as toys
from iron.tests.support.fusable import gemv_silu_mul_recording
from iron.tests.support.toys_edges import member
from iron.tune.autotune import Timed
from iron.tune.ddr import Ceiling
from iron.tune.fusions import Applied
from iron.tune.search import (
    PLACEMENTS,
    AddEntry,
    Balance,
    Designs,
    Headroom,
    _Held,
    candidates,
    check,
    fit,
    search,
)

_SIZE = 2048  # divides evenly into 64-element tiles at 1, 2, 4 or 8 columns


def _window(columns, channels=1, kind=EdgeKind.STREAM):
    gemv = GEMV(
        M=_SIZE,
        K=_SIZE,
        tile_size_input=4,
        tile_size_output=64,
        num_aie_columns=columns,
        num_channels=channels,
    )
    silu = SiLU(size=_SIZE, tile_size=64, num_aie_columns=columns)
    mul = ElementwiseMul(size=_SIZE, tile_size=64, num_aie_columns=columns)
    members = tuple(
        dataclasses.replace(member(op), tunables={"num_aie_columns": columns})
        for op in (gemv, silu, mul)
    )
    edges = (
        CompositionEdge(0, "C", 1, "x", kind=kind),
        CompositionEdge(1, "y", 2, "a", kind=kind),
    )
    region = Region(parts=members, edges=edges)
    recording = gemv_silu_mul_recording(
        f"width_window_{columns}x{channels}", gemv, silu, mul
    )
    return region, recording


def test_per_member_width_counts_round_trip_and_are_proposed(tmp_path, device):
    """A window's per-member column counts round-trip through a profile and are a candidate.

    The window recorded at two columns, proposed at four: a width the
    recording already has is the region as recorded, not an edit of it.
    """
    _, recording = _window(columns=2)
    region, _ = _window(columns=4)
    entry = Entry(root=region)
    profile = Profile()
    profile.add_entry(entry)
    profile.save(tmp_path / "widths.json")
    loaded = Profile.load(tmp_path / "widths.json")
    assert loaded.entries() == [entry]
    start = Profile()
    assert any(
        entry in edit.apply(start).entries()
        for edit in candidates([Timed(recording)], start, device)
    )


def test_a_width_a_member_does_not_resolve_at_is_not_proposed(device):
    """``add -> RMSNorm -> mul``, the norm one 256-element row: no width past one divides it, so no region proposes the norm there.

    ``fit``'s counts refuse a member its width does not resolve, and no edit
    of the region's edges changes a width.
    """
    recording, _ = toys_edges.chain()
    norm = recording.steps[1].op
    with set_current_device(device), pytest.raises(ValueError, match="do not divide"):
        norm._with_tunables(num_aie_columns=2).resolved(device)
    edits = list(candidates([Timed(recording)], Profile(), device))
    widths = {
        m.tunables["num_aie_columns"]
        for edit in edits
        if isinstance(edit, AddEntry) and isinstance(edit.entry.root, Region)
        for m in edit.entry.root.steps()
        if m.cls is RMSNorm and "num_aie_columns" in (m.tunables or {})
    }
    assert widths <= {1}


def test_a_shape_entry_and_a_region_width_build_as_fit_takes_them(device):
    """GEMV -> SiLU -> multiply at the array's width, 96 elements a core: only the elementwise shapes' entries, 96-element lines, resolve it.

    No line in 64-element steps splits a core's 96. ``fit`` takes the region
    with the entries applied, and the build composes each step so too
    (``Profile.moved``).
    """
    size = 96 * device.cols
    gemv = GEMV(M=size, K=1024, num_aie_columns=1)
    silu = SiLU(size=size, num_aie_columns=1)
    mul = ElementwiseMul(size=size, num_aie_columns=1)
    recording = gemv_silu_mul_recording(f"entry_width_{size}", gemv, silu, mul)
    region = Region(
        tuple(
            dataclasses.replace(member(op), tunables={"num_aie_columns": device.cols})
            for op in (gemv, silu, mul)
        ),
        (CompositionEdge(0, "C", 1, "x"), CompositionEdge(1, "y", 2, "a")),
    )
    bare, entries = Profile(), Profile()
    entries.add(SiLU, size=size, tile_size=96)
    entries.add(ElementwiseMul, size=size, tile_size=96)
    for profile in (bare, entries):
        profile.add_entry(Entry(region))
    refused = fit(bare, [Timed(recording)], device)
    assert not refused.ok and "do not divide" in (refused.why or "")
    result = fit(entries, [Timed(recording)], device)
    assert result.ok, result.why
    Applied.of(Timed(recording), entries, device)


def test_a_region_width_resolves_its_steps_again_over_their_shape_entry(device):
    """SiLU -> multiply at the array's width, SiLU's shape entry at half of it: fit takes the region as the build makes it.

    The entry alone resolves SiLU's line at 256 elements, which does not
    split the region's width; the build takes the entry and the region's
    width together on the recorded step, so the line resolves again (192),
    and fit does the same.
    """
    size = 384 * device.cols
    silu, mul = SiLU(size=size), ElementwiseMul(size=size)
    recording = Recording.of_steps(
        f"entry_then_width_{size}",
        sequences.steps((silu, "x", "s"), (mul, "s", "u", "out")),
        ["x", "u"],
        ["out"],
    )
    profile = Profile()
    profile.add(SiLU, size=size, num_aie_columns=device.cols // 2)
    profile.add_entry(
        Entry(
            Region(
                tuple(
                    dataclasses.replace(
                        member(op), tunables={"num_aie_columns": device.cols}
                    )
                    for op in (silu, mul)
                ),
                (CompositionEdge(0, "y", 1, "a"),),
            )
        )
    )
    with set_current_device(device):
        alone = silu._with_tunables(num_aie_columns=device.cols // 2).resolved(device)
    assert size % (device.cols * alone.tile_size)
    result = fit(profile, [Timed(recording)], device)
    assert result.ok, result.why
    Applied.of(Timed(recording), profile, device)


def test_a_region_sharing_a_worker_past_the_array_is_refused_before_its_analysis(
    device,
):
    """Six SiLUs at the array's width, the first two on one worker: at least five widths' cores, past the array, refused at counts before the dataflow analysis.

    Steps sharing a worker take its first's cores, so the fewest any of them
    takes alone bounds theirs from below.
    """
    size = 384 * device.cols
    ops = [SiLU(size=size) for _ in range(6)]
    names = ["x", *(f"y{k}" for k in range(6))]
    recording = Recording.of_steps(
        f"six_silus_{size}",
        sequences.steps(*((op, names[k], names[k + 1]) for k, op in enumerate(ops))),
        ["x"],
        ["y5"],
    )
    profile = Profile()
    profile.add_entry(
        Entry(
            Region(
                tuple(
                    dataclasses.replace(
                        member(op), tunables={"num_aie_columns": device.cols}
                    )
                    for op in ops
                ),
                tuple(CompositionEdge(k, "y", k + 1, "x") for k in range(5)),
                workers=((0, 1),),
            )
        )
    )
    result = fit(profile, [Timed(recording)], device)
    cores = device.cols * len(device.core_rows)
    assert not result.ok and result.stage == "counts", result
    assert f"take {5 * device.cols} cores at least" in result.why, result.why
    assert f"has {cores}" in result.why, result.why


@pytest.mark.supported_devices("npu2")
def test_a_balanced_region_widens_its_slowest_stage_past_any_one_width(device):
    """GEMV -> SiLU -> multiply -> add -> add, each at the array's width, take more cores than the array has: one width fits only narrower, the GEMV too.

    Resolved when taken up, the window's balanced edit widens the GEMV, the slowest stage, and leaves the
    elementwise steps narrow; its edges sit at their knee depths, fit takes
    it, and it builds bit-identical to the steps apart.
    """
    gemv = GEMV(M=2048, K=2048)
    silu = SiLU(size=2048)
    mul = ElementwiseMul(size=2048)
    first, second = (ElementwiseAdd(size=2048) for _ in range(2))
    recording = Recording.of_steps(
        "balanced_gemv_tail",
        sequences.steps(
            (gemv, "W", "x", "g"),
            (silu, "g", "s"),
            (mul, "s", "u", "m"),
            (first, "m", "r", "a"),
            (second, "a", "q", "out"),
        ),
        ["W", "x", "u", "r", "q"],
        ["out"],
    )
    calls = [Timed(recording)]
    # The five-step window's balanced edit, resolved when the search takes it up.
    (window,) = [
        e
        for e in candidates(calls, Profile(), device)
        if isinstance(e, Balance) and len(e.entry.root.steps()) == 5
    ]
    ceiling = Ceiling.stored(device.name)
    edit = window.resolve(device, Designs(), None if ceiling is None else ceiling.mixed)
    assert edit is not None and edit.resolved
    widths = [m.tunables["num_aie_columns"] for m in edit.entry.root.steps()]
    assert widths[0] > max(widths[1:]), widths
    assert all(e.depth is not None for e in edit.entry.root.edges)
    profile = edit.apply(Profile())
    verdict = fit(profile, calls, device)
    assert verdict.ok, verdict.why
    result = check(profile, Profile(), calls, device, Refinement.EXACT)
    assert result.ok, result.why


def test_a_balanced_window_is_yielded_unresolved_as_its_window_as_recorded(
    device,
):
    """Each window of the GEMV tail with a hand-off is yielded once as a balanced edit, its entry the window as recorded, which it ranks and applies as until the search resolves it (its kernels' cycles are traced on an NPU)."""
    gemv = GEMV(M=2048, K=2048)
    silu = SiLU(size=2048)
    mul = ElementwiseMul(size=2048)
    recording = Recording.of_steps(
        "balanced_stub",
        sequences.steps(
            (gemv, "W", "x", "g"), (silu, "g", "s"), (mul, "s", "u", "out")
        ),
        ["W", "x", "u"],
        ["out"],
    )
    edits = list(candidates([Timed(recording)], Profile(), device))
    stubs = [e for e in edits if isinstance(e, Balance)]
    assert {len(e.entry.root.steps()) for e in stubs} == {2, 3}, stubs
    assert len({repr(e.entry.root) for e in stubs}) == len(stubs)
    assert all(not e.resolved and e.entry.root.edges for e in stubs)
    recorded = {
        repr(e.entry.root)
        for e in edits
        if isinstance(e, AddEntry) and not isinstance(e, Balance)
    }
    assert all(repr(e.entry.root) in recorded for e in stubs)
    # Unresolved, it applies as its window as recorded.
    (applied,) = stubs[0].apply(Profile()).entries()
    assert applied == stubs[0].entry


def test_a_round_fits_each_region_past_the_array_after_every_edit_that_can_fit(
    device,
):
    """Six SiLUs at the array's width: each window of five or six of them takes more cores than the array has at its least, so it is fitted after every edit that can fit, ranked as it was among those like it; one at a width that fits keeps its place."""
    size = 384 * device.cols
    ops = [SiLU(size=size) for _ in range(6)]
    names = ["x", *(f"y{k}" for k in range(6))]
    recording = Recording.of_steps(
        f"six_silus_ranked_{size}",
        sequences.steps(*((op, names[k], names[k + 1]) for k, op in enumerate(ops))),
        ["x"],
        ["y5"],
    )
    calls = [Timed(recording)]
    edits = list(candidates(calls, Profile(), device))
    headroom = Headroom((recording,), ((10.0,) * 6,), ((5.0,) * 6,), {})
    ordered = headroom.order(edits)
    cores = device.cols * len(device.core_rows)
    ranked = _Held(calls, device).fitting_first(ordered, Profile())
    assert sorted(map(repr, ranked)) == sorted(map(repr, ordered))
    held = _Held(calls, device)
    past = []
    for edit in ordered:
        if (
            isinstance(edit, AddEntry)
            and isinstance(edit.entry.root, Region)
            and not isinstance(edit, Balance)
        ):
            found = recording.occurrences(edit.entry)
            least = found and held.least(0, edit.entry.root, found[0], Profile())
            if least and least > cores:
                past.append(edit)
    assert past, "no region past the array"
    assert ranked[len(ranked) - len(past) :] == past
    assert ranked[: len(ranked) - len(past)] == [e for e in ordered if e not in past]
    # The widest window as recorded led the headroom order; it now follows.
    assert ordered.index(past[0]) < len(ordered) - len(past)


def test_a_fission_s_parts_take_their_own_shape_s_entries(device):
    """A SiLU split in halves by fission, the whole shape's entry at the array's width: fit takes the parts as the build makes them.

    The build splits the step first, then each part takes its own shape's
    entries (none here); at the whole shape's width a half's 512-element
    lines do not split, which fit refused before splitting.
    """
    size = 512 * device.cols
    silu = SiLU(size=size, tile_size=512)
    recording = Recording.of_steps(
        f"fission_entry_{size}", sequences.steps((silu, "x", "y")), ["x"], ["y"]
    )
    profile = Profile()
    profile.add(SiLU, size=size, num_aie_columns=device.cols)
    half = size // 2
    profile.add_entry(
        Entry(
            Region(
                parts=(
                    dataclasses.replace(member(silu), part=("size", 0, half)),
                    dataclasses.replace(member(silu), part=("size", half, size)),
                )
            )
        )
    )
    result = fit(profile, [Timed(recording)], device)
    assert result.ok, result.why
    with set_current_device(device):
        built = Applied.of(Timed(recording), profile, device).recording
        widths = [
            s.op.resolved(device).num_aie_columns
            for s in built.steps
            if isinstance(s.op, SiLU)
        ]
    assert widths == [device.cols // 2] * 2


def test_a_shape_entry_its_step_does_not_resolve_at_is_refused(device):
    """SiLU's shape entry at three columns, which its 1024 elements in 256-element lines do not split: the counts refuse it, as its build would.

    Its line given, the step at the entry is whole and incompatible as made.
    """
    silu = SiLU(size=1024, tile_size=256)
    recording = Recording.of_steps(
        "entry_unresolved", sequences.steps((silu, "x", "y")), ["x"], ["y"]
    )
    profile = Profile()
    profile.add(SiLU, size=1024, num_aie_columns=3)
    result = fit(profile, [Timed(recording)], device)
    assert not result.ok and result.stage == "counts"
    assert "do not divide" in (result.why or "")


def test_a_configuration_narrows_a_step_at_its_shape_s_entry(device):
    """SiLU at its shape's entry of two columns, in a configuration of four: the build keeps the entry's two, as fit takes it.

    Recorded with no width it resolves to the array's; the configuration
    narrows a step only past its own width, which is the entry's.
    """
    silu = SiLU(size=8192, tile_size=256)
    recording = Recording.of_steps(
        "narrowed_entry", sequences.steps((silu, "x", "y")), ["x"], ["y"]
    )
    profile = Profile()
    profile.add(SiLU, size=8192, num_aie_columns=2)
    profile.add_entry(Entry(Configuration(parts=(member(silu),), columns=4)))
    result = fit(profile, [Timed(recording)], device)
    assert result.ok, result.why
    with set_current_device(device):
        built = Applied.of(Timed(recording), profile, device).recording
        assert built.steps[0].op.resolved(device).num_aie_columns == 2


@pytest.mark.supported_devices("npu1", "npu2")
def test_narrowed_window_is_bit_identical_to_full_width(device):
    """A window narrowed to fit the array is bit-identical to the same window at full width."""
    full_region, recording = _window(
        columns=min(4, get_target_model(device.resolve()).columns())
    )
    narrow_region, _ = _window(columns=1)
    base = Profile()
    base.add_entry(Entry(root=full_region))
    profile = Profile()
    profile.add_entry(Entry(root=narrow_region))
    result = check(profile, base, [Timed(recording)], device, Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.extensive
@pytest.mark.supported_devices("npu1", "npu2")
def test_tuner_keeps_widths_that_pay_and_bounds_builds(device):
    """The tuner keeps the width setting that pays, builds stay bounded, and several placements are tried."""
    _, recording = _window(columns=2)
    start = Profile()
    found = search([Timed(recording)], start, device, budget_s=60.0)
    assert any(
        isinstance(e.root, Region)
        and len(e.root.steps()) > 1
        and all("num_aie_columns" in (m.tunables or {}) for m in e.root.steps())
        for e in found.entries()
    )
    assert len(PLACEMENTS) > 1


def test_four_calls_a_command_fit_a_window_as_one_call_does(device):
    """A window at the array's full width fits four calls a command as it fits one.

    Each call's intermediates are its own, so no call's window keeps a drain
    for the next call's reads.
    """
    if not device.can_dispatch_full_elf:
        pytest.skip(
            "several calls a command wait on an xclbin per step before any placement"
        )
    _, recording = _window(columns=2)
    region, _ = _window(columns=get_target_model(device.resolve()).columns())
    four = Profile()
    four.add_entry(Entry(root=region))
    four.add_schedule(Schedule(version=recording.version, calls_per_command=4))
    assert fit(four, [Timed(recording)], device).ok
    with set_current_device(device):
        applied = Applied.of(Timed(recording), four, device)
    assert len(applied.fused) == 4
    assert not any(f.kept for f in applied.fused)


@pytest.mark.usefixtures("device")
def test_a_width_over_the_arrays_columns_is_refused_by_counts(device):
    """A GEMM at the array's full width, four cores a column, with a norm beside it, is refused by counts, before any build.

    Each member alone is a legal design; the GEMM claims every core, so the
    window as a whole does not fit.
    """
    gemm, norm = toys.gemm_rowwise(
        device, M=256, N=512, cols=get_target_model(device.resolve()).columns()
    )
    region = toys.gemm_rowwise_region(gemm, norm)
    recording = toys.gemm_rowwise_recording("full_width", gemm, norm)
    profile = Profile()
    profile.add_entry(Entry(root=region))
    result = fit(profile, [Timed(recording)], device)
    assert not result.ok
    assert result.stage == "counts"
    assert "column" in (result.why or "") or "core" in (result.why or "")


@pytest.mark.parametrize(
    "device", [pytest.param("npu2", id="device_npu2")], indirect=True
)
def test_a_window_s_fills_over_packets_spread_only_where_the_ends_it_binds_couple_them(
    device,
):
    """C's narrow window (npu2's 4 cores, 4 streams) composed at its analysis's least depths, every fill over packets, builds.

    The least of 1 binds no end below a lane's own 2, which holds GEMV's two
    objects a lane a call: only SiLU and Mul advance together, so only Mul's
    4 lanes take shim channels of their own and GEMV's 16 share the rest.
    """
    region, recording = _window(columns=4, channels=4, kind=EdgeKind.STAGED)
    profile = Profile()
    profile.add_entry(Entry(root=region))
    _, (fusion,) = composed(recording, profile, device)
    assert 1 in fusion.least
    designs = [OperatorDesign(recording.steps[j].op.resolved()) for j in fusion.steps]
    fused_configuration("window", dataclasses.replace(fusion, packets=True), designs)


@pytest.mark.supported_devices("npu2")
def test_a_width_over_the_shims_sending_channels_builds_by_packets(device):
    """C's narrow window (4 cores, 4 streams), whose fills outrun npu2's shim sending channels as circuits, builds bit-identical with them as packet flows."""
    region, recording = _window(columns=4, channels=4, kind=EdgeKind.STAGED)
    designs = {
        str(i): OperatorDesign(step.op.resolved())
        for i, step in enumerate(recording.steps)
    }
    fusion = Fusion(
        FusionKind.STAGED, (0, 1, 2), (Edge(0, "C", 1, "x"), Edge(1, "y", 2, "a"))
    )
    with set_current_device(device):
        assert SHIM_SHORT in (fits(designs, fusion=fusion) or "")
        assert fits(designs, fusion=dataclasses.replace(fusion, packets=True)) is None
    profile = Profile()
    profile.add_entry(Entry(root=region))
    calls = [Timed(recording)]
    fitted = fit(profile, calls, device)
    assert fitted.ok, fitted.why
    result = check(profile, Profile(), calls, device, Refinement.EXACT)
    assert result.ok, result.why


def test_a_by_shape_entry_claiming_fewer_runs_than_iron_applies_is_refused(device):
    """A width entry naming only some runs of a shape two steps of the recording share is refused: one width set must fit every run."""
    gemv, add = toys_schedule.decode_step()
    recording = toys_schedule.decode_step_recording("width_shared_shape", gemv, add)
    region = Region(
        parts=(Member(type(gemv), {"M": gemv.M, "K": gemv.K}, {"num_aie_columns": 2}),)
    )
    profile = Profile()
    profile.add_entry(Entry(root=region, scope=Scope(occurrences=(0,))))
    result = fit(profile, [Timed(recording)], device)
    assert not result.ok
    assert result.stage == "analysis"
    assert "apply to every run" in (result.why or "")


@pytest.mark.skip(
    reason="no witness toy yet: each window the placer refuses so far, the counts "
    "refuse first"
)
def test_counts_the_fit_accepts_but_the_placer_refuses_need_a_witness(device):
    """Counts that fit the array but the placer refuses need a witness placement before they count.

    Such a refusal is a compiler-failure candidate, not a bare count refusal.
    """
    region, recording = _window(
        columns=get_target_model(device.resolve()).columns(), channels=1
    )
    profile = Profile()
    profile.add_entry(Entry(root=region))
    result = fit(profile, [Timed(recording)], device, placements=PLACEMENTS)
    assert not result.ok
    assert result.stage == "placer"
    assert result.breakdown
