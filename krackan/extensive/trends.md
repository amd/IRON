# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `Clamp` | `npu2-Clamp-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 4.61 µs | 2.57 µs | ⚪ -44.19% |
| `Copy` | `npu2-Copy-bench_flat_4mi` | `Latency MAD` | 2.31 µs | 1.87 µs | ⚪ -19.04% |
| `DepthwiseConv1d` | `npu2-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_8` | `Latency MAD` | 1.31 µs | 7.23 µs | ⚪ +450.91% |
| `ElementwiseAdd` | `npu2-ElementwiseAdd-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 8.37 µs | 13.84 µs | ⚪ +65.28% |
| `ElementwiseMul` | `npu2-ElementwiseMul-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 3.26 µs | 8.07 µs | ⚪ +147.37% |
| `GELU` | `npu2-GELU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 0.69 µs | 9.51 µs | ⚪ +1286.01% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Bandwidth` | 11.72 GB/s | 10.04 GB/s | 🔴 -14.32% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Latency` | 2952.12 µs | 3445.44 µs | 🔴 +16.71% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Latency MAD` | 23.61 µs | 6.74 µs | ⚪ -71.46% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Throughput` | 6546.94 GOP/s | 5609.55 GOP/s | 🔴 -14.32% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 24.70 µs | 26.15 µs | ⚪ +5.88% |
| `GEMV` | `npu2-GEMV-M_1536-K_12288-num_aie_columns_8-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 10.29 µs | 4.65 µs | ⚪ -54.77% |
| `GEMV` | `npu2-GEMV-M_2048-K_8192-num_aie_columns_8-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 11.39 µs | 2.82 µs | ⚪ -75.27% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 2.08 µs | 15.50 µs | ⚪ +643.95% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 2.88 µs | 9.53 µs | ⚪ +230.87% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 5.43 µs | 6.52 µs | ⚪ +20.12% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 4.22 µs | 5.30 µs | ⚪ +25.50% |
| `Limbs` | `npu2-Limbs-rows_4096-line_320-num_aie_columns_8` | `Latency MAD` | 6.93 µs | 2.37 µs | ⚪ -65.76% |
| `Log` | `npu2-Log-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 17.87 µs | 8.48 µs | ⚪ -52.55% |
| `MHA` | `npu2-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_8` | `Latency MAD` | 77.86 µs | 112.58 µs | ⚪ +44.58% |
| `Magnitude` | `npu2-Magnitude-rows_4096-width_640-num_aie_columns_8` | `Latency MAD` | 1.48 µs | 5.15 µs | ⚪ +248.53% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 1.49 µs | 5.82 µs | ⚪ +290.83% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Bandwidth` | 0.74 GB/s | 0.66 GB/s | 🔴 -10.69% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency` | 69.48 µs | 77.80 µs | 🔴 +11.97% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 2.55 µs | 1.98 µs | ⚪ -22.33% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 4.08 µs | 3.81 µs | ⚪ -6.62% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 1.46 µs | 4.86 µs | ⚪ +233.30% |
| `ReLU` | `npu2-ReLU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 4.05 µs | 2.70 µs | ⚪ -33.25% |
| `Resample` | `npu2-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 8.59 µs | 26.35 µs | ⚪ +206.76% |
| `ResampleTaps` | `npu2-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 3.61 µs | 1.16 µs | ⚪ -67.97% |
| `RoPE` | `npu2-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 1.81 µs | 2.64 µs | ⚪ +45.64% |
| `RowwiseAdd` | `npu2-RowwiseAdd-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 4.28 µs | 5.46 µs | ⚪ +27.63% |
| `RowwiseMul` | `npu2-RowwiseMul-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 3.14 µs | 9.02 µs | ⚪ +187.17% |
| `Sample` | `npu2-Sample-llama` | `Latency MAD` | 3.43 µs | 3.95 µs | ⚪ +15.07% |
| `SelectiveScan` | `npu2-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 10.25 µs | 5.05 µs | ⚪ -50.71% |
| `SiLU` | `npu2-SiLU-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 3.23 µs | 2.41 µs | ⚪ -25.26% |
| `Sigmoid` | `npu2-Sigmoid-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 1.21 µs | 2.05 µs | ⚪ +69.76% |
| `Softmax` | `npu2-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 1.49 µs | 7.33 µs | ⚪ +391.23% |
| `Tanh` | `npu2-Tanh-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.63 µs | 2.95 µs | ⚪ -18.64% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Bandwidth` | 4.76 GB/s | 4.18 GB/s | 🔴 -12.17% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Latency` | 440.48 µs | 501.49 µs | 🔴 +13.85% |
| `flm.DequantBFP` | `npu2-flm.DequantBFP-K_6144-N_1536` | `Latency MAD` | 10.04 µs | 5.74 µs | ⚪ -42.82% |
| `flm/gemm` | `M_1024-K_1536-N_6144-epilogue_none` | `Latency MAD` | 2.06 µs | 2.42 µs | ⚪ +17.78% |
| `flm/gemm` | `npu2-M_1024-K_1536-N_6144-epilogue_none-rounding_conv_even` | `Latency MAD` | 10.66 µs | 3.06 µs | ⚪ -71.29% |
| `flm/gemm` | `npu2-M_2048-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 14.08 µs | 6.18 µs | ⚪ -56.10% |
| `flm/layer` | `gemma4_e2b-global-700` | `Latency MAD` | 9.39 µs | 2.95 µs | ⚪ -68.63% |
| `flm/prefill_attn` | `kind_attn-L_begin_0-L_end_512-max_l_1024-num_kv_heads_1` | `Latency MAD` | 7.47 µs | 4.68 µs | ⚪ -37.33% |
| `flm/prefill_attn` | `kind_swa-L_begin_512-L_end_1024-max_l_2048-num_kv_heads_1` | `Latency MAD` | 2.94 µs | 10.44 µs | ⚪ +254.92% |
| `mha_prefill_lxl` | `separate-core-causal-defaults` | `Latency MAD` | 76.41 µs | 135.80 µs | ⚪ +77.73% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 69.53 µs | 170.82 µs | ⚪ +145.69% |
| `mha_prefill_lxl` | `separate-core-unmasked-defaults` | `Latency MAD` | 21.12 µs | 52.30 µs | ⚪ +147.70% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 135.95 µs | 35.16 µs | ⚪ -74.14% |
| `mha_prefill_lxl` | `separate-projected-causal-defaults` | `Latency MAD` | 59.85 µs | 37.24 µs | ⚪ -37.77% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 42.96 µs | 20.30 µs | ⚪ -52.73% |
| `mha_prefill_lxl` | `separate-projected-unmasked-defaults` | `Latency MAD` | 37.10 µs | 29.05 µs | ⚪ -21.70% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 294.21 µs | 99.28 µs | ⚪ -66.25% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency` | 4208.96 µs | 5996.28 µs | 🔴 +42.46% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency MAD` | 1.57 µs | 1.17 µs | ⚪ -25.57% |
| `mha_prefill_lxl` | `single-core-causal-profile` | `Latency MAD` | 6.99 µs | 1069.21 µs | ⚪ +15189.71% |
| `mha_prefill_lxl` | `single-core-unmasked-defaults` | `Latency MAD` | 3.20 µs | 1.81 µs | ⚪ -43.53% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency` | 4721.10 µs | 5995.69 µs | 🔴 +27.00% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency MAD` | 4.82 µs | 2.90 µs | ⚪ -39.82% |
| `mha_prefill_lxl` | `single-projected-causal-defaults` | `Latency MAD` | 5.00 µs | 1.61 µs | ⚪ -67.77% |
| `mha_prefill_lxl` | `single-projected-causal-profile` | `Latency MAD` | 38.17 µs | 360.43 µs | ⚪ +844.31% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency` | 5631.41 µs | 4697.96 µs | 🟢 -16.58% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency MAD` | 364.44 µs | 4.35 µs | ⚪ -98.81% |
| `mha_prefill_lxl` | `single-projected-unmasked-profile` | `Latency MAD` | 5.61 µs | 6.36 µs | ⚪ +13.50% |

