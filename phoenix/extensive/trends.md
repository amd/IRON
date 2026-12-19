# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 421.60 µs | 362.35 µs | ⚪ -14.06% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 425.31 µs | 1084.60 µs | ⚪ +155.02% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency MAD` | 173.76 µs | 258.87 µs | ⚪ +48.98% |
| `DepthwiseConv1d` | `npu1-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_4` | `Latency MAD` | 290.08 µs | 13.60 µs | ⚪ -95.31% |
| `ElementwiseAdd` | `npu1-ElementwiseAdd-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 437.75 µs | 901.09 µs | ⚪ +105.84% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 363.17 µs | 295.65 µs | ⚪ -18.59% |
| `Emit` | `npu1-Emit-eight_carried` | `Latency MAD` | 8.92 µs | 3.11 µs | ⚪ -65.11% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 16.25 GB/s | 10.10 GB/s | 🔴 -37.85% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 2065.44 µs | 3323.38 µs | 🔴 +60.90% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 237.61 µs | 559.15 µs | ⚪ +135.32% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 4.06 GOP/s | 2.52 GOP/s | 🔴 -37.85% |
| `GEMM` | `npu1-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 534.82 µs | 849.90 µs | ⚪ +58.91% |
| `GEMV` | `npu1-GEMV-M_1536-K_12288-num_aie_columns_4-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 248.99 µs | 310.12 µs | ⚪ +24.55% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Bandwidth` | 15.82 GB/s | 10.62 GB/s | 🔴 -32.85% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Latency` | 2121.96 µs | 3160.03 µs | 🔴 +48.92% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 15.71 µs | 406.07 µs | ⚪ +2484.07% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Throughput` | 15.81 GOP/s | 10.62 GOP/s | 🔴 -32.85% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Bandwidth` | 10.39 GB/s | 14.31 GB/s | 🟢 +37.77% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Latency` | 3231.29 µs | 2345.45 µs | 🟢 -27.41% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 417.45 µs | 259.84 µs | ⚪ -37.75% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Throughput` | 10.38 GOP/s | 14.31 GOP/s | 🟢 +37.77% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Bandwidth` | 10.08 GB/s | 27.63 GB/s | 🟢 +174.00% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency` | 3329.35 µs | 1215.09 µs | 🟢 -63.50% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 327.03 µs | 62.03 µs | ⚪ -81.03% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Throughput` | 10.08 GOP/s | 27.61 GOP/s | 🟢 +174.00% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 1007.16 µs | 552.89 µs | ⚪ -45.10% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 267.61 µs | 333.40 µs | ⚪ +24.58% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Latency MAD` | 180.69 µs | 66.85 µs | ⚪ -63.01% |
| `Log` | `npu1-Log-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 216.46 µs | 253.10 µs | ⚪ +16.93% |
| `MHA` | `npu1-MHA-num_heads_1-seq_len_16384-num_pipelines_4` | `Latency MAD` | 99.99 µs | 89.02 µs | ⚪ -10.97% |
| `MHA` | `npu1-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_4` | `Latency MAD` | 75.36 µs | 85.03 µs | ⚪ +12.84% |
| `Magnitude` | `npu1-Magnitude-rows_4096-width_640-num_aie_columns_4` | `Latency MAD` | 131.48 µs | 216.19 µs | ⚪ +64.43% |
| `Merge` | `npu1-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 15.78 µs | 4.93 µs | ⚪ -68.74% |
| `PatchPositions` | `npu1-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 3.97 µs | 11.14 µs | ⚪ +180.31% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Bandwidth` | 10.46 GB/s | 23.14 GB/s | 🟢 +121.32% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency` | 3210.11 µs | 1450.42 µs | 🟢 -54.82% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Throughput` | 10.45 GOP/s | 23.13 GOP/s | 🟢 +121.32% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 29.64 GB/s | 11.95 GB/s | 🔴 -59.70% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 1132.01 µs | 2808.84 µs | 🔴 +148.13% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 77.14 µs | 783.99 µs | ⚪ +916.33% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 29.64 GOP/s | 11.95 GOP/s | 🔴 -59.70% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 563.03 µs | 621.27 µs | ⚪ +10.34% |
| `Resample` | `npu1-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 267.41 µs | 173.67 µs | ⚪ -35.05% |
| `ResampleTaps` | `npu1-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 98.11 µs | 86.61 µs | ⚪ -11.72% |
| `RoPE` | `npu1-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 10.26 µs | 18.85 µs | ⚪ +83.74% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 744.05 µs | 882.19 µs | ⚪ +18.57% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Bandwidth` | 28.48 GB/s | 11.09 GB/s | 🔴 -61.06% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency` | 1178.57 µs | 3026.49 µs | 🔴 +156.79% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 9.22 µs | 590.80 µs | ⚪ +6306.08% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Throughput` | 7.12 GOP/s | 2.77 GOP/s | 🔴 -61.06% |
| `Sample` | `npu1-Sample-llama` | `Latency MAD` | 34.62 µs | 32.11 µs | ⚪ -7.28% |
| `SelectiveScan` | `npu1-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Bandwidth` | 0.09 GB/s | 0.10 GB/s | 🟢 +7.64% |
| `SelectiveScan` | `npu1-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 329.07 µs | 136.83 µs | ⚪ -58.42% |
| `SelectiveScan` | `npu1-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Throughput` | 2.31 GOP/s | 2.48 GOP/s | 🟢 +7.64% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 417.37 µs | 309.11 µs | ⚪ -25.94% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 1757.29 µs | 3261.62 µs | 🔴 +85.60% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 735.30 µs | 340.09 µs | ⚪ -53.75% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Bandwidth` | 6.46 GB/s | 2.72 GB/s | 🔴 -57.82% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency` | 1299.55 µs | 3080.88 µs | 🔴 +137.07% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 64.24 µs | 307.44 µs | ⚪ +378.62% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Throughput` | 1.61 GOP/s | 0.68 GOP/s | 🔴 -57.82% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 43.98 µs | 12.42 µs | ⚪ -71.76% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Bandwidth` | 0.49 GB/s | 0.67 GB/s | 🟢 +34.88% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Latency` | 4250.39 µs | 3151.33 µs | 🟢 -25.86% |
| `flm/gemm` | `npu1-M_1024-K_2560-N_2560-epilogue_none-rounding_conv_even` | `Latency MAD` | 160.75 µs | 190.16 µs | ⚪ +18.30% |
| `flm/gemm` | `npu1-M_2048-K_2048-N_1024-epilogue_none-rounding_conv_even` | `Latency MAD` | 553.63 µs | 333.12 µs | ⚪ -39.83% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 422.74 µs | 1634.49 µs | ⚪ +286.65% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 367.00 µs | 601.52 µs | ⚪ +63.90% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 1312.01 µs | 315.12 µs | ⚪ -75.98% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 2163.22 µs | 516.89 µs | ⚪ -76.11% |

