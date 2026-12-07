# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu2-AXPY-size_8388608-num_aie_columns_8-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 15.15 µs | 2.69 µs | ⚪ -82.28% |
| `Clamp` | `npu2-Clamp-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 4.73 µs | 8.50 µs | ⚪ +79.67% |
| `Copy` | `npu2-Copy-bench_flat_4mi` | `Latency MAD` | 4.26 µs | 4.51 µs | ⚪ +5.77% |
| `DepthwiseConv1d` | `npu2-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_8` | `Latency MAD` | 4.17 µs | 2.90 µs | ⚪ -30.52% |
| `ElementwiseAdd` | `npu2-ElementwiseAdd-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 7.51 µs | 3.22 µs | ⚪ -57.18% |
| `ElementwiseMul` | `npu2-ElementwiseMul-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 8.45 µs | 2.29 µs | ⚪ -72.83% |
| `Emit` | `npu2-Emit-eight_carried` | `Latency MAD` | 4.97 µs | 3.35 µs | ⚪ -32.56% |
| `GELU` | `npu2-GELU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 2.02 µs | 1.68 µs | ⚪ -17.05% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Latency MAD` | 382.88 µs | 49.23 µs | ⚪ -87.14% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Bandwidth` | 8.78 GB/s | 12.87 GB/s | 🟢 +46.62% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency` | 2866.02 µs | 1954.77 µs | 🟢 -31.79% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 25.44 µs | 4.89 µs | ⚪ -80.78% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Throughput` | 5994.34 GOP/s | 8788.69 GOP/s | 🟢 +46.62% |
| `GEMV` | `npu2-GEMV-M_1536-K_12288-num_aie_columns_8-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 3.38 µs | 13.06 µs | ⚪ +286.14% |
| `GEMV` | `npu2-GEMV-M_2048-K_8192-num_aie_columns_8-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 13.97 µs | 1.77 µs | ⚪ -87.34% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 1.35 µs | 2.40 µs | ⚪ +78.44% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 5.29 µs | 9.60 µs | ⚪ +81.71% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 4.29 µs | 7.02 µs | ⚪ +63.66% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 4.83 µs | 3.17 µs | ⚪ -34.40% |
| `Limbs` | `npu2-Limbs-rows_4096-line_320-num_aie_columns_8` | `Latency MAD` | 7.48 µs | 2.88 µs | ⚪ -61.57% |
| `Log` | `npu2-Log-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.43 µs | 30.55 µs | ⚪ +791.41% |
| `MHA` | `npu2-MHA-num_heads_1-seq_len_16384-num_pipelines_8` | `Latency MAD` | 26.31 µs | 58.40 µs | ⚪ +121.97% |
| `MHA` | `npu2-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_8` | `Latency MAD` | 196.39 µs | 173.85 µs | ⚪ -11.48% |
| `Magnitude` | `npu2-Magnitude-rows_4096-width_640-num_aie_columns_8` | `Latency MAD` | 4.54 µs | 3.98 µs | ⚪ -12.36% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Bandwidth` | 0.17 GB/s | 0.18 GB/s | 🟢 +8.98% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency` | 97.44 µs | 89.41 µs | 🟢 -8.24% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 1.91 µs | 2.56 µs | ⚪ +34.01% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 6.35 µs | 1.83 µs | ⚪ -71.19% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 4.53 µs | 3.35 µs | ⚪ -26.09% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.65 µs | 4.72 µs | ⚪ +29.34% |
| `ReLU` | `npu2-ReLU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 2.80 µs | 9.44 µs | ⚪ +237.25% |
| `Resample` | `npu2-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 25.03 µs | 11.69 µs | ⚪ -53.29% |
| `ResampleTaps` | `npu2-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 1.88 µs | 1.61 µs | ⚪ -14.37% |
| `RoPE` | `npu2-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 2.34 µs | 1.78 µs | ⚪ -24.02% |
| `RowwiseMul` | `npu2-RowwiseMul-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 2.32 µs | 11.74 µs | ⚪ +406.04% |
| `Sample` | `npu2-Sample-llama` | `Latency MAD` | 3.27 µs | 1.76 µs | ⚪ -46.10% |
| `SelectiveScan` | `npu2-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 4.32 µs | 10.94 µs | ⚪ +153.42% |
| `SiLU` | `npu2-SiLU-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 8.06 µs | 8.87 µs | ⚪ +10.13% |
| `Sigmoid` | `npu2-Sigmoid-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 4.04 µs | 7.86 µs | ⚪ +94.65% |
| `Softmax` | `npu2-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 1.44 µs | 0.97 µs | ⚪ -32.77% |
| `Tanh` | `npu2-Tanh-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 4.16 µs | 2.29 µs | ⚪ -44.96% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Bandwidth` | 4.90 GB/s | 4.60 GB/s | 🔴 -6.12% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Latency` | 428.09 µs | 456.00 µs | 🔴 +6.52% |
| `flm.DequantBFP` | `npu2-flm.DequantBFP-K_6144-N_1536` | `Latency MAD` | 6.98 µs | 14.12 µs | ⚪ +102.21% |
| `flm/gemm` | `npu2-M_1024-K_1536-N_6144-epilogue_none-rounding_conv_even` | `Latency MAD` | 3.86 µs | 3.40 µs | ⚪ -11.91% |
| `flm/gemm` | `npu2-M_2048-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 8.36 µs | 15.44 µs | ⚪ +84.67% |
| `flm/layer` | `gemma4_e2b-global-700` | `Latency MAD` | 5.64 µs | 1.49 µs | ⚪ -73.54% |
| `flm/layer` | `gemma4_e2b-swa-700` | `Latency MAD` | 1.60 µs | 11.28 µs | ⚪ +605.66% |
| `flm/prefill_attn` | `kind_attn-L_begin_0-L_end_512-max_l_1024-num_kv_heads_1` | `Latency MAD` | 6.80 µs | 8.53 µs | ⚪ +25.40% |
| `flm/prefill_attn` | `kind_swa-L_begin_512-L_end_1024-max_l_2048-num_kv_heads_1` | `Latency MAD` | 13.38 µs | 8.45 µs | ⚪ -36.90% |
| `mha_prefill_lxl` | `separate-core-causal-defaults` | `Latency MAD` | 383.80 µs | 73.04 µs | ⚪ -80.97% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 40.92 µs | 30.74 µs | ⚪ -24.89% |
| `mha_prefill_lxl` | `separate-core-unmasked-defaults` | `Latency MAD` | 109.11 µs | 51.88 µs | ⚪ -52.45% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 30.93 µs | 46.83 µs | ⚪ +51.39% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 78.84 µs | 62.55 µs | ⚪ -20.66% |
| `mha_prefill_lxl` | `separate-projected-unmasked-defaults` | `Latency MAD` | 32.68 µs | 57.53 µs | ⚪ +76.03% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 141.44 µs | 50.86 µs | ⚪ -64.04% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency MAD` | 26.87 µs | 597.60 µs | ⚪ +2123.93% |
| `mha_prefill_lxl` | `single-core-causal-profile` | `Latency MAD` | 9.81 µs | 24.51 µs | ⚪ +149.90% |
| `mha_prefill_lxl` | `single-core-unmasked-defaults` | `Latency` | 5996.12 µs | 4996.18 µs | 🟢 -16.68% |
| `mha_prefill_lxl` | `single-core-unmasked-defaults` | `Latency MAD` | 0.93 µs | 2.20 µs | ⚪ +136.35% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency` | 4681.31 µs | 5702.44 µs | 🔴 +21.81% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency MAD` | 4.01 µs | 303.62 µs | ⚪ +7476.28% |
| `mha_prefill_lxl` | `single-projected-causal-defaults` | `Latency MAD` | 2.74 µs | 518.76 µs | ⚪ +18833.01% |
| `mha_prefill_lxl` | `single-projected-causal-profile` | `Latency MAD` | 157.39 µs | 11.54 µs | ⚪ -92.67% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency` | 5580.83 µs | 4668.72 µs | 🟢 -16.34% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency MAD` | 3.95 µs | 3.51 µs | ⚪ -11.16% |
| `mha_prefill_lxl` | `single-projected-unmasked-profile` | `Latency` | 6760.68 µs | 7655.60 µs | 🔴 +13.24% |
| `mha_prefill_lxl` | `single-projected-unmasked-profile` | `Latency MAD` | 8.01 µs | 29.59 µs | ⚪ +269.60% |

