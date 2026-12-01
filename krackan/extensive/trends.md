# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu2-AXPY-size_8388608-num_aie_columns_8-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 8.56 µs | 2.13 µs | ⚪ -75.07% |
| `Clamp` | `npu2-Clamp-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 4.00 µs | 2.33 µs | ⚪ -41.60% |
| `Copy` | `npu2-Copy-bench_flat_4mi` | `Latency MAD` | 2.79 µs | 4.04 µs | ⚪ +44.45% |
| `DepthwiseConv1d` | `npu2-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_8` | `Latency MAD` | 1.44 µs | 1.54 µs | ⚪ +6.99% |
| `ElementwiseAdd` | `npu2-ElementwiseAdd-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 6.43 µs | 2.38 µs | ⚪ -62.98% |
| `ElementwiseMul` | `npu2-ElementwiseMul-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 6.14 µs | 5.29 µs | ⚪ -13.86% |
| `Emit` | `npu2-Emit-eight_carried` | `Latency MAD` | 4.11 µs | 5.63 µs | ⚪ +36.78% |
| `GELU` | `npu2-GELU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 5.70 µs | 5.19 µs | ⚪ -8.87% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Bandwidth` | 10.69 GB/s | 10.09 GB/s | 🔴 -5.61% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Latency` | 3236.80 µs | 3429.28 µs | 🔴 +5.95% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Latency MAD` | 5.97 µs | 8.66 µs | ⚪ +45.15% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Throughput` | 5971.12 GOP/s | 5635.98 GOP/s | 🔴 -5.61% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 18.98 µs | 43.88 µs | ⚪ +131.16% |
| `GEMV` | `npu2-GEMV-M_1536-K_12288-num_aie_columns_8-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 8.12 µs | 1.14 µs | ⚪ -85.93% |
| `GEMV` | `npu2-GEMV-M_2048-K_8192-num_aie_columns_8-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 3.38 µs | 2.60 µs | ⚪ -22.85% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 6.06 µs | 4.33 µs | ⚪ -28.47% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 5.46 µs | 9.00 µs | ⚪ +64.86% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 7.68 µs | 5.78 µs | ⚪ -24.76% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 2.39 µs | 3.00 µs | ⚪ +25.31% |
| `Limbs` | `npu2-Limbs-rows_4096-line_320-num_aie_columns_8` | `Latency MAD` | 9.05 µs | 6.39 µs | ⚪ -29.38% |
| `Log` | `npu2-Log-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 27.51 µs | 25.41 µs | ⚪ -7.63% |
| `MHA` | `npu2-MHA-num_heads_1-seq_len_16384-num_pipelines_8` | `Latency MAD` | 78.75 µs | 41.52 µs | ⚪ -47.27% |
| `MHA` | `npu2-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_8` | `Latency MAD` | 114.35 µs | 80.85 µs | ⚪ -29.29% |
| `Magnitude` | `npu2-Magnitude-rows_4096-width_640-num_aie_columns_8` | `Latency MAD` | 7.03 µs | 1.55 µs | ⚪ -77.99% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 2.80 µs | 2.25 µs | ⚪ -19.82% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 9.00 µs | 1.76 µs | ⚪ -80.41% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 4.37 µs | 5.31 µs | ⚪ +21.45% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 2.55 µs | 4.17 µs | ⚪ +63.66% |
| `ReLU` | `npu2-ReLU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 2.91 µs | 3.10 µs | ⚪ +6.53% |
| `Resample` | `npu2-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 12.38 µs | 22.20 µs | ⚪ +79.35% |
| `ResampleTaps` | `npu2-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 0.74 µs | 2.22 µs | ⚪ +199.66% |
| `RoPE` | `npu2-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 2.51 µs | 1.90 µs | ⚪ -24.29% |
| `RowwiseAdd` | `npu2-RowwiseAdd-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 3.18 µs | 4.33 µs | ⚪ +36.27% |
| `RowwiseMul` | `npu2-RowwiseMul-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 9.20 µs | 4.86 µs | ⚪ -47.17% |
| `Sample` | `npu2-Sample-llama` | `Latency MAD` | 1.49 µs | 2.53 µs | ⚪ +69.70% |
| `SelectiveScan` | `npu2-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 4.78 µs | 11.95 µs | ⚪ +150.09% |
| `SiLU` | `npu2-SiLU-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 6.25 µs | 5.64 µs | ⚪ -9.80% |
| `Sigmoid` | `npu2-Sigmoid-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 1.52 µs | 5.28 µs | ⚪ +246.98% |
| `Softmax` | `npu2-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 2.06 µs | 1.84 µs | ⚪ -10.93% |
| `Tanh` | `npu2-Tanh-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 2.89 µs | 1.75 µs | ⚪ -39.62% |
| `flm.DequantBFP` | `npu2-flm.DequantBFP-K_6144-N_1536` | `Latency MAD` | 15.25 µs | 5.33 µs | ⚪ -65.09% |
| `flm.LMHead` | `npu2-flm.LMHead-dim_1536-vocab_262144-softcap_30.0` | `Latency MAD` | 29.38 µs | 15.82 µs | ⚪ -46.14% |
| `flm/gemm` | `M_1024-K_1536-N_6144-epilogue_none` | `Latency MAD` | 10.05 µs | 2.05 µs | ⚪ -79.56% |
| `flm/gemm` | `npu2-M_1024-K_1536-N_6144-epilogue_none-rounding_conv_even` | `Latency MAD` | 8.47 µs | 1.77 µs | ⚪ -79.12% |
| `flm/gemm` | `npu2-M_1024-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 3.56 µs | 4.41 µs | ⚪ +23.89% |
| `flm/gemm` | `npu2-M_2048-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 13.18 µs | 11.38 µs | ⚪ -13.63% |
| `flm/layer` | `gemma4_e2b-global-700` | `Latency MAD` | 12.62 µs | 11.73 µs | ⚪ -7.06% |
| `flm/layer` | `gemma4_e2b-swa-700` | `Latency MAD` | 2.34 µs | 12.44 µs | ⚪ +430.56% |
| `flm/prefill_attn` | `kind_attn-L_begin_0-L_end_512-max_l_1024-num_kv_heads_1` | `Latency MAD` | 3.39 µs | 6.74 µs | ⚪ +98.63% |
| `flm/prefill_attn` | `kind_swa-L_begin_512-L_end_1024-max_l_2048-num_kv_heads_1` | `Latency MAD` | 5.69 µs | 15.32 µs | ⚪ +169.18% |
| `mha_prefill_lxl` | `separate-core-causal-defaults` | `Latency MAD` | 52.16 µs | 195.73 µs | ⚪ +275.25% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 20.59 µs | 63.68 µs | ⚪ +209.23% |
| `mha_prefill_lxl` | `separate-core-unmasked-defaults` | `Latency MAD` | 67.56 µs | 40.30 µs | ⚪ -40.36% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 35.08 µs | 54.93 µs | ⚪ +56.58% |
| `mha_prefill_lxl` | `separate-projected-causal-defaults` | `Latency MAD` | 57.12 µs | 76.25 µs | ⚪ +33.49% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 42.67 µs | 105.75 µs | ⚪ +147.83% |
| `mha_prefill_lxl` | `separate-projected-unmasked-defaults` | `Latency MAD` | 69.44 µs | 78.11 µs | ⚪ +12.48% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 29.77 µs | 63.89 µs | ⚪ +114.63% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency MAD` | 1.82 µs | 3.44 µs | ⚪ +88.97% |
| `mha_prefill_lxl` | `single-core-causal-profile` | `Latency MAD` | 8.92 µs | 7.77 µs | ⚪ -12.86% |
| `mha_prefill_lxl` | `single-core-unmasked-defaults` | `Latency MAD` | 2.58 µs | 1.59 µs | ⚪ -38.47% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency` | 4672.74 µs | 5992.18 µs | 🔴 +28.24% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency MAD` | 5.98 µs | 5.57 µs | ⚪ -6.72% |
| `mha_prefill_lxl` | `single-projected-causal-defaults` | `Latency MAD` | 2.51 µs | 9.81 µs | ⚪ +290.18% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency MAD` | 2.12 µs | 3.91 µs | ⚪ +84.45% |
| `mha_prefill_lxl` | `single-projected-unmasked-profile` | `Latency` | 6766.83 µs | 7656.31 µs | 🔴 +13.14% |
| `mha_prefill_lxl` | `single-projected-unmasked-profile` | `Latency MAD` | 5.41 µs | 24.61 µs | ⚪ +354.94% |

