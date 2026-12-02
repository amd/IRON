# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""How long a search takes over each kind of edit, per device.

Each edit a search handles is recorded with its kind and the seconds it
took, of them the seconds it waited on builds and spent timing on the
device (``measure.Spent``), one JSON line each under
``NPU_CACHE_HOME/iron/pace/<device>.jsonl``, so one device's tunes size the
next (``cli.dry_run``); ``pace/<device>.jsonl`` beside this module seeds a
device without one. Each line carries its format: ``FORMAT``, or 1 from
before a record named its graph (read as no graph's); a line of another,
or of none, is skipped.
"""

from __future__ import annotations

import dataclasses
import json
import logging
import statistics
from pathlib import Path

from aie.utils.compile import NPU_CACHE_HOME

SEEDS = Path(__file__).with_name("pace")
RECORDS = Path(NPU_CACHE_HOME) / "iron" / "pace"
FORMAT = 2

logger = logging.getLogger(__name__)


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
        graph: The graph whose calls it edits (``Recording.name``, several
            joined by ``/``); empty in a record of format 1, from before
            graphs were named.
    """

    kind: str
    steps: int
    wall_s: float
    plan_s: float
    build_s: float
    timing_s: float
    graph: str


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
        alike: Which records it is from: ``"graph, kind and steps"``,
            ``"graph and kind"``, ``"kind and steps"``, ``"kind"``, or
            ``"every kind"`` where none is of its kind.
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
        """Return what ``root`` holds for ``device``, else its seed, else nothing.

        A line of ``FORMAT`` or of format 1 (no graph's) is read; any other,
        or one that is no JSON (a write cut short), is skipped, and the count
        skipped logged. A file holding none read is as no file.
        """
        for path, seeded in (
            (root / f"{device}.jsonl", False),
            (SEEDS / f"{device}.jsonl", True),
        ):
            if not path.exists():
                continue
            texts = [text for text in path.read_text().splitlines() if text]
            lines = []
            for text in texts:
                try:
                    lines.append(json.loads(text))
                except json.JSONDecodeError:
                    continue
            records = [
                Paced(
                    **{k: v for k, v in {"graph": "", **line}.items() if k != "format"}
                )
                for line in lines
                if line.get("format") in (1, FORMAT)
            ]
            if len(records) < len(texts):
                logger.warning(
                    "pace: skipped %d of %d lines in %s, no record of format 1 or %d",
                    len(texts) - len(records),
                    len(texts),
                    path,
                    FORMAT,
                )
            if records:
                return cls(device, records, seeded)
        return cls(device)

    def add(self, paced: Paced, root: Path = RECORDS) -> None:
        """Add ``paced``, appending it to ``root``'s file for the device."""
        self.records.append(paced)
        root.mkdir(parents=True, exist_ok=True)
        with open(root / f"{self.device}.jsonl", "a") as f:
            f.write(json.dumps({"format": FORMAT, **dataclasses.asdict(paced)}) + "\n")

    def expected(self, kind: str, steps: int, graph: str) -> Expected | None:
        """Return what an edit of ``kind`` over ``steps`` steps of ``graph``'s calls takes, from the records most like it; None where there is none.

        From the records of its graph, kind and steps, else its graph and
        kind, else its kind and steps, else its kind, else every record: a
        kind's edits over more steps are refused at fit more often (a region
        whose steps take more cores than the array has), and a graph's own
        designs take what they take to build and time, so the records alike
        in all three say most.
        """
        for alike, records in (
            (
                "graph, kind and steps",
                [
                    r
                    for r in self.records
                    if (r.graph, r.kind, r.steps) == (graph, kind, steps)
                ],
            ),
            (
                "graph and kind",
                [r for r in self.records if (r.graph, r.kind) == (graph, kind)],
            ),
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
