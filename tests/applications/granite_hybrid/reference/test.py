# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Granite 4.0-H 1B's graph against Hugging Face's GraniteMoeHybrid in float32 over the same random weights at a toy shape.

Its logits recorded in ``goldens/``, device-free: the shared decoder's
tests (``Decoder``), whose prompts span several of the toy's 64-row
chunks, so the Mamba2 layers' states carry across chunk boundaries and
into decode steps. This package ships the dense sizes only, so the toy
has no experts.
"""

import dataclasses
import json
import subprocess
import sys

import numpy as np
import pytest

from iron.applications.granite_hybrid.model import GraniteHybrid, GraniteHybridConfig
from iron.tests.support.llama_reference import Decoder

#: Granite 4.0-H 1B's proportions at toy size: three Mamba2 layers of two
#: groups and one attention layer without RoPE, a shared MLP and Granite's
#: scalars; its head untied, as Granite's toy, so the logits are not the
#: embedding of the last token.
TOY = GraniteHybridConfig(
    vocab_size=1024,
    hidden_size=512,
    num_hidden_layers=4,
    num_attention_heads=8,
    num_key_value_heads=2,
    intermediate_size=256,
    max_seq_len=256,
    prefill_chunk=64,
    attention_multiplier=0.0625,
    residual_multiplier=0.22,
    embedding_multiplier=12.0,
    logits_scaling=8.0,
    tie_word_embeddings=False,
    layer_types=("mamba", "attention", "mamba", "mamba"),
    position_embedding_type="nope",
    shared_intermediate_size=512,
    num_local_experts=0,
    num_experts_per_tok=2,
    mamba_n_heads=16,
    mamba_d_head=64,
    mamba_d_state=64,
    mamba_n_groups=2,
)


@pytest.fixture(scope="module")
def golden(golden):
    """Return the toy's golden, its weights first redrawn in place where the shared draw would leave a layer inert.

    The time steps and decays as Mamba2 initializes them, so a state lasts
    many positions; and the convolution's bias ten times the draw's, at its
    taps' scale.
    """

    def recorded(name, build, config, weights):
        rng = np.random.default_rng(0)
        for layer in weights.model.layers:
            if "mamba" in vars(layer):
                m, H = layer.mamba, config.mamba_n_heads
                # Through float32: ml_dtypes 0.7 rounds float64 to bfloat16 directly, 0.6 through it.
                m.A_log[:] = np.log(rng.uniform(1, 16, H)).astype(np.float32)
                dt = np.exp(rng.uniform(np.log(1e-3), np.log(1e-1), H))
                m.dt_bias[:] = (dt + np.log(-np.expm1(-dt))).astype(np.float32)
                m.conv1d.bias[:] *= 10
        return golden(name, build, config, weights)

    return recorded


class TestGraniteHybridDense(Decoder):
    """Granite 4.0-H 1B's kind: no experts, the shared MLP alone."""

    model, config, model_type, name = GraniteHybrid, TOY, "granitemoehybrid", "dense"
    recorded = dict(prefill_chunk=256, mamba_n_heads=64)
    json = {"mamba_expand": 2}
    # No router to tie; at seed 32 bf16 leaves float32 at step 5.
    seed = 2

    @classmethod
    def names(cls):
        c = cls.config
        E, D = c.hidden_size, c.head_dim
        S = c.shared_intermediate_size
        H, N = c.mamba_n_heads, c.mamba_d_state
        d_inner = H * c.mamba_d_head
        channels = d_inner + 2 * c.mamba_n_groups * N
        out = {
            "model.embed_tokens.weight": (c.vocab_size, E),
            "model.norm.weight": (E,),
            "lm_head.weight": (c.vocab_size, E),
        }
        for i in range(c.num_hidden_layers):
            p = f"model.layers.{i}"
            out |= {
                f"{p}.input_layernorm.weight": (E,),
                f"{p}.post_attention_layernorm.weight": (E,),
                f"{p}.shared_mlp.input_linear.weight": (2 * S, E),
                f"{p}.shared_mlp.output_linear.weight": (E, S),
            }
            if c.attends(i):
                Q, KV = c.num_attention_heads * D, c.num_key_value_heads * D
                out |= {
                    f"{p}.self_attn.q_proj.weight": (Q, E),
                    f"{p}.self_attn.k_proj.weight": (KV, E),
                    f"{p}.self_attn.v_proj.weight": (KV, E),
                    f"{p}.self_attn.o_proj.weight": (E, Q),
                }
            else:
                m = f"{p}.mamba"
                out |= {
                    f"{m}.in_proj.weight": (d_inner + channels + H, E),
                    f"{m}.conv1d.weight": (channels, 1, c.mamba_d_conv),
                    f"{m}.conv1d.bias": (channels,),
                    f"{m}.dt_bias": (H,),
                    f"{m}.A_log": (H,),
                    f"{m}.D": (H,),
                    f"{m}.norm.weight": (d_inner,),
                    f"{m}.out_proj.weight": (E, d_inner),
                }
        return out

    @pytest.mark.parametrize("position,start", [(0, 0), (64, 64), (70, 64), (100, 100)])
    def test_forget_restarts_from_a_valid_recurrent_state(self, cpu, position, start):
        """A non-boundary forget must not decode from the later state."""
        model = self.host(cpu.config, cpu.weights)
        tokens = np.random.default_rng(3).integers(0, cpu.config.vocab_size, 101)
        model.logits(tokens[:100])
        model.forget(position)
        assert model.session._seen.size == start
        resumed = model.logits(tokens[: position + 1])
        model.forget(0)
        if start:
            model.logits(tokens[:start])
        scratch = model.logits(tokens[: position + 1])
        np.testing.assert_array_equal(resumed, scratch)


def test_model_cli_help():
    result = subprocess.run(
        [sys.executable, "-m", "iron.applications.granite_hybrid.model", "--help"],
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    assert "GraniteHybrid on the NPU" in result.stdout
    assert "--random-weights" in result.stdout
    assert "path" in result.stdout


def test_a_config_without_rope_reads_back_from_its_json(tmp_path):
    (tmp_path / "config.json").write_text(json.dumps(TOY.to_json()))
    assert GraniteHybridConfig.from_checkpoint(tmp_path).to_json() == TOY.to_json()


def test_a_rope_config_without_rope_theta_takes_transformers_default(tmp_path):
    config = TOY.to_json() | {"position_embedding_type": "rope"}
    (tmp_path / "config.json").write_text(json.dumps(config))
    assert GraniteHybridConfig.from_checkpoint(tmp_path).rope_theta == 10000.0


def test_layer_types_short_of_the_layers_are_refused():
    with pytest.raises(ValueError, match="3 layer_types for 4 layers"):
        dataclasses.replace(TOY, layer_types=TOY.layer_types[:3])


def test_a_config_with_experts_is_refused():
    with pytest.raises(ValueError, match="num_local_experts 4"):
        dataclasses.replace(TOY, num_local_experts=4)
