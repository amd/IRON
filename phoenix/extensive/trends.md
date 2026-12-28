# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Bandwidth` | 16.02 GB/s | 32.04 GB/s | 🟢 +99.92% |
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Latency` | 3140.91 µs | 1571.07 µs | 🟢 -49.98% |
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 355.31 µs | 11.74 µs | ⚪ -96.70% |
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Throughput` | 5.34 GOP/s | 10.68 GOP/s | 🟢 +99.92% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Bandwidth` | 11.29 GB/s | 27.89 GB/s | 🟢 +147.08% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency` | 2972.31 µs | 1202.98 µs | 🟢 -59.53% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 708.24 µs | 118.87 µs | ⚪ -83.22% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Throughput` | 2.82 GOP/s | 6.97 GOP/s | 🟢 +147.08% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Bandwidth` | 5.48 GB/s | 14.80 GB/s | 🟢 +169.95% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency` | 3060.14 µs | 1133.58 µs | 🟢 -62.96% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency MAD` | 371.21 µs | 172.04 µs | ⚪ -53.65% |
| `DepthwiseConv1d` | `npu1-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_4` | `Latency MAD` | 29.43 µs | 10.67 µs | ⚪ -63.76% |
| `ElementwiseAdd` | `npu1-ElementwiseAdd-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 642.73 µs | 812.12 µs | ⚪ +26.35% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Bandwidth` | 32.46 GB/s | 14.73 GB/s | 🔴 -54.63% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency` | 1550.57 µs | 3417.61 µs | 🔴 +120.41% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 29.06 µs | 789.21 µs | ⚪ +2615.85% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Throughput` | 5.41 GOP/s | 2.45 GOP/s | 🔴 -54.63% |
| `Emit` | `npu1-Emit-eight_carried` | `Latency MAD` | 10.92 µs | 12.52 µs | ⚪ +14.68% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 15.94 GB/s | 10.31 GB/s | 🔴 -35.30% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 2105.20 µs | 3253.61 µs | 🔴 +54.55% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 354.61 µs | 254.61 µs | ⚪ -28.20% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 3.98 GOP/s | 2.58 GOP/s | 🔴 -35.30% |
| `GEMM` | `npu1-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 674.78 µs | 385.36 µs | ⚪ -42.89% |
| `GEMV` | `npu1-GEMV-M_1536-K_12288-num_aie_columns_4-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 317.32 µs | 165.58 µs | ⚪ -47.82% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 485.56 µs | 315.63 µs | ⚪ -35.00% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 211.52 µs | 117.85 µs | ⚪ -44.28% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 259.84 µs | 279.26 µs | ⚪ +7.47% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 1216.01 µs | 441.97 µs | ⚪ -63.65% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 10.34 GB/s | 30.08 GB/s | 🟢 +191.00% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 3245.93 µs | 1115.42 µs | 🟢 -65.64% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 308.13 µs | 10.92 µs | ⚪ -96.46% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 15.51 GOP/s | 45.12 GOP/s | 🟢 +191.00% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Bandwidth` | 6.53 GB/s | 21.03 GB/s | 🟢 +222.33% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Latency` | 3213.82 µs | 997.05 µs | 🟢 -68.98% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Latency MAD` | 105.20 µs | 7.51 µs | ⚪ -92.86% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Throughput` | 0.41 GOP/s | 1.31 GOP/s | 🟢 +222.33% |
| `Log` | `npu1-Log-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 270.90 µs | 325.72 µs | ⚪ +20.24% |
| `MHA` | `npu1-MHA-num_heads_1-seq_len_16384-num_pipelines_4` | `Latency MAD` | 123.88 µs | 82.10 µs | ⚪ -33.73% |
| `MHA` | `npu1-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_4` | `Latency MAD` | 94.91 µs | 78.18 µs | ⚪ -17.63% |
| `Magnitude` | `npu1-Magnitude-rows_4096-width_640-num_aie_columns_4` | `Latency MAD` | 154.00 µs | 366.85 µs | ⚪ +138.22% |
| `Merge` | `npu1-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 10.85 µs | 1.84 µs | ⚪ -83.01% |
| `PatchPositions` | `npu1-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 9.09 µs | 34.84 µs | ⚪ +283.22% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 29.53 GB/s | 11.43 GB/s | 🔴 -61.28% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 1136.40 µs | 2935.04 µs | 🔴 +158.27% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 11.25 µs | 661.50 µs | ⚪ +5779.46% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 29.53 GOP/s | 11.43 GOP/s | 🔴 -61.28% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 29.37 GB/s | 9.60 GB/s | 🔴 -67.31% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 1142.32 µs | 3494.59 µs | 🔴 +205.92% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 42.96 µs | 384.23 µs | ⚪ +794.47% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 7.34 GOP/s | 2.40 GOP/s | 🔴 -67.31% |
| `Resample` | `npu1-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 310.64 µs | 119.92 µs | ⚪ -61.39% |
| `ResampleTaps` | `npu1-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 101.94 µs | 75.01 µs | ⚪ -26.42% |
| `RoPE` | `npu1-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 8.10 µs | 13.38 µs | ⚪ +65.29% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 642.01 µs | 352.73 µs | ⚪ -45.06% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 494.33 µs | 1017.34 µs | ⚪ +105.80% |
| `Sample` | `npu1-Sample-llama` | `Latency MAD` | 29.22 µs | 11.88 µs | ⚪ -59.35% |
| `SelectiveScan` | `npu1-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 250.52 µs | 210.65 µs | ⚪ -15.92% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 976.04 µs | 420.15 µs | ⚪ -56.95% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 28.18 µs | 733.48 µs | ⚪ +2502.57% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Bandwidth` | 2.76 GB/s | 6.33 GB/s | 🟢 +129.87% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency` | 3044.74 µs | 1324.57 µs | 🟢 -56.50% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 182.38 µs | 106.01 µs | ⚪ -41.87% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Throughput` | 0.69 GOP/s | 1.58 GOP/s | 🟢 +129.87% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 29.69 GB/s | 10.12 GB/s | 🔴 -65.92% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 1130.05 µs | 3315.53 µs | 🔴 +193.40% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 13.63 µs | 455.40 µs | ⚪ +3241.00% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 7.42 GOP/s | 2.53 GOP/s | 🔴 -65.92% |
| `flm/gemm` | `npu1-M_1024-K_2560-N_2560-epilogue_none-rounding_conv_even` | `Latency MAD` | 89.00 µs | 143.54 µs | ⚪ +61.29% |
| `flm/gemm` | `npu1-M_2048-K_2048-N_1024-epilogue_none-rounding_conv_even` | `Latency MAD` | 1003.24 µs | 12.96 µs | ⚪ -98.71% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency` | 33008.61 µs | 29012.59 µs | 🟢 -12.11% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 955.58 µs | 432.71 µs | ⚪ -54.72% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 643.61 µs | 342.22 µs | ⚪ -46.83% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 388.66 µs | 538.86 µs | ⚪ +38.65% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 577.05 µs | 328.40 µs | ⚪ -43.09% |

