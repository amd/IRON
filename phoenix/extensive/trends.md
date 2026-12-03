# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 23.75 µs | 39.72 µs | ⚪ +67.20% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 225.76 µs | 791.10 µs | ⚪ +250.41% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Bandwidth` | 15.89 GB/s | 5.66 GB/s | 🔴 -64.37% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency` | 1056.02 µs | 2963.74 µs | 🔴 +180.65% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency MAD` | 14.05 µs | 340.97 µs | ⚪ +2326.51% |
| `DepthwiseConv1d` | `npu1-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_4` | `Latency MAD` | 15.36 µs | 13.56 µs | ⚪ -11.77% |
| `ElementwiseAdd` | `npu1-ElementwiseAdd-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 796.43 µs | 261.53 µs | ⚪ -67.16% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Bandwidth` | 31.85 GB/s | 15.83 GB/s | 🔴 -50.31% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency` | 1580.23 µs | 3180.09 µs | 🔴 +101.24% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 52.59 µs | 514.81 µs | ⚪ +878.85% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Throughput` | 5.31 GOP/s | 2.64 GOP/s | 🔴 -50.31% |
| `Emit` | `npu1-Emit-eight_carried` | `Latency MAD` | 5.32 µs | 16.36 µs | ⚪ +207.69% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 316.73 µs | 644.05 µs | ⚪ +103.34% |
| `GEMV` | `npu1-GEMV-M_1536-K_12288-num_aie_columns_4-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 127.71 µs | 178.77 µs | ⚪ +39.99% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 426.70 µs | 273.39 µs | ⚪ -35.93% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 568.50 µs | 252.43 µs | ⚪ -55.60% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 543.13 µs | 345.82 µs | ⚪ -36.33% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 15.83 µs | 19.23 µs | ⚪ +21.42% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Bandwidth` | 20.85 GB/s | 6.49 GB/s | 🔴 -68.85% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Latency` | 1006.00 µs | 3229.73 µs | 🔴 +221.05% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Latency MAD` | 9.10 µs | 83.32 µs | ⚪ +815.31% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Throughput` | 1.30 GOP/s | 0.41 GOP/s | 🔴 -68.85% |
| `MHA` | `npu1-MHA-num_heads_1-seq_len_16384-num_pipelines_4` | `Latency MAD` | 66.96 µs | 86.33 µs | ⚪ +28.94% |
| `MHA` | `npu1-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_4` | `Latency MAD` | 84.82 µs | 152.36 µs | ⚪ +79.62% |
| `Magnitude` | `npu1-Magnitude-rows_4096-width_640-num_aie_columns_4` | `Latency MAD` | 366.91 µs | 31.21 µs | ⚪ -91.49% |
| `Merge` | `npu1-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 7.13 µs | 10.97 µs | ⚪ +53.80% |
| `PatchPositions` | `npu1-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 12.60 µs | 9.30 µs | ⚪ -26.19% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Bandwidth` | 28.21 GB/s | 11.39 GB/s | 🔴 -59.65% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency` | 1189.60 µs | 2947.92 µs | 🔴 +147.81% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 6.79 µs | 513.10 µs | ⚪ +7452.81% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Throughput` | 28.21 GOP/s | 11.38 GOP/s | 🔴 -59.65% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 29.41 GB/s | 12.03 GB/s | 🔴 -59.10% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 12.49 µs | 849.66 µs | ⚪ +6703.85% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 29.41 GOP/s | 12.03 GOP/s | 🔴 -59.10% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 16.02 µs | 10.38 µs | ⚪ -35.21% |
| `Resample` | `npu1-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 311.43 µs | 273.04 µs | ⚪ -12.33% |
| `ResampleTaps` | `npu1-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 95.56 µs | 78.23 µs | ⚪ -18.13% |
| `RoPE` | `npu1-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 14.01 µs | 11.60 µs | ⚪ -17.23% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 464.05 µs | 430.24 µs | ⚪ -7.29% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Bandwidth` | 28.12 GB/s | 10.26 GB/s | 🔴 -63.53% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency` | 1193.41 µs | 3271.87 µs | 🔴 +174.16% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 32.82 µs | 313.31 µs | ⚪ +854.74% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Throughput` | 7.03 GOP/s | 2.56 GOP/s | 🔴 -63.53% |
| `Sample` | `npu1-Sample-llama` | `Latency MAD` | 11.71 µs | 22.70 µs | ⚪ +93.88% |
| `SelectiveScan` | `npu1-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 158.95 µs | 526.86 µs | ⚪ +231.46% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Bandwidth` | 11.10 GB/s | 17.90 GB/s | 🟢 +61.31% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency` | 3024.16 µs | 1874.73 µs | 🟢 -38.01% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 491.58 µs | 61.02 µs | ⚪ -87.59% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Throughput` | 2.77 GOP/s | 4.47 GOP/s | 🟢 +61.31% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 29.80 GB/s | 10.16 GB/s | 🔴 -65.91% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 1126.09 µs | 3303.51 µs | 🔴 +193.36% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 10.63 µs | 295.69 µs | ⚪ +2680.36% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 7.45 GOP/s | 2.54 GOP/s | 🔴 -65.91% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Bandwidth` | 2.62 GB/s | 6.46 GB/s | 🟢 +146.39% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency` | 3198.98 µs | 1298.34 µs | 🟢 -59.41% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 119.96 µs | 23.90 µs | ⚪ -80.08% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Throughput` | 0.66 GOP/s | 1.62 GOP/s | 🟢 +146.39% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Bandwidth` | 0.49 GB/s | 1.33 GB/s | 🟢 +170.80% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Latency` | 4255.54 µs | 1571.49 µs | 🟢 -63.07% |
| `flm/gemm` | `npu1-M_1024-K_2560-N_2560-epilogue_none-rounding_conv_even` | `Latency MAD` | 57.21 µs | 491.63 µs | ⚪ +759.31% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 531.24 µs | 387.05 µs | ⚪ -27.14% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 1134.35 µs | 739.25 µs | ⚪ -34.83% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 403.37 µs | 793.42 µs | ⚪ +96.70% |

