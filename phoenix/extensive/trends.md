# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Bandwidth` | 32.22 GB/s | 14.86 GB/s | 🔴 -53.89% |
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Latency` | 1562.03 µs | 3387.61 µs | 🔴 +116.87% |
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 39.72 µs | 500.11 µs | ⚪ +1159.10% |
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Throughput` | 10.74 GOP/s | 4.95 GOP/s | 🔴 -53.89% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 791.10 µs | 6.86 µs | ⚪ -99.13% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency MAD` | 340.97 µs | 755.70 µs | ⚪ +121.63% |
| `DepthwiseConv1d` | `npu1-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_4` | `Latency MAD` | 13.56 µs | 9.20 µs | ⚪ -32.11% |
| `ElementwiseAdd` | `npu1-ElementwiseAdd-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 261.53 µs | 626.99 µs | ⚪ +139.74% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Bandwidth` | 15.83 GB/s | 32.39 GB/s | 🟢 +104.66% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency` | 3180.09 µs | 1553.87 µs | 🟢 -51.14% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 514.81 µs | 29.74 µs | ⚪ -94.22% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Throughput` | 2.64 GOP/s | 5.40 GOP/s | 🟢 +104.66% |
| `Emit` | `npu1-Emit-eight_carried` | `Latency MAD` | 16.36 µs | 1.46 µs | ⚪ -91.05% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 644.05 µs | 296.27 µs | ⚪ -54.00% |
| `GEMM` | `npu1-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 339.04 µs | 535.20 µs | ⚪ +57.86% |
| `GEMV` | `npu1-GEMV-M_1536-K_12288-num_aie_columns_4-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 178.77 µs | 109.98 µs | ⚪ -38.48% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Bandwidth` | 10.69 GB/s | 15.67 GB/s | 🟢 +46.57% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Latency` | 3141.15 µs | 2143.16 µs | 🟢 -31.77% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 273.39 µs | 93.26 µs | ⚪ -65.89% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Throughput` | 10.68 GOP/s | 15.66 GOP/s | 🟢 +46.57% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Bandwidth` | 15.09 GB/s | 10.88 GB/s | 🔴 -27.92% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Latency` | 2224.43 µs | 3086.15 µs | 🔴 +38.74% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 252.43 µs | 215.72 µs | ⚪ -14.54% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Throughput` | 15.08 GOP/s | 10.87 GOP/s | 🔴 -27.92% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 345.82 µs | 296.13 µs | ⚪ -14.37% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 19.23 µs | 17.53 µs | ⚪ -8.80% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 10.19 GB/s | 29.75 GB/s | 🟢 +191.94% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 3292.72 µs | 1127.89 µs | 🟢 -65.75% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 268.83 µs | 10.94 µs | ⚪ -95.93% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 15.29 GOP/s | 44.62 GOP/s | 🟢 +191.94% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Bandwidth` | 6.49 GB/s | 20.39 GB/s | 🟢 +214.02% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Latency` | 3229.73 µs | 1028.49 µs | 🟢 -68.16% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Latency MAD` | 83.32 µs | 115.28 µs | ⚪ +38.37% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Throughput` | 0.41 GOP/s | 1.27 GOP/s | 🟢 +214.02% |
| `Log` | `npu1-Log-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 261.82 µs | 275.10 µs | ⚪ +5.07% |
| `MHA` | `npu1-MHA-num_heads_1-seq_len_16384-num_pipelines_4` | `Latency MAD` | 86.33 µs | 72.59 µs | ⚪ -15.92% |
| `MHA` | `npu1-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_4` | `Latency MAD` | 152.36 µs | 137.43 µs | ⚪ -9.80% |
| `Magnitude` | `npu1-Magnitude-rows_4096-width_640-num_aie_columns_4` | `Latency MAD` | 31.21 µs | 81.79 µs | ⚪ +162.05% |
| `Merge` | `npu1-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 10.97 µs | 6.31 µs | ⚪ -42.47% |
| `PatchPositions` | `npu1-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 9.30 µs | 16.62 µs | ⚪ +78.62% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 513.10 µs | 479.38 µs | ⚪ -6.57% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 849.66 µs | 1123.17 µs | ⚪ +32.19% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 29.92 GB/s | 9.99 GB/s | 🔴 -66.62% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 1121.58 µs | 3359.59 µs | 🔴 +199.54% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 10.38 µs | 234.26 µs | ⚪ +2157.07% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 7.48 GOP/s | 2.50 GOP/s | 🔴 -66.62% |
| `Resample` | `npu1-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 273.04 µs | 304.65 µs | ⚪ +11.58% |
| `RoPE` | `npu1-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 11.60 µs | 8.62 µs | ⚪ -25.70% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Bandwidth` | 10.37 GB/s | 28.43 GB/s | 🟢 +174.15% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency` | 3236.21 µs | 1180.45 µs | 🟢 -63.52% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 430.24 µs | 15.88 µs | ⚪ -96.31% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Throughput` | 2.59 GOP/s | 7.11 GOP/s | 🟢 +174.15% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 313.31 µs | 397.79 µs | ⚪ +26.96% |
| `SelectiveScan` | `npu1-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 526.86 µs | 293.30 µs | ⚪ -44.33% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Bandwidth` | 17.90 GB/s | 10.95 GB/s | 🔴 -38.84% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency` | 1874.73 µs | 3065.04 µs | 🔴 +63.49% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 61.02 µs | 272.76 µs | ⚪ +347.00% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Throughput` | 4.47 GOP/s | 2.74 GOP/s | 🔴 -38.84% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 10.16 GB/s | 29.65 GB/s | 🟢 +191.92% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 3303.51 µs | 1131.67 µs | 🟢 -65.74% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 295.69 µs | 10.30 µs | ⚪ -96.52% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 2.54 GOP/s | 7.41 GOP/s | 🟢 +191.92% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Bandwidth` | 6.46 GB/s | 2.76 GB/s | 🔴 -57.25% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency` | 1298.34 µs | 3037.39 µs | 🔴 +133.94% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 23.90 µs | 78.62 µs | ⚪ +228.98% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Throughput` | 1.62 GOP/s | 0.69 GOP/s | 🔴 -57.25% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 29.86 GB/s | 10.39 GB/s | 🔴 -65.20% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 1123.83 µs | 3229.33 µs | 🔴 +187.35% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 6.81 µs | 317.76 µs | ⚪ +4564.32% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 7.46 GOP/s | 2.60 GOP/s | 🔴 -65.20% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Bandwidth` | 1.33 GB/s | 1.57 GB/s | 🟢 +17.31% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Latency` | 1571.49 µs | 1339.56 µs | 🟢 -14.76% |
| `flm/gemm` | `npu1-M_1024-K_2560-N_2560-epilogue_none-rounding_conv_even` | `Latency MAD` | 491.63 µs | 103.28 µs | ⚪ -78.99% |
| `flm/gemm` | `npu1-M_2048-K_2048-N_1024-epilogue_none-rounding_conv_even` | `Latency MAD` | 1013.22 µs | 440.04 µs | ⚪ -56.57% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 723.06 µs | 349.11 µs | ⚪ -51.72% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 387.05 µs | 496.19 µs | ⚪ +28.20% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 739.25 µs | 517.01 µs | ⚪ -30.06% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 793.42 µs | 727.70 µs | ⚪ -8.28% |

