# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu2-AXPY-size_8388608-num_aie_columns_8-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 11.94 µs | 2.04 µs | ⚪ -82.89% |
| `Clamp` | `npu2-Clamp-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 7.12 µs | 4.61 µs | ⚪ -35.23% |
| `Copy` | `npu2-Copy-bench_flat_4mi` | `Latency MAD` | 8.89 µs | 2.31 µs | ⚪ -74.03% |
| `DepthwiseConv1d` | `npu2-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_8` | `Latency MAD` | 4.66 µs | 1.31 µs | ⚪ -71.82% |
| `ElementwiseAdd` | `npu2-ElementwiseAdd-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 6.75 µs | 8.37 µs | ⚪ +24.06% |
| `ElementwiseMul` | `npu2-ElementwiseMul-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 8.93 µs | 3.26 µs | ⚪ -63.48% |
| `Emit` | `npu2-Emit-eight_carried` | `Latency MAD` | 5.30 µs | 4.17 µs | ⚪ -21.38% |
| `GELU` | `npu2-GELU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 5.01 µs | 0.69 µs | ⚪ -86.32% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Bandwidth` | 10.66 GB/s | 11.72 GB/s | 🟢 +9.99% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Latency` | 3246.91 µs | 2952.12 µs | 🟢 -9.08% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Latency MAD` | 13.93 µs | 23.61 µs | ⚪ +69.53% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Throughput` | 5952.55 GOP/s | 6546.94 GOP/s | 🟢 +9.99% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 7.95 µs | 24.70 µs | ⚪ +210.74% |
| `GEMV` | `npu2-GEMV-M_1536-K_12288-num_aie_columns_8-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 1.16 µs | 10.29 µs | ⚪ +789.28% |
| `GEMV` | `npu2-GEMV-M_2048-K_8192-num_aie_columns_8-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 2.32 µs | 11.39 µs | ⚪ +390.92% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 1.29 µs | 2.08 µs | ⚪ +61.24% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 6.06 µs | 2.88 µs | ⚪ -52.48% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 3.36 µs | 5.43 µs | ⚪ +61.64% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 1.03 µs | 4.22 µs | ⚪ +309.25% |
| `Limbs` | `npu2-Limbs-rows_4096-line_320-num_aie_columns_8` | `Latency MAD` | 6.07 µs | 6.93 µs | ⚪ +14.30% |
| `Log` | `npu2-Log-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 25.84 µs | 17.87 µs | ⚪ -30.84% |
| `MHA` | `npu2-MHA-num_heads_1-seq_len_16384-num_pipelines_8` | `Latency MAD` | 111.51 µs | 88.10 µs | ⚪ -20.99% |
| `MHA` | `npu2-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_8` | `Latency MAD` | 48.99 µs | 77.86 µs | ⚪ +58.95% |
| `Magnitude` | `npu2-Magnitude-rows_4096-width_640-num_aie_columns_8` | `Latency MAD` | 4.65 µs | 1.48 µs | ⚪ -68.22% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 1.40 µs | 1.49 µs | ⚪ +6.06% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Bandwidth` | 0.68 GB/s | 0.74 GB/s | 🟢 +8.22% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency` | 75.19 µs | 69.48 µs | 🟢 -7.59% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 1.59 µs | 2.55 µs | ⚪ +60.81% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 3.16 µs | 4.08 µs | ⚪ +28.97% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 9.53 µs | 1.46 µs | ⚪ -84.71% |
| `ReLU` | `npu2-ReLU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 2.99 µs | 4.05 µs | ⚪ +35.74% |
| `Resample` | `npu2-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 16.29 µs | 8.59 µs | ⚪ -47.25% |
| `ResampleTaps` | `npu2-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 21.70 µs | 3.61 µs | ⚪ -83.35% |
| `RoPE` | `npu2-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 1.64 µs | 1.81 µs | ⚪ +10.65% |
| `RowwiseAdd` | `npu2-RowwiseAdd-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 10.73 µs | 4.28 µs | ⚪ -60.13% |
| `RowwiseMul` | `npu2-RowwiseMul-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 8.30 µs | 3.14 µs | ⚪ -62.15% |
| `Sample` | `npu2-Sample-llama` | `Latency MAD` | 0.72 µs | 3.43 µs | ⚪ +378.86% |
| `SelectiveScan` | `npu2-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 14.06 µs | 10.25 µs | ⚪ -27.08% |
| `SiLU` | `npu2-SiLU-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 5.97 µs | 3.23 µs | ⚪ -45.85% |
| `Sigmoid` | `npu2-Sigmoid-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 1.93 µs | 1.21 µs | ⚪ -37.41% |
| `Softmax` | `npu2-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 0.81 µs | 1.49 µs | ⚪ +83.87% |
| `flm.DequantBFP` | `npu2-flm.DequantBFP-K_6144-N_1536` | `Latency MAD` | 2.81 µs | 10.04 µs | ⚪ +257.30% |
| `flm/gemm` | `M_1024-K_1536-N_6144-epilogue_none` | `Latency MAD` | 19.91 µs | 2.06 µs | ⚪ -89.66% |
| `flm/gemm` | `npu2-M_1024-K_1536-N_6144-epilogue_none-rounding_conv_even` | `Latency MAD` | 6.15 µs | 10.66 µs | ⚪ +73.43% |
| `flm/gemm` | `npu2-M_1024-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 4.41 µs | 7.75 µs | ⚪ +75.50% |
| `flm/gemm` | `npu2-M_2048-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 8.13 µs | 14.08 µs | ⚪ +73.31% |
| `flm/layer` | `gemma4_e2b-global-700` | `Latency MAD` | 12.63 µs | 9.39 µs | ⚪ -25.63% |
| `flm/layer` | `gemma4_e2b-swa-700` | `Latency MAD` | 2.15 µs | 3.87 µs | ⚪ +79.74% |
| `flm/prefill_attn` | `kind_attn-L_begin_0-L_end_512-max_l_1024-num_kv_heads_1` | `Latency MAD` | 10.70 µs | 7.47 µs | ⚪ -30.12% |
| `flm/prefill_attn` | `kind_swa-L_begin_512-L_end_1024-max_l_2048-num_kv_heads_1` | `Latency MAD` | 6.50 µs | 2.94 µs | ⚪ -54.76% |
| `mha_prefill_lxl` | `separate-core-causal-defaults` | `Latency MAD` | 41.64 µs | 76.41 µs | ⚪ +83.50% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 173.88 µs | 69.53 µs | ⚪ -60.01% |
| `mha_prefill_lxl` | `separate-core-unmasked-defaults` | `Latency MAD` | 156.12 µs | 21.12 µs | ⚪ -86.47% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 37.22 µs | 135.95 µs | ⚪ +265.27% |
| `mha_prefill_lxl` | `separate-projected-causal-defaults` | `Latency MAD` | 36.67 µs | 59.85 µs | ⚪ +63.20% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 30.07 µs | 42.96 µs | ⚪ +42.85% |
| `mha_prefill_lxl` | `separate-projected-unmasked-defaults` | `Latency MAD` | 376.18 µs | 37.10 µs | ⚪ -90.14% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency` | 5583.30 µs | 4208.96 µs | 🟢 -24.62% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency MAD` | 412.36 µs | 1.57 µs | ⚪ -99.62% |
| `mha_prefill_lxl` | `single-core-causal-profile` | `Latency MAD` | 3.13 µs | 6.99 µs | ⚪ +123.67% |
| `mha_prefill_lxl` | `single-core-unmasked-defaults` | `Latency MAD` | 354.80 µs | 3.20 µs | ⚪ -99.10% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency MAD` | 6.23 µs | 4.82 µs | ⚪ -22.60% |
| `mha_prefill_lxl` | `single-projected-causal-defaults` | `Latency MAD` | 508.16 µs | 5.00 µs | ⚪ -99.02% |
| `mha_prefill_lxl` | `single-projected-causal-profile` | `Latency MAD` | 8.92 µs | 38.17 µs | ⚪ +328.09% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency` | 4702.40 µs | 5631.41 µs | 🔴 +19.76% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency MAD` | 5.88 µs | 364.44 µs | ⚪ +6102.75% |
| `mha_prefill_lxl` | `single-projected-unmasked-profile` | `Latency MAD` | 585.95 µs | 5.61 µs | ⚪ -99.04% |

