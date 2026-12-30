# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 484.58 µs | 402.04 µs | ⚪ -17.03% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 7.08 µs | 571.24 µs | ⚪ +7964.94% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Bandwidth` | 15.74 GB/s | 5.57 GB/s | 🔴 -64.61% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency` | 1066.15 µs | 3012.88 µs | 🔴 +182.59% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency MAD` | 6.92 µs | 162.38 µs | ⚪ +2247.21% |
| `DepthwiseConv1d` | `npu1-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_4` | `Latency MAD` | 39.56 µs | 20.50 µs | ⚪ -48.18% |
| `ElementwiseAdd` | `npu1-ElementwiseAdd-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 796.57 µs | 64.64 µs | ⚪ -91.88% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Bandwidth` | 17.46 GB/s | 32.22 GB/s | 🟢 +84.48% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency` | 2881.87 µs | 1562.16 µs | 🟢 -45.79% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 529.11 µs | 81.35 µs | ⚪ -84.62% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Throughput` | 2.91 GOP/s | 5.37 GOP/s | 🟢 +84.48% |
| `Emit` | `npu1-Emit-eight_carried` | `Latency MAD` | 3.03 µs | 3.20 µs | ⚪ +5.46% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 136.82 µs | 475.03 µs | ⚪ +247.19% |
| `GEMM` | `npu1-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 281.28 µs | 389.90 µs | ⚪ +38.62% |
| `GEMV` | `npu1-GEMV-M_1536-K_12288-num_aie_columns_4-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 74.80 µs | 130.33 µs | ⚪ +74.25% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Bandwidth` | 15.95 GB/s | 10.39 GB/s | 🔴 -34.88% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Latency` | 2104.71 µs | 3231.97 µs | 🔴 +53.56% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 22.50 µs | 344.45 µs | ⚪ +1431.08% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Throughput` | 15.94 GOP/s | 10.38 GOP/s | 🔴 -34.88% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Bandwidth` | 10.62 GB/s | 15.75 GB/s | 🟢 +48.37% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Latency` | 3162.50 µs | 2131.48 µs | 🟢 -32.60% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 266.63 µs | 3.92 µs | ⚪ -98.53% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Throughput` | 10.61 GOP/s | 15.74 GOP/s | 🟢 +48.37% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Bandwidth` | 27.40 GB/s | 9.28 GB/s | 🔴 -66.14% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency` | 1225.36 µs | 3618.99 µs | 🔴 +195.34% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 28.02 µs | 711.03 µs | ⚪ +2437.30% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Throughput` | 27.38 GOP/s | 9.27 GOP/s | 🔴 -66.14% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 503.09 µs | 720.58 µs | ⚪ +43.23% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 29.30 GB/s | 10.48 GB/s | 🔴 -64.22% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 1145.22 µs | 3200.81 µs | 🔴 +179.49% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 9.38 µs | 253.73 µs | ⚪ +2605.90% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 43.95 GOP/s | 15.72 GOP/s | 🔴 -64.22% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Bandwidth` | 21.02 GB/s | 7.06 GB/s | 🔴 -66.43% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Latency` | 997.47 µs | 2971.36 µs | 🔴 +197.89% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Latency MAD` | 15.46 µs | 162.73 µs | ⚪ +952.60% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Throughput` | 1.31 GOP/s | 0.44 GOP/s | 🔴 -66.43% |
| `Log` | `npu1-Log-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 219.28 µs | 62.54 µs | ⚪ -71.48% |
| `MHA` | `npu1-MHA-num_heads_1-seq_len_16384-num_pipelines_4` | `Latency MAD` | 102.99 µs | 42.81 µs | ⚪ -58.44% |
| `MHA` | `npu1-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_4` | `Latency MAD` | 107.35 µs | 155.85 µs | ⚪ +45.19% |
| `Magnitude` | `npu1-Magnitude-rows_4096-width_640-num_aie_columns_4` | `Latency MAD` | 141.81 µs | 181.74 µs | ⚪ +28.15% |
| `Merge` | `npu1-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 19.87 µs | 2.87 µs | ⚪ -85.58% |
| `PatchPositions` | `npu1-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 9.48 µs | 19.49 µs | ⚪ +105.49% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 231.03 µs | 369.25 µs | ⚪ +59.82% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 29.64 GB/s | 10.50 GB/s | 🔴 -64.56% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 1132.01 µs | 3194.19 µs | 🔴 +182.17% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 11.10 µs | 597.34 µs | ⚪ +5280.91% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 29.64 GOP/s | 10.50 GOP/s | 🔴 -64.56% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 309.52 µs | 378.25 µs | ⚪ +22.21% |
| `ResampleTaps` | `npu1-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 20.14 µs | 71.45 µs | ⚪ +254.74% |
| `RoPE` | `npu1-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 14.33 µs | 9.24 µs | ⚪ -35.52% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 11.19 µs | 195.83 µs | ⚪ +1650.59% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Bandwidth` | 10.33 GB/s | 27.38 GB/s | 🟢 +165.09% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency` | 3249.45 µs | 1225.80 µs | 🟢 -62.28% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 274.48 µs | 85.31 µs | ⚪ -68.92% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Throughput` | 2.58 GOP/s | 6.84 GOP/s | 🟢 +165.09% |
| `Sample` | `npu1-Sample-llama` | `Latency MAD` | 11.48 µs | 6.66 µs | ⚪ -41.99% |
| `SelectiveScan` | `npu1-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 263.12 µs | 159.30 µs | ⚪ -39.46% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 587.89 µs | 364.50 µs | ⚪ -38.00% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 29.97 GB/s | 14.28 GB/s | 🔴 -52.36% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 13.58 µs | 1200.09 µs | ⚪ +8733.96% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 7.49 GOP/s | 3.57 GOP/s | 🔴 -52.36% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 106.07 µs | 85.73 µs | ⚪ -19.18% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 29.60 GB/s | 12.06 GB/s | 🔴 -59.26% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 1133.78 µs | 2783.28 µs | 🔴 +145.49% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 11.06 µs | 596.90 µs | ⚪ +5299.15% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 7.40 GOP/s | 3.01 GOP/s | 🔴 -59.26% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Bandwidth` | 0.54 GB/s | 0.50 GB/s | 🔴 -8.04% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Latency` | 3886.15 µs | 4226.06 µs | 🔴 +8.75% |
| `flm/gemm` | `npu1-M_2048-K_2048-N_1024-epilogue_none-rounding_conv_even` | `Latency MAD` | 25.82 µs | 559.66 µs | ⚪ +2067.26% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 218.69 µs | 496.35 µs | ⚪ +126.97% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 836.96 µs | 521.43 µs | ⚪ -37.70% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 514.54 µs | 407.29 µs | ⚪ -20.84% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 992.46 µs | 1314.11 µs | ⚪ +32.41% |

