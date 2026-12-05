# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu2-AXPY-size_8388608-num_aie_columns_8-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 2.22 µs | 13.57 µs | ⚪ +509.84% |
| `Clamp` | `npu2-Clamp-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 6.12 µs | 4.31 µs | ⚪ -29.48% |
| `Copy` | `npu2-Copy-bench_flat_4mi` | `Latency MAD` | 2.70 µs | 5.93 µs | ⚪ +119.46% |
| `DepthwiseConv1d` | `npu2-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_8` | `Latency MAD` | 1.53 µs | 5.58 µs | ⚪ +265.25% |
| `ElementwiseAdd` | `npu2-ElementwiseAdd-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 7.98 µs | 9.54 µs | ⚪ +19.59% |
| `Emit` | `npu2-Emit-eight_carried` | `Latency MAD` | 4.41 µs | 5.88 µs | ⚪ +33.44% |
| `GELU` | `npu2-GELU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 12.03 µs | 3.84 µs | ⚪ -68.05% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Latency MAD` | 14.01 µs | 221.58 µs | ⚪ +1481.37% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Bandwidth` | 8.62 GB/s | 6.73 GB/s | 🔴 -21.88% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency` | 2920.75 µs | 3738.75 µs | 🔴 +28.01% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 44.53 µs | 28.52 µs | ⚪ -35.95% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Throughput` | 5882.00 GOP/s | 4595.08 GOP/s | 🔴 -21.88% |
| `GEMV` | `npu2-GEMV-M_1536-K_12288-num_aie_columns_8-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 1.93 µs | 14.30 µs | ⚪ +639.46% |
| `GEMV` | `npu2-GEMV-M_2048-K_8192-num_aie_columns_8-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 1.75 µs | 15.92 µs | ⚪ +807.93% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 1.26 µs | 2.54 µs | ⚪ +101.66% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 1.15 µs | 10.67 µs | ⚪ +829.49% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 2.95 µs | 2.04 µs | ⚪ -30.78% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 4.46 µs | 3.21 µs | ⚪ -28.17% |
| `Log` | `npu2-Log-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 7.37 µs | 17.67 µs | ⚪ +139.83% |
| `MHA` | `npu2-MHA-num_heads_1-seq_len_16384-num_pipelines_8` | `Latency MAD` | 25.50 µs | 49.65 µs | ⚪ +94.70% |
| `MHA` | `npu2-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_8` | `Latency MAD` | 105.16 µs | 81.94 µs | ⚪ -22.08% |
| `Magnitude` | `npu2-Magnitude-rows_4096-width_640-num_aie_columns_8` | `Latency MAD` | 6.30 µs | 2.09 µs | ⚪ -66.76% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 6.47 µs | 1.64 µs | ⚪ -74.68% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 7.38 µs | 6.32 µs | ⚪ -14.38% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.18 µs | 7.16 µs | ⚪ +125.20% |
| `ReLU` | `npu2-ReLU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 2.58 µs | 6.43 µs | ⚪ +149.81% |
| `ResampleTaps` | `npu2-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 3.45 µs | 2.20 µs | ⚪ -36.27% |
| `RoPE` | `npu2-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 3.06 µs | 1.93 µs | ⚪ -36.73% |
| `RowwiseAdd` | `npu2-RowwiseAdd-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 2.86 µs | 5.40 µs | ⚪ +88.75% |
| `RowwiseMul` | `npu2-RowwiseMul-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 12.22 µs | 2.33 µs | ⚪ -80.93% |
| `Sample` | `npu2-Sample-llama` | `Latency MAD` | 0.99 µs | 1.26 µs | ⚪ +26.83% |
| `SelectiveScan` | `npu2-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 11.69 µs | 5.87 µs | ⚪ -49.79% |
| `SiLU` | `npu2-SiLU-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 5.70 µs | 2.54 µs | ⚪ -55.52% |
| `Sigmoid` | `npu2-Sigmoid-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 1.79 µs | 1.92 µs | ⚪ +7.25% |
| `Softmax` | `npu2-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 2.29 µs | 1.81 µs | ⚪ -21.19% |
| `Tanh` | `npu2-Tanh-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.84 µs | 2.18 µs | ⚪ -43.28% |
| `flm.DequantBFP` | `npu2-flm.DequantBFP-K_6144-N_1536` | `Latency MAD` | 13.93 µs | 11.73 µs | ⚪ -15.83% |
| `flm.LMHead` | `npu2-flm.LMHead-dim_1536-vocab_262144-softcap_30.0` | `Latency MAD` | 26.05 µs | 27.43 µs | ⚪ +5.29% |
| `flm/gemm` | `M_1024-K_1536-N_6144-epilogue_none` | `Latency MAD` | 0.83 µs | 10.32 µs | ⚪ +1149.39% |
| `flm/gemm` | `npu2-M_1024-K_1536-N_6144-epilogue_none-rounding_conv_even` | `Latency MAD` | 1.50 µs | 12.17 µs | ⚪ +712.62% |
| `flm/gemm` | `npu2-M_1024-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 5.23 µs | 4.45 µs | ⚪ -14.86% |
| `flm/gemm` | `npu2-M_2048-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 208.13 µs | 16.03 µs | ⚪ -92.30% |
| `flm/layer` | `gemma4_e2b-global-700` | `Latency MAD` | 13.91 µs | 12.76 µs | ⚪ -8.25% |
| `flm/layer` | `gemma4_e2b-swa-700` | `Latency MAD` | 10.15 µs | 13.65 µs | ⚪ +34.43% |
| `flm/prefill_attn` | `kind_attn-L_begin_0-L_end_512-max_l_1024-num_kv_heads_1` | `Latency MAD` | 7.17 µs | 5.90 µs | ⚪ -17.76% |
| `flm/prefill_attn` | `kind_swa-L_begin_512-L_end_1024-max_l_2048-num_kv_heads_1` | `Latency MAD` | 9.15 µs | 3.68 µs | ⚪ -59.82% |
| `mha_prefill_lxl` | `separate-core-causal-defaults` | `Latency MAD` | 75.85 µs | 33.96 µs | ⚪ -55.22% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 40.20 µs | 102.85 µs | ⚪ +155.84% |
| `mha_prefill_lxl` | `separate-core-unmasked-defaults` | `Latency MAD` | 109.21 µs | 102.47 µs | ⚪ -6.17% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 33.58 µs | 44.79 µs | ⚪ +33.36% |
| `mha_prefill_lxl` | `separate-projected-causal-defaults` | `Latency MAD` | 27.26 µs | 29.60 µs | ⚪ +8.56% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 66.69 µs | 277.58 µs | ⚪ +316.21% |
| `mha_prefill_lxl` | `separate-projected-unmasked-defaults` | `Latency MAD` | 42.05 µs | 28.89 µs | ⚪ -31.30% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 86.01 µs | 37.11 µs | ⚪ -56.85% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency MAD` | 3.09 µs | 1.91 µs | ⚪ -37.99% |
| `mha_prefill_lxl` | `single-core-causal-profile` | `Latency MAD` | 31.46 µs | 600.30 µs | ⚪ +1808.16% |
| `mha_prefill_lxl` | `single-core-unmasked-defaults` | `Latency MAD` | 370.54 µs | 2.18 µs | ⚪ -99.41% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency` | 4683.54 µs | 5607.80 µs | 🔴 +19.73% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency MAD` | 2.88 µs | 5.31 µs | ⚪ +84.14% |
| `mha_prefill_lxl` | `single-projected-causal-defaults` | `Latency MAD` | 4.11 µs | 429.86 µs | ⚪ +10365.19% |
| `mha_prefill_lxl` | `single-projected-causal-profile` | `Latency MAD` | 6.39 µs | 135.66 µs | ⚪ +2023.96% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency` | 4673.27 µs | 5990.03 µs | 🔴 +28.18% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency MAD` | 2.18 µs | 377.00 µs | ⚪ +17165.74% |
| `mha_prefill_lxl` | `single-projected-unmasked-profile` | `Latency MAD` | 7.38 µs | 193.67 µs | ⚪ +2522.64% |

