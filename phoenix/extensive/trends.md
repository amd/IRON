# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 362.35 µs | 222.35 µs | ⚪ -38.64% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 1084.60 µs | 321.78 µs | ⚪ -70.33% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency MAD` | 258.87 µs | 183.08 µs | ⚪ -29.28% |
| `DepthwiseConv1d` | `npu1-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_4` | `Latency MAD` | 13.60 µs | 11.00 µs | ⚪ -19.16% |
| `ElementwiseAdd` | `npu1-ElementwiseAdd-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 901.09 µs | 491.72 µs | ⚪ -45.43% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 295.65 µs | 1229.05 µs | ⚪ +315.71% |
| `Emit` | `npu1-Emit-eight_carried` | `Latency MAD` | 3.11 µs | 3.74 µs | ⚪ +20.28% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 559.15 µs | 370.30 µs | ⚪ -33.77% |
| `GEMM` | `npu1-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 849.90 µs | 266.25 µs | ⚪ -68.67% |
| `GEMV` | `npu1-GEMV-M_1536-K_12288-num_aie_columns_4-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 310.12 µs | 2.59 µs | ⚪ -99.16% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 406.07 µs | 433.88 µs | ⚪ +6.85% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Bandwidth` | 14.31 GB/s | 10.20 GB/s | 🔴 -28.77% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Latency` | 2345.45 µs | 3292.73 µs | 🔴 +40.39% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 259.84 µs | 324.54 µs | ⚪ +24.90% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Throughput` | 14.31 GOP/s | 10.19 GOP/s | 🔴 -28.77% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 62.03 µs | 5.85 µs | ⚪ -90.57% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 552.89 µs | 333.87 µs | ⚪ -39.61% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 9.56 GB/s | 29.28 GB/s | 🟢 +206.20% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 3509.29 µs | 1146.08 µs | 🟢 -67.34% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 333.40 µs | 28.71 µs | ⚪ -91.39% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 14.34 GOP/s | 43.92 GOP/s | 🟢 +206.20% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Bandwidth` | 6.84 GB/s | 17.83 GB/s | 🟢 +160.89% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Latency` | 3068.05 µs | 1175.99 µs | 🟢 -61.67% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Latency MAD` | 66.85 µs | 181.07 µs | ⚪ +170.87% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Throughput` | 0.43 GOP/s | 1.11 GOP/s | 🟢 +160.89% |
| `MHA` | `npu1-MHA-num_heads_1-seq_len_16384-num_pipelines_4` | `Latency MAD` | 89.02 µs | 113.74 µs | ⚪ +27.76% |
| `MHA` | `npu1-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_4` | `Latency MAD` | 85.03 µs | 70.26 µs | ⚪ -17.37% |
| `Magnitude` | `npu1-Magnitude-rows_4096-width_640-num_aie_columns_4` | `Latency MAD` | 216.19 µs | 273.37 µs | ⚪ +26.45% |
| `Merge` | `npu1-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 4.93 µs | 5.97 µs | ⚪ +21.09% |
| `PatchPositions` | `npu1-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 11.14 µs | 12.56 µs | ⚪ +12.78% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Bandwidth` | 23.14 GB/s | 9.96 GB/s | 🔴 -56.95% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency` | 1450.42 µs | 3369.35 µs | 🔴 +132.30% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Throughput` | 23.13 GOP/s | 9.96 GOP/s | 🔴 -56.95% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 783.99 µs | 312.33 µs | ⚪ -60.16% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 1650.90 µs | 3411.61 µs | 🔴 +106.65% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 621.27 µs | 379.67 µs | ⚪ -38.89% |
| `Resample` | `npu1-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 173.67 µs | 211.19 µs | ⚪ +21.60% |
| `ResampleTaps` | `npu1-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 86.61 µs | 124.02 µs | ⚪ +43.19% |
| `RoPE` | `npu1-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 18.85 µs | 16.66 µs | ⚪ -11.61% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 882.19 µs | 295.81 µs | ⚪ -66.47% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Bandwidth` | 11.09 GB/s | 27.95 GB/s | 🟢 +151.99% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency` | 3026.49 µs | 1201.01 µs | 🟢 -60.32% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 590.80 µs | 106.70 µs | ⚪ -81.94% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Throughput` | 2.77 GOP/s | 6.98 GOP/s | 🟢 +151.99% |
| `Sample` | `npu1-Sample-llama` | `Latency` | 349.82 µs | 422.21 µs | 🔴 +20.69% |
| `Sample` | `npu1-Sample-llama` | `Latency MAD` | 32.11 µs | 6.47 µs | ⚪ -79.86% |
| `SelectiveScan` | `npu1-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 136.83 µs | 68.60 µs | ⚪ -49.86% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 340.09 µs | 275.15 µs | ⚪ -19.10% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Bandwidth` | 2.72 GB/s | 6.48 GB/s | 🟢 +138.09% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency` | 3080.88 µs | 1293.98 µs | 🟢 -58.00% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 307.44 µs | 10.55 µs | ⚪ -96.57% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Throughput` | 0.68 GOP/s | 1.62 GOP/s | 🟢 +138.09% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 29.82 GB/s | 10.69 GB/s | 🔴 -64.15% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 1125.29 µs | 3139.30 µs | 🔴 +178.98% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 12.42 µs | 687.38 µs | ⚪ +5435.34% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 7.45 GOP/s | 2.67 GOP/s | 🔴 -64.15% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Bandwidth` | 0.67 GB/s | 1.57 GB/s | 🟢 +136.10% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Latency` | 3151.33 µs | 1334.76 µs | 🟢 -57.64% |
| `flm/gemm` | `npu1-M_2048-K_2048-N_1024-epilogue_none-rounding_conv_even` | `Latency MAD` | 333.12 µs | 756.49 µs | ⚪ +127.09% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 1634.49 µs | 270.29 µs | ⚪ -83.46% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 601.52 µs | 529.54 µs | ⚪ -11.97% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 315.12 µs | 1182.94 µs | ⚪ +275.39% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 516.89 µs | 1926.92 µs | ⚪ +272.79% |

