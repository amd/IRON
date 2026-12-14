# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 29.68 µs | 12.05 µs | ⚪ -59.41% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 11.30 µs | 4.23 µs | ⚪ -62.53% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Bandwidth` | 15.84 GB/s | 5.27 GB/s | 🔴 -66.73% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency` | 1059.11 µs | 3183.80 µs | 🔴 +200.61% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency MAD` | 4.19 µs | 97.83 µs | ⚪ +2233.28% |
| `DepthwiseConv1d` | `npu1-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_4` | `Latency MAD` | 46.70 µs | 14.53 µs | ⚪ -68.89% |
| `ElementwiseAdd` | `npu1-ElementwiseAdd-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 551.85 µs | 677.47 µs | ⚪ +22.76% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 827.67 µs | 564.84 µs | ⚪ -31.76% |
| `Emit` | `npu1-Emit-eight_carried` | `Latency MAD` | 9.79 µs | 7.10 µs | ⚪ -27.48% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 379.40 µs | 293.89 µs | ⚪ -22.54% |
| `GEMM` | `npu1-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 347.26 µs | 661.35 µs | ⚪ +90.45% |
| `GEMV` | `npu1-GEMV-M_1536-K_12288-num_aie_columns_4-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 283.93 µs | 32.49 µs | ⚪ -88.56% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Bandwidth` | 15.69 GB/s | 10.30 GB/s | 🔴 -34.37% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Latency` | 2139.24 µs | 3259.47 µs | 🔴 +52.37% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 17.43 µs | 456.63 µs | ⚪ +2519.42% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Throughput` | 15.69 GOP/s | 10.29 GOP/s | 🔴 -34.37% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 317.33 µs | 769.92 µs | ⚪ +142.63% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Bandwidth` | 10.21 GB/s | 26.68 GB/s | 🟢 +161.30% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency` | 3288.12 µs | 1258.38 µs | 🟢 -61.73% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 335.35 µs | 49.89 µs | ⚪ -85.12% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Throughput` | 10.20 GOP/s | 26.66 GOP/s | 🟢 +161.30% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 11.10 µs | 12.52 µs | ⚪ +12.86% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 11.35 GB/s | 29.26 GB/s | 🟢 +157.73% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 2955.83 µs | 1146.88 µs | 🟢 -61.20% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 642.92 µs | 21.93 µs | ⚪ -96.59% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 17.03 GOP/s | 43.89 GOP/s | 🟢 +157.73% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Latency MAD` | 209.10 µs | 861.92 µs | ⚪ +312.20% |
| `Log` | `npu1-Log-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 177.70 µs | 243.24 µs | ⚪ +36.88% |
| `MHA` | `npu1-MHA-num_heads_1-seq_len_16384-num_pipelines_4` | `Latency MAD` | 120.89 µs | 196.11 µs | ⚪ +62.22% |
| `MHA` | `npu1-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_4` | `Latency MAD` | 141.45 µs | 199.73 µs | ⚪ +41.20% |
| `PatchPositions` | `npu1-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 23.74 µs | 11.41 µs | ⚪ -51.95% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Bandwidth` | 28.09 GB/s | 9.99 GB/s | 🔴 -64.44% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency` | 1194.83 µs | 3360.11 µs | 🔴 +181.22% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 7.62 µs | 268.97 µs | ⚪ +3427.66% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Throughput` | 28.08 GOP/s | 9.99 GOP/s | 🔴 -64.44% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 29.64 GB/s | 9.97 GB/s | 🔴 -66.36% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 1132.03 µs | 3364.96 µs | 🔴 +197.25% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 6.79 µs | 514.49 µs | ⚪ +7479.45% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 29.64 GOP/s | 9.97 GOP/s | 🔴 -66.36% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 10.39 GB/s | 29.50 GB/s | 🟢 +183.93% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 3230.11 µs | 1137.62 µs | 🟢 -64.78% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 402.55 µs | 10.84 µs | ⚪ -97.31% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 2.60 GOP/s | 7.37 GOP/s | 🟢 +183.93% |
| `ResampleTaps` | `npu1-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 43.90 µs | 136.06 µs | ⚪ +209.96% |
| `RoPE` | `npu1-RoPE-rows_4096-cols_512-angle_rows_8` | `Bandwidth` | 25.46 GB/s | 6.71 GB/s | 🔴 -73.63% |
| `RoPE` | `npu1-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 10.98 µs | 1039.51 µs | ⚪ +9366.89% |
| `RoPE` | `npu1-RoPE-rows_4096-cols_512-angle_rows_8` | `Throughput` | 19.08 GOP/s | 5.03 GOP/s | 🔴 -73.63% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Bandwidth` | 28.54 GB/s | 10.77 GB/s | 🔴 -62.28% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency` | 1175.93 µs | 3117.22 µs | 🔴 +165.09% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 18.53 µs | 355.21 µs | ⚪ +1816.94% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Throughput` | 7.13 GOP/s | 2.69 GOP/s | 🔴 -62.28% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Bandwidth` | 28.44 GB/s | 11.62 GB/s | 🔴 -59.14% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency` | 1180.00 µs | 2888.20 µs | 🔴 +144.76% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 15.12 µs | 729.71 µs | ⚪ +4726.59% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Throughput` | 7.11 GOP/s | 2.90 GOP/s | 🔴 -59.14% |
| `Sample` | `npu1-Sample-llama` | `Latency MAD` | 18.67 µs | 8.29 µs | ⚪ -55.62% |
| `SelectiveScan` | `npu1-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Bandwidth` | 0.09 GB/s | 0.10 GB/s | 🟢 +9.37% |
| `SelectiveScan` | `npu1-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency` | 9166.95 µs | 8381.39 µs | 🟢 -8.57% |
| `SelectiveScan` | `npu1-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 285.48 µs | 10.58 µs | ⚪ -96.29% |
| `SelectiveScan` | `npu1-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Throughput` | 2.29 GOP/s | 2.50 GOP/s | 🟢 +9.37% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 307.77 µs | 428.77 µs | ⚪ +39.31% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 724.90 µs | 335.53 µs | ⚪ -53.71% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Bandwidth` | 6.48 GB/s | 2.70 GB/s | 🔴 -58.25% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency` | 1295.13 µs | 3102.04 µs | 🔴 +139.52% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 32.20 µs | 206.81 µs | ⚪ +542.37% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Throughput` | 1.62 GOP/s | 0.68 GOP/s | 🔴 -58.25% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 23.96 µs | 31.57 µs | ⚪ +31.78% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Bandwidth` | 0.54 GB/s | 0.49 GB/s | 🔴 -8.87% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Latency` | 3907.94 µs | 4288.15 µs | 🔴 +9.73% |
| `flm/gemm` | `npu1-M_1024-K_2560-N_2560-epilogue_none-rounding_conv_even` | `Latency MAD` | 139.01 µs | 77.00 µs | ⚪ -44.61% |
| `flm/gemm` | `npu1-M_2048-K_2048-N_1024-epilogue_none-rounding_conv_even` | `Latency MAD` | 192.78 µs | 395.41 µs | ⚪ +105.11% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 243.71 µs | 869.86 µs | ⚪ +256.92% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 753.29 µs | 1115.36 µs | ⚪ +48.07% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 954.95 µs | 675.07 µs | ⚪ -29.31% |

