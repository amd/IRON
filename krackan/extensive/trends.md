# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu2-AXPY-size_8388608-num_aie_columns_8-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 12.34 µs | 1.61 µs | ⚪ -86.93% |
| `Clamp` | `npu2-Clamp-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 4.75 µs | 11.46 µs | ⚪ +141.00% |
| `Copy` | `npu2-Copy-bench_flat_4mi` | `Bandwidth` | 45.41 GB/s | 48.36 GB/s | 🟢 +6.48% |
| `Copy` | `npu2-Copy-bench_flat_4mi` | `Latency` | 369.42 µs | 346.92 µs | 🟢 -6.09% |
| `Copy` | `npu2-Copy-bench_flat_4mi` | `Latency MAD` | 1.81 µs | 5.29 µs | ⚪ +192.39% |
| `DepthwiseConv1d` | `npu2-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_8` | `Latency MAD` | 1.42 µs | 3.10 µs | ⚪ +118.30% |
| `ElementwiseAdd` | `npu2-ElementwiseAdd-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 2.77 µs | 14.94 µs | ⚪ +440.17% |
| `ElementwiseMul` | `npu2-ElementwiseMul-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 1.40 µs | 14.21 µs | ⚪ +915.87% |
| `Emit` | `npu2-Emit-eight_carried` | `Latency MAD` | 7.10 µs | 1.31 µs | ⚪ -81.51% |
| `GELU` | `npu2-GELU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 6.30 µs | 3.67 µs | ⚪ -41.75% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Latency MAD` | 639.31 µs | 532.50 µs | ⚪ -16.71% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 11.83 µs | 4.87 µs | ⚪ -58.83% |
| `GEMV` | `npu2-GEMV-M_1536-K_12288-num_aie_columns_8-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 3.22 µs | 15.77 µs | ⚪ +389.58% |
| `GEMV` | `npu2-GEMV-M_2048-K_8192-num_aie_columns_8-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 1.70 µs | 2.11 µs | ⚪ +24.20% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 1.79 µs | 10.76 µs | ⚪ +499.72% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 2.28 µs | 5.08 µs | ⚪ +122.61% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 6.20 µs | 3.08 µs | ⚪ -50.27% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 2.31 µs | 3.25 µs | ⚪ +40.57% |
| `Limbs` | `npu2-Limbs-rows_4096-line_320-num_aie_columns_8` | `Latency MAD` | 3.93 µs | 4.91 µs | ⚪ +24.83% |
| `Log` | `npu2-Log-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.42 µs | 58.98 µs | ⚪ +1626.25% |
| `MHA` | `npu2-MHA-num_heads_1-seq_len_16384-num_pipelines_8` | `Latency MAD` | 64.69 µs | 48.05 µs | ⚪ -25.72% |
| `MHA` | `npu2-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_8` | `Latency MAD` | 121.18 µs | 72.99 µs | ⚪ -39.77% |
| `Magnitude` | `npu2-Magnitude-rows_4096-width_640-num_aie_columns_8` | `Latency MAD` | 1.68 µs | 1.07 µs | ⚪ -36.29% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Bandwidth` | 0.18 GB/s | 0.17 GB/s | 🔴 -5.86% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency` | 89.55 µs | 95.12 µs | 🔴 +6.22% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 1.82 µs | 1.71 µs | ⚪ -6.36% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 9.33 µs | 1.43 µs | ⚪ -84.64% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 2.82 µs | 3.93 µs | ⚪ +39.43% |
| `ReLU` | `npu2-ReLU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 4.54 µs | 7.97 µs | ⚪ +75.62% |
| `Resample` | `npu2-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 29.63 µs | 26.15 µs | ⚪ -11.75% |
| `ResampleTaps` | `npu2-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 1.10 µs | 3.39 µs | ⚪ +207.62% |
| `RoPE` | `npu2-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 1.90 µs | 2.76 µs | ⚪ +44.98% |
| `RowwiseAdd` | `npu2-RowwiseAdd-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 4.10 µs | 4.70 µs | ⚪ +14.80% |
| `RowwiseMul` | `npu2-RowwiseMul-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 9.02 µs | 11.11 µs | ⚪ +23.10% |
| `Sample` | `npu2-Sample-llama` | `Latency MAD` | 3.83 µs | 1.16 µs | ⚪ -69.78% |
| `SelectiveScan` | `npu2-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 8.85 µs | 9.76 µs | ⚪ +10.24% |
| `SiLU` | `npu2-SiLU-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 5.28 µs | 2.52 µs | ⚪ -52.36% |
| `Sigmoid` | `npu2-Sigmoid-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 11.18 µs | 3.95 µs | ⚪ -64.65% |
| `Softmax` | `npu2-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 1.23 µs | 1.30 µs | ⚪ +6.07% |
| `Tanh` | `npu2-Tanh-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 2.42 µs | 3.78 µs | ⚪ +55.96% |
| `flm.DequantBFP` | `npu2-flm.DequantBFP-K_6144-N_1536` | `Latency MAD` | 10.75 µs | 5.15 µs | ⚪ -52.10% |
| `flm.LMHead` | `npu2-flm.LMHead-dim_1536-vocab_262144-softcap_30.0` | `Latency MAD` | 30.43 µs | 28.12 µs | ⚪ -7.59% |
| `flm/gemm` | `M_1024-K_1536-N_6144-epilogue_none` | `Latency MAD` | 1.31 µs | 1.62 µs | ⚪ +23.70% |
| `flm/gemm` | `npu2-M_1024-K_1536-N_6144-epilogue_none-rounding_conv_even` | `Latency MAD` | 2.59 µs | 3.57 µs | ⚪ +37.70% |
| `flm/gemm` | `npu2-M_2048-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 18.04 µs | 4.62 µs | ⚪ -74.39% |
| `flm/layer` | `gemma4_e2b-global-700` | `Latency MAD` | 10.08 µs | 14.24 µs | ⚪ +41.30% |
| `flm/layer` | `gemma4_e2b-swa-700` | `Latency MAD` | 10.96 µs | 10.40 µs | ⚪ -5.07% |
| `flm/prefill_attn` | `kind_attn-L_begin_0-L_end_512-max_l_1024-num_kv_heads_1` | `Latency MAD` | 7.81 µs | 12.55 µs | ⚪ +60.74% |
| `flm/prefill_attn` | `kind_swa-L_begin_512-L_end_1024-max_l_2048-num_kv_heads_1` | `Latency MAD` | 6.94 µs | 6.32 µs | ⚪ -8.88% |
| `mha_prefill_lxl` | `separate-core-causal-defaults` | `Latency MAD` | 314.13 µs | 52.81 µs | ⚪ -83.19% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 102.30 µs | 113.23 µs | ⚪ +10.68% |
| `mha_prefill_lxl` | `separate-core-unmasked-defaults` | `Latency MAD` | 62.03 µs | 236.53 µs | ⚪ +281.30% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 56.19 µs | 178.96 µs | ⚪ +218.50% |
| `mha_prefill_lxl` | `separate-projected-causal-defaults` | `Latency MAD` | 53.67 µs | 383.34 µs | ⚪ +614.21% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 72.79 µs | 58.96 µs | ⚪ -19.00% |
| `mha_prefill_lxl` | `separate-projected-unmasked-defaults` | `Latency MAD` | 47.55 µs | 86.12 µs | ⚪ +81.12% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 314.64 µs | 107.81 µs | ⚪ -65.73% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency` | 4218.70 µs | 4995.45 µs | 🔴 +18.41% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency MAD` | 5.22 µs | 0.45 µs | ⚪ -91.47% |
| `mha_prefill_lxl` | `single-core-causal-profile` | `Latency MAD` | 776.86 µs | 19.28 µs | ⚪ -97.52% |
| `mha_prefill_lxl` | `single-core-unmasked-defaults` | `Latency MAD` | 1.65 µs | 5.41 µs | ⚪ +227.41% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency` | 5612.50 µs | 4726.66 µs | 🟢 -15.78% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency MAD` | 384.71 µs | 4.67 µs | ⚪ -98.79% |
| `mha_prefill_lxl` | `single-projected-causal-defaults` | `Latency` | 6326.19 µs | 5440.88 µs | 🟢 -13.99% |
| `mha_prefill_lxl` | `single-projected-causal-defaults` | `Latency MAD` | 13.12 µs | 4.91 µs | ⚪ -62.56% |
| `mha_prefill_lxl` | `single-projected-causal-profile` | `Latency MAD` | 4.63 µs | 91.71 µs | ⚪ +1879.38% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency MAD` | 7.10 µs | 265.38 µs | ⚪ +3635.90% |
| `mha_prefill_lxl` | `single-projected-unmasked-profile` | `Latency MAD` | 19.25 µs | 137.80 µs | ⚪ +615.79% |

