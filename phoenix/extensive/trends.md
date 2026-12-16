# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Bandwidth` | 31.75 GB/s | 15.58 GB/s | 🔴 -50.91% |
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Latency` | 1585.27 µs | 3229.62 µs | 🔴 +103.73% |
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 108.32 µs | 393.78 µs | ⚪ +263.53% |
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Throughput` | 10.58 GOP/s | 5.19 GOP/s | 🔴 -50.91% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 489.66 µs | 421.76 µs | ⚪ -13.87% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency MAD` | 295.00 µs | 749.62 µs | ⚪ +154.10% |
| `DepthwiseConv1d` | `npu1-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_4` | `Latency MAD` | 15.73 µs | 9.54 µs | ⚪ -39.36% |
| `ElementwiseAdd` | `npu1-ElementwiseAdd-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 987.01 µs | 535.16 µs | ⚪ -45.78% |
| `Emit` | `npu1-Emit-eight_carried` | `Latency MAD` | 7.04 µs | 5.68 µs | ⚪ -19.36% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 14.09 GB/s | 9.95 GB/s | 🔴 -29.40% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 2381.34 µs | 3372.93 µs | 🔴 +41.64% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 9.54 µs | 312.10 µs | ⚪ +3172.14% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 3.52 GOP/s | 2.49 GOP/s | 🔴 -29.40% |
| `GEMM` | `npu1-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 470.96 µs | 250.08 µs | ⚪ -46.90% |
| `GEMV` | `npu1-GEMV-M_1536-K_12288-num_aie_columns_4-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 82.57 µs | 195.64 µs | ⚪ +136.94% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 199.51 µs | 438.65 µs | ⚪ +119.86% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Bandwidth` | 15.91 GB/s | 10.39 GB/s | 🔴 -34.67% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Latency` | 2110.43 µs | 3230.49 µs | 🔴 +53.07% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 46.10 µs | 407.96 µs | ⚪ +785.00% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Throughput` | 15.90 GOP/s | 10.39 GOP/s | 🔴 -34.67% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 43.66 µs | 308.88 µs | ⚪ +607.52% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 958.71 µs | 333.09 µs | ⚪ -65.26% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 433.80 µs | 349.86 µs | ⚪ -19.35% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Bandwidth` | 21.24 GB/s | 6.49 GB/s | 🔴 -69.43% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Latency` | 987.50 µs | 3230.26 µs | 🔴 +227.11% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Latency MAD` | 2.59 µs | 99.71 µs | ⚪ +3749.90% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Throughput` | 1.33 GOP/s | 0.41 GOP/s | 🔴 -69.43% |
| `Log` | `npu1-Log-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 321.19 µs | 239.36 µs | ⚪ -25.48% |
| `MHA` | `npu1-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_4` | `Latency MAD` | 118.93 µs | 130.76 µs | ⚪ +9.94% |
| `Magnitude` | `npu1-Magnitude-rows_4096-width_640-num_aie_columns_4` | `Latency MAD` | 50.67 µs | 130.21 µs | ⚪ +156.98% |
| `Merge` | `npu1-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 12.73 µs | 10.95 µs | ⚪ -14.01% |
| `PatchPositions` | `npu1-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 15.64 µs | 21.52 µs | ⚪ +37.56% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency` | 3255.82 µs | 1618.48 µs | 🟢 -50.29% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 358.92 µs | 508.34 µs | ⚪ +41.63% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 10.15 GB/s | 29.31 GB/s | 🟢 +188.64% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 3304.37 µs | 1144.79 µs | 🟢 -65.36% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 307.38 µs | 66.39 µs | ⚪ -78.40% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 10.15 GOP/s | 29.31 GOP/s | 🟢 +188.64% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 29.98 GB/s | 10.29 GB/s | 🔴 -65.69% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 1119.14 µs | 3262.20 µs | 🔴 +191.49% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 6.36 µs | 437.19 µs | ⚪ +6771.94% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 7.50 GOP/s | 2.57 GOP/s | 🔴 -65.69% |
| `Resample` | `npu1-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 236.76 µs | 186.46 µs | ⚪ -21.24% |
| `ResampleTaps` | `npu1-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 125.67 µs | 60.53 µs | ⚪ -51.83% |
| `RoPE` | `npu1-RoPE-rows_4096-cols_512-angle_rows_8` | `Bandwidth` | 2.82 GB/s | 25.28 GB/s | 🟢 +795.33% |
| `RoPE` | `npu1-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency` | 2973.78 µs | 332.14 µs | 🟢 -88.83% |
| `RoPE` | `npu1-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 512.55 µs | 19.88 µs | ⚪ -96.12% |
| `RoPE` | `npu1-RoPE-rows_4096-cols_512-angle_rows_8` | `Throughput` | 2.12 GOP/s | 18.94 GOP/s | 🟢 +795.33% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Bandwidth` | 10.23 GB/s | 28.13 GB/s | 🟢 +174.97% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency` | 3281.18 µs | 1193.28 µs | 🟢 -63.63% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 197.07 µs | 101.77 µs | ⚪ -48.36% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Throughput` | 2.56 GOP/s | 7.03 GOP/s | 🟢 +174.97% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Bandwidth` | 11.13 GB/s | 28.74 GB/s | 🟢 +158.20% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 931.31 µs | 33.01 µs | ⚪ -96.46% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Throughput` | 2.78 GOP/s | 7.18 GOP/s | 🟢 +158.20% |
| `SelectiveScan` | `npu1-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 448.46 µs | 363.36 µs | ⚪ -18.98% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 10.23 GB/s | 29.72 GB/s | 🟢 +190.63% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 3281.16 µs | 1128.97 µs | 🟢 -65.59% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 379.01 µs | 20.39 µs | ⚪ -94.62% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 2.56 GOP/s | 7.43 GOP/s | 🟢 +190.63% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Bandwidth` | 6.51 GB/s | 2.75 GB/s | 🔴 -57.72% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency` | 1287.87 µs | 3046.22 µs | 🔴 +136.53% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 64.37 µs | 85.23 µs | ⚪ +32.41% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Throughput` | 1.63 GOP/s | 0.69 GOP/s | 🔴 -57.72% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 289.46 µs | 263.34 µs | ⚪ -9.02% |
| `flm/gemm` | `npu1-M_1024-K_2560-N_2560-epilogue_none-rounding_conv_even` | `Latency MAD` | 330.37 µs | 57.57 µs | ⚪ -82.57% |
| `flm/gemm` | `npu1-M_2048-K_2048-N_1024-epilogue_none-rounding_conv_even` | `Latency MAD` | 1063.46 µs | 23.01 µs | ⚪ -97.84% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 675.40 µs | 274.75 µs | ⚪ -59.32% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 382.88 µs | 445.93 µs | ⚪ +16.47% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 230.64 µs | 565.87 µs | ⚪ +145.35% |

