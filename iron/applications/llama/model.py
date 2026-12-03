#!/usr/bin/env python3

# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Llama 3 on the shared decoder (``iron.lm``).

Llama 3's RoPE scaling and Llama 3.2 1B's shape. Run with
``python -m iron.applications.llama.model``.

Tunables are keyed by operator shape in ``profiles/<device>.json``, at
Llama 3.2 1B's: a decode step's and a 2048-row prompt chunk's.
"""

import dataclasses
from pathlib import Path

import numpy as np

from iron import Precision, lm
from iron.lm import CausalLM, DecoderConfig


@dataclasses.dataclass(frozen=True)
class Llama3RopeScaling:
    """Llama 3's RoPE frequency scaling (``"rope_type": "llama3"``).

    Llama 3.1 and later stretch a model trained at
    ``original_max_position_embeddings`` to a longer context by
    frequency, per the checkpoint's ``rope_scaling``.
    """

    factor: float
    low_freq_factor: float
    high_freq_factor: float
    original_max_position_embeddings: int
    rope_type: str = "llama3"

    def __call__(self, inv_freq: np.ndarray) -> np.ndarray:
        """``inv_freq`` (radians per position, per frequency), scaled."""
        original = self.original_max_position_embeddings
        wavelen = 2 * np.pi / inv_freq
        smooth = (original / wavelen - self.low_freq_factor) / (
            self.high_freq_factor - self.low_freq_factor
        )
        between = (1 - smooth) * inv_freq / self.factor + smooth * inv_freq
        return np.where(
            wavelen < original / self.high_freq_factor,
            inv_freq,
            np.where(
                wavelen > original / self.low_freq_factor,
                inv_freq / self.factor,
                between,
            ),
        )

    @classmethod
    def from_dict(cls, data: dict) -> "Llama3RopeScaling":
        """Build from ``data``, the checkpoint's own ``rope_scaling``.

        Every size's ``rope_type`` is ``"llama3"``.

        Raises:
            ValueError: Its ``rope_type`` is another.
        """
        if data.get("rope_type") != "llama3":
            raise ValueError(f"rope_scaling {data}: no RoPE table here builds it")
        return cls(**data)


@dataclasses.dataclass(frozen=True)
class LlamaConfig(DecoderConfig):
    """``DecoderConfig``, with Llama 3's own ``rope_scaling``.

    And every projection's ``precision``: ``HIGHEST`` (bf16 multiplies, f32
    sums) unless given. ``MEDIUM``'s bfp16 multiplies are lossy, an explicit
    opt-in: on npu2 the 1B prompt chunk takes 757 ms against HIGHEST's 2006,
    at KL mean 0.00141 against 0.00063.
    """

    rope_scaling: Llama3RopeScaling | None = dataclasses.field(
        default=None, metadata={"convert": Llama3RopeScaling.from_dict}
    )
    precision: Precision = lm.not_json(Precision.HIGHEST, kw_only=True)


class Llama(CausalLM):
    """Llama 3 on ``config``'s shape and a checkpoint's ``weights``."""

    config = LlamaConfig
    profile = Path(__file__).with_name("profiles")


if __name__ == "__main__":
    lm.main(Llama)
