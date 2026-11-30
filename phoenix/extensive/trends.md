# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 759.06 µs | 1084.39 µs | ⚪ +42.86% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency` | 1795.17 µs | 3275.37 µs | 🔴 +82.45% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 685.24 µs | 270.23 µs | ⚪ -60.56% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Bandwidth` | 15.74 GB/s | 5.36 GB/s | 🔴 -65.94% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency` | 1065.84 µs | 3128.89 µs | 🔴 +193.56% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency MAD` | 8.97 µs | 195.14 µs | ⚪ +2075.13% |
| `DepthwiseConv1d` | `npu1-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_4` | `Latency MAD` | 26.67 µs | 11.11 µs | ⚪ -58.34% |
| `ElementwiseAdd` | `npu1-ElementwiseAdd-size_8388608-num_aie_columns_4-tile_size_4096` | `Bandwidth` | 17.02 GB/s | 32.39 GB/s | 🟢 +90.30% |
| `ElementwiseAdd` | `npu1-ElementwiseAdd-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency` | 2956.70 µs | 1553.70 µs | 🟢 -47.45% |
| `ElementwiseAdd` | `npu1-ElementwiseAdd-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 462.64 µs | 10.08 µs | ⚪ -97.82% |
| `ElementwiseAdd` | `npu1-ElementwiseAdd-size_8388608-num_aie_columns_4-tile_size_4096` | `Throughput` | 2.84 GOP/s | 5.40 GOP/s | 🟢 +90.30% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Bandwidth` | 14.36 GB/s | 31.89 GB/s | 🟢 +122.08% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency` | 3505.58 µs | 1578.50 µs | 🟢 -54.97% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 370.72 µs | 45.06 µs | ⚪ -87.85% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Throughput` | 2.39 GOP/s | 5.31 GOP/s | 🟢 +122.08% |
| `Emit` | `npu1-Emit-eight_carried` | `Latency MAD` | 12.70 µs | 5.68 µs | ⚪ -55.33% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 3180.48 µs | 2207.16 µs | 🟢 -30.60% |
| `GEMV` | `npu1-GEMV-M_1536-K_12288-num_aie_columns_4-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 349.85 µs | 186.05 µs | ⚪ -46.82% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 541.26 µs | 334.44 µs | ⚪ -38.21% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 257.70 µs | 356.79 µs | ⚪ +38.45% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 324.18 µs | 256.32 µs | ⚪ -20.93% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 43.30 µs | 12.13 µs | ⚪ -71.98% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 29.55 GB/s | 10.60 GB/s | 🔴 -64.12% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 1135.43 µs | 3164.46 µs | 🔴 +178.70% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 24.12 µs | 218.47 µs | ⚪ +805.74% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 44.33 GOP/s | 15.91 GOP/s | 🔴 -64.12% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Bandwidth` | 6.97 GB/s | 20.89 GB/s | 🟢 +199.89% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Latency` | 3009.95 µs | 1003.68 µs | 🟢 -66.65% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Latency MAD` | 144.48 µs | 4.06 µs | ⚪ -97.19% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Throughput` | 0.44 GOP/s | 1.31 GOP/s | 🟢 +199.89% |
| `Log` | `npu1-Log-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 176.67 µs | 350.06 µs | ⚪ +98.14% |
| `MHA` | `npu1-MHA-num_heads_1-seq_len_16384-num_pipelines_4` | `Latency MAD` | 66.57 µs | 61.44 µs | ⚪ -7.70% |
| `MHA` | `npu1-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_4` | `Latency MAD` | 120.21 µs | 77.86 µs | ⚪ -35.23% |
| `Magnitude` | `npu1-Magnitude-rows_4096-width_640-num_aie_columns_4` | `Latency MAD` | 144.21 µs | 83.48 µs | ⚪ -42.11% |
| `Merge` | `npu1-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 3.45 µs | 12.70 µs | ⚪ +268.07% |
| `PatchPositions` | `npu1-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 3.01 µs | 11.39 µs | ⚪ +278.31% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency` | 1804.28 µs | 3331.46 µs | 🔴 +84.64% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 635.53 µs | 422.88 µs | ⚪ -33.46% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 29.63 GB/s | 10.88 GB/s | 🔴 -63.26% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 1132.55 µs | 3082.97 µs | 🔴 +172.21% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 17.28 µs | 597.53 µs | ⚪ +3357.42% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 29.63 GOP/s | 10.88 GOP/s | 🔴 -63.26% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 29.69 GB/s | 10.36 GB/s | 🔴 -65.11% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 1130.27 µs | 3239.54 µs | 🔴 +186.62% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 4.23 µs | 234.92 µs | ⚪ +5455.54% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 7.42 GOP/s | 2.59 GOP/s | 🔴 -65.11% |
| `Resample` | `npu1-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 330.41 µs | 232.44 µs | ⚪ -29.65% |
| `ResampleTaps` | `npu1-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 60.41 µs | 103.81 µs | ⚪ +71.84% |
| `RoPE` | `npu1-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 8.60 µs | 10.86 µs | ⚪ +26.28% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 198.30 µs | 660.15 µs | ⚪ +232.91% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Bandwidth` | 28.32 GB/s | 11.09 GB/s | 🔴 -60.86% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency` | 1184.92 µs | 3027.74 µs | 🔴 +155.52% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 35.31 µs | 483.19 µs | ⚪ +1268.56% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Throughput` | 7.08 GOP/s | 2.77 GOP/s | 🔴 -60.86% |
| `Sample` | `npu1-Sample-llama` | `Latency MAD` | 27.64 µs | 18.81 µs | ⚪ -31.94% |
| `SelectiveScan` | `npu1-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Bandwidth` | 0.10 GB/s | 0.09 GB/s | 🔴 -5.04% |
| `SelectiveScan` | `npu1-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 164.85 µs | 236.90 µs | ⚪ +43.71% |
| `SelectiveScan` | `npu1-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Throughput` | 2.46 GOP/s | 2.34 GOP/s | 🔴 -5.04% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 223.36 µs | 732.53 µs | ⚪ +227.96% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 140.93 µs | 7.19 µs | ⚪ -94.90% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Bandwidth` | 6.45 GB/s | 2.84 GB/s | 🔴 -56.06% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency` | 1299.65 µs | 2957.45 µs | 🔴 +127.56% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 7.72 µs | 444.97 µs | ⚪ +5664.57% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Throughput` | 1.61 GOP/s | 0.71 GOP/s | 🔴 -56.06% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 643.63 µs | 972.45 µs | ⚪ +51.09% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Bandwidth` | 1.47 GB/s | 0.49 GB/s | 🔴 -66.30% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Latency` | 1430.93 µs | 4245.70 µs | 🔴 +196.71% |
| `flm/gemm` | `npu1-M_1024-K_2560-N_2560-epilogue_none-rounding_conv_even` | `Latency MAD` | 314.32 µs | 207.78 µs | ⚪ -33.90% |
| `flm/gemm` | `npu1-M_2048-K_2048-N_1024-epilogue_none-rounding_conv_even` | `Latency MAD` | 893.75 µs | 45.65 µs | ⚪ -94.89% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 766.27 µs | 437.33 µs | ⚪ -42.93% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 748.54 µs | 582.20 µs | ⚪ -22.22% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 513.19 µs | 415.92 µs | ⚪ -18.95% |

