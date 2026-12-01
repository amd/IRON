# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""A test's timings on a host busy for the timing thread, in a child process.

measure's CPU-wait guard refuses them: entered, ``BusyHost`` pins the thread
to one CPU beside a busy loop and makes it a batch thread, which, woken, never
preempts the loop, so each call waits out the loop's slice (about 2.7 ms
against a cap of about 100 us). ``in_child`` runs a test's function in a child
process with the device bound, so the pinning stays there; the function enters
``BusyHost`` around what it times and returns what the test asserts, as JSON.
"""

import argparse
import gc
import importlib
import json
import os
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import aie.utils as aie_utils
from aie.utils.benchmark import other_npu_users

from iron.common.image.callable import FullELFCallable
from iron.tests.support.tools import DEVICES

# Ends once the process that started it does, however that one ends.
LOOP = "import os\nparent = os.getppid()\nwhile os.getppid() == parent:\n    pass\n"


class BusyHost:
    """While entered, this thread runs on one CPU beside a busy loop, as a batch thread."""

    def __enter__(self) -> "BusyHost":
        self.mask = os.sched_getaffinity(0)
        self.policy = os.sched_getscheduler(0)
        cpu = min(self.mask)
        os.sched_setaffinity(0, {cpu})
        self.loop = subprocess.Popen([sys.executable, "-c", LOOP])
        os.sched_setaffinity(self.loop.pid, {cpu})
        os.sched_setscheduler(0, os.SCHED_BATCH, os.sched_param(0))
        return self

    def __exit__(self, *exc: object) -> None:
        os.sched_setscheduler(0, self.policy, os.sched_param(0))
        self.loop.kill()
        self.loop.wait()
        os.sched_setaffinity(0, self.mask)


def in_child(
    target: str,
    tmp: Path,
    env: Mapping[str, str] | None = None,
    timeout_s: float = 240.0,
) -> Any:
    """Run ``target`` in a child process with npu2 bound; return what it returned.

    A timing waits until no other process holds a context on the NPU, so
    this one's are released first: every full ELF's run, however long its
    callable lives on (a kept traceback, a module's graph), and the
    runtime's cache. A context still held after that fails the child at
    once, naming this process, rather than its timings waiting on it.

    Args:
        target: ``module:function``; the function takes ``tmp`` and returns
            JSON.
        tmp: A directory of the test's, where the result is written.
        env: Variables set for the child over this process's.
        timeout_s: The most the child may take.

    Raises:
        RuntimeError: The child failed, its stderr's end included.
    """
    FullELFCallable.release_all()
    aie_utils.cleanup_npu_runtime()
    gc.collect()
    ran = subprocess.run(
        [sys.executable, "-m", __name__, "--target", target, "--tmp", str(tmp)],
        env={**os.environ, **(env or {})},
        capture_output=True,
        text=True,
        timeout=timeout_s,
    )
    if ran.returncode:
        raise RuntimeError(f"{target} failed in its child: {ran.stderr[-4000:]}")
    return json.loads((tmp / "result.json").read_text())


def main() -> None:
    """Run ``--target`` with ``--device`` bound and write what it returns to ``--tmp``/result.json."""
    parser = argparse.ArgumentParser(description=main.__doc__)
    parser.add_argument("--target", required=True, help="module:function")
    parser.add_argument("--tmp", type=Path, required=True)
    parser.add_argument("--device", choices=sorted(DEVICES), default="npu2")
    args = parser.parse_args()
    if os.getppid() in other_npu_users():
        raise SystemExit(
            f"its parent, pid {os.getppid()}, still holds an NPU context, which "
            f"every timing here would wait for: release it before in_child"
        )
    module, _, name = args.target.partition(":")
    function = vars(importlib.import_module(module))[name]
    with aie_utils.set_current_device(DEVICES[args.device]()):
        result = function(args.tmp)
    (args.tmp / "result.json").write_text(json.dumps(result))


if __name__ == "__main__":
    main()
