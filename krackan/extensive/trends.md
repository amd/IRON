# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu2-AXPY-size_8388608-num_aie_columns_8-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 10.13 µs | 12.26 µs | ⚪ +20.97% |
| `Clamp` | `npu2-Clamp-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 2.47 µs | 11.98 µs | ⚪ +385.04% |
| `DepthwiseConv1d` | `npu2-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_8` | `Latency MAD` | 1.85 µs | 2.74 µs | ⚪ +47.52% |
| `ElementwiseAdd` | `npu2-ElementwiseAdd-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 9.18 µs | 11.60 µs | ⚪ +26.42% |
| `Emit` | `npu2-Emit-eight_carried` | `Latency MAD` | 3.13 µs | 2.66 µs | ⚪ -15.07% |
| `GELU` | `npu2-GELU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 5.04 µs | 2.02 µs | ⚪ -59.85% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Latency MAD` | 10.83 µs | 47.68 µs | ⚪ +340.20% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 55.88 µs | 30.46 µs | ⚪ -45.50% |
| `GEMV` | `npu2-GEMV-M_1536-K_12288-num_aie_columns_8-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 11.11 µs | 2.47 µs | ⚪ -77.77% |
| `GEMV` | `npu2-GEMV-M_2048-K_8192-num_aie_columns_8-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 5.60 µs | 3.13 µs | ⚪ -44.05% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 4.33 µs | 9.96 µs | ⚪ +130.22% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 3.42 µs | 4.02 µs | ⚪ +17.74% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 2.86 µs | 1.93 µs | ⚪ -32.31% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 4.78 µs | 2.84 µs | ⚪ -40.65% |
| `Limbs` | `npu2-Limbs-rows_4096-line_320-num_aie_columns_8` | `Latency MAD` | 8.31 µs | 5.55 µs | ⚪ -33.22% |
| `Log` | `npu2-Log-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 4.93 µs | 2.51 µs | ⚪ -49.14% |
| `MHA` | `npu2-MHA-num_heads_1-seq_len_16384-num_pipelines_8` | `Latency MAD` | 81.21 µs | 56.99 µs | ⚪ -29.83% |
| `MHA` | `npu2-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_8` | `Latency MAD` | 73.29 µs | 104.71 µs | ⚪ +42.86% |
| `Magnitude` | `npu2-Magnitude-rows_4096-width_640-num_aie_columns_8` | `Latency MAD` | 0.85 µs | 0.98 µs | ⚪ +14.55% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 7.18 µs | 1.12 µs | ⚪ -84.38% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 5.15 µs | 1.58 µs | ⚪ -69.29% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 2.32 µs | 6.38 µs | ⚪ +175.17% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 2.22 µs | 3.58 µs | ⚪ +61.18% |
| `ReLU` | `npu2-ReLU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 2.71 µs | 2.89 µs | ⚪ +6.50% |
| `Resample` | `npu2-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 29.15 µs | 16.99 µs | ⚪ -41.71% |
| `ResampleTaps` | `npu2-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 24.17 µs | 1.18 µs | ⚪ -95.11% |
| `RoPE` | `npu2-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 1.51 µs | 5.14 µs | ⚪ +240.70% |
| `RowwiseAdd` | `npu2-RowwiseAdd-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 11.38 µs | 6.44 µs | ⚪ -43.40% |
| `RowwiseMul` | `npu2-RowwiseMul-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 5.61 µs | 8.04 µs | ⚪ +43.43% |
| `Sample` | `npu2-Sample-llama` | `Latency MAD` | 6.72 µs | 2.40 µs | ⚪ -64.23% |
| `SelectiveScan` | `npu2-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 6.44 µs | 10.19 µs | ⚪ +58.16% |
| `SiLU` | `npu2-SiLU-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 3.44 µs | 4.07 µs | ⚪ +18.19% |
| `Sigmoid` | `npu2-Sigmoid-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 4.04 µs | 2.14 µs | ⚪ -46.97% |
| `Softmax` | `npu2-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 1.44 µs | 3.09 µs | ⚪ +114.99% |
| `Tanh` | `npu2-Tanh-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 1.10 µs | 4.41 µs | ⚪ +300.00% |
| `flm.DequantBFP` | `npu2-flm.DequantBFP-K_6144-N_1536` | `Latency MAD` | 14.37 µs | 3.19 µs | ⚪ -77.82% |
| `flm.LMHead` | `npu2-flm.LMHead-dim_1536-vocab_262144-softcap_30.0` | `Latency MAD` | 28.33 µs | 35.43 µs | ⚪ +25.05% |
| `flm/gemm` | `npu2-M_1024-K_1536-N_6144-epilogue_none-rounding_conv_even` | `Latency MAD` | 2.14 µs | 1.67 µs | ⚪ -21.78% |
| `flm/gemm` | `npu2-M_1024-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 4.74 µs | 3.95 µs | ⚪ -16.78% |
| `flm/gemm` | `npu2-M_2048-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 40.80 µs | 17.06 µs | ⚪ -58.18% |
| `flm/layer` | `gemma4_e2b-global-700` | `Latency MAD` | 15.92 µs | 13.60 µs | ⚪ -14.57% |
| `flm/layer` | `gemma4_e2b-swa-700` | `Latency MAD` | 14.43 µs | 9.84 µs | ⚪ -31.80% |
| `flm/prefill_attn` | `kind_attn-L_begin_0-L_end_512-max_l_1024-num_kv_heads_1` | `Latency MAD` | 3.03 µs | 8.79 µs | ⚪ +189.94% |
| `flm/prefill_attn` | `kind_swa-L_begin_512-L_end_1024-max_l_2048-num_kv_heads_1` | `Latency MAD` | 4.95 µs | 4.38 µs | ⚪ -11.54% |
| `mha_prefill_lxl` | `separate-core-causal-defaults` | `Latency MAD` | 68.45 µs | 72.69 µs | ⚪ +6.20% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 78.01 µs | 18.44 µs | ⚪ -76.36% |
| `mha_prefill_lxl` | `separate-core-unmasked-defaults` | `Latency MAD` | 88.55 µs | 47.51 µs | ⚪ -46.35% |
| `mha_prefill_lxl` | `separate-projected-causal-defaults` | `Latency MAD` | 79.60 µs | 492.45 µs | ⚪ +518.69% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 54.17 µs | 59.66 µs | ⚪ +10.13% |
| `mha_prefill_lxl` | `separate-projected-unmasked-defaults` | `Latency MAD` | 63.82 µs | 95.34 µs | ⚪ +49.40% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 71.14 µs | 82.30 µs | ⚪ +15.68% |
| `mha_prefill_lxl` | `single-core-causal-profile` | `Latency` | 6168.07 µs | 5263.85 µs | 🟢 -14.66% |
| `mha_prefill_lxl` | `single-core-causal-profile` | `Latency MAD` | 11.82 µs | 3.90 µs | ⚪ -66.98% |
| `mha_prefill_lxl` | `single-core-unmasked-defaults` | `Latency MAD` | 2.74 µs | 13.90 µs | ⚪ +407.15% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency` | 4722.08 µs | 5986.87 µs | 🔴 +26.78% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency MAD` | 4.05 µs | 10.60 µs | ⚪ +161.78% |
| `mha_prefill_lxl` | `single-projected-causal-defaults` | `Latency` | 5448.80 µs | 6321.01 µs | 🔴 +16.01% |
| `mha_prefill_lxl` | `single-projected-causal-defaults` | `Latency MAD` | 18.03 µs | 8.02 µs | ⚪ -55.54% |
| `mha_prefill_lxl` | `single-projected-causal-profile` | `Latency MAD` | 5.65 µs | 4.72 µs | ⚪ -16.41% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency` | 5812.02 µs | 4696.37 µs | 🟢 -19.20% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency MAD` | 201.36 µs | 9.16 µs | ⚪ -95.45% |
| `mha_prefill_lxl` | `single-projected-unmasked-profile` | `Latency MAD` | 3.76 µs | 4.84 µs | ⚪ +28.63% |

