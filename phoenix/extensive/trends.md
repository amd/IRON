# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 702.00 µs | 820.22 µs | ⚪ +16.84% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 213.05 µs | 931.78 µs | ⚪ +337.36% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Bandwidth` | 5.18 GB/s | 15.84 GB/s | 🟢 +205.93% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency` | 3239.79 µs | 1058.99 µs | 🟢 -67.31% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency MAD` | 278.56 µs | 6.06 µs | ⚪ -97.83% |
| `DepthwiseConv1d` | `npu1-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_4` | `Latency MAD` | 20.42 µs | 8.28 µs | ⚪ -59.43% |
| `ElementwiseAdd` | `npu1-ElementwiseAdd-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 1306.53 µs | 23.61 µs | ⚪ -98.19% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Bandwidth` | 32.44 GB/s | 16.45 GB/s | 🔴 -49.30% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency` | 1551.30 µs | 3060.03 µs | 🔴 +97.25% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 15.82 µs | 258.74 µs | ⚪ +1535.02% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Throughput` | 5.41 GOP/s | 2.74 GOP/s | 🔴 -49.30% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 271.29 µs | 325.41 µs | ⚪ +19.95% |
| `GEMM` | `npu1-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 628.79 µs | 365.45 µs | ⚪ -41.88% |
| `GEMV` | `npu1-GEMV-M_1536-K_12288-num_aie_columns_4-tile_size_input_1-tile_size_output_64` | `Bandwidth` | 13.26 GB/s | 11.38 GB/s | 🔴 -14.13% |
| `GEMV` | `npu1-GEMV-M_1536-K_12288-num_aie_columns_4-tile_size_input_1-tile_size_output_64` | `Latency` | 2849.66 µs | 3318.57 µs | 🔴 +16.46% |
| `GEMV` | `npu1-GEMV-M_1536-K_12288-num_aie_columns_4-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 5.89 µs | 229.02 µs | ⚪ +3791.19% |
| `GEMV` | `npu1-GEMV-M_1536-K_12288-num_aie_columns_4-tile_size_input_1-tile_size_output_64` | `Throughput` | 13.25 GOP/s | 11.37 GOP/s | 🔴 -14.13% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 438.98 µs | 645.18 µs | ⚪ +46.98% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 340.32 µs | 225.60 µs | ⚪ -33.71% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Bandwidth` | 24.38 GB/s | 12.46 GB/s | 🔴 -48.91% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 182.07 µs | 1146.08 µs | ⚪ +529.46% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Throughput` | 24.37 GOP/s | 12.45 GOP/s | 🔴 -48.91% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Bandwidth` | 10.08 GB/s | 27.97 GB/s | 🟢 +177.45% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency` | 3328.87 µs | 1199.79 µs | 🟢 -63.96% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 654.23 µs | 17.27 µs | ⚪ -97.36% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Throughput` | 15.12 GOP/s | 41.95 GOP/s | 🟢 +177.45% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 851.36 µs | 368.29 µs | ⚪ -56.74% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Latency MAD` | 325.29 µs | 786.68 µs | ⚪ +141.84% |
| `Log` | `npu1-Log-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 326.60 µs | 257.92 µs | ⚪ -21.03% |
| `MHA` | `npu1-MHA-num_heads_1-seq_len_16384-num_pipelines_4` | `Latency MAD` | 62.48 µs | 235.49 µs | ⚪ +276.93% |
| `MHA` | `npu1-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_4` | `Latency MAD` | 98.53 µs | 71.29 µs | ⚪ -27.65% |
| `Magnitude` | `npu1-Magnitude-rows_4096-width_640-num_aie_columns_4` | `Latency MAD` | 205.63 µs | 297.25 µs | ⚪ +44.56% |
| `Merge` | `npu1-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 5.22 µs | 8.87 µs | ⚪ +69.96% |
| `PatchPositions` | `npu1-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 38.43 µs | 8.56 µs | ⚪ -77.72% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Bandwidth` | 11.66 GB/s | 28.18 GB/s | 🟢 +141.59% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency` | 2877.80 µs | 1191.20 µs | 🟢 -58.61% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 758.86 µs | 16.00 µs | ⚪ -97.89% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Throughput` | 11.66 GOP/s | 28.17 GOP/s | 🟢 +141.59% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 13.70 µs | 198.69 µs | ⚪ +1350.18% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 70.59 µs | 33.76 µs | ⚪ -52.18% |
| `ResampleTaps` | `npu1-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 131.19 µs | 179.73 µs | ⚪ +37.00% |
| `RoPE` | `npu1-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 176.20 µs | 113.09 µs | ⚪ -35.82% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 195.92 µs | 16.05 µs | ⚪ -91.81% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Bandwidth` | 23.47 GB/s | 10.39 GB/s | 🔴 -55.73% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency` | 1429.80 µs | 3229.57 µs | 🔴 +125.88% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 339.66 µs | 304.29 µs | ⚪ -10.41% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Throughput` | 5.87 GOP/s | 2.60 GOP/s | 🔴 -55.73% |
| `Sample` | `npu1-Sample-llama` | `Latency MAD` | 9.99 µs | 11.08 µs | ⚪ +10.93% |
| `SelectiveScan` | `npu1-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Bandwidth` | 0.10 GB/s | 0.09 GB/s | 🔴 -11.83% |
| `SelectiveScan` | `npu1-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency` | 8388.55 µs | 9513.99 µs | 🔴 +13.42% |
| `SelectiveScan` | `npu1-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 15.31 µs | 404.13 µs | ⚪ +2538.97% |
| `SelectiveScan` | `npu1-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Throughput` | 2.50 GOP/s | 2.20 GOP/s | 🔴 -11.83% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Bandwidth` | 18.22 GB/s | 10.50 GB/s | 🔴 -42.39% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency` | 1841.46 µs | 3196.64 µs | 🔴 +73.59% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 30.07 µs | 344.47 µs | ⚪ +1045.69% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Throughput` | 4.56 GOP/s | 2.62 GOP/s | 🔴 -42.39% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 10.46 GB/s | 29.61 GB/s | 🟢 +183.06% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 3207.61 µs | 1133.18 µs | 🟢 -64.67% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 216.03 µs | 43.55 µs | ⚪ -79.84% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 2.62 GOP/s | 7.40 GOP/s | 🟢 +183.06% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 128.81 µs | 55.82 µs | ⚪ -56.67% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 10.85 GB/s | 30.15 GB/s | 🟢 +178.03% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 3093.99 µs | 1112.83 µs | 🟢 -64.03% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 371.36 µs | 22.44 µs | ⚪ -93.96% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 2.71 GOP/s | 7.54 GOP/s | 🟢 +178.03% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Bandwidth` | 1.52 GB/s | 0.51 GB/s | 🔴 -66.78% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Latency` | 1377.92 µs | 4148.02 µs | 🔴 +201.04% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 1711.26 µs | 663.35 µs | ⚪ -61.24% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 327.31 µs | 430.96 µs | ⚪ +31.67% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 538.62 µs | 661.75 µs | ⚪ +22.86% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 569.63 µs | 1012.77 µs | ⚪ +77.79% |

