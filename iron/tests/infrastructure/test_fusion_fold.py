# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""A fold (``iron.common.graph.fold``).

A consumer's kernel runs in its producer's own cores, before the tile leaves L1, taking no cores or DMA of its own. No device below "On the device".
"""

import dataclasses
import functools
import re
import statistics

import numpy as np
import pytest
from aie.utils.verify import compare
from ml_dtypes import bfloat16

import iron
from iron.applications.llama import Llama
from iron import Precision, Scratchpad
from iron.common.declare.composition import Entry, Member, Region
from iron.common.declare.profile import Profile
from iron.common.design import BuiltArray, OperatorDesign
from iron.common.graph.compiled import image_recording
from iron.common.graph.fold import (
    apply_folds,
    composed_folds,
    fold_candidates,
    fold_chains,
)
from iron.common.graph.record import Recording
from iron.common.image.link import FullELF
from iron.common.image.sequence import Image
from iron.common.image.step import BufferRef, Edge, Fusion, FusionKind
from iron.common.testing import vectors
from iron.operators.axpy import AXPY
from iron.operators.elementwise_add import ElementwiseAdd
from iron.operators.elementwise_mul import ElementwiseMul
from iron.operators.gelu import GELU
import iron.operators.flm.gemm.op as flm_gemm
from iron.operators.flm.gemm.design import Epilogue
from iron.operators.gemm import GEMM
from iron.operators.gemv import GEMV
from iron.operators.rms_norm import RMSNorm
from iron.operators.silu import SiLU
from iron.tests.support import fusable, hang, llama_model, sequences
from iron.tests.support.llama_model import llama_1b, small
from iron.tests.support.toys_edges import member
from iron.tune.autotune import Timed
from iron.tune.measure import Timing, time_interleaved
from iron.tune.search import fit

pytestmark = pytest.mark.usefixtures("npu2")


# ---------------------------------------------------------------------------
# Device-free: fold_candidates() and apply_folds().
# ---------------------------------------------------------------------------


def test_silu_folds_elementwise_mul_candidate():
    silu, mul = fusable.silu_mul(2048, 256)
    rec = fusable.silu_mul_recording("silu_mul", silu, mul)
    (fusion,) = fold_candidates(rec)
    assert fusion == Fusion(FusionKind.FOLD, (0, 1), (Edge(0, "y", 1, "a"),))
    folded = apply_folds(rec, (fusion,))
    (step,) = folded.steps
    assert type(step.op).__name__ == "SiLU"
    assert [h.name for h in step.inputs] == ["x", "up"]
    assert [h.name for h in step.outputs] == ["out"]
    (link,) = step.op.finish
    assert (link.consumer, link.at, link.binary) == (ElementwiseMul, 0, True)


def test_gemv_folds_elementwise_add_candidate():
    gemv, add = fusable.gemv_add(2048, 2048, 4, 256)
    rec = fusable.gemv_add_recording("gemv_add", gemv, add)
    (fusion,) = fold_candidates(rec)
    assert fusion == Fusion(FusionKind.FOLD, (0, 1), (Edge(0, "C", 1, "b"),))
    folded = apply_folds(rec, (fusion,))
    (step,) = folded.steps
    assert type(step.op).__name__ == "GEMV"
    assert [h.name for h in step.inputs] == ["A", "B", "r"]
    (link,) = step.op.finish
    assert (link.consumer, link.at, link.binary) == (ElementwiseAdd, 1, True)


@pytest.mark.parametrize(
    "tile_size_input, tile_size_output, folds", [(4, 256, 1), (2, 2, 0)]
)
def test_a_consumer_folds_only_where_its_kernel_runs_the_gemv_s_tile(
    tile_size_input, tile_size_output, folds
):
    """AXPY's kernel takes tiles of a multiple of 64 elements, so a GEMV writing 2 at a time cannot run it."""
    gemv = GEMV(
        M=2048,
        K=2048,
        tile_size_input=tile_size_input,
        tile_size_output=tile_size_output,
    )
    axpy = AXPY(size=2048, tile_size=256)
    steps = sequences.steps((gemv, "A", "B", "mid"), (axpy, "mid", "r", "out"))
    rec = Recording.of_steps("gemv_axpy", steps, ["A", "B", "r"], ["out"])
    assert len(fold_candidates(rec)) == folds


@pytest.mark.parametrize(
    "producer",
    [
        GEMV(M=2048, K=2048, tile_size_input=4, tile_size_output=256),
        SiLU(size=2048, tile_size=256),
    ],
    ids=["GEMV", "SiLU"],
)
def test_a_row_wise_consumer_is_not_folded(producer):
    """An RMSNorm reads whole rows, not the tiles its producer's cores write (Gemma 4's GEMV -> RMSNorm)."""
    rms = RMSNorm(rows=1, tile_size=2048, num_aie_columns=1)
    inputs = ["A", "B"] if isinstance(producer, GEMV) else ["x"]
    steps = sequences.steps((producer, *inputs, "mid"), (rms, "mid", "out"))
    rec = Recording.of_steps("row_wise", steps, inputs, ["out"])
    assert not fold_candidates(rec)


def test_a_chain_of_three_steps_admits_overlapping_candidates():
    """SiLU -> ElementwiseMul -> GELU: each pair and the whole chain are separate (overlapping) candidates.

    Applying the deepest collapses all three into one step, its finish the two consumers in order.
    """
    silu = SiLU(size=2048, tile_size=256)
    mul = ElementwiseMul(size=2048, tile_size=256)
    gelu = GELU(size=2048, tile_size=256)
    steps = sequences.steps(
        (silu, "x", "mid1"), (mul, "mid1", "up", "mid2"), (gelu, "mid2", "out")
    )
    rec = Recording.of_steps("chain3", steps, ["x", "up"], ["out"])
    candidates = fold_candidates(rec)
    assert sorted(f.steps for f in candidates) == [(0, 1), (0, 1, 2), (1, 2)]
    (deepest,) = (f for f in candidates if len(f.steps) == 3)
    folded = apply_folds(rec, (deepest,))
    (step,) = folded.steps
    assert type(step.op).__name__ == "SiLU"
    assert [h.name for h in step.inputs] == ["x", "up"]
    assert [h.name for h in step.outputs] == ["out"]
    links = step.op.finish
    assert [(link.consumer, link.binary) for link in links] == [
        (ElementwiseMul, True),
        (GELU, False),
    ]
    op = step.op.resolved(step.op.dev)
    BuiltArray(OperatorDesign(op))


def test_a_second_binary_link_is_refused():
    """Only one step of a chain may take another input: SiLU folding Mul takes the one free channel, leaving none for a further Add.

    ``ElementwiseAdd`` into bare ``ElementwiseMul`` has no free channel either, both of its own already a core's two.
    """
    silu = SiLU(size=2048, tile_size=256)
    mul = ElementwiseMul(size=2048, tile_size=256)
    add = ElementwiseAdd(size=2048, tile_size=256)
    steps = sequences.steps(
        (silu, "x", "mid1"), (mul, "mid1", "up", "mid2"), (add, "mid2", "r", "out")
    )
    rec = Recording.of_steps("two_binary", steps, ["x", "up", "r"], ["out"])
    candidates = fold_candidates(rec)
    assert sorted(f.steps for f in candidates) == [(0, 1)]


class _HostBetween(iron.Graph):
    """SiLU then ``*`` and ``+``, a host step writing ``staged`` before step ``at``."""

    def __init__(self, at: int):
        self.at = at
        self.staged = iron.state((2048,))

    def body(self, x):
        y = SiLU.step(x, tile_size=256)
        if self.at == 1:
            iron.on_host(self.stage, x, writes=(self.staged,))
        y = ElementwiseMul.step(y, self.staged, tile_size=256)
        if self.at == 2:
            iron.on_host(self.stage, x, writes=(self.staged,))
        return ElementwiseAdd.step(y, self.staged, tile_size=256)

    def stage(self, x, staged):
        staged[:] = x


def test_a_fold_never_spans_a_host_step():
    rec = _HostBetween(at=1).record(x=(2048,))
    assert all(f.steps != (0, 1) for f in fold_candidates(rec))
    with pytest.raises(ValueError, match="folds across a host step"):
        apply_folds(rec, (Fusion(FusionKind.FOLD, (0, 1), (Edge(0, "y", 1, "a"),)),))


def test_a_host_step_after_a_fold_keeps_its_place():
    rec = _HostBetween(at=2).record(x=(2048,))
    fold = next(f for f in fold_candidates(rec) if f.steps == (0, 1))
    folded = apply_folds(rec, (fold,))
    (host,) = folded.host
    assert len(folded.steps) == 2 and host.at == 1


class _SharedAdd(iron.Graph):
    """One bounded ``ElementwiseAdd`` instance called at steps 1 and 3."""

    def __init__(self):
        self.add = ElementwiseAdd(size=2048, tile_size=256)

    def body(self, x, r, *, n: Scratchpad[np.int32]):
        y = self.add(SiLU.step(x[:n], tile_size=256), r[:n])
        return self.add(SiLU.step(y, tile_size=256), r[:n])


def test_a_fold_keeps_the_bindings_of_an_instance_another_step_still_runs():
    rec = _SharedAdd().record(x=(2048,), r=(2048,))
    fold = next(f for f in fold_candidates(rec) if f.steps == (0, 1))
    folded = apply_folds(rec, (fold,))
    assert {id(s.op) for s in folded.steps} == {id(b.op) for b in folded.bindings}


def test_a_graph_output_is_not_folded_away():
    """``mid``, both an intermediate and a graph output, keeps its own step.

    Folding it would drop the step the host reads it from.
    """
    silu, mul = fusable.silu_mul(2048, 256)
    steps = sequences.steps((silu, "x", "mid"), (mul, "mid", "up", "out"))
    rec = Recording.of_steps("kept_output", steps, ["x", "up"], ["mid", "out"])
    assert fold_candidates(rec) == ()


def test_a_tile_read_again_is_not_folded_away():
    """``mid`` read by a third step too: folding it would lose that read."""
    silu, mul = fusable.silu_mul(2048, 256)
    mul2 = ElementwiseMul(size=2048, tile_size=256)
    steps = sequences.steps(
        (silu, "x", "mid"), (mul, "mid", "up", "out"), (mul2, "mid", "up2", "out2")
    )
    rec = Recording.of_steps("read_twice", steps, ["x", "up", "up2"], ["out", "out2"])
    assert fold_candidates(rec) == ()


def test_a_binary_producer_has_no_free_channel():
    """``ElementwiseAdd``'s own two inputs already hold both of a core's input channels, leaving none for a further binary finish's other input."""
    add = ElementwiseAdd(size=2048, tile_size=256)
    mul = ElementwiseMul(size=2048, tile_size=256)
    steps = sequences.steps((add, "a", "b", "mid"), (mul, "mid", "up", "out"))
    rec = Recording.of_steps("no_channel", steps, ["a", "b", "up"], ["out"])
    assert fold_candidates(rec) == ()
    # A unary finish needs no extra channel, and is admitted.
    silu = SiLU(size=2048, tile_size=256)
    steps = sequences.steps((add, "a", "b", "mid"), (silu, "mid", "out"))
    rec = Recording.of_steps("unary_ok", steps, ["a", "b"], ["out"])
    (fusion,) = fold_candidates(rec)
    assert fusion.steps == (0, 1)


def test_binary_elementwise_rides_a_when_channel_full():
    """A core's two channels are both ``add``'s own, but one tile is this whole call, so ``a``'s channel can carry ``mul``'s other input too."""
    add = ElementwiseAdd(size=256, num_aie_columns=1, num_channels=1, tile_size=256)
    mul = ElementwiseMul(size=256, num_aie_columns=1, num_channels=1, tile_size=256)
    steps = sequences.steps((add, "a", "b", "mid"), (mul, "mid", "up", "out"))
    rec = Recording.of_steps("rides", steps, ["a", "b", "up"], ["out"])
    (fusion,) = fold_candidates(rec)
    folded = apply_folds(rec, (fusion,))
    (step,) = folded.steps
    assert step.op.rides is True
    assert [h.name for h in step.inputs] == ["a", "b", "up"]
    op = step.op.resolved(step.op.dev)
    BuiltArray(OperatorDesign(op))


def test_feed_b_leaves_no_channel_for_a_finish():
    """With neither its columns resolved nor riding built for it (batched), feed_b's two channels leave no room for a finish's other input."""
    gemv = GEMV(M=2048, K=2048, tile_size_input=4, tile_size_output=256, feed_b=True)
    add = ElementwiseAdd(size=2048, tile_size=256)
    rec = fusable.gemv_add_recording("feed_b", gemv, add)
    assert fold_candidates(rec) == ()

    batched = GEMV(
        M=2048,
        K=2048,
        tile_size_input=4,
        tile_size_output=256,
        num_aie_columns=8,
        num_channels=1,
        feed_b=True,
        num_batches=2,
    )
    add2 = ElementwiseAdd(size=2 * 2048, tile_size=256)
    rec2 = fusable.gemv_add_recording("feed_b_batched", batched, add2)
    assert fold_candidates(rec2) == ()


def test_a_fold_the_fused_operator_s_validation_refuses_is_no_candidate():
    """A GEMV fed B into SiLU, whose fused operator GEMV's validation refuses (feed_b holds both channels, A cannot carry it): no fold, and nothing raises."""
    gemv = GEMV(M=2048, K=2048, num_aie_columns=4, feed_b=True)
    silu = SiLU(size=2048, num_aie_columns=8, tile_size=256)
    steps = sequences.steps((gemv, "A", "B", "mid"), (silu, "mid", "out"))
    rec = Recording.of_steps("feed_b_unary", steps, ["A", "B"], ["out"])
    assert fold_candidates(rec) == ()


def test_gemv_rides_a_when_feed_b_leaves_no_channel():
    """feed_b's two channels leave none free, but A's own tile (one column's whole share, one call's only tile) can carry the residual's row re-read instead."""
    gemv = GEMV(
        M=2048,
        K=2048,
        tile_size_input=4,
        tile_size_output=256,
        num_aie_columns=8,
        num_channels=1,
        feed_b=True,
    )
    add = ElementwiseAdd(size=2048, tile_size=256)
    rec = fusable.gemv_add_recording("feed_b_rides", gemv, add)
    (fusion,) = fold_candidates(rec)
    folded = apply_folds(rec, (fusion,))
    (step,) = folded.steps
    assert step.op.rides is True
    assert [h.name for h in step.inputs] == ["A", "B", "r"]
    op = step.op.resolved(step.op.dev)
    BuiltArray(OperatorDesign(op))


def _fold_profile() -> Profile:
    """Return a profile whose one region runs SiLU and the multiply it feeds on one worker: IRON's fold of them."""
    profile = Profile()
    profile.add_entry(
        Entry(
            Region(
                parts=(Member(SiLU, {}), Member(ElementwiseMul, {})),
                edges=(Edge(0, "y", 1, "a"),),
                workers=((0, 1),),
            )
        )
    )
    return profile


def test_composed_folds_matches_the_profile_and_is_applied_once():
    """``composed_folds`` names the fold a profile's region of one worker composes, a step in at most one."""
    silu, mul = fusable.silu_mul(2048, 256)
    rec = fusable.silu_mul_recording("profile_pick", silu, mul)
    picked = composed_folds(rec, _fold_profile())
    assert len(picked) == 1
    folded = apply_folds(rec, picked)
    assert len(folded.steps) == 1

    empty = Profile()
    assert composed_folds(rec, empty) == ()


def test_the_folded_design_builds():
    """The finish chain's MLIR is real: it builds on the current device."""
    silu, mul = fusable.silu_mul(2048, 256)
    rec = fusable.silu_mul_recording("builds", silu, mul)
    folded = apply_folds(rec, fold_candidates(rec))
    op = folded.steps[0].op.resolved(folded.steps[0].op.dev)
    BuiltArray(OperatorDesign(op))

    gemv, add = fusable.gemv_add(2048, 2048, 4, 256)
    rec2 = fusable.gemv_add_recording("builds2", gemv, add)
    folded2 = apply_folds(rec2, fold_candidates(rec2))
    op2 = folded2.steps[0].op.resolved(folded2.steps[0].op.dev)
    BuiltArray(OperatorDesign(op2))


def test_a_folded_operator_s_name_is_a_symbol():
    """A finish step is spelled into the operator's name, which per-call values and xclbin dispatch parameters are named from."""
    silu, mul = fusable.silu_mul(2048, 256)
    op = silu.fold(mul, 0)
    assert op is not None and re.fullmatch(r"\w+", op.name), op.name
    OperatorDesign(op, full_elf=False)


def test_fold_candidates_on_small_llama():
    """Decode's residual adds after o_proj and down_proj, and SwiGLU's gate activation, fold.

    The prompt chunk's residual adds stay apart (``ProjectionGEMM`` takes no
    binary finish); its SwiGLU gate folds too. Its gate projection's SiLU,
    recorded after the up projection, is a chain apart (``fold_chains``).
    """
    model = small()
    decode_shapes, prompt_shapes = model.shapes()
    decode, prompt = model.record(**decode_shapes), model.record(**prompt_shapes)
    folds = fold_candidates(decode)
    kinds = sorted(fusable.kinds(decode, f) for f in folds)
    assert kinds == sorted(
        [("GEMV", "ElementwiseAdd")] * 4 + [("SiLU", "ElementwiseMul")] * 2
    )
    prompt_folds = fold_candidates(prompt)
    assert (
        sorted(fusable.kinds(prompt, f) for f in prompt_folds)
        == [("SiLU", "ElementwiseMul")] * 2
    )


def test_fold_candidates_on_llama_1b_header():
    model = llama_1b(num_hidden_layers=1)
    decode_shapes, prompt_shapes = model.shapes()
    decode, prompt = model.record(**decode_shapes), model.record(**prompt_shapes)
    folds = fold_candidates(decode)
    kinds = sorted(fusable.kinds(decode, f) for f in folds)
    assert kinds == sorted(
        [("GEMV", "ElementwiseAdd")] * 2 + [("SiLU", "ElementwiseMul")]
    )
    prompt_folds = fold_candidates(prompt)
    assert sorted(fusable.kinds(prompt, f) for f in prompt_folds) == [
        ("SiLU", "ElementwiseMul")
    ]


@pytest.mark.parametrize(
    "model",
    [small, functools.partial(llama_1b, num_hidden_layers=1)],
    ids=["small", "llama_1b"],
)
def test_decode_s_gate_projection_folds_its_silu_and_mul_with_the_up_projection_between(
    model,
):
    """Decode records gate GEMV, up GEMV, SiLU, Mul: the gate's SiLU and Mul fold into it, the up projection between them gathered before.

    Each layer's gate GEMV takes its SiLU, then the Mul; the up GEMV takes the
    Mul alone. None of these is consecutive in recorded order, so no
    ``fold_candidates`` names them: a profile naming one gathers its steps.
    """
    built = model()
    decode = built.record(**built.shapes()[0])
    chains = {
        tuple(type(decode.steps[s].op).__name__ for s in steps): steps
        for steps, _ in fold_chains(decode)
        if steps != tuple(range(steps[0], steps[-1] + 1))
    }
    assert set(chains) == {
        ("GEMV", "SiLU"),
        ("GEMV", "SiLU", "ElementwiseMul"),
        ("GEMV", "ElementwiseMul"),
    }, chains
    gate = chains[("GEMV", "SiLU", "ElementwiseMul")]
    assert gate[0] + 2 == gate[1] and gate[1] + 1 == gate[2], gate
    assert all(
        steps == tuple(range(steps[0], steps[-1] + 1))
        for steps in (f.steps for f in fold_candidates(decode))
    )


def test_a_profile_naming_the_gate_fold_gathers_and_folds_it_and_fit_admits_it():
    """SMALL's decode under one entry naming its gate GEMV, SiLU and Mul on one worker: each layer's three steps fold into one, and fit admits it."""
    model = small()
    decode = model.record(**model.shapes()[0])
    (steps, edges), *_ = [
        (steps, edges)
        for steps, edges in fold_chains(decode)
        if [type(decode.steps[s].op).__name__ for s in steps]
        == ["GEMV", "SiLU", "ElementwiseMul"]
    ]
    place = {s: k for k, s in enumerate(steps)}
    profile = Profile()
    profile.add_entry(
        Entry(
            Region(
                tuple(member(decode.steps[s].op) for s in steps),
                tuple(
                    Edge(place[e.producer], e.output, place[e.consumer], e.input)
                    for e in edges
                ),
                workers=(tuple(range(len(steps))),),
            )
        )
    )
    folded = image_recording(decode, profile)
    layers = model.config.num_hidden_layers
    assert len(folded.steps) == len(decode.steps) - 2 * layers
    assert sum(type(s.op).__name__ == "SiLU" for s in folded.steps) == 0
    verdict = fit(profile, [Timed(decode)], decode.steps[0].op.dev)
    assert verdict.ok, verdict.why


def test_a_projection_gemm_folds_no_silu_its_epilogue_rounds_otherwise():
    """ProjectionGEMM folds no SiLU over C: its ``Epilogue.SILU`` is not bit-identical to the SiLU step (``test_a_projection_gemm_s_silu_epilogue_differs_from_the_two_apart``), so the prompt chunk proposes no such fold."""
    gemm = flm_gemm.ProjectionGEMM(
        M=256,
        K=512,
        N=2048,
        b_col_maj=True,
        precision=Precision.MEDIUM,
        epilogue_modes=(Epilogue.NONE,),
    )
    assert gemm.fold(SiLU(size=256 * 2048, tile_size=2048), 0) is None
    model = small()
    prompt = model.record(**model.shapes()[1])
    assert not any(
        isinstance(prompt.steps[steps[0]].op, flm_gemm.ProjectionGEMM)
        for steps, _ in fold_chains(prompt)
    )


def test_a_gemm_folds_a_unary_step_over_c_and_keys_as_before_without_one():
    """A SiLU over GEMM's C folds into its cores (a finish chain, its scratch counted in what a core holds); a Mul does not; a GEMM folding nothing keys and names as it did."""
    gemm = GEMM(M=2048, K=2048, N=8192, b_col_maj=True, precision=Precision.HIGHEST)
    folded = gemm.fold(SiLU(size=2048 * 8192, tile_size=4096), 0)
    assert folded is not None and len(folded.finish) == 1
    assert gemm.fold(ElementwiseMul(size=2048 * 8192, tile_size=4096), 0) is None
    dev = gemm.dev
    plain, finished = gemm.resolved(dev), folded.resolved(dev)
    assert finished.held(dev, finished.tile_m) <= dev.core_memory_bytes
    assert "finish" not in dict(plain.design_key()[1])
    assert "finish" not in plain.name and "finish" in finished.name
    BuiltArray(OperatorDesign(finished))


def test_the_prompt_s_gate_gemm_takes_its_silu_at_highest_and_fit_admits_it():
    """1B's prompt chunk at HIGHEST, its projections plain GEMMs: the gate GEMM and its SiLU, apart in recorded order, fold under a profile naming them, and fit admits it."""
    config = dataclasses.replace(
        llama_model.REAL_1B, num_hidden_layers=1, precision=Precision.HIGHEST
    )
    model = Llama(config, llama_model.checkpoint(config).tree("unread"))
    prompt = model.record(**model.shapes()[1])
    (steps, edges), *_ = [
        (steps, edges)
        for steps, edges in fold_chains(prompt)
        if [type(prompt.steps[s].op).__name__ for s in steps] == ["GEMM", "SiLU"]
    ]
    assert steps[1] > steps[0] + 1, steps
    profile = Profile()
    profile.add_entry(
        Entry(
            Region(
                tuple(member(prompt.steps[s].op) for s in steps),
                (Edge(0, edges[0].output, 1, edges[0].input),),
                workers=((0, 1),),
            )
        )
    )
    folded = image_recording(prompt, profile)
    assert len(folded.steps) == len(prompt.steps) - 1
    assert [
        type(s.op).__name__
        for s in folded.steps
        if isinstance(s.op, GEMM) and s.op.finish
    ] == ["GEMM"]
    verdict = fit(profile, [Timed(prompt)], prompt.steps[0].op.dev)
    assert verdict.ok, verdict.why


# ---------------------------------------------------------------------------
# On the device: numpy, bit-equality to unfused, and timing vs unfused and
# vs the same pair stream-fused.
# ---------------------------------------------------------------------------


def _time(fused_run, unfused_run, stream_run):
    fused_stats, unfused_stats, stream_stats = time_interleaved(
        [fused_run, unfused_run, stream_run], Timing(rounds=10), log=lambda _: None
    )
    return {
        "folded": (
            min(fused_stats.samples_us),
            statistics.median(fused_stats.samples_us),
        ),
        "unfused": (
            min(unfused_stats.samples_us),
            statistics.median(unfused_stats.samples_us),
        ),
        "stream": (
            min(stream_stats.samples_us),
            statistics.median(stream_stats.samples_us),
        ),
    }


@pytest.mark.supported_devices("npu2")
@pytest.mark.parametrize(
    "size,tile", [(8192, 1024), (2097152, 4096)], ids=["decode", "prompt"]
)
def test_silu_folds_elementwise_mul_on_device(size, tile, record_property):
    """``silu(gate) * up`` folded into SiLU's cores holds to the composed references and is bit-equal to the pair run unfused.

    Timed against both the unfused pair and the same pair stream-fused.
    """
    silu, mul = fusable.silu_mul(size, tile)
    folded_op = silu.fold(mul, 0)
    assert folded_op is not None

    folded_rec = Recording.of_step(folded_op)
    unfused_rec = fusable.silu_mul_recording(
        "silu_mul_unfused", *fusable.silu_mul(size, tile)
    )
    stream_rec = fusable.silu_mul_recording(
        "silu_mul_stream", *fusable.silu_mul(size, tile)
    )

    folded_img = Image(folded_rec, FullELF())
    folded_img.compile()
    folded_run = folded_img.get_callable()

    unfused_img = Image(unfused_rec, FullELF())
    unfused_img.compile()
    unfused_run = unfused_img.get_callable()

    stream_img = Image(stream_rec, FullELF(), fusions=(fusable.stream(0, "y", "a"),))
    stream_img.compile()
    stream_run = stream_img.get_callable()

    gate = vectors(silu).inputs["x"]
    up = vectors(mul, seed=7).inputs["b"]
    y_ref = np.asarray(folded_op.reference(gate, up))

    def dispatch(run, names):
        run.get_buffer(BufferRef(names[0])).numpy_view()[: gate.size] = gate.reshape(-1)
        run.get_buffer(BufferRef(names[1])).numpy_view()[: up.size] = up.reshape(-1)
        run()
        return run.get_buffer(BufferRef(names[2])).numpy()[:size].copy()

    out = dispatch(folded_run, ("x", "finish0", "y"))
    baseline = dispatch(unfused_run, ("x", "up", "out"))

    # SiLU's own contract through the multiply, plus both the device's and
    # the reference's roundings: WeightedRowwise.tolerance composes the
    # same way for a weight multiply.
    tol = folded_op.tolerance()
    verdict = compare(
        out, y_ref, tol, bound=tol.bound(gate, up) if tol.kind == "bound" else None
    )
    assert verdict, verdict.detail
    assert np.array_equal(
        out.view(np.uint16), baseline.view(np.uint16)
    ), "the folded and unfused devices differ"

    times = _time(folded_run, unfused_run, stream_run)
    for name, (lo, med) in times.items():
        record_property(f"{name} min us", lo)
        record_property(f"{name} median us", med)


@pytest.mark.supported_devices("npu2")
@pytest.mark.parametrize(
    "M,K,N,silu_tile",
    [(256, 512, 2048, 2048), (2048, 2048, 8192, 4096)],
    ids=["small_prompt", "llama_1b_prompt"],
)
def test_a_gemm_s_folded_silu_is_bit_identical_to_the_two_apart(M, K, N, silu_tile):
    """A HIGHEST GEMM with the SiLU over its C folded into its cores, against the GEMM and SiLU apart on npu2: bit-identical, both within the folded GEMM's tolerance of numpy.

    The fold runs the SiLU step's own kernel on each bf16 C tile, its LUT
    sigmoid the step's; its scratch narrows tile_m (32 against 64 at both
    shapes), which at HIGHEST rounds C once all the same.
    """
    shape = dict(M=M, K=K, N=N, b_col_maj=True, precision=Precision.HIGHEST)
    folded_op = GEMM(**shape).fold(SiLU(size=M * N, tile_size=silu_tile), 0)
    assert folded_op is not None
    apart = Recording.of_steps(
        "gemm_silu_apart",
        sequences.steps(
            (GEMM(**shape), "A", "B", "mid"),
            (SiLU(size=M * N, tile_size=silu_tile), "mid", "out"),
        ),
        ["A", "B"],
        ["out"],
    )
    resolved = folded_op.resolved(folded_op.dev)
    A = vectors(resolved).inputs["A"]
    B = vectors(resolved).inputs["B"]
    outputs = []
    for recording, out in ((Recording.of_step(folded_op), "C"), (apart, "out")):
        image = Image(recording, FullELF())
        image.compile()
        run = image.get_callable()
        run.get_buffer(BufferRef("A")).numpy_view()[:] = A.reshape(-1)
        run.get_buffer(BufferRef("B")).numpy_view()[:] = B.reshape(-1)
        run()
        outputs.append(run.get_buffer(BufferRef(out)).numpy()[: M * N].copy())
    folded, baseline = outputs
    reference = np.asarray(resolved.reference(A, B)).reshape(-1)
    tol = resolved.tolerance()
    for out in outputs:
        verdict = compare(out, reference, tol, bound=tol.bound(A, B).reshape(-1))
        assert verdict, verdict.detail
    assert np.array_equal(
        folded.view(np.uint16), baseline.view(np.uint16)
    ), "the folded GEMM and the pair apart differ"


@pytest.mark.supported_devices("npu2")
def test_a_projection_gemm_s_silu_epilogue_differs_from_the_two_apart():
    """1B prompt's gate ProjectionGEMM with its SiLU as ``Epilogue.SILU``, against the GEMM and SiLU apart on npu2: 221 of 16,777,216 elements differ, each by 1 ULP, both within SiLU's tolerance of numpy.

    The epilogue's sigmoid is aie2p's native one, the SiLU step's a LUT; so
    ProjectionGEMM folds no SiLU (``ProjectionGEMM.epilogue``).
    """
    M, K, N = 2048, 2048, 8192
    shape = dict(
        M=M,
        K=K,
        N=N,
        b_col_maj=True,
        precision=Precision.MEDIUM,
        epilogue_modes=(Epilogue.NONE,),
    )
    gemm = flm_gemm.ProjectionGEMM(**shape)
    silu = SiLU(size=M * N, tile_size=4096)
    epilogued = flm_gemm.ProjectionGEMM(
        **(
            shape
            | dict(
                epilogue=Epilogue.SILU, epilogue_modes=(Epilogue.NONE, Epilogue.SILU)
            )
        )
    )
    apart = Recording.of_steps(
        "gemm_silu_apart",
        sequences.steps(
            (flm_gemm.ProjectionGEMM(**shape), "A", "B", "mid"),
            (SiLU(size=M * N, tile_size=4096), "mid", "out"),
        ),
        ["A", "B"],
        ["out"],
    )
    A = vectors(gemm).inputs["A"]
    B = vectors(gemm).inputs["B"]
    outputs = []
    for recording, out in ((Recording.of_step(epilogued), "C"), (apart, "out")):
        image = Image(recording, FullELF())
        image.compile()
        run = image.get_callable()
        run.get_buffer(BufferRef("A")).numpy_view()[:] = A.reshape(-1)
        run.get_buffer(BufferRef("B")).numpy_view()[:] = B.reshape(-1)
        run()
        outputs.append(run.get_buffer(BufferRef(out)).numpy()[: M * N].copy())
    reference = np.asarray(silu.reference(np.asarray(gemm.reference(A, B)))).reshape(-1)
    for out in outputs:
        verdict = compare(out, reference, silu.tolerance())
        assert verdict, verdict.detail
    bits = [o.view(np.uint16).astype(np.int64) for o in outputs]
    # bf16 bit patterns in numeric order, so a difference counts ULPs.
    ordered = [np.where(b < 0x8000, b + 0x8000, 0xFFFF - b) for b in bits]
    ulps = np.abs(ordered[0] - ordered[1])
    assert int((ulps > 0).sum()) == 221 and int(ulps.max()) == 1, (
        int((ulps > 0).sum()),
        int(ulps.max()),
    )


@pytest.mark.supported_devices("npu2")
@pytest.mark.parametrize(
    "M,K", [(2048, 2048), (2048, 8192)], ids=["o_proj", "down_proj"]
)
def test_gemv_folds_elementwise_add_on_device(M, K, record_property):
    """Llama decode's GEMV -> ElementwiseAdd residual add, folded into GEMV's own cores.

    Holds to the references composed and is bit-equal to the pair unfused; timed against both the unfused and stream-fused pair.
    """
    tile_size_input, tile_size_output = (4, 256) if K == 2048 else (1, 256)
    gemv, add = fusable.gemv_add(M, K, tile_size_input, tile_size_output)
    folded_op = gemv.fold(add, 1)
    assert folded_op is not None

    folded_rec = Recording.of_step(folded_op)
    unfused_rec = fusable.gemv_add_recording(
        "gemv_add_unfused", *fusable.gemv_add(M, K, tile_size_input, tile_size_output)
    )
    stream_rec = fusable.gemv_add_recording(
        "gemv_add_stream", *fusable.gemv_add(M, K, tile_size_input, tile_size_output)
    )

    folded_img = Image(folded_rec, FullELF())
    folded_img.compile()
    folded_run = folded_img.get_callable()

    unfused_img = Image(unfused_rec, FullELF())
    unfused_img.compile()
    unfused_run = unfused_img.get_callable()

    stream_img = Image(stream_rec, FullELF(), fusions=(fusable.stream(0, "C", "b"),))
    stream_img.compile()
    stream_run = stream_img.get_callable()

    A = vectors(gemv).inputs["A"]
    B = vectors(gemv).inputs["B"]
    r = vectors(add, seed=7).inputs["a"]
    y_ref = np.asarray(folded_op.reference(A, B, r))

    def dispatch(run, names):
        run.get_buffer(BufferRef(names[0])).numpy_view()[:] = A.reshape(-1)
        run.get_buffer(BufferRef(names[1])).numpy_view()[:] = B.reshape(-1)
        run.get_buffer(BufferRef(names[2])).numpy_view()[:] = r.reshape(-1)
        run()
        return run.get_buffer(BufferRef(names[3])).numpy()[:M].copy()

    out = dispatch(folded_run, ("A", "B", "finish0", "C"))
    baseline = dispatch(unfused_run, ("A", "B", "r", "out"))

    tol = folded_op.tolerance()
    verdict = compare(
        out, y_ref, tol, bound=tol.bound(A, B, r) if tol.kind == "bound" else None
    )
    assert verdict, verdict.detail
    assert np.array_equal(
        out.view(np.uint16), baseline.view(np.uint16)
    ), "the folded and unfused devices differ"

    times = _time(folded_run, unfused_run, stream_run)
    for name, (lo, med) in times.items():
        record_property(f"{name} min us", lo)
        record_property(f"{name} median us", med)


@pytest.mark.supported_devices("npu2")
def test_a_three_step_chain_matches_reference_and_unfused_on_device():
    """GEMV -> ElementwiseAdd -> SiLU, all three folded into GEMV's own cores.

    Holds to the references composed and is bit-equal to the same steps unfused.
    """
    M, K = 2048, 2048
    gemv, add = fusable.gemv_add(M, K, 4, 256)
    silu = SiLU(size=M, tile_size=256)
    chain_op = gemv.fold(add, 1).fold(silu, 0)
    assert chain_op is not None

    chain_rec = Recording.of_step(chain_op)
    plain_steps = sequences.steps(
        (gemv, "A", "B", "mid1"), (add, "r", "mid1", "mid2"), (silu, "mid2", "out")
    )
    unfused_rec = Recording.of_steps(
        "chain3_unfused", plain_steps, ["A", "B", "r"], ["out"]
    )

    chain_img = Image(chain_rec, FullELF())
    chain_img.compile()
    chain_run = chain_img.get_callable()

    unfused_img = Image(unfused_rec, FullELF())
    unfused_img.compile()
    unfused_run = unfused_img.get_callable()

    A = vectors(gemv).inputs["A"]
    B = vectors(gemv).inputs["B"]
    r = vectors(add, seed=7).inputs["a"]
    y_ref = np.asarray(chain_op.reference(A, B, r))

    def dispatch(run, names):
        run.get_buffer(BufferRef(names[0])).numpy_view()[:] = A.reshape(-1)
        run.get_buffer(BufferRef(names[1])).numpy_view()[:] = B.reshape(-1)
        run.get_buffer(BufferRef(names[2])).numpy_view()[:] = r.reshape(-1)
        run()
        return run.get_buffer(BufferRef(names[3])).numpy()[:M].copy()

    out = dispatch(chain_run, ("A", "B", "finish0", "C"))
    baseline = dispatch(unfused_run, ("A", "B", "r", "out"))

    tol = chain_op.tolerance()
    verdict = compare(
        out, y_ref, tol, bound=tol.bound(A, B, r) if tol.kind == "bound" else None
    )
    assert verdict, verdict.detail
    assert np.array_equal(
        out.view(np.uint16), baseline.view(np.uint16)
    ), "the chained and unfused devices differ"


@pytest.mark.supported_devices("npu2")
def test_a_bounded_fold_matches_across_different_per_call_counts():
    """SiLU -> ElementwiseMul, folded, bound to a graph's own per-call row count (as the prompt chunk's SwiGLU gate is).

    Compiled once, each row count is bit-equal to the same call unfused and matches the graph's own reference over the valid rows.
    """
    size, tile = 2048, 256

    class Gated(iron.Graph):
        def body(self, x, up, *, n: Scratchpad[np.int32]):
            y = SiLU.step(x[:n], tile_size=tile)
            return ElementwiseMul.step(y, up, tile_size=tile)

    folded_graph = Gated()
    folded_graph.profile = _fold_profile()
    folded = folded_graph.compile(x=(size,), up=(size,))
    assert len(folded.recording.steps) == 1
    folded.load()

    plain_graph = Gated()
    plain = plain_graph.compile(x=(size,), up=(size,))
    assert len(plain.recording.steps) == 2
    plain.load()

    rng = np.random.default_rng(3)
    x = rng.standard_normal(size).astype(np.float32).astype(bfloat16)
    up = rng.standard_normal(size).astype(np.float32).astype(bfloat16)

    for valid in (1024, 2048, 512):
        out = np.asarray(folded(x, up, n=valid))
        baseline = np.asarray(plain(x, up, n=valid))
        want = np.asarray(folded_graph.reference(x, up, n=valid))
        assert np.array_equal(
            out[:valid].view(np.uint16), baseline[:valid].view(np.uint16)
        ), f"n={valid}: the folded and unfused devices differ"
        assert np.array_equal(
            out[:valid].view(np.uint16), want[:valid].view(np.uint16)
        ), f"n={valid}: the folded device differs from the graph's own reference"


# Up to three compiles and their dispatches.
_RIDE_TIMEOUT_S = 900


def _ride_binary() -> None:
    """ElementwiseAdd folded into by ElementwiseMul riding a's channel, checked on the device."""
    size, tile = 256, 256
    add = ElementwiseAdd(size=size, num_aie_columns=1, num_channels=1, tile_size=tile)
    mul = ElementwiseMul(size=size, num_aie_columns=1, num_channels=1, tile_size=tile)
    ride_op = add.fold(mul, 0)
    assert ride_op is not None and ride_op.rides

    ride_rec = Recording.of_step(ride_op)
    unfused_steps = sequences.steps((add, "a", "b", "mid"), (mul, "mid", "up", "out"))
    unfused_rec = Recording.of_steps(
        "binary_ride_unfused", unfused_steps, ["a", "b", "up"], ["out"]
    )

    ride_img = Image(ride_rec, FullELF())
    ride_img.compile()
    ride_run = ride_img.get_callable()

    unfused_img = Image(unfused_rec, FullELF())
    unfused_img.compile()
    unfused_run = unfused_img.get_callable()

    a_vec = vectors(add).inputs["a"]
    b_vec = vectors(add).inputs["b"]
    up = vectors(mul, seed=7).inputs["b"]
    y_ref = np.asarray(ride_op.reference(a_vec, b_vec, up))

    def dispatch(run, names):
        run.get_buffer(BufferRef(names[0])).numpy_view()[:] = a_vec.reshape(-1)
        run.get_buffer(BufferRef(names[1])).numpy_view()[:] = b_vec.reshape(-1)
        run.get_buffer(BufferRef(names[2])).numpy_view()[:] = up.reshape(-1)
        run()
        return run.get_buffer(BufferRef(names[3])).numpy()[:size].copy()

    out = dispatch(ride_run, ("a", "b", "finish0", "y"))
    baseline = dispatch(unfused_run, ("a", "b", "up", "out"))

    tol = ride_op.tolerance()
    verdict = compare(
        out,
        y_ref,
        tol,
        bound=tol.bound(a_vec, b_vec, up) if tol.kind == "bound" else None,
    )
    assert verdict, verdict.detail
    assert np.array_equal(
        out.view(np.uint16), baseline.view(np.uint16)
    ), "the ridden and unfused devices differ"


@pytest.mark.supported_devices("npu2")
def test_binary_elementwise_rides_matches_reference_and_unfused_on_device():
    """ElementwiseAdd(a, b) -> ElementwiseMul, folded by riding a's channel (one tile, the whole call, no stream of its own for Mul's other input).

    Holds to the references composed and is bit-equal to the pair run unfused.
    """
    hang.bounded(_RIDE_TIMEOUT_S, _ride_binary)


def _ride_gemv() -> dict:
    """GEMV folded into by its residual add riding A's channel, checked on the device; its times."""
    M, K = 2048, 2048
    tile_size_input, cols = 4, 4
    tile_size_output = M // cols
    gemv = GEMV(
        M=M,
        K=K,
        tile_size_input=tile_size_input,
        tile_size_output=tile_size_output,
        num_aie_columns=cols,
        num_channels=1,
        feed_b=True,
    )
    add = ElementwiseAdd(size=M, tile_size=tile_size_output)
    ride_op = gemv.fold(add, 1)
    assert ride_op is not None and ride_op.rides

    ride_rec = Recording.of_step(ride_op)
    unfused_rec = fusable.gemv_add_recording(
        "gemv_ride_unfused",
        GEMV(
            M=M,
            K=K,
            tile_size_input=tile_size_input,
            tile_size_output=tile_size_output,
            num_aie_columns=cols,
            num_channels=1,
            feed_b=True,
        ),
        ElementwiseAdd(size=M, tile_size=tile_size_output),
    )
    stream_rec = fusable.gemv_add_recording(
        "gemv_ride_stream",
        GEMV(
            M=M,
            K=K,
            tile_size_input=tile_size_input,
            tile_size_output=tile_size_output,
            num_aie_columns=cols,
            num_channels=1,
            feed_b=True,
        ),
        ElementwiseAdd(size=M, tile_size=tile_size_output),
    )

    ride_img = Image(ride_rec, FullELF())
    ride_img.compile()
    ride_run = ride_img.get_callable()

    unfused_img = Image(unfused_rec, FullELF())
    unfused_img.compile()
    unfused_run = unfused_img.get_callable()

    stream_img = Image(stream_rec, FullELF(), fusions=(fusable.stream(0, "C", "b"),))
    stream_img.compile()
    stream_run = stream_img.get_callable()

    A = vectors(gemv).inputs["A"]
    B = vectors(gemv).inputs["B"]
    r = vectors(add, seed=7).inputs["a"]
    y_ref = np.asarray(ride_op.reference(A, B, r))

    def dispatch(run, names):
        run.get_buffer(BufferRef(names[0])).numpy_view()[:] = A.reshape(-1)
        run.get_buffer(BufferRef(names[1])).numpy_view()[:] = B.reshape(-1)
        run.get_buffer(BufferRef(names[2])).numpy_view()[:] = r.reshape(-1)
        run()
        return run.get_buffer(BufferRef(names[3])).numpy()[:M].copy()

    out = dispatch(ride_run, ("A", "B", "finish0", "C"))
    baseline = dispatch(unfused_run, ("A", "B", "r", "out"))

    tol = ride_op.tolerance()
    verdict = compare(
        out, y_ref, tol, bound=tol.bound(A, B, r) if tol.kind == "bound" else None
    )
    assert verdict, verdict.detail
    assert np.array_equal(
        out.view(np.uint16), baseline.view(np.uint16)
    ), "the ridden and unfused devices differ"

    return _time(ride_run, unfused_run, stream_run)


@pytest.mark.supported_devices("npu2")
def test_gemv_rides_a_matches_reference_unfused_and_stream_on_device(record_property):
    """GEMV(2048, 2048) -> ElementwiseAdd residual, folded by riding A's channel (``feed_b=True`` leaves no channel of its own for it).

    Holds to the references composed and is bit-equal to the pair unfused, timed against both; 4 columns, where all three variants build.
    """
    times = hang.bounded(_RIDE_TIMEOUT_S, _ride_gemv)
    for name, (lo, med) in times.items():
        record_property(f"{name} min us", lo)
        record_property(f"{name} median us", med)
