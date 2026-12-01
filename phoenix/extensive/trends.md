# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 1084.39 µs | 246.34 µs | ⚪ -77.28% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Bandwidth` | 10.24 GB/s | 30.15 GB/s | 🟢 +194.34% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency` | 3275.37 µs | 1112.80 µs | 🟢 -66.03% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 270.23 µs | 19.82 µs | ⚪ -92.66% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Throughput` | 2.56 GOP/s | 7.54 GOP/s | 🟢 +194.34% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency MAD` | 195.14 µs | 122.12 µs | ⚪ -37.42% |
| `DepthwiseConv1d` | `npu1-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_4` | `Latency MAD` | 11.11 µs | 26.32 µs | ⚪ +136.92% |
| `ElementwiseAdd` | `npu1-ElementwiseAdd-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 10.08 µs | 67.57 µs | ⚪ +570.42% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 45.06 µs | 17.62 µs | ⚪ -60.90% |
| `Emit` | `npu1-Emit-eight_carried` | `Latency MAD` | 5.68 µs | 5.26 µs | ⚪ -7.41% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 425.17 µs | 33.04 µs | ⚪ -92.23% |
| `GEMM` | `npu1-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 641.43 µs | 427.13 µs | ⚪ -33.41% |
| `GEMV` | `npu1-GEMV-M_1536-K_12288-num_aie_columns_4-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 186.05 µs | 217.11 µs | ⚪ +16.70% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 334.44 µs | 443.46 µs | ⚪ +32.60% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 356.79 µs | 424.01 µs | ⚪ +18.84% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Bandwidth` | 10.36 GB/s | 26.78 GB/s | 🟢 +158.56% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency` | 3241.30 µs | 1253.59 µs | 🟢 -61.32% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 256.32 µs | 38.08 µs | ⚪ -85.14% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Throughput` | 10.35 GOP/s | 26.77 GOP/s | 🟢 +158.56% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Bandwidth` | 27.95 GB/s | 10.28 GB/s | 🔴 -63.23% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency` | 1200.87 µs | 3265.90 µs | 🔴 +171.96% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 12.13 µs | 248.60 µs | ⚪ +1949.07% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Throughput` | 41.91 GOP/s | 15.41 GOP/s | 🔴 -63.23% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 218.47 µs | 922.69 µs | ⚪ +322.34% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Latency MAD` | 4.06 µs | 980.92 µs | ⚪ +24072.55% |
| `Log` | `npu1-Log-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 350.06 µs | 236.02 µs | ⚪ -32.58% |
| `MHA` | `npu1-MHA-num_heads_1-seq_len_16384-num_pipelines_4` | `Latency MAD` | 61.44 µs | 46.16 µs | ⚪ -24.87% |
| `MHA` | `npu1-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_4` | `Latency MAD` | 77.86 µs | 55.72 µs | ⚪ -28.43% |
| `Magnitude` | `npu1-Magnitude-rows_4096-width_640-num_aie_columns_4` | `Latency MAD` | 83.48 µs | 52.16 µs | ⚪ -37.52% |
| `Merge` | `npu1-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 12.70 µs | 7.13 µs | ⚪ -43.89% |
| `PatchPositions` | `npu1-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 11.39 µs | 18.31 µs | ⚪ +60.74% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 422.88 µs | 339.79 µs | ⚪ -19.65% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 10.88 GB/s | 29.29 GB/s | 🟢 +169.08% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 3082.97 µs | 1145.76 µs | 🟢 -62.84% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 597.53 µs | 40.03 µs | ⚪ -93.30% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 10.88 GOP/s | 29.29 GOP/s | 🟢 +169.08% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 10.36 GB/s | 29.63 GB/s | 🟢 +186.05% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 3239.54 µs | 1132.50 µs | 🟢 -65.04% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 234.92 µs | 35.41 µs | ⚪ -84.93% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 2.59 GOP/s | 7.41 GOP/s | 🟢 +186.05% |
| `Resample` | `npu1-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 232.44 µs | 320.11 µs | ⚪ +37.72% |
| `ResampleTaps` | `npu1-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 103.81 µs | 50.89 µs | ⚪ -50.98% |
| `RoPE` | `npu1-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 10.86 µs | 9.28 µs | ⚪ -14.54% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Bandwidth` | 9.60 GB/s | 28.46 GB/s | 🟢 +196.39% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency` | 3494.97 µs | 1179.20 µs | 🟢 -66.26% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 660.15 µs | 20.78 µs | ⚪ -96.85% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Throughput` | 2.40 GOP/s | 7.11 GOP/s | 🟢 +196.39% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 483.19 µs | 253.14 µs | ⚪ -47.61% |
| `Sample` | `npu1-Sample-llama` | `Latency MAD` | 18.81 µs | 26.85 µs | ⚪ +42.72% |
| `SelectiveScan` | `npu1-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 236.90 µs | 335.04 µs | ⚪ +41.43% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 732.53 µs | 485.88 µs | ⚪ -33.67% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 29.41 GB/s | 10.20 GB/s | 🔴 -65.30% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 1140.95 µs | 3288.06 µs | 🔴 +188.19% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 7.19 µs | 288.34 µs | ⚪ +3910.89% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 7.35 GOP/s | 2.55 GOP/s | 🔴 -65.30% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Bandwidth` | 2.84 GB/s | 6.50 GB/s | 🟢 +128.99% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency` | 2957.45 µs | 1291.55 µs | 🟢 -56.33% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 444.97 µs | 11.05 µs | ⚪ -97.52% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Throughput` | 0.71 GOP/s | 1.62 GOP/s | 🟢 +128.99% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 972.45 µs | 732.97 µs | ⚪ -24.63% |
| `flm/gemm` | `npu1-M_1024-K_2560-N_2560-epilogue_none-rounding_conv_even` | `Latency MAD` | 207.78 µs | 259.20 µs | ⚪ +24.75% |
| `flm/gemm` | `npu1-M_2048-K_2048-N_1024-epilogue_none-rounding_conv_even` | `Latency MAD` | 45.65 µs | 126.57 µs | ⚪ +177.26% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 582.20 µs | 356.07 µs | ⚪ -38.84% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 415.92 µs | 523.95 µs | ⚪ +25.97% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 924.27 µs | 2671.97 µs | ⚪ +189.09% |

