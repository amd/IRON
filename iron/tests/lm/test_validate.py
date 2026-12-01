# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""``iron.lm.validate``'s pure parts, device-free.

Version labels, live-fusion and live-packing accounting, bisection's profile subsets, and ``changed_versions``.
"""

import pytest

from iron import Profile
from iron.common.declare.profile import FusionEntry
from iron.common.graph.coded import CodedWeight
from iron.common.graph.fusion import candidates
from iron.common.image.step import FusionKind
from iron.lm import validate
from iron.lm.validate import touches
from iron.operators.elementwise_mul import ElementwiseMul
from iron.operators.gemv import GEMV
from iron.operators.mha import MHA
from iron.operators.silu import SiLU
from iron.tests.support.llama_model import small

pytestmark = pytest.mark.usefixtures("npu2")


def _silu_mul_entry(recording):
    """Return the ``(SiLU, dims)`` -> ``(ElementwiseMul, dims)`` fusion entry ``recording`` admits, in ``Profile.add_fusion``'s own shape, unscoped."""
    fusion = next(
        f
        for f in candidates(recording)
        if len(f.steps) == 2
        and type(recording.steps[f.steps[0]].op.resolved()).__name__ == "SiLU"
    )
    gate = recording.steps[fusion.steps[0]].op.resolved()
    mul = recording.steps[fusion.steps[1]].op.resolved()
    edge = fusion.edges[0]
    return FusionEntry(
        FusionKind.STREAM,
        (
            (SiLU, dict(size=gate.size), None),
            (ElementwiseMul, dict(size=mul.size), None),
        ),
        ((0, edge.output, 1, edge.input),),
    )


def test_version_labels_names_decode_and_prompt():
    assert validate.version_labels(small()) == ["decode", "prompt"]


def test_an_entry_touches_only_the_recording_it_was_taken_from():
    model = small()
    decode_shape, prompt_shape = model.shapes()
    decode = model.record(**decode_shape)
    prompt = model.record(**prompt_shape)
    entry = _silu_mul_entry(decode)
    assert touches("fusion", entry, decode)
    assert not touches("fusion", entry, prompt)  # a different size


def test_classify_entries_tags_by_matching_version():
    model = small()
    decode_shape, prompt_shape = model.shapes()
    recordings = {
        "decode": model.record(**decode_shape),
        "prompt": model.record(**prompt_shape),
    }
    entry = _silu_mul_entry(recordings["decode"])
    candidate = Profile()
    candidate.add_fusion(entry.kind, entry.steps, entry.edges)
    [(tag, matches)] = validate.classify_entries(candidate, recordings)
    assert tag == ("fusion", candidate.fusions()[0])
    assert matches == {"decode"}


def test_classify_entries_tags_a_packing_by_the_versions_it_names():
    """Both versions run SiLU and a multiply; a packing naming the decode step's version is tagged decode alone, one naming none both."""
    model = small()
    decode_shape, prompt_shape = model.shapes()
    recordings = {
        "decode": model.record(**decode_shape),
        "prompt": model.record(**prompt_shape),
    }
    members = [(SiLU, {}), (ElementwiseMul, {})]
    candidate = Profile()
    candidate.add_packing(members, versions=[recordings["decode"].version])
    candidate.add_packing(members)
    scoped, everywhere = validate.classify_entries(candidate, recordings)
    assert scoped[1] == {"decode"}
    assert everywhere[1] == {"decode", "prompt"}


def _raw_entry():
    return FusionEntry(
        FusionKind.STREAM,
        ((SiLU, {"size": 2048}, None), (ElementwiseMul, {"size": 2048}, None)),
        ((0, "y", 1, "a"),),
    )


def test_build_variant_adds_tagged_entries_to_the_stock_profile():
    stock = Profile()
    stock.add(SiLU, tile_size=1024)
    entry = _raw_entry()
    expected = Profile()
    expected.add_fusion(entry.kind, entry.steps, entry.edges)
    variant = validate.build_variant(stock, [("fusion", entry)])
    assert variant.fusions() == expected.fusions()
    assert list(variant) == list(stock)


def test_verify_live_and_changed_versions_see_a_candidates_live_fusion():
    stock_model = small()
    entry = _silu_mul_entry(stock_model.record(**stock_model.shapes()[0]))

    # A real candidate profile is stock's own tunables plus whatever changed: a
    # profile holding the fusion alone would also lose SMALL's own tuned tile
    # sizes, moving the prompt chunk, which the fusion never touches, off
    # stock's build for that reason alone.
    candidate_profile = Profile()
    for cls, dims, tunables, scope in stock_model.profile:
        candidate_profile.add(cls, scope, **dims, **tunables)
    candidate_profile.add_fusion(entry.kind, entry.steps, entry.edges)
    candidate_model = small()
    candidate_model.profile = candidate_profile

    # Every shape, not just decode's: verify_live's pairing is strict, so a
    # version a caller left uncompiled fails loudly rather than vanishing
    # from the comparison (changed_versions would otherwise never see it).
    for shape in stock_model.shapes():
        stock_model.compile(full_elf=True, check=False, **shape)
        candidate_model.compile(full_elf=True, check=False, **shape)

    stock_live = validate.verify_live("stock", stock_model)
    candidate_live = validate.verify_live("candidate", candidate_model)
    assert stock_live["decode"]["n_fusions"] == 0
    # SMALL's two layers share one shape, so the entry (matched by dims
    # alone) fuses both layers' SiLU -> ElementwiseMul.
    assert candidate_live["decode"]["n_fusions"] == 2
    assert candidate_live["decode"]["kinds"] == {"stream": 2}

    assert validate.changed_versions(stock_live, candidate_live) == ["decode"]


def test_verify_live_rejects_a_model_missing_a_compiled_version():
    model = small()
    model.compile(full_elf=True, check=False, **model.shapes()[0])
    with pytest.raises(ValueError):
        validate.verify_live("stock", model)


def test_verify_live_names_the_weights_a_version_reads_coded():
    model = small()
    profile = Profile()
    profile.add(GEMV, coded_a=True)
    model.profile = profile
    decode, *rest = model.shapes()
    version = model.compile(full_elf=True, check=False, **decode)
    for shape in rest:
        model.compile(full_elf=True, check=False, **shape)
    coded = sorted(
        w.name
        for w, _ in version.recording.weights.values()
        if isinstance(w, CodedWeight)
    )
    live = validate.verify_live("coded", model)["decode"]
    assert coded and live["coded_weights"] == coded
    assert live["read_plain"] == {}


def test_verify_live_reads_an_xclbin_per_step(npu1):
    # As llama's npu1 profile: one query packed takes at most 2 pipelines there.
    stock_profile = Profile()
    stock_profile.add(MHA, seq_pad=1, num_pipelines=2)
    stock_model = small()
    stock_model.profile = stock_profile
    entry = _silu_mul_entry(stock_model.record(**stock_model.shapes()[0]))
    candidate_profile = Profile()
    candidate_profile.add(MHA, seq_pad=1, num_pipelines=2)
    candidate_profile.add_fusion(entry.kind, entry.steps, entry.edges)
    candidate_model = small()
    candidate_model.profile = candidate_profile

    for shape in stock_model.shapes():
        stock_model.compile(**shape)
        candidate_model.compile(**shape)

    stock_live = validate.verify_live("stock", stock_model)
    candidate_live = validate.verify_live("candidate", candidate_model)
    assert stock_live["decode"]["n_fusions"] == 0
    assert stock_live["decode"]["composition_identity"] is None
    assert candidate_live["decode"]["kinds"] == {"stream": 2}
    assert candidate_live["decode"]["n_fusion_devices"] == 2
    assert validate.changed_versions(stock_live, candidate_live) == ["decode"]
    assert validate.changed_versions(stock_live, stock_live) == []


def _live(image, n_fusions=0, packed_groups=()):
    return {
        "images": [image],
        "n_fusions": n_fusions,
        "kinds": {"stream": n_fusions} if n_fusions else {},
        "packed_groups": list(packed_groups),
    }


def test_changed_versions_rejects_a_live_candidate_sharing_stocks_image():
    stock_live = {"decode": _live("a")}
    candidate_live = {"decode": _live("a", n_fusions=1)}
    with pytest.raises(AssertionError, match="share one compiled image"):
        validate.changed_versions(stock_live, candidate_live)


def test_changed_versions_counts_a_candidate_changing_only_tunables():
    stock_live = {"decode": _live("a"), "prompt": _live("p")}
    candidate_live = {"decode": _live("b"), "prompt": _live("p")}
    assert validate.changed_versions(stock_live, candidate_live) == ["decode"]


def test_changed_versions_ignores_an_unchanged_candidate():
    stock_live = {"decode": _live("a")}
    candidate_live = {"decode": _live("a")}
    assert validate.changed_versions(stock_live, candidate_live) == []


def test_changed_versions_ignores_a_version_packed_as_stock_packs_it():
    """Stock's own profile packs a version and the candidate leaves it as it was: the shared image is that version unchanged, not a candidate ignored."""
    stock_live = {"decode": _live("a", packed_groups=[15])}
    candidate_live = {"decode": _live("a", packed_groups=[15])}
    assert validate.changed_versions(stock_live, candidate_live) == []


def test_a_bisection_finds_a_lone_first_entry_and_reports_its_own_mismatch():
    """The first entry alone mismatches, at a step of its own: the bisection keeps one entry, not two."""
    tags = list("abcdefgh")
    tried = []

    def first(prefix: list) -> list[int]:
        tried.append(len(prefix))
        return [len(prefix)] if "a" in prefix else []

    assert validate.smallest_failing_prefix(tags, [9], first) == (["a"], [1])
    assert 1 in tried


def test_a_bisection_reports_the_mismatch_of_the_prefix_it_keeps():
    """The fourth entry mismatches: the last prefix tried matches, so its (empty) mismatch is not the one reported."""

    def fourth(prefix: list) -> list[int]:
        return [len(prefix)] if "d" in prefix else []

    best, mismatch = validate.smallest_failing_prefix(list("abcdefgh"), [9], fourth)
    assert best == list("abcd") and mismatch == [4]


# A stock battery's accuracy against its golden, as ``validate`` reports it.
STOCK = {"Mean": 0.01, "P90": 0.02, "Max": 0.05, "top1_mismatches": 1}


@pytest.mark.parametrize(
    "candidate, verdict",
    [
        (STOCK, True),
        ({**STOCK, "Mean": 0.009, "Max": 0.04, "top1_mismatches": 0}, True),
        ({**STOCK, "Max": 0.0500001}, False),
        ({**STOCK, "top1_mismatches": 2}, False),
    ],
    ids=["equal", "better", "worse_max", "more_mismatches"],
)
def test_a_candidate_is_no_worse_where_no_statistic_exceeds_the_stock_s(
    candidate, verdict
):
    """Each KL statistic and the top-1 mismatches at most the stock's on the one battery, with no slack."""
    report = {"accuracy": candidate, "stock_accuracy": STOCK}
    assert validate.no_worse(report) is verdict


def test_accuracy_not_judged_is_never_no_worse():
    """A shallow model's battery judges no accuracy (its golden is the full model's): nothing is no worse."""
    assert not validate.no_worse({"accuracy": STOCK})
    assert not validate.no_worse({})


def test_another_model_is_no_worse_where_each_changed_version_is():
    """An encoder's battery judges version by version: each bit-identical or no worse against its reference (``compare_versions``, ``exact`` False)."""
    same = {"bit_identical": True, "no_worse": True}
    held = {"bit_identical": False, "no_worse": True}
    worse = {"bit_identical": False, "no_worse": False}
    assert validate.no_worse({"versions": {"one": same, "two": held}})
    assert not validate.no_worse({"versions": {"one": same, "two": worse}})
