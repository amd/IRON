# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Bandwidth` | 14.89 GB/s | 31.12 GB/s | 🟢 +108.92% |
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Latency` | 3379.49 µs | 1617.59 µs | 🟢 -52.13% |
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 403.01 µs | 164.98 µs | ⚪ -59.06% |
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Throughput` | 4.96 GOP/s | 10.37 GOP/s | 🟢 +108.92% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 587.77 µs | 23.96 µs | ⚪ -95.92% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency MAD` | 620.57 µs | 1019.68 µs | ⚪ +64.31% |
| `DepthwiseConv1d` | `npu1-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_4` | `Latency MAD` | 21.41 µs | 17.09 µs | ⚪ -20.19% |
| `ElementwiseAdd` | `npu1-ElementwiseAdd-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 488.13 µs | 443.97 µs | ⚪ -9.05% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 359.84 µs | 647.29 µs | ⚪ +79.89% |
| `Emit` | `npu1-Emit-eight_carried` | `Latency MAD` | 8.27 µs | 6.63 µs | ⚪ -19.87% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 18.18 GB/s | 10.86 GB/s | 🔴 -40.27% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 1845.96 µs | 3090.71 µs | 🔴 +67.43% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 69.21 µs | 383.88 µs | ⚪ +454.66% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 4.54 GOP/s | 2.71 GOP/s | 🔴 -40.27% |
| `GEMM` | `npu1-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 414.03 µs | 364.72 µs | ⚪ -11.91% |
| `GEMV` | `npu1-GEMV-M_1536-K_12288-num_aie_columns_4-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 7.58 µs | 125.31 µs | ⚪ +1553.39% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Bandwidth` | 10.49 GB/s | 14.72 GB/s | 🟢 +40.37% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Latency` | 3200.84 µs | 2280.32 µs | 🟢 -28.76% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 377.37 µs | 207.93 µs | ⚪ -44.90% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Throughput` | 10.48 GOP/s | 14.71 GOP/s | 🟢 +40.37% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 485.00 µs | 325.24 µs | ⚪ -32.94% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 200.40 µs | 234.72 µs | ⚪ +17.13% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 12.66 µs | 51.21 µs | ⚪ +304.36% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 1281.52 µs | 500.49 µs | ⚪ -60.95% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Latency MAD` | 314.53 µs | 975.07 µs | ⚪ +210.01% |
| `MHA` | `npu1-MHA-num_heads_1-seq_len_16384-num_pipelines_4` | `Latency MAD` | 100.00 µs | 92.66 µs | ⚪ -7.33% |
| `Magnitude` | `npu1-Magnitude-rows_4096-width_640-num_aie_columns_4` | `Latency MAD` | 183.10 µs | 104.97 µs | ⚪ -42.67% |
| `Merge` | `npu1-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 12.93 µs | 8.66 µs | ⚪ -33.02% |
| `PatchPositions` | `npu1-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 11.63 µs | 10.59 µs | ⚪ -8.88% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 56.32 µs | 12.82 µs | ⚪ -77.24% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 11.09 µs | 34.22 µs | ⚪ +208.67% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 29.59 GB/s | 10.57 GB/s | 🔴 -64.28% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 1133.88 µs | 3174.70 µs | 🔴 +179.99% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 11.88 µs | 305.95 µs | ⚪ +2475.99% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 7.40 GOP/s | 2.64 GOP/s | 🔴 -64.28% |
| `Resample` | `npu1-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Bandwidth` | 0.62 GB/s | 0.83 GB/s | 🟢 +35.04% |
| `Resample` | `npu1-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency` | 67387.92 µs | 49902.34 µs | 🟢 -25.95% |
| `Resample` | `npu1-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 491.97 µs | 245.70 µs | ⚪ -50.06% |
| `ResampleTaps` | `npu1-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 62.20 µs | 89.37 µs | ⚪ +43.69% |
| `RoPE` | `npu1-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 35.69 µs | 31.59 µs | ⚪ -11.48% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 658.94 µs | 345.31 µs | ⚪ -47.60% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Bandwidth` | 25.57 GB/s | 10.00 GB/s | 🔴 -60.91% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency` | 1312.48 µs | 3357.52 µs | 🔴 +155.82% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 234.42 µs | 274.97 µs | ⚪ +17.30% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Throughput` | 6.39 GOP/s | 2.50 GOP/s | 🔴 -60.91% |
| `Sample` | `npu1-Sample-llama` | `Latency MAD` | 8.93 µs | 29.27 µs | ⚪ +227.72% |
| `SelectiveScan` | `npu1-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 407.57 µs | 250.98 µs | ⚪ -38.42% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Bandwidth` | 12.41 GB/s | 18.14 GB/s | 🟢 +46.19% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 608.56 µs | 23.47 µs | ⚪ -96.14% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Throughput` | 3.10 GOP/s | 4.53 GOP/s | 🟢 +46.19% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 9.72 GB/s | 29.73 GB/s | 🟢 +205.95% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 3452.81 µs | 1128.54 µs | 🟢 -67.32% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 433.10 µs | 89.96 µs | ⚪ -79.23% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 2.43 GOP/s | 7.43 GOP/s | 🟢 +205.95% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 693.12 µs | 840.17 µs | ⚪ +21.22% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 7.23 µs | 85.37 µs | ⚪ +1081.19% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Bandwidth` | 1.62 GB/s | 0.50 GB/s | 🔴 -69.07% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Latency` | 1295.70 µs | 4188.49 µs | 🔴 +223.26% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency` | 30533.38 µs | 28693.36 µs | 🟢 -6.03% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 412.43 µs | 110.44 µs | ⚪ -73.22% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency` | 26572.17 µs | 24811.20 µs | 🟢 -6.63% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 499.81 µs | 322.55 µs | ⚪ -35.46% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency` | 45838.67 µs | 43100.88 µs | 🟢 -5.97% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 598.32 µs | 535.25 µs | ⚪ -10.54% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 853.95 µs | 597.42 µs | ⚪ -30.04% |

