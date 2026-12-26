# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Bandwidth` | 32.18 GB/s | 15.75 GB/s | 🔴 -51.06% |
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Latency` | 1563.88 µs | 3195.43 µs | 🔴 +104.33% |
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 42.42 µs | 337.71 µs | ⚪ +696.11% |
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Throughput` | 10.73 GOP/s | 5.25 GOP/s | 🔴 -51.06% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 338.94 µs | 399.29 µs | ⚪ +17.80% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Bandwidth` | 5.22 GB/s | 15.96 GB/s | 🟢 +205.85% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency` | 3215.71 µs | 1051.41 µs | 🟢 -67.30% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency MAD` | 363.88 µs | 16.92 µs | ⚪ -95.35% |
| `MHA` | `npu1-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_4` | `Latency MAD` | 123.06 µs | 53.72 µs | ⚪ -56.35% |
| `Magnitude` | `npu1-Magnitude-rows_4096-width_640-num_aie_columns_4` | `Latency MAD` | 59.34 µs | 214.02 µs | ⚪ +260.65% |
| `Merge` | `npu1-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 15.56 µs | 5.61 µs | ⚪ -63.98% |
| `PatchPositions` | `npu1-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 1.96 µs | 29.86 µs | ⚪ +1424.43% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 302.25 µs | 1206.65 µs | ⚪ +299.22% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 10.65 GB/s | 29.63 GB/s | 🟢 +178.25% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 3150.73 µs | 1132.33 µs | 🟢 -64.06% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 308.99 µs | 11.77 µs | ⚪ -96.19% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 10.65 GOP/s | 29.63 GOP/s | 🟢 +178.25% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 29.63 GB/s | 11.48 GB/s | 🔴 -61.25% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 1132.27 µs | 2922.01 µs | 🔴 +158.07% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 18.02 µs | 511.51 µs | ⚪ +2737.84% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 7.41 GOP/s | 2.87 GOP/s | 🔴 -61.25% |
| `ResampleTaps` | `npu1-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 68.20 µs | 57.96 µs | ⚪ -15.02% |
| `RoPE` | `npu1-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 8.39 µs | 7.17 µs | ⚪ -14.56% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Bandwidth` | 28.69 GB/s | 10.50 GB/s | 🔴 -63.41% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency` | 1169.68 µs | 3197.07 µs | 🔴 +173.33% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 12.90 µs | 346.62 µs | ⚪ +2587.10% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Throughput` | 7.17 GOP/s | 2.62 GOP/s | 🔴 -63.41% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Bandwidth` | 12.35 GB/s | 28.55 GB/s | 🟢 +131.11% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 860.07 µs | 12.90 µs | ⚪ -98.50% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Throughput` | 3.09 GOP/s | 7.14 GOP/s | 🟢 +131.11% |
| `Sample` | `npu1-Sample-llama` | `Latency MAD` | 31.35 µs | 16.66 µs | ⚪ -46.88% |
| `SelectiveScan` | `npu1-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 41.31 µs | 318.43 µs | ⚪ +670.88% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 230.99 µs | 1017.37 µs | ⚪ +340.44% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 12.50 GB/s | 29.50 GB/s | 🟢 +136.06% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 776.64 µs | 29.99 µs | ⚪ -96.14% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 3.12 GOP/s | 7.37 GOP/s | 🟢 +136.06% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Bandwidth` | 6.55 GB/s | 2.68 GB/s | 🔴 -59.14% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency` | 1280.55 µs | 3133.80 µs | 🔴 +144.72% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 29.73 µs | 130.21 µs | ⚪ +338.04% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Throughput` | 1.64 GOP/s | 0.67 GOP/s | 🔴 -59.14% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 288.39 µs | 1163.10 µs | ⚪ +303.30% |
| `flm/gemm` | `npu1-M_1024-K_2560-N_2560-epilogue_none-rounding_conv_even` | `Latency MAD` | 151.97 µs | 95.61 µs | ⚪ -37.08% |
| `flm/gemm` | `npu1-M_2048-K_2048-N_1024-epilogue_none-rounding_conv_even` | `Latency MAD` | 785.45 µs | 965.50 µs | ⚪ +22.92% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 468.63 µs | 666.16 µs | ⚪ +42.15% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 265.24 µs | 212.21 µs | ⚪ -19.99% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 506.43 µs | 936.17 µs | ⚪ +84.86% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 512.92 µs | 423.58 µs | ⚪ -17.42% |

