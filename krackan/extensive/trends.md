# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu2-AXPY-size_8388608-num_aie_columns_8-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 9.50 µs | 8.74 µs | ⚪ -8.02% |
| `Clamp` | `npu2-Clamp-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 4.07 µs | 7.50 µs | ⚪ +84.10% |
| `Copy` | `npu2-Copy-bench_flat_4mi` | `Latency MAD` | 8.95 µs | 6.63 µs | ⚪ -25.92% |
| `DepthwiseConv1d` | `npu2-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_8` | `Latency MAD` | 5.46 µs | 8.19 µs | ⚪ +50.13% |
| `ElementwiseAdd` | `npu2-ElementwiseAdd-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 9.31 µs | 2.90 µs | ⚪ -68.91% |
| `ElementwiseMul` | `npu2-ElementwiseMul-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 8.13 µs | 2.40 µs | ⚪ -70.49% |
| `Emit` | `npu2-Emit-eight_carried` | `Latency MAD` | 4.02 µs | 10.80 µs | ⚪ +168.50% |
| `GELU` | `npu2-GELU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 8.24 µs | 4.61 µs | ⚪ -44.04% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Latency MAD` | 40.38 µs | 417.88 µs | ⚪ +934.95% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Bandwidth` | 12.80 GB/s | 7.74 GB/s | 🔴 -39.57% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency` | 1965.59 µs | 3252.86 µs | 🔴 +65.49% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 300.45 µs | 24.70 µs | ⚪ -91.78% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Throughput` | 8740.29 GOP/s | 5281.46 GOP/s | 🔴 -39.57% |
| `GEMV` | `npu2-GEMV-M_1536-K_12288-num_aie_columns_8-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 1.35 µs | 14.28 µs | ⚪ +959.50% |
| `GEMV` | `npu2-GEMV-M_2048-K_8192-num_aie_columns_8-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 4.35 µs | 8.78 µs | ⚪ +101.73% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 3.88 µs | 3.04 µs | ⚪ -21.81% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 2.25 µs | 7.55 µs | ⚪ +235.01% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 3.71 µs | 3.42 µs | ⚪ -7.83% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.95 µs | 2.43 µs | ⚪ -38.33% |
| `Limbs` | `npu2-Limbs-rows_4096-line_320-num_aie_columns_8` | `Latency MAD` | 6.53 µs | 9.00 µs | ⚪ +37.79% |
| `Log` | `npu2-Log-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 23.01 µs | 19.73 µs | ⚪ -14.24% |
| `MHA` | `npu2-MHA-num_heads_1-seq_len_16384-num_pipelines_8` | `Latency MAD` | 37.25 µs | 39.72 µs | ⚪ +6.64% |
| `MHA` | `npu2-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_8` | `Latency MAD` | 86.75 µs | 80.87 µs | ⚪ -6.79% |
| `Magnitude` | `npu2-Magnitude-rows_4096-width_640-num_aie_columns_8` | `Latency MAD` | 1.20 µs | 5.13 µs | ⚪ +326.79% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Bandwidth` | 0.18 GB/s | 0.17 GB/s | 🔴 -9.02% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency` | 88.61 µs | 97.40 µs | 🔴 +9.92% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 1.18 µs | 1.50 µs | ⚪ +27.59% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Bandwidth` | 0.70 GB/s | 0.80 GB/s | 🟢 +14.17% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency` | 73.05 µs | 63.99 µs | 🟢 -12.41% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 2.82 µs | 1.19 µs | ⚪ -57.66% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 3.68 µs | 14.25 µs | ⚪ +287.66% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 2.32 µs | 3.82 µs | ⚪ +64.83% |
| `ReLU` | `npu2-ReLU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 5.73 µs | 3.82 µs | ⚪ -33.39% |
| `Resample` | `npu2-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 21.49 µs | 38.51 µs | ⚪ +79.19% |
| `ResampleTaps` | `npu2-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 16.53 µs | 23.80 µs | ⚪ +43.97% |
| `RoPE` | `npu2-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 2.44 µs | 1.80 µs | ⚪ -26.16% |
| `RowwiseAdd` | `npu2-RowwiseAdd-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 6.06 µs | 7.04 µs | ⚪ +16.21% |
| `RowwiseMul` | `npu2-RowwiseMul-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 6.46 µs | 5.46 µs | ⚪ -15.50% |
| `Sample` | `npu2-Sample-llama` | `Latency MAD` | 1.23 µs | 1.63 µs | ⚪ +32.13% |
| `SelectiveScan` | `npu2-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 3.92 µs | 7.74 µs | ⚪ +97.39% |
| `SiLU` | `npu2-SiLU-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 2.15 µs | 5.19 µs | ⚪ +140.89% |
| `Softmax` | `npu2-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 0.81 µs | 1.24 µs | ⚪ +53.17% |
| `Tanh` | `npu2-Tanh-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.47 µs | 5.12 µs | ⚪ +47.67% |
| `flm.DequantBFP` | `npu2-flm.DequantBFP-K_6144-N_1536` | `Latency MAD` | 5.88 µs | 9.25 µs | ⚪ +57.39% |
| `flm/gemm` | `M_1024-K_1536-N_6144-epilogue_none` | `Latency MAD` | 2.23 µs | 0.79 µs | ⚪ -64.72% |
| `flm/gemm` | `npu2-M_1024-K_1536-N_6144-epilogue_none-rounding_conv_even` | `Latency MAD` | 3.08 µs | 2.04 µs | ⚪ -33.58% |
| `flm/gemm` | `npu2-M_1024-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 2.60 µs | 3.84 µs | ⚪ +47.86% |
| `flm/gemm` | `npu2-M_2048-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 12.01 µs | 6.70 µs | ⚪ -44.18% |
| `flm/layer` | `gemma4_e2b-global-700` | `Latency MAD` | 2.75 µs | 10.51 µs | ⚪ +281.32% |
| `flm/layer` | `gemma4_e2b-swa-700` | `Latency MAD` | 19.71 µs | 2.56 µs | ⚪ -86.99% |
| `flm/prefill_attn` | `kind_attn-L_begin_0-L_end_512-max_l_1024-num_kv_heads_1` | `Latency MAD` | 10.10 µs | 4.19 µs | ⚪ -58.48% |
| `flm/prefill_attn` | `kind_swa-L_begin_512-L_end_1024-max_l_2048-num_kv_heads_1` | `Latency MAD` | 7.54 µs | 6.30 µs | ⚪ -16.48% |
| `mha_prefill_lxl` | `separate-core-causal-defaults` | `Latency MAD` | 43.61 µs | 69.83 µs | ⚪ +60.12% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 66.38 µs | 33.31 µs | ⚪ -49.81% |
| `mha_prefill_lxl` | `separate-core-unmasked-defaults` | `Latency MAD` | 125.29 µs | 141.76 µs | ⚪ +13.15% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 26.40 µs | 43.04 µs | ⚪ +63.07% |
| `mha_prefill_lxl` | `separate-projected-causal-defaults` | `Latency MAD` | 75.60 µs | 118.28 µs | ⚪ +56.45% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 219.74 µs | 83.61 µs | ⚪ -61.95% |
| `mha_prefill_lxl` | `separate-projected-unmasked-defaults` | `Latency MAD` | 298.28 µs | 84.30 µs | ⚪ -71.74% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 527.10 µs | 48.15 µs | ⚪ -90.87% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency` | 5903.81 µs | 4210.50 µs | 🟢 -28.68% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency MAD` | 39.13 µs | 1.93 µs | ⚪ -95.06% |
| `mha_prefill_lxl` | `single-core-causal-profile` | `Latency` | 6150.75 µs | 5259.76 µs | 🟢 -14.49% |
| `mha_prefill_lxl` | `single-core-causal-profile` | `Latency MAD` | 16.14 µs | 3.69 µs | ⚪ -77.16% |
| `mha_prefill_lxl` | `single-core-unmasked-defaults` | `Latency` | 4452.31 µs | 3586.16 µs | 🟢 -19.45% |
| `mha_prefill_lxl` | `single-core-unmasked-defaults` | `Latency MAD` | 2.89 µs | 56.42 µs | ⚪ +1855.17% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency` | 5641.96 µs | 4718.69 µs | 🟢 -16.36% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency MAD` | 4.82 µs | 3.11 µs | ⚪ -35.61% |
| `mha_prefill_lxl` | `single-projected-causal-defaults` | `Latency` | 6987.53 µs | 5797.02 µs | 🟢 -17.04% |
| `mha_prefill_lxl` | `single-projected-causal-defaults` | `Latency MAD` | 9.30 µs | 255.26 µs | ⚪ +2644.01% |
| `mha_prefill_lxl` | `single-projected-causal-profile` | `Latency MAD` | 4.39 µs | 8.16 µs | ⚪ +85.73% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency` | 4697.56 µs | 5587.32 µs | 🔴 +18.94% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency MAD` | 6.21 µs | 4.41 µs | ⚪ -28.90% |
| `mha_prefill_lxl` | `single-projected-unmasked-profile` | `Latency MAD` | 400.76 µs | 4.31 µs | ⚪ -98.93% |

