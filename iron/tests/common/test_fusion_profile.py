# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""A recording's admissible on-chip fusions, and a profile's regions as a compile builds them, device-free.

Round trips, ``candidates`` and the compile wiring.
"""

import dataclasses
import json
from pathlib import Path

import numpy as np
import pytest
from ml_dtypes import bfloat16

import iron
from iron import Profile, Scratchpad
from iron.common.declare.composition import Configuration, Entry, Member, Region
from iron.common.elementwise import FinishStep
from iron.common.graph.compiled import _words, apply_profile
from iron.common.graph.fusion import _hand_offs, admits, candidates
from iron.common.image.step import Edge, Fusion, FusionKind
from iron.operators.elementwise_add import ElementwiseAdd
from iron.operators.elementwise_mul import ElementwiseMul
from iron.operators.gemm import GEMM, GEMMPlacement
from iron.operators.gemv import GEMV
from iron.operators.relu import ReLU
from iron.operators.silu import SiLU
from iron.operators.tanh import Tanh
from iron.tests.support import fusable, llama_model
from iron.tests.support.graphs import Chain as ChainGraph

pytestmark = pytest.mark.usefixtures("npu2")

# A fixture is found by its name in the test module.
llama_recordings = llama_model.llama_recordings

LLAMA_NPU2_PROFILE = Path(__file__).resolve().parents[2] / (
    "applications/llama/profiles/npu2.json"
)

W = np.zeros(2048, bfloat16)


def _fused_graph(profile=None):
    """Return a graph recording ``ElementwiseMul(SiLU(x), W)``, fusable at size=2048."""

    class Fused(iron.Graph):
        def body(self, x):
            gate = SiLU.step(x, tile_size=2048, num_aie_columns=1)
            return ElementwiseMul.step(gate, W, tile_size=2048, num_aie_columns=1)

    if profile is not None:
        Fused.profile = profile
    return Fused()


# --------------------------------------------------------------------------
# A profile's JSON form
# --------------------------------------------------------------------------


def test_a_members_enum_tunable_loads_as_its_member(tmp_path):
    p = Profile()
    p.add_entry(
        Entry(
            Configuration(
                parts=(
                    Member(
                        GEMM,
                        dict(M=256, K=256, N=256),
                        {"placement": GEMMPlacement.TILES},
                    ),
                    Member(GEMM, dict(M=256, K=256, N=512)),
                )
            )
        )
    )
    path = tmp_path / "profile.json"
    p.save(path)
    (entry,) = Profile.load(path).entries()
    assert entry.root.parts[0].tunables["placement"] is GEMMPlacement.TILES


def test_a_tunable_entry_over_a_tuple_valued_dim_matches_after_save_and_load(tmp_path):
    gemv = GEMV(M=2048, K=2048).resolved()
    assert gemv.finish == ()  # the tuple this guards

    p = Profile()
    p.add(GEMV, M=2048, K=2048, finish=gemv.finish, num_aie_columns=8)
    path = tmp_path / "profile.json"
    p.save(path)
    loaded = Profile.load(path)
    assert loaded.tunables_for(GEMV, dict(M=2048, K=2048, finish=gemv.finish)) == {
        "num_aie_columns": 8
    }


def test_a_composition_naming_a_folded_finish_saves_and_loads_back_equal(tmp_path):
    """A member whose producer runs a folded step on its cores (``finish``) saves its finish steps, their consumers by catalog name and their dtypes, and loads them back equal."""
    silu = FinishStep.of(SiLU(size=64, tile_size=32), 0)
    mul = FinishStep.of(ElementwiseMul(size=64, tile_size=32), 0)
    assert mul.dims and mul.binary  # dtypes and a second input, both carried
    members = (
        Member(GEMV, dict(M=64, K=256, finish=(silu,))),
        Member(GEMM, dict(M=64, K=256, N=64, finish=(mul,))),
    )
    p = Profile()
    p.add_entry(Entry(Region(members, ())))
    path = tmp_path / "profile.json"
    p.save(path)
    (loaded,) = Profile.load(path).entries()
    assert loaded == p.entries()[0]
    roundtrip = tmp_path / "roundtrip.json"
    Profile.load(path).save(roundtrip)
    assert roundtrip.read_text() == path.read_text()


def test_a_profile_of_shape_entries_alone_saves_only_them(tmp_path):
    p = Profile()
    p.add(SiLU, num_aie_columns=1)
    path = tmp_path / "profile.json"
    p.save(path)
    assert set(json.loads(path.read_text())) == {"entries"}

    roundtrip = tmp_path / "roundtrip.json"
    Profile.load(path).save(roundtrip)
    assert roundtrip.read_text() == path.read_text()


def test_an_empty_profile_saves_without_trailing_whitespace(tmp_path):
    path = tmp_path / "profile.json"
    Profile().save(path)
    assert path.read_text() == '{"entries": [\n]}\n'
    assert len(Profile.load(path)) == 0


def test_an_existing_profile_saves_byte_identically(tmp_path):
    original = LLAMA_NPU2_PROFILE.read_text()
    roundtrip = tmp_path / "npu2.json"
    Profile.load(LLAMA_NPU2_PROFILE).save(roundtrip)
    assert roundtrip.read_text() == original


# --------------------------------------------------------------------------
# candidates(): a recording's admissible fusions
# --------------------------------------------------------------------------


def test_candidates_finds_silu_mul_and_decodes_gemv_add_residuals(llama_recordings):
    """Decode finds SiLU -> ElementwiseMul and GEMV.C -> ElementwiseAdd.b per layer; the prompt chunk (GEMM projections) finds only Copy.y -> RMSNorm.x."""
    decode, prompt = llama_recordings
    for recording, gemv_add_edges in ((decode, 4), (prompt, 0)):
        edges = [f for f in candidates(recording) if len(f.steps) == 2]
        kinds = [
            (
                type(recording.steps[f.steps[0]].op.resolved()).__name__,
                f.edges[0].output,
                type(recording.steps[f.steps[1]].op.resolved()).__name__,
                f.edges[0].input,
            )
            for f in edges
        ]
        silu_mul = [k for k in kinds if k[0] == "SiLU"]
        gemv_add = [k for k in kinds if k[0] == "GEMV"]
        assert all(k == ("SiLU", "y", "ElementwiseMul", "a") for k in silu_mul)
        assert all(k == ("GEMV", "C", "ElementwiseAdd", "b") for k in gemv_add)
        assert len(silu_mul) == 2  # SMALL's num_hidden_layers
        assert len(gemv_add) == gemv_add_edges

    # A plain Copy feeding RMSNorm is admissible too: candidates() tries a
    # real build, not just Elementwise pairs.
    kinds = {
        (
            type(prompt.steps[f.steps[0]].op.resolved()).__name__,
            type(prompt.steps[f.steps[1]].op.resolved()).__name__,
        )
        for f in candidates(prompt)
        if len(f.steps) == 2
    }
    assert ("Copy", "RMSNorm") in kinds


def test_mismatched_tile_sizes_stage_the_edge():
    """A stream edge refuses SiLU's 768-element tiles into ElementwiseMul's 1024; a staged one forwards them through a memtile.

    Neither is a whole number of the other, so no one fifo delivers them.
    """
    up = np.zeros(3072, bfloat16)

    class Mismatched(iron.Graph):
        def body(self, x):
            gate = SiLU.step(x, tile_size=768, num_aie_columns=1)
            return ElementwiseMul.step(gate, up, tile_size=1024, num_aie_columns=1)

    recording = Mismatched().record(x=(3072,))
    assert candidates(recording, (FusionKind.STREAM,)) == ()
    assert candidates(recording) == (
        Fusion(FusionKind.STAGED, (0, 1), (Edge(0, "y", 1, "a"),)),
    )


@pytest.mark.parametrize(
    "made, taken", [(1024, 512), (512, 1024)], ids=["reader_smaller", "reader_larger"]
)
def test_tiles_a_whole_number_of_the_other_s_stream_the_edge(made, taken):
    """SiLU's tiles into ElementwiseMul's, either a whole number of the other's, stream on one fifo, each end at its own object size."""

    class Delivered(iron.Graph):
        def body(self, x):
            gate = SiLU.step(x, tile_size=made, num_aie_columns=1)
            return ElementwiseMul.step(gate, W, tile_size=taken, num_aie_columns=1)

    recording = Delivered().record(x=(2048,))
    assert candidates(recording) == (fusable.stream(0, "y", "a"),)


def test_an_edge_that_raises_raises_again_rather_than_caching_no_fusion():
    silu = SiLU(size=2048, tile_size=2048, num_aie_columns=1).resolved()
    mul = ElementwiseMul(size=2048, tile_size=2048, num_aie_columns=1).resolved()
    for _ in range(2):
        with pytest.raises(KeyError, match="nonexistent"):
            admits(silu, "y", mul, "nonexistent")


class _FlipThenBreak(iron.Graph):
    """SiLU's ``x`` fed to a GEMV's ``B`` (streamed only at ``feed_b``), and with ``twice`` read twice by one later step."""

    def __init__(self, twice: bool):
        self.w = iron.param(np.zeros((2048, 2048), bfloat16))
        self.twice = twice

    def body(self, a, r):
        x = SiLU.step(a, tile_size=256)
        y = GEMV.step(self.w, x, tile_size_input=4, tile_size_output=256)
        z = ElementwiseAdd.step(y, r, tile_size=256)
        if self.twice:
            return z, ElementwiseMul.step(x, x, tile_size=256)
        return z


@pytest.mark.parametrize("twice", [False, True])
def test_a_reader_flips_only_where_its_root_is_a_hand_off(twice):
    recording = _FlipThenBreak(twice).record(a=(2048,), r=(2048,))
    ops = [s.op.resolved() for s in recording.steps]
    hand_offs = _hand_offs(recording, ops)
    assert ("silu0" in hand_offs) is not twice
    assert ops[1].feed_b is not twice


def test_matching_tile_sizes_admit_the_edge():
    recording = _fused_graph().record(x=(2048,))
    assert candidates(recording) == (fusable.stream(0, "y", "a"),)


def test_candidates_includes_overlapping_sub_runs_of_a_longer_admissible_run():
    # add, silu, mul, add, silu: admissible at every adjacent pair, one
    # connected run of all five steps; every contiguous sub-run of 2+ steps
    # is a candidate, overlapping ones included.
    recording = ChainGraph(size=2048, tile=2048, columns=1).record(a=(2048,), b=(2048,))
    found = candidates(recording)
    pairs = tuple(f for f in found if len(f.steps) == 2)
    assert pairs == (
        fusable.stream(0, "y", "x"),
        fusable.stream(1, "y", "a"),
        fusable.stream(2, "y", "a"),
        fusable.stream(3, "y", "x"),
    )
    assert len(found) == 10  # every contiguous window of 2..5 of 5 steps
    whole = next(f for f in found if f.steps == (0, 1, 2, 3, 4))
    assert whole.kind is FusionKind.STREAM
    assert len(whole.edges) == 4


# --------------------------------------------------------------------------
# Graph.compile: a profile's regions reach Image unchecked
# --------------------------------------------------------------------------


def _fusion_profile() -> Profile:
    """Return a profile streaming SiLU into the multiply, a region of size 2048."""
    p = Profile()
    p.add_entry(
        Entry(
            Region(
                parts=(
                    Member(SiLU, dict(size=2048)),
                    Member(ElementwiseMul, dict(size=2048)),
                ),
                edges=(Edge(0, "y", 1, "a"),),
            )
        )
    )
    return p


def test_compile_passes_full_elf_fusions_to_the_image():
    version = _fused_graph(_fusion_profile()).compile(
        full_elf=True, check=False, x=(2048,)
    )
    # The region's fusion, with the least depth the analysis gives its edge.
    (fusion,) = version.sequence.fusions
    assert dataclasses.replace(fusion, least=()) == fusable.stream(0, "y", "a")


def test_compile_applies_a_regions_own_tunables_to_its_steps():
    """A step inside a region is rebuilt at its member's tunables, narrower than how the graph recorded it.

    A stream edge's producer and consumer must still meet at the same lane count.
    """
    size = 8192
    w = np.zeros(size, bfloat16)

    class Fused(iron.Graph):
        def body(self, x):
            gate = SiLU.step(x, tile_size=2048, num_aie_columns=4)
            return ElementwiseMul.step(gate, w, tile_size=2048, num_aie_columns=4)

    p = Profile()
    p.add_entry(
        Entry(
            Region(
                parts=(
                    Member(SiLU, dict(size=size), {"num_aie_columns": 2}),
                    Member(ElementwiseMul, dict(size=size), {"num_aie_columns": 2}),
                ),
                edges=(Edge(0, "y", 1, "a"),),
            )
        )
    )
    Fused.profile = p
    version = Fused().compile(full_elf=True, check=False, x=(size,))
    silu, mul = version.recording.steps[0].op, version.recording.steps[1].op
    assert silu.num_aie_columns == 2  # the region's own, narrower than recorded (4)
    assert mul.num_aie_columns == 2  # a stream edge's lanes must still match


class BoundedPair(iron.Graph):
    def body(self, x, *, n: Scratchpad[np.int32]):
        return Tanh.step(ReLU.step(x[:n], num_aie_columns=4), num_aie_columns=4)


def test_a_narrowed_step_keeps_its_per_call_values(npu2):
    """A step a configuration narrows is a design of its own, reading its own value symbols.

    Each value bound to the recorded step is written to the narrowed one's.
    """
    recording = BoundedPair().record(x=(4096,))
    p = Profile()
    p.add_entry(
        Entry(
            Configuration(
                parts=(
                    Member(ReLU, dict(size=4096), {"num_aie_columns": 2}),
                    Member(Tanh, dict(size=4096), {"num_aie_columns": 2}),
                )
            )
        )
    )
    patched, _, packing = apply_profile(recording, p, npu2)
    assert packing.groups
    written = {w.symbol for w in _words(patched)[0]}
    for old, new in zip(recording.steps, patched.steps):
        names = {b.member.name for b in recording.bindings if b.op is old.op}
        assert names and new.op.num_aie_columns == 2
        assert {new.op.value(n).symbol for n in names} <= written


def test_compile_withholds_fusions_under_check_but_not_a_step_per_xclbin():
    checked = _fused_graph(_fusion_profile()).compile(check=True, x=(2048,))
    assert checked.plan.full_elf is False and checked.sequence.fusions == ()

    per_step = _fused_graph(_fusion_profile()).compile(
        full_elf=False, check=False, x=(2048,)
    )
    assert per_step.plan.full_elf is False
    (fusion,) = per_step.sequence.fusions
    assert dataclasses.replace(fusion, least=()) == fusable.stream(0, "y", "a")


def test_a_profile_with_no_regions_compiles_unaffected():
    version = _fused_graph().compile(full_elf=True, check=False, x=(2048,))
    assert version.sequence.fusions == ()
