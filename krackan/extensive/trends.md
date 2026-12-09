# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu2-AXPY-size_8388608-num_aie_columns_8-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 7.53 µs | 2.84 µs | ⚪ -62.30% |
| `Clamp` | `npu2-Clamp-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 4.75 µs | 2.17 µs | ⚪ -54.33% |
| `Copy` | `npu2-Copy-bench_flat_4mi` | `Latency MAD` | 2.82 µs | 17.79 µs | ⚪ +531.82% |
| `DepthwiseConv1d` | `npu2-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_8` | `Latency MAD` | 2.40 µs | 1.30 µs | ⚪ -46.03% |
| `ElementwiseAdd` | `npu2-ElementwiseAdd-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 2.77 µs | 7.72 µs | ⚪ +178.65% |
| `ElementwiseMul` | `npu2-ElementwiseMul-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 2.83 µs | 1.99 µs | ⚪ -29.43% |
| `Emit` | `npu2-Emit-eight_carried` | `Latency MAD` | 2.66 µs | 8.03 µs | ⚪ +202.47% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Bandwidth` | 11.66 GB/s | 10.70 GB/s | 🔴 -8.28% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Latency` | 2966.93 µs | 3234.80 µs | 🔴 +9.03% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Latency MAD` | 7.07 µs | 10.26 µs | ⚪ +45.12% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Throughput` | 6514.26 GOP/s | 5974.82 GOP/s | 🔴 -8.28% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Bandwidth` | 7.13 GB/s | 12.83 GB/s | 🟢 +79.91% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency` | 3529.74 µs | 1961.95 µs | 🟢 -44.42% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 55.82 µs | 7.22 µs | ⚪ -87.06% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Throughput` | 4867.18 GOP/s | 8756.51 GOP/s | 🟢 +79.91% |
| `GEMV` | `npu2-GEMV-M_1536-K_12288-num_aie_columns_8-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 7.40 µs | 1.66 µs | ⚪ -77.60% |
| `GEMV` | `npu2-GEMV-M_2048-K_8192-num_aie_columns_8-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 15.88 µs | 12.58 µs | ⚪ -20.79% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 7.98 µs | 19.24 µs | ⚪ +141.27% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 3.78 µs | 4.52 µs | ⚪ +19.78% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 3.70 µs | 6.76 µs | ⚪ +82.56% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.56 µs | 1.70 µs | ⚪ -52.19% |
| `Limbs` | `npu2-Limbs-rows_4096-line_320-num_aie_columns_8` | `Latency MAD` | 6.28 µs | 6.81 µs | ⚪ +8.54% |
| `Log` | `npu2-Log-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 1.77 µs | 38.07 µs | ⚪ +2046.43% |
| `MHA` | `npu2-MHA-num_heads_1-seq_len_16384-num_pipelines_8` | `Latency MAD` | 49.06 µs | 77.19 µs | ⚪ +57.34% |
| `MHA` | `npu2-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_8` | `Latency MAD` | 188.96 µs | 78.39 µs | ⚪ -58.51% |
| `Magnitude` | `npu2-Magnitude-rows_4096-width_640-num_aie_columns_8` | `Latency MAD` | 9.07 µs | 2.64 µs | ⚪ -70.90% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Bandwidth` | 0.17 GB/s | 0.18 GB/s | 🟢 +7.60% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency` | 96.34 µs | 89.54 µs | 🟢 -7.07% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 2.01 µs | 2.28 µs | ⚪ +13.46% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 1.57 µs | 9.62 µs | ⚪ +513.42% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 5.41 µs | 4.99 µs | ⚪ -7.59% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 1.58 µs | 5.88 µs | ⚪ +272.72% |
| `Resample` | `npu2-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 22.49 µs | 34.13 µs | ⚪ +51.74% |
| `ResampleTaps` | `npu2-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 1.48 µs | 1.27 µs | ⚪ -14.57% |
| `RoPE` | `npu2-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 1.26 µs | 3.69 µs | ⚪ +193.72% |
| `RowwiseAdd` | `npu2-RowwiseAdd-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 4.13 µs | 5.49 µs | ⚪ +32.90% |
| `RowwiseMul` | `npu2-RowwiseMul-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 10.64 µs | 2.99 µs | ⚪ -71.92% |
| `Sample` | `npu2-Sample-llama` | `Latency MAD` | 2.67 µs | 3.00 µs | ⚪ +12.19% |
| `SelectiveScan` | `npu2-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 6.86 µs | 8.61 µs | ⚪ +25.50% |
| `SiLU` | `npu2-SiLU-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 14.31 µs | 5.27 µs | ⚪ -63.21% |
| `Sigmoid` | `npu2-Sigmoid-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.15 µs | 9.76 µs | ⚪ +210.15% |
| `Softmax` | `npu2-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 1.32 µs | 1.24 µs | ⚪ -6.01% |
| `Tanh` | `npu2-Tanh-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 1.52 µs | 2.31 µs | ⚪ +52.52% |
| `flm.DequantBFP` | `npu2-flm.DequantBFP-K_6144-N_1536` | `Latency MAD` | 11.95 µs | 20.27 µs | ⚪ +69.61% |
| `flm.LMHead` | `npu2-flm.LMHead-dim_1536-vocab_262144-softcap_30.0` | `Latency MAD` | 33.54 µs | 16.61 µs | ⚪ -50.47% |
| `flm/gemm` | `M_1024-K_1536-N_6144-epilogue_none` | `Latency MAD` | 1.40 µs | 1.94 µs | ⚪ +39.16% |
| `flm/gemm` | `npu2-M_1024-K_1536-N_6144-epilogue_none-rounding_conv_even` | `Latency MAD` | 6.82 µs | 2.42 µs | ⚪ -64.53% |
| `flm/gemm` | `npu2-M_1024-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 4.70 µs | 6.66 µs | ⚪ +41.63% |
| `flm/gemm` | `npu2-M_2048-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 7.60 µs | 11.39 µs | ⚪ +49.85% |
| `flm/layer` | `gemma4_e2b-global-700` | `Latency MAD` | 14.18 µs | 12.93 µs | ⚪ -8.83% |
| `flm/layer` | `gemma4_e2b-swa-700` | `Latency MAD` | 10.62 µs | 1.89 µs | ⚪ -82.18% |
| `flm/prefill_attn` | `kind_attn-L_begin_0-L_end_512-max_l_1024-num_kv_heads_1` | `Latency MAD` | 6.87 µs | 15.14 µs | ⚪ +120.50% |
| `flm/prefill_attn` | `kind_swa-L_begin_512-L_end_1024-max_l_2048-num_kv_heads_1` | `Latency MAD` | 3.17 µs | 7.79 µs | ⚪ +145.61% |
| `mha_prefill_lxl` | `separate-core-causal-defaults` | `Latency MAD` | 47.92 µs | 44.81 µs | ⚪ -6.50% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 55.17 µs | 63.27 µs | ⚪ +14.66% |
| `mha_prefill_lxl` | `separate-core-unmasked-defaults` | `Latency MAD` | 40.71 µs | 31.93 µs | ⚪ -21.57% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 54.38 µs | 15.57 µs | ⚪ -71.36% |
| `mha_prefill_lxl` | `separate-projected-causal-defaults` | `Latency MAD` | 41.93 µs | 45.41 µs | ⚪ +8.30% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 57.90 µs | 65.15 µs | ⚪ +12.53% |
| `mha_prefill_lxl` | `separate-projected-unmasked-defaults` | `Latency MAD` | 34.30 µs | 38.84 µs | ⚪ +13.23% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 84.39 µs | 38.90 µs | ⚪ -53.90% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency MAD` | 41.50 µs | 116.56 µs | ⚪ +180.88% |
| `mha_prefill_lxl` | `single-core-causal-profile` | `Latency MAD` | 13.11 µs | 524.35 µs | ⚪ +3898.23% |
| `mha_prefill_lxl` | `single-core-unmasked-defaults` | `Latency MAD` | 28.81 µs | 2.42 µs | ⚪ -91.58% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency` | 5597.34 µs | 4690.35 µs | 🟢 -16.20% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency MAD` | 4.15 µs | 5.76 µs | ⚪ +38.74% |
| `mha_prefill_lxl` | `single-projected-causal-defaults` | `Latency MAD` | 3.17 µs | 611.03 µs | ⚪ +19202.89% |
| `mha_prefill_lxl` | `single-projected-causal-profile` | `Latency MAD` | 124.79 µs | 10.83 µs | ⚪ -91.32% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency` | 4995.80 µs | 5992.75 µs | 🔴 +19.96% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency MAD` | 0.57 µs | 5.43 µs | ⚪ +849.34% |
| `mha_prefill_lxl` | `single-projected-unmasked-profile` | `Latency MAD` | 26.59 µs | 541.66 µs | ⚪ +1937.07% |

