# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu2-AXPY-size_8388608-num_aie_columns_8-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 1.61 µs | 16.54 µs | ⚪ +925.23% |
| `Clamp` | `npu2-Clamp-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 11.46 µs | 3.83 µs | ⚪ -66.59% |
| `Copy` | `npu2-Copy-bench_flat_4mi` | `Latency MAD` | 5.29 µs | 4.94 µs | ⚪ -6.44% |
| `DepthwiseConv1d` | `npu2-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_8` | `Latency MAD` | 3.10 µs | 7.26 µs | ⚪ +134.65% |
| `ElementwiseAdd` | `npu2-ElementwiseAdd-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 14.94 µs | 1.96 µs | ⚪ -86.89% |
| `ElementwiseMul` | `npu2-ElementwiseMul-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 14.21 µs | 1.78 µs | ⚪ -87.48% |
| `Emit` | `npu2-Emit-eight_carried` | `Latency MAD` | 1.31 µs | 0.64 µs | ⚪ -51.16% |
| `GELU` | `npu2-GELU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.67 µs | 1.69 µs | ⚪ -53.82% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 4.87 µs | 14.30 µs | ⚪ +193.72% |
| `GEMV` | `npu2-GEMV-M_1536-K_12288-num_aie_columns_8-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 15.77 µs | 11.02 µs | ⚪ -30.11% |
| `GEMV` | `npu2-GEMV-M_2048-K_8192-num_aie_columns_8-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 2.11 µs | 7.96 µs | ⚪ +277.67% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 10.76 µs | 8.81 µs | ⚪ -18.07% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 5.08 µs | 3.46 µs | ⚪ -32.02% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 3.08 µs | 3.97 µs | ⚪ +28.94% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.25 µs | 4.54 µs | ⚪ +39.97% |
| `Limbs` | `npu2-Limbs-rows_4096-line_320-num_aie_columns_8` | `Latency MAD` | 4.91 µs | 9.40 µs | ⚪ +91.41% |
| `Log` | `npu2-Log-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 58.98 µs | 51.69 µs | ⚪ -12.35% |
| `MHA` | `npu2-MHA-num_heads_1-seq_len_16384-num_pipelines_8` | `Latency MAD` | 48.05 µs | 28.64 µs | ⚪ -40.39% |
| `MHA` | `npu2-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_8` | `Latency MAD` | 72.99 µs | 135.08 µs | ⚪ +85.07% |
| `Magnitude` | `npu2-Magnitude-rows_4096-width_640-num_aie_columns_8` | `Latency MAD` | 1.07 µs | 2.39 µs | ⚪ +122.84% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 1.71 µs | 2.05 µs | ⚪ +20.26% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 1.43 µs | 12.74 µs | ⚪ +789.28% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 3.78 µs | 1.94 µs | ⚪ -48.61% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.93 µs | 2.30 µs | ⚪ -41.53% |
| `ReLU` | `npu2-ReLU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 7.97 µs | 3.94 µs | ⚪ -50.54% |
| `Resample` | `npu2-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 26.15 µs | 10.91 µs | ⚪ -58.29% |
| `ResampleTaps` | `npu2-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 3.39 µs | 1.27 µs | ⚪ -62.48% |
| `RoPE` | `npu2-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 2.76 µs | 2.19 µs | ⚪ -20.68% |
| `RowwiseAdd` | `npu2-RowwiseAdd-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 4.70 µs | 7.97 µs | ⚪ +69.33% |
| `RowwiseMul` | `npu2-RowwiseMul-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 11.11 µs | 5.01 µs | ⚪ -54.89% |
| `Sample` | `npu2-Sample-llama` | `Latency MAD` | 1.16 µs | 1.57 µs | ⚪ +36.01% |
| `SiLU` | `npu2-SiLU-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 2.52 µs | 4.49 µs | ⚪ +78.51% |
| `Sigmoid` | `npu2-Sigmoid-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.95 µs | 3.70 µs | ⚪ -6.46% |
| `Softmax` | `npu2-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 1.30 µs | 2.11 µs | ⚪ +62.08% |
| `Tanh` | `npu2-Tanh-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.78 µs | 4.63 µs | ⚪ +22.53% |
| `flm.DequantBFP` | `npu2-flm.DequantBFP-K_6144-N_1536` | `Latency MAD` | 5.15 µs | 10.77 µs | ⚪ +109.06% |
| `flm.LMHead` | `npu2-flm.LMHead-dim_1536-vocab_262144-softcap_30.0` | `Latency MAD` | 28.12 µs | 20.88 µs | ⚪ -25.74% |
| `flm/gemm` | `M_1024-K_1536-N_6144-epilogue_none` | `Latency MAD` | 1.62 µs | 6.34 µs | ⚪ +290.51% |
| `flm/gemm` | `npu2-M_1024-K_1536-N_6144-epilogue_none-rounding_conv_even` | `Latency MAD` | 3.57 µs | 3.85 µs | ⚪ +7.99% |
| `flm/gemm` | `npu2-M_1024-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 4.96 µs | 6.85 µs | ⚪ +38.05% |
| `flm/gemm` | `npu2-M_2048-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 4.62 µs | 16.62 µs | ⚪ +259.84% |
| `flm/layer` | `gemma4_e2b-swa-700` | `Latency MAD` | 10.40 µs | 6.70 µs | ⚪ -35.55% |
| `flm/prefill_attn` | `kind_attn-L_begin_0-L_end_512-max_l_1024-num_kv_heads_1` | `Latency MAD` | 12.55 µs | 16.60 µs | ⚪ +32.20% |
| `flm/prefill_attn` | `kind_swa-L_begin_512-L_end_1024-max_l_2048-num_kv_heads_1` | `Latency MAD` | 6.32 µs | 11.48 µs | ⚪ +81.51% |
| `mha_prefill_lxl` | `separate-core-causal-defaults` | `Latency MAD` | 52.81 µs | 19.91 µs | ⚪ -62.30% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 113.23 µs | 46.20 µs | ⚪ -59.19% |
| `mha_prefill_lxl` | `separate-core-unmasked-defaults` | `Latency MAD` | 236.53 µs | 65.02 µs | ⚪ -72.51% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 178.96 µs | 77.51 µs | ⚪ -56.69% |
| `mha_prefill_lxl` | `separate-projected-causal-defaults` | `Latency MAD` | 383.34 µs | 614.25 µs | ⚪ +60.24% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 58.96 µs | 37.83 µs | ⚪ -35.85% |
| `mha_prefill_lxl` | `separate-projected-unmasked-defaults` | `Latency MAD` | 86.12 µs | 59.19 µs | ⚪ -31.28% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 107.81 µs | 50.36 µs | ⚪ -53.29% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency` | 4995.45 µs | 4210.98 µs | 🟢 -15.70% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency MAD` | 0.45 µs | 1.57 µs | ⚪ +251.85% |
| `mha_prefill_lxl` | `single-core-causal-profile` | `Latency MAD` | 19.28 µs | 506.69 µs | ⚪ +2528.51% |
| `mha_prefill_lxl` | `single-core-unmasked-defaults` | `Latency MAD` | 5.41 µs | 3.29 µs | ⚪ -39.26% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency` | 4726.66 µs | 5634.58 µs | 🔴 +19.21% |
| `mha_prefill_lxl` | `single-projected-causal-defaults` | `Latency` | 5440.88 µs | 6329.09 µs | 🔴 +16.32% |
| `mha_prefill_lxl` | `single-projected-causal-defaults` | `Latency MAD` | 4.91 µs | 10.85 µs | ⚪ +120.82% |
| `mha_prefill_lxl` | `single-projected-causal-profile` | `Latency MAD` | 91.71 µs | 202.70 µs | ⚪ +121.02% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency` | 4954.34 µs | 5958.72 µs | 🔴 +20.27% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency MAD` | 265.38 µs | 39.25 µs | ⚪ -85.21% |
| `mha_prefill_lxl` | `single-projected-unmasked-profile` | `Latency MAD` | 137.80 µs | 4.43 µs | ⚪ -96.78% |

