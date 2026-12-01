# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""A device's cost model beyond its steps' times (``iron.tune.costmodel``).

Its prior, its fit to samples, and its file.
"""

import hashlib
import inspect
from pathlib import Path

import pytest
from aie.utils.compile import NPU_CACHE_HOME

from iron.tune.costmodel import PRIOR, SEEDS, CostModel
from iron.tune.ddr import Ceiling


def test_a_model_without_samples_predicts_by_its_prior():
    features = {"switches": 10, "switch_cores": 40, "packed_steps": 5}
    assert CostModel().predict(features) == pytest.approx(
        10 * PRIOR["switches"] + 40 * PRIOR["switch_cores"]
    )


def test_samples_pull_the_terms_from_the_prior_to_what_was_measured():
    model = CostModel()
    for n in range(1, 30):
        change = {"switches": -n, "switch_cores": -8 * n, "packed_steps": 3 * n}
        model.add(change, -n * 60.0 - 8 * n * 4.0 + 3 * n * 2.0)
    assert model.terms["switches"] < PRIOR["switches"] * 2
    predicted = model.predict(
        {"switches": -10, "switch_cores": -80, "packed_steps": 30}
    )
    assert predicted == pytest.approx(-10 * 60.0 - 80 * 4.0 + 30 * 2.0, rel=0.1)


def test_a_model_round_trips_through_its_file(tmp_path):
    model = CostModel()
    model.add({"switches": -4, "switch_cores": -20, "packed_steps": 8}, -300.0)
    model.save("npu2", tmp_path)
    loaded = CostModel.load("npu2", tmp_path)
    assert loaded == model
    assert not (SEEDS / "npu3.json").exists()
    assert CostModel.load("npu3", tmp_path) is None


def test_a_models_ddr_rates_round_trip_by_part_and_power_mode(tmp_path):
    ceiling = Ceiling(1800.0, {2: 4.02, 16: 2.99}, {256: 3.1}, {1: 3.9})
    model = CostModel()
    model.ddr["NPU Strix Halo"] = {"turbo": ceiling.as_json()}
    model.save("npu2", tmp_path)
    loaded = CostModel.load("npu2", tmp_path)
    assert loaded == model
    assert Ceiling.from_json(loaded.ddr["NPU Strix Halo"]["turbo"]) == ceiling
    assert "default" not in loaded.ddr["NPU Strix Halo"]


def test_a_refit_is_kept_in_the_cache_and_the_packaged_seed_is_untouched(tmp_path):
    seed = SEEDS / "npu2.json"
    before = hashlib.sha256(seed.read_bytes()).hexdigest()
    packaged = CostModel.load("npu2", tmp_path)
    assert packaged is not None and packaged == CostModel.load("npu2", SEEDS)
    refit = CostModel(packaged.terms, list(packaged.samples), packaged.prior)
    refit.add({"switches": -4, "switch_cores": -20, "packed_steps": 8}, -300.0)
    assert refit.save("npu2", tmp_path) == tmp_path / "npu2.json"
    assert CostModel.load("npu2", tmp_path) == refit
    assert hashlib.sha256(seed.read_bytes()).hexdigest() == before
    default = inspect.signature(CostModel.save).parameters["directory"].default
    assert default == Path(NPU_CACHE_HOME) / "iron" / "costs"


def test_a_calibrated_model_is_pulled_toward_its_measured_switch():
    model = CostModel.calibrated(40.0, 3.0)
    assert model.predict({"switches": 2, "switch_cores": 10}) == pytest.approx(110.0)
    model.add({"switches": -1, "switch_cores": -1, "packed_steps": 0}, -43.0)
    assert model.terms["switches"] == pytest.approx(40.0, rel=0.2)


def test_samples_saved_keep_what_another_saved_meanwhile(tmp_path):
    """A search's samples saved (``CostModel.saved``) onto the file as it is now: another search's sample and the DDR curves saved meanwhile stay, and its own are added after them."""
    other = CostModel()
    other.add({"switches": -2, "switch_cores": -8}, -90.0)
    other.ddr["NPU Strix Halo"] = {"turbo": {"mhz": 1800.0}}
    other.save("npu3", tmp_path)
    mine = CostModel()
    mine.add({"switches": -4, "switch_cores": -20, "packed_steps": 8}, -300.0)
    saved = CostModel.saved("npu3", mine.samples, tmp_path)
    loaded = CostModel.load("npu3", tmp_path)
    assert loaded == saved
    assert loaded.samples == [*other.samples, *mine.samples]
    assert loaded.ddr == other.ddr
