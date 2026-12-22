# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Bandwidth` | 32.29 GB/s | 15.67 GB/s | 🔴 -51.48% |
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Latency` | 1558.68 µs | 3212.27 µs | 🔴 +106.09% |
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 13.92 µs | 292.59 µs | ⚪ +2002.48% |
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Throughput` | 10.76 GOP/s | 5.22 GOP/s | 🔴 -51.48% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Bandwidth` | 11.35 GB/s | 29.89 GB/s | 🟢 +163.30% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency` | 2955.98 µs | 1122.66 µs | 🟢 -62.02% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 661.73 µs | 9.82 µs | ⚪ -98.52% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Throughput` | 2.84 GOP/s | 7.47 GOP/s | 🟢 +163.30% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Bandwidth` | 15.97 GB/s | 5.34 GB/s | 🔴 -66.58% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency` | 1050.66 µs | 3144.02 µs | 🔴 +199.24% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency MAD` | 4.24 µs | 135.40 µs | ⚪ +3090.87% |
| `DepthwiseConv1d` | `npu1-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_4` | `Latency MAD` | 9.24 µs | 20.60 µs | ⚪ +123.05% |
| `ElementwiseAdd` | `npu1-ElementwiseAdd-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 499.11 µs | 256.07 µs | ⚪ -48.69% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Bandwidth` | 30.61 GB/s | 16.83 GB/s | 🔴 -45.02% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 163.17 µs | 680.52 µs | ⚪ +317.07% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Throughput` | 5.10 GOP/s | 2.80 GOP/s | 🔴 -45.02% |
| `Emit` | `npu1-Emit-eight_carried` | `Latency MAD` | 4.62 µs | 10.80 µs | ⚪ +133.82% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 279.34 µs | 252.81 µs | ⚪ -9.50% |
| `GEMM` | `npu1-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 339.97 µs | 462.05 µs | ⚪ +35.91% |
| `GEMV` | `npu1-GEMV-M_1536-K_12288-num_aie_columns_4-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 10.30 µs | 160.96 µs | ⚪ +1462.02% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Bandwidth` | 9.89 GB/s | 15.68 GB/s | 🟢 +58.61% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Latency` | 3395.93 µs | 2141.07 µs | 🟢 -36.95% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 392.07 µs | 29.76 µs | ⚪ -92.41% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Throughput` | 9.88 GOP/s | 15.67 GOP/s | 🟢 +58.61% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 254.90 µs | 398.49 µs | ⚪ +56.33% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 367.62 µs | 254.04 µs | ⚪ -30.90% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 392.98 µs | 280.35 µs | ⚪ -28.66% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 29.35 GB/s | 10.72 GB/s | 🔴 -63.48% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 1143.20 µs | 3130.30 µs | 🔴 +173.82% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 92.26 µs | 369.15 µs | ⚪ +300.11% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 44.03 GOP/s | 16.08 GOP/s | 🔴 -63.48% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Bandwidth` | 6.80 GB/s | 19.68 GB/s | 🟢 +189.51% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Latency` | 3084.67 µs | 1065.48 µs | 🟢 -65.46% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Latency MAD` | 130.97 µs | 93.57 µs | ⚪ -28.56% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Throughput` | 0.42 GOP/s | 1.23 GOP/s | 🟢 +189.51% |
| `Log` | `npu1-Log-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 147.77 µs | 222.73 µs | ⚪ +50.73% |
| `MHA` | `npu1-MHA-num_heads_1-seq_len_16384-num_pipelines_4` | `Latency MAD` | 56.09 µs | 126.29 µs | ⚪ +125.15% |
| `MHA` | `npu1-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_4` | `Latency MAD` | 170.70 µs | 97.44 µs | ⚪ -42.92% |
| `Magnitude` | `npu1-Magnitude-rows_4096-width_640-num_aie_columns_4` | `Latency MAD` | 168.19 µs | 573.88 µs | ⚪ +241.22% |
| `Merge` | `npu1-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 6.19 µs | 10.59 µs | ⚪ +71.10% |
| `PatchPositions` | `npu1-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 16.30 µs | 15.12 µs | ⚪ -7.20% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 591.47 µs | 1111.07 µs | ⚪ +87.85% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 28.97 GB/s | 12.66 GB/s | 🔴 -56.29% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 75.57 µs | 822.26 µs | ⚪ +988.05% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 28.97 GOP/s | 12.66 GOP/s | 🔴 -56.29% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 10.46 GB/s | 29.76 GB/s | 🟢 +184.55% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 3208.38 µs | 1127.51 µs | 🟢 -64.86% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 380.92 µs | 9.29 µs | ⚪ -97.56% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 2.61 GOP/s | 7.44 GOP/s | 🟢 +184.55% |
| `Resample` | `npu1-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 205.02 µs | 222.15 µs | ⚪ +8.36% |
| `RoPE` | `npu1-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 23.88 µs | 97.24 µs | ⚪ +307.30% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Bandwidth` | 28.65 GB/s | 10.86 GB/s | 🔴 -62.11% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency` | 1171.51 µs | 3091.74 µs | 🔴 +163.91% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 9.61 µs | 460.42 µs | ⚪ +4691.76% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Throughput` | 7.16 GOP/s | 2.71 GOP/s | 🔴 -62.11% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 16.23 µs | 1114.75 µs | ⚪ +6770.35% |
| `Sample` | `npu1-Sample-llama` | `Latency MAD` | 16.05 µs | 47.02 µs | ⚪ +193.06% |
| `SelectiveScan` | `npu1-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 127.69 µs | 462.75 µs | ⚪ +262.39% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 457.00 µs | 348.32 µs | ⚪ -23.78% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 29.67 GB/s | 10.73 GB/s | 🔴 -63.85% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 1131.01 µs | 3128.44 µs | 🔴 +176.61% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 43.97 µs | 509.84 µs | ⚪ +1059.44% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 7.42 GOP/s | 2.68 GOP/s | 🔴 -63.85% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 64.60 µs | 83.85 µs | ⚪ +29.81% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 29.51 GB/s | 10.50 GB/s | 🔴 -64.43% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 1137.11 µs | 3196.85 µs | 🔴 +181.14% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 6.72 µs | 285.94 µs | ⚪ +4153.14% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 7.38 GOP/s | 2.62 GOP/s | 🔴 -64.43% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Bandwidth` | 0.49 GB/s | 1.40 GB/s | 🟢 +184.60% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Latency` | 4251.14 µs | 1493.71 µs | 🟢 -64.86% |
| `flm/gemm` | `npu1-M_1024-K_2560-N_2560-epilogue_none-rounding_conv_even` | `Latency MAD` | 433.55 µs | 340.36 µs | ⚪ -21.49% |
| `flm/gemm` | `npu1-M_2048-K_2048-N_1024-epilogue_none-rounding_conv_even` | `Latency MAD` | 315.89 µs | 1172.00 µs | ⚪ +271.01% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 659.47 µs | 568.73 µs | ⚪ -13.76% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 184.92 µs | 862.67 µs | ⚪ +366.50% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 1352.76 µs | 840.73 µs | ⚪ -37.85% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 821.13 µs | 629.26 µs | ⚪ -23.37% |

