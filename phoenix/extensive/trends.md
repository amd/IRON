# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Bandwidth` | 32.04 GB/s | 15.16 GB/s | 🔴 -52.68% |
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Latency` | 1571.07 µs | 3320.31 µs | 🔴 +111.34% |
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 11.74 µs | 484.58 µs | ⚪ +4026.92% |
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Throughput` | 10.68 GOP/s | 5.05 GOP/s | 🔴 -52.68% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 118.87 µs | 7.08 µs | ⚪ -94.04% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency MAD` | 172.04 µs | 6.92 µs | ⚪ -95.98% |
| `DepthwiseConv1d` | `npu1-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_4` | `Latency MAD` | 10.67 µs | 39.56 µs | ⚪ +270.98% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 789.21 µs | 529.11 µs | ⚪ -32.96% |
| `Emit` | `npu1-Emit-eight_carried` | `Latency MAD` | 12.52 µs | 3.03 µs | ⚪ -75.80% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 254.61 µs | 136.82 µs | ⚪ -46.26% |
| `GEMM` | `npu1-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 385.36 µs | 281.28 µs | ⚪ -27.01% |
| `GEMV` | `npu1-GEMV-M_1536-K_12288-num_aie_columns_4-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 165.58 µs | 74.80 µs | ⚪ -54.83% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Bandwidth` | 10.13 GB/s | 15.95 GB/s | 🟢 +57.50% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Latency` | 3315.01 µs | 2104.71 µs | 🟢 -36.51% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 315.63 µs | 22.50 µs | ⚪ -92.87% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Throughput` | 10.12 GOP/s | 15.94 GOP/s | 🟢 +57.50% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 117.85 µs | 266.63 µs | ⚪ +126.24% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Bandwidth` | 10.38 GB/s | 27.40 GB/s | 🟢 +163.97% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency` | 3234.65 µs | 1225.36 µs | 🟢 -62.12% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 279.26 µs | 28.02 µs | ⚪ -89.97% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Throughput` | 10.37 GOP/s | 27.38 GOP/s | 🟢 +163.97% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 441.97 µs | 503.09 µs | ⚪ +13.83% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 10.92 µs | 9.38 µs | ⚪ -14.13% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Latency MAD` | 7.51 µs | 15.46 µs | ⚪ +105.74% |
| `Log` | `npu1-Log-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 325.72 µs | 219.28 µs | ⚪ -32.68% |
| `MHA` | `npu1-MHA-num_heads_1-seq_len_16384-num_pipelines_4` | `Latency MAD` | 82.10 µs | 102.99 µs | ⚪ +25.44% |
| `MHA` | `npu1-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_4` | `Latency MAD` | 78.18 µs | 107.35 µs | ⚪ +37.31% |
| `Magnitude` | `npu1-Magnitude-rows_4096-width_640-num_aie_columns_4` | `Latency MAD` | 366.85 µs | 141.81 µs | ⚪ -61.34% |
| `Merge` | `npu1-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 1.84 µs | 19.87 µs | ⚪ +977.98% |
| `PatchPositions` | `npu1-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 34.84 µs | 9.48 µs | ⚪ -72.78% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 381.39 µs | 231.03 µs | ⚪ -39.42% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 11.43 GB/s | 29.64 GB/s | 🟢 +159.28% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 2935.04 µs | 1132.01 µs | 🟢 -61.43% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 661.50 µs | 11.10 µs | ⚪ -98.32% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 11.43 GOP/s | 29.64 GOP/s | 🟢 +159.28% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 384.23 µs | 309.52 µs | ⚪ -19.44% |
| `Resample` | `npu1-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 119.92 µs | 228.17 µs | ⚪ +90.26% |
| `ResampleTaps` | `npu1-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 75.01 µs | 20.14 µs | ⚪ -73.15% |
| `RoPE` | `npu1-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 13.38 µs | 14.33 µs | ⚪ +7.08% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Bandwidth` | 9.61 GB/s | 28.63 GB/s | 🟢 +197.79% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency` | 3491.02 µs | 1172.31 µs | 🟢 -66.42% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 352.73 µs | 11.19 µs | ⚪ -96.83% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Throughput` | 2.40 GOP/s | 7.16 GOP/s | 🟢 +197.79% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 1017.34 µs | 274.48 µs | ⚪ -73.02% |
| `SelectiveScan` | `npu1-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 210.65 µs | 263.12 µs | ⚪ +24.91% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 420.15 µs | 587.89 µs | ⚪ +39.92% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 733.48 µs | 13.58 µs | ⚪ -98.15% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 10.12 GB/s | 29.60 GB/s | 🟢 +192.43% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 3315.53 µs | 1133.78 µs | 🟢 -65.80% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 455.40 µs | 11.06 µs | ⚪ -97.57% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 2.53 GOP/s | 7.40 GOP/s | 🟢 +192.43% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Bandwidth` | 0.49 GB/s | 0.54 GB/s | 🟢 +10.72% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Latency` | 4302.76 µs | 3886.15 µs | 🟢 -9.68% |
| `flm/gemm` | `npu1-M_1024-K_2560-N_2560-epilogue_none-rounding_conv_even` | `Latency MAD` | 143.54 µs | 212.55 µs | ⚪ +48.07% |
| `flm/gemm` | `npu1-M_2048-K_2048-N_1024-epilogue_none-rounding_conv_even` | `Latency MAD` | 12.96 µs | 25.82 µs | ⚪ +99.20% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 432.71 µs | 218.69 µs | ⚪ -49.46% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 342.22 µs | 836.96 µs | ⚪ +144.57% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 328.40 µs | 992.46 µs | ⚪ +202.21% |

