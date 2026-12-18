# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu2-AXPY-size_8388608-num_aie_columns_8-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 5.49 µs | 11.52 µs | ⚪ +109.76% |
| `Clamp` | `npu2-Clamp-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 4.16 µs | 6.39 µs | ⚪ +53.76% |
| `Copy` | `npu2-Copy-bench_flat_4mi` | `Latency MAD` | 4.20 µs | 2.66 µs | ⚪ -36.70% |
| `DepthwiseConv1d` | `npu2-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_8` | `Latency MAD` | 2.05 µs | 1.83 µs | ⚪ -10.74% |
| `ElementwiseAdd` | `npu2-ElementwiseAdd-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 6.71 µs | 8.17 µs | ⚪ +21.73% |
| `ElementwiseMul` | `npu2-ElementwiseMul-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 9.63 µs | 6.47 µs | ⚪ -32.83% |
| `Emit` | `npu2-Emit-eight_carried` | `Latency MAD` | 1.86 µs | 2.08 µs | ⚪ +11.51% |
| `GELU` | `npu2-GELU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 5.78 µs | 4.76 µs | ⚪ -17.61% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Bandwidth` | 10.68 GB/s | 11.67 GB/s | 🟢 +9.30% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Latency` | 3241.20 µs | 2965.37 µs | 🟢 -8.51% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Latency MAD` | 8.43 µs | 39.96 µs | ⚪ +373.92% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Throughput` | 5963.02 GOP/s | 6517.69 GOP/s | 🟢 +9.30% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Bandwidth` | 6.79 GB/s | 8.79 GB/s | 🟢 +29.57% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency` | 3708.16 µs | 2861.85 µs | 🟢 -22.82% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 30.52 µs | 15.63 µs | ⚪ -48.79% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Throughput` | 4632.99 GOP/s | 6003.07 GOP/s | 🟢 +29.57% |
| `GEMV` | `npu2-GEMV-M_1536-K_12288-num_aie_columns_8-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 1.61 µs | 11.52 µs | ⚪ +614.10% |
| `GEMV` | `npu2-GEMV-M_2048-K_8192-num_aie_columns_8-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 13.20 µs | 15.95 µs | ⚪ +20.80% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 2.23 µs | 15.07 µs | ⚪ +576.27% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 11.23 µs | 6.10 µs | ⚪ -45.69% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 3.74 µs | 3.26 µs | ⚪ -12.75% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 2.38 µs | 3.80 µs | ⚪ +59.43% |
| `Limbs` | `npu2-Limbs-rows_4096-line_320-num_aie_columns_8` | `Latency MAD` | 6.05 µs | 13.22 µs | ⚪ +118.53% |
| `Log` | `npu2-Log-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 33.21 µs | 3.98 µs | ⚪ -88.01% |
| `MHA` | `npu2-MHA-num_heads_1-seq_len_16384-num_pipelines_8` | `Latency MAD` | 61.87 µs | 20.61 µs | ⚪ -66.69% |
| `MHA` | `npu2-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_8` | `Latency MAD` | 165.10 µs | 107.19 µs | ⚪ -35.07% |
| `Magnitude` | `npu2-Magnitude-rows_4096-width_640-num_aie_columns_8` | `Latency MAD` | 1.11 µs | 1.95 µs | ⚪ +76.47% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 1.17 µs | 5.48 µs | ⚪ +367.80% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 11.31 µs | 1.37 µs | ⚪ -87.91% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 3.79 µs | 4.28 µs | ⚪ +12.95% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 4.22 µs | 1.92 µs | ⚪ -54.51% |
| `ReLU` | `npu2-ReLU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 4.16 µs | 4.46 µs | ⚪ +7.10% |
| `Resample` | `npu2-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 21.53 µs | 16.01 µs | ⚪ -25.62% |
| `ResampleTaps` | `npu2-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 25.49 µs | 6.16 µs | ⚪ -75.85% |
| `RoPE` | `npu2-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 1.56 µs | 3.25 µs | ⚪ +108.70% |
| `RowwiseAdd` | `npu2-RowwiseAdd-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 6.09 µs | 8.11 µs | ⚪ +33.21% |
| `RowwiseMul` | `npu2-RowwiseMul-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 5.12 µs | 8.55 µs | ⚪ +66.77% |
| `Sample` | `npu2-Sample-llama` | `Latency MAD` | 1.00 µs | 1.30 µs | ⚪ +29.94% |
| `SelectiveScan` | `npu2-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 3.33 µs | 11.24 µs | ⚪ +237.91% |
| `SiLU` | `npu2-SiLU-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 1.85 µs | 3.94 µs | ⚪ +112.41% |
| `Sigmoid` | `npu2-Sigmoid-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.10 µs | 4.85 µs | ⚪ +56.39% |
| `Softmax` | `npu2-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 6.12 µs | 1.71 µs | ⚪ -72.01% |
| `Tanh` | `npu2-Tanh-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.94 µs | 3.58 µs | ⚪ -9.16% |
| `flm.DequantBFP` | `npu2-flm.DequantBFP-K_6144-N_1536` | `Latency MAD` | 11.47 µs | 6.71 µs | ⚪ -41.53% |
| `flm.LMHead` | `npu2-flm.LMHead-dim_1536-vocab_262144-softcap_30.0` | `Latency MAD` | 21.51 µs | 22.68 µs | ⚪ +5.45% |
| `flm/gemm` | `M_1024-K_1536-N_6144-epilogue_none` | `Latency MAD` | 1.25 µs | 1.02 µs | ⚪ -18.37% |
| `flm/gemm` | `npu2-M_1024-K_1536-N_6144-epilogue_none-rounding_conv_even` | `Latency MAD` | 3.08 µs | 1.93 µs | ⚪ -37.13% |
| `flm/gemm` | `npu2-M_1024-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 6.84 µs | 5.51 µs | ⚪ -19.48% |
| `flm/gemm` | `npu2-M_2048-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 10.41 µs | 16.16 µs | ⚪ +55.25% |
| `flm/layer` | `gemma4_e2b-global-700` | `Latency MAD` | 13.54 µs | 8.50 µs | ⚪ -37.20% |
| `flm/layer` | `gemma4_e2b-swa-700` | `Latency MAD` | 8.04 µs | 11.98 µs | ⚪ +49.04% |
| `flm/prefill_attn` | `kind_attn-L_begin_0-L_end_512-max_l_1024-num_kv_heads_1` | `Latency MAD` | 5.64 µs | 2.22 µs | ⚪ -60.68% |
| `flm/prefill_attn` | `kind_swa-L_begin_512-L_end_1024-max_l_2048-num_kv_heads_1` | `Latency MAD` | 2.73 µs | 13.54 µs | ⚪ +396.03% |
| `mha_prefill_lxl` | `separate-core-causal-defaults` | `Latency MAD` | 93.56 µs | 59.14 µs | ⚪ -36.79% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 20.80 µs | 43.87 µs | ⚪ +110.96% |
| `mha_prefill_lxl` | `separate-core-unmasked-defaults` | `Latency MAD` | 184.98 µs | 55.94 µs | ⚪ -69.76% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 77.42 µs | 34.82 µs | ⚪ -55.03% |
| `mha_prefill_lxl` | `separate-projected-causal-defaults` | `Latency MAD` | 237.84 µs | 86.27 µs | ⚪ -63.73% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 78.36 µs | 184.82 µs | ⚪ +135.86% |
| `mha_prefill_lxl` | `separate-projected-unmasked-defaults` | `Latency MAD` | 46.87 µs | 69.83 µs | ⚪ +48.99% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 39.72 µs | 44.63 µs | ⚪ +12.37% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency` | 4209.52 µs | 4959.77 µs | 🔴 +17.82% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency MAD` | 3.30 µs | 207.44 µs | ⚪ +6184.17% |
| `mha_prefill_lxl` | `single-core-causal-profile` | `Latency MAD` | 5.63 µs | 412.64 µs | ⚪ +7228.75% |
| `mha_prefill_lxl` | `single-core-unmasked-defaults` | `Latency` | 4995.40 µs | 3535.43 µs | 🟢 -29.23% |
| `mha_prefill_lxl` | `single-core-unmasked-defaults` | `Latency MAD` | 24.38 µs | 3.27 µs | ⚪ -86.60% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency` | 5994.95 µs | 4711.13 µs | 🟢 -21.42% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency MAD` | 2.82 µs | 4.90 µs | ⚪ +73.71% |
| `mha_prefill_lxl` | `single-projected-causal-defaults` | `Latency` | 5995.14 µs | 5421.13 µs | 🟢 -9.57% |
| `mha_prefill_lxl` | `single-projected-causal-defaults` | `Latency MAD` | 0.80 µs | 3.30 µs | ⚪ +314.13% |
| `mha_prefill_lxl` | `single-projected-causal-profile` | `Latency` | 8118.52 µs | 7500.32 µs | 🟢 -7.61% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency MAD` | 4.89 µs | 7.95 µs | ⚪ +62.42% |
| `mha_prefill_lxl` | `single-projected-unmasked-profile` | `Latency MAD` | 538.54 µs | 7.06 µs | ⚪ -98.69% |

