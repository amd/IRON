# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu2-AXPY-size_8388608-num_aie_columns_8-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 8.51 µs | 11.94 µs | ⚪ +40.39% |
| `Clamp` | `npu2-Clamp-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 12.01 µs | 7.12 µs | ⚪ -40.67% |
| `Copy` | `npu2-Copy-bench_flat_4mi` | `Latency MAD` | 2.81 µs | 8.89 µs | ⚪ +216.22% |
| `DepthwiseConv1d` | `npu2-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_8` | `Latency MAD` | 1.34 µs | 4.66 µs | ⚪ +246.78% |
| `ElementwiseAdd` | `npu2-ElementwiseAdd-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 8.59 µs | 6.75 µs | ⚪ -21.45% |
| `ElementwiseMul` | `npu2-ElementwiseMul-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 7.63 µs | 8.93 µs | ⚪ +16.93% |
| `Emit` | `npu2-Emit-eight_carried` | `Latency MAD` | 3.15 µs | 5.30 µs | ⚪ +68.48% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Bandwidth` | 9.99 GB/s | 10.66 GB/s | 🟢 +6.73% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Latency` | 3465.44 µs | 3246.91 µs | 🟢 -6.31% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Latency MAD` | 10.29 µs | 13.93 µs | ⚪ +35.30% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Throughput` | 5577.18 GOP/s | 5952.55 GOP/s | 🟢 +6.73% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 63.94 µs | 7.95 µs | ⚪ -87.57% |
| `GEMV` | `npu2-GEMV-M_1536-K_12288-num_aie_columns_8-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 15.44 µs | 1.16 µs | ⚪ -92.51% |
| `GEMV` | `npu2-GEMV-M_2048-K_8192-num_aie_columns_8-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 10.75 µs | 2.32 µs | ⚪ -78.42% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 10.80 µs | 1.29 µs | ⚪ -88.03% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 10.38 µs | 6.06 µs | ⚪ -41.63% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 4.52 µs | 3.36 µs | ⚪ -25.71% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 2.32 µs | 1.03 µs | ⚪ -55.60% |
| `Limbs` | `npu2-Limbs-rows_4096-line_320-num_aie_columns_8` | `Latency MAD` | 9.62 µs | 6.07 µs | ⚪ -36.97% |
| `Log` | `npu2-Log-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 14.32 µs | 25.84 µs | ⚪ +80.52% |
| `MHA` | `npu2-MHA-num_heads_1-seq_len_16384-num_pipelines_8` | `Latency MAD` | 52.75 µs | 111.51 µs | ⚪ +111.39% |
| `MHA` | `npu2-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_8` | `Latency MAD` | 88.17 µs | 48.99 µs | ⚪ -44.44% |
| `Magnitude` | `npu2-Magnitude-rows_4096-width_640-num_aie_columns_8` | `Latency MAD` | 1.27 µs | 4.65 µs | ⚪ +265.45% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Bandwidth` | 0.18 GB/s | 0.17 GB/s | 🔴 -6.56% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency` | 90.21 µs | 96.54 µs | 🔴 +7.02% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 1.25 µs | 1.40 µs | ⚪ +12.46% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 1.75 µs | 1.59 µs | ⚪ -9.38% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 4.21 µs | 3.16 µs | ⚪ -24.88% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 5.85 µs | 9.53 µs | ⚪ +62.93% |
| `ReLU` | `npu2-ReLU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.64 µs | 2.99 µs | ⚪ -18.03% |
| `Resample` | `npu2-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 15.06 µs | 16.29 µs | ⚪ +8.16% |
| `ResampleTaps` | `npu2-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 0.85 µs | 21.70 µs | ⚪ +2447.97% |
| `RoPE` | `npu2-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 2.61 µs | 1.64 µs | ⚪ -37.20% |
| `RowwiseAdd` | `npu2-RowwiseAdd-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 3.79 µs | 10.73 µs | ⚪ +182.94% |
| `RowwiseMul` | `npu2-RowwiseMul-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 4.39 µs | 8.30 µs | ⚪ +89.16% |
| `Sample` | `npu2-Sample-llama` | `Latency MAD` | 4.03 µs | 0.72 µs | ⚪ -82.23% |
| `SelectiveScan` | `npu2-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 13.09 µs | 14.06 µs | ⚪ +7.47% |
| `SiLU` | `npu2-SiLU-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 4.93 µs | 5.97 µs | ⚪ +21.03% |
| `Sigmoid` | `npu2-Sigmoid-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 4.31 µs | 1.93 µs | ⚪ -55.29% |
| `Softmax` | `npu2-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 1.12 µs | 0.81 µs | ⚪ -27.34% |
| `Tanh` | `npu2-Tanh-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 1.38 µs | 3.52 µs | ⚪ +155.68% |
| `flm.DequantBFP` | `npu2-flm.DequantBFP-K_6144-N_1536` | `Latency MAD` | 3.70 µs | 2.81 µs | ⚪ -24.00% |
| `flm.LMHead` | `npu2-flm.LMHead-dim_1536-vocab_262144-softcap_30.0` | `Latency MAD` | 37.98 µs | 22.56 µs | ⚪ -40.60% |
| `flm/gemm` | `M_1024-K_1536-N_6144-epilogue_none` | `Latency MAD` | 2.05 µs | 19.91 µs | ⚪ +869.45% |
| `flm/gemm` | `npu2-M_1024-K_1536-N_6144-epilogue_none-rounding_conv_even` | `Latency MAD` | 2.20 µs | 6.15 µs | ⚪ +179.47% |
| `flm/gemm` | `npu2-M_1024-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 3.78 µs | 4.41 µs | ⚪ +16.82% |
| `flm/gemm` | `npu2-M_2048-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 10.92 µs | 8.13 µs | ⚪ -25.59% |
| `flm/layer` | `gemma4_e2b-global-700` | `Latency MAD` | 3.73 µs | 12.63 µs | ⚪ +238.44% |
| `flm/layer` | `gemma4_e2b-swa-700` | `Latency MAD` | 10.18 µs | 2.15 µs | ⚪ -78.84% |
| `flm/prefill_attn` | `kind_attn-L_begin_0-L_end_512-max_l_1024-num_kv_heads_1` | `Latency MAD` | 5.08 µs | 10.70 µs | ⚪ +110.55% |
| `flm/prefill_attn` | `kind_swa-L_begin_512-L_end_1024-max_l_2048-num_kv_heads_1` | `Latency MAD` | 7.28 µs | 6.50 µs | ⚪ -10.72% |
| `mha_prefill_lxl` | `separate-core-causal-defaults` | `Latency MAD` | 38.20 µs | 41.64 µs | ⚪ +9.01% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 52.88 µs | 173.88 µs | ⚪ +228.81% |
| `mha_prefill_lxl` | `separate-core-unmasked-defaults` | `Latency MAD` | 210.01 µs | 156.12 µs | ⚪ -25.66% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 46.82 µs | 37.22 µs | ⚪ -20.51% |
| `mha_prefill_lxl` | `separate-projected-causal-defaults` | `Latency MAD` | 112.72 µs | 36.67 µs | ⚪ -67.47% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 226.72 µs | 30.07 µs | ⚪ -86.74% |
| `mha_prefill_lxl` | `separate-projected-unmasked-defaults` | `Latency MAD` | 47.91 µs | 376.18 µs | ⚪ +685.17% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 29.60 µs | 291.08 µs | ⚪ +883.36% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency` | 4237.64 µs | 5583.30 µs | 🔴 +31.76% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency MAD` | 27.65 µs | 412.36 µs | ⚪ +1391.14% |
| `mha_prefill_lxl` | `single-core-causal-profile` | `Latency MAD` | 7.28 µs | 3.13 µs | ⚪ -57.04% |
| `mha_prefill_lxl` | `single-core-unmasked-defaults` | `Latency MAD` | 448.34 µs | 354.80 µs | ⚪ -20.87% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency MAD` | 5.64 µs | 6.23 µs | ⚪ +10.41% |
| `mha_prefill_lxl` | `single-projected-causal-defaults` | `Latency MAD` | 8.77 µs | 508.16 µs | ⚪ +5693.67% |
| `mha_prefill_lxl` | `single-projected-causal-profile` | `Latency MAD` | 13.37 µs | 8.92 µs | ⚪ -33.34% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency MAD` | 4.94 µs | 5.88 µs | ⚪ +19.03% |
| `mha_prefill_lxl` | `single-projected-unmasked-profile` | `Latency MAD` | 210.61 µs | 585.95 µs | ⚪ +178.22% |

