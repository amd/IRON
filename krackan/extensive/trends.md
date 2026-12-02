# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu2-AXPY-size_8388608-num_aie_columns_8-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 2.13 µs | 7.94 µs | ⚪ +271.77% |
| `Clamp` | `npu2-Clamp-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 2.33 µs | 5.80 µs | ⚪ +148.22% |
| `ElementwiseAdd` | `npu2-ElementwiseAdd-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 2.38 µs | 7.61 µs | ⚪ +219.79% |
| `ElementwiseMul` | `npu2-ElementwiseMul-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 5.29 µs | 1.51 µs | ⚪ -71.40% |
| `Emit` | `npu2-Emit-eight_carried` | `Latency MAD` | 5.63 µs | 6.51 µs | ⚪ +15.74% |
| `GELU` | `npu2-GELU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 5.19 µs | 1.90 µs | ⚪ -63.32% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Bandwidth` | 10.09 GB/s | 11.99 GB/s | 🟢 +18.85% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Latency` | 3429.28 µs | 2885.43 µs | 🟢 -15.86% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Latency MAD` | 8.66 µs | 102.08 µs | ⚪ +1078.74% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Throughput` | 5635.98 GOP/s | 6698.26 GOP/s | 🟢 +18.85% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 43.88 µs | 15.61 µs | ⚪ -64.42% |
| `GEMV` | `npu2-GEMV-M_1536-K_12288-num_aie_columns_8-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 1.14 µs | 14.49 µs | ⚪ +1168.56% |
| `GEMV` | `npu2-GEMV-M_2048-K_8192-num_aie_columns_8-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 2.60 µs | 14.61 µs | ⚪ +460.88% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 4.33 µs | 12.55 µs | ⚪ +189.75% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 9.00 µs | 4.42 µs | ⚪ -50.86% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 5.78 µs | 1.70 µs | ⚪ -70.63% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.00 µs | 4.94 µs | ⚪ +64.47% |
| `Limbs` | `npu2-Limbs-rows_4096-line_320-num_aie_columns_8` | `Latency MAD` | 6.39 µs | 14.42 µs | ⚪ +125.63% |
| `MHA` | `npu2-MHA-num_heads_1-seq_len_16384-num_pipelines_8` | `Latency MAD` | 41.52 µs | 79.42 µs | ⚪ +91.27% |
| `MHA` | `npu2-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_8` | `Latency MAD` | 80.85 µs | 111.91 µs | ⚪ +38.41% |
| `Magnitude` | `npu2-Magnitude-rows_4096-width_640-num_aie_columns_8` | `Latency MAD` | 1.55 µs | 0.95 µs | ⚪ -38.82% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 2.25 µs | 2.44 µs | ⚪ +8.51% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Bandwidth` | 0.64 GB/s | 0.69 GB/s | 🟢 +7.31% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency` | 79.79 µs | 74.36 µs | 🟢 -6.81% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 1.76 µs | 1.15 µs | ⚪ -34.69% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 5.31 µs | 3.26 µs | ⚪ -38.63% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 4.17 µs | 2.48 µs | ⚪ -40.68% |
| `ReLU` | `npu2-ReLU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.10 µs | 2.31 µs | ⚪ -25.56% |
| `Resample` | `npu2-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 22.20 µs | 24.04 µs | ⚪ +8.26% |
| `ResampleTaps` | `npu2-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 2.22 µs | 9.36 µs | ⚪ +321.97% |
| `RoPE` | `npu2-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 1.90 µs | 0.84 µs | ⚪ -56.07% |
| `RowwiseAdd` | `npu2-RowwiseAdd-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 4.33 µs | 2.03 µs | ⚪ -53.12% |
| `RowwiseMul` | `npu2-RowwiseMul-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 4.86 µs | 7.02 µs | ⚪ +44.43% |
| `Sample` | `npu2-Sample-llama` | `Latency MAD` | 2.53 µs | 1.41 µs | ⚪ -44.25% |
| `SelectiveScan` | `npu2-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 11.95 µs | 5.49 µs | ⚪ -54.06% |
| `SiLU` | `npu2-SiLU-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 5.64 µs | 3.45 µs | ⚪ -38.83% |
| `Sigmoid` | `npu2-Sigmoid-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 5.28 µs | 1.57 µs | ⚪ -70.33% |
| `Softmax` | `npu2-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 1.84 µs | 2.09 µs | ⚪ +13.92% |
| `Tanh` | `npu2-Tanh-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 1.75 µs | 3.39 µs | ⚪ +93.74% |
| `flm.DequantBFP` | `npu2-flm.DequantBFP-K_6144-N_1536` | `Latency MAD` | 5.33 µs | 3.66 µs | ⚪ -31.23% |
| `flm.LMHead` | `npu2-flm.LMHead-dim_1536-vocab_262144-softcap_30.0` | `Latency MAD` | 15.82 µs | 26.11 µs | ⚪ +65.01% |
| `flm/gemm` | `M_1024-K_1536-N_6144-epilogue_none` | `Latency MAD` | 2.05 µs | 1.45 µs | ⚪ -29.54% |
| `flm/gemm` | `npu2-M_1024-K_1536-N_6144-epilogue_none-rounding_conv_even` | `Latency MAD` | 1.77 µs | 5.40 µs | ⚪ +205.46% |
| `flm/gemm` | `npu2-M_1024-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 4.41 µs | 6.76 µs | ⚪ +53.14% |
| `flm/gemm` | `npu2-M_2048-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 11.38 µs | 10.40 µs | ⚪ -8.59% |
| `flm/layer` | `gemma4_e2b-swa-700` | `Latency MAD` | 12.44 µs | 16.25 µs | ⚪ +30.65% |
| `flm/prefill_attn` | `kind_attn-L_begin_0-L_end_512-max_l_1024-num_kv_heads_1` | `Latency MAD` | 6.74 µs | 2.35 µs | ⚪ -65.13% |
| `flm/prefill_attn` | `kind_swa-L_begin_512-L_end_1024-max_l_2048-num_kv_heads_1` | `Latency MAD` | 15.32 µs | 10.14 µs | ⚪ -33.82% |
| `mha_prefill_lxl` | `separate-core-causal-defaults` | `Latency MAD` | 195.73 µs | 25.88 µs | ⚪ -86.78% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 63.68 µs | 45.58 µs | ⚪ -28.43% |
| `mha_prefill_lxl` | `separate-core-unmasked-defaults` | `Latency MAD` | 40.30 µs | 104.77 µs | ⚪ +159.99% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 54.93 µs | 23.10 µs | ⚪ -57.95% |
| `mha_prefill_lxl` | `separate-projected-causal-defaults` | `Latency MAD` | 76.25 µs | 132.45 µs | ⚪ +73.71% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 105.75 µs | 50.23 µs | ⚪ -52.50% |
| `mha_prefill_lxl` | `separate-projected-unmasked-defaults` | `Latency MAD` | 78.11 µs | 43.87 µs | ⚪ -43.84% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 63.89 µs | 47.09 µs | ⚪ -26.28% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency MAD` | 3.44 µs | 2.74 µs | ⚪ -20.41% |
| `mha_prefill_lxl` | `single-core-causal-profile` | `Latency MAD` | 7.77 µs | 6.82 µs | ⚪ -12.19% |
| `mha_prefill_lxl` | `single-core-unmasked-defaults` | `Latency MAD` | 1.59 µs | 2.08 µs | ⚪ +31.28% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency` | 5992.18 µs | 4678.43 µs | 🟢 -21.92% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency MAD` | 5.57 µs | 2.92 µs | ⚪ -47.61% |
| `mha_prefill_lxl` | `single-projected-causal-defaults` | `Latency MAD` | 9.81 µs | 7.15 µs | ⚪ -27.10% |
| `mha_prefill_lxl` | `single-projected-causal-profile` | `Latency MAD` | 8.38 µs | 30.48 µs | ⚪ +263.66% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency` | 4665.04 µs | 5441.15 µs | 🔴 +16.64% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency MAD` | 3.91 µs | 153.77 µs | ⚪ +3835.30% |
| `mha_prefill_lxl` | `single-projected-unmasked-profile` | `Latency` | 7656.31 µs | 6754.05 µs | 🟢 -11.78% |
| `mha_prefill_lxl` | `single-projected-unmasked-profile` | `Latency MAD` | 24.61 µs | 6.81 µs | ⚪ -72.34% |

