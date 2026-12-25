# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu2-AXPY-size_8388608-num_aie_columns_8-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 7.97 µs | 12.34 µs | ⚪ +54.89% |
| `Clamp` | `npu2-Clamp-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 3.62 µs | 4.75 µs | ⚪ +31.43% |
| `Copy` | `npu2-Copy-bench_flat_4mi` | `Latency MAD` | 3.58 µs | 1.81 µs | ⚪ -49.55% |
| `DepthwiseConv1d` | `npu2-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_8` | `Latency MAD` | 3.62 µs | 1.42 µs | ⚪ -60.80% |
| `ElementwiseAdd` | `npu2-ElementwiseAdd-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 6.48 µs | 2.77 µs | ⚪ -57.30% |
| `ElementwiseMul` | `npu2-ElementwiseMul-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 7.10 µs | 1.40 µs | ⚪ -80.31% |
| `Emit` | `npu2-Emit-eight_carried` | `Latency MAD` | 3.27 µs | 7.10 µs | ⚪ +117.03% |
| `GELU` | `npu2-GELU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 1.12 µs | 6.30 µs | ⚪ +460.94% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Latency MAD` | 7.82 µs | 639.31 µs | ⚪ +8075.78% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Bandwidth` | 6.84 GB/s | 8.28 GB/s | 🟢 +21.06% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency` | 3681.15 µs | 3040.67 µs | 🟢 -17.40% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 12.51 µs | 11.83 µs | ⚪ -5.49% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Throughput` | 4666.98 GOP/s | 5650.03 GOP/s | 🟢 +21.06% |
| `GEMV` | `npu2-GEMV-M_1536-K_12288-num_aie_columns_8-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 12.88 µs | 3.22 µs | ⚪ -74.99% |
| `GEMV` | `npu2-GEMV-M_2048-K_8192-num_aie_columns_8-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 14.47 µs | 1.70 µs | ⚪ -88.27% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 4.09 µs | 6.20 µs | ⚪ +51.57% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 4.94 µs | 2.31 µs | ⚪ -53.29% |
| `Limbs` | `npu2-Limbs-rows_4096-line_320-num_aie_columns_8` | `Latency MAD` | 9.15 µs | 3.93 µs | ⚪ -57.01% |
| `Log` | `npu2-Log-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 4.93 µs | 3.42 µs | ⚪ -30.76% |
| `MHA` | `npu2-MHA-num_heads_1-seq_len_16384-num_pipelines_8` | `Latency MAD` | 83.83 µs | 64.69 µs | ⚪ -22.83% |
| `MHA` | `npu2-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_8` | `Latency MAD` | 199.54 µs | 121.18 µs | ⚪ -39.27% |
| `Magnitude` | `npu2-Magnitude-rows_4096-width_640-num_aie_columns_8` | `Latency MAD` | 6.19 µs | 1.68 µs | ⚪ -72.79% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 11.63 µs | 1.82 µs | ⚪ -84.31% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 7.82 µs | 9.33 µs | ⚪ +19.29% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 2.34 µs | 3.82 µs | ⚪ +63.40% |
| `ReLU` | `npu2-ReLU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 2.07 µs | 4.54 µs | ⚪ +118.78% |
| `Resample` | `npu2-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 15.81 µs | 29.63 µs | ⚪ +87.44% |
| `ResampleTaps` | `npu2-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 1.94 µs | 1.10 µs | ⚪ -43.26% |
| `RoPE` | `npu2-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 16.42 µs | 1.90 µs | ⚪ -88.40% |
| `RowwiseAdd` | `npu2-RowwiseAdd-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 4.73 µs | 4.10 µs | ⚪ -13.33% |
| `RowwiseMul` | `npu2-RowwiseMul-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 3.43 µs | 9.02 µs | ⚪ +162.92% |
| `Sample` | `npu2-Sample-llama` | `Latency MAD` | 0.87 µs | 3.83 µs | ⚪ +339.13% |
| `SelectiveScan` | `npu2-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 9.71 µs | 8.85 µs | ⚪ -8.82% |
| `SiLU` | `npu2-SiLU-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 9.56 µs | 5.28 µs | ⚪ -44.77% |
| `Sigmoid` | `npu2-Sigmoid-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.61 µs | 11.18 µs | ⚪ +210.04% |
| `Softmax` | `npu2-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 2.91 µs | 1.23 µs | ⚪ -57.84% |
| `Tanh` | `npu2-Tanh-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 4.95 µs | 2.42 µs | ⚪ -51.00% |
| `flm.DequantBFP` | `npu2-flm.DequantBFP-K_6144-N_1536` | `Latency MAD` | 16.21 µs | 10.75 µs | ⚪ -33.68% |
| `flm.LMHead` | `npu2-flm.LMHead-dim_1536-vocab_262144-softcap_30.0` | `Latency MAD` | 16.56 µs | 30.43 µs | ⚪ +83.73% |
| `flm/gemm` | `npu2-M_1024-K_1536-N_6144-epilogue_none-rounding_conv_even` | `Latency MAD` | 3.78 µs | 2.59 µs | ⚪ -31.40% |
| `flm/gemm` | `npu2-M_1024-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 8.08 µs | 5.07 µs | ⚪ -37.22% |
| `flm/gemm` | `npu2-M_2048-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 9.75 µs | 18.04 µs | ⚪ +85.04% |
| `flm/layer` | `gemma4_e2b-global-700` | `Latency MAD` | 15.13 µs | 10.08 µs | ⚪ -33.40% |
| `flm/layer` | `gemma4_e2b-swa-700` | `Latency MAD` | 16.50 µs | 10.96 µs | ⚪ -33.59% |
| `flm/prefill_attn` | `kind_attn-L_begin_0-L_end_512-max_l_1024-num_kv_heads_1` | `Latency MAD` | 2.60 µs | 7.81 µs | ⚪ +200.44% |
| `flm/prefill_attn` | `kind_swa-L_begin_512-L_end_1024-max_l_2048-num_kv_heads_1` | `Latency MAD` | 5.89 µs | 6.94 µs | ⚪ +17.88% |
| `mha_prefill_lxl` | `separate-core-causal-defaults` | `Latency MAD` | 71.77 µs | 314.13 µs | ⚪ +337.72% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 24.95 µs | 102.30 µs | ⚪ +309.99% |
| `mha_prefill_lxl` | `separate-core-unmasked-defaults` | `Latency MAD` | 20.94 µs | 62.03 µs | ⚪ +196.25% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 47.75 µs | 56.19 µs | ⚪ +17.67% |
| `mha_prefill_lxl` | `separate-projected-causal-defaults` | `Latency MAD` | 35.12 µs | 53.67 µs | ⚪ +52.84% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 83.49 µs | 72.79 µs | ⚪ -12.82% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 67.56 µs | 314.64 µs | ⚪ +365.69% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency` | 5954.76 µs | 4218.70 µs | 🟢 -29.15% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency MAD` | 43.03 µs | 5.22 µs | ⚪ -87.86% |
| `mha_prefill_lxl` | `single-core-causal-profile` | `Latency MAD` | 7.12 µs | 776.86 µs | ⚪ +10813.23% |
| `mha_prefill_lxl` | `single-core-unmasked-defaults` | `Latency` | 3545.08 µs | 4995.81 µs | 🔴 +40.92% |
| `mha_prefill_lxl` | `single-core-unmasked-defaults` | `Latency MAD` | 5.15 µs | 1.65 µs | ⚪ -67.91% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency` | 4724.28 µs | 5612.50 µs | 🔴 +18.80% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency MAD` | 3.01 µs | 384.71 µs | ⚪ +12696.01% |
| `mha_prefill_lxl` | `single-projected-causal-defaults` | `Latency` | 5418.67 µs | 6326.19 µs | 🔴 +16.75% |
| `mha_prefill_lxl` | `single-projected-causal-defaults` | `Latency MAD` | 2.84 µs | 13.12 µs | ⚪ +362.78% |
| `mha_prefill_lxl` | `single-projected-causal-profile` | `Latency MAD` | 65.01 µs | 4.63 µs | ⚪ -92.87% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency MAD` | 2.48 µs | 7.10 µs | ⚪ +186.95% |
| `mha_prefill_lxl` | `single-projected-unmasked-profile` | `Latency MAD` | 5.47 µs | 19.25 µs | ⚪ +252.26% |

