# SPDX-FileCopyrightText: Copyright (C) 2026 KU Leuven (MICAS). All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""``StreamOperator``: a fused group of a stream-dse design as an exported design.

The solve is stood in for by a solution written to disk: what the operator
does with it is the subject, not what stream-dse solves.
"""

import json

import pytest

pytest.importorskip("stream", reason="stream-dse is not installed")
pytest.importorskip("onnxscript", reason="onnxscript is not installed")
pytest.importorskip("torch", reason="torch is not installed")
pytest.importorskip("xdsl_aie", reason="stream-setup-aie has not been run")
pytest.importorskip("snaxc", reason="stream-setup-aie has not been run")

import aie.utils as aie_utils  # noqa: E402
from aie import ir  # noqa: E402
from aie.iron import In, Out  # noqa: E402
from aie.utils.compile.jit.operator import Unresolvable  # noqa: E402
from ml_dtypes import bfloat16  # noqa: E402

from iron.common.design import OperatorDesign  # noqa: E402
from iron.common.stream.runner import Solution  # noqa: E402
from iron.operators.swiglu_prefill_stream.op import (  # noqa: E402
    GATE,
    PARTITIONS,
    SwiGLUFusedStream,
    SwiGLUProjectionStream,
    _SwiGLUStream,
)

pytestmark = pytest.mark.usefixtures("npu2")

DIMS = dict(seq_len=256, embedding_dim=512, hidden_dim=2048)
MODULE = "module {\n}\n"


def _solved(tmp_path, groups):
    for index in range(len(groups)):
        codegen = tmp_path / f"group_{index}" / "codegen"
        codegen.mkdir(parents=True)
        (codegen / "final.mlir").write_text(MODULE)
        (codegen / "kernels.json").write_text(json.dumps([]))
    return Solution(tmp_path, 0, groups, 3.0, (1.0,) * len(groups), 0.0)


@pytest.fixture
def solved(monkeypatch, tmp_path):
    """Give every SwiGLU group the solution ``partition`` names."""

    def solve(partition):
        solution = _solved(tmp_path, PARTITIONS[partition])
        monkeypatch.setattr(_SwiGLUStream, "solution", lambda self: solution)
        return solution

    return solve


def _design_text(op):
    with ir.Context(), ir.Location.unknown():
        return str(OperatorDesign(op).build())


def test_a_group_builds_stream_dses_design(solved):
    solved(1)
    op = SwiGLUFusedStream(**DIMS, partition=1)
    assert [b.name for b in op.buffers] == [
        "input",
        "w_gate",
        "w_up",
        "w_down",
        "output",
    ]
    assert _design_text(op) == MODULE


def test_each_layer_by_layer_group_finds_its_own(solved):
    solved(5)
    gate = SwiGLUProjectionStream(**DIMS, layer=GATE).resolved()
    assert gate.group() == 0 and _design_text(gate) == MODULE


def test_a_group_the_partition_does_not_have_is_unresolvable(solved):
    solved(5)
    with pytest.raises(Unresolvable, match="fused the layers"):
        SwiGLUFusedStream(**DIMS).resolved().group()


def test_operands_out_of_the_sequences_order_are_refused(solved):
    solved(5)

    class Swapped(_SwiGLUStream):
        w = In(_SwiGLUStream.embedding_dim, _SwiGLUStream.hidden_dim, dtype=bfloat16)
        x = In(_SwiGLUStream.seq_len, _SwiGLUStream.embedding_dim, dtype=bfloat16)
        y = Out(_SwiGLUStream.seq_len, _SwiGLUStream.hidden_dim, dtype=bfloat16)

        def layers(self):
            return (GATE,)

    with pytest.raises(ValueError, match="its group takes"):
        _design_text(Swapped(**DIMS))


def test_the_identity_follows_the_solver(monkeypatch):
    """Another solver may generate another design, so it is another build."""
    op = SwiGLUFusedStream(**DIMS).resolved()
    _, own = op.design_key()
    monkeypatch.setenv("STREAM_BACKEND", "another")
    assert own[-1][0] == "stream" and op.design_key()[1][-1] != own[-1]


def test_the_identity_follows_the_kernel_sources(monkeypatch, tmp_path):
    """mlir-aie names each object by its source, which a cached design links by name."""
    op = SwiGLUFusedStream(**DIMS).resolved()
    _, own = op.design_key()
    monkeypatch.setenv("MLIR_AIE_KERNEL_SOURCES", str(tmp_path))
    assert op.design_key()[1][-1] != own[-1]


def test_a_solve_leaves_the_bound_device_bound(monkeypatch, tmp_path):
    """stream-dse's kernel factories bind the device they build for."""
    from aie.iron.device import from_name

    from iron.common.stream import operator, runner

    def solve(*args):
        aie_utils.set_current_device(from_name("npu2", n_cols=None))
        return _solved(tmp_path, PARTITIONS[1])

    monkeypatch.setattr(runner, "solve", solve)
    monkeypatch.setattr(operator, "_solutions", {})
    op = SwiGLUFusedStream(**DIMS).resolved()
    dev = op.dev
    op.solution()
    assert op.dev is dev


def test_the_identity_follows_the_dialects_installs(monkeypatch):
    """stream-setup-aie installs another commit of a dialect under the same version."""
    from iron.common.stream import runner

    op = SwiGLUFusedStream(**DIMS).resolved()
    _, own = op.design_key()
    monkeypatch.setattr(runner, "dialect_sources", lambda: ("xdsl-aie 0.0.1 another",))
    assert op.design_key()[1][-1] != own[-1]


def test_a_solution_cleared_from_the_cache_is_solved_again(monkeypatch, tmp_path):
    from iron.common.stream import operator, runner

    solution, solves = _solved(tmp_path, PARTITIONS[1]), []

    def solve(*args):
        solves.append(args)
        solution.save()
        return solution

    monkeypatch.setattr(runner, "solve", solve)
    monkeypatch.setattr(operator, "_solutions", {})
    op = SwiGLUFusedStream(**DIMS).resolved()
    op.solution()
    op.solution()
    assert len(solves) == 1
    (tmp_path / runner.SOLUTION).unlink()
    op.solution()
    assert len(solves) == 2


def test_groups_of_one_design_share_its_solve():
    ops = [
        SwiGLUFusedStream(**DIMS).resolved(),
        SwiGLUProjectionStream(**DIMS, layer=GATE).resolved(),
    ]
    assert len({op.solve_key() for op in ops}) == 1
    pinned = SwiGLUFusedStream(**DIMS, partition=1).resolved()
    assert pinned.solve_key() != ops[0].solve_key()


@pytest.mark.parametrize(
    "missing, installer",
    [
        ("stream", "requirements_stream.txt"),
        ("torch", "requirements_stream.txt"),
        ("onnxscript", "requirements_stream.txt"),
        ("xdsl_aie", "stream-setup-aie"),
        ("snaxc", "stream-setup-aie"),
    ],
)
def test_without_the_optional_stack_it_is_unresolvable(monkeypatch, missing, installer):
    from iron.common.stream import operator

    find_spec = operator.find_spec
    monkeypatch.setattr(
        operator, "find_spec", lambda name: None if name == missing else find_spec(name)
    )
    with pytest.raises(Unresolvable, match=rf"{missing} not installed \({installer}\)"):
        SwiGLUFusedStream(**DIMS).resolved()


def test_its_cases_are_declared_where_the_optional_stack_is_installed(
    monkeypatch, npu2
):
    """A host without the stack has no kernel of the operator to build, so no case of it."""
    from iron.common.stream import operator

    assert SwiGLUFusedStream.test.resolve(SwiGLUFusedStream, npu2)
    monkeypatch.setattr(operator, "find_spec", lambda name: None)
    assert not SwiGLUFusedStream.test.resolve(SwiGLUFusedStream, npu2)


def test_a_pinned_partition_without_the_operators_group_is_incompatible():
    SwiGLUProjectionStream(**DIMS, layer=GATE, partition=5).resolved()
    with pytest.raises(ValueError, match="partition 5 has no group"):
        SwiGLUFusedStream(**DIMS, partition=5).resolved()


@pytest.mark.parametrize("block", [(0, 64, 64), (64, 64), (32.0, 32, 64)])
def test_a_gemm_block_is_three_positive_sizes(block):
    with pytest.raises(ValueError, match="gemm_block"):
        SwiGLUFusedStream(**DIMS, gemm_block=block)


def test_a_gemm_block_is_one_solve_as_a_list_or_a_tuple():
    blocks = ([32, 32, 64], (32, 32, 64))
    ops = [SwiGLUFusedStream(**DIMS, gemm_block=b).resolved() for b in blocks]
    assert ops[0].solve_key() == ops[1].solve_key()
    assert ops[0].design_key()[1][-1] == ops[1].design_key()[1][-1]


def test_a_size_no_candidate_fits_is_incompatible():
    with pytest.raises(ValueError, match="hidden_dim"):
        SwiGLUFusedStream(seq_len=256, embedding_dim=512, hidden_dim=2000).resolved()


def test_a_sequence_takes_only_the_gemm_blocks_that_divide_it(npu2):
    """stream-dse tiles the sequence by the block: 288 is whole blocks of 32, 260 of neither."""
    from iron.operators.swiglu_prefill_stream import design

    [mapping] = design.candidates(288, 512, 2048, npu2, partition=1)
    assert mapping.kernels[GATE]["m"] == 32
    with pytest.raises(ValueError, match=r"seq_len \(260\) must be a multiple of 32"):
        SwiGLUFusedStream(seq_len=260, embedding_dim=512, hidden_dim=2048).resolved()
