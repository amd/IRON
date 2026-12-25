# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Bandwidth` | 13.57 GB/s | 32.18 GB/s | 🟢 +137.25% |
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Latency` | 3710.26 µs | 1563.88 µs | 🟢 -57.85% |
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 820.22 µs | 42.42 µs | ⚪ -94.83% |
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Throughput` | 4.52 GOP/s | 10.73 GOP/s | 🟢 +137.25% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 931.78 µs | 338.94 µs | ⚪ -63.62% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Bandwidth` | 15.84 GB/s | 5.22 GB/s | 🔴 -67.07% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency` | 1058.99 µs | 3215.71 µs | 🔴 +203.66% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency MAD` | 6.06 µs | 363.88 µs | ⚪ +5907.59% |
| `DepthwiseConv1d` | `npu1-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_4` | `Latency MAD` | 8.28 µs | 9.47 µs | ⚪ +14.27% |
| `ElementwiseAdd` | `npu1-ElementwiseAdd-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 23.61 µs | 31.54 µs | ⚪ +33.58% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 258.74 µs | 852.89 µs | ⚪ +229.63% |
| `Emit` | `npu1-Emit-eight_carried` | `Latency MAD` | 3.91 µs | 7.91 µs | ⚪ +102.32% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 325.41 µs | 481.41 µs | ⚪ +47.94% |
| `GEMM` | `npu1-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 365.45 µs | 473.33 µs | ⚪ +29.52% |
| `GEMV` | `npu1-GEMV-M_1536-K_12288-num_aie_columns_4-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 229.02 µs | 199.25 µs | ⚪ -13.00% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 645.18 µs | 577.56 µs | ⚪ -10.48% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Bandwidth` | 10.89 GB/s | 15.68 GB/s | 🟢 +43.92% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Latency` | 3081.93 µs | 2141.47 µs | 🟢 -30.52% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 225.60 µs | 6.82 µs | ⚪ -96.98% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Throughput` | 10.89 GOP/s | 15.67 GOP/s | 🟢 +43.92% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Bandwidth` | 12.46 GB/s | 27.30 GB/s | 🟢 +119.12% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 1146.08 µs | 10.08 µs | ⚪ -99.12% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Throughput` | 12.45 GOP/s | 27.28 GOP/s | 🟢 +119.12% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 17.27 µs | 78.38 µs | ⚪ +353.90% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 10.47 GB/s | 29.25 GB/s | 🟢 +179.38% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 3204.70 µs | 1147.07 µs | 🟢 -64.21% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 368.29 µs | 49.97 µs | ⚪ -86.43% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 15.71 GOP/s | 43.88 GOP/s | 🟢 +179.38% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Latency MAD` | 786.68 µs | 133.02 µs | ⚪ -83.09% |
| `MHA` | `npu1-MHA-num_heads_1-seq_len_16384-num_pipelines_4` | `Latency MAD` | 235.49 µs | 78.38 µs | ⚪ -66.72% |
| `MHA` | `npu1-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_4` | `Latency MAD` | 71.29 µs | 123.06 µs | ⚪ +72.62% |
| `Magnitude` | `npu1-Magnitude-rows_4096-width_640-num_aie_columns_4` | `Latency MAD` | 297.25 µs | 59.34 µs | ⚪ -80.04% |
| `Merge` | `npu1-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 8.87 µs | 15.56 µs | ⚪ +75.43% |
| `PatchPositions` | `npu1-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 8.56 µs | 1.96 µs | ⚪ -77.12% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Bandwidth` | 28.18 GB/s | 10.91 GB/s | 🔴 -61.29% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency` | 1191.20 µs | 3077.46 µs | 🔴 +158.35% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 16.00 µs | 302.25 µs | ⚪ +1789.08% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Throughput` | 28.17 GOP/s | 10.90 GOP/s | 🔴 -61.29% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 27.84 GB/s | 10.65 GB/s | 🔴 -61.74% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 1205.31 µs | 3150.73 µs | 🔴 +161.40% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 198.69 µs | 308.99 µs | ⚪ +55.51% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 27.84 GOP/s | 10.65 GOP/s | 🔴 -61.74% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 33.76 µs | 18.02 µs | ⚪ -46.61% |
| `Resample` | `npu1-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 310.71 µs | 280.98 µs | ⚪ -9.57% |
| `ResampleTaps` | `npu1-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 179.73 µs | 68.20 µs | ⚪ -62.05% |
| `RoPE` | `npu1-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 113.09 µs | 8.39 µs | ⚪ -92.58% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 16.05 µs | 12.90 µs | ⚪ -19.63% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 304.29 µs | 860.07 µs | ⚪ +182.65% |
| `Sample` | `npu1-Sample-llama` | `Latency MAD` | 11.08 µs | 31.35 µs | ⚪ +182.97% |
| `SelectiveScan` | `npu1-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Bandwidth` | 0.09 GB/s | 0.10 GB/s | 🟢 +13.29% |
| `SelectiveScan` | `npu1-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency` | 9513.99 µs | 8397.73 µs | 🟢 -11.73% |
| `SelectiveScan` | `npu1-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 404.13 µs | 41.31 µs | ⚪ -89.78% |
| `SelectiveScan` | `npu1-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Throughput` | 2.20 GOP/s | 2.50 GOP/s | 🟢 +13.29% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 344.47 µs | 230.99 µs | ⚪ -32.94% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 29.61 GB/s | 12.50 GB/s | 🔴 -57.80% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 43.55 µs | 776.64 µs | ⚪ +1683.45% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 7.40 GOP/s | 3.12 GOP/s | 🔴 -57.80% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Bandwidth` | 2.64 GB/s | 6.55 GB/s | 🟢 +147.79% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency` | 3173.12 µs | 1280.55 µs | 🟢 -59.64% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 55.82 µs | 29.73 µs | ⚪ -46.74% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Throughput` | 0.66 GOP/s | 1.64 GOP/s | 🟢 +147.79% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 30.15 GB/s | 9.92 GB/s | 🔴 -67.10% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 1112.83 µs | 3382.05 µs | 🔴 +203.91% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 22.44 µs | 288.39 µs | ⚪ +1185.34% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 7.54 GOP/s | 2.48 GOP/s | 🔴 -67.10% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 663.35 µs | 468.63 µs | ⚪ -29.35% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 430.96 µs | 265.24 µs | ⚪ -38.45% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 661.75 µs | 506.43 µs | ⚪ -23.47% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 1012.77 µs | 512.92 µs | ⚪ -49.35% |

