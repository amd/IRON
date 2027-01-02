# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Bandwidth` | 15.44 GB/s | 32.30 GB/s | 🟢 +109.17% |
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Latency` | 3259.82 µs | 1558.47 µs | 🟢 -52.19% |
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 607.15 µs | 8.84 µs | ⚪ -98.54% |
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Throughput` | 5.15 GOP/s | 10.77 GOP/s | 🟢 +109.17% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 564.06 µs | 328.38 µs | ⚪ -41.78% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency MAD` | 8.10 µs | 5.69 µs | ⚪ -29.85% |
| `DepthwiseConv1d` | `npu1-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_4` | `Latency MAD` | 26.56 µs | 9.38 µs | ⚪ -64.68% |
| `ElementwiseAdd` | `npu1-ElementwiseAdd-size_8388608-num_aie_columns_4-tile_size_4096` | `Bandwidth` | 15.72 GB/s | 32.16 GB/s | 🟢 +104.55% |
| `ElementwiseAdd` | `npu1-ElementwiseAdd-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency` | 3201.26 µs | 1565.06 µs | 🟢 -51.11% |
| `ElementwiseAdd` | `npu1-ElementwiseAdd-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 548.22 µs | 15.61 µs | ⚪ -97.15% |
| `ElementwiseAdd` | `npu1-ElementwiseAdd-size_8388608-num_aie_columns_4-tile_size_4096` | `Throughput` | 2.62 GOP/s | 5.36 GOP/s | 🟢 +104.55% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 508.09 µs | 339.26 µs | ⚪ -33.23% |
| `Emit` | `npu1-Emit-eight_carried` | `Latency MAD` | 1.49 µs | 1.88 µs | ⚪ +26.25% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 352.67 µs | 296.23 µs | ⚪ -16.01% |
| `GEMM` | `npu1-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 573.71 µs | 462.26 µs | ⚪ -19.43% |
| `GEMV` | `npu1-GEMV-M_1536-K_12288-num_aie_columns_4-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 601.84 µs | 260.02 µs | ⚪ -56.80% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 37.54 µs | 2.35 µs | ⚪ -93.75% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Latency` | 2394.90 µs | 3156.41 µs | 🔴 +31.80% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 365.91 µs | 218.50 µs | ⚪ -40.29% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Bandwidth` | 10.77 GB/s | 27.37 GB/s | 🟢 +154.20% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency` | 3118.21 µs | 1226.65 µs | 🟢 -60.66% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 584.24 µs | 9.41 µs | ⚪ -98.39% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Throughput` | 10.76 GOP/s | 27.35 GOP/s | 🟢 +154.20% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Bandwidth` | 28.20 GB/s | 12.10 GB/s | 🔴 -57.10% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency` | 1190.14 µs | 2774.50 µs | 🔴 +133.12% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 8.78 µs | 768.26 µs | ⚪ +8647.58% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Throughput` | 42.29 GOP/s | 18.14 GOP/s | 🔴 -57.10% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 7.24 µs | 61.84 µs | ⚪ +754.21% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Latency MAD` | 154.27 µs | 650.68 µs | ⚪ +321.78% |
| `Log` | `npu1-Log-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 221.27 µs | 265.29 µs | ⚪ +19.89% |
| `MHA` | `npu1-MHA-num_heads_1-seq_len_16384-num_pipelines_4` | `Latency MAD` | 39.21 µs | 73.85 µs | ⚪ +88.36% |
| `MHA` | `npu1-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_4` | `Latency MAD` | 105.90 µs | 85.15 µs | ⚪ -19.60% |
| `Magnitude` | `npu1-Magnitude-rows_4096-width_640-num_aie_columns_4` | `Latency MAD` | 129.76 µs | 7.38 µs | ⚪ -94.31% |
| `Merge` | `npu1-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 3.43 µs | 12.58 µs | ⚪ +266.56% |
| `PatchPositions` | `npu1-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 13.50 µs | 19.59 µs | ⚪ +45.04% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Bandwidth` | 10.33 GB/s | 28.17 GB/s | 🟢 +172.63% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency` | 3248.36 µs | 1191.49 µs | 🟢 -63.32% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 315.61 µs | 14.33 µs | ⚪ -95.46% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Throughput` | 10.33 GOP/s | 28.16 GOP/s | 🟢 +172.63% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 995.02 µs | 363.27 µs | ⚪ -63.49% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 11.75 GB/s | 29.78 GB/s | 🟢 +153.54% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 2856.67 µs | 1126.71 µs | 🟢 -60.56% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 717.63 µs | 21.74 µs | ⚪ -96.97% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 2.94 GOP/s | 7.45 GOP/s | 🟢 +153.54% |
| `Resample` | `npu1-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 195.94 µs | 295.32 µs | ⚪ +50.72% |
| `ResampleTaps` | `npu1-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 43.06 µs | 78.72 µs | ⚪ +82.83% |
| `RoPE` | `npu1-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 24.17 µs | 18.75 µs | ⚪ -22.41% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Bandwidth` | 23.11 GB/s | 11.04 GB/s | 🔴 -52.22% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency` | 1452.10 µs | 3038.96 µs | 🔴 +109.28% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 357.62 µs | 412.23 µs | ⚪ +15.27% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Throughput` | 5.78 GOP/s | 2.76 GOP/s | 🔴 -52.22% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Bandwidth` | 28.65 GB/s | 10.60 GB/s | 🔴 -63.02% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency` | 1171.36 µs | 3167.54 µs | 🔴 +170.41% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 8.83 µs | 650.47 µs | ⚪ +7269.14% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Throughput` | 7.16 GOP/s | 2.65 GOP/s | 🔴 -63.02% |
| `Sample` | `npu1-Sample-llama` | `Latency MAD` | 8.87 µs | 16.41 µs | ⚪ +85.08% |
| `SelectiveScan` | `npu1-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 256.25 µs | 160.66 µs | ⚪ -37.30% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 756.24 µs | 153.30 µs | ⚪ -79.73% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 11.49 µs | 186.06 µs | ⚪ +1519.74% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 75.73 µs | 745.84 µs | ⚪ +884.90% |
| `flm/gemm` | `npu1-M_1024-K_2560-N_2560-epilogue_none-rounding_conv_even` | `Latency MAD` | 150.57 µs | 417.68 µs | ⚪ +177.39% |
| `flm/gemm` | `npu1-M_2048-K_2048-N_1024-epilogue_none-rounding_conv_even` | `Latency MAD` | 545.07 µs | 1071.88 µs | ⚪ +96.65% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 624.27 µs | 429.75 µs | ⚪ -31.16% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 368.72 µs | 394.79 µs | ⚪ +7.07% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 357.46 µs | 872.34 µs | ⚪ +144.04% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 464.73 µs | 1565.03 µs | ⚪ +236.76% |

