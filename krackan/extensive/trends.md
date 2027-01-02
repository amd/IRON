# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu2-AXPY-size_8388608-num_aie_columns_8-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 21.47 µs | 1.95 µs | ⚪ -90.90% |
| `Clamp` | `npu2-Clamp-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 3.87 µs | 3.66 µs | ⚪ -5.42% |
| `Copy` | `npu2-Copy-bench_flat_4mi` | `Latency MAD` | 4.05 µs | 2.45 µs | ⚪ -39.36% |
| `DepthwiseConv1d` | `npu2-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_8` | `Latency MAD` | 2.63 µs | 6.26 µs | ⚪ +138.55% |
| `ElementwiseAdd` | `npu2-ElementwiseAdd-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 6.36 µs | 2.81 µs | ⚪ -55.79% |
| `ElementwiseMul` | `npu2-ElementwiseMul-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 9.54 µs | 13.13 µs | ⚪ +37.65% |
| `Emit` | `npu2-Emit-eight_carried` | `Latency MAD` | 2.22 µs | 0.81 µs | ⚪ -63.67% |
| `GELU` | `npu2-GELU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.42 µs | 4.31 µs | ⚪ +26.06% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Bandwidth` | 10.45 GB/s | 11.69 GB/s | 🟢 +11.82% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Latency` | 3310.29 µs | 2960.39 µs | 🟢 -10.57% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Latency MAD` | 9.50 µs | 31.86 µs | ⚪ +235.39% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Throughput` | 5838.57 GOP/s | 6528.66 GOP/s | 🟢 +11.82% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 4.59 µs | 15.68 µs | ⚪ +241.69% |
| `GEMV` | `npu2-GEMV-M_1536-K_12288-num_aie_columns_8-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 1.86 µs | 2.48 µs | ⚪ +32.78% |
| `GEMV` | `npu2-GEMV-M_2048-K_8192-num_aie_columns_8-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 8.23 µs | 1.90 µs | ⚪ -76.86% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 5.03 µs | 2.06 µs | ⚪ -59.10% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 4.18 µs | 11.19 µs | ⚪ +167.74% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 3.59 µs | 5.89 µs | ⚪ +64.01% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 7.60 µs | 1.58 µs | ⚪ -79.16% |
| `Limbs` | `npu2-Limbs-rows_4096-line_320-num_aie_columns_8` | `Latency MAD` | 7.84 µs | 6.61 µs | ⚪ -15.66% |
| `Log` | `npu2-Log-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 31.81 µs | 28.38 µs | ⚪ -10.77% |
| `MHA` | `npu2-MHA-num_heads_1-seq_len_16384-num_pipelines_8` | `Latency MAD` | 69.69 µs | 96.09 µs | ⚪ +37.87% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Bandwidth` | 0.17 GB/s | 0.18 GB/s | 🟢 +9.30% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency` | 97.83 µs | 89.50 µs | 🟢 -8.51% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 2.83 µs | 2.01 µs | ⚪ -28.83% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 3.27 µs | 2.80 µs | ⚪ -14.42% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 4.01 µs | 6.91 µs | ⚪ +72.50% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 2.10 µs | 4.66 µs | ⚪ +121.62% |
| `ReLU` | `npu2-ReLU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 1.83 µs | 3.73 µs | ⚪ +103.83% |
| `Resample` | `npu2-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 11.52 µs | 8.24 µs | ⚪ -28.52% |
| `ResampleTaps` | `npu2-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 2.73 µs | 7.31 µs | ⚪ +168.17% |
| `RoPE` | `npu2-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 2.16 µs | 3.54 µs | ⚪ +64.39% |
| `RowwiseAdd` | `npu2-RowwiseAdd-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 6.05 µs | 1.67 µs | ⚪ -72.35% |
| `RowwiseMul` | `npu2-RowwiseMul-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 5.07 µs | 2.23 µs | ⚪ -56.07% |
| `Sample` | `npu2-Sample-llama` | `Latency MAD` | 1.33 µs | 2.65 µs | ⚪ +99.62% |
| `SelectiveScan` | `npu2-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 9.19 µs | 7.38 µs | ⚪ -19.67% |
| `SiLU` | `npu2-SiLU-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 7.13 µs | 2.48 µs | ⚪ -65.23% |
| `Sigmoid` | `npu2-Sigmoid-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 4.05 µs | 4.95 µs | ⚪ +22.39% |
| `Softmax` | `npu2-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 2.19 µs | 1.70 µs | ⚪ -22.45% |
| `Tanh` | `npu2-Tanh-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 4.65 µs | 1.26 µs | ⚪ -72.95% |
| `flm.DequantBFP` | `npu2-flm.DequantBFP-K_6144-N_1536` | `Latency MAD` | 9.61 µs | 5.98 µs | ⚪ -37.79% |
| `flm.LMHead` | `npu2-flm.LMHead-dim_1536-vocab_262144-softcap_30.0` | `Latency MAD` | 18.77 µs | 30.32 µs | ⚪ +61.59% |
| `flm/gemm` | `M_1024-K_1536-N_6144-epilogue_none` | `Latency MAD` | 1.48 µs | 0.61 µs | ⚪ -58.82% |
| `flm/gemm` | `npu2-M_1024-K_1536-N_6144-epilogue_none-rounding_conv_even` | `Latency MAD` | 5.69 µs | 4.06 µs | ⚪ -28.55% |
| `flm/gemm` | `npu2-M_1024-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 4.80 µs | 5.69 µs | ⚪ +18.36% |
| `flm/gemm` | `npu2-M_2048-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 8.42 µs | 10.87 µs | ⚪ +29.08% |
| `flm/layer` | `gemma4_e2b-global-700` | `Latency MAD` | 12.22 µs | 9.34 µs | ⚪ -23.61% |
| `flm/prefill_attn` | `kind_attn-L_begin_0-L_end_512-max_l_1024-num_kv_heads_1` | `Latency MAD` | 10.34 µs | 11.37 µs | ⚪ +9.88% |
| `flm/prefill_attn` | `kind_swa-L_begin_512-L_end_1024-max_l_2048-num_kv_heads_1` | `Latency MAD` | 6.42 µs | 8.14 µs | ⚪ +26.74% |
| `mha_prefill_lxl` | `separate-core-causal-defaults` | `Latency MAD` | 57.47 µs | 29.85 µs | ⚪ -48.07% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 30.99 µs | 108.08 µs | ⚪ +248.79% |
| `mha_prefill_lxl` | `separate-core-unmasked-defaults` | `Latency MAD` | 163.27 µs | 33.69 µs | ⚪ -79.36% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 37.89 µs | 28.21 µs | ⚪ -25.54% |
| `mha_prefill_lxl` | `separate-projected-causal-defaults` | `Latency MAD` | 20.91 µs | 52.63 µs | ⚪ +151.71% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 37.41 µs | 506.96 µs | ⚪ +1255.16% |
| `mha_prefill_lxl` | `separate-projected-unmasked-defaults` | `Latency MAD` | 26.11 µs | 70.92 µs | ⚪ +171.60% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 26.11 µs | 59.88 µs | ⚪ +129.30% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency MAD` | 2.73 µs | 2.14 µs | ⚪ -21.50% |
| `mha_prefill_lxl` | `single-core-causal-profile` | `Latency MAD` | 4.04 µs | 3.63 µs | ⚪ -10.13% |
| `mha_prefill_lxl` | `single-core-unmasked-defaults` | `Latency` | 3970.97 µs | 3529.86 µs | 🟢 -11.11% |
| `mha_prefill_lxl` | `single-core-unmasked-defaults` | `Latency MAD` | 171.16 µs | 1.39 µs | ⚪ -99.19% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency MAD` | 5.41 µs | 4.51 µs | ⚪ -16.74% |
| `mha_prefill_lxl` | `single-projected-causal-defaults` | `Latency MAD` | 644.47 µs | 3.87 µs | ⚪ -99.40% |
| `mha_prefill_lxl` | `single-projected-causal-profile` | `Latency MAD` | 6.22 µs | 8.80 µs | ⚪ +41.48% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency` | 5992.39 µs | 4685.38 µs | 🟢 -21.81% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency MAD` | 6.62 µs | 3.52 µs | ⚪ -46.88% |
| `mha_prefill_lxl` | `single-projected-unmasked-profile` | `Latency MAD` | 61.39 µs | 4.22 µs | ⚪ -93.13% |

