# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu2-AXPY-size_8388608-num_aie_columns_8-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 2.97 µs | 16.67 µs | ⚪ +462.05% |
| `Clamp` | `npu2-Clamp-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 4.46 µs | 4.79 µs | ⚪ +7.41% |
| `Copy` | `npu2-Copy-bench_flat_4mi` | `Latency MAD` | 1.25 µs | 2.29 µs | ⚪ +82.83% |
| `DepthwiseConv1d` | `npu2-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_8` | `Latency MAD` | 2.12 µs | 6.05 µs | ⚪ +185.61% |
| `ElementwiseAdd` | `npu2-ElementwiseAdd-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 2.31 µs | 1.58 µs | ⚪ -31.83% |
| `ElementwiseMul` | `npu2-ElementwiseMul-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 8.01 µs | 9.39 µs | ⚪ +17.33% |
| `Emit` | `npu2-Emit-eight_carried` | `Latency MAD` | 4.91 µs | 5.44 µs | ⚪ +10.61% |
| `GELU` | `npu2-GELU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.38 µs | 6.54 µs | ⚪ +93.62% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Bandwidth` | 9.73 GB/s | 10.66 GB/s | 🟢 +9.62% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Latency` | 3557.72 µs | 3245.56 µs | 🟢 -8.77% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Latency MAD` | 37.03 µs | 6.13 µs | ⚪ -83.46% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Throughput` | 5432.51 GOP/s | 5955.02 GOP/s | 🟢 +9.62% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Bandwidth` | 12.81 GB/s | 8.79 GB/s | 🔴 -31.37% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency` | 1964.40 µs | 2862.35 µs | 🔴 +45.71% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 4.75 µs | 10.10 µs | ⚪ +112.41% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Throughput` | 8745.60 GOP/s | 6002.03 GOP/s | 🔴 -31.37% |
| `GEMV` | `npu2-GEMV-M_1536-K_12288-num_aie_columns_8-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 7.87 µs | 3.41 µs | ⚪ -56.62% |
| `GEMV` | `npu2-GEMV-M_2048-K_8192-num_aie_columns_8-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 1.80 µs | 1.52 µs | ⚪ -15.55% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 2.20 µs | 5.57 µs | ⚪ +153.26% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 3.79 µs | 4.61 µs | ⚪ +21.65% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 6.19 µs | 4.89 µs | ⚪ -20.88% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.06 µs | 2.67 µs | ⚪ -12.63% |
| `Limbs` | `npu2-Limbs-rows_4096-line_320-num_aie_columns_8` | `Latency MAD` | 4.69 µs | 9.52 µs | ⚪ +102.77% |
| `Log` | `npu2-Log-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.39 µs | 71.28 µs | ⚪ +2004.70% |
| `MHA` | `npu2-MHA-num_heads_1-seq_len_16384-num_pipelines_8` | `Latency MAD` | 81.76 µs | 64.33 µs | ⚪ -21.33% |
| `MHA` | `npu2-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_8` | `Latency MAD` | 128.23 µs | 106.59 µs | ⚪ -16.87% |
| `Magnitude` | `npu2-Magnitude-rows_4096-width_640-num_aie_columns_8` | `Latency MAD` | 8.50 µs | 1.30 µs | ⚪ -84.67% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Bandwidth` | 0.18 GB/s | 0.16 GB/s | 🔴 -10.58% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency` | 89.66 µs | 100.27 µs | 🔴 +11.83% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 1.34 µs | 1.59 µs | ⚪ +18.29% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Bandwidth` | 0.65 GB/s | 0.70 GB/s | 🟢 +8.63% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency` | 79.06 µs | 72.78 µs | 🟢 -7.94% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 1.69 µs | 2.14 µs | ⚪ +26.41% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 3.81 µs | 4.50 µs | ⚪ +18.15% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.60 µs | 1.63 µs | ⚪ -54.74% |
| `ReLU` | `npu2-ReLU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 8.26 µs | 3.77 µs | ⚪ -54.40% |
| `Resample` | `npu2-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 12.60 µs | 15.68 µs | ⚪ +24.40% |
| `ResampleTaps` | `npu2-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 1.03 µs | 0.73 µs | ⚪ -28.77% |
| `RoPE` | `npu2-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 2.06 µs | 1.90 µs | ⚪ -7.80% |
| `RowwiseAdd` | `npu2-RowwiseAdd-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 5.54 µs | 4.23 µs | ⚪ -23.63% |
| `RowwiseMul` | `npu2-RowwiseMul-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 4.82 µs | 3.58 µs | ⚪ -25.69% |
| `Sample` | `npu2-Sample-llama` | `Latency MAD` | 5.84 µs | 1.72 µs | ⚪ -70.56% |
| `SelectiveScan` | `npu2-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 8.71 µs | 4.23 µs | ⚪ -51.39% |
| `SiLU` | `npu2-SiLU-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 3.44 µs | 3.83 µs | ⚪ +11.20% |
| `Softmax` | `npu2-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 2.80 µs | 3.18 µs | ⚪ +13.61% |
| `Tanh` | `npu2-Tanh-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.84 µs | 1.63 µs | ⚪ -57.45% |
| `flm.DequantBFP` | `npu2-flm.DequantBFP-K_6144-N_1536` | `Latency MAD` | 3.14 µs | 12.87 µs | ⚪ +309.87% |
| `flm.LMHead` | `npu2-flm.LMHead-dim_1536-vocab_262144-softcap_30.0` | `Latency MAD` | 30.62 µs | 22.04 µs | ⚪ -28.02% |
| `flm/gemm` | `M_1024-K_1536-N_6144-epilogue_none` | `Latency MAD` | 2.02 µs | 1.74 µs | ⚪ -14.11% |
| `flm/gemm` | `npu2-M_1024-K_1536-N_6144-epilogue_none-rounding_conv_even` | `Latency MAD` | 2.67 µs | 7.19 µs | ⚪ +169.30% |
| `flm/gemm` | `npu2-M_1024-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 5.49 µs | 5.14 µs | ⚪ -6.30% |
| `flm/gemm` | `npu2-M_2048-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 13.31 µs | 17.45 µs | ⚪ +31.13% |
| `flm/layer` | `gemma4_e2b-global-700` | `Latency MAD` | 1.29 µs | 13.89 µs | ⚪ +978.95% |
| `flm/layer` | `gemma4_e2b-swa-700` | `Latency MAD` | 8.29 µs | 17.88 µs | ⚪ +115.63% |
| `flm/prefill_attn` | `kind_attn-L_begin_0-L_end_512-max_l_1024-num_kv_heads_1` | `Latency MAD` | 4.32 µs | 5.79 µs | ⚪ +33.94% |
| `mha_prefill_lxl` | `separate-core-causal-defaults` | `Latency MAD` | 67.06 µs | 71.99 µs | ⚪ +7.35% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 42.37 µs | 21.36 µs | ⚪ -49.59% |
| `mha_prefill_lxl` | `separate-core-unmasked-defaults` | `Latency MAD` | 60.16 µs | 19.79 µs | ⚪ -67.10% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 112.59 µs | 25.55 µs | ⚪ -77.31% |
| `mha_prefill_lxl` | `separate-projected-causal-defaults` | `Latency MAD` | 41.17 µs | 55.45 µs | ⚪ +34.69% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 41.64 µs | 20.64 µs | ⚪ -50.43% |
| `mha_prefill_lxl` | `separate-projected-unmasked-defaults` | `Latency MAD` | 44.97 µs | 9.04 µs | ⚪ -79.89% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 48.33 µs | 69.80 µs | ⚪ +44.41% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency MAD` | 2.35 µs | 1005.03 µs | ⚪ +42676.42% |
| `mha_prefill_lxl` | `single-core-causal-profile` | `Latency` | 6131.23 µs | 6986.84 µs | 🔴 +13.96% |
| `mha_prefill_lxl` | `single-core-causal-profile` | `Latency MAD` | 10.05 µs | 8.77 µs | ⚪ -12.75% |
| `mha_prefill_lxl` | `single-core-unmasked-defaults` | `Latency` | 4442.95 µs | 3528.51 µs | 🟢 -20.58% |
| `mha_prefill_lxl` | `single-core-unmasked-defaults` | `Latency MAD` | 2.51 µs | 1.67 µs | ⚪ -33.45% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency` | 4824.08 µs | 5640.19 µs | 🔴 +16.92% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency MAD` | 129.14 µs | 309.64 µs | ⚪ +139.77% |
| `mha_prefill_lxl` | `single-projected-causal-defaults` | `Latency MAD` | 4.26 µs | 2.45 µs | ⚪ -42.34% |
| `mha_prefill_lxl` | `single-projected-causal-profile` | `Latency MAD` | 183.19 µs | 7.66 µs | ⚪ -95.82% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency` | 4665.01 µs | 5996.10 µs | 🔴 +28.53% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency MAD` | 4.30 µs | 2.09 µs | ⚪ -51.38% |
| `mha_prefill_lxl` | `single-projected-unmasked-profile` | `Latency MAD` | 6.71 µs | 350.93 µs | ⚪ +5131.87% |

