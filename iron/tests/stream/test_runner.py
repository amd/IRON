# SPDX-FileCopyrightText: Copyright (C) 2026 KU Leuven (MICAS). All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""How every stream-dse solve runs, and the cache that keeps each one."""

from types import SimpleNamespace

import pytest

pytest.importorskip("stream", reason="stream-dse is not installed")
pytest.importorskip("onnxscript", reason="onnxscript is not installed")
pytest.importorskip("torch", reason="torch is not installed")
pytest.importorskip("xdsl_aie", reason="stream-setup-aie has not been run")
pytest.importorskip("snaxc", reason="stream-setup-aie has not been run")

from aie.iron.device import from_name  # noqa: E402
from aie.utils.compile.jit.operator import Unresolvable  # noqa: E402

from iron.common.stream import hardware, runner  # noqa: E402
from iron.operators.swiglu_prefill_stream import design  # noqa: E402

pytestmark = pytest.mark.usefixtures("npu2")


def test_the_compute_grid_is_the_devices(npu2):
    grid = hardware.ComputeArray.from_device(npu2)
    assert (grid.num_columns, grid.num_rows) == (8, 4)


def test_a_device_stream_does_not_describe_is_unresolvable():
    with pytest.raises(Unresolvable, match="npu1"):
        hardware.accelerator(from_name("npu1", n_cols=4))


def test_every_solve_builds_the_default_families_under_its_options(npu2):
    from stream.api import default_families

    options = runner.solve_options(npu2, None)
    names = [next(iter(f)) if isinstance(f, dict) else f for f in options.families]
    assert names == list(default_families(hardware.accelerator(npu2)))
    for name, family_options in runner.FAMILY_OPTIONS.items():
        assert {name: family_options} in options.families
    assert options.nb_cols_to_use == 8 and options.stage_options == {"npu": "npu2"}


@pytest.fixture
def solver(monkeypatch, tmp_path):
    """Stand in for stream-dse's solve, counting calls, the cache under ``tmp_path``."""
    calls = SimpleNamespace(select=0, generate=0)

    def select_mapping(hardware, workload, out, candidates, options):
        calls.select += 1
        return SimpleNamespace(mapping=candidates[-1])

    def generate_code(hardware, workload, out, mapping, options, estimate=None):
        calls.generate += 1
        return SimpleNamespace(
            cycles=30.0, group_cycles=(10.0, 15.0), dispatch_cycles=5.0
        )

    import stream.api

    monkeypatch.setattr(stream.api, "select_mapping", select_mapping)
    monkeypatch.setattr(stream.api, "generate_code", generate_code)
    monkeypatch.setattr(runner, "ROOT", tmp_path)
    return calls


def test_a_solve_builds_the_cheapest_candidate_once(solver, npu2):
    workload = design.workload(256, 512, 2048)
    candidates = design.candidates(256, 512, 2048, npu2)
    solution = runner.solve("swiglu", ("key",), workload, candidates, npu2, None)
    assert solution.candidate == len(candidates) - 1
    assert solution.groups == tuple(tuple(g.layers) for g in candidates[-1].groups)
    assert (solution.cycles, solution.group_cycles) == (30.0, (10.0, 15.0))
    assert (solution.directory / "inputs" / "workload.onnx").exists()

    again = runner.solve("swiglu", ("key",), workload, candidates, npu2, None)
    assert again == solution and (solver.select, solver.generate) == (1, 1)
    other = runner.solve("swiglu", ("other",), workload, candidates, npu2, None)
    assert other.directory != solution.directory and solver.generate == 2


def test_one_candidate_is_built_unpriced(solver, npu2):
    workload = design.workload(256, 512, 2048)
    [mapping] = design.candidates(
        256, 512, 2048, npu2, partition=1, gemm_block=(32, 32, 64)
    )
    assert runner.solve("swiglu", (), workload, [mapping], npu2, None).candidate == 0
    assert (solver.select, solver.generate) == (0, 1)


def test_a_design_follows_the_workloads_graph(npu2):
    """The same sizes, layer names and mappings over other edges are another design."""
    import torch

    from iron.common.stream.workload import export_workload

    class SiluOfUp(type(design.swiglu_module(512, 2048))):
        def forward(self, input):
            linear = torch.nn.functional.linear
            gate, up = linear(input, self.w_gate), linear(input, self.w_up)
            return linear(gate * torch.nn.functional.silu(up), self.w_down)

    workload = design.workload(256, 512, 2048)
    other = export_workload(
        SiluOfUp().eval(),
        (torch.zeros(256, 512, dtype=torch.bfloat16),),
        node_names=design.LAYERS,
    )
    candidates = design.candidates(256, 512, 2048, npu2)
    assert [c.to_dict(other) for c in candidates] == [
        c.to_dict(workload) for c in candidates
    ]
    digest = runner.solve_digest((), workload, candidates, npu2, None)
    again = design.workload(256, 512, 2048)
    assert runner.solve_digest((), again, candidates, npu2, None) == digest
    assert runner.solve_digest((), other, candidates, npu2, None) != digest


def test_a_design_stream_dse_fails_to_generate_names_its_solve(
    solver, npu2, monkeypatch
):
    import stream.api

    def generate_code(*args, **kwargs):
        raise AssertionError("a pattern does not apply")

    monkeypatch.setattr(stream.api, "generate_code", generate_code)
    workload = design.workload(256, 512, 2048)
    candidates = design.candidates(256, 512, 2048, npu2, partition=1)
    with pytest.raises(RuntimeError, match=r"no design of swiglu \('key',\)") as raised:
        runner.solve("swiglu", ("key",), workload, candidates, npu2, None)
    assert isinstance(raised.value.__cause__, AssertionError)
    assert not list(runner.ROOT.glob("*/" + runner.SOLUTION))


def test_a_solve_stopped_while_it_saves_leaves_no_solution(monkeypatch, tmp_path):
    from pathlib import Path

    solution = runner.Solution(tmp_path, 0, (("gate",),), 3.0, (3.0,), 0.0)

    def stop(self, target):
        raise KeyboardInterrupt

    monkeypatch.setattr(Path, "replace", stop)
    with pytest.raises(KeyboardInterrupt):
        solution.save()
    assert not (tmp_path / runner.SOLUTION).exists()
    monkeypatch.undo()
    solution.save()
    assert runner.Solution.load(tmp_path) == solution
