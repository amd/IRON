# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""``python -m iron.tune`` end to end on the NPU, at SMALL's shape on a synthetic checkpoint.

Pre-flight, the priced seed, the search under a budget, the confirmation
against the seed, the battery and the report, as a model's tune runs them.
The checkpoint holds drawn weights and a word-level ``tokenizer.json`` over
the words of the prompt text the battery reads, so the battery runs on a
real prompt; SMALL's context is widened past one prompt chunk so that
prompt crosses one.
"""

import json

import numpy as np
import pytest
from ml_dtypes import bfloat16
from safetensors.numpy import save_file

from iron.applications.llama.model import Llama
from iron.lm.model import prompt_text
from iron.tests.support.llama_model import PROFILE, SMALL, shapes
from iron.tune.__main__ import main

# The models extra's: the checkpoint's tokenizer is written with it.
tokenizers = pytest.importorskip("tokenizers")

# About 7 to 12 minutes on the NPU: its 600 s budget and the battery.
pytestmark = [pytest.mark.supported_devices("npu2"), pytest.mark.extensive]


class Small(Llama):
    """Llama at ``SMALL``'s shape: a concrete ``Config``, so no config.json is read."""

    config = SMALL


def test_a_tune_of_the_small_model_writes_its_progress_start_and_report(tmp_path, npu2):
    """A budgeted tune from SMALL's test profile: it records where it began and what it kept, validates it on a real prompt, and reports each version's time against its seed."""
    checkpoint = tmp_path / "checkpoint"
    checkpoint.mkdir()
    rng = np.random.default_rng(0)
    save_file(
        {
            name: (rng.standard_normal(shape) * 0.05).astype(bfloat16)
            for name, shape in shapes(SMALL).items()
        },
        checkpoint / "model.safetensors",
    )
    split = tokenizers.pre_tokenizers.Whitespace()
    words = dict.fromkeys(w for w, _ in split.pre_tokenize_str(prompt_text(12000)))
    vocab = {"[UNK]": 0}
    vocab.update((w, k + 1) for k, w in enumerate(list(words)[: SMALL.vocab_size - 1]))
    tokenizer = tokenizers.Tokenizer(
        tokenizers.models.WordLevel(vocab, unk_token="[UNK]")
    )
    tokenizer.pre_tokenizer = split
    tokenizer.save(str(checkpoint / "tokenizer.json"))
    profiles = tmp_path / "profiles"
    profiles.mkdir()
    PROFILE.save(profiles / "npu2.json")
    main(
        "llama",
        Small,
        [
            "--checkpoint",
            str(checkpoint),
            "--config",
            "max_seq_len=4096",
            "--context",
            str(2 * SMALL.prefill_chunk),
            "--profiles",
            str(profiles),
            "--budget",
            "600",
        ],
    )
    assert (profiles / "npu2.found.json").exists()
    assert (profiles / "npu2.found.start.json").read_text() == PROFILE.dumps()
    report = json.loads((profiles / "npu2.report.json").read_text())
    assert report["start"] == "shipped"
    # Every kind tallied reached each stage no more often than the one before.
    tallied = report["edits by kind"]
    assert tallied
    for counts in tallied.values():
        reached = [
            counts.get(s, 0) for s in ("proposed", "tried", "fit", "priced", "gained")
        ]
        assert reached == sorted(reached, reverse=True), counts
    # What it kept beyond its start is held by the battery; nothing kept, none.
    assert ("validate" in report) == bool(report["added"] or report["dropped"])
