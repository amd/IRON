# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu2-AXPY-size_8388608-num_aie_columns_8-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 11.52 µs | 8.51 µs | ⚪ -26.14% |
| `Clamp` | `npu2-Clamp-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 6.39 µs | 12.01 µs | ⚪ +87.84% |
| `Copy` | `npu2-Copy-bench_flat_4mi` | `Latency MAD` | 2.66 µs | 2.81 µs | ⚪ +5.66% |
| `DepthwiseConv1d` | `npu2-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_8` | `Latency MAD` | 1.83 µs | 1.34 µs | ⚪ -26.70% |
| `ElementwiseAdd` | `npu2-ElementwiseAdd-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 8.17 µs | 8.59 µs | ⚪ +5.21% |
| `ElementwiseMul` | `npu2-ElementwiseMul-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 6.47 µs | 7.63 µs | ⚪ +18.04% |
| `Emit` | `npu2-Emit-eight_carried` | `Latency MAD` | 2.08 µs | 3.15 µs | ⚪ +51.36% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Bandwidth` | 11.67 GB/s | 9.99 GB/s | 🔴 -14.43% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Latency` | 2965.37 µs | 3465.44 µs | 🔴 +16.86% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Latency MAD` | 39.96 µs | 10.29 µs | ⚪ -74.24% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Throughput` | 6517.69 GOP/s | 5577.18 GOP/s | 🔴 -14.43% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 15.63 µs | 63.94 µs | ⚪ +309.11% |
| `GEMV` | `npu2-GEMV-M_1536-K_12288-num_aie_columns_8-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 11.52 µs | 15.44 µs | ⚪ +34.04% |
| `GEMV` | `npu2-GEMV-M_2048-K_8192-num_aie_columns_8-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 15.95 µs | 10.75 µs | ⚪ -32.58% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 15.07 µs | 10.80 µs | ⚪ -28.38% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 6.10 µs | 10.38 µs | ⚪ +70.32% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 3.26 µs | 4.52 µs | ⚪ +38.53% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.80 µs | 2.32 µs | ⚪ -38.87% |
| `Limbs` | `npu2-Limbs-rows_4096-line_320-num_aie_columns_8` | `Latency MAD` | 13.22 µs | 9.62 µs | ⚪ -27.23% |
| `Log` | `npu2-Log-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.98 µs | 14.32 µs | ⚪ +259.50% |
| `MHA` | `npu2-MHA-num_heads_1-seq_len_16384-num_pipelines_8` | `Latency MAD` | 20.61 µs | 52.75 µs | ⚪ +155.96% |
| `MHA` | `npu2-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_8` | `Latency MAD` | 107.19 µs | 88.17 µs | ⚪ -17.75% |
| `Magnitude` | `npu2-Magnitude-rows_4096-width_640-num_aie_columns_8` | `Latency MAD` | 1.95 µs | 1.27 µs | ⚪ -34.89% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 5.48 µs | 1.25 µs | ⚪ -77.26% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 1.37 µs | 1.75 µs | ⚪ +28.19% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 1.92 µs | 5.85 µs | ⚪ +204.90% |
| `ReLU` | `npu2-ReLU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 4.46 µs | 3.64 µs | ⚪ -18.31% |
| `Resample` | `npu2-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 16.01 µs | 15.06 µs | ⚪ -5.95% |
| `ResampleTaps` | `npu2-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 6.16 µs | 0.85 µs | ⚪ -86.17% |
| `RoPE` | `npu2-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 3.25 µs | 2.61 µs | ⚪ -19.76% |
| `RowwiseAdd` | `npu2-RowwiseAdd-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 8.11 µs | 3.79 µs | ⚪ -53.27% |
| `RowwiseMul` | `npu2-RowwiseMul-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 8.55 µs | 4.39 µs | ⚪ -48.65% |
| `Sample` | `npu2-Sample-llama` | `Latency MAD` | 1.30 µs | 4.03 µs | ⚪ +209.72% |
| `SelectiveScan` | `npu2-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 11.24 µs | 13.09 µs | ⚪ +16.41% |
| `SiLU` | `npu2-SiLU-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 3.94 µs | 4.93 µs | ⚪ +25.21% |
| `Sigmoid` | `npu2-Sigmoid-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 4.85 µs | 4.31 µs | ⚪ -11.05% |
| `Softmax` | `npu2-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 1.71 µs | 1.12 µs | ⚪ -34.78% |
| `Tanh` | `npu2-Tanh-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.58 µs | 1.38 µs | ⚪ -61.49% |
| `flm.DequantBFP` | `npu2-flm.DequantBFP-K_6144-N_1536` | `Latency MAD` | 6.71 µs | 3.70 µs | ⚪ -44.88% |
| `flm.LMHead` | `npu2-flm.LMHead-dim_1536-vocab_262144-softcap_30.0` | `Latency MAD` | 22.68 µs | 37.98 µs | ⚪ +67.46% |
| `flm/gemm` | `M_1024-K_1536-N_6144-epilogue_none` | `Latency MAD` | 1.02 µs | 2.05 µs | ⚪ +100.98% |
| `flm/gemm` | `npu2-M_1024-K_1536-N_6144-epilogue_none-rounding_conv_even` | `Latency MAD` | 1.93 µs | 2.20 µs | ⚪ +13.76% |
| `flm/gemm` | `npu2-M_1024-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 5.51 µs | 3.78 µs | ⚪ -31.44% |
| `flm/gemm` | `npu2-M_2048-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 16.16 µs | 10.92 µs | ⚪ -32.43% |
| `flm/layer` | `gemma4_e2b-global-700` | `Latency MAD` | 8.50 µs | 3.73 µs | ⚪ -56.11% |
| `flm/layer` | `gemma4_e2b-swa-700` | `Latency MAD` | 11.98 µs | 10.18 µs | ⚪ -15.02% |
| `flm/prefill_attn` | `kind_attn-L_begin_0-L_end_512-max_l_1024-num_kv_heads_1` | `Latency MAD` | 2.22 µs | 5.08 µs | ⚪ +128.86% |
| `flm/prefill_attn` | `kind_swa-L_begin_512-L_end_1024-max_l_2048-num_kv_heads_1` | `Latency MAD` | 13.54 µs | 7.28 µs | ⚪ -46.21% |
| `mha_prefill_lxl` | `separate-core-causal-defaults` | `Latency MAD` | 59.14 µs | 38.20 µs | ⚪ -35.41% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 43.87 µs | 52.88 µs | ⚪ +20.54% |
| `mha_prefill_lxl` | `separate-core-unmasked-defaults` | `Latency MAD` | 55.94 µs | 210.01 µs | ⚪ +275.42% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 34.82 µs | 46.82 µs | ⚪ +34.49% |
| `mha_prefill_lxl` | `separate-projected-causal-defaults` | `Latency MAD` | 86.27 µs | 112.72 µs | ⚪ +30.66% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 184.82 µs | 226.72 µs | ⚪ +22.67% |
| `mha_prefill_lxl` | `separate-projected-unmasked-defaults` | `Latency MAD` | 69.83 µs | 47.91 µs | ⚪ -31.39% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 44.63 µs | 29.60 µs | ⚪ -33.68% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency` | 4959.77 µs | 4237.64 µs | 🟢 -14.56% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency MAD` | 207.44 µs | 27.65 µs | ⚪ -86.67% |
| `mha_prefill_lxl` | `single-core-causal-profile` | `Latency MAD` | 412.64 µs | 7.28 µs | ⚪ -98.24% |
| `mha_prefill_lxl` | `single-core-unmasked-defaults` | `Latency MAD` | 3.27 µs | 448.34 µs | ⚪ +13627.57% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency MAD` | 4.90 µs | 5.64 µs | ⚪ +15.10% |
| `mha_prefill_lxl` | `single-projected-causal-defaults` | `Latency` | 5421.13 µs | 6325.19 µs | 🔴 +16.68% |
| `mha_prefill_lxl` | `single-projected-causal-defaults` | `Latency MAD` | 3.30 µs | 8.77 µs | ⚪ +166.07% |
| `mha_prefill_lxl` | `single-projected-causal-profile` | `Latency MAD` | 153.73 µs | 13.37 µs | ⚪ -91.30% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency MAD` | 7.95 µs | 4.94 µs | ⚪ -37.91% |
| `mha_prefill_lxl` | `single-projected-unmasked-profile` | `Latency MAD` | 7.06 µs | 210.61 µs | ⚪ +2881.60% |

