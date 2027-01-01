# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu2-AXPY-size_8388608-num_aie_columns_8-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 12.42 µs | 21.47 µs | ⚪ +72.83% |
| `Clamp` | `npu2-Clamp-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 6.37 µs | 3.87 µs | ⚪ -39.17% |
| `Copy` | `npu2-Copy-bench_flat_4mi` | `Latency MAD` | 2.21 µs | 4.05 µs | ⚪ +82.81% |
| `DepthwiseConv1d` | `npu2-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_8` | `Latency MAD` | 1.89 µs | 2.63 µs | ⚪ +38.96% |
| `ElementwiseAdd` | `npu2-ElementwiseAdd-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 7.62 µs | 6.36 µs | ⚪ -16.62% |
| `ElementwiseMul` | `npu2-ElementwiseMul-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 7.95 µs | 9.54 µs | ⚪ +19.97% |
| `Emit` | `npu2-Emit-eight_carried` | `Latency MAD` | 3.00 µs | 2.22 µs | ⚪ -26.02% |
| `GELU` | `npu2-GELU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 1.52 µs | 3.42 µs | ⚪ +124.66% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Bandwidth` | 11.68 GB/s | 10.45 GB/s | 🔴 -10.51% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Latency` | 2962.46 µs | 3310.29 µs | 🔴 +11.74% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Throughput` | 6524.08 GOP/s | 5838.57 GOP/s | 🔴 -10.51% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 11.15 µs | 4.59 µs | ⚪ -58.83% |
| `GEMV` | `npu2-GEMV-M_1536-K_12288-num_aie_columns_8-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 13.30 µs | 1.86 µs | ⚪ -85.98% |
| `GEMV` | `npu2-GEMV-M_2048-K_8192-num_aie_columns_8-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 18.00 µs | 8.23 µs | ⚪ -54.30% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 16.18 µs | 5.03 µs | ⚪ -68.88% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 3.91 µs | 4.18 µs | ⚪ +6.94% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 6.30 µs | 3.59 µs | ⚪ -42.99% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 2.24 µs | 7.60 µs | ⚪ +239.34% |
| `Log` | `npu2-Log-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.84 µs | 31.81 µs | ⚪ +728.92% |
| `MHA` | `npu2-MHA-num_heads_1-seq_len_16384-num_pipelines_8` | `Latency MAD` | 37.65 µs | 69.69 µs | ⚪ +85.10% |
| `MHA` | `npu2-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_8` | `Latency MAD` | 116.57 µs | 164.90 µs | ⚪ +41.46% |
| `Magnitude` | `npu2-Magnitude-rows_4096-width_640-num_aie_columns_8` | `Latency MAD` | 5.27 µs | 1.57 µs | ⚪ -70.24% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 1.53 µs | 2.83 µs | ⚪ +85.18% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Bandwidth` | 0.65 GB/s | 0.72 GB/s | 🟢 +12.26% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency` | 79.36 µs | 70.69 µs | 🟢 -10.92% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 3.04 µs | 3.27 µs | ⚪ +7.61% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 5.20 µs | 4.01 µs | ⚪ -23.01% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 2.31 µs | 2.10 µs | ⚪ -8.86% |
| `ReLU` | `npu2-ReLU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.40 µs | 1.83 µs | ⚪ -46.15% |
| `Resample` | `npu2-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 16.47 µs | 11.52 µs | ⚪ -30.06% |
| `ResampleTaps` | `npu2-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 20.27 µs | 2.73 µs | ⚪ -86.55% |
| `RoPE` | `npu2-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 2.31 µs | 2.16 µs | ⚪ -6.87% |
| `RowwiseAdd` | `npu2-RowwiseAdd-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 9.31 µs | 6.05 µs | ⚪ -35.02% |
| `RowwiseMul` | `npu2-RowwiseMul-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 2.66 µs | 5.07 µs | ⚪ +90.77% |
| `Sample` | `npu2-Sample-llama` | `Latency MAD` | 1.07 µs | 1.33 µs | ⚪ +24.41% |
| `SelectiveScan` | `npu2-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 7.64 µs | 9.19 µs | ⚪ +20.33% |
| `SiLU` | `npu2-SiLU-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 4.59 µs | 7.13 µs | ⚪ +55.30% |
| `Sigmoid` | `npu2-Sigmoid-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.14 µs | 4.05 µs | ⚪ +28.88% |
| `Tanh` | `npu2-Tanh-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 8.26 µs | 4.65 µs | ⚪ -43.73% |
| `flm.DequantBFP` | `npu2-flm.DequantBFP-K_6144-N_1536` | `Latency MAD` | 13.14 µs | 9.61 µs | ⚪ -26.84% |
| `flm.LMHead` | `npu2-flm.LMHead-dim_1536-vocab_262144-softcap_30.0` | `Latency MAD` | 14.34 µs | 18.77 µs | ⚪ +30.89% |
| `flm/gemm` | `M_1024-K_1536-N_6144-epilogue_none` | `Latency MAD` | 8.82 µs | 1.48 µs | ⚪ -83.19% |
| `flm/gemm` | `npu2-M_1024-K_1536-N_6144-epilogue_none-rounding_conv_even` | `Latency MAD` | 5.14 µs | 5.69 µs | ⚪ +10.62% |
| `flm/gemm` | `npu2-M_1024-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 7.97 µs | 4.80 µs | ⚪ -39.72% |
| `flm/gemm` | `npu2-M_2048-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 24.85 µs | 8.42 µs | ⚪ -66.12% |
| `flm/layer` | `gemma4_e2b-global-700` | `Latency MAD` | 6.62 µs | 12.22 µs | ⚪ +84.72% |
| `flm/layer` | `gemma4_e2b-swa-700` | `Latency MAD` | 9.26 µs | 3.64 µs | ⚪ -60.66% |
| `flm/prefill_attn` | `kind_attn-L_begin_0-L_end_512-max_l_1024-num_kv_heads_1` | `Latency MAD` | 5.11 µs | 10.34 µs | ⚪ +102.45% |
| `flm/prefill_attn` | `kind_swa-L_begin_512-L_end_1024-max_l_2048-num_kv_heads_1` | `Latency MAD` | 4.00 µs | 6.42 µs | ⚪ +60.46% |
| `mha_prefill_lxl` | `separate-core-causal-defaults` | `Latency MAD` | 33.07 µs | 57.47 µs | ⚪ +73.78% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 21.82 µs | 30.99 µs | ⚪ +42.01% |
| `mha_prefill_lxl` | `separate-core-unmasked-defaults` | `Latency MAD` | 306.96 µs | 163.27 µs | ⚪ -46.81% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 61.66 µs | 37.89 µs | ⚪ -38.54% |
| `mha_prefill_lxl` | `separate-projected-causal-defaults` | `Latency MAD` | 33.45 µs | 20.91 µs | ⚪ -37.50% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 43.07 µs | 37.41 µs | ⚪ -13.13% |
| `mha_prefill_lxl` | `separate-projected-unmasked-defaults` | `Latency MAD` | 192.89 µs | 26.11 µs | ⚪ -86.46% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 16.17 µs | 26.11 µs | ⚪ +61.50% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency` | 4995.30 µs | 4213.25 µs | 🟢 -15.66% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency MAD` | 0.71 µs | 2.73 µs | ⚪ +284.04% |
| `mha_prefill_lxl` | `single-core-causal-profile` | `Latency MAD` | 3.50 µs | 4.04 µs | ⚪ +15.42% |
| `mha_prefill_lxl` | `single-core-unmasked-defaults` | `Latency` | 4454.70 µs | 3970.97 µs | 🟢 -10.86% |
| `mha_prefill_lxl` | `single-core-unmasked-defaults` | `Latency MAD` | 2.63 µs | 171.16 µs | ⚪ +6419.33% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency MAD` | 5.05 µs | 5.41 µs | ⚪ +7.14% |
| `mha_prefill_lxl` | `single-projected-causal-defaults` | `Latency MAD` | 192.35 µs | 644.47 µs | ⚪ +235.06% |
| `mha_prefill_lxl` | `single-projected-causal-profile` | `Latency MAD` | 6.64 µs | 6.22 µs | ⚪ -6.40% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency MAD` | 11.26 µs | 6.62 µs | ⚪ -41.17% |
| `mha_prefill_lxl` | `single-projected-unmasked-profile` | `Latency MAD` | 174.15 µs | 61.39 µs | ⚪ -64.75% |

