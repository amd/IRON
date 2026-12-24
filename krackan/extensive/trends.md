# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu2-AXPY-size_8388608-num_aie_columns_8-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 16.97 µs | 7.97 µs | ⚪ -53.04% |
| `Clamp` | `npu2-Clamp-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 2.04 µs | 3.62 µs | ⚪ +77.04% |
| `Copy` | `npu2-Copy-bench_flat_4mi` | `Latency MAD` | 2.19 µs | 3.58 µs | ⚪ +63.66% |
| `DepthwiseConv1d` | `npu2-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_8` | `Latency MAD` | 1.71 µs | 3.62 µs | ⚪ +111.80% |
| `ElementwiseAdd` | `npu2-ElementwiseAdd-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 1.62 µs | 6.48 µs | ⚪ +300.15% |
| `ElementwiseMul` | `npu2-ElementwiseMul-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 11.16 µs | 7.10 µs | ⚪ -36.33% |
| `GELU` | `npu2-GELU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 0.93 µs | 1.12 µs | ⚪ +21.15% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Latency MAD` | 10.37 µs | 7.82 µs | ⚪ -24.63% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Bandwidth` | 8.73 GB/s | 6.84 GB/s | 🔴 -21.70% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency` | 2882.33 µs | 3681.15 µs | 🔴 +27.71% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Throughput` | 5960.40 GOP/s | 4666.98 GOP/s | 🔴 -21.70% |
| `GEMV` | `npu2-GEMV-M_1536-K_12288-num_aie_columns_8-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 22.91 µs | 12.88 µs | ⚪ -43.78% |
| `GEMV` | `npu2-GEMV-M_2048-K_8192-num_aie_columns_8-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 1.11 µs | 14.47 µs | ⚪ +1206.77% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 7.64 µs | 1.74 µs | ⚪ -77.19% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 15.73 µs | 2.32 µs | ⚪ -85.25% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 2.10 µs | 4.09 µs | ⚪ +94.71% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.84 µs | 4.94 µs | ⚪ +28.85% |
| `Limbs` | `npu2-Limbs-rows_4096-line_320-num_aie_columns_8` | `Latency MAD` | 7.73 µs | 9.15 µs | ⚪ +18.33% |
| `Log` | `npu2-Log-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 10.11 µs | 4.93 µs | ⚪ -51.20% |
| `MHA` | `npu2-MHA-num_heads_1-seq_len_16384-num_pipelines_8` | `Latency MAD` | 55.58 µs | 83.83 µs | ⚪ +50.83% |
| `MHA` | `npu2-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_8` | `Latency MAD` | 136.81 µs | 199.54 µs | ⚪ +45.85% |
| `Magnitude` | `npu2-Magnitude-rows_4096-width_640-num_aie_columns_8` | `Latency MAD` | 1.87 µs | 6.19 µs | ⚪ +231.01% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 1.57 µs | 11.63 µs | ⚪ +641.52% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 1.87 µs | 7.82 µs | ⚪ +317.37% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 4.83 µs | 2.34 µs | ⚪ -51.56% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 6.62 µs | 2.79 µs | ⚪ -57.80% |
| `ReLU` | `npu2-ReLU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 1.64 µs | 2.07 µs | ⚪ +26.26% |
| `Resample` | `npu2-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 23.24 µs | 15.81 µs | ⚪ -32.00% |
| `ResampleTaps` | `npu2-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 2.18 µs | 1.94 µs | ⚪ -11.01% |
| `RoPE` | `npu2-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 1.23 µs | 16.42 µs | ⚪ +1232.43% |
| `RowwiseAdd` | `npu2-RowwiseAdd-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 17.03 µs | 4.73 µs | ⚪ -72.24% |
| `RowwiseMul` | `npu2-RowwiseMul-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 10.66 µs | 3.43 µs | ⚪ -67.80% |
| `Sample` | `npu2-Sample-llama` | `Latency MAD` | 6.70 µs | 0.87 µs | ⚪ -86.99% |
| `SelectiveScan` | `npu2-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 11.24 µs | 9.71 µs | ⚪ -13.60% |
| `SiLU` | `npu2-SiLU-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 4.32 µs | 9.56 µs | ⚪ +121.36% |
| `Sigmoid` | `npu2-Sigmoid-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.05 µs | 3.61 µs | ⚪ +18.23% |
| `Softmax` | `npu2-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 0.98 µs | 2.91 µs | ⚪ +196.33% |
| `Tanh` | `npu2-Tanh-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.63 µs | 4.95 µs | ⚪ +36.26% |
| `flm.DequantBFP` | `npu2-flm.DequantBFP-K_6144-N_1536` | `Latency MAD` | 12.01 µs | 16.21 µs | ⚪ +35.00% |
| `flm.LMHead` | `npu2-flm.LMHead-dim_1536-vocab_262144-softcap_30.0` | `Latency MAD` | 27.31 µs | 16.56 µs | ⚪ -39.35% |
| `flm/gemm` | `M_1024-K_1536-N_6144-epilogue_none` | `Latency MAD` | 2.90 µs | 1.25 µs | ⚪ -56.84% |
| `flm/gemm` | `npu2-M_1024-K_1536-N_6144-epilogue_none-rounding_conv_even` | `Latency MAD` | 1.97 µs | 3.78 µs | ⚪ +91.80% |
| `flm/gemm` | `npu2-M_1024-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 6.11 µs | 8.08 µs | ⚪ +32.26% |
| `flm/gemm` | `npu2-M_2048-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 12.66 µs | 9.75 µs | ⚪ -22.99% |
| `flm/layer` | `gemma4_e2b-global-700` | `Latency MAD` | 8.31 µs | 15.13 µs | ⚪ +82.10% |
| `flm/layer` | `gemma4_e2b-swa-700` | `Latency MAD` | 9.19 µs | 16.50 µs | ⚪ +79.55% |
| `flm/prefill_attn` | `kind_attn-L_begin_0-L_end_512-max_l_1024-num_kv_heads_1` | `Latency MAD` | 6.22 µs | 2.60 µs | ⚪ -58.22% |
| `flm/prefill_attn` | `kind_swa-L_begin_512-L_end_1024-max_l_2048-num_kv_heads_1` | `Latency MAD` | 10.46 µs | 5.89 µs | ⚪ -43.70% |
| `mha_prefill_lxl` | `separate-core-causal-defaults` | `Latency MAD` | 28.15 µs | 71.77 µs | ⚪ +154.91% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 51.30 µs | 24.95 µs | ⚪ -51.36% |
| `mha_prefill_lxl` | `separate-core-unmasked-defaults` | `Latency MAD` | 169.99 µs | 20.94 µs | ⚪ -87.68% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 23.55 µs | 47.75 µs | ⚪ +102.77% |
| `mha_prefill_lxl` | `separate-projected-causal-defaults` | `Latency MAD` | 46.59 µs | 35.12 µs | ⚪ -24.63% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 121.76 µs | 83.49 µs | ⚪ -31.43% |
| `mha_prefill_lxl` | `separate-projected-unmasked-defaults` | `Latency MAD` | 38.41 µs | 49.12 µs | ⚪ +27.88% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 80.89 µs | 67.56 µs | ⚪ -16.47% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency` | 4387.83 µs | 5954.76 µs | 🔴 +35.71% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency MAD` | 155.83 µs | 43.03 µs | ⚪ -72.38% |
| `mha_prefill_lxl` | `single-core-causal-profile` | `Latency MAD` | 4.85 µs | 7.12 µs | ⚪ +46.64% |
| `mha_prefill_lxl` | `single-core-unmasked-defaults` | `Latency MAD` | 1.77 µs | 5.15 µs | ⚪ +190.41% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency MAD` | 7.82 µs | 3.01 µs | ⚪ -61.55% |
| `mha_prefill_lxl` | `single-projected-causal-defaults` | `Latency MAD` | 5.77 µs | 2.84 µs | ⚪ -50.82% |
| `mha_prefill_lxl` | `single-projected-causal-profile` | `Latency MAD` | 359.23 µs | 65.01 µs | ⚪ -81.90% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency MAD` | 6.54 µs | 2.48 µs | ⚪ -62.13% |
| `mha_prefill_lxl` | `single-projected-unmasked-profile` | `Latency MAD` | 4.69 µs | 5.47 µs | ⚪ +16.43% |

