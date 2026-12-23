# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 292.59 µs | 702.00 µs | ⚪ +139.92% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Bandwidth` | 29.89 GB/s | 9.97 GB/s | 🔴 -66.65% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency` | 1122.66 µs | 3366.09 µs | 🔴 +199.83% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 9.82 µs | 213.05 µs | ⚪ +2068.74% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Throughput` | 7.47 GOP/s | 2.49 GOP/s | 🔴 -66.65% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency MAD` | 135.40 µs | 278.56 µs | ⚪ +105.72% |
| `ElementwiseAdd` | `npu1-ElementwiseAdd-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 256.07 µs | 1306.53 µs | ⚪ +410.22% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Bandwidth` | 16.83 GB/s | 32.44 GB/s | 🟢 +92.79% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency` | 2990.81 µs | 1551.30 µs | 🟢 -48.13% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 680.52 µs | 15.82 µs | ⚪ -97.67% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Throughput` | 2.80 GOP/s | 5.41 GOP/s | 🟢 +92.79% |
| `Emit` | `npu1-Emit-eight_carried` | `Latency MAD` | 10.80 µs | 3.92 µs | ⚪ -63.73% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 252.81 µs | 271.29 µs | ⚪ +7.31% |
| `GEMM` | `npu1-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 462.05 µs | 628.79 µs | ⚪ +36.09% |
| `GEMV` | `npu1-GEMV-M_1536-K_12288-num_aie_columns_4-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 160.96 µs | 5.89 µs | ⚪ -96.34% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Bandwidth` | 15.68 GB/s | 10.58 GB/s | 🔴 -32.54% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Latency` | 2141.07 µs | 3173.98 µs | 🔴 +48.24% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 29.76 µs | 438.98 µs | ⚪ +1375.23% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Throughput` | 15.67 GOP/s | 10.57 GOP/s | 🔴 -32.54% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 398.49 µs | 340.32 µs | ⚪ -14.60% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Bandwidth` | 9.62 GB/s | 24.38 GB/s | 🟢 +153.41% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency` | 3489.35 µs | 1376.93 µs | 🟢 -60.54% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 254.04 µs | 182.07 µs | ⚪ -28.33% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Throughput` | 9.62 GOP/s | 24.37 GOP/s | 🟢 +153.41% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 280.35 µs | 654.23 µs | ⚪ +133.36% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 369.15 µs | 851.36 µs | ⚪ +130.62% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Latency MAD` | 93.57 µs | 325.29 µs | ⚪ +247.66% |
| `Log` | `npu1-Log-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 222.73 µs | 326.60 µs | ⚪ +46.63% |
| `MHA` | `npu1-MHA-num_heads_1-seq_len_16384-num_pipelines_4` | `Latency MAD` | 126.29 µs | 62.48 µs | ⚪ -50.53% |
| `Magnitude` | `npu1-Magnitude-rows_4096-width_640-num_aie_columns_4` | `Latency MAD` | 573.88 µs | 205.63 µs | ⚪ -64.17% |
| `Merge` | `npu1-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 10.59 µs | 5.22 µs | ⚪ -50.73% |
| `PatchPositions` | `npu1-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 15.12 µs | 38.43 µs | ⚪ +154.13% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 1111.07 µs | 758.86 µs | ⚪ -31.70% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 12.66 GB/s | 29.67 GB/s | 🟢 +134.25% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 822.26 µs | 13.70 µs | ⚪ -98.33% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 12.66 GOP/s | 29.67 GOP/s | 🟢 +134.25% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 9.29 µs | 70.59 µs | ⚪ +659.63% |
| `Resample` | `npu1-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 222.15 µs | 312.94 µs | ⚪ +40.87% |
| `ResampleTaps` | `npu1-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 83.90 µs | 131.19 µs | ⚪ +56.36% |
| `RoPE` | `npu1-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 97.24 µs | 176.20 µs | ⚪ +81.19% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Bandwidth` | 10.86 GB/s | 26.19 GB/s | 🟢 +141.26% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency` | 3091.74 µs | 1281.51 µs | 🟢 -58.55% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 460.42 µs | 195.92 µs | ⚪ -57.45% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Throughput` | 2.71 GOP/s | 6.55 GOP/s | 🟢 +141.26% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 1114.75 µs | 339.66 µs | ⚪ -69.53% |
| `Sample` | `npu1-Sample-llama` | `Latency MAD` | 47.02 µs | 9.99 µs | ⚪ -78.76% |
| `SelectiveScan` | `npu1-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 462.75 µs | 15.31 µs | ⚪ -96.69% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Bandwidth` | 10.68 GB/s | 18.22 GB/s | 🟢 +70.69% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency` | 3143.22 µs | 1841.46 µs | 🟢 -41.42% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 348.32 µs | 30.07 µs | ⚪ -91.37% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Throughput` | 2.67 GOP/s | 4.56 GOP/s | 🟢 +70.69% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 509.84 µs | 216.03 µs | ⚪ -57.63% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Bandwidth` | 6.38 GB/s | 2.71 GB/s | 🔴 -57.44% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency` | 1315.77 µs | 3091.58 µs | 🔴 +134.96% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 83.85 µs | 128.81 µs | ⚪ +53.62% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Throughput` | 1.59 GOP/s | 0.68 GOP/s | 🔴 -57.44% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 285.94 µs | 371.36 µs | ⚪ +29.87% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Bandwidth` | 1.40 GB/s | 1.52 GB/s | 🟢 +8.40% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Latency` | 1493.71 µs | 1377.92 µs | 🟢 -7.75% |
| `flm/gemm` | `npu1-M_1024-K_2560-N_2560-epilogue_none-rounding_conv_even` | `Latency MAD` | 340.36 µs | 72.58 µs | ⚪ -78.67% |
| `flm/gemm` | `npu1-M_2048-K_2048-N_1024-epilogue_none-rounding_conv_even` | `Latency MAD` | 1172.00 µs | 54.79 µs | ⚪ -95.33% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 568.73 µs | 1711.26 µs | ⚪ +200.89% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 862.67 µs | 327.31 µs | ⚪ -62.06% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 840.73 µs | 538.62 µs | ⚪ -35.93% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 629.26 µs | 569.63 µs | ⚪ -9.48% |

