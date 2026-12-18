# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 835.04 µs | 421.60 µs | ⚪ -49.51% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 330.66 µs | 425.31 µs | ⚪ +28.62% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Bandwidth` | 15.27 GB/s | 5.66 GB/s | 🔴 -62.94% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency` | 1098.56 µs | 2964.26 µs | 🔴 +169.83% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency MAD` | 78.33 µs | 173.76 µs | ⚪ +121.83% |
| `DepthwiseConv1d` | `npu1-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_4` | `Latency MAD` | 40.09 µs | 290.08 µs | ⚪ +623.47% |
| `ElementwiseAdd` | `npu1-ElementwiseAdd-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 717.09 µs | 437.75 µs | ⚪ -38.96% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Bandwidth` | 32.23 GB/s | 15.36 GB/s | 🔴 -52.33% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency` | 1561.76 µs | 3275.91 µs | 🔴 +109.76% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 15.58 µs | 363.17 µs | ⚪ +2231.10% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Throughput` | 5.37 GOP/s | 2.56 GOP/s | 🔴 -52.33% |
| `Emit` | `npu1-Emit-eight_carried` | `Latency MAD` | 7.94 µs | 8.92 µs | ⚪ +12.37% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 34.69 µs | 237.61 µs | ⚪ +584.85% |
| `GEMV` | `npu1-GEMV-M_1536-K_12288-num_aie_columns_4-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 205.81 µs | 248.99 µs | ⚪ +20.98% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Bandwidth` | 10.70 GB/s | 15.82 GB/s | 🟢 +47.94% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 665.57 µs | 15.71 µs | ⚪ -97.64% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Throughput` | 10.69 GOP/s | 15.81 GOP/s | 🟢 +47.94% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 318.72 µs | 417.45 µs | ⚪ +30.98% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Bandwidth` | 27.35 GB/s | 10.08 GB/s | 🔴 -63.12% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency` | 1227.75 µs | 3329.35 µs | 🔴 +171.17% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 16.64 µs | 327.03 µs | ⚪ +1865.07% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Throughput` | 27.33 GOP/s | 10.08 GOP/s | 🔴 -63.12% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 276.07 µs | 1007.16 µs | ⚪ +264.82% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 319.16 µs | 267.61 µs | ⚪ -16.15% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Latency MAD` | 111.21 µs | 180.69 µs | ⚪ +62.48% |
| `Log` | `npu1-Log-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 343.05 µs | 216.46 µs | ⚪ -36.90% |
| `MHA` | `npu1-MHA-num_heads_1-seq_len_16384-num_pipelines_4` | `Latency MAD` | 46.13 µs | 99.99 µs | ⚪ +116.75% |
| `MHA` | `npu1-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_4` | `Latency MAD` | 85.95 µs | 75.36 µs | ⚪ -12.33% |
| `Magnitude` | `npu1-Magnitude-rows_4096-width_640-num_aie_columns_4` | `Latency MAD` | 8.29 µs | 131.48 µs | ⚪ +1485.89% |
| `Merge` | `npu1-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 7.90 µs | 15.78 µs | ⚪ +99.82% |
| `PatchPositions` | `npu1-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 13.63 µs | 3.97 µs | ⚪ -70.85% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 512.64 µs | 336.12 µs | ⚪ -34.43% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 9.97 GB/s | 29.64 GB/s | 🟢 +197.22% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 3364.58 µs | 1132.01 µs | 🟢 -66.36% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 485.80 µs | 77.14 µs | ⚪ -84.12% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 9.97 GOP/s | 29.64 GOP/s | 🟢 +197.22% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 29.73 GB/s | 11.61 GB/s | 🔴 -60.94% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 1128.46 µs | 2889.07 µs | 🔴 +156.02% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 6.31 µs | 563.03 µs | ⚪ +8820.77% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 7.43 GOP/s | 2.90 GOP/s | 🔴 -60.94% |
| `Resample` | `npu1-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 227.15 µs | 267.41 µs | ⚪ +17.72% |
| `ResampleTaps` | `npu1-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 81.46 µs | 98.11 µs | ⚪ +20.44% |
| `RoPE` | `npu1-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 17.44 µs | 10.26 µs | ⚪ -41.18% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 460.61 µs | 744.05 µs | ⚪ +61.53% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 21.57 µs | 9.22 µs | ⚪ -57.23% |
| `Sample` | `npu1-Sample-llama` | `Latency MAD` | 10.31 µs | 34.62 µs | ⚪ +235.69% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Bandwidth` | 18.35 GB/s | 10.92 GB/s | 🔴 -40.47% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency` | 1828.88 µs | 3072.17 µs | 🔴 +67.98% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 20.48 µs | 417.37 µs | ⚪ +1938.12% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Throughput` | 4.59 GOP/s | 2.73 GOP/s | 🔴 -40.47% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 78.30 µs | 735.30 µs | ⚪ +839.06% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 686.52 µs | 64.24 µs | ⚪ -90.64% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 27.96 µs | 43.98 µs | ⚪ +57.30% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Bandwidth` | 1.33 GB/s | 0.49 GB/s | 🔴 -62.81% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Latency` | 1580.86 µs | 4250.39 µs | 🔴 +168.87% |
| `flm/gemm` | `npu1-M_2048-K_2048-N_1024-epilogue_none-rounding_conv_even` | `Latency MAD` | 895.33 µs | 553.63 µs | ⚪ -38.17% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 896.59 µs | 422.74 µs | ⚪ -52.85% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 921.90 µs | 367.00 µs | ⚪ -60.19% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 237.38 µs | 1312.01 µs | ⚪ +452.72% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 746.00 µs | 2163.22 µs | ⚪ +189.97% |

