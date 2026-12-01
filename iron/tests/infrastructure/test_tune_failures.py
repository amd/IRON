# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""The ledger of what tuning hit (``iron.tune.failures``).

One entry per signature, reopened when seen again, and rechecked with the current toolchain.
"""

import subprocess
import sys

import pytest
from aie.utils.hostruntime.hostruntime import HostRuntimeError

from iron.common.declare import Profile
from iron.common.design import OperatorDesign
from iron.common.image.compose import _FIT_PIPELINE, SEQUENTIAL, run_placement
from iron.operators.relu import ReLU
from iron.operators.sigmoid import Sigmoid
from iron.operators.tanh import Tanh
from iron.tune.autotune import Shape, refused_hang
from iron.tune.failures import Kind, Ledger, device_timeout, signature
from iron.tune.fusions import _composed_module

pytestmark = pytest.mark.usefixtures("npu2")


def _module(*ops):
    designs = {str(i): OperatorDesign(op) for i, op in enumerate(ops)}
    return str(_composed_module(designs))


_PLACE = _FIT_PIPELINE.format(placer=SEQUENTIAL, streams="false")


def test_place_tells_a_fit_from_a_refusal(npu2):
    small = ReLU(size=2048, num_aie_columns=1).resolved(npu2)
    assert run_placement(_module(small), _PLACE)[0] == "fits"
    wide = [
        cls(size=8192, num_aie_columns=8, num_channels=2, tile_size=256).resolved(npu2)
        for cls in (ReLU, Tanh, Sigmoid)
    ]
    verdict, diagnostic = run_placement(_module(*wide), _PLACE)
    assert verdict == "refused" and "no available compute tiles" in diagnostic


def test_a_refusal_keeps_its_error_ahead_of_a_long_op_dump(npu2):
    """A refused module's diagnostic leads with its error, not the tail of the op dump the verifier prints after it."""
    blocks = "".join(
        f"^bd{i}: aie.dma_bd(%buf : memref<256xi32> offset = 0 len = 256) "
        f"aie.next_bd ^bd{(i + 1) % 64}\n"
        for i in range(64)
    )
    module = (
        "aie.device(npu2) { %t = aie.tile(0, 2) "
        "%buf = aie.buffer(%t) : memref<256xi32> "
        '%mem = aie.mem(%t) { %d = aie.dma_start("MM2S", 0, ^bd0, ^bd0)\n'
        f"{blocks}}} }}"
    )
    verdict, diagnostic = run_placement(module, _PLACE)
    assert verdict == "refused" and "has more than 16 blocks" in diagnostic


def test_a_placement_past_its_time_is_a_hang_not_a_refusal(npu2):
    """``aie-opt`` still placing past ``seconds`` is ended and named a hang, so a stuck placer costs a bounded wait and never reads as a refused design."""
    wide = [
        cls(size=8192, num_aie_columns=8, num_channels=2, tile_size=256).resolved(npu2)
        for cls in (ReLU, Tanh, Sigmoid)
    ]
    verdict, diagnostic = run_placement(_module(*wide), _PLACE, seconds=0.001)
    assert verdict == "hang" and "ran past" in diagnostic


def test_device_timeout_recognizes_the_drivers_own_ends():
    """A timeout, and amdxdna 2.27's abort once its recovery takes the command."""
    assert device_timeout(
        RuntimeError(
            "fuse_rewritten1: the run ended in ert_cmd_state.ERT_CMD_STATE_TIMEOUT"
        )
    )
    assert device_timeout(
        HostRuntimeError("Kernel returned ert_cmd_state.ERT_CMD_STATE_ABORT")
    )


def test_device_timeout_is_false_for_an_ordinary_build_failure():
    assert not device_timeout(ValueError("GEMV: B is fed 1 lane(s), but ..."))
    assert not device_timeout(
        RuntimeError("[aiecc] Compilation failed with exit code 1")
    )


def test_a_batch_that_hangs_the_device_is_refused_and_recorded(npu2, tmp_path):
    """A tune's batch ending in the driver's abort refuses all but the recorded setting rather than ending the tune."""
    shape = Shape(ReLU(size=2048, num_aie_columns=1))
    found = [{"tile_size": 1024}, {"tile_size": 512}, {"tile_size": 256}]
    hung = HostRuntimeError("Kernel returned ert_cmd_state.ERT_CMD_STATE_ABORT")
    ledger = Ledger(tmp_path)
    trials = refused_hang(hung, shape, found, npu2, ledger, lambda _: None)
    assert [t.refused for t in trials] == [None, Kind.HANG.value, Kind.HANG.value]
    assert not any(t.gains for t in trials)
    [entry] = ledger.entries()
    assert entry.kind == Kind.HANG.value and "tile_size" in entry.context


def test_a_signature_drops_numbers_and_locations():
    a = signature(Kind.CRASH, "x.mlir:12:3: error: no tile 4 at 0x55aa")
    b = signature(Kind.CRASH, "y.mlir:99:1: error: no tile 7 at 0x1234")
    assert a == b


def test_a_failure_seen_twice_is_one_entry_reopened_once_fixed(tmp_path):
    ledger = Ledger(tmp_path)
    ledger.record(Kind.BUILD, "npu2", "error: no tile 3", "packing decode")
    entries = ledger.entries()
    entries[0].status = "fixed"
    ledger._write(entries)
    again = ledger.record(Kind.BUILD, "npu2", "error: no tile 5", "packing decode")
    assert len(ledger.entries()) == 1 and again.status == "open"


def test_a_refused_profile_is_kept_beside_its_entry(tmp_path):
    """An edit search refuses is recorded with the profile it was built under, saved beside the ledger by its contents' hash, as its repro."""
    ledger = Ledger(tmp_path)
    profile = Profile()
    profile.add(ReLU, size=2048, num_aie_columns=1)
    entry = ledger.refused(
        Kind.BUILD, "npu2", "error: 'aie.core' op ...", "search: an edit", profile
    )
    (saved,) = (tmp_path / "profiles").iterdir()
    assert f"profiles/{saved.name}" in entry.context
    assert Profile.load(saved).dumps() == profile.dumps()
    assert ledger.entries() == [entry]


class _Unlisted(ReLU):
    """A ReLU no catalog names, as a test or a script declares one: no profile naming it saves."""


def test_a_refusal_whose_profile_does_not_save_is_still_recorded(tmp_path):
    """A profile naming an operator the catalog does not is not saved; its refusal is recorded all the same, saying why."""
    ledger = Ledger(tmp_path)
    profile = Profile()
    profile.add(_Unlisted, size=2048, num_aie_columns=1)
    entry = ledger.refused(
        Kind.BUILD, "npu2", "error: no tile", "search: an edit", profile
    )
    assert "profile not saved" in entry.context
    assert ledger.entries() == [entry]


def test_recheck_marks_a_crash_the_current_toolchain_no_longer_hits_fixed(
    npu2, tmp_path
):
    """A crash recorded under an older toolchain whose repro now places, as the allocator's per-device reset fixed one (mlir-aie ac265b69b9d)."""
    ledger = Ledger(tmp_path)
    ledger.record(
        Kind.CRASH,
        "npu2",
        "aie-opt: STLExtras.h: Assertion `isa<To>(Val)' failed.",
        "placing a pack beside a second device",
        module=_module(ReLU(size=2048, num_aie_columns=1).resolved(npu2)),
    )
    [(entry, verdict)] = ledger.recheck()
    assert verdict != "crash"
    assert entry.status == "fixed" and entry.fixed_by is not None


def test_a_repro_placed_with_control_packets_is_rechecked_so(npu2, tmp_path):
    """An entry placed loading its configurations as control packets keeps that, and its recheck places it so.

    An older line without it loads as placed plainly.
    """
    ledger = Ledger(tmp_path)
    ledger.record(
        Kind.CRASH,
        "npu2",
        "aie-opt: an assertion placing beside the control overlay",
        "placing a ReLU loaded as control packets",
        module=_module(ReLU(size=2048, num_aie_columns=1).resolved(npu2)),
        streams=True,
    )
    assert [e.streams for e in ledger.entries()] == [True]
    [(entry, verdict)] = ledger.recheck()
    assert entry.streams and verdict == "fits"
    # The same failure placed plainly is an entry of its own.
    ledger.record(
        Kind.CRASH,
        "npu2",
        "aie-opt: an assertion placing beside the control overlay",
        "placing a ReLU loaded plainly",
        module=_module(ReLU(size=2048, num_aie_columns=1).resolved(npu2)),
    )
    assert sorted(e.streams for e in ledger.entries()) == [False, True]
    ledger.path.write_text(ledger.path.read_text().splitlines(keepends=True)[0])
    line = ledger.path.read_text().replace(', "streams": true', "")
    ledger.path.write_text(line)
    assert [e.streams for e in ledger.entries()] == [False]


def test_processes_recording_at_once_lose_no_entry(tmp_path):
    """Eight tunes on one machine each record failures of their own into its ledger at once."""
    script = (
        "import string, sys\n"
        "from pathlib import Path\n"
        "from iron.tune.failures import Kind, Ledger\n"
        "ledger, worker = Ledger(Path(sys.argv[1])), sys.argv[2]\n"
        "for letter in string.ascii_lowercase:\n"
        "    ledger.record(Kind.BUILD, 'npu2', f'error: {worker} {letter}', 'x')\n"
    )
    workers = [
        subprocess.Popen([sys.executable, "-c", script, str(tmp_path), w])
        for w in ("alpha", "beta", "gamma", "delta", "eps", "zeta", "eta", "theta")
    ]
    assert all(w.wait() == 0 for w in workers)
    assert len(Ledger(tmp_path).entries()) == 8 * 26
