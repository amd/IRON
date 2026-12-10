# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Bandwidth` | 15.05 GB/s | 32.62 GB/s | 🟢 +116.65% |
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Latency` | 3343.29 µs | 1543.15 µs | 🟢 -53.84% |
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 397.67 µs | 41.59 µs | ⚪ -89.54% |
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Throughput` | 5.02 GOP/s | 10.87 GOP/s | 🟢 +116.65% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Bandwidth` | 10.10 GB/s | 29.61 GB/s | 🟢 +193.27% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency` | 3323.62 µs | 1133.30 µs | 🟢 -65.90% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 417.04 µs | 21.36 µs | ⚪ -94.88% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Throughput` | 2.52 GOP/s | 7.40 GOP/s | 🟢 +193.27% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Bandwidth` | 15.86 GB/s | 5.45 GB/s | 🔴 -65.61% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency` | 1058.09 µs | 3076.42 µs | 🔴 +190.75% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency MAD` | 4.71 µs | 174.72 µs | ⚪ +3610.43% |
| `DepthwiseConv1d` | `npu1-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_4` | `Latency MAD` | 24.72 µs | 20.62 µs | ⚪ -16.60% |
| `ElementwiseAdd` | `npu1-ElementwiseAdd-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 908.81 µs | 748.20 µs | ⚪ -17.67% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 782.94 µs | 456.68 µs | ⚪ -41.67% |
| `Emit` | `npu1-Emit-eight_carried` | `Latency MAD` | 13.51 µs | 7.10 µs | ⚪ -47.43% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 9.90 GB/s | 18.53 GB/s | 🟢 +87.26% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 3390.81 µs | 1810.80 µs | 🟢 -46.60% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 318.54 µs | 32.28 µs | ⚪ -89.87% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 2.47 GOP/s | 4.63 GOP/s | 🟢 +87.26% |
| `GEMM` | `npu1-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 57.84 µs | 327.28 µs | ⚪ +465.85% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 596.65 µs | 367.17 µs | ⚪ -38.46% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 263.48 µs | 413.52 µs | ⚪ +56.95% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Bandwidth` | 27.17 GB/s | 10.75 GB/s | 🔴 -60.44% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency` | 1235.68 µs | 3123.31 µs | 🔴 +152.76% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 69.85 µs | 431.82 µs | ⚪ +518.19% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Throughput` | 27.15 GOP/s | 10.74 GOP/s | 🔴 -60.44% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Bandwidth` | 28.20 GB/s | 11.16 GB/s | 🔴 -60.42% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency` | 1190.27 µs | 3007.56 µs | 🔴 +152.68% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 9.74 µs | 446.09 µs | ⚪ +4478.14% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Throughput` | 42.29 GOP/s | 16.74 GOP/s | 🔴 -60.42% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 294.94 µs | 492.78 µs | ⚪ +67.08% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Bandwidth` | 20.97 GB/s | 6.86 GB/s | 🔴 -67.27% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Latency` | 1000.30 µs | 3055.78 µs | 🔴 +205.49% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Latency MAD` | 12.46 µs | 99.90 µs | ⚪ +701.92% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Throughput` | 1.31 GOP/s | 0.43 GOP/s | 🔴 -67.27% |
| `Log` | `npu1-Log-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 157.07 µs | 215.35 µs | ⚪ +37.10% |
| `MHA` | `npu1-MHA-num_heads_1-seq_len_16384-num_pipelines_4` | `Latency MAD` | 83.57 µs | 59.96 µs | ⚪ -28.25% |
| `Magnitude` | `npu1-Magnitude-rows_4096-width_640-num_aie_columns_4` | `Latency MAD` | 89.45 µs | 120.50 µs | ⚪ +34.71% |
| `Merge` | `npu1-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 2.57 µs | 32.93 µs | ⚪ +1181.40% |
| `PatchPositions` | `npu1-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 10.33 µs | 6.61 µs | ⚪ -36.01% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Bandwidth` | 28.19 GB/s | 9.69 GB/s | 🔴 -65.62% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency` | 1190.60 µs | 3462.65 µs | 🔴 +190.83% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 14.26 µs | 422.67 µs | ⚪ +2864.57% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Throughput` | 28.18 GOP/s | 9.69 GOP/s | 🔴 -65.62% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 770.20 µs | 908.36 µs | ⚪ +17.94% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 29.69 GB/s | 11.75 GB/s | 🔴 -60.42% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 1130.20 µs | 2855.59 µs | 🔴 +152.66% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 12.18 µs | 625.31 µs | ⚪ +5034.76% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 7.42 GOP/s | 2.94 GOP/s | 🔴 -60.42% |
| `Resample` | `npu1-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 221.56 µs | 304.29 µs | ⚪ +37.34% |
| `ResampleTaps` | `npu1-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 139.29 µs | 113.69 µs | ⚪ -18.38% |
| `RoPE` | `npu1-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 20.98 µs | 15.68 µs | ⚪ -25.28% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 463.66 µs | 489.03 µs | ⚪ +5.47% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 450.41 µs | 492.24 µs | ⚪ +9.29% |
| `Sample` | `npu1-Sample-llama` | `Latency MAD` | 21.78 µs | 42.61 µs | ⚪ +95.61% |
| `SelectiveScan` | `npu1-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 163.91 µs | 89.27 µs | ⚪ -45.54% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 754.60 µs | 237.53 µs | ⚪ -68.52% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 1734.32 µs | 1200.03 µs | ⚪ -30.81% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 48.42 µs | 28.45 µs | ⚪ -41.25% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 10.25 GB/s | 30.34 GB/s | 🟢 +195.82% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 3272.04 µs | 1106.08 µs | 🟢 -66.20% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 295.80 µs | 56.54 µs | ⚪ -80.89% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 2.56 GOP/s | 7.58 GOP/s | 🟢 +195.82% |
| `flm/gemm` | `npu1-M_1024-K_2560-N_2560-epilogue_none-rounding_conv_even` | `Latency MAD` | 270.20 µs | 117.39 µs | ⚪ -56.56% |
| `flm/gemm` | `npu1-M_2048-K_2048-N_1024-epilogue_none-rounding_conv_even` | `Latency MAD` | 109.98 µs | 669.73 µs | ⚪ +508.95% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 933.44 µs | 781.97 µs | ⚪ -16.23% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 1878.36 µs | 845.93 µs | ⚪ -54.96% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 708.57 µs | 745.36 µs | ⚪ +5.19% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 748.07 µs | 697.50 µs | ⚪ -6.76% |

