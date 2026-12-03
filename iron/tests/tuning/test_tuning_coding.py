# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Transformation tests for coded weights, decoded on chip by a ``Decode`` actor."""

import dataclasses

import aie.utils as aie_utils
import numpy as np
import pytest
from aie.iron.kernels.datamovement import CODED_CAPACITY
from ml_dtypes import bfloat16

import iron
from iron.common.declare import Profile
from iron.common.declare.composition import (
    Configuration,
    Entry,
    Member,
    Refinement,
    Region,
)
from iron.common.declare.composition import (
    Edge as CompositionEdge,
)
from iron.common.graph.compiled import apply_profile, image_recording
from iron.common.graph.fusion import composed
from iron.common.graph.record import Recording
from iron.common.graph.sdf import Derivation
from iron.common.image.step import Edge, EdgeKind, HandOff
from iron.operators.decode import Decode
from iron.operators.gemv import GEMV
from iron.operators.silu import SiLU
from iron.tests.support import sequences
from iron.tests.support.toys_edges import combination_toy, member
from iron.tests.support.toys_settings import (
    coded_consumer,
    coded_consumer_recording,
    coded_consumer_recording_with_weight,
    small_integer_weight,
)
from iron.tune.autotune import Timed
from iron.tune.search import candidates, check, fit, measure, search

pytestmark = pytest.mark.usefixtures("device")


def _wide_weight(M: int, K: int) -> np.ndarray:
    """Return a real bf16 weight whose every row spans enough exponents to overflow a small coded capacity."""
    vals = [((-1) ** i) * 2.0 ** (i % 64 - 32) for i in range(K)]
    row = np.array(vals, dtype=np.float32).astype(bfloat16)
    return np.tile(row, (M, 1))


def _full_weight(M: int, K: int) -> np.ndarray:
    """Return ``small_integer_weight`` with ``CODED_CAPACITY`` zeros in every row: each an exception, so every row decodes at full capacity."""
    weight = small_integer_weight((M, K), 0)
    rng = np.random.default_rng(1)
    for row in weight:
        row[rng.choice(K, CODED_CAPACITY, replace=False)] = 0
    return weight


def _coded_region(
    M: int,
    K: int,
    rows: int,
    num_aie_columns: int,
    workers: tuple[tuple[int, ...], ...] = ((0, 1),),
) -> Region:
    """Return ``Decode`` into the ``GEMV`` it feeds, a lane each to a lane each.

    The ``GEMV`` reads the decode's rows as its tiles. On one worker by default;
    ``workers=()`` runs the decode on cores of its own.
    """
    return Region(
        parts=(
            Member(
                cls=Decode,
                dims=dict(M=M, K=K),
                tunables=dict(rows=rows, num_aie_columns=num_aie_columns),
            ),
            Member(
                cls=GEMV,
                dims=dict(M=M, K=K),
                tunables=dict(
                    num_aie_columns=num_aie_columns,
                    num_channels=1,
                    tile_size_input=rows,
                    tile_size_output=M // num_aie_columns,
                ),
            ),
        ),
        edges=(Edge(0, "out", 1, "A"),),
        workers=workers,
    )


def test_coding_legality_depends_on_the_weights_own_values(device):
    """``Decode`` has no plain fallback: a weight a ``GEMV``'s own ``coded_a`` flag would read plain refuses it instead.

    ``Recording.code_weights`` is real, device-free host work (what a compile runs
    before any build): a weight whose coded form overflows its capacity is read plain
    with a warning where its reader can fall back (``GEMV``'s ``coded_a``), and refused
    where it cannot (``Decode``, which only ever reads coded rows).
    """
    wide = _wide_weight(M=128, K=64)

    class PlainCoded(iron.Graph):
        def __init__(self, weight):
            self.w = iron.param(weight)

        def body(self, x):
            return GEMV.step(
                self.w,
                x,
                coded_a=True,
                num_aie_columns=1,
                tile_size_input=1,
                tile_size_output=128,
            )

    plain_coded = PlainCoded(wide).record(x=(64,))
    plain_coded.code_weights()
    assert "w" in plain_coded.read_plain

    decode_consumer = coded_consumer_recording_with_weight(
        rows=1, num_aie_columns=1, weight=wide
    )
    with pytest.raises(ValueError, match="no flag to read it plain"):
        decode_consumer.code_weights()


def test_coding_is_proposed_wherever_capacity_holds_at_that_width(tmp_path, device):
    """Coding round-trips as a ``Region`` whose ``Decode`` and its consumer share a worker, and is proposed wherever capacity holds."""
    decode, gemv = coded_consumer(M=128, K=128, rows=1, num_aie_columns=1)
    recording = coded_consumer_recording(
        "coded_candidates", decode.resolved(device), gemv.resolved(device)
    )
    entry = Entry(root=_coded_region(M=128, K=128, rows=1, num_aie_columns=1))
    profile = Profile()
    profile.add_entry(entry)
    path = tmp_path / "profile.json"
    profile.save(path)
    loaded = Profile.load(path)
    assert loaded.entries() == [entry]
    found = list(candidates([Timed(recording)], loaded, device))
    assert any(
        isinstance(e.apply(loaded).entries()[-1].root, Region)
        and e.apply(loaded).entries()[-1].root.workers == ((0, 1),)
        for e in found
    )


# On one worker a core holds its call's rows, 32 at four columns; on cores of
# its own, at one column the decode's lanes meet the GEMV's as they are.
@pytest.mark.parametrize(
    ("workers", "columns"), [(((0, 1),), 4), ((), 1)], ids=["one_worker", "own_cores"]
)
@pytest.mark.supported_devices("npu1", "npu2")
def test_coded_weights_are_bit_identical_to_plain(workers, columns, device):
    """A coded weight decoded on chip, on its consumer's cores or its own, is bit-identical to the plain weight the untuned build reads.

    The recording carries a real weight (``coded_consumer_recording_with_weight``): both
    lossless coding and its legality depend on the weight's own values, not only the
    shapes ``Decode`` and ``GEMV`` are built at.
    """
    weight = small_integer_weight((128, 128), 0)
    recording = coded_consumer_recording_with_weight(
        rows=1, num_aie_columns=columns, weight=weight
    )
    base = Profile()
    coded_profile = Profile()
    coded_profile.add_entry(
        Entry(
            root=_coded_region(
                M=128, K=128, rows=1, num_aie_columns=columns, workers=workers
            )
        )
    )
    result = check(
        coded_profile,
        base,
        [Timed(recording)],
        device,
        refinement=Refinement.EXACT,
    )
    assert result.ok, result.why


def test_a_weight_read_again_each_batch_takes_its_decode_run_once_a_read(device):
    """A GEMV reading its one A whole in each of 8 batches, fed on-chip by Decode: the decode runs once a read.

    Their lanes meet only with the decode run 8 times a call
    (``Operator.run_again``), which the composer gives it; fit holds the
    region.
    """
    weight = small_integer_weight((256, 512), 0)
    recording = coded_consumer_recording_with_weight(
        rows=1, num_aie_columns=4, weight=weight, num_batches=8
    )
    once = Decode(M=256, K=512, rows=1, num_aie_columns=4).resolved(device)
    passed = once._with_tunables(**once.run_again(8)).resolved(device)
    gemv = GEMV(
        M=256,
        K=512,
        num_aie_columns=4,
        tile_size_input=1,
        tile_size_output=64,
        num_batches=8,
        repeat=8,
        feed_b=True,
    ).resolved(device)
    assert gemv.whole_passes("A") == 8
    assert "8 times" in (gemv.A.mismatch(once.out, device) or "")
    assert gemv.A.mismatch(passed.out, device) is None
    profile = Profile()
    profile.add_entry(
        Entry(root=_coded_region(M=256, K=512, rows=1, num_aie_columns=4, workers=()))
    )
    tunables, _ = composed(recording, profile)
    assert tunables[0]["passes"] == 8
    verdict = fit(profile, [Timed(recording)], device)
    assert verdict.ok, verdict.why


def _decode_bound_region(M: int, K: int, decode_columns: int) -> Region:
    """Return ``Decode`` on ``decode_columns`` columns into the ``GEMV`` on 4 its weight feeds, staged: each decoded lane split between GEMV lanes."""
    return Region(
        parts=(
            Member(
                cls=Decode,
                dims=dict(M=M, K=K),
                tunables=dict(rows=1, num_aie_columns=decode_columns),
            ),
            Member(
                cls=GEMV,
                dims=dict(M=M, K=K),
                tunables=dict(
                    num_aie_columns=4,
                    num_channels=1,
                    tile_size_input=1,
                    tile_size_output=M // 4,
                ),
            ),
        ),
        edges=(Edge(0, "out", 1, "A", kind=EdgeKind.STAGED),),
        workers=(),
    )


def test_a_weight_read_again_is_restaged_once_a_pass(device):
    """Decode on 2 columns into a GEMV on 4 reading its one A in each of 8 batches: the staged edge restages each pass as the first.

    Its lanes split each decoded lane between two GEMV lanes; every pass of
    the weight (``Operator.whole_passes``) is the same restage, so fit holds
    the region with the decode run 8 times a call.
    """
    weight = small_integer_weight((512, 512), 0)
    recording = coded_consumer_recording_with_weight(
        rows=1, num_aie_columns=4, weight=weight, num_batches=8
    )
    region = _decode_bound_region(M=512, K=512, decode_columns=2)
    analysis = Derivation(region, recording, device).analysis()
    assert analysis.hand_off[region.edges[0]] is HandOff.SPLIT
    profile = Profile()
    profile.add_entry(Entry(root=region))
    tunables, _ = composed(recording, profile)
    assert tunables[0]["passes"] == 8
    verdict = fit(profile, [Timed(recording)], device)
    assert verdict.ok, verdict.why


@pytest.mark.extensive
@pytest.mark.supported_devices("npu2")
def test_a_decode_run_once_a_read_into_a_batched_gemv_is_bit_identical(device):
    """The coded region over a GEMV re-reading its weight in each of 256 batches: bit-identical to the steps apart."""
    weight = small_integer_weight((2048, 8192), 0)
    recording = coded_consumer_recording_with_weight(
        rows=1, num_aie_columns=4, weight=weight, num_batches=256
    )
    profile = Profile()
    profile.add_entry(
        Entry(root=_coded_region(M=2048, K=8192, rows=1, num_aie_columns=4, workers=()))
    )
    result = check(
        profile, Profile(), [Timed(recording)], device, refinement=Refinement.EXACT
    )
    assert result.ok, result.why


@pytest.mark.extensive
@pytest.mark.supported_devices("npu1", "npu2")
def test_coding_is_kept_only_where_ddr_bytes_saved_beat_the_decode_cost(device):
    """The tuner keeps coding on a weight-bound decode ``GEMV`` and drops it on a compute-bound one.

    Both calls run a real ``Decode`` into the ``GEMV`` its weight feeds
    (``coded_consumer_recording_with_weight``), and the same ``_coded_region``
    is held to each, the decode on cores of its own: on its consumer's, a core
    would hold its call's 512 rows. The weight-bound call reads one row
    against a 2048x8192 weight whose rows sit well inside capacity. The
    compute-bound call reads 256 rows against a 512x512 weight its ``GEMV``
    reads again each batch, so fused, its decode runs once a batch; every row
    is at capacity (``_full_weight``), so each decode patches 15 exceptions
    into a row of 512 for the same bytes saved.
    """
    weight_bound = coded_consumer_recording_with_weight(
        rows=1, num_aie_columns=4, weight=small_integer_weight((2048, 8192), 0)
    )
    compute_bound = coded_consumer_recording_with_weight(
        rows=1, num_aie_columns=4, weight=_full_weight(512, 512), num_batches=256
    )
    start = Profile()
    weight_bound_entry = Profile()
    weight_bound_entry.add_entry(
        Entry(root=_coded_region(M=2048, K=8192, rows=1, num_aie_columns=4, workers=()))
    )
    compute_bound_entry = Profile()
    compute_bound_entry.add_entry(
        Entry(root=_coded_region(M=512, K=512, rows=1, num_aie_columns=4, workers=()))
    )

    weight_bound_calls = [Timed(weight_bound)]
    weight_bound_ratio = measure(
        weight_bound_entry, start, weight_bound_calls, device
    ).ratio
    assert weight_bound_ratio < 0.95
    weight_bound_tuned = search(weight_bound_calls, start, device, budget_s=5.0)
    assert any(
        isinstance(e.root, Region) and len(e.root.steps()) > 1
        for e in weight_bound_tuned.entries()
    )

    compute_bound_calls = [Timed(compute_bound)]
    compute_bound_ratio = measure(
        compute_bound_entry, start, compute_bound_calls, device
    ).ratio
    assert compute_bound_ratio > 1.05
    compute_bound_tuned = search(compute_bound_calls, start, device, budget_s=5.0)
    assert not any(
        isinstance(e.root, Region) and len(e.root.steps()) > 1
        for e in compute_bound_tuned.entries()
    )


def test_a_width_where_a_row_overflows_its_capacity_is_refused_before_any_build(device):
    """A width whose coded row overflows its exception capacity is refused before any build, naming the row."""
    weight = _wide_weight(M=128, K=64)
    recording = coded_consumer_recording_with_weight(
        rows=1, num_aie_columns=1, weight=weight
    )
    profile = Profile()
    profile.add_entry(Entry(root=_coded_region(M=128, K=64, rows=1, num_aie_columns=1)))
    result = fit(profile, [Timed(recording)], device)
    assert not result.ok
    assert result.stage == "counts"
    assert "row" in result.why


def test_coding_part_of_a_shared_array_is_refused_unless_the_split_is_proposed(device):
    """Coding part of a shared array (not every shape sharing it) is refused before any build.

    Unless the candidate also proposes the split, which is not representable yet: the
    two projections share one array as recorded, and only one is fed its decoded
    weight.
    """
    decode, gemv = coded_consumer(M=2048, K=8192, rows=1, num_aie_columns=device.cols)
    other = GEMV(
        M=2048,
        K=8192,
        num_aie_columns=device.cols,
        tile_size_input=1,
        tile_size_output=2048 // device.cols,
    ).resolved(device)
    steps = sequences.steps(
        (decode.resolved(device), "coded", "w"),
        (gemv.resolved(device), "w", "x", "out1"),
        (other, "w2", "x2", "out2"),
    )
    recording = Recording.of_steps(
        "coded_shared_array", steps, ["coded", "x", "w2", "x2"], ["out1", "out2"]
    )
    configuration = Configuration(
        parts=(
            _coded_region(M=2048, K=8192, rows=1, num_aie_columns=device.cols),
            Member(
                cls=GEMV,
                dims=dict(M=2048, K=8192),
                tunables=dict(
                    num_aie_columns=device.cols,
                    tile_size_input=1,
                    tile_size_output=2048 // device.cols,
                ),
            ),
        )
    )
    profile = Profile()
    profile.add_entry(Entry(root=configuration))
    result = fit(profile, [Timed(recording)], device)
    assert not result.ok
    assert result.stage == "counts"
    assert "share an array" in result.why


def test_a_gemv_a_decode_feeds_streams_its_vector_on_its_own(device):
    """Fed on its A, a ``GEMV`` takes its vector on a stream of its own (``feed_b``): unstreamed, B rides A's stream from the host."""
    region = _coded_region(M=128, K=128, rows=1, num_aie_columns=1)
    assert region.step_tunables()[1]["feed_b"] is True


def test_lossy_coding_is_never_proposed(device):
    """Coding is lossless by declaration (``Decode.tolerance`` is exact); a lossy encoding is never among the candidates."""
    decode, gemv = coded_consumer(M=128, K=128, rows=1, num_aie_columns=1)
    resolved = decode.resolved(device)
    assert resolved.tolerance().rtol is None and resolved.tolerance().atol is None
    recording = coded_consumer_recording(
        "lossless_only", resolved, gemv.resolved(device)
    )
    profile = Profile()
    found = list(candidates([Timed(recording)], profile, device))
    # Every entry an edit leaves in the profile: its compositions and each
    # range's of its variants.
    edited = [e.apply(profile) for e in found]
    decode_members = [
        part
        for p in edited
        for entry in (
            *p.entries(),
            *(entry for v in p.variants() for _, entry in v.ranges),
        )
        for part in entry.root.steps()
        if part.cls is Decode
    ]
    assert all(
        part.cls(**part.dims).tolerance().rtol is None for part in decode_members
    )


@pytest.mark.parametrize(
    "tunables",
    [
        pytest.param(
            ({"tile_size_input": 1, "feed_b": False, "coded_a": True},), id="coded"
        ),
        pytest.param(({"num_aie_columns": 4},) * 2, id="unresolved_width"),
    ],
)
def test_candidates_generate_from_a_gemv_setting_a_later_round_adds(tunables, device):
    """The EQUAL fan_in toy from a profile holding its GEMVs at a setting a later round adds: candidates generates every edit it has.

    A coded GEMV's head copy declares its contract, as an inline kernel does,
    so the analysis prices its call. A region whose GEMVs do not resolve at
    4 columns (an output tile past M over its lanes) loads no configuration
    and plans no transfers: fit refuses it.
    """
    _, recording, _, _ = combination_toy(
        device, HandOff.EQUAL, "fan_in", "memtile", "min", "same", "recorded"
    )
    call = Timed(
        recording,
        values={
            v.name: limit.hi - 1 for v, limit in zip(recording.values, recording.limits)
        },
    )
    gemv = next(s.op for s in recording.steps if isinstance(s.op, GEMV))
    dims = Profile.dims(GEMV, vars(gemv))
    profile = Profile()
    profile.add_entry(Entry(Region(tuple(Member(GEMV, dims, t) for t in tunables))))
    for _ in candidates([call], profile, device):
        pass


def test_fit_s_image_keeps_a_coded_entry_at_its_recorded_value(device):
    """A GEMV recorded plain whose shape entry sets ``coded_a``: fit's image and the build keep it at the recorded value, not the entry's.

    Coding is decided per array before the search (``declare.operator.coding_tunables``,
    ``Recording.code_weights``), not by a shape entry: ``Profile.moved`` leaves
    a coding tunable alone, as ``fusion_tunables.rebuild`` already does for the
    build, so ``Profile.tuned`` (fit's image) and ``Profile.as_built`` (a
    region's own) agree with ``apply_profile`` (the actual build).
    """
    gemv = GEMV(M=2048, K=2048, num_aie_columns=4)
    recording = Recording.of_steps(
        "coded_entry", sequences.steps((gemv, "W", "x", "y")), ["W", "x"], ["y"]
    )
    profile = Profile()
    profile.add(GEMV, M=2048, K=2048, coded_a=True)
    with aie_utils.set_current_device(device):
        assert "coded_a" not in profile.moved(gemv, recording.version)
        fitted = profile.tuned(image_recording(recording, profile))
        built, _, _ = apply_profile(recording, profile, device)
    assert fitted.steps[0].op.coded_a == gemv.coded_a
    assert built.steps[0].op.coded_a == gemv.coded_a


def test_fit_s_derivation_keeps_a_coded_region_member_at_its_recorded_value(device):
    """``GEMV`` into ``SiLU`` as a region, the ``GEMV`` recorded plain and its shape entry coding its weight: fit's ``Derivation`` and the build agree on ``coded_a``."""
    gemv = GEMV(M=2048, K=2048, num_aie_columns=4)
    silu = SiLU(size=2048, num_aie_columns=4)
    recording = Recording.of_steps(
        "coded_region",
        sequences.steps((gemv, "W", "x", "y"), (silu, "y", "out")),
        ["W", "x"],
        ["out"],
    )
    region = Region((member(gemv), member(silu)), (CompositionEdge(0, "C", 1, "x"),))
    profile = Profile()
    profile.add(GEMV, M=2048, K=2048, coded_a=True)
    entry = Entry(region)
    profile.add_entry(entry)
    with aie_utils.set_current_device(device):
        result = fit(profile, [Timed(recording)], device)
        assert result.ok, result.why
        fitted = profile.tuned(image_recording(recording, profile))
        derivation = Derivation(region, fitted, device)
        built, _, _ = apply_profile(recording, profile, device)
        match = built.occurrences(entry)[0]
    assert derivation.ops[0].coded_a == gemv.coded_a
    assert built.steps[match[0]].op.coded_a == gemv.coded_a


def test_a_region_member_s_coding_tunable_is_left_at_its_recorded_value(device):
    """``GEMV`` into ``SiLU`` as a region, the ``GEMV`` recorded plain, its member setting ``coded_a``: fit's ``Derivation`` and the build keep it plain.

    Coding is decided per array before the search: a region member, as a
    shape entry, leaves it at its recorded value.
    """
    gemv = GEMV(M=2048, K=2048, num_aie_columns=4)
    silu = SiLU(size=2048, num_aie_columns=4)
    recording = Recording.of_steps(
        "coded_member",
        sequences.steps((gemv, "W", "x", "y"), (silu, "y", "out")),
        ["W", "x"],
        ["out"],
    )
    coded = dataclasses.replace(member(gemv), tunables={"coded_a": True})
    region = Region((coded, member(silu)), (CompositionEdge(0, "C", 1, "x"),))
    assert "coded_a" not in region.step_tunables()[0]
    profile = Profile()
    entry = Entry(region)
    profile.add_entry(entry)
    with aie_utils.set_current_device(device):
        result = fit(profile, [Timed(recording)], device)
        assert result.ok, result.why
        fitted = profile.tuned(image_recording(recording, profile))
        derivation = Derivation(region, fitted, device)
        built, _, _ = apply_profile(recording, profile, device)
        match = built.occurrences(entry)[0]
    assert derivation.ops[0].coded_a is False
    assert built.steps[match[0]].op.coded_a is False
