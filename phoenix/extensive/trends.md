# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 917.98 µs | 397.67 µs | ⚪ -56.68% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Bandwidth` | 29.62 GB/s | 10.10 GB/s | 🔴 -65.91% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency` | 1133.00 µs | 3323.62 µs | 🔴 +193.35% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 70.31 µs | 417.04 µs | ⚪ +493.18% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Throughput` | 7.40 GOP/s | 2.52 GOP/s | 🔴 -65.91% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency MAD` | 90.31 µs | 4.71 µs | ⚪ -94.79% |
| `DepthwiseConv1d` | `npu1-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_4` | `Latency MAD` | 175.18 µs | 24.72 µs | ⚪ -85.89% |
| `ElementwiseAdd` | `npu1-ElementwiseAdd-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 696.34 µs | 908.81 µs | ⚪ +30.51% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 540.38 µs | 782.94 µs | ⚪ +44.89% |
| `Emit` | `npu1-Emit-eight_carried` | `Latency MAD` | 3.67 µs | 13.51 µs | ⚪ +267.93% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 378.09 µs | 318.54 µs | ⚪ -15.75% |
| `GEMM` | `npu1-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 311.56 µs | 57.84 µs | ⚪ -81.44% |
| `GEMV` | `npu1-GEMV-M_1536-K_12288-num_aie_columns_4-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 151.05 µs | 165.88 µs | ⚪ +9.82% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 10.70 µs | 596.65 µs | ⚪ +5478.80% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 360.30 µs | 263.48 µs | ⚪ -26.87% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 392.38 µs | 69.85 µs | ⚪ -82.20% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Bandwidth` | 10.56 GB/s | 28.20 GB/s | 🟢 +167.13% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency` | 3179.50 µs | 1190.27 µs | 🟢 -62.56% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 386.50 µs | 9.74 µs | ⚪ -97.48% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Throughput` | 15.83 GOP/s | 42.29 GOP/s | 🟢 +167.13% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 335.54 µs | 294.94 µs | ⚪ -12.10% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Latency MAD` | 78.90 µs | 12.46 µs | ⚪ -84.21% |
| `Log` | `npu1-Log-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 254.07 µs | 157.07 µs | ⚪ -38.18% |
| `MHA` | `npu1-MHA-num_heads_1-seq_len_16384-num_pipelines_4` | `Latency MAD` | 64.27 µs | 83.57 µs | ⚪ +30.03% |
| `MHA` | `npu1-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_4` | `Latency MAD` | 57.16 µs | 84.48 µs | ⚪ +47.78% |
| `Magnitude` | `npu1-Magnitude-rows_4096-width_640-num_aie_columns_4` | `Latency MAD` | 192.98 µs | 89.45 µs | ⚪ -53.65% |
| `Merge` | `npu1-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 5.35 µs | 2.57 µs | ⚪ -51.92% |
| `PatchPositions` | `npu1-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 22.21 µs | 10.33 µs | ⚪ -53.47% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Bandwidth` | 10.31 GB/s | 28.19 GB/s | 🟢 +173.55% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency` | 3256.83 µs | 1190.60 µs | 🟢 -63.44% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 296.40 µs | 14.26 µs | ⚪ -95.19% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Throughput` | 10.30 GOP/s | 28.18 GOP/s | 🟢 +173.55% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 337.95 µs | 770.20 µs | ⚪ +127.90% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 37.34 µs | 12.18 µs | ⚪ -67.39% |
| `Resample` | `npu1-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 208.52 µs | 221.56 µs | ⚪ +6.25% |
| `ResampleTaps` | `npu1-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 88.45 µs | 139.29 µs | ⚪ +57.48% |
| `RoPE` | `npu1-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 13.59 µs | 20.98 µs | ⚪ +54.41% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency` | 1552.82 µs | 3069.06 µs | 🔴 +97.64% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Bandwidth` | 28.31 GB/s | 10.37 GB/s | 🔴 -63.38% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency` | 1185.44 µs | 3236.69 µs | 🔴 +173.04% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 14.95 µs | 450.41 µs | ⚪ +2912.19% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Throughput` | 7.08 GOP/s | 2.59 GOP/s | 🔴 -63.38% |
| `Sample` | `npu1-Sample-llama` | `Latency MAD` | 17.69 µs | 21.78 µs | ⚪ +23.10% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 361.70 µs | 754.60 µs | ⚪ +108.63% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 804.82 µs | 1734.32 µs | ⚪ +115.49% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 1021.67 µs | 48.42 µs | ⚪ -95.26% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 535.20 µs | 295.80 µs | ⚪ -44.73% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Bandwidth` | 0.85 GB/s | 0.48 GB/s | 🔴 -43.26% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Latency` | 2457.34 µs | 4330.82 µs | 🔴 +76.24% |
| `flm/gemm` | `npu1-M_1024-K_2560-N_2560-epilogue_none-rounding_conv_even` | `Latency MAD` | 217.12 µs | 270.20 µs | ⚪ +24.45% |
| `flm/gemm` | `npu1-M_2048-K_2048-N_1024-epilogue_none-rounding_conv_even` | `Latency MAD` | 573.52 µs | 109.98 µs | ⚪ -80.82% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 222.71 µs | 933.44 µs | ⚪ +319.12% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 604.19 µs | 1878.36 µs | ⚪ +210.89% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 598.18 µs | 708.57 µs | ⚪ +18.45% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 1192.83 µs | 748.07 µs | ⚪ -37.29% |

