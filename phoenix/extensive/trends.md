# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 12.05 µs | 108.32 µs | ⚪ +799.06% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Bandwidth` | 29.73 GB/s | 10.64 GB/s | 🔴 -64.21% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency` | 1128.56 µs | 3153.66 µs | 🔴 +179.44% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 4.23 µs | 489.66 µs | ⚪ +11468.99% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Throughput` | 7.43 GOP/s | 2.66 GOP/s | 🔴 -64.21% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency MAD` | 97.83 µs | 295.00 µs | ⚪ +201.53% |
| `DepthwiseConv1d` | `npu1-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_4` | `Latency MAD` | 14.53 µs | 15.73 µs | ⚪ +8.27% |
| `ElementwiseAdd` | `npu1-ElementwiseAdd-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 677.47 µs | 987.01 µs | ⚪ +45.69% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 564.84 µs | 437.77 µs | ⚪ -22.50% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 10.59 GB/s | 14.09 GB/s | 🟢 +33.00% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 3167.22 µs | 2381.34 µs | 🟢 -24.81% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 293.89 µs | 9.54 µs | ⚪ -96.75% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 2.65 GOP/s | 3.52 GOP/s | 🟢 +33.00% |
| `GEMM` | `npu1-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 661.35 µs | 470.96 µs | ⚪ -28.79% |
| `GEMV` | `npu1-GEMV-M_1536-K_12288-num_aie_columns_4-tile_size_input_1-tile_size_output_64` | `Bandwidth` | 13.25 GB/s | 12.45 GB/s | 🔴 -6.08% |
| `GEMV` | `npu1-GEMV-M_1536-K_12288-num_aie_columns_4-tile_size_input_1-tile_size_output_64` | `Latency` | 2850.29 µs | 3034.77 µs | 🔴 +6.47% |
| `GEMV` | `npu1-GEMV-M_1536-K_12288-num_aie_columns_4-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 32.49 µs | 82.57 µs | ⚪ +154.13% |
| `GEMV` | `npu1-GEMV-M_1536-K_12288-num_aie_columns_4-tile_size_input_1-tile_size_output_64` | `Throughput` | 13.24 GOP/s | 12.44 GOP/s | 🔴 -6.08% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 456.63 µs | 199.51 µs | ⚪ -56.31% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 769.92 µs | 46.10 µs | ⚪ -94.01% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 49.89 µs | 43.66 µs | ⚪ -12.50% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 12.52 µs | 958.71 µs | ⚪ +7555.30% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 29.26 GB/s | 12.17 GB/s | 🔴 -58.42% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 1146.88 µs | 2758.09 µs | 🔴 +140.49% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 21.93 µs | 433.80 µs | ⚪ +1878.05% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 43.89 GOP/s | 18.25 GOP/s | 🔴 -58.42% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Bandwidth` | 8.60 GB/s | 21.24 GB/s | 🟢 +146.90% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Latency MAD` | 861.92 µs | 2.59 µs | ⚪ -99.70% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Throughput` | 0.54 GOP/s | 1.33 GOP/s | 🟢 +146.90% |
| `Log` | `npu1-Log-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 243.24 µs | 321.19 µs | ⚪ +32.05% |
| `MHA` | `npu1-MHA-num_heads_1-seq_len_16384-num_pipelines_4` | `Latency MAD` | 196.11 µs | 53.00 µs | ⚪ -72.98% |
| `MHA` | `npu1-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_4` | `Latency MAD` | 199.73 µs | 118.93 µs | ⚪ -40.45% |
| `Magnitude` | `npu1-Magnitude-rows_4096-width_640-num_aie_columns_4` | `Latency MAD` | 265.90 µs | 50.67 µs | ⚪ -80.94% |
| `Merge` | `npu1-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 7.32 µs | 12.73 µs | ⚪ +73.87% |
| `PatchPositions` | `npu1-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 11.41 µs | 15.64 µs | ⚪ +37.15% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 268.97 µs | 358.92 µs | ⚪ +33.44% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 514.49 µs | 307.38 µs | ⚪ -40.26% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 10.84 µs | 6.36 µs | ⚪ -41.31% |
| `Resample` | `npu1-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 182.17 µs | 236.76 µs | ⚪ +29.97% |
| `ResampleTaps` | `npu1-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 136.06 µs | 125.67 µs | ⚪ -7.64% |
| `RoPE` | `npu1-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 1039.51 µs | 512.55 µs | ⚪ -50.69% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 355.21 µs | 197.07 µs | ⚪ -44.52% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 729.71 µs | 931.31 µs | ⚪ +27.63% |
| `Sample` | `npu1-Sample-llama` | `Latency MAD` | 8.29 µs | 13.99 µs | ⚪ +68.80% |
| `SelectiveScan` | `npu1-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 10.58 µs | 448.46 µs | ⚪ +4138.96% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 428.77 µs | 339.64 µs | ⚪ -20.79% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 335.53 µs | 379.01 µs | ⚪ +12.96% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Bandwidth` | 2.70 GB/s | 6.51 GB/s | 🟢 +140.87% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency` | 3102.04 µs | 1287.87 µs | 🟢 -58.48% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 206.81 µs | 64.37 µs | ⚪ -68.88% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Throughput` | 0.68 GOP/s | 1.63 GOP/s | 🟢 +140.87% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 29.28 GB/s | 10.11 GB/s | 🔴 -65.49% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 1145.85 µs | 3320.52 µs | 🔴 +189.79% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 31.57 µs | 289.46 µs | ⚪ +816.74% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 7.32 GOP/s | 2.53 GOP/s | 🔴 -65.49% |
| `flm/gemm` | `npu1-M_1024-K_2560-N_2560-epilogue_none-rounding_conv_even` | `Latency MAD` | 77.00 µs | 330.37 µs | ⚪ +329.05% |
| `flm/gemm` | `npu1-M_2048-K_2048-N_1024-epilogue_none-rounding_conv_even` | `Latency MAD` | 395.41 µs | 1063.46 µs | ⚪ +168.95% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 869.86 µs | 675.40 µs | ⚪ -22.36% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 1115.36 µs | 382.88 µs | ⚪ -65.67% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 675.07 µs | 230.64 µs | ⚪ -65.83% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 635.60 µs | 475.14 µs | ⚪ -25.25% |

