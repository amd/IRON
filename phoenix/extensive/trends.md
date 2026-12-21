# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Bandwidth` | 14.94 GB/s | 32.29 GB/s | 🟢 +116.21% |
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Latency` | 3369.99 µs | 1558.68 µs | 🟢 -53.75% |
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 222.35 µs | 13.92 µs | ⚪ -93.74% |
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Throughput` | 4.98 GOP/s | 10.76 GOP/s | 🟢 +116.21% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 321.78 µs | 661.73 µs | ⚪ +105.65% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Bandwidth` | 5.48 GB/s | 15.97 GB/s | 🟢 +191.24% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency` | 3059.98 µs | 1050.66 µs | 🟢 -65.66% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency MAD` | 183.08 µs | 4.24 µs | ⚪ -97.68% |
| `DepthwiseConv1d` | `npu1-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_4` | `Latency MAD` | 11.00 µs | 9.24 µs | ⚪ -15.99% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 1229.05 µs | 163.17 µs | ⚪ -86.72% |
| `Emit` | `npu1-Emit-eight_carried` | `Latency MAD` | 3.74 µs | 4.62 µs | ⚪ +23.44% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 370.30 µs | 279.34 µs | ⚪ -24.56% |
| `GEMM` | `npu1-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 266.25 µs | 339.97 µs | ⚪ +27.69% |
| `GEMV` | `npu1-GEMV-M_1536-K_12288-num_aie_columns_4-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 2.59 µs | 10.30 µs | ⚪ +297.93% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 433.88 µs | 392.07 µs | ⚪ -9.64% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 324.54 µs | 254.90 µs | ⚪ -21.46% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Bandwidth` | 27.31 GB/s | 9.79 GB/s | 🔴 -64.15% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency` | 1229.20 µs | 3428.28 µs | 🔴 +178.90% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 5.85 µs | 367.62 µs | ⚪ +6188.45% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Throughput` | 27.30 GOP/s | 9.79 GOP/s | 🔴 -64.15% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 333.87 µs | 392.98 µs | ⚪ +17.70% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 28.71 µs | 92.26 µs | ⚪ +221.37% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Bandwidth` | 17.83 GB/s | 6.80 GB/s | 🔴 -61.88% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Latency` | 1175.99 µs | 3084.67 µs | 🔴 +162.30% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Latency MAD` | 181.07 µs | 130.97 µs | ⚪ -27.67% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Throughput` | 1.11 GOP/s | 0.42 GOP/s | 🔴 -61.88% |
| `Log` | `npu1-Log-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 245.44 µs | 147.77 µs | ⚪ -39.79% |
| `MHA` | `npu1-MHA-num_heads_1-seq_len_16384-num_pipelines_4` | `Latency MAD` | 113.74 µs | 56.09 µs | ⚪ -50.69% |
| `MHA` | `npu1-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_4` | `Latency MAD` | 70.26 µs | 170.70 µs | ⚪ +142.94% |
| `Magnitude` | `npu1-Magnitude-rows_4096-width_640-num_aie_columns_4` | `Latency MAD` | 273.37 µs | 168.19 µs | ⚪ -38.48% |
| `PatchPositions` | `npu1-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 12.56 µs | 16.30 µs | ⚪ +29.76% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 336.99 µs | 591.47 µs | ⚪ +75.52% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 10.68 GB/s | 28.97 GB/s | 🟢 +171.41% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 3143.15 µs | 1158.06 µs | 🟢 -63.16% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 312.33 µs | 75.57 µs | ⚪ -75.80% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 10.68 GOP/s | 28.97 GOP/s | 🟢 +171.41% |
| `ResampleTaps` | `npu1-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 124.02 µs | 87.30 µs | ⚪ -29.61% |
| `RoPE` | `npu1-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 16.66 µs | 23.88 µs | ⚪ +43.29% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Bandwidth` | 10.52 GB/s | 28.65 GB/s | 🟢 +172.27% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency` | 3189.71 µs | 1171.51 µs | 🟢 -63.27% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 295.81 µs | 9.61 µs | ⚪ -96.75% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Throughput` | 2.63 GOP/s | 7.16 GOP/s | 🟢 +172.27% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 106.70 µs | 16.23 µs | ⚪ -84.79% |
| `Sample` | `npu1-Sample-llama` | `Bandwidth` | 0.61 GB/s | 0.73 GB/s | 🟢 +20.96% |
| `Sample` | `npu1-Sample-llama` | `Latency` | 422.21 µs | 349.05 µs | 🟢 -17.33% |
| `Sample` | `npu1-Sample-llama` | `Latency MAD` | 6.47 µs | 16.05 µs | ⚪ +148.11% |
| `SelectiveScan` | `npu1-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 68.60 µs | 127.69 µs | ⚪ +86.15% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 299.09 µs | 457.00 µs | ⚪ +52.80% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 10.58 GB/s | 29.67 GB/s | 🟢 +180.49% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 3172.38 µs | 1131.01 µs | 🟢 -64.35% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 275.15 µs | 43.97 µs | ⚪ -84.02% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 2.64 GOP/s | 7.42 GOP/s | 🟢 +180.49% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 10.55 µs | 64.60 µs | ⚪ +512.32% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 10.69 GB/s | 29.51 GB/s | 🟢 +176.08% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 3139.30 µs | 1137.11 µs | 🟢 -63.78% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 687.38 µs | 6.72 µs | ⚪ -99.02% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 2.67 GOP/s | 7.38 GOP/s | 🟢 +176.08% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Bandwidth` | 1.57 GB/s | 0.49 GB/s | 🔴 -68.60% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Latency` | 1334.76 µs | 4251.14 µs | 🔴 +218.49% |
| `flm/gemm` | `npu1-M_1024-K_2560-N_2560-epilogue_none-rounding_conv_even` | `Latency MAD` | 191.01 µs | 433.55 µs | ⚪ +126.97% |
| `flm/gemm` | `npu1-M_2048-K_2048-N_1024-epilogue_none-rounding_conv_even` | `Latency MAD` | 756.49 µs | 315.89 µs | ⚪ -58.24% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 270.29 µs | 659.47 µs | ⚪ +143.99% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 529.54 µs | 184.92 µs | ⚪ -65.08% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 1182.94 µs | 1352.76 µs | ⚪ +14.36% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 1926.92 µs | 821.13 µs | ⚪ -57.39% |

