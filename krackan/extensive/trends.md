# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu2-AXPY-size_8388608-num_aie_columns_8-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 7.02 µs | 9.50 µs | ⚪ +35.35% |
| `Clamp` | `npu2-Clamp-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 6.81 µs | 4.07 µs | ⚪ -40.17% |
| `Copy` | `npu2-Copy-bench_flat_4mi` | `Latency MAD` | 2.45 µs | 8.95 µs | ⚪ +264.51% |
| `DepthwiseConv1d` | `npu2-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_8` | `Latency MAD` | 1.66 µs | 5.46 µs | ⚪ +229.04% |
| `ElementwiseAdd` | `npu2-ElementwiseAdd-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 8.40 µs | 9.31 µs | ⚪ +10.93% |
| `ElementwiseMul` | `npu2-ElementwiseMul-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 4.32 µs | 8.13 µs | ⚪ +88.05% |
| `Emit` | `npu2-Emit-eight_carried` | `Latency MAD` | 7.78 µs | 4.02 µs | ⚪ -48.33% |
| `GELU` | `npu2-GELU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 5.53 µs | 8.24 µs | ⚪ +48.78% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Bandwidth` | 10.63 GB/s | 11.67 GB/s | 🟢 +9.82% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Latency` | 3255.71 µs | 2964.48 µs | 🟢 -8.95% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Latency MAD` | 6.59 µs | 40.38 µs | ⚪ +512.47% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Throughput` | 5936.44 GOP/s | 6519.65 GOP/s | 🟢 +9.82% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Bandwidth` | 8.76 GB/s | 12.80 GB/s | 🟢 +46.20% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency` | 2873.64 µs | 1965.59 µs | 🟢 -31.60% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 17.77 µs | 300.45 µs | ⚪ +1590.40% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Throughput` | 5978.43 GOP/s | 8740.29 GOP/s | 🟢 +46.20% |
| `GEMV` | `npu2-GEMV-M_1536-K_12288-num_aie_columns_8-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 12.05 µs | 1.35 µs | ⚪ -88.81% |
| `GEMV` | `npu2-GEMV-M_2048-K_8192-num_aie_columns_8-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 10.73 µs | 4.35 µs | ⚪ -59.43% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 13.55 µs | 3.88 µs | ⚪ -71.35% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 3.69 µs | 2.25 µs | ⚪ -38.93% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 1.53 µs | 3.71 µs | ⚪ +142.93% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 1.52 µs | 3.95 µs | ⚪ +159.19% |
| `Limbs` | `npu2-Limbs-rows_4096-line_320-num_aie_columns_8` | `Latency MAD` | 4.17 µs | 6.53 µs | ⚪ +56.59% |
| `Log` | `npu2-Log-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 26.72 µs | 23.01 µs | ⚪ -13.89% |
| `MHA` | `npu2-MHA-num_heads_1-seq_len_16384-num_pipelines_8` | `Latency MAD` | 86.77 µs | 37.25 µs | ⚪ -57.07% |
| `MHA` | `npu2-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_8` | `Latency MAD` | 134.76 µs | 86.75 µs | ⚪ -35.62% |
| `Magnitude` | `npu2-Magnitude-rows_4096-width_640-num_aie_columns_8` | `Latency MAD` | 2.30 µs | 1.20 µs | ⚪ -47.84% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Bandwidth` | 0.20 GB/s | 0.18 GB/s | 🔴 -6.11% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency` | 83.19 µs | 88.61 µs | 🔴 +6.51% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 2.25 µs | 1.18 µs | ⚪ -47.61% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Bandwidth` | 0.63 GB/s | 0.70 GB/s | 🟢 +11.54% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency` | 81.48 µs | 73.05 µs | 🟢 -10.34% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 1.34 µs | 2.82 µs | ⚪ +109.76% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 5.01 µs | 3.68 µs | ⚪ -26.68% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 1.84 µs | 2.32 µs | ⚪ +26.14% |
| `ReLU` | `npu2-ReLU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 11.47 µs | 5.73 µs | ⚪ -50.04% |
| `Resample` | `npu2-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 18.65 µs | 21.49 µs | ⚪ +15.22% |
| `ResampleTaps` | `npu2-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 4.05 µs | 16.53 µs | ⚪ +307.82% |
| `RoPE` | `npu2-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 2.15 µs | 2.44 µs | ⚪ +13.02% |
| `RowwiseAdd` | `npu2-RowwiseAdd-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 13.95 µs | 6.06 µs | ⚪ -56.59% |
| `RowwiseMul` | `npu2-RowwiseMul-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 8.38 µs | 6.46 µs | ⚪ -22.91% |
| `Sample` | `npu2-Sample-llama` | `Latency MAD` | 1.31 µs | 1.23 µs | ⚪ -5.70% |
| `SelectiveScan` | `npu2-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 7.94 µs | 3.92 µs | ⚪ -50.55% |
| `SiLU` | `npu2-SiLU-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 8.03 µs | 2.15 µs | ⚪ -73.15% |
| `Sigmoid` | `npu2-Sigmoid-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 2.55 µs | 2.15 µs | ⚪ -15.68% |
| `Softmax` | `npu2-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 1.51 µs | 0.81 µs | ⚪ -46.35% |
| `Tanh` | `npu2-Tanh-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 2.20 µs | 3.47 µs | ⚪ +57.60% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Bandwidth` | 4.74 GB/s | 4.99 GB/s | 🟢 +5.20% |
| `flm.DequantBFP` | `npu2-flm.DequantBFP-K_6144-N_1536` | `Latency MAD` | 4.84 µs | 5.88 µs | ⚪ +21.40% |
| `flm.LMHead` | `npu2-flm.LMHead-dim_1536-vocab_262144-softcap_30.0` | `Latency MAD` | 26.35 µs | 31.78 µs | ⚪ +20.61% |
| `flm/gemm` | `M_1024-K_1536-N_6144-epilogue_none` | `Latency MAD` | 1.92 µs | 2.23 µs | ⚪ +15.88% |
| `flm/gemm` | `npu2-M_1024-K_1536-N_6144-epilogue_none-rounding_conv_even` | `Latency MAD` | 3.89 µs | 3.08 µs | ⚪ -20.88% |
| `flm/gemm` | `npu2-M_1024-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 3.71 µs | 2.60 µs | ⚪ -30.01% |
| `flm/gemm` | `npu2-M_2048-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 5.22 µs | 12.01 µs | ⚪ +130.27% |
| `flm/layer` | `gemma4_e2b-global-700` | `Latency MAD` | 14.11 µs | 2.75 µs | ⚪ -80.48% |
| `flm/prefill_attn` | `kind_attn-L_begin_0-L_end_512-max_l_1024-num_kv_heads_1` | `Latency MAD` | 5.69 µs | 10.10 µs | ⚪ +77.60% |
| `flm/prefill_attn` | `kind_swa-L_begin_512-L_end_1024-max_l_2048-num_kv_heads_1` | `Latency MAD` | 10.78 µs | 7.54 µs | ⚪ -30.06% |
| `mha_prefill_lxl` | `separate-core-causal-defaults` | `Latency MAD` | 194.65 µs | 43.61 µs | ⚪ -77.59% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 82.19 µs | 66.38 µs | ⚪ -19.24% |
| `mha_prefill_lxl` | `separate-core-unmasked-defaults` | `Latency MAD` | 25.89 µs | 125.29 µs | ⚪ +383.96% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 36.12 µs | 26.40 µs | ⚪ -26.93% |
| `mha_prefill_lxl` | `separate-projected-causal-defaults` | `Latency MAD` | 47.22 µs | 75.60 µs | ⚪ +60.11% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 85.55 µs | 219.74 µs | ⚪ +156.85% |
| `mha_prefill_lxl` | `separate-projected-unmasked-defaults` | `Latency MAD` | 38.05 µs | 298.28 µs | ⚪ +683.88% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 112.47 µs | 527.10 µs | ⚪ +368.65% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency` | 4235.27 µs | 5903.81 µs | 🔴 +39.40% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency MAD` | 7.72 µs | 39.13 µs | ⚪ +406.92% |
| `mha_prefill_lxl` | `single-core-causal-profile` | `Latency` | 5265.08 µs | 6150.75 µs | 🔴 +16.82% |
| `mha_prefill_lxl` | `single-core-causal-profile` | `Latency MAD` | 12.11 µs | 16.14 µs | ⚪ +33.25% |
| `mha_prefill_lxl` | `single-core-unmasked-defaults` | `Latency` | 4992.04 µs | 4452.31 µs | 🟢 -10.81% |
| `mha_prefill_lxl` | `single-core-unmasked-defaults` | `Latency MAD` | 114.29 µs | 2.89 µs | ⚪ -97.48% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency` | 4716.89 µs | 5641.96 µs | 🔴 +19.61% |
| `mha_prefill_lxl` | `single-projected-causal-defaults` | `Latency` | 5412.86 µs | 6987.53 µs | 🔴 +29.09% |
| `mha_prefill_lxl` | `single-projected-causal-defaults` | `Latency MAD` | 4.61 µs | 9.30 µs | ⚪ +101.61% |
| `mha_prefill_lxl` | `single-projected-causal-profile` | `Latency MAD` | 172.87 µs | 4.39 µs | ⚪ -97.46% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency` | 5991.40 µs | 4697.56 µs | 🟢 -21.59% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency MAD` | 421.83 µs | 6.21 µs | ⚪ -98.53% |
| `mha_prefill_lxl` | `single-projected-unmasked-profile` | `Latency MAD` | 328.71 µs | 400.76 µs | ⚪ +21.92% |

