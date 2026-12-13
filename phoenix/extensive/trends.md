# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Bandwidth` | 15.35 GB/s | 32.09 GB/s | 🟢 +109.10% |
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Latency` | 3279.40 µs | 1568.33 µs | 🟢 -52.18% |
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 347.41 µs | 29.68 µs | ⚪ -91.46% |
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Throughput` | 5.12 GOP/s | 10.70 GOP/s | 🟢 +109.10% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Bandwidth` | 10.16 GB/s | 29.49 GB/s | 🟢 +190.31% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency` | 3302.77 µs | 1137.68 µs | 🟢 -65.55% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 314.12 µs | 11.30 µs | ⚪ -96.40% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Throughput` | 2.54 GOP/s | 7.37 GOP/s | 🟢 +190.31% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Bandwidth` | 5.23 GB/s | 15.84 GB/s | 🟢 +202.61% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency` | 3204.97 µs | 1059.11 µs | 🟢 -66.95% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency MAD` | 78.33 µs | 4.19 µs | ⚪ -94.65% |
| `DepthwiseConv1d` | `npu1-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_4` | `Latency MAD` | 5.47 µs | 46.70 µs | ⚪ +753.55% |
| `ElementwiseAdd` | `npu1-ElementwiseAdd-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 616.96 µs | 551.85 µs | ⚪ -10.55% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Bandwidth` | 26.45 GB/s | 14.51 GB/s | 🔴 -45.15% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 410.08 µs | 827.67 µs | ⚪ +101.83% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Throughput` | 4.41 GOP/s | 2.42 GOP/s | 🔴 -45.15% |
| `Emit` | `npu1-Emit-eight_carried` | `Latency MAD` | 6.90 µs | 9.79 µs | ⚪ +41.89% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 18.20 GB/s | 11.59 GB/s | 🔴 -36.29% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 1844.15 µs | 2894.54 µs | 🔴 +56.96% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 55.26 µs | 379.40 µs | ⚪ +586.52% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 4.55 GOP/s | 2.90 GOP/s | 🔴 -36.29% |
| `GEMM` | `npu1-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Bandwidth` | 2.70 GB/s | 3.23 GB/s | 🟢 +19.77% |
| `GEMM` | `npu1-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 786.54 µs | 347.26 µs | ⚪ -55.85% |
| `GEMM` | `npu1-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Throughput` | 1840.58 GOP/s | 2204.55 GOP/s | 🟢 +19.77% |
| `GEMV` | `npu1-GEMV-M_1536-K_12288-num_aie_columns_4-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 178.73 µs | 283.93 µs | ⚪ +58.87% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Bandwidth` | 10.27 GB/s | 15.69 GB/s | 🟢 +52.88% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Latency` | 3270.49 µs | 2139.24 µs | 🟢 -34.59% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 359.48 µs | 17.43 µs | ⚪ -95.15% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Throughput` | 10.26 GOP/s | 15.69 GOP/s | 🟢 +52.88% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 658.29 µs | 317.33 µs | ⚪ -51.80% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Bandwidth` | 27.03 GB/s | 10.21 GB/s | 🔴 -62.23% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency` | 1242.05 µs | 3288.12 µs | 🔴 +164.73% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 78.61 µs | 335.35 µs | ⚪ +326.61% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Throughput` | 27.02 GOP/s | 10.20 GOP/s | 🔴 -62.23% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 41.03 µs | 11.10 µs | ⚪ -72.96% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 385.59 µs | 642.92 µs | ⚪ +66.74% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Bandwidth` | 21.10 GB/s | 6.68 GB/s | 🔴 -68.36% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Latency` | 993.93 µs | 3141.24 µs | 🔴 +216.04% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Latency MAD` | 10.48 µs | 209.10 µs | ⚪ +1895.32% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Throughput` | 1.32 GOP/s | 0.42 GOP/s | 🔴 -68.36% |
| `Log` | `npu1-Log-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 218.52 µs | 177.70 µs | ⚪ -18.68% |
| `MHA` | `npu1-MHA-num_heads_1-seq_len_16384-num_pipelines_4` | `Latency MAD` | 50.43 µs | 120.89 µs | ⚪ +139.70% |
| `MHA` | `npu1-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_4` | `Latency MAD` | 333.87 µs | 141.45 µs | ⚪ -57.63% |
| `Magnitude` | `npu1-Magnitude-rows_4096-width_640-num_aie_columns_4` | `Latency MAD` | 94.24 µs | 270.59 µs | ⚪ +187.14% |
| `Merge` | `npu1-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 6.26 µs | 7.49 µs | ⚪ +19.67% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Bandwidth` | 9.94 GB/s | 28.09 GB/s | 🟢 +182.52% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency` | 3375.67 µs | 1194.83 µs | 🟢 -64.60% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 419.87 µs | 7.62 µs | ⚪ -98.18% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Throughput` | 9.94 GOP/s | 28.08 GOP/s | 🟢 +182.52% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 11.24 µs | 6.79 µs | ⚪ -39.58% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 321.86 µs | 402.55 µs | ⚪ +25.07% |
| `Resample` | `npu1-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 280.78 µs | 173.89 µs | ⚪ -38.07% |
| `ResampleTaps` | `npu1-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 29.43 µs | 43.90 µs | ⚪ +49.18% |
| `RoPE` | `npu1-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 29.79 µs | 10.98 µs | ⚪ -63.14% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Bandwidth` | 10.92 GB/s | 28.54 GB/s | 🟢 +161.28% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency` | 3072.45 µs | 1175.93 µs | 🟢 -61.73% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 436.03 µs | 18.53 µs | ⚪ -95.75% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Throughput` | 2.73 GOP/s | 7.13 GOP/s | 🟢 +161.28% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Bandwidth` | 11.16 GB/s | 28.44 GB/s | 🟢 +154.82% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency` | 3006.87 µs | 1180.00 µs | 🟢 -60.76% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 607.32 µs | 15.12 µs | ⚪ -97.51% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Throughput` | 2.79 GOP/s | 7.11 GOP/s | 🟢 +154.82% |
| `Sample` | `npu1-Sample-llama` | `Latency MAD` | 11.52 µs | 18.67 µs | ⚪ +62.05% |
| `SelectiveScan` | `npu1-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 345.87 µs | 285.48 µs | ⚪ -17.46% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 253.31 µs | 307.77 µs | ⚪ +21.50% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 29.40 GB/s | 10.94 GB/s | 🔴 -62.79% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 1141.19 µs | 3066.69 µs | 🔴 +168.73% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 42.46 µs | 724.90 µs | ⚪ +1607.07% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 7.35 GOP/s | 2.74 GOP/s | 🔴 -62.79% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 26.98 µs | 32.20 µs | ⚪ +19.32% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 10.36 GB/s | 29.65 GB/s | 🟢 +186.22% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 3239.42 µs | 1131.81 µs | 🟢 -65.06% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 194.32 µs | 23.96 µs | ⚪ -87.67% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 2.59 GOP/s | 7.41 GOP/s | 🟢 +186.22% |
| `flm/gemm` | `npu1-M_1024-K_2560-N_2560-epilogue_none-rounding_conv_even` | `Latency MAD` | 99.90 µs | 139.01 µs | ⚪ +39.15% |
| `flm/gemm` | `npu1-M_2048-K_2048-N_1024-epilogue_none-rounding_conv_even` | `Latency MAD` | 7.08 µs | 192.78 µs | ⚪ +2623.31% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 375.51 µs | 243.71 µs | ⚪ -35.10% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 317.63 µs | 753.29 µs | ⚪ +137.16% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 466.66 µs | 954.95 µs | ⚪ +104.63% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 470.44 µs | 632.84 µs | ⚪ +34.52% |

