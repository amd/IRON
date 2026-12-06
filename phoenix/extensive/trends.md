# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Bandwidth` | 18.59 GB/s | 31.84 GB/s | 🟢 +71.26% |
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Latency` | 2707.38 µs | 1580.90 µs | 🟢 -41.61% |
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 463.48 µs | 76.50 µs | ⚪ -83.49% |
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Throughput` | 6.20 GOP/s | 10.61 GOP/s | 🟢 +71.26% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 1143.37 µs | 235.77 µs | ⚪ -79.38% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency MAD` | 11.34 µs | 14.56 µs | ⚪ +28.46% |
| `DepthwiseConv1d` | `npu1-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_4` | `Latency MAD` | 7.57 µs | 12.89 µs | ⚪ +70.29% |
| `ElementwiseAdd` | `npu1-ElementwiseAdd-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 358.97 µs | 944.36 µs | ⚪ +163.08% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Bandwidth` | 16.90 GB/s | 32.51 GB/s | 🟢 +92.42% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 982.98 µs | 64.48 µs | ⚪ -93.44% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Throughput` | 2.82 GOP/s | 5.42 GOP/s | 🟢 +92.42% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 6.23 µs | 30.64 µs | ⚪ +391.74% |
| `GEMV` | `npu1-GEMV-M_1536-K_12288-num_aie_columns_4-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 259.50 µs | 198.14 µs | ⚪ -23.64% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Bandwidth` | 15.95 GB/s | 11.26 GB/s | 🔴 -29.41% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Latency` | 2105.13 µs | 2982.32 µs | 🔴 +41.67% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 7.56 µs | 350.94 µs | ⚪ +4542.93% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Throughput` | 15.94 GOP/s | 11.25 GOP/s | 🔴 -29.41% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 651.43 µs | 362.27 µs | ⚪ -44.39% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 377.40 µs | 1268.53 µs | ⚪ +236.13% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Bandwidth` | 28.09 GB/s | 10.47 GB/s | 🔴 -62.72% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency` | 1194.65 µs | 3204.45 µs | 🔴 +168.23% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 27.38 µs | 440.16 µs | ⚪ +1507.84% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Throughput` | 42.13 GOP/s | 15.71 GOP/s | 🔴 -62.72% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 25.95 GB/s | 10.74 GB/s | 🔴 -58.63% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 1292.82 µs | 3124.78 µs | 🔴 +141.70% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 222.79 µs | 355.62 µs | ⚪ +59.62% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 38.93 GOP/s | 16.11 GOP/s | 🔴 -58.63% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Bandwidth` | 6.88 GB/s | 17.50 GB/s | 🟢 +154.27% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Latency` | 3046.60 µs | 1198.16 µs | 🟢 -60.67% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Latency MAD` | 103.83 µs | 208.63 µs | ⚪ +100.94% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Throughput` | 0.43 GOP/s | 1.09 GOP/s | 🟢 +154.27% |
| `Log` | `npu1-Log-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 353.65 µs | 371.90 µs | ⚪ +5.16% |
| `MHA` | `npu1-MHA-num_heads_1-seq_len_16384-num_pipelines_4` | `Latency MAD` | 107.51 µs | 95.64 µs | ⚪ -11.04% |
| `MHA` | `npu1-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_4` | `Latency MAD` | 48.24 µs | 100.79 µs | ⚪ +108.96% |
| `Magnitude` | `npu1-Magnitude-rows_4096-width_640-num_aie_columns_4` | `Latency MAD` | 117.34 µs | 64.49 µs | ⚪ -45.04% |
| `Merge` | `npu1-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 3.60 µs | 6.58 µs | ⚪ +82.54% |
| `PatchPositions` | `npu1-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 10.30 µs | 11.86 µs | ⚪ +15.09% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Bandwidth` | 28.18 GB/s | 10.04 GB/s | 🔴 -64.36% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency` | 1191.16 µs | 3341.98 µs | 🔴 +180.57% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 7.43 µs | 350.94 µs | ⚪ +4623.61% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Throughput` | 28.17 GOP/s | 10.04 GOP/s | 🔴 -64.36% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 309.48 µs | 272.51 µs | ⚪ -11.95% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 29.69 GB/s | 10.95 GB/s | 🔴 -63.13% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 1129.97 µs | 3064.84 µs | 🔴 +171.23% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 12.68 µs | 449.28 µs | ⚪ +3443.50% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 7.42 GOP/s | 2.74 GOP/s | 🔴 -63.13% |
| `Resample` | `npu1-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 261.77 µs | 374.76 µs | ⚪ +43.16% |
| `RoPE` | `npu1-RoPE-rows_4096-cols_512-angle_rows_8` | `Bandwidth` | 9.65 GB/s | 25.62 GB/s | 🟢 +165.59% |
| `RoPE` | `npu1-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 297.88 µs | 7.23 µs | ⚪ -97.57% |
| `RoPE` | `npu1-RoPE-rows_4096-cols_512-angle_rows_8` | `Throughput` | 7.23 GOP/s | 19.20 GOP/s | 🟢 +165.59% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Bandwidth` | 10.41 GB/s | 27.58 GB/s | 🟢 +164.83% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency` | 3222.91 µs | 1216.98 µs | 🟢 -62.24% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 513.91 µs | 156.58 µs | ⚪ -69.53% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Throughput` | 2.60 GOP/s | 6.89 GOP/s | 🟢 +164.83% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Bandwidth` | 28.40 GB/s | 10.92 GB/s | 🔴 -61.56% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 15.96 µs | 1010.95 µs | ⚪ +6234.06% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Throughput` | 7.10 GOP/s | 2.73 GOP/s | 🔴 -61.56% |
| `Sample` | `npu1-Sample-llama` | `Latency MAD` | 10.22 µs | 15.93 µs | ⚪ +55.76% |
| `SelectiveScan` | `npu1-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 274.05 µs | 255.17 µs | ⚪ -6.89% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Bandwidth` | 10.42 GB/s | 16.97 GB/s | 🟢 +62.89% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency` | 3221.06 µs | 1977.42 µs | 🟢 -38.61% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 369.05 µs | 173.66 µs | ⚪ -52.95% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Throughput` | 2.60 GOP/s | 4.24 GOP/s | 🟢 +62.89% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 16.25 µs | 10.20 µs | ⚪ -37.24% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 774.20 µs | 577.20 µs | ⚪ -25.45% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 7.98 µs | 224.87 µs | ⚪ +2716.37% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Bandwidth` | 1.67 GB/s | 1.58 GB/s | 🔴 -5.62% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Latency` | 1256.58 µs | 1331.38 µs | 🔴 +5.95% |
| `flm/gemm` | `npu1-M_1024-K_2560-N_2560-epilogue_none-rounding_conv_even` | `Latency MAD` | 458.47 µs | 248.70 µs | ⚪ -45.76% |
| `flm/gemm` | `npu1-M_2048-K_2048-N_1024-epilogue_none-rounding_conv_even` | `Latency MAD` | 188.89 µs | 123.27 µs | ⚪ -34.74% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 380.61 µs | 561.22 µs | ⚪ +47.45% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 545.48 µs | 465.29 µs | ⚪ -14.70% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 548.78 µs | 783.81 µs | ⚪ +42.83% |

