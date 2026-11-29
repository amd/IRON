# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Bandwidth` | 30.54 GB/s | 17.04 GB/s | 🔴 -44.20% |
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 102.30 µs | 759.06 µs | ⚪ +641.97% |
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Throughput` | 10.18 GOP/s | 5.68 GOP/s | 🔴 -44.20% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 743.37 µs | 685.24 µs | ⚪ -7.82% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Bandwidth` | 5.34 GB/s | 15.74 GB/s | 🟢 +194.91% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency` | 3143.24 µs | 1065.84 µs | 🟢 -66.09% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency MAD` | 322.20 µs | 8.97 µs | ⚪ -97.22% |
| `DepthwiseConv1d` | `npu1-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_4` | `Latency MAD` | 13.31 µs | 26.67 µs | ⚪ +100.30% |
| `ElementwiseAdd` | `npu1-ElementwiseAdd-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 582.88 µs | 462.64 µs | ⚪ -20.63% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Bandwidth` | 17.70 GB/s | 14.36 GB/s | 🔴 -18.87% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 245.44 µs | 370.72 µs | ⚪ +51.04% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Throughput` | 2.95 GOP/s | 2.39 GOP/s | 🔴 -18.87% |
| `Emit` | `npu1-Emit-eight_carried` | `Latency MAD` | 5.20 µs | 12.70 µs | ⚪ +144.31% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 411.18 µs | 432.91 µs | ⚪ +5.29% |
| `GEMM` | `npu1-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 338.42 µs | 613.25 µs | ⚪ +81.21% |
| `GEMV` | `npu1-GEMV-M_1536-K_12288-num_aie_columns_4-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 310.20 µs | 349.85 µs | ⚪ +12.78% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Bandwidth` | 15.70 GB/s | 10.65 GB/s | 🔴 -32.16% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 14.18 µs | 541.26 µs | ⚪ +3717.85% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Throughput` | 15.69 GOP/s | 10.64 GOP/s | 🔴 -32.16% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 1048.92 µs | 257.70 µs | ⚪ -75.43% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 816.06 µs | 324.18 µs | ⚪ -60.27% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Bandwidth` | 10.56 GB/s | 28.10 GB/s | 🟢 +166.16% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency` | 3179.57 µs | 1194.60 µs | 🟢 -62.43% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 526.25 µs | 43.30 µs | ⚪ -91.77% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Throughput` | 15.83 GOP/s | 42.13 GOP/s | 🟢 +166.16% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 456.82 µs | 24.12 µs | ⚪ -94.72% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Bandwidth` | 20.99 GB/s | 6.97 GB/s | 🔴 -66.80% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Latency` | 999.35 µs | 3009.95 µs | 🔴 +201.19% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Latency MAD` | 15.87 µs | 144.48 µs | ⚪ +810.32% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Throughput` | 1.31 GOP/s | 0.44 GOP/s | 🔴 -66.80% |
| `Log` | `npu1-Log-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 220.96 µs | 176.67 µs | ⚪ -20.05% |
| `MHA` | `npu1-MHA-num_heads_1-seq_len_16384-num_pipelines_4` | `Latency MAD` | 61.83 µs | 66.57 µs | ⚪ +7.67% |
| `Magnitude` | `npu1-Magnitude-rows_4096-width_640-num_aie_columns_4` | `Latency MAD` | 256.53 µs | 144.21 µs | ⚪ -43.79% |
| `Merge` | `npu1-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 12.48 µs | 3.45 µs | ⚪ -72.34% |
| `PatchPositions` | `npu1-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 11.64 µs | 3.01 µs | ⚪ -74.13% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 89.99 µs | 635.53 µs | ⚪ +606.23% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 9.60 GB/s | 29.63 GB/s | 🟢 +208.77% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 3496.96 µs | 1132.55 µs | 🟢 -67.61% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 457.59 µs | 17.28 µs | ⚪ -96.22% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 9.60 GOP/s | 29.63 GOP/s | 🟢 +208.77% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 14.15 µs | 4.23 µs | ⚪ -70.11% |
| `Resample` | `npu1-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 256.86 µs | 330.41 µs | ⚪ +28.63% |
| `ResampleTaps` | `npu1-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 39.07 µs | 60.41 µs | ⚪ +54.62% |
| `RoPE` | `npu1-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 10.41 µs | 8.60 µs | ⚪ -17.42% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Bandwidth` | 28.24 GB/s | 10.04 GB/s | 🔴 -64.47% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency` | 1188.31 µs | 3344.52 µs | 🔴 +181.45% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 16.95 µs | 198.30 µs | ⚪ +1069.80% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Throughput` | 7.06 GOP/s | 2.51 GOP/s | 🔴 -64.47% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 21.17 µs | 35.31 µs | ⚪ +66.78% |
| `Sample` | `npu1-Sample-llama` | `Latency MAD` | 14.71 µs | 27.64 µs | ⚪ +87.84% |
| `SelectiveScan` | `npu1-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 393.55 µs | 164.85 µs | ⚪ -58.11% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 522.68 µs | 223.36 µs | ⚪ -57.27% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 13.53 GB/s | 27.15 GB/s | 🟢 +100.57% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 986.38 µs | 140.93 µs | ⚪ -85.71% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 3.38 GOP/s | 6.79 GOP/s | 🟢 +100.57% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 11.41 µs | 7.72 µs | ⚪ -32.35% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 369.74 µs | 643.63 µs | ⚪ +74.08% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Bandwidth` | 0.48 GB/s | 1.47 GB/s | 🟢 +208.13% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Latency` | 4409.16 µs | 1430.93 µs | 🟢 -67.55% |
| `flm/gemm` | `npu1-M_1024-K_2560-N_2560-epilogue_none-rounding_conv_even` | `Latency MAD` | 255.19 µs | 314.32 µs | ⚪ +23.17% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 555.41 µs | 766.27 µs | ⚪ +37.96% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 559.25 µs | 748.54 µs | ⚪ +33.85% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 1425.63 µs | 513.19 µs | ⚪ -64.00% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 597.09 µs | 917.45 µs | ⚪ +53.65% |

