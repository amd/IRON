# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 1394.30 µs | 347.41 µs | ⚪ -75.08% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 412.33 µs | 314.12 µs | ⚪ -23.82% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Bandwidth` | 12.46 GB/s | 5.23 GB/s | 🔴 -58.00% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency` | 1346.08 µs | 3204.97 µs | 🔴 +138.10% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency MAD` | 299.40 µs | 78.33 µs | ⚪ -73.84% |
| `DepthwiseConv1d` | `npu1-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_4` | `Latency MAD` | 18.81 µs | 5.47 µs | ⚪ -70.91% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 6.66 µs | 410.08 µs | ⚪ +6054.53% |
| `Emit` | `npu1-Emit-eight_carried` | `Latency MAD` | 2.19 µs | 6.90 µs | ⚪ +215.14% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 12.41 µs | 55.26 µs | ⚪ +345.21% |
| `GEMM` | `npu1-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Bandwidth` | 3.29 GB/s | 2.70 GB/s | 🔴 -17.93% |
| `GEMM` | `npu1-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency` | 7660.76 µs | 9333.95 µs | 🔴 +21.84% |
| `GEMM` | `npu1-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 298.53 µs | 786.54 µs | ⚪ +163.47% |
| `GEMM` | `npu1-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Throughput` | 2242.58 GOP/s | 1840.58 GOP/s | 🔴 -17.93% |
| `GEMV` | `npu1-GEMV-M_1536-K_12288-num_aie_columns_4-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 47.53 µs | 178.73 µs | ⚪ +276.03% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 287.72 µs | 359.48 µs | ⚪ +24.94% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 398.60 µs | 658.29 µs | ⚪ +65.15% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Bandwidth` | 10.49 GB/s | 27.03 GB/s | 🟢 +157.76% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency` | 3201.44 µs | 1242.05 µs | 🟢 -61.20% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 497.37 µs | 78.61 µs | ⚪ -84.20% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Throughput` | 10.48 GOP/s | 27.02 GOP/s | 🟢 +157.76% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Bandwidth` | 9.94 GB/s | 27.77 GB/s | 🟢 +179.39% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency` | 3377.03 µs | 1208.71 µs | 🟢 -64.21% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 323.09 µs | 41.03 µs | ⚪ -87.30% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Throughput` | 14.90 GOP/s | 41.64 GOP/s | 🟢 +179.39% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 458.61 µs | 385.59 µs | ⚪ -15.92% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Latency MAD` | 8.73 µs | 10.48 µs | ⚪ +20.03% |
| `Log` | `npu1-Log-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 272.70 µs | 218.52 µs | ⚪ -19.87% |
| `MHA` | `npu1-MHA-num_heads_1-seq_len_16384-num_pipelines_4` | `Latency MAD` | 100.76 µs | 50.43 µs | ⚪ -49.94% |
| `MHA` | `npu1-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_4` | `Latency MAD` | 83.62 µs | 333.87 µs | ⚪ +299.27% |
| `Magnitude` | `npu1-Magnitude-rows_4096-width_640-num_aie_columns_4` | `Latency MAD` | 435.39 µs | 94.24 µs | ⚪ -78.36% |
| `Merge` | `npu1-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 10.90 µs | 6.26 µs | ⚪ -42.58% |
| `PatchPositions` | `npu1-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 16.22 µs | 23.10 µs | ⚪ +42.48% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 191.79 µs | 419.87 µs | ⚪ +118.93% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 38.20 µs | 11.24 µs | ⚪ -70.59% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 264.94 µs | 321.86 µs | ⚪ +21.48% |
| `Resample` | `npu1-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 193.05 µs | 280.78 µs | ⚪ +45.44% |
| `ResampleTaps` | `npu1-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 101.34 µs | 29.43 µs | ⚪ -70.96% |
| `RoPE` | `npu1-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 24.76 µs | 29.79 µs | ⚪ +20.29% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Bandwidth` | 28.51 GB/s | 10.92 GB/s | 🔴 -61.69% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency` | 1177.13 µs | 3072.45 µs | 🔴 +161.01% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 32.88 µs | 436.03 µs | ⚪ +1226.05% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Throughput` | 7.13 GOP/s | 2.73 GOP/s | 🔴 -61.69% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 468.30 µs | 607.32 µs | ⚪ +29.69% |
| `Sample` | `npu1-Sample-llama` | `Latency MAD` | 24.33 µs | 11.52 µs | ⚪ -52.65% |
| `SelectiveScan` | `npu1-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 415.72 µs | 345.87 µs | ⚪ -16.80% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 432.72 µs | 253.31 µs | ⚪ -41.46% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 11.67 µs | 42.46 µs | ⚪ +263.99% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 87.14 µs | 26.98 µs | ⚪ -69.04% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 29.38 GB/s | 10.36 GB/s | 🔴 -64.74% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 1142.12 µs | 3239.42 µs | 🔴 +183.63% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 51.51 µs | 194.32 µs | ⚪ +277.28% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 7.34 GOP/s | 2.59 GOP/s | 🔴 -64.74% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Bandwidth` | 1.69 GB/s | 0.54 GB/s | 🔴 -67.97% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Latency` | 1242.53 µs | 3879.52 µs | 🔴 +212.23% |
| `flm/gemm` | `npu1-M_1024-K_2560-N_2560-epilogue_none-rounding_conv_even` | `Latency MAD` | 143.97 µs | 99.90 µs | ⚪ -30.61% |
| `flm/gemm` | `npu1-M_2048-K_2048-N_1024-epilogue_none-rounding_conv_even` | `Bandwidth` | 2.63 GB/s | 4.17 GB/s | 🟢 +58.48% |
| `flm/gemm` | `npu1-M_2048-K_2048-N_1024-epilogue_none-rounding_conv_even` | `Latency` | 6371.41 µs | 4020.32 µs | 🟢 -36.90% |
| `flm/gemm` | `npu1-M_2048-K_2048-N_1024-epilogue_none-rounding_conv_even` | `Latency MAD` | 273.47 µs | 7.08 µs | ⚪ -97.41% |
| `flm/gemm` | `npu1-M_2048-K_2048-N_1024-epilogue_none-rounding_conv_even` | `Throughput` | 1348.20 GOP/s | 2136.63 GOP/s | 🟢 +58.48% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency` | 32807.08 µs | 28992.42 µs | 🟢 -11.63% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 821.95 µs | 375.51 µs | ⚪ -54.31% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 498.14 µs | 317.63 µs | ⚪ -36.24% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 371.19 µs | 466.66 µs | ⚪ +25.72% |

