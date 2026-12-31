# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu2-AXPY-size_8388608-num_aie_columns_8-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 8.74 µs | 12.42 µs | ⚪ +42.19% |
| `Clamp` | `npu2-Clamp-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 7.50 µs | 6.37 µs | ⚪ -15.10% |
| `Copy` | `npu2-Copy-bench_flat_4mi` | `Latency MAD` | 6.63 µs | 2.21 µs | ⚪ -66.59% |
| `DepthwiseConv1d` | `npu2-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_8` | `Latency MAD` | 8.19 µs | 1.89 µs | ⚪ -76.94% |
| `ElementwiseAdd` | `npu2-ElementwiseAdd-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 2.90 µs | 7.62 µs | ⚪ +163.32% |
| `ElementwiseMul` | `npu2-ElementwiseMul-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 2.40 µs | 7.95 µs | ⚪ +231.34% |
| `Emit` | `npu2-Emit-eight_carried` | `Latency MAD` | 10.80 µs | 3.00 µs | ⚪ -72.21% |
| `GELU` | `npu2-GELU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 4.61 µs | 1.52 µs | ⚪ -66.95% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Latency MAD` | 417.88 µs | 9.12 µs | ⚪ -97.82% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Bandwidth` | 7.74 GB/s | 8.71 GB/s | 🟢 +12.64% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency` | 3252.86 µs | 2887.93 µs | 🟢 -11.22% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 24.70 µs | 11.15 µs | ⚪ -54.86% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Throughput` | 5281.46 GOP/s | 5948.86 GOP/s | 🟢 +12.64% |
| `GEMV` | `npu2-GEMV-M_1536-K_12288-num_aie_columns_8-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 14.28 µs | 13.30 µs | ⚪ -6.91% |
| `GEMV` | `npu2-GEMV-M_2048-K_8192-num_aie_columns_8-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 8.78 µs | 18.00 µs | ⚪ +104.96% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 3.04 µs | 16.18 µs | ⚪ +432.88% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 7.55 µs | 3.91 µs | ⚪ -48.28% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 3.42 µs | 6.30 µs | ⚪ +84.17% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 2.43 µs | 2.24 µs | ⚪ -8.01% |
| `Limbs` | `npu2-Limbs-rows_4096-line_320-num_aie_columns_8` | `Latency MAD` | 9.00 µs | 7.86 µs | ⚪ -12.64% |
| `Log` | `npu2-Log-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 19.73 µs | 3.84 µs | ⚪ -80.55% |
| `MHA` | `npu2-MHA-num_heads_1-seq_len_16384-num_pipelines_8` | `Latency MAD` | 39.72 µs | 37.65 µs | ⚪ -5.22% |
| `MHA` | `npu2-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_8` | `Latency MAD` | 80.87 µs | 116.57 µs | ⚪ +44.15% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Bandwidth` | 0.80 GB/s | 0.65 GB/s | 🔴 -19.37% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency` | 63.99 µs | 79.36 µs | 🔴 +24.03% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 1.19 µs | 3.04 µs | ⚪ +154.66% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 14.25 µs | 5.20 µs | ⚪ -63.48% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.82 µs | 2.31 µs | ⚪ -39.59% |
| `ReLU` | `npu2-ReLU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.82 µs | 3.40 µs | ⚪ -11.05% |
| `Resample` | `npu2-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 38.51 µs | 16.47 µs | ⚪ -57.22% |
| `ResampleTaps` | `npu2-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 23.80 µs | 20.27 µs | ⚪ -14.84% |
| `RoPE` | `npu2-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 1.80 µs | 2.31 µs | ⚪ +28.70% |
| `RowwiseAdd` | `npu2-RowwiseAdd-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 7.04 µs | 9.31 µs | ⚪ +32.32% |
| `RowwiseMul` | `npu2-RowwiseMul-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 5.46 µs | 2.66 µs | ⚪ -51.25% |
| `Sample` | `npu2-Sample-llama` | `Latency MAD` | 1.63 µs | 1.07 µs | ⚪ -34.48% |
| `SiLU` | `npu2-SiLU-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 5.19 µs | 4.59 µs | ⚪ -11.49% |
| `Sigmoid` | `npu2-Sigmoid-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 2.12 µs | 3.14 µs | ⚪ +47.85% |
| `Softmax` | `npu2-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 1.24 µs | 2.15 µs | ⚪ +73.33% |
| `Tanh` | `npu2-Tanh-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 5.12 µs | 8.26 µs | ⚪ +61.37% |
| `flm.DequantBFP` | `npu2-flm.DequantBFP-K_6144-N_1536` | `Latency MAD` | 9.25 µs | 13.14 µs | ⚪ +42.08% |
| `flm.LMHead` | `npu2-flm.LMHead-dim_1536-vocab_262144-softcap_30.0` | `Latency MAD` | 32.58 µs | 14.34 µs | ⚪ -56.00% |
| `flm/gemm` | `M_1024-K_1536-N_6144-epilogue_none` | `Latency MAD` | 0.79 µs | 8.82 µs | ⚪ +1021.04% |
| `flm/gemm` | `npu2-M_1024-K_1536-N_6144-epilogue_none-rounding_conv_even` | `Latency MAD` | 2.04 µs | 5.14 µs | ⚪ +151.59% |
| `flm/gemm` | `npu2-M_1024-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 3.84 µs | 7.97 µs | ⚪ +107.71% |
| `flm/gemm` | `npu2-M_2048-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 6.70 µs | 24.85 µs | ⚪ +270.77% |
| `flm/layer` | `gemma4_e2b-global-700` | `Latency MAD` | 10.51 µs | 6.62 µs | ⚪ -37.01% |
| `flm/layer` | `gemma4_e2b-swa-700` | `Latency MAD` | 2.56 µs | 9.26 µs | ⚪ +260.92% |
| `flm/prefill_attn` | `kind_attn-L_begin_0-L_end_512-max_l_1024-num_kv_heads_1` | `Latency MAD` | 4.19 µs | 5.11 µs | ⚪ +21.87% |
| `flm/prefill_attn` | `kind_swa-L_begin_512-L_end_1024-max_l_2048-num_kv_heads_1` | `Latency MAD` | 6.30 µs | 4.00 µs | ⚪ -36.44% |
| `mha_prefill_lxl` | `separate-core-causal-defaults` | `Latency MAD` | 69.83 µs | 33.07 µs | ⚪ -52.64% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 33.31 µs | 21.82 µs | ⚪ -34.50% |
| `mha_prefill_lxl` | `separate-core-unmasked-defaults` | `Latency MAD` | 141.76 µs | 306.96 µs | ⚪ +116.52% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 43.04 µs | 61.66 µs | ⚪ +43.25% |
| `mha_prefill_lxl` | `separate-projected-causal-defaults` | `Latency MAD` | 118.28 µs | 33.45 µs | ⚪ -71.72% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 83.61 µs | 43.07 µs | ⚪ -48.49% |
| `mha_prefill_lxl` | `separate-projected-unmasked-defaults` | `Latency MAD` | 84.30 µs | 192.89 µs | ⚪ +128.83% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 48.15 µs | 16.17 µs | ⚪ -66.42% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency` | 4210.50 µs | 4995.30 µs | 🔴 +18.64% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency MAD` | 1.93 µs | 0.71 µs | ⚪ -63.23% |
| `mha_prefill_lxl` | `single-core-causal-profile` | `Latency MAD` | 3.69 µs | 3.50 µs | ⚪ -5.02% |
| `mha_prefill_lxl` | `single-core-unmasked-defaults` | `Latency` | 3586.16 µs | 4454.70 µs | 🔴 +24.22% |
| `mha_prefill_lxl` | `single-core-unmasked-defaults` | `Latency MAD` | 56.42 µs | 2.63 µs | ⚪ -95.35% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency MAD` | 3.11 µs | 5.05 µs | ⚪ +62.72% |
| `mha_prefill_lxl` | `single-projected-causal-defaults` | `Latency MAD` | 255.26 µs | 192.35 µs | ⚪ -24.65% |
| `mha_prefill_lxl` | `single-projected-causal-profile` | `Latency MAD` | 8.16 µs | 6.64 µs | ⚪ -18.61% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency` | 5587.32 µs | 5988.13 µs | 🔴 +7.17% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency MAD` | 4.41 µs | 11.26 µs | ⚪ +155.08% |
| `mha_prefill_lxl` | `single-projected-unmasked-profile` | `Latency MAD` | 4.31 µs | 174.15 µs | ⚪ +3942.51% |

