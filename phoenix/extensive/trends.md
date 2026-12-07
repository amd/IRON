# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Bandwidth` | 31.84 GB/s | 16.62 GB/s | 🔴 -47.81% |
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Latency` | 1580.90 µs | 3029.18 µs | 🔴 +91.61% |
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 76.50 µs | 506.81 µs | ⚪ +562.46% |
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Throughput` | 10.61 GOP/s | 5.54 GOP/s | 🔴 -47.81% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 235.77 µs | 303.91 µs | ⚪ +28.90% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency MAD` | 14.56 µs | 32.68 µs | ⚪ +124.42% |
| `DepthwiseConv1d` | `npu1-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_4` | `Latency` | 340.80 µs | 367.63 µs | 🔴 +7.87% |
| `DepthwiseConv1d` | `npu1-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_4` | `Latency MAD` | 12.89 µs | 12.01 µs | ⚪ -6.84% |
| `ElementwiseAdd` | `npu1-ElementwiseAdd-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 944.36 µs | 411.13 µs | ⚪ -56.46% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Bandwidth` | 32.51 GB/s | 15.49 GB/s | 🔴 -52.36% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency` | 1547.95 µs | 3249.52 µs | 🔴 +109.92% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 64.48 µs | 490.32 µs | ⚪ +660.41% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Throughput` | 5.42 GOP/s | 2.58 GOP/s | 🔴 -52.36% |
| `Emit` | `npu1-Emit-eight_carried` | `Latency MAD` | 8.10 µs | 1.42 µs | ⚪ -82.49% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 17.90 GB/s | 11.07 GB/s | 🔴 -38.17% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 30.64 µs | 585.64 µs | ⚪ +1811.48% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 4.47 GOP/s | 2.77 GOP/s | 🔴 -38.17% |
| `GEMM` | `npu1-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 492.94 µs | 446.67 µs | ⚪ -9.39% |
| `GEMV` | `npu1-GEMV-M_1536-K_12288-num_aie_columns_4-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 198.14 µs | 9.96 µs | ⚪ -94.97% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 350.94 µs | 492.56 µs | ⚪ +40.36% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Latency` | 2404.54 µs | 3358.25 µs | 🔴 +39.66% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 1268.53 µs | 537.55 µs | ⚪ -57.62% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Bandwidth` | 10.47 GB/s | 28.42 GB/s | 🟢 +171.34% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency` | 3204.45 µs | 1180.95 µs | 🟢 -63.15% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 440.16 µs | 16.98 µs | ⚪ -96.14% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Throughput` | 15.71 GOP/s | 42.62 GOP/s | 🟢 +171.34% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 355.62 µs | 208.13 µs | ⚪ -41.48% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Bandwidth` | 17.50 GB/s | 6.57 GB/s | 🔴 -62.44% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Latency` | 1198.16 µs | 3189.66 µs | 🔴 +166.21% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Latency MAD` | 208.63 µs | 197.14 µs | ⚪ -5.51% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Throughput` | 1.09 GOP/s | 0.41 GOP/s | 🔴 -62.44% |
| `Log` | `npu1-Log-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 371.90 µs | 221.12 µs | ⚪ -40.54% |
| `MHA` | `npu1-MHA-num_heads_1-seq_len_16384-num_pipelines_4` | `Latency MAD` | 95.64 µs | 123.78 µs | ⚪ +29.42% |
| `MHA` | `npu1-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_4` | `Latency MAD` | 100.79 µs | 114.03 µs | ⚪ +13.13% |
| `Magnitude` | `npu1-Magnitude-rows_4096-width_640-num_aie_columns_4` | `Latency MAD` | 64.49 µs | 59.83 µs | ⚪ -7.23% |
| `Merge` | `npu1-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 6.58 µs | 11.15 µs | ⚪ +69.46% |
| `PatchPositions` | `npu1-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 11.86 µs | 22.75 µs | ⚪ +91.88% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Bandwidth` | 10.04 GB/s | 28.06 GB/s | 🟢 +179.39% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency` | 3341.98 µs | 1196.19 µs | 🟢 -64.21% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 350.94 µs | 9.71 µs | ⚪ -97.23% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Throughput` | 10.04 GOP/s | 28.05 GOP/s | 🟢 +179.39% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 272.51 µs | 684.60 µs | ⚪ +151.22% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 449.28 µs | 379.41 µs | ⚪ -15.55% |
| `Resample` | `npu1-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 374.76 µs | 177.98 µs | ⚪ -52.51% |
| `ResampleTaps` | `npu1-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 73.83 µs | 121.16 µs | ⚪ +64.11% |
| `RoPE` | `npu1-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 7.23 µs | 307.13 µs | ⚪ +4145.91% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Bandwidth` | 27.58 GB/s | 10.48 GB/s | 🔴 -62.01% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency` | 1216.98 µs | 3203.07 µs | 🔴 +163.20% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 156.58 µs | 330.25 µs | ⚪ +110.91% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Throughput` | 6.89 GOP/s | 2.62 GOP/s | 🔴 -62.01% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Bandwidth` | 10.92 GB/s | 27.59 GB/s | 🟢 +152.74% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 1010.95 µs | 69.56 µs | ⚪ -93.12% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Throughput` | 2.73 GOP/s | 6.90 GOP/s | 🟢 +152.74% |
| `Sample` | `npu1-Sample-llama` | `Latency MAD` | 15.93 µs | 54.55 µs | ⚪ +242.52% |
| `SelectiveScan` | `npu1-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 255.17 µs | 166.43 µs | ⚪ -34.78% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Bandwidth` | 16.97 GB/s | 10.17 GB/s | 🔴 -40.09% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency` | 1977.42 µs | 3300.55 µs | 🔴 +66.91% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 173.66 µs | 466.38 µs | ⚪ +168.57% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Throughput` | 4.24 GOP/s | 2.54 GOP/s | 🔴 -40.09% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 10.20 µs | 18.32 µs | ⚪ +79.66% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency` | 2950.36 µs | 1710.28 µs | 🟢 -42.03% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 577.20 µs | 428.97 µs | ⚪ -25.68% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 25.43 GB/s | 10.66 GB/s | 🔴 -58.10% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 1319.30 µs | 3148.57 µs | 🔴 +138.65% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 224.87 µs | 344.01 µs | ⚪ +52.98% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 6.36 GOP/s | 2.66 GOP/s | 🔴 -58.10% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Bandwidth` | 1.58 GB/s | 0.54 GB/s | 🔴 -65.95% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Latency` | 1331.38 µs | 3910.30 µs | 🔴 +193.70% |
| `flm/gemm` | `npu1-M_1024-K_2560-N_2560-epilogue_none-rounding_conv_even` | `Latency MAD` | 248.70 µs | 351.08 µs | ⚪ +41.17% |
| `flm/gemm` | `npu1-M_2048-K_2048-N_1024-epilogue_none-rounding_conv_even` | `Latency MAD` | 123.27 µs | 553.43 µs | ⚪ +348.97% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 561.22 µs | 319.35 µs | ⚪ -43.10% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 465.29 µs | 944.85 µs | ⚪ +103.07% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 783.81 µs | 890.48 µs | ⚪ +13.61% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 517.26 µs | 1211.68 µs | ⚪ +134.25% |

