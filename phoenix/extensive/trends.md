# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 402.04 µs | 344.41 µs | ⚪ -14.33% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency` | 1627.63 µs | 3134.13 µs | 🔴 +92.56% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 571.24 µs | 425.18 µs | ⚪ -25.57% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency` | 3012.88 µs | 1498.43 µs | 🟢 -50.27% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency MAD` | 162.38 µs | 535.66 µs | ⚪ +229.88% |
| `DepthwiseConv1d` | `npu1-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_4` | `Latency MAD` | 20.50 µs | 45.24 µs | ⚪ +120.64% |
| `ElementwiseAdd` | `npu1-ElementwiseAdd-size_8388608-num_aie_columns_4-tile_size_4096` | `Bandwidth` | 32.33 GB/s | 14.95 GB/s | 🔴 -53.77% |
| `ElementwiseAdd` | `npu1-ElementwiseAdd-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency` | 1556.94 µs | 3367.48 µs | 🔴 +116.29% |
| `ElementwiseAdd` | `npu1-ElementwiseAdd-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 64.64 µs | 443.30 µs | ⚪ +585.77% |
| `ElementwiseAdd` | `npu1-ElementwiseAdd-size_8388608-num_aie_columns_4-tile_size_4096` | `Throughput` | 5.39 GOP/s | 2.49 GOP/s | 🔴 -53.77% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Bandwidth` | 32.22 GB/s | 14.87 GB/s | 🔴 -53.84% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency` | 1562.16 µs | 3384.09 µs | 🔴 +116.63% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 81.35 µs | 532.32 µs | ⚪ +554.34% |
| `ElementwiseMul` | `npu1-ElementwiseMul-size_8388608-num_aie_columns_4-tile_size_4096` | `Throughput` | 5.37 GOP/s | 2.48 GOP/s | 🔴 -53.84% |
| `Emit` | `npu1-Emit-eight_carried` | `Latency MAD` | 3.20 µs | 4.36 µs | ⚪ +36.51% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 475.03 µs | 195.29 µs | ⚪ -58.89% |
| `GEMM` | `npu1-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 389.90 µs | 683.52 µs | ⚪ +75.31% |
| `GEMV` | `npu1-GEMV-M_1536-K_12288-num_aie_columns_4-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 130.33 µs | 161.84 µs | ⚪ +24.18% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 344.45 µs | 287.84 µs | ⚪ -16.43% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Bandwidth` | 15.75 GB/s | 11.44 GB/s | 🔴 -27.36% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Latency` | 2131.48 µs | 2934.48 µs | 🔴 +37.67% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 3.92 µs | 134.15 µs | ⚪ +3324.88% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Throughput` | 15.74 GOP/s | 11.43 GOP/s | 🔴 -27.36% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 711.03 µs | 417.39 µs | ⚪ -41.30% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 720.58 µs | 417.26 µs | ⚪ -42.09% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 253.73 µs | 568.14 µs | ⚪ +123.91% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Latency MAD` | 162.73 µs | 193.02 µs | ⚪ +18.62% |
| `Log` | `npu1-Log-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 62.54 µs | 156.28 µs | ⚪ +149.88% |
| `MHA` | `npu1-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_4` | `Latency MAD` | 155.85 µs | 95.17 µs | ⚪ -38.94% |
| `Magnitude` | `npu1-Magnitude-rows_4096-width_640-num_aie_columns_4` | `Latency MAD` | 181.74 µs | 330.04 µs | ⚪ +81.60% |
| `Merge` | `npu1-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 2.87 µs | 36.75 µs | ⚪ +1182.71% |
| `PatchPositions` | `npu1-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 19.49 µs | 9.46 µs | ⚪ -51.46% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Bandwidth` | 10.11 GB/s | 28.39 GB/s | 🟢 +180.75% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency` | 3318.73 µs | 1182.11 µs | 🟢 -64.38% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 369.25 µs | 19.62 µs | ⚪ -94.69% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Throughput` | 10.11 GOP/s | 28.39 GOP/s | 🟢 +180.75% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 10.50 GB/s | 29.68 GB/s | 🟢 +182.53% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 3194.19 µs | 1130.55 µs | 🟢 -64.61% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 597.34 µs | 8.39 µs | ⚪ -98.60% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 10.50 GOP/s | 29.68 GOP/s | 🟢 +182.53% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 378.25 µs | 492.66 µs | ⚪ +30.25% |
| `ResampleTaps` | `npu1-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 71.45 µs | 95.40 µs | ⚪ +33.51% |
| `RoPE` | `npu1-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 9.24 µs | 8.59 µs | ⚪ -7.00% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Bandwidth` | 26.28 GB/s | 11.03 GB/s | 🔴 -58.02% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency` | 1277.11 µs | 3042.40 µs | 🔴 +138.23% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 195.83 µs | 539.18 µs | ⚪ +175.33% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Throughput` | 6.57 GOP/s | 2.76 GOP/s | 🔴 -58.02% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Bandwidth` | 27.38 GB/s | 10.73 GB/s | 🔴 -60.83% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency` | 1225.80 µs | 3129.22 µs | 🔴 +155.28% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 85.31 µs | 550.86 µs | ⚪ +545.75% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Throughput` | 6.84 GOP/s | 2.68 GOP/s | 🔴 -60.83% |
| `Sample` | `npu1-Sample-llama` | `Latency MAD` | 6.66 µs | 12.32 µs | ⚪ +85.03% |
| `SelectiveScan` | `npu1-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 159.30 µs | 249.87 µs | ⚪ +56.85% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 1200.09 µs | 714.55 µs | ⚪ -40.46% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 85.73 µs | 56.69 µs | ⚪ -33.87% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 596.90 µs | 202.98 µs | ⚪ -65.99% |
| `flm/gemm` | `npu1-M_1024-K_2560-N_2560-epilogue_none-rounding_conv_even` | `Latency MAD` | 222.47 µs | 91.00 µs | ⚪ -59.10% |
| `flm/gemm` | `npu1-M_2048-K_2048-N_1024-epilogue_none-rounding_conv_even` | `Latency MAD` | 559.66 µs | 263.34 µs | ⚪ -52.95% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 521.43 µs | 757.86 µs | ⚪ +45.34% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 407.29 µs | 627.24 µs | ⚪ +54.00% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 1314.11 µs | 444.41 µs | ⚪ -66.18% |

