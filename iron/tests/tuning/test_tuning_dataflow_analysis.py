# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""The SDF analysis on textbook graphs with known exact answers, resolved for a real device."""

import re

import aie.utils as aie_utils
import pytest
from aie import ir
from aie.dialects.aie import get_target_model

from iron.common.declare.composition import (
    Edge,
    Entry,
    Hold,
    Member,
    Refinement,
    Region,
)
from iron.common.declare.profile import Profile
from iron.common.graph.compiled import apply_profile
from iron.common.graph.record import Recording
from iron.common.graph.sdf import Derivation, Designs, analyze
from iron.common.image.step import EdgeKind, FusionKind, HandOff
from iron.operators import MHA, RoPE
from iron.tests.support import sequences, toys_composition, toys_edges
from iron.tests.support import toys_dataflow as toys
from iron.tests.support.graphs import ProjectAsStored
from iron.tests.support.llama_model import small
from iron.tests.support.toys_edges import member
from iron.tune.autotune import Timed, settings
from iron.tune.search import AddEntry, candidates, check, fit

pytestmark = pytest.mark.usefixtures("device")


def test_balanced_chain_is_consistent_firing_once_a_tile(device):
    """``add -> SiLU -> mul``, a tile an object: consistent, each core firing once a tile in a call, minimum depth 1 on each edge."""
    add, silu, mul = toys.add_silu_mul()
    region = toys.add_silu_mul_region(add, silu, mul)
    recording = toys.add_silu_mul_recording("balanced", add, silu, mul)
    analysis = analyze(region, recording, device)
    tiles = add.size // add.tile_size
    assert analysis.consistent
    assert analysis.why is None
    assert analysis.repetition == {0: tiles, 1: tiles, 2: tiles}
    assert all(d == 1 for d in analysis.min_depth.values())


@pytest.mark.parametrize(("n", "tiles"), [(None, 8), (1024, 8), (512, 4), (130, 2)])
def test_a_bounded_call_fires_the_tiles_its_own_values_cover(n, tiles, device):
    """``add -> mul`` over the first ``n`` of 1024 elements, a 128-element tile an object: a call fires each core once a tile its ``n`` covers.

    A call that gives no ``n`` is a whole one, the largest the recording's
    limits admit.
    """
    recording = toys.BoundedChain().record(a=(1024,), b=(1024,), c=(1024,))
    region = toys.bounded_chain_region(recording)
    analysis = analyze(region, recording, device, None if n is None else {"n": n})
    assert analysis.consistent
    assert analysis.repetition == {0: tiles, 1: tiles}
    assert analysis.tokens[region.edges[0]] == ((1,), (1,))


def test_a_call_bounded_at_0_moves_nothing_and_its_region_fits(device):
    """``add -> mul`` over the first ``n`` of 1024 elements, streamed core to core: at ``n = 0`` no core runs and nothing moves, so the edge balances.

    A call bounded at 0 runs, so fit holds the balance there too, and the
    region fits.
    """
    recording = toys.BoundedChain().record(a=(1024,), b=(1024,), c=(1024,))
    region = toys.bounded_chain_region(recording)
    assert analyze(region, recording, device, {"n": 0}).why is None
    profile = Profile()
    profile.add_entry(Entry(root=region))
    result = fit(profile, [Timed(recording, {"n": 1024})], device)
    assert result.ok, result.why


@pytest.mark.supported_devices("npu2")
def test_a_call_bounded_at_0_runs_bit_identical_on_the_device(device):
    """The same ``add -> mul`` streamed core to core, called at ``n = 0``: its zero-length transfers run, no core fires, and it matches the steps run apart."""
    recording = toys.BoundedChain().record(a=(1024,), b=(1024,), c=(1024,))
    profile = Profile()
    profile.add_entry(Entry(root=toys.bounded_chain_region(recording)))
    result = check(
        profile, Profile(), [Timed(recording, {"n": 0})], device, Refinement.EXACT
    )
    assert result.ok, result.why


def test_a_reader_bounded_at_0_leaves_what_its_producer_writes_unread(device):
    """A norm over every row, through a memtile into a multiply over the first ``n``: at ``n = 0`` the multiply reads none of it.

    Its cores run no trip, so the norm's object waits in the memtile into
    the next call: fit refuses the region, naming the call.
    """
    _, recording, region, _ = toys_edges.combination_toy(
        device, HandOff.EQUAL, "chain", "l1", "min", "same", "smaller"
    )
    profile = Profile()
    profile.add_entry(Entry(root=region))
    result = fit(profile, [Timed(recording, {"n": 1536})], device)
    assert not result.ok
    assert result.stage == "analysis"
    assert "at n = 0," in (result.why or "")
    assert "0 read" in (result.why or "")


def test_cycle_without_a_carried_value_deadlocks_at_any_depth(device):
    """A one-actor accumulate loop with nothing carried: its first read waits on its own write, so no depth runs."""
    region, add = toys.running_sum()
    recording = toys.running_sum_recording("no-delay", add, carried=False)
    analysis = analyze(region, recording, device)
    assert region.edges[0] not in analysis.min_depth
    assert analysis.why is not None and "deadlocks" in analysis.why


def test_cycle_with_its_value_carried_holds_the_call_plus_one(device):
    """The same loop with ``acc`` carried across calls needs the carried objects plus one.

    The edge starts holding every object the last call left, and the core
    takes a slot for each new one while it still holds the old.
    """
    region, add = toys.running_sum()
    recording = toys.running_sum_recording("one-delay", add, carried=True)
    analysis = analyze(region, recording, device)
    carried = add.size // add.tile_size
    assert analysis.initial[region.edges[0]] == carried
    assert analysis.min_depth[region.edges[0]] == carried + 1
    assert analysis.why is None


def test_known_multi_rate_edge_minimum_buffer(device):
    """A real multi-rate edge with both sides above one: a 32-row GEMM tile feeding a 48-row GEMM tile.

    At ``M = 384`` both GEMMs resolve every core row of a column (four,
    on npu1 and npu2), so each
    firing really moves ``tile_m * n_aie_rows`` rows: 128 and 192.
    Repetition ``(3, 2)`` (``192 / gcd(128, 192)``, ``128 / gcd(128,
    192)``). A memtile restages the edge: it takes each 128-row object as
    it comes, so the producer's side holds one object, and its own storage
    holds the rows the consumer's 192-row objects need, rather than the two
    sharing the ``128 + 192 - gcd(128, 192)`` rows of one buffer.
    """
    producer, consumer = toys.gemm_into_gemm(
        device, M=384, width=64, producer_tile=32, consumer_tile=48
    )
    model = get_target_model(device.resolve())
    rows = sum(model.is_core_tile(0, row) for row in range(model.rows()))
    assert producer.n_aie_rows == rows
    assert consumer.n_aie_rows == rows
    region = toys.gemm_into_gemm_region(producer, consumer)
    recording = toys.gemm_into_gemm_recording("multi-rate", producer, consumer)
    analysis = analyze(region, recording, device)
    assert analysis.consistent
    assert analysis.repetition == {0: 3, 1: 2}
    assert analysis.min_depth[region.edges[0]] == 1


def test_a_step_spliced_into_its_producers_cores_holds_each_cores_call(device):
    """A SiLU spliced into a GEMM's cores reads each core's tiles after the GEMM's body runs through the call: the edge holds every tile a core writes.

    A 64 by 128 GEMM in 32 by 32 tiles on one column takes a core a row of
    tiles, two cores, each writing four tiles a call; three deadlock.
    """
    recording, region = toys_composition.gemm_silu_splice(
        "splice", M=64, N=128, tile=32
    )
    analysis = analyze(region, recording, device)
    edge = region.edges[0]
    assert analysis.why is None
    assert analysis.hand_off[edge] is HandOff.EQUAL
    assert analysis.repetition == {0: 4, 1: 4}
    assert analysis.min_depth[edge] == 4
    assert analysis.deadlock({edge: 3}) is not None


def test_a_spliced_step_s_output_streams_on_its_producers_lanes(device):
    """The mask add spliced into QK^T's cores writes the scores on QK^T's lanes, not its own build's: streamed into the softmax's lanes, they restage."""
    qk, add_mask, softmax, _ = toys_composition.prefill_attention_ops()
    recording = toys_composition.prefill_scores_recording(
        "spliced_scores", qk, add_mask, softmax
    )
    region = Region(
        (member(qk), member(add_mask), member(softmax)),
        (Edge(0, "C", 1, "a"), Edge(1, "y", 2, "x")),
        workers=((0, 1),),
    )
    analysis = analyze(region, recording, device)
    assert analysis.hand_off[region.edges[1]] is HandOff.RATIO


def test_a_step_is_derived_as_its_resolved_operator(device):
    """A step is built and sized as its operator resolved for the device, tunables or none.

    MHA's key blocks a call derive from its key block, which only resolving
    sets. npu2's MHA maps one core a query block; npu1's three a block, whose key
    fill a call sizes other than by a lane's length, which the analysis waits
    on by name rather than deriving from an unresolved key block.
    """
    model = small()
    model.profile = Profile()
    decode, _ = model.shapes()
    recording = model.record(**decode)
    op = next(s.op for s in recording.steps if isinstance(s.op, MHA))
    region = Region((member(op),))
    if device.resolve().name == "npu1":
        with pytest.raises(NotImplementedError, match="sized per call"):
            Derivation(region, recording, device)
        return
    derivation = Derivation(region, recording, device)
    assert derivation.ops[0].B_kv == op.resolved(device).B_kv


def test_an_output_streamed_a_row_once_is_restaged_into_its_reader(device):
    """The small decode's MHA into o_proj's GEMV, its B streamed: npu2's split MHA streams each of a group's four heads once (``MHA.split_rows``), one walk over every group, which a staged edge restages: it fits."""
    if device.resolve().name != "npu2":
        pytest.skip("the small model's profile splits MHA on npu2 only")
    model = small()
    decode, _ = model.shapes()
    recording = model.record(**decode)
    at = next(i for i, s in enumerate(recording.steps) if isinstance(s.op, MHA))
    mha, gemv = (s.op for s in recording.steps[at : at + 2])
    streamed = Member(type(gemv), member(gemv).dims, {"feed_b": True})
    region = Region(
        (member(mha), streamed), (Edge(0, "O", 1, "B", kind=EdgeKind.STAGED),)
    )
    assert Derivation(region, recording, device).analysis().consistent
    profile = Profile()
    profile.add_entry(Entry(region))
    verdict = fit(profile, [Timed(recording)], device)
    assert verdict.ok, verdict.why


def test_an_output_its_lane_writes_twice_waits_to_be_restaged(device):
    """The small decode at a group of three heads, its MHA into o_proj's GEMV: npu2's split MHA packs the middle head of each group into rows again (``MHA.split_drain``).

    The lane moves those rows too, so it writes some of O's elements twice,
    and restaging that into the GEMV's B waits by name.
    """
    if device.resolve().name != "npu2":
        pytest.skip("the small model's profile splits MHA on npu2 only")
    model = small(num_attention_heads=12, num_key_value_heads=4)
    decode, _ = model.shapes()
    recording = model.record(**decode)
    at = next(i for i, s in enumerate(recording.steps) if isinstance(s.op, MHA))
    mha, gemv = (s.op for s in recording.steps[at : at + 2])
    region = Region((member(mha), member(gemv)), (Edge(0, "O", 1, "B"),))
    with pytest.raises(NotImplementedError, match="written twice"):
        Derivation(region, recording, device).analysis()


def test_a_query_an_edge_feeds_streams_on_its_own_into_a_split_mha(device):
    """The small decode's query RoPE into its split MHA's Q: the edge feeds Q on a fifo of its own (``feed_q``).

    Unfed, Q rides each KV lane's first object from the host, which a fed
    input cannot. The region, through the K RoPE and the two cache writes,
    sets ``feed_q`` as GEMV's ``feed_b``; every KV lane's core reads Q
    whole, and the analysis hands the RoPE's lanes to Q's.
    """
    if device.resolve().name != "npu2":
        pytest.skip("the small model's profile splits MHA on npu2 only")
    model = small()
    decode, _ = model.shapes()
    recording = model.record(**decode)
    at = next(i for i, s in enumerate(recording.steps) if isinstance(s.op, MHA))
    mha = recording.steps[at].op
    rope = max(
        i
        for i, s in enumerate(recording.steps[:at])
        if isinstance(s.op, RoPE) and s.op.rows == mha.num_heads
    )
    parts = tuple(member(s.op) for s in recording.steps[rope : at + 1])
    edge = Edge(0, "y", len(parts) - 1, "Q", kind=EdgeKind.STAGED)
    region = Region(parts, (edge,))
    assert mha.resolved(device).split and not mha.resolved(device).Q.streamed
    derivation = Derivation(region, recording, device)
    assert edge in derivation.analysis().hand_off
    fed = derivation.ops[-1]
    assert fed.split and fed.Q.streamed and fed.feed_q


def test_a_split_mha_s_feed_q_is_no_setting_the_tuner_tries(device):
    """The small decode's split MHA: no setting the tuner tries moves ``feed_q``.

    An edge into Q sets it (``streamed_flags``), and unsplit, resolve does;
    tried alone it would build the unsplit layout twice.
    """
    if device.resolve().name != "npu2":
        pytest.skip("the small model's profile splits MHA on npu2 only")
    model = small()
    decode, _ = model.shapes()
    recording = model.record(**decode)
    mha = next(s.op for s in recording.steps if isinstance(s.op, MHA))
    tried = settings(mha, device)
    assert tried and not any("feed_q" in setting for setting in tried)


def _rope_into_split_q(device, place: Hold) -> tuple[Recording, Profile]:
    """Return the small decode and a profile of its query RoPE into its split MHA's ``Q``, staged and held at ``place``."""
    model = small()
    decode, _ = model.shapes()
    recording = model.record(**decode)
    mha = next(s for s in recording.steps if isinstance(s.op, MHA))
    (q,) = [r.root for b, r in zip(mha.op.buffers, mha.refs()) if b.name == "Q"]
    rope = next(
        s
        for s in recording.steps
        if any(r.root == q for r in s.refs()) and s is not mha
    )
    region = Region(
        (member(rope.op), member(mha.op)),
        (Edge(0, "y", 1, "Q", kind=EdgeKind.STAGED),),
    ).held(0, place)
    profile = Profile()
    profile.add_entry(Entry(region))
    return recording, profile


def test_an_edge_into_a_split_mha_s_q_at_the_memtile_fits_and_is_built_staged(device):
    """The small decode's RoPE into split MHA's ``Q``, held at the memtile: fit admits it, and the build composes it staged.

    The edge feeds ``Q`` on a fifo of its own (``feed_q``); aiecc builds it
    too, device-free.
    """
    if device.resolve().name != "npu2":
        pytest.skip("the small model's profile splits MHA on npu2 only")
    recording, profile = _rope_into_split_q(device, Hold.MEMTILE)
    verdict = fit(profile, [Timed(recording)], device)
    assert verdict.ok, verdict.why
    with aie_utils.set_current_device(device):
        _, fused, _ = apply_profile(recording, profile, device)
    assert fused and all(f.kind is FusionKind.STAGED for f in fused)


def test_an_edge_into_a_split_mha_s_q_in_l1_is_refused_by_its_core_s_descriptors(
    device,
):
    """The small decode's RoPE into split MHA's ``Q``, held in L1: fit refuses it by a core's buffer descriptors, which the composer does not build either."""
    if device.resolve().name != "npu2":
        pytest.skip("the small model's profile splits MHA on npu2 only")
    recording, profile = _rope_into_split_q(device, Hold.L1)
    verdict = fit(profile, [Timed(recording)], device)
    assert not verdict.ok and "a buffer descriptor each" in (verdict.why or "")


def test_a_lane_moves_the_objects_its_transfers_fill_in_turn(device):
    """The small decode's MHA: a KV lane's query and its padding fill one object between them, and its keys move their blocks at each descriptor iteration.

    So each lane moves the query object and, a pass for each pair of KV
    heads it takes, its blocks, as its cores read their passes and blocks
    off the call's words, and the analysis settles every loop. npu1's key
    fill is sized per call otherwise (the test above).
    """
    model = small()
    model.profile = Profile()
    decode, _ = model.shapes()
    recording = model.record(**decode)
    op = next(s.op for s in recording.steps if isinstance(s.op, MHA))
    region = Region((member(op),))
    if device.resolve().name == "npu1":
        with pytest.raises(NotImplementedError, match="sized per call"):
            Derivation(region, recording, device)
        return
    derivation = Derivation(region, recording, device)
    resolved = derivation.ops[0]
    passes = resolved.num_KV_heads // resolved.lane_heads
    blocks = -(-resolved.kv_len // (resolved.B_kv * resolved.kv_lanes))
    kv = [derivation.objects[f] for f in derivation.lanes[0]["KV"]]
    assert kv == [1 + passes * blocks] * resolved.kv_lanes
    assert derivation.analysis().consistent


def test_a_reader_its_call_bounds_to_nothing_joins_no_core_of_its_producer_s_worker(
    device,
):
    """The add into a multiply on its worker, at ``n`` = 0: the multiply's cores run none of the call, so they join no actor, and the add's pieces restaged to them are written and never read.

    The multiply reads the first ``n`` of the add's output, which a memtile
    cuts into a piece for each of its four cores.
    """
    _, recording, region, _ = toys_edges.combination_toy(
        device, HandOff.BROADCAST, "feedback", "later_phase", "more", "same", "smaller"
    )
    assert region.workers == ((0, 1),)
    assert "objects written a call, 0 read" in (
        analyze(region, recording, device, {"n": 0}).why or ""
    )


def test_each_channel_runs_in_the_phase_its_reader_runs_in(device):
    """Every channel is read in the phase its reader runs in, as the composer groups them.

    ``add -> SiLU`` through host memory, with no phases chosen, and ``add``
    and ``SiLU`` into ``mul`` on chip: the composer runs ``SiLU`` and
    ``mul`` later.
    """
    add, silu, mul = toys.add_silu_mul(size=128, tile=128, cols=1)
    steps = sequences.steps(
        (add, "a", "b", "h"), (silu, "h", "s"), (mul, "s", "h", "out")
    )
    recording = Recording.of_steps("skip_through_host", steps, ["a", "b"], ["out"])
    region = Region(
        (member(add), member(silu), member(mul)),
        (
            Edge(0, "y", 1, "x", kind=EdgeKind.DDR),
            Edge(0, "y", 2, "b", kind=EdgeKind.STAGED),
            Edge(1, "y", 2, "a", kind=EdgeKind.STAGED),
        ),
    )
    flow = analyze(region, recording, device).flow
    assert flow.phases is not None and any(any(q) for q in flow.phases)
    assert [{c.phase} for c in flow.channels] == [
        {
            q
            for ev, q in zip(flow.programs[c.consumer], flow.phases[c.consumer])
            if ev.channel == e
        }
        for e, c in enumerate(flow.channels)
    ]


_CORE_WORDS = """
module {
  aie.device(npu2) {
    %t = aie.tile(0, 2)
    %rows = aie.buffer(%t) {sym_name = "rows"} : memref<4xi32> = dense<[8, 9, 10, 11]>
    %filled = aie.buffer(%t) {sym_name = "filled"} : memref<4xi32> = dense<[8, 9, 10, 11]>
    %scale = aie.buffer(%t) {sym_name = "scale"} : memref<4xf32> = dense<[1.0, 2.0, 3.0, 4.0]>
    func.func private @fill(memref<4xi32>)
    %core = aie.core(%t) {
      %c1 = arith.constant 1 : index
      func.call @fill(%filled) : (memref<4xi32>) -> ()
      %a = memref.load %rows[%c1] : memref<4xi32>
      %b = memref.load %filled[%c1] : memref<4xi32>
      %f = memref.load %scale[%c1] : memref<4xf32>
      aie.end
    }
  }
}
"""


def test_a_core_s_word_is_its_buffer_s_initial_value_only_where_nothing_writes_it():
    """A word a core loads is its buffer's integer initial value where only loads use the buffer; a kernel writing it, or a float value, leaves it unknown."""
    with ir.Context(), ir.Location.unknown():
        module = ir.Module.parse(_CORE_WORDS)
        written = Derivation._written(module, {})
        loads = {}
        stack = [module.operation]
        while stack:
            operation = stack.pop()
            if operation.name == "memref.load":
                buffer = operation.operands[0].owner.operation
                loads[ir.StringAttr(buffer.attributes["sym_name"]).value] = operation
            stack += [
                inner.operation
                for region in operation.regions
                for block in region.blocks
                for inner in block.operations
            ]
        assert {
            name: Derivation._word(load.result, written, {})
            for name, load in loads.items()
        } == {"rows": 9, "filled": None, "scale": None}


def test_a_design_kept_alone_is_unchanged_by_a_region_that_joins_its_step(device):
    """GEMV into SiLU on one core, between derivations of each alone sharing ``Designs``: each step's design kept alone is reused unchanged.

    The joined region builds arrays of its own, which it splices; the
    designs kept alone keep their workers as built.
    """
    pair_fn, recording_fn, output, input = toys_composition.PAIR_TOYS["gemv_silu"]
    producer, consumer = pair_fn()
    recording = recording_fn("kept_alone", producer, consumer)
    parts = (member(producer), member(consumer))
    joined = Region(parts, (Edge(0, output, 1, input),), workers=((0, 1),))
    designs = Designs()
    for part in parts:
        Derivation(Region((part,)), recording, device, designs=designs)
    kept = list(designs.kept.values())
    Derivation(joined, recording, device, designs=designs)
    for part in parts:
        Derivation(Region((part,)), recording, device, designs=designs)
    assert list(designs.kept.values()) == kept
    assert all(tuple(alone.array.workers) == alone.workers for alone in kept)


def test_a_kept_design_whose_workers_changed_is_refused_when_reused(device):
    """A design ``Designs`` keeps whose array gained a worker after it was kept (as splicing into it would add one): reusing it raises, naming the change."""
    pair_fn, _, _, _ = toys_composition.PAIR_TOYS["gemv_silu"]
    producer, _ = pair_fn()
    op = producer.resolved(device)
    designs = Designs()
    alone = designs.alone(op, device)
    alone.array.workers.append(alone.array.workers[0])
    with pytest.raises(RuntimeError, match="changed after it was kept"):
        designs.alone(op, device)


def test_a_kept_design_whose_resolve_raises_is_dropped_and_built_fresh(device):
    """A kept design whose ``resolve_program`` raises is dropped from ``Designs``: a derivation of the same key next builds and resolves a fresh one, not the half-resolved array.

    A worker's ``core_fn`` cleared after it is kept alone (but before it is
    resolved) is real breakage caught only once resolving traces it, not at
    build.
    """
    pair_fn, recording_fn, _, _ = toys_composition.PAIR_TOYS["gemv_silu"]
    producer, consumer = pair_fn()
    recording = recording_fn("resolve_raises", producer, consumer)
    op = producer.resolved(device)
    designs = Designs()
    alone = designs.alone(op, device)
    alone.array.workers[0].core_fn = None
    with pytest.raises(TypeError, match="not callable"):
        Derivation(Region((member(producer),)), recording, device, designs=designs)
    assert alone.key not in designs.kept
    Derivation(Region((member(producer),)), recording, device, designs=designs)
    rebuilt = designs.kept[alone.key]
    assert rebuilt is not alone
    assert rebuilt.program is not None


def _said_fit(profile, calls, device, designed):
    """Return ``fit``'s verdict on ``profile``, a placer's temporary file name normalised away."""
    try:
        fitted = fit(profile, calls, device, designed=designed)
        said = (fitted.ok, fitted.stage, fitted.why)
    except (NotImplementedError, ValueError) as e:
        said = (type(e).__name__, str(e))
    return re.sub(r"/tmp/\S+\.mlir", "<module>", repr(said))


def _said_analysis(region, recording, values, device, designed):
    """Return a region's analysis: why, each member's cores and transfers, min_depth, hand_off and the objects a derivation reads."""
    try:
        with aie_utils.set_current_device(device):
            derivation = Derivation(region, recording, device, values, designs=designed)
            analysis = derivation.analysis()
        return repr(
            (
                analysis.why,
                sorted(len(r.cores) for _, r in derivation.recorded),
                sorted(len(r.transfers) for _, r in derivation.recorded),
                sorted((repr(k), v) for k, v in analysis.min_depth.items()),
                sorted((repr(k), repr(v)) for k, v in analysis.hand_off.items()),
                sorted(derivation.objects.values()),
            )
        )
    except (NotImplementedError, ValueError) as e:
        return repr((type(e).__name__, str(e)))


@pytest.mark.parametrize(
    "stride",
    [
        pytest.param(100, id="sampled"),
        pytest.param(1, id="every", marks=pytest.mark.extensive),
    ],
)
def test_a_searchs_shared_designs_fit_each_proposal_as_fresh_ones_do(stride, device):
    """The small decode's round-one proposals, every ``stride``-th: fit and a region's analysis with one ``Designs`` the search shares give each the verdict a fresh ``Designs`` gives."""
    model = small()
    model.profile = Profile()
    decode, _ = model.shapes()
    recording = model.record(**decode)
    calls = [Timed(recording)]
    shared = Designs()
    seen = set()
    compared = 0
    edits = candidates(calls, Profile(), device)
    while True:
        try:
            edit = next(edits)
        except StopIteration:
            break
        except NotImplementedError:
            break
        if repr(edit) in seen:
            continue
        seen.add(repr(edit))
        if (len(seen) - 1) % stride:
            continue
        verdicts = [
            _said_fit(edit.apply(Profile()), calls, device, designed)
            for designed in (None, shared)
        ]
        assert verdicts[0] == verdicts[1], repr(edit)
        if isinstance(edit, AddEntry) and isinstance(edit.entry.root, Region):
            analyses = [
                _said_analysis(
                    edit.entry.root, recording, calls[0].values, device, designed
                )
                for designed in (None, shared)
            ]
            assert analyses[0] == analyses[1], repr(edit)
        compared += 1
    assert compared


@pytest.mark.parametrize("device", ["npu2"], indirect=True)
@pytest.mark.parametrize(
    "M,K,N", [(2048, 8192, 2048), (512, 3072, 512)], ids=["llama_1b_down", "streamed_b"]
)
def test_a_projection_streaming_b_over_its_own_flows_is_analysed_alone(M, K, N, device):
    """ProjectionGEMM over ``x[:n]``, its B streamed on flows of its own, its repeat sized per call: analysed alone, as candidates analyses a step.

    Llama 3.2 1B's down projection at a prompt chunk, the shape the 1B dry
    run's round one analysed. B's flows are no object fifos: only an object
    fifo's transfer sizes a fifo's objects.
    """
    recording = ProjectAsStored().record(x=(M, K), w=(N, K))
    (op,) = (s.op for s in recording.steps)
    analysis = Derivation(Region((member(op),)), recording, device).analysis()
    assert analysis.consistent and analysis.why is None
