# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu2-AXPY-size_8388608-num_aie_columns_8-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 10.88 µs | 8.48 µs | ⚪ -22.10% |
| `Clamp` | `npu2-Clamp-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 8.57 µs | 9.82 µs | ⚪ +14.55% |
| `Copy` | `npu2-Copy-bench_flat_4mi` | `Latency MAD` | 5.80 µs | 3.23 µs | ⚪ -44.38% |
| `DepthwiseConv1d` | `npu2-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_8` | `Latency MAD` | 12.47 µs | 17.76 µs | ⚪ +42.43% |
| `ElementwiseAdd` | `npu2-ElementwiseAdd-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 4.19 µs | 7.00 µs | ⚪ +66.89% |
| `ElementwiseMul` | `npu2-ElementwiseMul-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 15.59 µs | 11.53 µs | ⚪ -26.08% |
| `Emit` | `npu2-Emit-eight_carried` | `Latency MAD` | 3.82 µs | 2.08 µs | ⚪ -45.41% |
| `GELU` | `npu2-GELU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.67 µs | 6.46 µs | ⚪ +75.86% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Latency MAD` | 12.89 µs | 5.67 µs | ⚪ -56.01% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 888.95 µs | 13.87 µs | ⚪ -98.44% |
| `GEMV` | `npu2-GEMV-M_1536-K_12288-num_aie_columns_8-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 16.62 µs | 22.98 µs | ⚪ +38.25% |
| `GEMV` | `npu2-GEMV-M_2048-K_8192-num_aie_columns_8-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 3.16 µs | 2.28 µs | ⚪ -27.62% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 1.41 µs | 16.70 µs | ⚪ +1082.02% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 6.08 µs | 8.33 µs | ⚪ +36.92% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 2.71 µs | 4.05 µs | ⚪ +49.64% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 2.18 µs | 3.66 µs | ⚪ +67.64% |
| `Limbs` | `npu2-Limbs-rows_4096-line_320-num_aie_columns_8` | `Latency MAD` | 5.04 µs | 6.19 µs | ⚪ +22.74% |
| `Log` | `npu2-Log-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 2.75 µs | 9.24 µs | ⚪ +235.90% |
| `MHA` | `npu2-MHA-num_heads_1-seq_len_16384-num_pipelines_8` | `Latency MAD` | 25.59 µs | 66.93 µs | ⚪ +161.53% |
| `MHA` | `npu2-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_8` | `Latency MAD` | 123.20 µs | 108.21 µs | ⚪ -12.17% |
| `Magnitude` | `npu2-Magnitude-rows_4096-width_640-num_aie_columns_8` | `Latency MAD` | 4.00 µs | 2.39 µs | ⚪ -40.11% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency` | 95.32 µs | 89.92 µs | 🟢 -5.67% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 2.45 µs | 2.58 µs | ⚪ +5.31% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 6.99 µs | 1.91 µs | ⚪ -72.67% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 3.54 µs | 3.14 µs | ⚪ -11.46% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 5.55 µs | 2.65 µs | ⚪ -52.20% |
| `ReLU` | `npu2-ReLU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 4.65 µs | 2.94 µs | ⚪ -36.81% |
| `Resample` | `npu2-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 66.02 µs | 20.32 µs | ⚪ -69.22% |
| `ResampleTaps` | `npu2-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 3.54 µs | 2.63 µs | ⚪ -25.77% |
| `RoPE` | `npu2-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 2.53 µs | 4.86 µs | ⚪ +91.85% |
| `RowwiseAdd` | `npu2-RowwiseAdd-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 2.97 µs | 1.88 µs | ⚪ -36.49% |
| `RowwiseMul` | `npu2-RowwiseMul-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 8.27 µs | 7.65 µs | ⚪ -7.45% |
| `SelectiveScan` | `npu2-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 8.21 µs | 9.73 µs | ⚪ +18.53% |
| `SiLU` | `npu2-SiLU-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 5.97 µs | 5.03 µs | ⚪ -15.77% |
| `Sigmoid` | `npu2-Sigmoid-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 5.22 µs | 4.46 µs | ⚪ -14.50% |
| `Softmax` | `npu2-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 4.41 µs | 1.45 µs | ⚪ -67.18% |
| `Tanh` | `npu2-Tanh-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.30 µs | 5.64 µs | ⚪ +71.12% |
| `flm.DequantBFP` | `npu2-flm.DequantBFP-K_6144-N_1536` | `Latency MAD` | 12.22 µs | 11.36 µs | ⚪ -7.01% |
| `flm.LMHead` | `npu2-flm.LMHead-dim_1536-vocab_262144-softcap_30.0` | `Latency MAD` | 39.73 µs | 22.66 µs | ⚪ -42.97% |
| `flm/gemm` | `M_1024-K_1536-N_6144-epilogue_none` | `Latency MAD` | 0.98 µs | 1.58 µs | ⚪ +61.15% |
| `flm/gemm` | `npu2-M_1024-K_1536-N_6144-epilogue_none-rounding_conv_even` | `Latency MAD` | 4.56 µs | 3.61 µs | ⚪ -20.89% |
| `flm/gemm` | `npu2-M_1024-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 4.03 µs | 16.11 µs | ⚪ +299.84% |
| `flm/gemm` | `npu2-M_2048-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 9.75 µs | 4.52 µs | ⚪ -53.65% |
| `flm/layer` | `gemma4_e2b-global-700` | `Latency MAD` | 14.96 µs | 4.40 µs | ⚪ -70.61% |
| `flm/layer` | `gemma4_e2b-swa-700` | `Latency MAD` | 9.47 µs | 15.81 µs | ⚪ +66.99% |
| `flm/prefill_attn` | `kind_attn-L_begin_0-L_end_512-max_l_1024-num_kv_heads_1` | `Latency MAD` | 7.14 µs | 9.59 µs | ⚪ +34.22% |
| `flm/prefill_attn` | `kind_swa-L_begin_512-L_end_1024-max_l_2048-num_kv_heads_1` | `Latency MAD` | 5.63 µs | 1.67 µs | ⚪ -70.26% |
| `mha_prefill_lxl` | `separate-core-causal-defaults` | `Latency MAD` | 46.67 µs | 100.83 µs | ⚪ +116.02% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 337.98 µs | 114.48 µs | ⚪ -66.13% |
| `mha_prefill_lxl` | `separate-core-unmasked-defaults` | `Latency MAD` | 22.48 µs | 70.58 µs | ⚪ +213.92% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 22.51 µs | 291.08 µs | ⚪ +1192.99% |
| `mha_prefill_lxl` | `separate-projected-causal-defaults` | `Latency MAD` | 91.12 µs | 31.22 µs | ⚪ -65.74% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 78.07 µs | 132.25 µs | ⚪ +69.40% |
| `mha_prefill_lxl` | `separate-projected-unmasked-defaults` | `Latency MAD` | 36.10 µs | 75.08 µs | ⚪ +107.98% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 101.04 µs | 80.08 µs | ⚪ -20.74% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency` | 4207.91 µs | 4995.24 µs | 🔴 +18.71% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency MAD` | 2.64 µs | 1.19 µs | ⚪ -54.82% |
| `mha_prefill_lxl` | `single-core-causal-profile` | `Latency MAD` | 71.53 µs | 4.77 µs | ⚪ -93.33% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency MAD` | 5.17 µs | 6.31 µs | ⚪ +22.09% |
| `mha_prefill_lxl` | `single-projected-causal-defaults` | `Latency MAD` | 699.35 µs | 20.33 µs | ⚪ -97.09% |
| `mha_prefill_lxl` | `single-projected-causal-profile` | `Latency MAD` | 8.11 µs | 6.15 µs | ⚪ -24.21% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency` | 5593.62 µs | 5993.78 µs | 🔴 +7.15% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency MAD` | 6.00 µs | 4.06 µs | ⚪ -32.25% |
| `mha_prefill_lxl` | `single-projected-unmasked-profile` | `Latency MAD` | 7.17 µs | 14.00 µs | ⚪ +95.13% |

