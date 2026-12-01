# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""A profile's configurations, device-free.

The designs a configuration loads together, its members' tunables, and a recording's
packed designs composed into one device.
"""

import re

import numpy as np
import pytest
from ml_dtypes import bfloat16

import iron
from iron import Profile
from iron.common.declare.composition import (
    Configuration,
    Entry,
    Member,
    Region,
    Scope,
)
from iron.common.design import OperatorDesign
from iron.common.graph.compiled import apply_profile
from iron.common.image.compose import Composition, Packing
from iron.common.image.link import FullELF
from iron.common.image.sequence import Image
from iron.common.image.step import Edge
from iron.operators.copy import Copy
from iron.operators.elementwise_mul import ElementwiseMul
from iron.operators.gemv import GEMV
from iron.operators.mha import MHA
from iron.operators.silu import SiLU

pytestmark = pytest.mark.usefixtures("npu2")

UP = np.zeros(2048, bfloat16)


class Projection(iron.Graph):
    """``ElementwiseMul(SiLU(W @ x), UP)``: three designs, a decode MLP's."""

    def body(self, w, x):
        y = GEMV.step(w, x)
        gate = SiLU.step(y, tile_size=256)
        return ElementwiseMul.step(gate, UP, tile_size=256)


class Copied(iron.Graph):
    def body(self, x):
        return Copy.step(x)


class Gated(iron.Graph):
    """``ElementwiseMul(SiLU(x), UP)``, and given ``extra`` a copy of it too.

    Two versions over the same SiLU and multiply arrays, as a decode step and a prompt chunk share theirs.
    """

    def body(self, x, extra=None):
        y = ElementwiseMul.step(SiLU.step(x, tile_size=256), UP, tile_size=256)
        if extra is None:
            return y
        return y, Copy.step(extra)


class Attend(iron.Graph):
    """Granite 4.0-H 1B's decode pack: one query's attention, two GEMVs and a copy."""

    def body(self, q, kv, w, v, x, c):
        o = MHA.step(q, KV=kv, heads_interleaved=True)
        return o, GEMV.step(v, GEMV.step(w, x)), Copy.step(c)


def _configured(*members: Member) -> Profile:
    profile = Profile()
    profile.add_entry(Entry(Configuration(parts=members)))
    return profile


def _recording():
    return Projection().record(w=(2048, 2048), x=(2048,))


def _window(profile: Profile) -> Profile:
    """Return ``profile`` with SiLU streaming into the multiply, a region of its own."""
    profile.add_entry(
        Entry(
            Region(
                parts=(Member(SiLU, {}), Member(ElementwiseMul, {})),
                edges=(Edge(0, "y", 1, "a"),),
            )
        )
    )
    return profile


def test_load_refuses_a_profile_naming_packings(tmp_path):
    path = tmp_path / "npu2.json"
    path.write_text(
        '{"entries": [], "packings": [{"members": [{"operator": "SiLU"}, {"operator": "GEMV"}]}]}'
    )
    with pytest.raises(ValueError, match="a profile is"):
        Profile.load(path)


def test_a_recording_s_version_is_each_input_s_name_shape_and_dtype():
    assert Gated().record(x=(2048,), extra=(64,)).version == (
        ("x", (2048,), "bfloat16"),
        ("extra", (64,), "bfloat16"),
    )
    assert Gated().record(x=(2048,)).version == (("x", (2048,), "bfloat16"),)


def test_a_configuration_applies_only_in_the_versions_it_names(npu2):
    """One graph's two versions run the same SiLU and multiply arrays.

    An entry naming one version groups them there and leaves the other's steps as they were.
    """
    alone = Gated().record(x=(2048,))
    copying = Gated().record(x=(2048,), extra=(64,))
    profile = Profile()
    profile.add_entry(
        Entry(
            Configuration(
                parts=(
                    Member(SiLU, {}, {"num_aie_columns": 1}),
                    Member(ElementwiseMul, {}, {"num_aie_columns": 1}),
                )
            ),
            Scope(versions=frozenset({alone.version})),
        )
    )
    packed, _, packing = apply_profile(alone, profile, npu2)
    assert len(packing.groups) == 1 and len(packing.groups[0]) == 2
    assert all(s.op.resolved(npu2).num_aie_columns == 1 for s in packed.steps)
    recorded = [OperatorDesign(s.op.resolved(npu2)).name for s in copying.steps]
    packed, _, packing = apply_profile(copying, profile, npu2)
    assert packing == Packing()
    assert [OperatorDesign(s.op.resolved(npu2)).name for s in packed.steps] == recorded


def test_a_configuration_narrows_its_members_and_groups_their_designs(npu2):
    recording = _recording()
    profile = _configured(
        Member(GEMV, {}, {"num_aie_columns": 2, "num_channels": 2}),
        Member(SiLU, {}, {"num_aie_columns": 1}),
        Member(ElementwiseMul, {}, {"num_aie_columns": 1}),
    )
    packed, _, packing = apply_profile(recording, profile, npu2)
    gemv, silu, mul = (s.op.resolved(npu2) for s in packed.steps)
    assert (gemv.num_aie_columns, gemv.num_channels) == (2, 2)
    assert silu.num_aie_columns == mul.num_aie_columns == 1
    names = tuple(OperatorDesign(op).name for op in (gemv, silu, mul))
    assert packing == Packing((names,))
    # Every per-call value the narrowed steps read is bound to them.
    bound = {id(b.op) for b in packed.bindings}
    assert all(id(s.op) in bound for s in packed.steps if s.op.values)


def test_a_member_resolves_afresh_at_its_tunables(npu2):
    """A Copy's tile_size follows its channels.

    Given two, a 64-element copy resolves 32-element tiles, not the 64 it resolved at one.
    """
    recording = Copied().record(x=(64,))
    assert recording.steps[0].op.resolved(npu2).tile_size == 64
    profile = _configured(
        Member(Copy, {"input_buffer_size": 64}, {"num_channels": 2}),
        Member(SiLU, {"size": 2048}),
    )
    packed, _, _ = apply_profile(recording, profile, npu2)
    op = packed.steps[0].op.resolved(npu2)
    assert (op.num_channels, op.tile_size) == (2, 32)


def test_a_configuration_composes_its_designs_into_one_device(npu2):
    recording = _recording()
    profile = _configured(
        Member(GEMV, {}, {"num_aie_columns": 2, "num_channels": 2}),
        Member(SiLU, {}, {"num_aie_columns": 1}),
        Member(ElementwiseMul, {}, {"num_aie_columns": 1}),
    )
    packed, _, packing = apply_profile(recording, profile, npu2)
    seq = Image(packed, FullELF(packing=packing))
    seq._prepare()
    (group,) = packing.groups
    devices = re.findall(
        r"^  aie\.device\(\w+\) @(\w+) \{$", Composition(seq).text(), re.M
    )
    assert devices == [Packing.device_name(list(group))]


def test_a_window_inside_a_configuration_builds_as_one_device(npu2):
    recording = _recording()
    profile = _window(
        _configured(Member(GEMV, {}), Member(SiLU, {}), Member(ElementwiseMul, {}))
    )
    packed, fused, packing = apply_profile(recording, profile, npu2)
    assert [f.steps for f in fused] == [(1, 2)]
    seq = Image(packed, FullELF(packing=packing), fusions=fused)
    seq._prepare()
    (group,) = packing.groups
    devices = re.findall(
        r"^  aie\.device\(\w+\) @(\w+) \{$", Composition(seq).text(), re.M
    )
    assert devices == [Packing.device_name(list(group))]


def test_a_fused_step_packs_beside_its_fusion_by_the_fusion_s_own_symbol(npu2):
    recording = _recording()
    profile = _window(
        _configured(Member(GEMV, {}), Member(SiLU, {}), Member(ElementwiseMul, {}))
    )
    packed, fused, packing = apply_profile(recording, profile, npu2)
    gemv, silu, mul = (s.op.resolved(npu2) for s in packed.steps)
    symbol = fused[0].name([OperatorDesign(silu).name, OperatorDesign(mul).name])
    (group,) = packing.groups
    assert set(group) == {OperatorDesign(gemv).name, symbol}


def test_two_configurations_naming_one_fusion_load_as_one_group(npu2):
    """SiLU's configuration and the multiply's both name their window: groups sharing a design are one."""
    recording = _recording()
    profile = Profile()
    profile.add_entry(Entry(Configuration(parts=(Member(GEMV, {}), Member(SiLU, {})))))
    profile.add_entry(
        Entry(
            Configuration(
                parts=(
                    Member(ElementwiseMul, {}),
                    Member(Copy, {"input_buffer_size": 64}),
                )
            )
        )
    )
    packed, fused, packing = apply_profile(recording, _window(profile), npu2)
    gemv, silu, mul = (s.op.resolved(npu2) for s in packed.steps)
    symbol = fused[0].name([OperatorDesign(silu).name, OperatorDesign(mul).name])
    (group,) = packing.groups
    assert set(group) == {OperatorDesign(gemv).name, symbol}


def test_a_profile_without_configurations_packs_nothing(npu2):
    _, _, packing = apply_profile(_recording(), Profile(), npu2)
    assert packing == Packing()


@pytest.mark.parametrize("cores_per_block,annealed", [(None, True), (3, False)])
def test_a_pack_only_the_annealing_placer_routes_is_placed_by_it(
    cores_per_block, annealed, npu2
):
    """The default placer routes this pack around composed attention, not around split decode's 8 lanes, which the annealing placer routes.

    Its device leaves the composition placed, so aiecc's default placer keeps it.
    """
    recording = Attend().record(
        q=(1, 12, 128),
        kv=(8192, 4, 2, 128),
        w=(1536, 1536),
        v=(512, 1536),
        x=(1536,),
        c=(512,),
    )
    attention = {"num_pipelines": 4}
    if cores_per_block is not None:
        attention["cores_per_block"] = cores_per_block
    profile = _configured(
        Member(MHA, {}, attention),
        Member(GEMV, {"M": 1536}, {"num_aie_columns": 4, "num_channels": 2}),
        Member(GEMV, {"M": 512}, {"num_aie_columns": 4, "num_channels": 2}),
        Member(Copy, {}, {"num_channels": 2}),
    )
    packed, _, packing = apply_profile(recording, profile, npu2)
    seq = Image(packed, FullELF(packing=packing))
    seq._prepare()
    composition = Composition(seq)
    (group,) = composition.packing.groups
    assert bool(composition.packing.annealed) is annealed
    device = Packing.device_name(list(group))
    body = composition.text().split(f"@{device} {{", 1)[1].split("\n  }\n", 1)[0]
    assert ("logical_tile" in body) is not annealed
