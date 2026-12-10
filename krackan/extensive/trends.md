# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu2-AXPY-size_8388608-num_aie_columns_8-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 2.84 µs | 10.03 µs | ⚪ +253.27% |
| `Clamp` | `npu2-Clamp-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 2.17 µs | 2.77 µs | ⚪ +27.70% |
| `Copy` | `npu2-Copy-bench_flat_4mi` | `Latency MAD` | 17.79 µs | 1.74 µs | ⚪ -90.23% |
| `DepthwiseConv1d` | `npu2-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_8` | `Latency MAD` | 1.30 µs | 3.21 µs | ⚪ +147.42% |
| `ElementwiseMul` | `npu2-ElementwiseMul-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 1.99 µs | 11.32 µs | ⚪ +467.92% |
| `Emit` | `npu2-Emit-eight_carried` | `Latency MAD` | 8.03 µs | 2.26 µs | ⚪ -71.87% |
| `GELU` | `npu2-GELU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 1.90 µs | 2.44 µs | ⚪ +28.45% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Bandwidth` | 10.70 GB/s | 8.99 GB/s | 🔴 -15.92% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Latency` | 3234.80 µs | 3847.47 µs | 🔴 +18.94% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Latency MAD` | 10.26 µs | 74.86 µs | ⚪ +629.34% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Throughput` | 5974.82 GOP/s | 5023.39 GOP/s | 🔴 -15.92% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Bandwidth` | 12.83 GB/s | 8.73 GB/s | 🔴 -31.94% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency` | 1961.95 µs | 2882.79 µs | 🔴 +46.93% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 7.22 µs | 46.89 µs | ⚪ +549.03% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Throughput` | 8756.51 GOP/s | 5959.46 GOP/s | 🔴 -31.94% |
| `GEMV` | `npu2-GEMV-M_1536-K_12288-num_aie_columns_8-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 1.66 µs | 8.75 µs | ⚪ +427.40% |
| `GEMV` | `npu2-GEMV-M_2048-K_8192-num_aie_columns_8-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 12.58 µs | 7.89 µs | ⚪ -37.24% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 19.24 µs | 13.65 µs | ⚪ -29.08% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 6.76 µs | 3.62 µs | ⚪ -46.50% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 1.70 µs | 5.42 µs | ⚪ +218.29% |
| `Log` | `npu2-Log-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 38.07 µs | 33.14 µs | ⚪ -12.95% |
| `MHA` | `npu2-MHA-num_heads_1-seq_len_16384-num_pipelines_8` | `Latency MAD` | 77.19 µs | 50.15 µs | ⚪ -35.03% |
| `MHA` | `npu2-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_8` | `Latency MAD` | 78.39 µs | 93.52 µs | ⚪ +19.31% |
| `Magnitude` | `npu2-Magnitude-rows_4096-width_640-num_aie_columns_8` | `Latency MAD` | 2.64 µs | 3.67 µs | ⚪ +38.88% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Bandwidth` | 0.18 GB/s | 0.17 GB/s | 🔴 -8.19% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency` | 89.54 µs | 97.52 µs | 🔴 +8.92% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 2.28 µs | 1.61 µs | ⚪ -29.22% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 9.62 µs | 2.21 µs | ⚪ -77.03% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 4.99 µs | 3.32 µs | ⚪ -33.51% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 5.88 µs | 1.90 µs | ⚪ -67.63% |
| `ReLU` | `npu2-ReLU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 2.39 µs | 1.86 µs | ⚪ -22.22% |
| `Resample` | `npu2-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 34.13 µs | 30.15 µs | ⚪ -11.66% |
| `ResampleTaps` | `npu2-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 1.27 µs | 1.07 µs | ⚪ -15.79% |
| `RoPE` | `npu2-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 3.69 µs | 1.26 µs | ⚪ -65.79% |
| `RowwiseAdd` | `npu2-RowwiseAdd-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 5.49 µs | 7.30 µs | ⚪ +33.15% |
| `RowwiseMul` | `npu2-RowwiseMul-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 2.99 µs | 4.28 µs | ⚪ +43.25% |
| `Sample` | `npu2-Sample-llama` | `Latency MAD` | 3.00 µs | 1.56 µs | ⚪ -47.82% |
| `SelectiveScan` | `npu2-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 8.61 µs | 5.45 µs | ⚪ -36.68% |
| `SiLU` | `npu2-SiLU-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 5.27 µs | 7.56 µs | ⚪ +43.56% |
| `Sigmoid` | `npu2-Sigmoid-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 9.76 µs | 16.39 µs | ⚪ +67.91% |
| `Softmax` | `npu2-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 1.24 µs | 1.43 µs | ⚪ +15.33% |
| `Tanh` | `npu2-Tanh-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 2.31 µs | 3.21 µs | ⚪ +38.54% |
| `flm.DequantBFP` | `npu2-flm.DequantBFP-K_6144-N_1536` | `Latency MAD` | 20.27 µs | 4.93 µs | ⚪ -75.66% |
| `flm.LMHead` | `npu2-flm.LMHead-dim_1536-vocab_262144-softcap_30.0` | `Latency MAD` | 16.61 µs | 31.59 µs | ⚪ +90.15% |
| `flm/gemm` | `M_1024-K_1536-N_6144-epilogue_none` | `Latency MAD` | 1.94 µs | 1.65 µs | ⚪ -15.23% |
| `flm/gemm` | `npu2-M_1024-K_1536-N_6144-epilogue_none-rounding_conv_even` | `Latency MAD` | 2.42 µs | 1.99 µs | ⚪ -17.60% |
| `flm/gemm` | `npu2-M_1024-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 6.66 µs | 14.70 µs | ⚪ +120.67% |
| `flm/layer` | `gemma4_e2b-global-700` | `Latency MAD` | 12.93 µs | 15.71 µs | ⚪ +21.50% |
| `flm/layer` | `gemma4_e2b-swa-700` | `Latency MAD` | 1.89 µs | 7.59 µs | ⚪ +301.06% |
| `flm/prefill_attn` | `kind_attn-L_begin_0-L_end_512-max_l_1024-num_kv_heads_1` | `Latency MAD` | 15.14 µs | 5.98 µs | ⚪ -60.53% |
| `flm/prefill_attn` | `kind_swa-L_begin_512-L_end_1024-max_l_2048-num_kv_heads_1` | `Latency MAD` | 7.79 µs | 6.69 µs | ⚪ -14.14% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 63.27 µs | 40.44 µs | ⚪ -36.08% |
| `mha_prefill_lxl` | `separate-core-unmasked-defaults` | `Latency MAD` | 31.93 µs | 10.37 µs | ⚪ -67.51% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 15.57 µs | 19.59 µs | ⚪ +25.77% |
| `mha_prefill_lxl` | `separate-projected-causal-defaults` | `Latency MAD` | 45.41 µs | 224.51 µs | ⚪ +394.45% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 65.15 µs | 45.46 µs | ⚪ -30.23% |
| `mha_prefill_lxl` | `separate-projected-unmasked-defaults` | `Latency MAD` | 38.84 µs | 69.46 µs | ⚪ +78.85% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 38.90 µs | 181.54 µs | ⚪ +366.64% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency` | 5799.56 µs | 4194.61 µs | 🟢 -27.67% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency MAD` | 116.56 µs | 6.24 µs | ⚪ -94.65% |
| `mha_prefill_lxl` | `single-core-causal-profile` | `Latency MAD` | 524.35 µs | 418.48 µs | ⚪ -20.19% |
| `mha_prefill_lxl` | `single-core-unmasked-defaults` | `Latency` | 4995.89 µs | 3522.63 µs | 🟢 -29.49% |
| `mha_prefill_lxl` | `single-core-unmasked-defaults` | `Latency MAD` | 2.42 µs | 3.35 µs | ⚪ +38.23% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency MAD` | 5.76 µs | 4.46 µs | ⚪ -22.45% |
| `mha_prefill_lxl` | `single-projected-causal-defaults` | `Latency MAD` | 611.03 µs | 3.93 µs | ⚪ -99.36% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency MAD` | 5.43 µs | 35.23 µs | ⚪ +549.29% |
| `mha_prefill_lxl` | `single-projected-unmasked-profile` | `Latency MAD` | 541.66 µs | 27.08 µs | ⚪ -95.00% |

