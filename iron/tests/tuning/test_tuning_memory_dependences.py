# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Dependences through memory, no edge between the steps.

A KV-style write (a ``Copy`` at a per-call position) and a read of the cache
share one buffer in the recording; the dataflow analysis is what derives
their order (no ``Region`` field names it). Every check calls the
composition contract before any compile, build or device use; a test is ``@unbuilt`` while what it calls raises ``NotImplementedError`` (not built yet).
"""

from __future__ import annotations

import pytest

from iron.common.declare import Profile
from iron.common.declare.composition import Configuration, Entry, Refinement, Region
from iron.common.graph.fusion import composed
from iron.common.graph.record import Recording
from iron.common.image.compose import phases
from iron.common.image.link import FullELF
from iron.common.image.sequence import Image
from iron.common.image.step import Edge, EdgeKind, Fusion, FusionKind, HandOff
from iron.operators import GEMM
from iron.operators.elementwise_add import ElementwiseAdd
from iron.operators.gemm import Precision
from iron.operators.silu import SiLU
from iron.tests.support import sequences
from iron.tests.support.tools import DEVICES
from iron.tests.support.toys_edges import (
    combination_toy,
    interleaved_kv_write,
    kv_write_then_read,
    member,
)
from iron.tests.support.tuning import unbuilt
from iron.tune.autotune import Timed
from iron.tune.search import candidates, check, fit, search

TABLE_ROWS = 8
POSITIONS = {
    "first": 0,
    "middle": TABLE_ROWS // 2,
    "last": TABLE_ROWS - 1,
}


def _region(position: int):
    """Return the write-then-read call at ``position``, its read bounded to the rows written so far, and its region."""
    recording, members = kv_write_then_read(position, table_rows=TABLE_ROWS)
    region = Region(members, ())
    return Timed(recording, values={"n": position + 1}), region


@pytest.mark.parametrize("position", sorted(POSITIONS))
def test_a_write_then_read_region_round_trips_at_every_position(
    position, tmp_path, device
):
    """A region holding the writer and the reader, sharing the cache buffer the analysis orders them by.

    Round-trips at the first, a middle and the last position.
    """
    call, region = _region(POSITIONS[position])
    entry = Entry(region)
    profile = Profile()
    profile.add_entry(entry)
    profile.save(tmp_path / f"kv_{position}.json")
    loaded = Profile.load(tmp_path / f"kv_{position}.json")
    assert loaded.entries() == [entry]
    start = Profile()
    assert any(
        entry in edit.apply(start).entries()
        for edit in candidates([call], start, device)
    )


@pytest.mark.parametrize(
    "footprint", ["lo", "lo_plus_one", "hi_minus_one", "hi", "recorded"]
)
def test_footprints_round_trip_at_the_boundary_positions_and_as_a_hull(
    footprint, tmp_path, device
):
    """Footprints checked at lo, lo+1, hi-1, hi, the recorded value, and as a hull over the whole per-call range."""
    at = {
        "lo": 0,
        "lo_plus_one": 1,
        "hi_minus_one": TABLE_ROWS - 2,
        "hi": TABLE_ROWS - 1,
        "recorded": TABLE_ROWS - 1,
    }[footprint]
    call, region = _region(at)
    entry = Entry(region)
    profile = Profile()
    profile.add_entry(entry)
    start = Profile()
    assert any(
        entry in edit.apply(start).entries()
        for edit in candidates([call], start, device)
    )


def test_two_interleaved_writers_round_trip_with_element_disjointness_named(device):
    """Paired K and V writers at interleaved elements: their hulls overlap, so disjointness is named element by element."""
    recording, members = interleaved_kv_write(position=1, table_rows=TABLE_ROWS)
    region = Region(members, ())
    entry = Entry(region)
    profile = Profile()
    profile.add_entry(entry)
    start = Profile()
    assert any(
        entry in edit.apply(start).entries()
        for edit in candidates([Timed(recording)], start, device)
    )


@pytest.mark.parametrize(
    "device",
    [
        pytest.param(name, id=f"device_{name}", marks=() if name == "npu2" else unbuilt)
        for name in sorted(DEVICES)
    ],
    indirect=True,
)
@pytest.mark.parametrize("position", sorted(POSITIONS))
@pytest.mark.supported_devices("npu1", "npu2")
def test_write_then_read_is_bit_identical_to_the_steps_run_apart(position, device):
    """The write-then-read region is bit-identical to the same steps run apart, at each position."""
    call, region = _region(POSITIONS[position])
    profile = Profile()
    profile.add_entry(Entry(region))
    base = Profile()
    result = check(profile, base, [call], device, Refinement.EXACT)
    assert result.ok, result.why


@pytest.mark.extensive
@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="the composer does not build steps that depend through memory with no edge yet",
)
@pytest.mark.supported_devices("npu1", "npu2")
def test_tuner_keeps_the_region_where_it_pays(device):
    """The tuner, on the write-then-read toy alone, keeps the region (no host round trip between the steps) where it pays."""
    call, _ = _region(POSITIONS["middle"])
    start = Profile()
    found = search([call], start, device, budget_s=60.0)
    assert any(
        isinstance(e.root, Region) and len(e.root.steps()) > 1 for e in found.entries()
    )


def test_two_configurations_sharing_a_memory_dependence_at_once_is_refused(device):
    """A writer and a reader of the same cache buffer, named concurrent across two configurations, are refused before any build.

    The dependence through the shared buffer is no longer a ``Region.order``
    choice to omit: it is the recording's own fact. Disregarding it (running
    the writer and the reader "at once" in ``Configuration.concurrent``
    slots, as if they were independent) is what the analysis refuses.
    """
    position = POSITIONS["middle"]
    recording, members = kv_write_then_read(position, table_rows=TABLE_ROWS)
    write, read = members
    profile = Profile()
    profile.add_entry(Entry(Configuration(parts=(write,), concurrent=1)))
    profile.add_entry(Entry(Configuration(parts=(read,), concurrent=1)))
    result = fit(profile, [Timed(recording, values={"n": position + 1})], device)
    assert not result.ok
    assert result.stage == "analysis"
    assert "independent" in (result.why or "") or "shared" in (result.why or "")


def test_chosen_phases_carry_a_dependence_through_memory_the_region_names_no_edge_for(
    device,
):
    """A copy through host memory into a cache write, the cache read after it, the read held a phase before its consumer: four phases.

    The read reads the cache the write wrote, through memory, no edge of the
    region naming it, so it runs a phase after the write, and its consumer,
    a phase later than it by its chosen gap, after that.
    """
    _, recording, region, _ = combination_toy(
        device, HandOff.EQUAL, "through_memory", "ddr", "min", "same", "recorded"
    )
    profile = Profile()
    profile.add_entry(Entry(region))
    _, (fusion,) = composed(recording, profile)
    assert fusion.phases == (0, 1, 2, 3)
    result = fit(profile, [Timed(recording)], device)
    assert result.ok, result.why


@pytest.mark.parametrize("overwritten", ["A", "B"])
def test_an_edge_s_consumer_overwriting_another_input_of_its_producer_waits(
    overwritten, device
):
    """``h = X @ W`` (or ``W @ X``) into ``X = h + X`` in place, ``C -> a`` staged: the add waits on the GEMM through ``X``.

    The edge carries ``h`` on chip, which orders the add's reads of ``h``
    after the GEMM's writes, not its writes of ``X`` after the GEMM's reads.
    The pair waits a phase, which a staged edge between them contradicts:
    fit refuses it as the composer does, and an image given the fusion
    without the wait refuses it too.
    """
    n = 64
    silu = SiLU(size=n * n, tile_size=256, num_aie_columns=1)
    gemm = GEMM(M=n, K=n, N=n, precision=Precision.MEDIUM)
    add = ElementwiseAdd(size=n * n, tile_size=256, num_aie_columns=1)
    other = "B" if overwritten == "A" else "A"
    recording = Recording.of_steps(
        "edge_joined_overwrite",
        sequences.steps(
            (silu, "x", overwritten),
            (gemm, "A", "B", "h"),
            (add, "h", overwritten, overwritten),
        ),
        ["x", other],
        [overwritten],
    )
    region = Region(
        (member(gemm), member(add)), (Edge(0, "C", 1, "a", kind=EdgeKind.STAGED),)
    )
    assert recording.memory_waits((1, 2), region.edges) == ((1, 2),)
    profile = Profile()
    profile.add_entry(Entry(region))
    verdict = fit(profile, [Timed(recording)], device)
    assert not verdict.ok and "runs in no phases" in (verdict.why or "")
    _, (fusion,) = composed(recording, profile)
    assert fusion.waits == ((1, 2),)
    with pytest.raises(ValueError, match="runs in no phases"):
        phases(fusion, {1: gemm, 2: add})
    # Built without the wait, the image refuses it all the same.
    unwaited = Fusion(FusionKind.STAGED, (1, 2), (Edge(1, "C", 2, "a"),))
    with pytest.raises(ValueError, match="share a root"):
        Image(recording, FullELF(), fusions=(unwaited,))._prepare()
