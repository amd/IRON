# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 246.34 µs | 23.75 µs | ⚪ -90.36% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Bandwidth` | 30.15 GB/s | 10.35 GB/s | 🔴 -65.67% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency` | 1112.80 µs | 3241.28 µs | 🔴 +191.27% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 19.82 µs | 225.76 µs | ⚪ +1038.96% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Throughput` | 7.54 GOP/s | 2.59 GOP/s | 🔴 -65.67% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Bandwidth` | 5.14 GB/s | 15.89 GB/s | 🟢 +209.29% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency` | 3266.20 µs | 1056.02 µs | 🟢 -67.67% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency MAD` | 122.12 µs | 14.05 µs | ⚪ -88.49% |
| `DepthwiseConv1d` | `npu1-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_4` | `Latency MAD` | 26.32 µs | 15.36 µs | ⚪ -41.64% |
| `ElementwiseAdd` | `npu1-ElementwiseAdd-size_8388608-num_aie_columns_4-tile_size_4096` | `Bandwidth` | 32.40 GB/s | 18.91 GB/s | 🔴 -41.63% |
| `ElementwiseAdd` | `npu1-ElementwiseAdd-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 67.57 µs | 796.43 µs | ⚪ +1078.65% |
| `ElementwiseAdd` | `npu1-ElementwiseAdd-size_8388608-num_aie_columns_4-tile_size_4096` | `Throughput` | 5.40 GOP/s | 3.15 GOP/s | 🔴 -41.63% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 17.62 µs | 52.59 µs | ⚪ +198.52% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 18.34 GB/s | 10.69 GB/s | 🔴 -41.71% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 1829.94 µs | 3139.39 µs | 🔴 +71.56% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 33.04 µs | 316.73 µs | ⚪ +858.72% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 4.58 GOP/s | 2.67 GOP/s | 🔴 -41.71% |
| `GEMM` | `npu1-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 427.13 µs | 355.98 µs | ⚪ -16.66% |
| `GEMV` | `npu1-GEMV-M_1536-K_12288-num_aie_columns_4-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 217.11 µs | 127.71 µs | ⚪ -41.18% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 424.01 µs | 568.50 µs | ⚪ +34.08% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Bandwidth` | 26.78 GB/s | 9.42 GB/s | 🔴 -64.81% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency` | 1253.59 µs | 3562.43 µs | 🔴 +184.18% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 38.08 µs | 543.13 µs | ⚪ +1326.20% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Throughput` | 26.77 GOP/s | 9.42 GOP/s | 🔴 -64.81% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Bandwidth` | 10.28 GB/s | 27.93 GB/s | 🟢 +171.81% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency` | 3265.90 µs | 1201.56 µs | 🟢 -63.21% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 248.60 µs | 15.83 µs | ⚪ -93.63% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Throughput` | 15.41 GOP/s | 41.89 GOP/s | 🟢 +171.81% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 922.69 µs | 280.42 µs | ⚪ -69.61% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Latency MAD` | 980.92 µs | 9.10 µs | ⚪ -99.07% |
| `Log` | `npu1-Log-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 236.02 µs | 251.75 µs | ⚪ +6.66% |
| `MHA` | `npu1-MHA-num_heads_1-seq_len_16384-num_pipelines_4` | `Latency MAD` | 46.16 µs | 66.96 µs | ⚪ +45.06% |
| `MHA` | `npu1-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_4` | `Latency MAD` | 55.72 µs | 84.82 µs | ⚪ +52.23% |
| `Magnitude` | `npu1-Magnitude-rows_4096-width_640-num_aie_columns_4` | `Latency MAD` | 52.16 µs | 366.91 µs | ⚪ +603.38% |
| `PatchPositions` | `npu1-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 18.31 µs | 12.60 µs | ⚪ -31.16% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Bandwidth` | 10.64 GB/s | 28.21 GB/s | 🟢 +165.21% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency` | 3154.97 µs | 1189.60 µs | 🟢 -62.29% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 339.79 µs | 6.79 µs | ⚪ -98.00% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Throughput` | 10.64 GOP/s | 28.21 GOP/s | 🟢 +165.21% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 40.03 µs | 12.49 µs | ⚪ -68.80% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 35.41 µs | 16.02 µs | ⚪ -54.76% |
| `ResampleTaps` | `npu1-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 50.89 µs | 95.56 µs | ⚪ +87.78% |
| `RoPE` | `npu1-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 9.28 µs | 14.01 µs | ⚪ +51.02% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Bandwidth` | 28.46 GB/s | 10.88 GB/s | 🔴 -61.79% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency` | 1179.20 µs | 3085.97 µs | 🔴 +161.70% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 20.78 µs | 464.05 µs | ⚪ +2133.20% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Throughput` | 7.11 GOP/s | 2.72 GOP/s | 🔴 -61.79% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Bandwidth` | 10.13 GB/s | 28.12 GB/s | 🟢 +177.70% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency` | 3314.10 µs | 1193.41 µs | 🟢 -63.99% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 253.14 µs | 32.82 µs | ⚪ -87.04% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Throughput` | 2.53 GOP/s | 7.03 GOP/s | 🟢 +177.70% |
| `Sample` | `npu1-Sample-llama` | `Latency MAD` | 26.85 µs | 11.71 µs | ⚪ -56.39% |
| `SelectiveScan` | `npu1-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 335.04 µs | 158.95 µs | ⚪ -52.56% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 10.20 GB/s | 29.80 GB/s | 🟢 +191.99% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 3288.06 µs | 1126.09 µs | 🟢 -65.75% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 288.34 µs | 10.63 µs | ⚪ -96.31% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 2.55 GOP/s | 7.45 GOP/s | 🟢 +191.99% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Bandwidth` | 6.50 GB/s | 2.62 GB/s | 🔴 -59.63% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency` | 1291.55 µs | 3198.98 µs | 🔴 +147.69% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 11.05 µs | 119.96 µs | ⚪ +986.00% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Throughput` | 1.62 GOP/s | 0.66 GOP/s | 🔴 -59.63% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 11.48 GB/s | 29.54 GB/s | 🟢 +157.39% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 2923.38 µs | 1135.76 µs | 🟢 -61.15% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 732.97 µs | 6.64 µs | ⚪ -99.09% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 2.87 GOP/s | 7.39 GOP/s | 🟢 +157.39% |
| `flm/gemm` | `npu1-M_1024-K_2560-N_2560-epilogue_none-rounding_conv_even` | `Latency MAD` | 259.20 µs | 57.21 µs | ⚪ -77.93% |
| `flm/gemm` | `npu1-M_2048-K_2048-N_1024-epilogue_none-rounding_conv_even` | `Latency MAD` | 126.57 µs | 1025.92 µs | ⚪ +710.54% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 424.57 µs | 719.21 µs | ⚪ +69.40% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 356.07 µs | 531.24 µs | ⚪ +49.19% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 523.95 µs | 1134.35 µs | ⚪ +116.50% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 2671.97 µs | 403.37 µs | ⚪ -84.90% |

