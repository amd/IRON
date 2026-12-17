# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 393.78 µs | 835.04 µs | ⚪ +112.06% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 421.76 µs | 330.66 µs | ⚪ -21.60% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Bandwidth` | 6.62 GB/s | 15.27 GB/s | 🟢 +130.62% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency MAD` | 749.62 µs | 78.33 µs | ⚪ -89.55% |
| `DepthwiseConv1d` | `npu1-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_4` | `Latency MAD` | 9.54 µs | 40.09 µs | ⚪ +320.35% |
| `ElementwiseAdd` | `npu1-ElementwiseAdd-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 535.16 µs | 717.09 µs | ⚪ +34.00% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Bandwidth` | 15.55 GB/s | 32.23 GB/s | 🟢 +107.28% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency` | 3237.23 µs | 1561.76 µs | 🟢 -51.76% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 423.08 µs | 15.58 µs | ⚪ -96.32% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Throughput` | 2.59 GOP/s | 5.37 GOP/s | 🟢 +107.28% |
| `Emit` | `npu1-Emit-eight_carried` | `Latency MAD` | 5.68 µs | 7.94 µs | ⚪ +39.70% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 9.95 GB/s | 18.03 GB/s | 🟢 +81.23% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 3372.93 µs | 1861.14 µs | 🟢 -44.82% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 312.10 µs | 34.69 µs | ⚪ -88.88% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 2.49 GOP/s | 4.51 GOP/s | 🟢 +81.23% |
| `GEMM` | `npu1-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 250.08 µs | 532.72 µs | ⚪ +113.02% |
| `GEMV` | `npu1-GEMV-M_1536-K_12288-num_aie_columns_4-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 195.64 µs | 205.81 µs | ⚪ +5.20% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 438.65 µs | 665.57 µs | ⚪ +51.73% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 407.96 µs | 318.72 µs | ⚪ -21.87% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 308.88 µs | 16.64 µs | ⚪ -94.61% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 333.09 µs | 276.07 µs | ⚪ -17.12% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 349.86 µs | 319.16 µs | ⚪ -8.77% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Latency MAD` | 99.71 µs | 111.21 µs | ⚪ +11.53% |
| `Log` | `npu1-Log-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 239.36 µs | 343.05 µs | ⚪ +43.32% |
| `MHA` | `npu1-MHA-num_heads_1-seq_len_16384-num_pipelines_4` | `Latency MAD` | 55.25 µs | 46.13 µs | ⚪ -16.50% |
| `MHA` | `npu1-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_4` | `Latency MAD` | 130.76 µs | 85.95 µs | ⚪ -34.27% |
| `Magnitude` | `npu1-Magnitude-rows_4096-width_640-num_aie_columns_4` | `Latency MAD` | 130.21 µs | 8.29 µs | ⚪ -93.63% |
| `Merge` | `npu1-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 10.95 µs | 7.90 µs | ⚪ -27.86% |
| `PatchPositions` | `npu1-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 21.52 µs | 13.63 µs | ⚪ -36.69% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency` | 1618.48 µs | 3032.34 µs | 🔴 +87.36% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 29.31 GB/s | 9.97 GB/s | 🔴 -65.98% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 1144.79 µs | 3364.58 µs | 🔴 +193.90% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 66.39 µs | 485.80 µs | ⚪ +631.73% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 29.31 GOP/s | 9.97 GOP/s | 🔴 -65.98% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 10.29 GB/s | 29.73 GB/s | 🟢 +189.09% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 3262.20 µs | 1128.46 µs | 🟢 -65.41% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 437.19 µs | 6.31 µs | ⚪ -98.56% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 2.57 GOP/s | 7.43 GOP/s | 🟢 +189.09% |
| `Resample` | `npu1-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 186.46 µs | 227.15 µs | ⚪ +21.82% |
| `ResampleTaps` | `npu1-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 60.53 µs | 81.46 µs | ⚪ +34.58% |
| `RoPE` | `npu1-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 19.88 µs | 17.44 µs | ⚪ -12.27% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Bandwidth` | 28.13 GB/s | 11.05 GB/s | 🔴 -60.72% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency` | 1193.28 µs | 3037.99 µs | 🔴 +154.59% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 101.77 µs | 460.61 µs | ⚪ +352.62% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Throughput` | 7.03 GOP/s | 2.76 GOP/s | 🔴 -60.72% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 33.01 µs | 21.57 µs | ⚪ -34.66% |
| `Sample` | `npu1-Sample-llama` | `Latency MAD` | 13.39 µs | 10.31 µs | ⚪ -22.97% |
| `SelectiveScan` | `npu1-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 363.36 µs | 338.55 µs | ⚪ -6.83% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Bandwidth` | 11.78 GB/s | 18.35 GB/s | 🟢 +55.79% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency` | 2849.15 µs | 1828.88 µs | 🟢 -35.81% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 341.51 µs | 20.48 µs | ⚪ -94.00% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Throughput` | 2.94 GOP/s | 4.59 GOP/s | 🟢 +55.79% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 20.39 µs | 78.30 µs | ⚪ +284.05% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 85.23 µs | 686.52 µs | ⚪ +705.49% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 10.90 GB/s | 29.80 GB/s | 🟢 +173.46% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 3079.38 µs | 1126.07 µs | 🟢 -63.43% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 263.34 µs | 27.96 µs | ⚪ -89.38% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 2.72 GOP/s | 7.45 GOP/s | 🟢 +173.46% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Bandwidth` | 0.50 GB/s | 1.33 GB/s | 🟢 +166.63% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Latency` | 4215.07 µs | 1580.86 µs | 🟢 -62.49% |
| `flm/gemm` | `npu1-M_1024-K_2560-N_2560-epilogue_none-rounding_conv_even` | `Latency MAD` | 57.57 µs | 165.42 µs | ⚪ +187.34% |
| `flm/gemm` | `npu1-M_2048-K_2048-N_1024-epilogue_none-rounding_conv_even` | `Latency MAD` | 23.01 µs | 895.33 µs | ⚪ +3791.41% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 274.75 µs | 896.59 µs | ⚪ +226.33% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 445.93 µs | 921.90 µs | ⚪ +106.74% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 565.87 µs | 237.38 µs | ⚪ -58.05% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 491.93 µs | 746.00 µs | ⚪ +51.65% |

