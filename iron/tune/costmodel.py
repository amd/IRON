# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""What a version pays beyond its steps' own standalone times, per device.

A configuration switch's fixed cost, its cost per core of the group switched into,
what a step pays running inside a packed configuration rather than alone, and on an
xclbin per step each dispatch's (a packing's steps in a row run as one).

Every end-to-end check of a packing adds a sample (how its features and its
time beyond its steps moved), and the terms are refitted, pulled toward
their prior by ``PRIOR_WEIGHT`` samples' worth so a few samples cannot throw
them far. A tune writes its refit to ``<device>.json`` under the NPU cache
(``NPU_CACHE_HOME/iron/costs``), so one device's tunes bootstrap the next;
``costs/<device>.json`` beside this module seeds a device without one.

Beside the terms, the device's DDR rates per part and power mode, as ``ddr.py``
measures them: the bytes a host stream moves a core cycle, against how many
run at once and an object's size.
"""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Mapping, Sequence
from pathlib import Path

import numpy as np
from aie.utils.compile import NPU_CACHE_HOME

from .measure import write

FEATURES = ("switches", "switch_cores", "packed_steps", "dispatches")
# npu2 (Strix Halo, turbo): a 1-core design alternated with designs of 1 to
# 8 cores cost 40 to 68 us a switch more than each run alone; an xclbin
# chain's dispatch cost 123 us (Strix Halo).
PRIOR = {
    "switches": 37.0,
    "switch_cores": 7.0,
    "packed_steps": 0.0,
    "dispatches": 123.0,
}
PRIOR_WEIGHT = 3.0
SEEDS = Path(__file__).with_name("costs")
REFITS = Path(NPU_CACHE_HOME) / "iron" / "costs"


@dataclasses.dataclass
class CostModel:
    """The terms, in us per unit of each feature, and the samples they were fitted to.

    Each a change in features and the change in time it came with.
    """

    terms: dict[str, float] = dataclasses.field(default_factory=lambda: dict(PRIOR))
    samples: list[tuple[dict[str, float], float]] = dataclasses.field(
        default_factory=list
    )
    # What the terms are pulled toward: PRIOR, or a device's measured switch.
    prior: dict[str, float] = dataclasses.field(default_factory=lambda: dict(PRIOR))
    # Per part (xrt-smi's platform name) and power mode, ddr.py's curves
    # (``Ceiling``'s fields), as measured.
    ddr: dict[str, dict[str, dict]] = dataclasses.field(default_factory=dict)

    @classmethod
    def calibrated(cls, fixed_us: float, per_core_us: float) -> CostModel:
        """Return a model without samples whose prior is a measured switch's cost (``measure.switch_cost``)."""
        prior = {**PRIOR, "switches": fixed_us, "switch_cores": per_core_us}
        return cls(terms=dict(prior), prior=prior)

    def predict(self, features: Mapping[str, float]) -> float:
        """Return the time, in us, ``features`` add beyond the steps' own."""
        return sum(self.terms[f] * features.get(f, 0.0) for f in FEATURES)

    def add(self, change: Mapping[str, float], extra_us: float) -> None:
        """Add a sample, ``change`` in features coming with ``extra_us`` of time beyond the steps' own, and refit."""
        self.samples.append(
            ({f: float(change.get(f, 0.0)) for f in FEATURES}, extra_us)
        )
        x = np.array([[s[f] for f in FEATURES] for s, _ in self.samples])
        y = np.array([t for _, t in self.samples])
        prior = np.array([self.prior[f] for f in FEATURES])
        # The prior weighs as PRIOR_WEIGHT samples of each feature's mean size.
        ridge = PRIOR_WEIGHT * np.diag(np.maximum((x**2).mean(axis=0), 1.0))
        fitted = np.linalg.solve(x.T @ x + ridge, x.T @ y + ridge @ prior)
        self.terms = {f: float(v) for f, v in zip(FEATURES, fitted)}

    @classmethod
    def load(cls, device: str, directory: Path = REFITS) -> CostModel | None:
        """Return ``device``'s refit in ``directory``, else its packaged seed, else None."""
        path = Path(directory) / f"{device}.json"
        if not path.exists():
            path = SEEDS / f"{device}.json"
        if not path.exists():
            return None
        data = json.loads(path.read_text())
        return cls(
            terms=data["terms"],
            samples=[(dict(s["change"]), s["extra_us"]) for s in data["samples"]],
            prior=data["prior"],
            ddr=data.get("ddr", {}),
        )

    @classmethod
    def saved(
        cls,
        device: str,
        samples: Sequence[tuple[Mapping[str, float], float]],
        directory: Path = REFITS,
    ) -> CostModel:
        """Return ``device``'s model as ``directory`` holds it now (``load``), ``samples`` added, saved back.

        Read again first, so what was saved meanwhile stays: another
        search's samples, or the DDR curves ``ddr.py`` measured.
        """
        model = cls.load(device, directory) or cls()
        for change, extra_us in samples:
            model.add(change, extra_us)
        model.save(device, directory)
        return model

    def save(self, device: str, directory: Path = REFITS) -> Path:
        """Write ``device``'s model to ``directory``; return its path."""
        path = Path(directory) / f"{device}.json"
        samples = [{"change": c, "extra_us": t} for c, t in self.samples]
        data = {
            "terms": self.terms,
            "prior": self.prior,
            "samples": samples,
            "ddr": self.ddr,
        }
        write(path, json.dumps(data, indent=1) + "\n")
        return path
