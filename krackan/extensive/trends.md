# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu2-AXPY-size_8388608-num_aie_columns_8-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 16.54 µs | 7.02 µs | ⚪ -57.56% |
| `Clamp` | `npu2-Clamp-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 3.83 µs | 6.81 µs | ⚪ +77.86% |
| `Copy` | `npu2-Copy-bench_flat_4mi` | `Latency MAD` | 4.94 µs | 2.45 µs | ⚪ -50.36% |
| `DepthwiseConv1d` | `npu2-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_8` | `Latency MAD` | 7.26 µs | 1.66 µs | ⚪ -77.17% |
| `ElementwiseAdd` | `npu2-ElementwiseAdd-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 1.96 µs | 8.40 µs | ⚪ +328.67% |
| `ElementwiseMul` | `npu2-ElementwiseMul-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 1.78 µs | 4.32 µs | ⚪ +143.10% |
| `Emit` | `npu2-Emit-eight_carried` | `Latency MAD` | 0.64 µs | 7.78 µs | ⚪ +1114.51% |
| `GELU` | `npu2-GELU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 1.69 µs | 5.53 µs | ⚪ +226.84% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Latency MAD` | 538.87 µs | 6.59 µs | ⚪ -98.78% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 14.30 µs | 17.77 µs | ⚪ +24.27% |
| `GEMV` | `npu2-GEMV-M_1536-K_12288-num_aie_columns_8-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 11.02 µs | 12.05 µs | ⚪ +9.32% |
| `GEMV` | `npu2-GEMV-M_2048-K_8192-num_aie_columns_8-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 7.96 µs | 10.73 µs | ⚪ +34.71% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 8.81 µs | 13.55 µs | ⚪ +53.76% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 3.46 µs | 3.69 µs | ⚪ +6.83% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 3.97 µs | 1.53 µs | ⚪ -61.54% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 4.54 µs | 1.52 µs | ⚪ -66.48% |
| `Limbs` | `npu2-Limbs-rows_4096-line_320-num_aie_columns_8` | `Latency MAD` | 9.40 µs | 4.17 µs | ⚪ -55.61% |
| `Log` | `npu2-Log-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 51.69 µs | 26.72 µs | ⚪ -48.31% |
| `MHA` | `npu2-MHA-num_heads_1-seq_len_16384-num_pipelines_8` | `Latency MAD` | 28.64 µs | 86.77 µs | ⚪ +202.96% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Bandwidth` | 0.17 GB/s | 0.20 GB/s | 🟢 +17.67% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency` | 97.89 µs | 83.19 µs | 🟢 -15.01% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 2.05 µs | 2.25 µs | ⚪ +9.47% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 12.74 µs | 1.34 µs | ⚪ -89.47% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 1.94 µs | 5.01 µs | ⚪ +158.01% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 2.30 µs | 1.84 µs | ⚪ -20.05% |
| `ReLU` | `npu2-ReLU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.94 µs | 11.47 µs | ⚪ +191.02% |
| `Resample` | `npu2-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 10.91 µs | 18.65 µs | ⚪ +71.01% |
| `ResampleTaps` | `npu2-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 1.27 µs | 4.05 µs | ⚪ +218.55% |
| `RowwiseAdd` | `npu2-RowwiseAdd-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 7.97 µs | 13.95 µs | ⚪ +75.14% |
| `RowwiseMul` | `npu2-RowwiseMul-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 5.01 µs | 8.38 µs | ⚪ +67.20% |
| `Sample` | `npu2-Sample-llama` | `Latency MAD` | 1.57 µs | 1.31 µs | ⚪ -16.91% |
| `SelectiveScan` | `npu2-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 9.44 µs | 7.94 µs | ⚪ -15.92% |
| `SiLU` | `npu2-SiLU-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 4.49 µs | 8.03 µs | ⚪ +78.76% |
| `Sigmoid` | `npu2-Sigmoid-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.70 µs | 2.55 µs | ⚪ -30.90% |
| `Softmax` | `npu2-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 2.11 µs | 1.51 µs | ⚪ -28.30% |
| `Tanh` | `npu2-Tanh-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 4.63 µs | 2.20 µs | ⚪ -52.54% |
| `flm.DequantBFP` | `npu2-flm.DequantBFP-K_6144-N_1536` | `Latency MAD` | 10.77 µs | 4.84 µs | ⚪ -55.04% |
| `flm.LMHead` | `npu2-flm.LMHead-dim_1536-vocab_262144-softcap_30.0` | `Latency MAD` | 20.88 µs | 26.35 µs | ⚪ +26.17% |
| `flm/gemm` | `M_1024-K_1536-N_6144-epilogue_none` | `Latency MAD` | 6.34 µs | 1.92 µs | ⚪ -69.65% |
| `flm/gemm` | `npu2-M_1024-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 6.85 µs | 3.71 µs | ⚪ -45.86% |
| `flm/gemm` | `npu2-M_2048-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 16.62 µs | 5.22 µs | ⚪ -68.62% |
| `flm/layer` | `gemma4_e2b-swa-700` | `Latency MAD` | 6.70 µs | 19.99 µs | ⚪ +198.30% |
| `flm/prefill_attn` | `kind_attn-L_begin_0-L_end_512-max_l_1024-num_kv_heads_1` | `Latency MAD` | 16.60 µs | 5.69 µs | ⚪ -65.74% |
| `flm/prefill_attn` | `kind_swa-L_begin_512-L_end_1024-max_l_2048-num_kv_heads_1` | `Latency MAD` | 11.48 µs | 10.78 µs | ⚪ -6.06% |
| `mha_prefill_lxl` | `separate-core-causal-defaults` | `Latency MAD` | 19.91 µs | 194.65 µs | ⚪ +877.75% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 46.20 µs | 82.19 µs | ⚪ +77.89% |
| `mha_prefill_lxl` | `separate-core-unmasked-defaults` | `Latency MAD` | 65.02 µs | 25.89 µs | ⚪ -60.19% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 77.51 µs | 36.12 µs | ⚪ -53.39% |
| `mha_prefill_lxl` | `separate-projected-causal-defaults` | `Latency MAD` | 614.25 µs | 47.22 µs | ⚪ -92.31% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 37.83 µs | 85.55 µs | ⚪ +126.17% |
| `mha_prefill_lxl` | `separate-projected-unmasked-defaults` | `Latency MAD` | 59.19 µs | 38.05 µs | ⚪ -35.71% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 50.36 µs | 112.47 µs | ⚪ +123.33% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency MAD` | 1.57 µs | 7.72 µs | ⚪ +392.50% |
| `mha_prefill_lxl` | `single-core-causal-profile` | `Latency` | 6492.68 µs | 5265.08 µs | 🟢 -18.91% |
| `mha_prefill_lxl` | `single-core-causal-profile` | `Latency MAD` | 506.69 µs | 12.11 µs | ⚪ -97.61% |
| `mha_prefill_lxl` | `single-core-unmasked-defaults` | `Latency MAD` | 3.29 µs | 114.29 µs | ⚪ +3377.65% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency` | 5634.58 µs | 4716.89 µs | 🟢 -16.29% |
| `mha_prefill_lxl` | `single-projected-causal-defaults` | `Latency` | 6329.09 µs | 5412.86 µs | 🟢 -14.48% |
| `mha_prefill_lxl` | `single-projected-causal-defaults` | `Latency MAD` | 10.85 µs | 4.61 µs | ⚪ -57.48% |
| `mha_prefill_lxl` | `single-projected-causal-profile` | `Latency MAD` | 202.70 µs | 172.87 µs | ⚪ -14.72% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency MAD` | 39.25 µs | 421.83 µs | ⚪ +974.61% |
| `mha_prefill_lxl` | `single-projected-unmasked-profile` | `Latency` | 6777.01 µs | 7669.16 µs | 🔴 +13.16% |
| `mha_prefill_lxl` | `single-projected-unmasked-profile` | `Latency MAD` | 4.43 µs | 328.71 µs | ⚪ +7315.09% |

