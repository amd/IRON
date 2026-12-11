# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 381.74 µs | 1394.30 µs | ⚪ +265.24% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Bandwidth` | 29.92 GB/s | 10.67 GB/s | 🔴 -64.35% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency` | 1121.32 µs | 3145.55 µs | 🔴 +180.52% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 10.07 µs | 412.33 µs | ⚪ +3994.85% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Throughput` | 7.48 GOP/s | 2.67 GOP/s | 🔴 -64.35% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency MAD` | 4.59 µs | 299.40 µs | ⚪ +6417.27% |
| `DepthwiseConv1d` | `npu1-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_4` | `Latency MAD` | 27.57 µs | 18.81 µs | ⚪ -31.78% |
| `ElementwiseAdd` | `npu1-ElementwiseAdd-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 480.08 µs | 593.22 µs | ⚪ +23.57% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Bandwidth` | 14.64 GB/s | 32.38 GB/s | 🟢 +121.26% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency` | 3438.89 µs | 1554.23 µs | 🟢 -54.80% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 422.09 µs | 6.66 µs | ⚪ -98.42% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Throughput` | 2.44 GOP/s | 5.40 GOP/s | 🟢 +121.26% |
| `Emit` | `npu1-Emit-eight_carried` | `Latency MAD` | 4.69 µs | 2.19 µs | ⚪ -53.32% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 85.74 µs | 12.41 µs | ⚪ -85.52% |
| `GEMM` | `npu1-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 522.03 µs | 298.53 µs | ⚪ -42.81% |
| `GEMV` | `npu1-GEMV-M_1536-K_12288-num_aie_columns_4-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 231.67 µs | 47.53 µs | ⚪ -79.48% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 355.01 µs | 287.72 µs | ⚪ -18.95% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 350.36 µs | 398.60 µs | ⚪ +13.77% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 1068.89 µs | 497.37 µs | ⚪ -53.47% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 350.75 µs | 323.09 µs | ⚪ -7.88% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 29.56 GB/s | 10.52 GB/s | 🔴 -64.42% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 1135.11 µs | 3190.28 µs | 🔴 +181.05% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 47.10 µs | 458.61 µs | ⚪ +873.63% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 44.34 GOP/s | 15.78 GOP/s | 🔴 -64.42% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Latency MAD` | 12.17 µs | 8.73 µs | ⚪ -28.25% |
| `Log` | `npu1-Log-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 341.90 µs | 272.70 µs | ⚪ -20.24% |
| `MHA` | `npu1-MHA-num_heads_1-seq_len_16384-num_pipelines_4` | `Latency MAD` | 109.89 µs | 100.76 µs | ⚪ -8.31% |
| `MHA` | `npu1-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_4` | `Latency MAD` | 95.37 µs | 83.62 µs | ⚪ -12.32% |
| `PatchPositions` | `npu1-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 11.65 µs | 16.22 µs | ⚪ +39.17% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 678.42 µs | 191.79 µs | ⚪ -71.73% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 10.28 GB/s | 30.19 GB/s | 🟢 +193.81% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 3265.29 µs | 1111.37 µs | 🟢 -65.96% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 362.32 µs | 38.20 µs | ⚪ -89.46% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 10.28 GOP/s | 30.19 GOP/s | 🟢 +193.81% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 292.83 µs | 264.94 µs | ⚪ -9.52% |
| `Resample` | `npu1-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 219.99 µs | 193.05 µs | ⚪ -12.25% |
| `ResampleTaps` | `npu1-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 75.32 µs | 101.34 µs | ⚪ +34.55% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Bandwidth` | 10.21 GB/s | 28.51 GB/s | 🟢 +179.23% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency` | 3286.85 µs | 1177.13 µs | 🟢 -64.19% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 326.82 µs | 32.88 µs | ⚪ -89.94% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Throughput` | 2.55 GOP/s | 7.13 GOP/s | 🟢 +179.23% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 189.59 µs | 468.30 µs | ⚪ +147.01% |
| `Sample` | `npu1-Sample-llama` | `Latency MAD` | 12.46 µs | 24.33 µs | ⚪ +95.33% |
| `SelectiveScan` | `npu1-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 160.85 µs | 415.72 µs | ⚪ +158.45% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 366.48 µs | 432.72 µs | ⚪ +18.07% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 217.47 µs | 11.67 µs | ⚪ -94.64% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 21.51 µs | 87.14 µs | ⚪ +305.12% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 10.81 GB/s | 29.38 GB/s | 🟢 +171.66% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 3102.68 µs | 1142.12 µs | 🟢 -63.19% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 499.83 µs | 51.51 µs | ⚪ -89.70% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 2.70 GOP/s | 7.34 GOP/s | 🟢 +171.66% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Bandwidth` | 0.51 GB/s | 1.69 GB/s | 🟢 +231.00% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Latency` | 4112.79 µs | 1242.53 µs | 🟢 -69.79% |
| `flm/gemm` | `npu1-M_1024-K_2560-N_2560-epilogue_none-rounding_conv_even` | `Latency MAD` | 53.46 µs | 143.97 µs | ⚪ +169.33% |
| `flm/gemm` | `npu1-M_2048-K_2048-N_1024-epilogue_none-rounding_conv_even` | `Bandwidth` | 3.91 GB/s | 2.63 GB/s | 🔴 -32.65% |
| `flm/gemm` | `npu1-M_2048-K_2048-N_1024-epilogue_none-rounding_conv_even` | `Latency` | 4291.11 µs | 6371.41 µs | 🔴 +48.48% |
| `flm/gemm` | `npu1-M_2048-K_2048-N_1024-epilogue_none-rounding_conv_even` | `Latency MAD` | 436.99 µs | 273.47 µs | ⚪ -37.42% |
| `flm/gemm` | `npu1-M_2048-K_2048-N_1024-epilogue_none-rounding_conv_even` | `Throughput` | 2001.80 GOP/s | 1348.20 GOP/s | 🔴 -32.65% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency` | 30212.48 µs | 32807.08 µs | 🔴 +8.59% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 321.22 µs | 821.95 µs | ⚪ +155.88% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 1050.89 µs | 498.14 µs | ⚪ -52.60% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 677.55 µs | 371.19 µs | ⚪ -45.22% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 3153.80 µs | 482.52 µs | ⚪ -84.70% |

