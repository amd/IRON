# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Bandwidth` | 32.62 GB/s | 15.54 GB/s | 🔴 -52.35% |
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Latency` | 1543.15 µs | 3238.63 µs | 🔴 +109.87% |
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 41.59 µs | 381.74 µs | ⚪ +817.80% |
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Throughput` | 10.87 GOP/s | 5.18 GOP/s | 🔴 -52.35% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 21.36 µs | 10.07 µs | ⚪ -52.86% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Bandwidth` | 5.45 GB/s | 15.75 GB/s | 🟢 +188.76% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency` | 3076.42 µs | 1065.39 µs | 🟢 -65.37% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency MAD` | 174.72 µs | 4.59 µs | ⚪ -97.37% |
| `DepthwiseConv1d` | `npu1-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_4` | `Latency MAD` | 20.62 µs | 27.57 µs | ⚪ +33.72% |
| `ElementwiseAdd` | `npu1-ElementwiseAdd-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 748.20 µs | 480.08 µs | ⚪ -35.83% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 456.68 µs | 422.09 µs | ⚪ -7.57% |
| `Emit` | `npu1-Emit-eight_carried` | `Latency MAD` | 7.10 µs | 4.69 µs | ⚪ -33.99% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 32.28 µs | 85.74 µs | ⚪ +165.60% |
| `GEMM` | `npu1-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 327.28 µs | 522.03 µs | ⚪ +59.51% |
| `GEMV` | `npu1-GEMV-M_1536-K_12288-num_aie_columns_4-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 172.51 µs | 231.67 µs | ⚪ +34.29% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 413.52 µs | 350.36 µs | ⚪ -15.27% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 431.82 µs | 1068.89 µs | ⚪ +147.53% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 446.09 µs | 350.75 µs | ⚪ -21.37% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 11.11 GB/s | 29.56 GB/s | 🟢 +166.18% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 3021.40 µs | 1135.11 µs | 🟢 -62.43% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 492.78 µs | 47.10 µs | ⚪ -90.44% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 16.66 GOP/s | 44.34 GOP/s | 🟢 +166.18% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Bandwidth` | 6.86 GB/s | 21.03 GB/s | 🟢 +206.45% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Latency` | 3055.78 µs | 997.16 µs | 🟢 -67.37% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Latency MAD` | 99.90 µs | 12.17 µs | ⚪ -87.82% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Throughput` | 0.43 GOP/s | 1.31 GOP/s | 🟢 +206.45% |
| `Log` | `npu1-Log-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 215.35 µs | 341.90 µs | ⚪ +58.77% |
| `MHA` | `npu1-MHA-num_heads_1-seq_len_16384-num_pipelines_4` | `Latency MAD` | 59.96 µs | 109.89 µs | ⚪ +83.27% |
| `MHA` | `npu1-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_4` | `Latency MAD` | 85.90 µs | 95.37 µs | ⚪ +11.02% |
| `Magnitude` | `npu1-Magnitude-rows_4096-width_640-num_aie_columns_4` | `Latency MAD` | 120.50 µs | 449.97 µs | ⚪ +273.43% |
| `Merge` | `npu1-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 32.93 µs | 10.72 µs | ⚪ -67.45% |
| `PatchPositions` | `npu1-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 6.61 µs | 11.65 µs | ⚪ +76.19% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 422.67 µs | 678.42 µs | ⚪ +60.51% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 908.36 µs | 362.32 µs | ⚪ -60.11% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 625.31 µs | 292.83 µs | ⚪ -53.17% |
| `Resample` | `npu1-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 304.29 µs | 219.99 µs | ⚪ -27.70% |
| `ResampleTaps` | `npu1-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 113.69 µs | 75.32 µs | ⚪ -33.75% |
| `RoPE` | `npu1-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 15.68 µs | 25.30 µs | ⚪ +61.37% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 489.03 µs | 326.82 µs | ⚪ -33.17% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 492.24 µs | 189.59 µs | ⚪ -61.48% |
| `Sample` | `npu1-Sample-llama` | `Latency MAD` | 42.61 µs | 12.46 µs | ⚪ -70.76% |
| `SelectiveScan` | `npu1-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 89.27 µs | 160.85 µs | ⚪ +80.19% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 237.53 µs | 366.48 µs | ⚪ +54.29% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 1200.03 µs | 217.47 µs | ⚪ -81.88% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 28.45 µs | 21.51 µs | ⚪ -24.39% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 30.34 GB/s | 10.81 GB/s | 🔴 -64.35% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 1106.08 µs | 3102.68 µs | 🔴 +180.51% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 56.54 µs | 499.83 µs | ⚪ +784.08% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 7.58 GOP/s | 2.70 GOP/s | 🔴 -64.35% |
| `flm/gemm` | `npu1-M_1024-K_2560-N_2560-epilogue_none-rounding_conv_even` | `Latency MAD` | 117.39 µs | 53.46 µs | ⚪ -54.46% |
| `flm/gemm` | `npu1-M_2048-K_2048-N_1024-epilogue_none-rounding_conv_even` | `Latency MAD` | 669.73 µs | 436.99 µs | ⚪ -34.75% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 781.97 µs | 321.22 µs | ⚪ -58.92% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 845.93 µs | 1050.89 µs | ⚪ +24.23% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 745.36 µs | 677.55 µs | ⚪ -9.10% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 697.50 µs | 3153.80 µs | ⚪ +352.16% |

