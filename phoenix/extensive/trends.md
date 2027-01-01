# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu1-AXPY-size_8388608-num_aie_columns_4-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 344.41 µs | 607.15 µs | ⚪ +76.29% |
| `Clamp` | `npu1-Clamp-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 425.18 µs | 564.06 µs | ⚪ +32.66% |
| `Copy` | `npu1-Copy-bench_flat_4mi` | `Latency MAD` | 535.66 µs | 8.10 µs | ⚪ -98.49% |
| `DepthwiseConv1d` | `npu1-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_4` | `Latency MAD` | 45.24 µs | 26.56 µs | ⚪ -41.28% |
| `ElementwiseAdd` | `npu1-ElementwiseAdd-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 443.30 µs | 548.22 µs | ⚪ +23.67% |
| `Emit` | `npu1-Emit-eight_carried` | `Latency MAD` | 4.36 µs | 1.49 µs | ⚪ -65.91% |
| `GELU` | `npu1-GELU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 195.29 µs | 352.67 µs | ⚪ +80.59% |
| `GEMM` | `npu1-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 683.52 µs | 573.71 µs | ⚪ -16.07% |
| `GEMV` | `npu1-GEMV-M_1536-K_12288-num_aie_columns_4-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 161.84 µs | 601.84 µs | ⚪ +271.87% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Bandwidth` | 11.29 GB/s | 15.91 GB/s | 🟢 +40.93% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Latency` | 2974.35 µs | 2110.45 µs | 🟢 -29.05% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 287.84 µs | 37.54 µs | ⚪ -86.96% |
| `GEMV` | `npu1-GEMV-M_2048-K_8192-num_aie_columns_4-tile_size_input_1-tile_size_output_256` | `Throughput` | 11.28 GOP/s | 15.90 GOP/s | 🟢 +40.93% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 134.15 µs | 365.91 µs | ⚪ +172.76% |
| `GEMV` | `npu1-GEMV-M_8192-K_2048-num_aie_columns_4-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 417.39 µs | 584.24 µs | ⚪ +39.97% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 417.26 µs | 8.78 µs | ⚪ -97.90% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 11.31 GB/s | 29.41 GB/s | 🟢 +160.02% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 2966.55 µs | 1140.89 µs | 🟢 -61.54% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 568.14 µs | 7.24 µs | ⚪ -98.73% |
| `LayerNorm` | `npu1-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 16.97 GOP/s | 44.12 GOP/s | 🟢 +160.02% |
| `Limbs` | `npu1-Limbs-rows_4096-line_320-num_aie_columns_4` | `Latency MAD` | 193.02 µs | 154.27 µs | ⚪ -20.08% |
| `Log` | `npu1-Log-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 156.28 µs | 221.27 µs | ⚪ +41.59% |
| `MHA` | `npu1-MHA-num_heads_1-seq_len_16384-num_pipelines_4` | `Latency MAD` | 44.55 µs | 39.21 µs | ⚪ -11.98% |
| `MHA` | `npu1-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_4` | `Latency MAD` | 95.17 µs | 105.90 µs | ⚪ +11.28% |
| `Magnitude` | `npu1-Magnitude-rows_4096-width_640-num_aie_columns_4` | `Latency MAD` | 330.04 µs | 129.76 µs | ⚪ -60.68% |
| `Merge` | `npu1-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 36.75 µs | 3.43 µs | ⚪ -90.66% |
| `PatchPositions` | `npu1-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 9.46 µs | 13.50 µs | ⚪ +42.78% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Bandwidth` | 28.39 GB/s | 10.33 GB/s | 🔴 -63.61% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency` | 1182.11 µs | 3248.36 µs | 🔴 +174.79% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 19.62 µs | 315.61 µs | ⚪ +1508.43% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096-weighted_True` | `Throughput` | 28.39 GOP/s | 10.33 GOP/s | 🔴 -63.61% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 29.68 GB/s | 11.60 GB/s | 🔴 -60.92% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 8.39 µs | 995.02 µs | ⚪ +11764.51% |
| `RMSNorm` | `npu1-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 29.68 GOP/s | 11.60 GOP/s | 🔴 -60.92% |
| `ReLU` | `npu1-ReLU-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 492.66 µs | 717.63 µs | ⚪ +45.66% |
| `Resample` | `npu1-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 210.72 µs | 195.94 µs | ⚪ -7.01% |
| `ResampleTaps` | `npu1-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 95.40 µs | 43.06 µs | ⚪ -54.86% |
| `RoPE` | `npu1-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 8.59 µs | 24.17 µs | ⚪ +181.27% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Bandwidth` | 11.03 GB/s | 23.11 GB/s | 🟢 +109.52% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency` | 3042.40 µs | 1452.10 µs | 🟢 -52.27% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 539.18 µs | 357.62 µs | ⚪ -33.67% |
| `RowwiseAdd` | `npu1-RowwiseAdd-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Throughput` | 2.76 GOP/s | 5.78 GOP/s | 🟢 +109.52% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Bandwidth` | 10.73 GB/s | 28.65 GB/s | 🟢 +167.14% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency` | 3129.22 µs | 1171.36 µs | 🟢 -62.57% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Latency MAD` | 550.86 µs | 8.83 µs | ⚪ -98.40% |
| `RowwiseMul` | `npu1-RowwiseMul-rows_2048-num_aie_columns_2-num_channels_2-tile_size_4096` | `Throughput` | 2.68 GOP/s | 7.16 GOP/s | 🟢 +167.14% |
| `Sample` | `npu1-Sample-llama` | `Latency MAD` | 12.32 µs | 8.87 µs | ⚪ -28.02% |
| `SiLU` | `npu1-SiLU-size_8388608-num_aie_columns_4-tile_size_4096` | `Latency MAD` | 354.39 µs | 756.24 µs | ⚪ +113.39% |
| `Sigmoid` | `npu1-Sigmoid-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 714.55 µs | 387.62 µs | ⚪ -45.75% |
| `Softmax` | `npu1-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 56.69 µs | 11.49 µs | ⚪ -79.74% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Bandwidth` | 10.00 GB/s | 28.73 GB/s | 🟢 +187.37% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency` | 3355.92 µs | 1167.81 µs | 🟢 -65.20% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 202.98 µs | 75.73 µs | ⚪ -62.69% |
| `Tanh` | `npu1-Tanh-size_8388608-num_aie_columns_4-num_channels_2-tile_size_4096` | `Throughput` | 2.50 GOP/s | 7.18 GOP/s | 🟢 +187.37% |
| `flm/gemm` | `npu1-M_1024-K_2560-N_2560-epilogue_none-rounding_conv_even` | `Latency MAD` | 91.00 µs | 150.57 µs | ⚪ +65.47% |
| `flm/gemm` | `npu1-M_2048-K_2048-N_1024-epilogue_none-rounding_conv_even` | `Latency MAD` | 263.34 µs | 545.07 µs | ⚪ +106.98% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 514.05 µs | 624.27 µs | ⚪ +21.44% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 757.86 µs | 368.72 µs | ⚪ -51.35% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 627.24 µs | 357.46 µs | ⚪ -43.01% |

