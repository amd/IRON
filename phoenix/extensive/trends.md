# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 337.71 µs | 355.31 µs | ⚪ +5.21% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 399.29 µs | 708.24 µs | ⚪ +77.38% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Bandwidth` | 15.96 GB/s | 5.48 GB/s | 🔴 -65.64% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency` | 1051.41 µs | 3060.14 µs | 🔴 +191.05% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency MAD` | 16.92 µs | 371.21 µs | ⚪ +2094.23% |
| `MHA` | `npu1-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_4` | `Latency MAD` | 53.72 µs | 94.91 µs | ⚪ +76.69% |
| `Magnitude` | `npu1-Magnitude-rows_4096-width_640-num_aie_columns_4` | `Latency MAD` | 214.02 µs | 154.00 µs | ⚪ -28.05% |
| `Merge` | `npu1-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 5.61 µs | 10.85 µs | ⚪ +93.57% |
| `PatchPositions` | `npu1-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 29.86 µs | 9.09 µs | ⚪ -69.55% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 1206.65 µs | 399.49 µs | ⚪ -66.89% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 11.48 GB/s | 29.37 GB/s | 🟢 +155.80% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 2922.01 µs | 1142.32 µs | 🟢 -60.91% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 511.51 µs | 42.96 µs | ⚪ -91.60% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 2.87 GOP/s | 7.34 GOP/s | 🟢 +155.80% |
| `Resample` | `npu1-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 271.56 µs | 310.64 µs | ⚪ +14.39% |
| `ResampleTaps` | `npu1-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 57.96 µs | 101.94 µs | ⚪ +75.89% |
| `RoPE` | `npu1-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 7.17 µs | 8.10 µs | ⚪ +12.92% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 346.62 µs | 642.01 µs | ⚪ +85.22% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Bandwidth` | 28.55 GB/s | 11.10 GB/s | 🔴 -61.12% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency` | 1175.48 µs | 3023.41 µs | 🔴 +157.21% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 12.90 µs | 494.33 µs | ⚪ +3732.49% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Throughput` | 7.14 GOP/s | 2.77 GOP/s | 🔴 -61.12% |
| `Sample` | `npu1-Sample-llama` | `Latency MAD` | 16.66 µs | 29.22 µs | ⚪ +75.43% |
| `SelectiveScan` | `npu1-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 318.43 µs | 250.52 µs | ⚪ -21.33% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 29.99 µs | 28.18 µs | ⚪ -6.03% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 130.21 µs | 182.38 µs | ⚪ +40.06% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 13.97 GB/s | 29.69 GB/s | 🟢 +112.52% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 1163.10 µs | 13.63 µs | ⚪ -98.83% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 3.49 GOP/s | 7.42 GOP/s | 🟢 +112.52% |
| `flm/gemm` | `npu1-M_1024-K_2560-N_2560-epilogue_none-rounding_conv_even` | `Latency MAD` | 95.61 µs | 89.00 µs | ⚪ -6.92% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency` | 29538.76 µs | 33008.61 µs | 🔴 +11.75% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 666.16 µs | 955.58 µs | ⚪ +43.45% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 212.21 µs | 643.61 µs | ⚪ +203.28% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 936.17 µs | 388.66 µs | ⚪ -58.48% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 423.58 µs | 577.05 µs | ⚪ +36.23% |

