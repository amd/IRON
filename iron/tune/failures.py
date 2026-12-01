# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""What went wrong while tuning, kept so a later toolchain can be checked against it.

A ``Ledger`` holds one entry per failure signature: its kind (a compiler
crash, a build failure, a version not bit-identical, a device hang, a timing
the CPU-wait guard refused on every try), the
device, the toolchain that first hit it, the diagnostic and a repro (the
composed MLIR module, gzipped, where one exists), and whether it is still
open. ``python -m iron.tune.failures`` lists the entries; ``--recheck``
places each compiler-side repro again with the current toolchain and marks
those that now pass as fixed by it.
"""

from __future__ import annotations

import argparse
import contextlib
import dataclasses
import datetime
import fcntl
import functools
import gzip
import hashlib
import json
import re
import subprocess
import tempfile
from collections.abc import Iterator
from enum import Enum
from pathlib import Path

import aie.utils.config as aie_config
from aie.utils.compile import NPU_CACHE_HOME

from iron.common.declare import Profile
from iron.common.image.compose import _FIT_PIPELINE, SEQUENTIAL

from .measure import write

# Per machine, beside the cost cache.
LEDGER = Path(NPU_CACHE_HOME) / "iron" / "tuner-failures"


class Kind(Enum):
    """What failed."""

    CRASH = "compiler crash"
    BUILD = "build failure"
    MISMATCH = "not bit-identical"
    HANG = "device hang"
    TIMING = "timing refused"


@functools.cache
def toolchain() -> str:
    """Return the toolchain a failure is seen with: the aie-opt binary, by hash."""
    h = hashlib.sha256()
    with open(Path(aie_config.aiecc_path()).with_name("aie-opt"), "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()[:16]


def device_timeout(e: Exception) -> bool:
    """Whether ``e`` is the driver ending a command it timed out: a hang, not a build or placement failure.

    ``ERT_CMD_STATE_TIMEOUT``, or ``ERT_CMD_STATE_ABORT`` where the driver's recovery
    aborts it (amdxdna 2.27). Another setting of the same group may share it, so a
    caller refuses the group outright rather than trying one.
    """
    return any(s in str(e) for s in ("ERT_CMD_STATE_TIMEOUT", "ERT_CMD_STATE_ABORT"))


def first_error(diagnostic: str) -> str:
    """``diagnostic``'s first line naming a failure.

    An assertion, an error or a crash, else its first line.
    """
    lines = diagnostic.strip().splitlines()
    marks = ("Assertion", "error", "Segmentation fault", "Aborted", "Stack dump")
    return next(
        (line for line in lines if any(m in line for m in marks)),
        lines[0] if lines else "",
    )


def signature(kind: Kind, diagnostic: str) -> str:
    """Return a failure's identity.

    Its kind and its first error, with numbers, locations and addresses dropped so
    reruns collapse into one.
    """
    words = re.sub(
        r"0x[0-9a-f]+|\d+|[\w./-]+\.(mlir|py|cpp|h)", "#", first_error(diagnostic)
    )
    return f"{kind.value}: {words.strip()[:200]}"


# Placements here take seconds; the sequential placer has run 19 min on one
# composed module (a pre-norm MLP's configuration).
PLACE_SECONDS = 300.0


def place(
    module: str,
    placer: str = SEQUENTIAL,
    seconds: float = PLACE_SECONDS,
    streams: bool = False,
) -> tuple[str, str | None]:
    """Run the fit pipeline on ``module`` under ``placer`` in an ``aie-opt`` of its own, so a compiler crash or hang ends that process, not the caller.

    Args:
        module: The composed module's text.
        placer: The placer the pipeline runs.
        seconds: How long ``aie-opt`` may run before it counts as hung.
        streams: Each configuration is loaded as control packets, the
            overlay placed and routed beside it (``compose.places``).

    Returns:
        ``("fits", None)``, ``("refused", diagnostic)``, ``("crash", diagnostic)``
        or ``("hang", diagnostic)``.
    """
    with tempfile.NamedTemporaryFile("w", suffix=".mlir") as f:
        f.write(module)
        f.flush()
        try:
            done = subprocess.run(
                [
                    str(Path(aie_config.aiecc_path()).with_name("aie-opt")),
                    "--pass-pipeline="
                    + _FIT_PIPELINE.format(placer=placer, streams=str(streams).lower()),
                    f.name,
                    "-o",
                    "/dev/null",
                ],
                capture_output=True,
                text=True,
                timeout=seconds,
            )
        except subprocess.TimeoutExpired:
            return "hang", f"aie-opt ran past {seconds:g} s placing it under {placer}"
    if done.returncode == 0:
        return "fits", None
    crashed = done.returncode < 0 or "Stack dump" in done.stderr
    if crashed:
        return "crash", done.stderr[-4000:]
    # A refusal's error leads its diagnostic; the op dump after it can run long.
    start = done.stderr.find(first_error(done.stderr))
    return "refused", done.stderr[max(start, 0) :][:4000]


@dataclasses.dataclass
class Entry:
    """One failure signature: where it was first seen and whether it holds."""

    signature: str
    kind: str
    device: str
    toolchain: str
    first_seen: str
    context: str
    diagnostic: str
    repro: str | None = None
    status: str = "open"
    fixed_by: str | None = None
    issue: str | None = None
    # The repro was placed loading its configurations as control packets.
    streams: bool = False


class Ledger:
    """The failures tuning has hit, one JSON line per signature in ``directory/ledger.jsonl``, each repro beside it by hash."""

    def __init__(self, directory: Path = LEDGER):
        self.directory = Path(directory)
        self.path = self.directory / "ledger.jsonl"

    def entries(self) -> list[Entry]:
        if not self.path.exists():
            return []
        return [
            Entry(**json.loads(line)) for line in self.path.read_text().splitlines()
        ]

    @contextlib.contextmanager
    def _locked(self) -> Iterator[None]:
        """Hold the ledger against another process's read-modify-write while entered."""
        self.directory.mkdir(parents=True, exist_ok=True)
        with open(self.directory / "ledger.lock", "a+") as f:
            fcntl.flock(f.fileno(), fcntl.LOCK_EX)
            yield

    def _write(self, entries: list[Entry]) -> None:
        text = "".join(json.dumps(dataclasses.asdict(e)) + "\n" for e in entries)
        write(self.path, text)

    def record(
        self,
        kind: Kind,
        device: str,
        diagnostic: str,
        context: str,
        module: str | None = None,
        streams: bool = False,
    ) -> Entry:
        """Return the entry for this failure, added if its signature is new; a fixed one seen again is reopened.

        Args:
            kind: What failed.
            device: The device it failed on.
            diagnostic: The failure's text, its signature's source.
            context: What was being built.
            module: The composed module that reproduces it, kept beside the
                ledger.
            streams: ``module`` was placed loading its configurations as
                control packets (``place``), as its recheck replays it: an
                entry of its own beside one placed plainly.

        Returns:
            The entry, new or seen before.
        """
        sig = signature(kind, diagnostic)
        with self._locked():
            entries = self.entries()
            for entry in entries:
                if (
                    entry.signature == sig
                    and entry.device == device
                    and entry.streams == streams
                ):
                    if entry.status != "open":
                        entry.status, entry.fixed_by = "open", None
                        self._write(entries)
                    return entry
            repro = None
            if module is not None:
                data = gzip.compress(module.encode())
                repro = hashlib.sha256(data).hexdigest()[:16] + ".mlir.gz"
                (self.directory / repro).write_bytes(data)
            entry = Entry(
                signature=sig,
                kind=kind.value,
                device=device,
                toolchain=toolchain(),
                first_seen=datetime.date.today().isoformat(),
                context=context,
                diagnostic=diagnostic[-2000:],
                repro=repro,
                streams=streams,
            )
            entries.append(entry)
            self._write(entries)
            return entry

    def refused(
        self, kind: Kind, device: str, diagnostic: str, context: str, profile: Profile
    ) -> Entry:
        """Return the entry for ``context`` failing under ``profile`` (``record``), the profile saved beside the ledger as its repro.

        Saved under ``profiles/`` by its contents' hash, which the entry's
        context names; where it does not save (an operator ``CATALOG`` does
        not name), the entry says why.

        Args:
            kind: What failed.
            device: The device it failed on.
            diagnostic: The failure's text, its signature's source.
            context: What was being built.
            profile: The profile it was built under.
        """
        try:
            text = profile.dumps()
        except ValueError as e:  # an operator the catalog does not name
            return self.record(
                kind, device, diagnostic, f"{context}, profile not saved: {e}"
            )
        name = f"profiles/{hashlib.sha256(text.encode()).hexdigest()[:16]}.json"
        write(self.directory / name, text)
        return self.record(kind, device, diagnostic, f"{context}, profile {name}")

    def recheck(self) -> list[tuple[Entry, str]]:
        """Place each open compiler-side entry's repro again with the current toolchain; one that now places or is refused cleanly is marked fixed by it.

        Returns each rechecked entry and its outcome.
        """
        out = []
        with self._locked():
            entries = self.entries()
            for entry in entries:
                if entry.status != "open" or entry.repro is None:
                    continue
                if entry.kind not in (Kind.CRASH.value, Kind.BUILD.value):
                    continue
                path = self.directory / entry.repro
                verdict, _ = place(
                    gzip.decompress(path.read_bytes()).decode(), streams=entry.streams
                )
                if verdict not in ("crash", "hang") and entry.kind == Kind.CRASH.value:
                    entry.status, entry.fixed_by = "fixed", toolchain()
                out.append((entry, verdict))
            self._write(entries)
        return out


def main() -> None:
    """List the ledger's entries, or recheck its compiler-side ones."""
    p = argparse.ArgumentParser(description="Failures tuning has hit")
    p.add_argument("--ledger", type=Path, default=LEDGER)
    p.add_argument("--recheck", action="store_true")
    args = p.parse_args()
    ledger = Ledger(args.ledger)
    if args.recheck:
        for entry, outcome in ledger.recheck():
            print(f"{entry.status:6s} {outcome:22s} {entry.signature}")
        return
    for entry in ledger.entries():
        fixed = f" (fixed by {entry.fixed_by})" if entry.fixed_by else ""
        print(f"{entry.status:6s} {entry.device:6s} {entry.signature}{fixed}")
        print(
            f"       first {entry.first_seen} with {entry.toolchain}: {entry.context}"
        )


if __name__ == "__main__":
    main()
