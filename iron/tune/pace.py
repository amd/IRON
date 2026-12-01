# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""How long a search takes over each kind of edit, per device.

Each edit a search handles is recorded with its kind and the seconds it
took, of them the seconds it waited on builds and spent timing on the
device (``measure.Spent``), one JSON line each under
``NPU_CACHE_HOME/iron/pace/<device>.jsonl``, so one device's tunes size the
next (``cli.dry_run``); ``pace/<device>.jsonl`` beside this module seeds a
device without one.
"""

from __future__ import annotations

import dataclasses
import json
import statistics
from pathlib import Path

from aie.utils.compile import NPU_CACHE_HOME

SEEDS = Path(__file__).with_name("pace")
RECORDS = Path(NPU_CACHE_HOME) / "iron" / "pace"


@dataclasses.dataclass(frozen=True)
class Paced:
    """One edit a search handled.

    Attributes:
        kind: What it edits (``search.kind_of``).
        steps: The steps it touches (``Edit.touches``).
        wall_s: Its seconds, from taking it up to the next edit's.
        plan_s: Of them, the seconds counted fitting it and telling whether
            it builds what its base builds (``measure.Spent``).
        build_s: Of them, the seconds counted waiting on builds.
        timing_s: Of them, the seconds counted loading, checking and timing
            on the device; none where it was refused before it was timed.
    """

    kind: str
    steps: int
    wall_s: float
    plan_s: float
    build_s: float
    timing_s: float


@dataclasses.dataclass(frozen=True)
class Expected:
    """What an edit of one kind takes, from the records like it.

    Attributes:
        wall_s: Its mean seconds.
        plan_s: Of them, the mean counted fitting.
        build_s: Of them, the mean counted on builds.
        timing_s: Of them, the mean counted timing.
        timed: The share of them timed on the device, the rest refused
            before (at fit, say).
        alike: Which records it is from: ``"kind and steps"``, ``"kind"``,
            or ``"every kind"`` where none is of its kind.
    """

    wall_s: float
    plan_s: float
    build_s: float
    timing_s: float
    timed: float
    alike: str


@dataclasses.dataclass
class Pace:
    """What a search took over each kind of edit on one device.

    Attributes:
        device: The device's name.
        records: Each edit handled, oldest first.
        seeded: Whether ``records`` are the seed beside this module, none
            recorded on this host yet.
    """

    device: str
    records: list[Paced] = dataclasses.field(default_factory=list)
    seeded: bool = False

    @classmethod
    def load(cls, device: str, root: Path = RECORDS) -> Pace:
        """Return what ``root`` holds for ``device``, else its seed, else nothing."""
        for path, seeded in (
            (root / f"{device}.jsonl", False),
            (SEEDS / f"{device}.jsonl", True),
        ):
            if path.exists():
                records = [
                    Paced(**json.loads(line))
                    for line in path.read_text().splitlines()
                    if line
                ]
                return cls(device, records, seeded)
        return cls(device)

    def add(self, paced: Paced, root: Path = RECORDS) -> None:
        """Add ``paced``, appending it to ``root``'s file for the device."""
        self.records.append(paced)
        root.mkdir(parents=True, exist_ok=True)
        with open(root / f"{self.device}.jsonl", "a") as f:
            f.write(json.dumps(dataclasses.asdict(paced)) + "\n")

    def expected(self, kind: str, steps: int) -> Expected | None:
        """Return what an edit of ``kind`` over ``steps`` steps takes, from the records most like it; None where there is none.

        From the records of its kind and steps, else of its kind, else every
        record: a kind's edits over more steps are refused at fit more often
        (a region whose steps take more cores than the array has), so the
        records alike in both say most.
        """
        for alike, records in (
            (
                "kind and steps",
                [r for r in self.records if (r.kind, r.steps) == (kind, steps)],
            ),
            ("kind", [r for r in self.records if r.kind == kind]),
            ("every kind", self.records),
        ):
            if records:
                return Expected(
                    statistics.fmean(r.wall_s for r in records),
                    statistics.fmean(r.plan_s for r in records),
                    statistics.fmean(r.build_s for r in records),
                    statistics.fmean(r.timing_s for r in records),
                    sum(r.timing_s > 0 for r in records) / len(records),
                    alike,
                )
        return None
