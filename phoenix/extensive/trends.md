# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 506.81 µs | 917.98 µs | ⚪ +81.13% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Bandwidth` | 10.59 GB/s | 29.62 GB/s | 🟢 +179.67% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency` | 3168.64 µs | 1133.00 µs | 🟢 -64.24% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 303.91 µs | 70.31 µs | ⚪ -76.87% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Throughput` | 2.65 GOP/s | 7.40 GOP/s | 🟢 +179.67% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency MAD` | 32.68 µs | 90.31 µs | ⚪ +176.35% |
| `DepthwiseConv1d` | `npu1-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_4` | `Latency MAD` | 12.01 µs | 175.18 µs | ⚪ +1358.96% |
| `ElementwiseAdd` | `npu1-ElementwiseAdd-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 411.13 µs | 696.34 µs | ⚪ +69.37% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 490.32 µs | 540.38 µs | ⚪ +10.21% |
| `Emit` | `npu1-Emit-eight_carried` | `Latency MAD` | 1.42 µs | 3.67 µs | ⚪ +159.05% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 585.64 µs | 378.09 µs | ⚪ -35.44% |
| `GEMM` | `npu1-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 446.67 µs | 311.56 µs | ⚪ -30.25% |
| `GEMV` | `npu1-GEMV-M_1536-K_12288-num_aie_columns_4-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 9.96 µs | 151.05 µs | ⚪ +1416.82% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Bandwidth` | 10.68 GB/s | 15.72 GB/s | 🟢 +47.17% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Latency` | 3143.44 µs | 2135.85 µs | 🟢 -32.05% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 492.56 µs | 10.70 µs | ⚪ -97.83% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Throughput` | 10.67 GOP/s | 15.71 GOP/s | 🟢 +47.17% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency` | 2914.53 µs | 1506.73 µs | 🟢 -48.30% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 537.55 µs | 392.38 µs | ⚪ -27.01% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Bandwidth` | 28.42 GB/s | 10.56 GB/s | 🔴 -62.86% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency` | 1180.95 µs | 3179.50 µs | 🔴 +169.23% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 16.98 µs | 386.50 µs | ⚪ +2176.62% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Throughput` | 42.62 GOP/s | 15.83 GOP/s | 🔴 -62.86% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 208.13 µs | 335.54 µs | ⚪ +61.22% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Bandwidth` | 6.57 GB/s | 19.82 GB/s | 🟢 +201.44% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Latency` | 3189.66 µs | 1058.13 µs | 🟢 -66.83% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Latency MAD` | 197.14 µs | 78.90 µs | ⚪ -59.98% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Throughput` | 0.41 GOP/s | 1.24 GOP/s | 🟢 +201.44% |
| `Log` | `npu1-Log-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 221.12 µs | 254.07 µs | ⚪ +14.90% |
| `MHA` | `npu1-MHA-num_heads_1-seq_len_16384-num_pipelines_4` | `Latency MAD` | 123.78 µs | 64.27 µs | ⚪ -48.08% |
| `MHA` | `npu1-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_4` | `Latency MAD` | 114.03 µs | 57.16 µs | ⚪ -49.87% |
| `Magnitude` | `npu1-Magnitude-rows_4096-width_640-num_aie_columns_4` | `Latency MAD` | 59.83 µs | 192.98 µs | ⚪ +222.56% |
| `Merge` | `npu1-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 11.15 µs | 5.35 µs | ⚪ -52.04% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Bandwidth` | 28.06 GB/s | 10.31 GB/s | 🔴 -63.27% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency` | 1196.19 µs | 3256.83 µs | 🔴 +172.27% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 9.71 µs | 296.40 µs | ⚪ +2953.14% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Throughput` | 28.05 GOP/s | 10.30 GOP/s | 🔴 -63.27% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 684.60 µs | 337.95 µs | ⚪ -50.64% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 10.01 GB/s | 29.30 GB/s | 🟢 +192.60% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 3351.43 µs | 1145.40 µs | 🟢 -65.82% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 379.41 µs | 37.34 µs | ⚪ -90.16% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 2.50 GOP/s | 7.32 GOP/s | 🟢 +192.60% |
| `Resample` | `npu1-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 177.98 µs | 208.52 µs | ⚪ +17.16% |
| `ResampleTaps` | `npu1-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 121.16 µs | 88.45 µs | ⚪ -26.99% |
| `RoPE` | `npu1-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 307.13 µs | 13.59 µs | ⚪ -95.57% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency` | 3203.07 µs | 1552.82 µs | 🟢 -51.52% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 330.25 µs | 481.39 µs | ⚪ +45.77% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 69.56 µs | 14.95 µs | ⚪ -78.50% |
| `Sample` | `npu1-Sample-llama` | `Latency MAD` | 54.55 µs | 17.69 µs | ⚪ -67.56% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 466.38 µs | 361.70 µs | ⚪ -22.45% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 29.47 GB/s | 12.43 GB/s | 🔴 -57.84% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 18.32 µs | 804.82 µs | ⚪ +4292.04% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 7.37 GOP/s | 3.11 GOP/s | 🔴 -57.84% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 428.97 µs | 1021.67 µs | ⚪ +138.17% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 344.01 µs | 535.20 µs | ⚪ +55.58% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Bandwidth` | 0.54 GB/s | 0.85 GB/s | 🟢 +59.13% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Latency` | 3910.30 µs | 2457.34 µs | 🟢 -37.16% |
| `flm/gemm` | `npu1-M_1024-K_2560-N_2560-epilogue_none-rounding_conv_even` | `Latency MAD` | 351.08 µs | 217.12 µs | ⚪ -38.16% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 319.35 µs | 222.71 µs | ⚪ -30.26% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 944.85 µs | 604.19 µs | ⚪ -36.05% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 890.48 µs | 598.18 µs | ⚪ -32.83% |

