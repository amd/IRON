# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 500.11 µs | 463.48 µs | ⚪ -7.32% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Bandwidth` | 29.81 GB/s | 13.11 GB/s | 🔴 -56.02% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 6.86 µs | 1143.37 µs | ⚪ +16572.04% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Throughput` | 7.45 GOP/s | 3.28 GOP/s | 🔴 -56.02% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Bandwidth` | 6.37 GB/s | 15.74 GB/s | 🟢 +147.22% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency` | 2634.73 µs | 1065.75 µs | 🟢 -59.55% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency MAD` | 755.70 µs | 11.34 µs | ⚪ -98.50% |
| `DepthwiseConv1d` | `npu1-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_4` | `Latency MAD` | 9.20 µs | 7.57 µs | ⚪ -17.75% |
| `ElementwiseAdd` | `npu1-ElementwiseAdd-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 626.99 µs | 358.97 µs | ⚪ -42.75% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Bandwidth` | 32.39 GB/s | 16.90 GB/s | 🔴 -47.83% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 29.74 µs | 982.98 µs | ⚪ +3205.18% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Throughput` | 5.40 GOP/s | 2.82 GOP/s | 🔴 -47.83% |
| `Emit` | `npu1-Emit-eight_carried` | `Latency MAD` | 1.46 µs | 8.25 µs | ⚪ +463.60% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 10.45 GB/s | 18.14 GB/s | 🟢 +73.62% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 3211.93 µs | 1849.94 µs | 🟢 -42.40% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 296.27 µs | 6.23 µs | ⚪ -97.90% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 2.61 GOP/s | 4.53 GOP/s | 🟢 +73.62% |
| `GEMV` | `npu1-GEMV-M_1536-K_12288-num_aie_columns_4-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 109.98 µs | 259.50 µs | ⚪ +135.96% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 93.26 µs | 7.56 µs | ⚪ -91.89% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 215.72 µs | 651.43 µs | ⚪ +201.98% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 296.13 µs | 377.40 µs | ⚪ +27.44% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 17.53 µs | 27.38 µs | ⚪ +56.14% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 10.94 µs | 222.79 µs | ⚪ +1937.25% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Bandwidth` | 20.39 GB/s | 6.88 GB/s | 🔴 -66.24% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Latency` | 1028.49 µs | 3046.60 µs | 🔴 +196.22% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Latency MAD` | 115.28 µs | 103.83 µs | ⚪ -9.94% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Throughput` | 1.27 GOP/s | 0.43 GOP/s | 🔴 -66.24% |
| `Log` | `npu1-Log-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 275.10 µs | 353.65 µs | ⚪ +28.56% |
| `MHA` | `npu1-MHA-num_heads_1-seq_len_16384-num_pipelines_4` | `Latency MAD` | 72.59 µs | 107.51 µs | ⚪ +48.11% |
| `MHA` | `npu1-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_4` | `Latency MAD` | 137.43 µs | 48.24 µs | ⚪ -64.90% |
| `Magnitude` | `npu1-Magnitude-rows_4096-width_640-num_aie_columns_4` | `Latency MAD` | 81.79 µs | 117.34 µs | ⚪ +43.45% |
| `Merge` | `npu1-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 6.31 µs | 3.60 µs | ⚪ -42.91% |
| `PatchPositions` | `npu1-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 16.62 µs | 10.30 µs | ⚪ -37.99% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Bandwidth` | 10.40 GB/s | 28.18 GB/s | 🟢 +171.03% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency` | 3228.45 µs | 1191.16 µs | 🟢 -63.10% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 479.38 µs | 7.43 µs | ⚪ -98.45% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Throughput` | 10.39 GOP/s | 28.17 GOP/s | 🟢 +171.03% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 1123.17 µs | 309.48 µs | ⚪ -72.45% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 9.99 GB/s | 29.69 GB/s | 🟢 +197.32% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 3359.59 µs | 1129.97 µs | 🟢 -66.37% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 234.26 µs | 12.68 µs | ⚪ -94.59% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 2.50 GOP/s | 7.42 GOP/s | 🟢 +197.32% |
| `Resample` | `npu1-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 304.65 µs | 261.77 µs | ⚪ -14.07% |
| `RoPE` | `npu1-RoPE-rows_4096-cols_512-angle_rows_8` | `Bandwidth` | 26.31 GB/s | 9.65 GB/s | 🔴 -63.34% |
| `RoPE` | `npu1-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 8.62 µs | 297.88 µs | ⚪ +3357.10% |
| `RoPE` | `npu1-RoPE-rows_4096-cols_512-angle_rows_8` | `Throughput` | 19.71 GOP/s | 7.23 GOP/s | 🔴 -63.34% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Bandwidth` | 28.43 GB/s | 10.41 GB/s | 🔴 -63.37% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency` | 1180.45 µs | 3222.91 µs | 🔴 +173.02% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 15.88 µs | 513.91 µs | ⚪ +3135.28% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Throughput` | 7.11 GOP/s | 2.60 GOP/s | 🔴 -63.37% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Bandwidth` | 10.46 GB/s | 28.40 GB/s | 🟢 +171.58% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency` | 3209.77 µs | 1181.89 µs | 🟢 -63.18% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 397.79 µs | 15.96 µs | ⚪ -95.99% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Throughput` | 2.61 GOP/s | 7.10 GOP/s | 🟢 +171.58% |
| `Sample` | `npu1-Sample-llama` | `Latency MAD` | 23.13 µs | 10.22 µs | ⚪ -55.80% |
| `SelectiveScan` | `npu1-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 293.30 µs | 274.05 µs | ⚪ -6.56% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 272.76 µs | 369.05 µs | ⚪ +35.30% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 10.30 µs | 16.25 µs | ⚪ +57.79% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 78.62 µs | 774.20 µs | ⚪ +884.70% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 10.39 GB/s | 29.63 GB/s | 🟢 +185.12% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 3229.33 µs | 1132.61 µs | 🟢 -64.93% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 317.76 µs | 7.98 µs | ⚪ -97.49% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 2.60 GOP/s | 7.41 GOP/s | 🟢 +185.12% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Bandwidth` | 1.57 GB/s | 1.67 GB/s | 🟢 +6.60% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Latency` | 1339.56 µs | 1256.58 µs | 🟢 -6.19% |
| `flm/gemm` | `npu1-M_1024-K_2560-N_2560-epilogue_none-rounding_conv_even` | `Latency MAD` | 103.28 µs | 458.47 µs | ⚪ +343.89% |
| `flm/gemm` | `npu1-M_2048-K_2048-N_1024-epilogue_none-rounding_conv_even` | `Latency MAD` | 440.04 µs | 188.89 µs | ⚪ -57.08% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 349.11 µs | 380.61 µs | ⚪ +9.02% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 496.19 µs | 545.48 µs | ⚪ +9.93% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 517.01 µs | 548.78 µs | ⚪ +6.14% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 727.70 µs | 521.26 µs | ⚪ -28.37% |

