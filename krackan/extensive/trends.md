# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu2-AXPY-size_8388608-num_aie_columns_8-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 8.48 µs | 10.13 µs | ⚪ +19.55% |
| `Clamp` | `npu2-Clamp-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 9.82 µs | 2.47 µs | ⚪ -74.85% |
| `DepthwiseConv1d` | `npu2-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_8` | `Latency MAD` | 17.76 µs | 1.85 µs | ⚪ -89.56% |
| `ElementwiseAdd` | `npu2-ElementwiseAdd-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 7.00 µs | 9.18 µs | ⚪ +31.13% |
| `ElementwiseMul` | `npu2-ElementwiseMul-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 11.53 µs | 8.51 µs | ⚪ -26.16% |
| `Emit` | `npu2-Emit-eight_carried` | `Latency MAD` | 2.08 µs | 3.13 µs | ⚪ +50.29% |
| `GELU` | `npu2-GELU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 6.46 µs | 5.04 µs | ⚪ -21.95% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Bandwidth` | 11.68 GB/s | 10.68 GB/s | 🔴 -8.57% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Latency` | 2962.48 µs | 3240.26 µs | 🔴 +9.38% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Latency MAD` | 5.67 µs | 10.83 µs | ⚪ +91.00% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Throughput` | 6524.04 GOP/s | 5964.75 GOP/s | 🔴 -8.57% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Bandwidth` | 8.74 GB/s | 8.28 GB/s | 🔴 -5.30% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency` | 2878.28 µs | 3039.48 µs | 🔴 +5.60% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 13.87 µs | 55.88 µs | ⚪ +302.87% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Throughput` | 5968.80 GOP/s | 5652.23 GOP/s | 🔴 -5.30% |
| `GEMV` | `npu2-GEMV-M_1536-K_12288-num_aie_columns_8-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 22.98 µs | 11.11 µs | ⚪ -51.67% |
| `GEMV` | `npu2-GEMV-M_2048-K_8192-num_aie_columns_8-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 2.28 µs | 5.60 µs | ⚪ +145.01% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 16.70 µs | 4.33 µs | ⚪ -74.08% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 8.33 µs | 3.42 µs | ⚪ -58.97% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 4.05 µs | 2.86 µs | ⚪ -29.47% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.66 µs | 4.78 µs | ⚪ +30.65% |
| `Limbs` | `npu2-Limbs-rows_4096-line_320-num_aie_columns_8` | `Latency MAD` | 6.19 µs | 8.31 µs | ⚪ +34.23% |
| `Log` | `npu2-Log-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 9.24 µs | 4.93 µs | ⚪ -46.59% |
| `MHA` | `npu2-MHA-num_heads_1-seq_len_16384-num_pipelines_8` | `Latency MAD` | 66.93 µs | 81.21 µs | ⚪ +21.33% |
| `MHA` | `npu2-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_8` | `Latency MAD` | 108.21 µs | 73.29 µs | ⚪ -32.27% |
| `Magnitude` | `npu2-Magnitude-rows_4096-width_640-num_aie_columns_8` | `Latency MAD` | 2.39 µs | 0.85 µs | ⚪ -64.41% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 2.58 µs | 7.18 µs | ⚪ +178.43% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 1.91 µs | 5.15 µs | ⚪ +169.94% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 3.14 µs | 2.32 µs | ⚪ -26.04% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 2.65 µs | 2.22 µs | ⚪ -16.26% |
| `ReLU` | `npu2-ReLU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 2.94 µs | 2.71 µs | ⚪ -7.86% |
| `Resample` | `npu2-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 20.32 µs | 29.15 µs | ⚪ +43.43% |
| `ResampleTaps` | `npu2-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 2.63 µs | 24.17 µs | ⚪ +820.80% |
| `RoPE` | `npu2-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 4.86 µs | 1.51 µs | ⚪ -68.98% |
| `RowwiseAdd` | `npu2-RowwiseAdd-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 1.88 µs | 11.38 µs | ⚪ +504.27% |
| `RowwiseMul` | `npu2-RowwiseMul-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 7.65 µs | 5.61 µs | ⚪ -26.73% |
| `Sample` | `npu2-Sample-llama` | `Latency MAD` | 1.69 µs | 6.72 µs | ⚪ +297.11% |
| `SelectiveScan` | `npu2-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 9.73 µs | 6.44 µs | ⚪ -33.81% |
| `SiLU` | `npu2-SiLU-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 5.03 µs | 3.44 µs | ⚪ -31.58% |
| `Sigmoid` | `npu2-Sigmoid-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 4.46 µs | 4.04 µs | ⚪ -9.42% |
| `Tanh` | `npu2-Tanh-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 5.64 µs | 1.10 µs | ⚪ -80.46% |
| `flm.DequantBFP` | `npu2-flm.DequantBFP-K_6144-N_1536` | `Latency MAD` | 11.36 µs | 14.37 µs | ⚪ +26.45% |
| `flm.LMHead` | `npu2-flm.LMHead-dim_1536-vocab_262144-softcap_30.0` | `Latency MAD` | 22.66 µs | 28.33 µs | ⚪ +25.05% |
| `flm/gemm` | `M_1024-K_1536-N_6144-epilogue_none` | `Latency MAD` | 1.58 µs | 2.11 µs | ⚪ +33.59% |
| `flm/gemm` | `npu2-M_1024-K_1536-N_6144-epilogue_none-rounding_conv_even` | `Latency MAD` | 3.61 µs | 2.14 µs | ⚪ -40.68% |
| `flm/gemm` | `npu2-M_1024-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 16.11 µs | 4.74 µs | ⚪ -70.55% |
| `flm/gemm` | `npu2-M_2048-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 4.52 µs | 40.80 µs | ⚪ +802.90% |
| `flm/layer` | `gemma4_e2b-global-700` | `Latency MAD` | 4.40 µs | 15.92 µs | ⚪ +261.94% |
| `flm/layer` | `gemma4_e2b-swa-700` | `Latency MAD` | 15.81 µs | 14.43 µs | ⚪ -8.71% |
| `flm/prefill_attn` | `kind_attn-L_begin_0-L_end_512-max_l_1024-num_kv_heads_1` | `Latency MAD` | 9.59 µs | 3.03 µs | ⚪ -68.39% |
| `flm/prefill_attn` | `kind_swa-L_begin_512-L_end_1024-max_l_2048-num_kv_heads_1` | `Latency MAD` | 1.67 µs | 4.95 µs | ⚪ +195.85% |
| `mha_prefill_lxl` | `separate-core-causal-defaults` | `Latency MAD` | 100.83 µs | 68.45 µs | ⚪ -32.12% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 114.48 µs | 78.01 µs | ⚪ -31.85% |
| `mha_prefill_lxl` | `separate-core-unmasked-defaults` | `Latency MAD` | 70.58 µs | 88.55 µs | ⚪ +25.47% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 291.08 µs | 148.42 µs | ⚪ -49.01% |
| `mha_prefill_lxl` | `separate-projected-causal-defaults` | `Latency MAD` | 31.22 µs | 79.60 µs | ⚪ +154.96% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 132.25 µs | 54.17 µs | ⚪ -59.04% |
| `mha_prefill_lxl` | `separate-projected-unmasked-defaults` | `Latency MAD` | 75.08 µs | 63.82 µs | ⚪ -15.00% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 80.08 µs | 71.14 µs | ⚪ -11.16% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency` | 4995.24 µs | 4209.31 µs | 🟢 -15.73% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency MAD` | 1.19 µs | 3.37 µs | ⚪ +182.73% |
| `mha_prefill_lxl` | `single-core-causal-profile` | `Latency` | 5247.62 µs | 6168.07 µs | 🔴 +17.54% |
| `mha_prefill_lxl` | `single-core-causal-profile` | `Latency MAD` | 4.77 µs | 11.82 µs | ⚪ +147.79% |
| `mha_prefill_lxl` | `single-core-unmasked-defaults` | `Latency` | 4994.46 µs | 3535.39 µs | 🟢 -29.21% |
| `mha_prefill_lxl` | `single-core-unmasked-defaults` | `Latency MAD` | 3.42 µs | 2.74 µs | ⚪ -19.92% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency MAD` | 6.31 µs | 4.05 µs | ⚪ -35.88% |
| `mha_prefill_lxl` | `single-projected-causal-defaults` | `Latency MAD` | 20.33 µs | 18.03 µs | ⚪ -11.34% |
| `mha_prefill_lxl` | `single-projected-causal-profile` | `Latency MAD` | 6.15 µs | 5.65 µs | ⚪ -8.16% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency MAD` | 4.06 µs | 201.36 µs | ⚪ +4856.64% |
| `mha_prefill_lxl` | `single-projected-unmasked-profile` | `Latency MAD` | 14.00 µs | 3.76 µs | ⚪ -73.12% |

