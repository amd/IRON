# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu2-AXPY-size_8388608-num_aie_columns_8-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 3.61 µs | 6.06 µs | ⚪ +68.09% |
| `Clamp` | `npu2-Clamp-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 2.38 µs | 4.86 µs | ⚪ +104.59% |
| `Copy` | `npu2-Copy-bench_flat_4mi` | `Latency MAD` | 2.00 µs | 5.07 µs | ⚪ +153.16% |
| `DepthwiseConv1d` | `npu2-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_8` | `Latency` | 67.06 µs | 70.91 µs | 🔴 +5.74% |
| `ElementwiseAdd` | `npu2-ElementwiseAdd-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 4.28 µs | 3.33 µs | ⚪ -22.12% |
| `ElementwiseMul` | `npu2-ElementwiseMul-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 7.88 µs | 2.29 µs | ⚪ -70.88% |
| `Emit` | `npu2-Emit-eight_carried` | `Latency MAD` | 4.97 µs | 2.13 µs | ⚪ -57.15% |
| `GELU` | `npu2-GELU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 5.53 µs | 2.85 µs | ⚪ -48.45% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Latency MAD` | 19.32 µs | 1293.21 µs | ⚪ +6593.13% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Bandwidth` | 6.95 GB/s | 12.81 GB/s | 🟢 +84.36% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency` | 3621.90 µs | 1964.57 µs | 🟢 -45.76% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 78.94 µs | 5.36 µs | ⚪ -93.22% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Throughput` | 4743.34 GOP/s | 8744.86 GOP/s | 🟢 +84.36% |
| `GEMV` | `npu2-GEMV-M_1536-K_12288-num_aie_columns_8-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 16.27 µs | 11.43 µs | ⚪ -29.77% |
| `GEMV` | `npu2-GEMV-M_2048-K_8192-num_aie_columns_8-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 6.05 µs | 11.36 µs | ⚪ +87.73% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 8.74 µs | 1.36 µs | ⚪ -84.40% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 1.33 µs | 6.40 µs | ⚪ +382.26% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 8.31 µs | 2.95 µs | ⚪ -64.55% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 9.70 µs | 3.95 µs | ⚪ -59.32% |
| `Limbs` | `npu2-Limbs-rows_4096-line_320-num_aie_columns_8` | `Latency MAD` | 11.20 µs | 5.10 µs | ⚪ -54.47% |
| `Log` | `npu2-Log-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.22 µs | 2.24 µs | ⚪ -30.34% |
| `MHA` | `npu2-MHA-num_heads_1-seq_len_16384-num_pipelines_8` | `Latency MAD` | 58.66 µs | 46.18 µs | ⚪ -21.27% |
| `MHA` | `npu2-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_8` | `Latency MAD` | 145.57 µs | 115.27 µs | ⚪ -20.82% |
| `Magnitude` | `npu2-Magnitude-rows_4096-width_640-num_aie_columns_8` | `Latency MAD` | 1.40 µs | 3.46 µs | ⚪ +146.81% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 1.90 µs | 6.92 µs | ⚪ +263.46% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 2.75 µs | 5.15 µs | ⚪ +87.24% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 2.54 µs | 6.12 µs | ⚪ +141.00% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 8.77 µs | 4.97 µs | ⚪ -43.32% |
| `ReLU` | `npu2-ReLU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 1.53 µs | 3.55 µs | ⚪ +132.69% |
| `Resample` | `npu2-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 11.13 µs | 26.62 µs | ⚪ +139.08% |
| `ResampleTaps` | `npu2-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 0.87 µs | 3.85 µs | ⚪ +344.28% |
| `RoPE` | `npu2-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 3.17 µs | 7.71 µs | ⚪ +143.28% |
| `RowwiseAdd` | `npu2-RowwiseAdd-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 3.53 µs | 4.53 µs | ⚪ +28.39% |
| `RowwiseMul` | `npu2-RowwiseMul-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 6.23 µs | 3.79 µs | ⚪ -39.15% |
| `Sample` | `npu2-Sample-llama` | `Latency MAD` | 0.85 µs | 1.93 µs | ⚪ +127.82% |
| `SelectiveScan` | `npu2-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 5.54 µs | 19.98 µs | ⚪ +260.74% |
| `SiLU` | `npu2-SiLU-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 5.04 µs | 3.81 µs | ⚪ -24.36% |
| `Sigmoid` | `npu2-Sigmoid-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 1.89 µs | 3.40 µs | ⚪ +79.35% |
| `Softmax` | `npu2-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 0.92 µs | 1.69 µs | ⚪ +84.23% |
| `flm.DequantBFP` | `npu2-flm.DequantBFP-K_6144-N_1536` | `Latency MAD` | 14.08 µs | 16.81 µs | ⚪ +19.43% |
| `flm.LMHead` | `npu2-flm.LMHead-dim_1536-vocab_262144-softcap_30.0` | `Latency MAD` | 22.60 µs | 19.44 µs | ⚪ -13.98% |
| `flm/gemm` | `M_1024-K_1536-N_6144-epilogue_none` | `Latency MAD` | 0.73 µs | 2.62 µs | ⚪ +258.17% |
| `flm/gemm` | `npu2-M_1024-K_1536-N_6144-epilogue_none-rounding_conv_even` | `Latency MAD` | 2.10 µs | 2.47 µs | ⚪ +17.65% |
| `flm/gemm` | `npu2-M_1024-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 5.55 µs | 5.17 µs | ⚪ -6.77% |
| `flm/gemm` | `npu2-M_2048-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 5.46 µs | 11.54 µs | ⚪ +111.48% |
| `flm/layer` | `gemma4_e2b-global-700` | `Latency MAD` | 2.57 µs | 5.99 µs | ⚪ +132.94% |
| `flm/layer` | `gemma4_e2b-swa-700` | `Latency MAD` | 3.98 µs | 2.58 µs | ⚪ -35.12% |
| `flm/prefill_attn` | `kind_attn-L_begin_0-L_end_512-max_l_1024-num_kv_heads_1` | `Latency MAD` | 6.40 µs | 15.85 µs | ⚪ +147.77% |
| `flm/prefill_attn` | `kind_swa-L_begin_512-L_end_1024-max_l_2048-num_kv_heads_1` | `Latency MAD` | 3.96 µs | 2.25 µs | ⚪ -43.04% |
| `mha_prefill_lxl` | `separate-core-causal-defaults` | `Latency MAD` | 25.15 µs | 60.21 µs | ⚪ +139.42% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 321.63 µs | 76.18 µs | ⚪ -76.32% |
| `mha_prefill_lxl` | `separate-core-unmasked-defaults` | `Latency MAD` | 29.58 µs | 141.72 µs | ⚪ +379.06% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 68.88 µs | 65.09 µs | ⚪ -5.50% |
| `mha_prefill_lxl` | `separate-projected-causal-defaults` | `Latency MAD` | 184.37 µs | 41.42 µs | ⚪ -77.53% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 51.64 µs | 84.21 µs | ⚪ +63.07% |
| `mha_prefill_lxl` | `separate-projected-unmasked-defaults` | `Latency MAD` | 52.88 µs | 34.52 µs | ⚪ -34.72% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 77.00 µs | 43.89 µs | ⚪ -43.00% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency` | 4240.64 µs | 5132.83 µs | 🔴 +21.04% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency MAD` | 42.36 µs | 3.97 µs | ⚪ -90.63% |
| `mha_prefill_lxl` | `single-core-causal-profile` | `Latency MAD` | 421.20 µs | 387.21 µs | ⚪ -8.07% |
| `mha_prefill_lxl` | `single-core-unmasked-defaults` | `Latency` | 3530.12 µs | 4996.07 µs | 🔴 +41.53% |
| `mha_prefill_lxl` | `single-core-unmasked-defaults` | `Latency MAD` | 2.66 µs | 1.54 µs | ⚪ -42.00% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency` | 5601.55 µs | 4725.03 µs | 🟢 -15.65% |
| `mha_prefill_lxl` | `single-projected-causal-defaults` | `Latency MAD` | 490.07 µs | 630.85 µs | ⚪ +28.73% |
| `mha_prefill_lxl` | `single-projected-causal-profile` | `Latency MAD` | 8.39 µs | 7.93 µs | ⚪ -5.49% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency` | 5597.81 µs | 4701.27 µs | 🟢 -16.02% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency MAD` | 400.46 µs | 4.72 µs | ⚪ -98.82% |
| `mha_prefill_lxl` | `single-projected-unmasked-profile` | `Latency MAD` | 8.80 µs | 33.09 µs | ⚪ +275.92% |

