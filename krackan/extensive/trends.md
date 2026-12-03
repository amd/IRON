# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu2-AXPY-size_8388608-num_aie_columns_8-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 7.94 µs | 2.78 µs | ⚪ -64.96% |
| `Clamp` | `npu2-Clamp-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 5.80 µs | 5.08 µs | ⚪ -12.35% |
| `Copy` | `npu2-Copy-bench_flat_4mi` | `Latency MAD` | 3.88 µs | 2.95 µs | ⚪ -24.04% |
| `DepthwiseConv1d` | `npu2-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_8` | `Latency MAD` | 1.50 µs | 4.43 µs | ⚪ +195.07% |
| `ElementwiseAdd` | `npu2-ElementwiseAdd-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 7.61 µs | 2.54 µs | ⚪ -66.56% |
| `ElementwiseMul` | `npu2-ElementwiseMul-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 1.51 µs | 3.72 µs | ⚪ +146.03% |
| `Emit` | `npu2-Emit-eight_carried` | `Latency MAD` | 6.51 µs | 3.24 µs | ⚪ -50.22% |
| `GELU` | `npu2-GELU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 1.90 µs | 2.66 µs | ⚪ +39.44% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Latency MAD` | 102.08 µs | 225.63 µs | ⚪ +121.02% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 15.61 µs | 10.24 µs | ⚪ -34.39% |
| `GEMV` | `npu2-GEMV-M_1536-K_12288-num_aie_columns_8-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 14.49 µs | 2.73 µs | ⚪ -81.19% |
| `GEMV` | `npu2-GEMV-M_2048-K_8192-num_aie_columns_8-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 14.61 µs | 1.80 µs | ⚪ -87.69% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 12.55 µs | 16.38 µs | ⚪ +30.45% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 4.42 µs | 7.13 µs | ⚪ +61.16% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 1.70 µs | 6.02 µs | ⚪ +254.30% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 4.94 µs | 1.98 µs | ⚪ -59.90% |
| `Limbs` | `npu2-Limbs-rows_4096-line_320-num_aie_columns_8` | `Latency MAD` | 14.42 µs | 8.32 µs | ⚪ -42.30% |
| `Log` | `npu2-Log-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 25.65 µs | 7.08 µs | ⚪ -72.40% |
| `MHA` | `npu2-MHA-num_heads_1-seq_len_16384-num_pipelines_8` | `Latency MAD` | 79.42 µs | 35.69 µs | ⚪ -55.06% |
| `MHA` | `npu2-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_8` | `Latency MAD` | 111.91 µs | 118.91 µs | ⚪ +6.26% |
| `Magnitude` | `npu2-Magnitude-rows_4096-width_640-num_aie_columns_8` | `Latency MAD` | 0.95 µs | 1.10 µs | ⚪ +15.89% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 2.44 µs | 6.18 µs | ⚪ +153.06% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Bandwidth` | 0.69 GB/s | 0.65 GB/s | 🔴 -5.59% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency` | 74.36 µs | 78.76 µs | 🔴 +5.92% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 1.15 µs | 1.99 µs | ⚪ +73.17% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 3.26 µs | 3.57 µs | ⚪ +9.55% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 2.48 µs | 2.29 µs | ⚪ -7.52% |
| `ReLU` | `npu2-ReLU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 2.31 µs | 11.29 µs | ⚪ +388.89% |
| `Resample` | `npu2-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 24.04 µs | 35.68 µs | ⚪ +48.46% |
| `ResampleTaps` | `npu2-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 9.36 µs | 22.51 µs | ⚪ +140.39% |
| `RoPE` | `npu2-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 0.84 µs | 2.37 µs | ⚪ +183.32% |
| `RowwiseAdd` | `npu2-RowwiseAdd-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 2.03 µs | 6.76 µs | ⚪ +233.10% |
| `RowwiseMul` | `npu2-RowwiseMul-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 7.02 µs | 10.12 µs | ⚪ +44.19% |
| `Sample` | `npu2-Sample-llama` | `Latency MAD` | 1.41 µs | 2.26 µs | ⚪ +60.26% |
| `SelectiveScan` | `npu2-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 5.49 µs | 15.68 µs | ⚪ +185.58% |
| `SiLU` | `npu2-SiLU-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 3.45 µs | 5.16 µs | ⚪ +49.83% |
| `Sigmoid` | `npu2-Sigmoid-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 1.57 µs | 4.51 µs | ⚪ +187.85% |
| `Softmax` | `npu2-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 2.09 µs | 2.28 µs | ⚪ +9.07% |
| `Tanh` | `npu2-Tanh-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.39 µs | 3.97 µs | ⚪ +17.30% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Bandwidth` | 5.00 GB/s | 4.74 GB/s | 🔴 -5.25% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Latency` | 419.22 µs | 442.45 µs | 🔴 +5.54% |
| `flm.DequantBFP` | `npu2-flm.DequantBFP-K_6144-N_1536` | `Latency MAD` | 3.66 µs | 12.22 µs | ⚪ +233.66% |
| `flm.LMHead` | `npu2-flm.LMHead-dim_1536-vocab_262144-softcap_30.0` | `Latency MAD` | 26.11 µs | 24.59 µs | ⚪ -5.81% |
| `flm/gemm` | `M_1024-K_1536-N_6144-epilogue_none` | `Latency MAD` | 1.45 µs | 2.64 µs | ⚪ +82.11% |
| `flm/gemm` | `npu2-M_1024-K_1536-N_6144-epilogue_none-rounding_conv_even` | `Latency MAD` | 5.40 µs | 3.74 µs | ⚪ -30.72% |
| `flm/gemm` | `npu2-M_1024-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 6.76 µs | 4.19 µs | ⚪ -38.02% |
| `flm/gemm` | `npu2-M_2048-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 10.40 µs | 19.04 µs | ⚪ +82.96% |
| `flm/layer` | `gemma4_e2b-global-700` | `Latency MAD` | 11.17 µs | 13.66 µs | ⚪ +22.30% |
| `flm/layer` | `gemma4_e2b-swa-700` | `Latency MAD` | 16.25 µs | 10.87 µs | ⚪ -33.14% |
| `flm/prefill_attn` | `kind_attn-L_begin_0-L_end_512-max_l_1024-num_kv_heads_1` | `Latency MAD` | 2.35 µs | 16.39 µs | ⚪ +597.42% |
| `flm/prefill_attn` | `kind_swa-L_begin_512-L_end_1024-max_l_2048-num_kv_heads_1` | `Latency MAD` | 10.14 µs | 6.49 µs | ⚪ -35.96% |
| `mha_prefill_lxl` | `separate-core-causal-defaults` | `Latency MAD` | 25.88 µs | 71.26 µs | ⚪ +175.36% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 45.58 µs | 116.43 µs | ⚪ +155.45% |
| `mha_prefill_lxl` | `separate-core-unmasked-defaults` | `Latency MAD` | 104.77 µs | 47.47 µs | ⚪ -54.70% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 23.10 µs | 56.48 µs | ⚪ +144.52% |
| `mha_prefill_lxl` | `separate-projected-causal-defaults` | `Latency MAD` | 132.45 µs | 61.00 µs | ⚪ -53.94% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 50.23 µs | 36.55 µs | ⚪ -27.23% |
| `mha_prefill_lxl` | `separate-projected-unmasked-defaults` | `Latency MAD` | 43.87 µs | 107.84 µs | ⚪ +145.81% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 47.09 µs | 35.43 µs | ⚪ -24.76% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency MAD` | 2.74 µs | 882.77 µs | ⚪ +32176.93% |
| `mha_prefill_lxl` | `single-core-causal-profile` | `Latency` | 5214.74 µs | 6575.89 µs | 🔴 +26.10% |
| `mha_prefill_lxl` | `single-core-causal-profile` | `Latency MAD` | 6.82 µs | 424.94 µs | ⚪ +6128.10% |
| `mha_prefill_lxl` | `single-core-unmasked-defaults` | `Latency` | 3533.27 µs | 4458.45 µs | 🔴 +26.18% |
| `mha_prefill_lxl` | `single-core-unmasked-defaults` | `Latency MAD` | 2.08 µs | 3.34 µs | ⚪ +60.29% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency` | 4678.43 µs | 5995.92 µs | 🔴 +28.16% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency MAD` | 2.92 µs | 3.84 µs | ⚪ +31.55% |
| `mha_prefill_lxl` | `single-projected-causal-defaults` | `Latency` | 5403.82 µs | 6322.16 µs | 🔴 +16.99% |
| `mha_prefill_lxl` | `single-projected-causal-defaults` | `Latency MAD` | 7.15 µs | 6.22 µs | ⚪ -13.02% |
| `mha_prefill_lxl` | `single-projected-causal-profile` | `Latency MAD` | 30.48 µs | 14.24 µs | ⚪ -53.27% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency` | 5441.15 µs | 5992.13 µs | 🔴 +10.13% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency MAD` | 153.77 µs | 7.32 µs | ⚪ -95.24% |
| `mha_prefill_lxl` | `single-projected-unmasked-profile` | `Latency MAD` | 6.81 µs | 22.29 µs | ⚪ +227.44% |

