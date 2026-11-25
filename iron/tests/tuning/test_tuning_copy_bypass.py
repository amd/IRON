# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""A stream out of a Copy the composer builds as no lanes: its reader reads the Copy's source through the Copy's walk (``Fusion.bypassed``)."""

from __future__ import annotations

import dataclasses
import re

import numpy as np
import pytest
from aie.iron import Program
from aie.utils import set_current_device
from aie.utils.verify import Tolerance, compare
from ml_dtypes import bfloat16

import iron
from iron import Scratchpad
from iron.common.declare import Profile
from iron.common.declare.composition import Edge, Entry, Refinement, Region
from iron.common.design import OperatorDesign
from iron.common.graph.fusion import bypasses, composed
from iron.common.graph.record import Recording
from iron.common.graph.sdf import Derivation
from iron.common.image.compose import fused_configuration
from iron.common.image.step import EdgeKind
from iron.operators.copy import Copy
from iron.operators.gemv import GEMV
from iron.operators.rms_norm import RMSNorm
from iron.operators.rope import RoPE
from iron.tests.support import sequences
from iron.tests.support.toys_edges import angles_row_into_ropes, member
from iron.tune.autotune import Timed
from iron.tune.fusions import Applied
from iron.tune.search import check, fit

_POSITION = {"position": 5}


def _composed(recording, region):
    """Return ``region``'s fusion in ``recording`` and its arrays as the composer builds them."""
    profile = Profile()
    profile.add_entry(Entry(region))
    _, (fusion,) = composed(recording, profile)
    designs = [OperatorDesign(recording.steps[j].op.resolved()) for j in fusion.steps]
    _, arrays = fused_configuration("bypass", fusion, designs)
    return fusion, arrays


def test_a_copy_read_outside_its_region_keeps_running_its_reader_reading_its_source(
    device,
):
    """The q RoPE reads the angles row from its table through the Copy's walk; the Copy still runs for the k RoPE outside the region.

    The Copy's angles stream into the q RoPE is no lanes the composer
    builds, so it is bypassed: the reader's fill carries the Copy's offset
    at the call's position.
    The fit's analysis lands the fill as the build does. On an xclbin a
    step that does not run its own sequence takes no per-call offset, so it
    waits there.
    """
    recording, region = angles_row_into_ropes(readers=2)
    fusion, arrays = _composed(recording, region)
    ops = [recording.steps[j].op for j in fusion.steps]
    assert fusion.bypassed and not fusion.dissolved(ops)
    copied, rope = arrays
    assert copied.workers or copied.built is not None
    (built,) = [b for b in rope.op.buffers if b.name == "angles"]
    assert built.through is not None and built.through[1] is not None
    derivation = Derivation(region, recording, device)
    assert set(derivation.read_through) == set(derivation.bypassed)
    (derived,) = [b for b in derivation.recorded[1][0].op.buffers if b.name == "angles"]
    assert [str(t) for _, t, _, _ in derived.transfers(device)] == [
        str(t) for _, t, _, _ in built.transfers(device)
    ]
    profile = Profile()
    profile.add_entry(Entry(region))
    if device.can_dispatch_full_elf:
        result = fit(profile, [Timed(recording, values=_POSITION)], device)
        assert result.ok, result.why
        return
    with pytest.raises(NotImplementedError, match="per-call offset on an xclbin"):
        fit(profile, [Timed(recording, values=_POSITION)], device)


def test_a_bypassed_edge_s_least_depth_leaves_the_build_with_it(device):
    """Composed with the device, the fusion carries each edge's least depth.

    The bypassed edge, built as no lanes, takes its least with it, and the
    rest builds.
    """
    recording, region = angles_row_into_ropes(readers=2)
    profile = Profile()
    profile.add_entry(Entry(region))
    _, (fusion,) = composed(recording, profile, device=device)
    assert fusion.bypassed and len(fusion.least) == len(fusion.edges)
    designs = [OperatorDesign(recording.steps[j].op.resolved()) for j in fusion.steps]
    _, arrays = fused_configuration("bypass", fusion, designs)
    (built,) = [b for b in arrays[1].op.buffers if b.name == "angles"]
    assert built.through is not None


def test_a_copy_read_only_by_its_region_s_reader_builds_nothing(device):
    """The angles row read by the q RoPE alone: bypassed with no reader left, the Copy dissolves and builds nothing."""
    recording, region = angles_row_into_ropes(readers=1)
    fusion, arrays = _composed(recording, region)
    ops = [recording.steps[j].op for j in fusion.steps]
    assert set(fusion.dissolved(ops)) == set(fusion.bypassed)
    copied, _ = arrays
    assert not copied.workers


def test_a_copy_into_a_norm_builds_as_lanes(device):
    """A Copy streaming into RMSNorm, lanes the composer builds, is not bypassed: it builds as it did."""
    copy = Copy(input_buffer_size=2048)
    norm = RMSNorm(rows=1, tile_size=2048)
    recording = Recording.of_steps(
        "copy_into_norm",
        sequences.steps((copy, "x", "c"), (norm, "c", "y")),
        ["x"],
        ["y"],
    )
    region = Region((member(copy), member(norm)), (Edge(0, "y", 1, "x"),))
    fusion, _ = _composed(recording, region)
    assert not fusion.bypassed


def test_a_copy_whose_readers_are_all_bypassed_builds_nothing(device):
    """Both RoPEs in the region, each reading the angles row through the Copy's walk: no reader is left, so the Copy builds nothing.

    Each RoPE's x, angles and y lanes are the module's six fifos, none of
    them the Copy's. The analysis clears the Copy too, so fit counts
    nothing for it.
    """
    recording, _ = angles_row_into_ropes(readers=2)
    region = Region(
        tuple(member(s.op) for s in recording.steps),
        (Edge(0, "y", 1, "angles"), Edge(0, "y", 2, "angles")),
    )
    profile = Profile()
    profile.add_entry(Entry(region))
    _, (fusion,) = composed(recording, profile)
    ops = [recording.steps[j].op for j in fusion.steps]
    assert len(fusion.bypassed) == 2
    assert set(fusion.dissolved(ops)) == set(fusion.bypassed)
    designs = [OperatorDesign(recording.steps[j].op.resolved()) for j in fusion.steps]
    configured, _ = fused_configuration("bypass", fusion, designs)
    text = str(
        Program.compose([configured], entry=configured.runtimes[0]).resolve_program()
    )
    assert len(re.findall(r"aie\.objectfifo @", text)) == 6
    derivation = Derivation(region, recording, device)
    assert set(derivation.dissolved) == set(derivation.bypassed)
    copied = derivation.recorded[0][1]
    assert not (copied.cores or copied.links or copied.transfers)
    if device.can_dispatch_full_elf:
        result = fit(profile, [Timed(recording, values=_POSITION)], device)
        assert result.ok, result.why
        return
    with pytest.raises(NotImplementedError, match="per-call offset on an xclbin"):
        fit(profile, [Timed(recording, values=_POSITION)], device)


@pytest.mark.parametrize("k_inside", [True, False], ids=["both_ropes", "q_only"])
def test_an_angles_edge_inside_a_nested_region_is_bypassed_as_a_flat_one(
    k_inside, device
):
    """The Copy and the q RoPE a region nested in the entry's: their edge is bypassed as it is in the one flat region, by the composer and fit alike.

    With the k RoPE in the outer region, both its readers read through the
    Copy's walk and it builds nothing; with the k RoPE outside, the Copy
    runs for it.
    """
    recording, _ = angles_row_into_ropes(readers=2)
    copied, q, k = (member(s.op) for s in recording.steps)
    inner = Region((copied, q), (Edge(0, "y", 1, "angles"),))
    region = (
        Region((inner, k), (Edge(0, "y", 2, "angles"),))
        if k_inside
        else Region((inner,))
    )
    profile = Profile()
    profile.add_entry(Entry(region))
    _, (fusion,) = composed(recording, profile)
    ops = [recording.steps[j].op for j in fusion.steps]
    pairs = [(0, 1), (0, 2)] if k_inside else [(0, 1)]
    assert [(e.producer, e.consumer) for e in fusion.bypassed] == pairs
    assert bool(fusion.dissolved(ops)) is k_inside
    derivation = Derivation(region, recording, device)
    assert [(e.producer, e.consumer) for e in derivation.bypassed] == pairs
    assert bool(derivation.dissolved) is k_inside
    if device.can_dispatch_full_elf:
        result = fit(profile, [Timed(recording, values=_POSITION)], device)
        assert result.ok, result.why
        return
    with pytest.raises(NotImplementedError, match="per-call offset on an xclbin"):
        fit(profile, [Timed(recording, values=_POSITION)], device)


def test_a_reader_of_part_of_a_copy_is_not_bypassed(device):
    """A RoPE reading the first of two copied angle rows reads part of the Copy's output: not bypassed, its slice waits as a stream's does.

    Bypassed, the reader would fill the Copy's whole walk into an operand
    half its size.
    """
    table = np.random.default_rng(0).uniform(-1, 1, (8, 64)).astype(bfloat16)

    class _TwoRows(iron.Graph):
        def __init__(self):
            self.table = iron.weight(table)

        def body(self, q, *, position: Scratchpad[np.int32]):
            rows = Copy.step(self.table[position : position + 2])
            return RoPE.step(q, rows[0:1].reshape(1, 64), rows=4, cols=64, angle_rows=1)

    recording = _TwoRows().record(q=(4, 64))
    region = Region(
        tuple(member(s.op) for s in recording.steps), (Edge(0, "y", 1, "angles"),)
    )
    assert bypasses(recording, (0, 1), region) == []
    profile = Profile()
    profile.add_entry(Entry(region))
    with pytest.raises(NotImplementedError, match="reads part of what its producer"):
        composed(recording, profile)


@pytest.mark.parametrize("kind", [EdgeKind.STREAM, EdgeKind.STAGED])
def test_a_reader_riding_another_s_lanes_is_not_bypassed(kind, device):
    """A GEMV whose B rides its A lanes (``feed_b`` named off) is not bypassed: B has no fill of its own to read the copied row through.

    Either kind of edge waits by name: the composer builds neither, and fit
    models no edge into B.
    """
    weight = np.random.default_rng(0).standard_normal((256, 256)).astype(bfloat16)

    class _RowIntoGemv(iron.Graph):
        def __init__(self):
            self.w = iron.param(weight)

        def body(self, x, *, position: Scratchpad[np.int32]):
            return GEMV.step(self.w, Copy.step(x[position]))

    recording = _RowIntoGemv().record(x=(8, 256))
    copied, projected = (member(s.op) for s in recording.steps)
    region = Region(
        (copied, dataclasses.replace(projected, tunables={"feed_b": False})),
        (Edge(0, "y", 1, "B", kind=kind),),
    )
    assert bypasses(recording, (0, 1), region) == []
    profile = Profile()
    profile.add_entry(Entry(region))
    with pytest.raises(NotImplementedError, match="the composer builds it neither way"):
        composed(recording, profile)
    with pytest.raises(NotImplementedError, match="streams on no fifo of its own"):
        fit(profile, [Timed(recording, values=_POSITION)], device)


def _rewritten_angles(writer_first: bool):
    """Return the angles row copied from a state table at a call's position into a RoPE, the row rewritten between them or before, and the region of the steps.

    The write is two Copies, the row into a buffer of its own, then into
    the table.
    """
    table = iron.state((8, 64), bfloat16, name="table")

    class _Between(iron.Graph):
        def body(self, q, row, *, position: Scratchpad[np.int32]):
            angles = Copy.step(table[position]).reshape(1, 64)
            table[position] = Copy.step(row)
            return RoPE.step(q, angles, rows=4, cols=64, angle_rows=1)

    class _Before(iron.Graph):
        def body(self, q, row, *, position: Scratchpad[np.int32]):
            table[position] = Copy.step(row)
            angles = Copy.step(table[position]).reshape(1, 64)
            return RoPE.step(q, angles, rows=4, cols=64, angle_rows=1)

    graph = _Before() if writer_first else _Between()
    recording = graph.record(q=(4, 64), row=(64,))
    reading, rope = (2, 3) if writer_first else (0, 3)
    region = Region(
        tuple(member(s.op) for s in recording.steps),
        (Edge(reading, "y", rope, "angles"),),
    )
    return recording, region


@pytest.mark.parametrize(
    "writer_first,refusal",
    [(False, "which a step between them writes"), (True, "a step of the region")],
    ids=["written_between", "written_in_the_region"],
)
def test_a_copy_whose_source_is_rewritten_is_not_bypassed(
    writer_first, refusal, device
):
    """The angles row's table rewritten between the Copy and the RoPE, or by a step of the region, waits by name.

    The reader would read other values than were copied, or its read is
    not shown within the table's lifetime. On an xclbin the phased region
    reading the position waits before.
    """
    recording, region = _rewritten_angles(writer_first)
    profile = Profile()
    profile.add_entry(Entry(region))
    if not device.can_dispatch_full_elf:
        refusal = "an xclbin per step whose steps read per-call values"
    with pytest.raises(NotImplementedError, match=refusal):
        fit(profile, [Timed(recording, values=_POSITION)], device)


@pytest.mark.supported_devices("npu2")
def test_a_bypassed_angles_row_turns_each_call_by_its_position_s_row(device):
    """The q RoPE reading the angles row through the Copy's walk, the k RoPE the copy, at positions 2 and 5 in one run.

    Each call's outputs match numpy's, and the steps' run apart bit for bit.
    """
    recording, region = angles_row_into_ropes(readers=2)
    profile = Profile()
    profile.add_entry(Entry(region))
    calls = [Timed(recording, values={"position": p}) for p in (2, 5)]
    result = check(profile, Profile(), calls, device, Refinement.EXACT)
    assert result.ok, result.why
    rng = np.random.default_rng(1)
    tensors = {
        h.name: rng.standard_normal(h.shape).astype(bfloat16) for h in recording.inputs
    }
    with set_current_device(device):
        applied = Applied.of(calls[0], profile, device)
        assert any(fusion.bypassed for fusion in applied.fused)
        graph = applied.built(device)
        try:
            for position in (2, 5):
                values = {"position": position}
                graph(*(tensors[h.name] for h in recording.inputs), **values)
                want, _ = recording.reference(tensors, values)
                for h, expected in zip(recording.returned, want, strict=True):
                    got = np.asarray(graph.read(h)[h.valid_index(values)], np.float32)
                    verdict = compare(
                        got, np.asarray(expected, np.float32), Tolerance.relative(0.05)
                    )
                    assert verdict, f"{h.name} at {position}: {verdict.detail}"
        finally:
            graph.release()
