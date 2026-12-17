# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu2-AXPY-size_8388608-num_aie_columns_8-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 12.26 µs | 5.49 µs | ⚪ -55.21% |
| `Clamp` | `npu2-Clamp-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 11.98 µs | 4.16 µs | ⚪ -65.29% |
| `Copy` | `npu2-Copy-bench_flat_4mi` | `Latency MAD` | 3.11 µs | 4.20 µs | ⚪ +35.28% |
| `DepthwiseConv1d` | `npu2-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_8` | `Latency MAD` | 2.74 µs | 2.05 µs | ⚪ -24.92% |
| `ElementwiseAdd` | `npu2-ElementwiseAdd-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 11.60 µs | 6.71 µs | ⚪ -42.18% |
| `ElementwiseMul` | `npu2-ElementwiseMul-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 8.27 µs | 9.63 µs | ⚪ +16.41% |
| `Emit` | `npu2-Emit-eight_carried` | `Latency MAD` | 2.66 µs | 1.86 µs | ⚪ -29.92% |
| `GELU` | `npu2-GELU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 2.02 µs | 5.78 µs | ⚪ +185.45% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Latency MAD` | 47.68 µs | 8.43 µs | ⚪ -82.32% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Bandwidth` | 8.58 GB/s | 6.79 GB/s | 🔴 -20.88% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency` | 2933.89 µs | 3708.16 µs | 🔴 +26.39% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Throughput` | 5855.67 GOP/s | 4632.99 GOP/s | 🔴 -20.88% |
| `GEMV` | `npu2-GEMV-M_1536-K_12288-num_aie_columns_8-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 2.47 µs | 1.61 µs | ⚪ -34.65% |
| `GEMV` | `npu2-GEMV-M_2048-K_8192-num_aie_columns_8-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 3.13 µs | 13.20 µs | ⚪ +321.59% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 9.96 µs | 2.23 µs | ⚪ -77.63% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 4.02 µs | 11.23 µs | ⚪ +179.09% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 1.93 µs | 3.74 µs | ⚪ +93.38% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 2.84 µs | 2.38 µs | ⚪ -16.01% |
| `Limbs` | `npu2-Limbs-rows_4096-line_320-num_aie_columns_8` | `Latency MAD` | 5.55 µs | 6.05 µs | ⚪ +9.03% |
| `Log` | `npu2-Log-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 2.51 µs | 33.21 µs | ⚪ +1223.53% |
| `MHA` | `npu2-MHA-num_heads_1-seq_len_16384-num_pipelines_8` | `Latency MAD` | 56.99 µs | 61.87 µs | ⚪ +8.57% |
| `MHA` | `npu2-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_8` | `Latency MAD` | 104.71 µs | 165.10 µs | ⚪ +57.67% |
| `Magnitude` | `npu2-Magnitude-rows_4096-width_640-num_aie_columns_8` | `Latency MAD` | 0.98 µs | 1.11 µs | ⚪ +13.42% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 1.58 µs | 11.31 µs | ⚪ +614.56% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 6.38 µs | 3.79 µs | ⚪ -40.66% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.58 µs | 4.22 µs | ⚪ +17.92% |
| `ReLU` | `npu2-ReLU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 2.89 µs | 4.16 µs | ⚪ +44.27% |
| `Resample` | `npu2-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 16.99 µs | 21.53 µs | ⚪ +26.69% |
| `ResampleTaps` | `npu2-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 1.18 µs | 25.49 µs | ⚪ +2055.43% |
| `RoPE` | `npu2-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 5.14 µs | 1.56 µs | ⚪ -69.69% |
| `RowwiseAdd` | `npu2-RowwiseAdd-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 6.44 µs | 6.09 µs | ⚪ -5.43% |
| `RowwiseMul` | `npu2-RowwiseMul-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 8.04 µs | 5.12 µs | ⚪ -36.26% |
| `Sample` | `npu2-Sample-llama` | `Latency MAD` | 2.40 µs | 1.00 µs | ⚪ -58.33% |
| `SelectiveScan` | `npu2-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 10.19 µs | 3.33 µs | ⚪ -67.36% |
| `SiLU` | `npu2-SiLU-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 4.07 µs | 1.85 µs | ⚪ -54.43% |
| `Sigmoid` | `npu2-Sigmoid-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 2.14 µs | 3.10 µs | ⚪ +44.61% |
| `Softmax` | `npu2-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 3.09 µs | 6.12 µs | ⚪ +98.07% |
| `Tanh` | `npu2-Tanh-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 4.41 µs | 3.94 µs | ⚪ -10.67% |
| `flm.DequantBFP` | `npu2-flm.DequantBFP-K_6144-N_1536` | `Latency MAD` | 3.19 µs | 11.47 µs | ⚪ +260.02% |
| `flm.LMHead` | `npu2-flm.LMHead-dim_1536-vocab_262144-softcap_30.0` | `Latency MAD` | 35.43 µs | 21.51 µs | ⚪ -39.31% |
| `flm/gemm` | `M_1024-K_1536-N_6144-epilogue_none` | `Latency MAD` | 2.17 µs | 1.25 µs | ⚪ -42.28% |
| `flm/gemm` | `npu2-M_1024-K_1536-N_6144-epilogue_none-rounding_conv_even` | `Latency MAD` | 1.67 µs | 3.08 µs | ⚪ +83.78% |
| `flm/gemm` | `npu2-M_1024-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 3.95 µs | 6.84 µs | ⚪ +73.35% |
| `flm/gemm` | `npu2-M_2048-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 17.06 µs | 10.41 µs | ⚪ -38.99% |
| `flm/layer` | `gemma4_e2b-swa-700` | `Latency MAD` | 9.84 µs | 8.04 µs | ⚪ -18.32% |
| `flm/prefill_attn` | `kind_attn-L_begin_0-L_end_512-max_l_1024-num_kv_heads_1` | `Latency MAD` | 8.79 µs | 5.64 µs | ⚪ -35.75% |
| `flm/prefill_attn` | `kind_swa-L_begin_512-L_end_1024-max_l_2048-num_kv_heads_1` | `Latency MAD` | 4.38 µs | 2.73 µs | ⚪ -37.65% |
| `mha_prefill_lxl` | `separate-core-causal-defaults` | `Latency MAD` | 72.69 µs | 93.56 µs | ⚪ +28.72% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 18.44 µs | 20.80 µs | ⚪ +12.77% |
| `mha_prefill_lxl` | `separate-core-unmasked-defaults` | `Latency MAD` | 47.51 µs | 184.98 µs | ⚪ +289.35% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 142.06 µs | 77.42 µs | ⚪ -45.50% |
| `mha_prefill_lxl` | `separate-projected-causal-defaults` | `Latency MAD` | 492.45 µs | 237.84 µs | ⚪ -51.70% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 59.66 µs | 78.36 µs | ⚪ +31.35% |
| `mha_prefill_lxl` | `separate-projected-unmasked-defaults` | `Latency MAD` | 95.34 µs | 46.87 µs | ⚪ -50.84% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 82.30 µs | 39.72 µs | ⚪ -51.74% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency MAD` | 3.49 µs | 3.30 µs | ⚪ -5.47% |
| `mha_prefill_lxl` | `single-core-causal-profile` | `Latency MAD` | 3.90 µs | 5.63 µs | ⚪ +44.28% |
| `mha_prefill_lxl` | `single-core-unmasked-defaults` | `Latency` | 3535.51 µs | 4995.40 µs | 🔴 +41.29% |
| `mha_prefill_lxl` | `single-core-unmasked-defaults` | `Latency MAD` | 13.90 µs | 24.38 µs | ⚪ +75.46% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency MAD` | 10.60 µs | 2.82 µs | ⚪ -73.38% |
| `mha_prefill_lxl` | `single-projected-causal-defaults` | `Latency` | 6321.01 µs | 5995.14 µs | 🟢 -5.16% |
| `mha_prefill_lxl` | `single-projected-causal-defaults` | `Latency MAD` | 8.02 µs | 0.80 µs | ⚪ -90.07% |
| `mha_prefill_lxl` | `single-projected-causal-profile` | `Latency` | 7343.73 µs | 8118.52 µs | 🔴 +10.55% |
| `mha_prefill_lxl` | `single-projected-causal-profile` | `Latency MAD` | 4.72 µs | 151.58 µs | ⚪ +3112.21% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency MAD` | 9.16 µs | 4.89 µs | ⚪ -46.55% |
| `mha_prefill_lxl` | `single-projected-unmasked-profile` | `Latency MAD` | 4.84 µs | 538.54 µs | ⚪ +11029.06% |

