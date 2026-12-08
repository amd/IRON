# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu2-AXPY-size_8388608-num_aie_columns_8-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 2.69 µs | 7.53 µs | ⚪ +180.63% |
| `Clamp` | `npu2-Clamp-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 8.50 µs | 4.75 µs | ⚪ -44.09% |
| `Copy` | `npu2-Copy-bench_flat_4mi` | `Latency MAD` | 4.51 µs | 2.82 µs | ⚪ -37.55% |
| `DepthwiseConv1d` | `npu2-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_8` | `Latency MAD` | 2.90 µs | 2.40 µs | ⚪ -16.94% |
| `ElementwiseAdd` | `npu2-ElementwiseAdd-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 3.22 µs | 2.77 µs | ⚪ -13.84% |
| `ElementwiseMul` | `npu2-ElementwiseMul-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 2.29 µs | 2.83 µs | ⚪ +23.12% |
| `Emit` | `npu2-Emit-eight_carried` | `Latency MAD` | 3.35 µs | 2.66 µs | ⚪ -20.78% |
| `GELU` | `npu2-GELU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 1.68 µs | 2.00 µs | ⚪ +19.36% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Bandwidth` | 10.60 GB/s | 11.66 GB/s | 🟢 +9.98% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Latency` | 3262.99 µs | 2966.93 µs | 🟢 -9.07% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Latency MAD` | 49.23 µs | 7.07 µs | ⚪ -85.63% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Throughput` | 5923.20 GOP/s | 6514.26 GOP/s | 🟢 +9.98% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Bandwidth` | 12.87 GB/s | 7.13 GB/s | 🔴 -44.62% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency` | 1954.77 µs | 3529.74 µs | 🔴 +80.57% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 4.89 µs | 55.82 µs | ⚪ +1041.77% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Throughput` | 8788.69 GOP/s | 4867.18 GOP/s | 🔴 -44.62% |
| `GEMV` | `npu2-GEMV-M_1536-K_12288-num_aie_columns_8-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 13.06 µs | 7.40 µs | ⚪ -43.28% |
| `GEMV` | `npu2-GEMV-M_2048-K_8192-num_aie_columns_8-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 1.77 µs | 15.88 µs | ⚪ +798.19% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 2.40 µs | 7.98 µs | ⚪ +231.67% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 9.60 µs | 3.78 µs | ⚪ -60.67% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 7.02 µs | 3.70 µs | ⚪ -47.25% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.17 µs | 3.56 µs | ⚪ +12.33% |
| `Limbs` | `npu2-Limbs-rows_4096-line_320-num_aie_columns_8` | `Latency MAD` | 2.88 µs | 6.28 µs | ⚪ +118.24% |
| `Log` | `npu2-Log-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 30.55 µs | 1.77 µs | ⚪ -94.19% |
| `MHA` | `npu2-MHA-num_heads_1-seq_len_16384-num_pipelines_8` | `Latency MAD` | 58.40 µs | 49.06 µs | ⚪ -16.00% |
| `MHA` | `npu2-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_8` | `Latency MAD` | 173.85 µs | 188.96 µs | ⚪ +8.69% |
| `Magnitude` | `npu2-Magnitude-rows_4096-width_640-num_aie_columns_8` | `Latency MAD` | 3.98 µs | 9.07 µs | ⚪ +128.05% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Bandwidth` | 0.18 GB/s | 0.17 GB/s | 🔴 -7.20% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency` | 89.41 µs | 96.34 µs | 🔴 +7.75% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 2.56 µs | 2.01 µs | ⚪ -21.68% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Bandwidth` | 0.65 GB/s | 0.68 GB/s | 🟢 +5.78% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency` | 79.18 µs | 74.85 µs | 🟢 -5.47% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 1.83 µs | 1.57 µs | ⚪ -14.25% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 3.35 µs | 5.41 µs | ⚪ +61.51% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 4.72 µs | 1.58 µs | ⚪ -66.59% |
| `ReLU` | `npu2-ReLU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 9.44 µs | 2.49 µs | ⚪ -73.63% |
| `Resample` | `npu2-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 11.69 µs | 22.49 µs | ⚪ +92.38% |
| `ResampleTaps` | `npu2-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 1.61 µs | 1.48 µs | ⚪ -8.03% |
| `RoPE` | `npu2-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 1.78 µs | 1.26 µs | ⚪ -29.30% |
| `RowwiseAdd` | `npu2-RowwiseAdd-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 6.69 µs | 4.13 µs | ⚪ -38.33% |
| `RowwiseMul` | `npu2-RowwiseMul-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 11.74 µs | 10.64 µs | ⚪ -9.39% |
| `Sample` | `npu2-Sample-llama` | `Latency MAD` | 1.76 µs | 2.67 µs | ⚪ +51.40% |
| `SelectiveScan` | `npu2-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 10.94 µs | 6.86 µs | ⚪ -37.32% |
| `SiLU` | `npu2-SiLU-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 8.87 µs | 14.31 µs | ⚪ +61.33% |
| `Sigmoid` | `npu2-Sigmoid-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 7.86 µs | 3.15 µs | ⚪ -59.97% |
| `Softmax` | `npu2-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 0.97 µs | 1.32 µs | ⚪ +36.78% |
| `Tanh` | `npu2-Tanh-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 2.29 µs | 1.52 µs | ⚪ -33.70% |
| `flm.DequantBFP` | `npu2-flm.DequantBFP-K_6144-N_1536` | `Latency MAD` | 14.12 µs | 11.95 µs | ⚪ -15.36% |
| `flm.LMHead` | `npu2-flm.LMHead-dim_1536-vocab_262144-softcap_30.0` | `Latency MAD` | 30.52 µs | 33.54 µs | ⚪ +9.88% |
| `flm/gemm` | `M_1024-K_1536-N_6144-epilogue_none` | `Latency MAD` | 1.67 µs | 1.40 µs | ⚪ -16.50% |
| `flm/gemm` | `npu2-M_1024-K_1536-N_6144-epilogue_none-rounding_conv_even` | `Latency MAD` | 3.40 µs | 6.82 µs | ⚪ +100.54% |
| `flm/gemm` | `npu2-M_1024-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 4.19 µs | 4.70 µs | ⚪ +12.32% |
| `flm/gemm` | `npu2-M_2048-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 15.44 µs | 7.60 µs | ⚪ -50.79% |
| `flm/layer` | `gemma4_e2b-global-700` | `Latency MAD` | 1.49 µs | 14.18 µs | ⚪ +850.22% |
| `flm/layer` | `gemma4_e2b-swa-700` | `Latency MAD` | 11.28 µs | 10.62 µs | ⚪ -5.78% |
| `flm/prefill_attn` | `kind_attn-L_begin_0-L_end_512-max_l_1024-num_kv_heads_1` | `Latency MAD` | 8.53 µs | 6.87 µs | ⚪ -19.49% |
| `flm/prefill_attn` | `kind_swa-L_begin_512-L_end_1024-max_l_2048-num_kv_heads_1` | `Latency MAD` | 8.45 µs | 3.17 µs | ⚪ -62.45% |
| `mha_prefill_lxl` | `separate-core-causal-defaults` | `Latency MAD` | 73.04 µs | 47.92 µs | ⚪ -34.39% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 30.74 µs | 55.17 µs | ⚪ +79.49% |
| `mha_prefill_lxl` | `separate-core-unmasked-defaults` | `Latency MAD` | 51.88 µs | 40.71 µs | ⚪ -21.53% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 46.83 µs | 54.38 µs | ⚪ +16.12% |
| `mha_prefill_lxl` | `separate-projected-causal-defaults` | `Latency MAD` | 62.05 µs | 41.93 µs | ⚪ -32.44% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 62.55 µs | 57.90 µs | ⚪ -7.45% |
| `mha_prefill_lxl` | `separate-projected-unmasked-defaults` | `Latency MAD` | 57.53 µs | 34.30 µs | ⚪ -40.38% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 50.86 µs | 84.39 µs | ⚪ +65.92% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency MAD` | 597.60 µs | 41.50 µs | ⚪ -93.06% |
| `mha_prefill_lxl` | `single-core-causal-profile` | `Latency` | 5240.06 µs | 6123.31 µs | 🔴 +16.86% |
| `mha_prefill_lxl` | `single-core-causal-profile` | `Latency MAD` | 24.51 µs | 13.11 µs | ⚪ -46.50% |
| `mha_prefill_lxl` | `single-core-unmasked-defaults` | `Latency MAD` | 2.20 µs | 28.81 µs | ⚪ +1207.19% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency MAD` | 303.62 µs | 4.15 µs | ⚪ -98.63% |
| `mha_prefill_lxl` | `single-projected-causal-defaults` | `Latency MAD` | 518.76 µs | 3.17 µs | ⚪ -99.39% |
| `mha_prefill_lxl` | `single-projected-causal-profile` | `Latency MAD` | 11.54 µs | 124.79 µs | ⚪ +981.72% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency` | 4668.72 µs | 4995.80 µs | 🔴 +7.01% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency MAD` | 3.51 µs | 0.57 µs | ⚪ -83.70% |
| `mha_prefill_lxl` | `single-projected-unmasked-profile` | `Latency MAD` | 29.59 µs | 26.59 µs | ⚪ -10.13% |

