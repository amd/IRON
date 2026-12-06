# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu2-AXPY-size_8388608-num_aie_columns_8-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 13.57 µs | 15.15 µs | ⚪ +11.71% |
| `Clamp` | `npu2-Clamp-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 4.31 µs | 4.73 µs | ⚪ +9.65% |
| `Copy` | `npu2-Copy-bench_flat_4mi` | `Latency MAD` | 5.93 µs | 4.26 µs | ⚪ -28.08% |
| `DepthwiseConv1d` | `npu2-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_8` | `Latency MAD` | 5.58 µs | 4.17 µs | ⚪ -25.33% |
| `ElementwiseAdd` | `npu2-ElementwiseAdd-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 9.54 µs | 7.51 µs | ⚪ -21.32% |
| `ElementwiseMul` | `npu2-ElementwiseMul-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 4.14 µs | 8.45 µs | ⚪ +103.87% |
| `Emit` | `npu2-Emit-eight_carried` | `Latency MAD` | 5.88 µs | 4.97 µs | ⚪ -15.51% |
| `GELU` | `npu2-GELU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.84 µs | 2.02 µs | ⚪ -47.34% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Latency MAD` | 221.58 µs | 382.88 µs | ⚪ +72.79% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Bandwidth` | 6.73 GB/s | 8.78 GB/s | 🟢 +30.45% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency` | 3738.75 µs | 2866.02 µs | 🟢 -23.34% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 28.52 µs | 25.44 µs | ⚪ -10.80% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Throughput` | 4595.08 GOP/s | 5994.34 GOP/s | 🟢 +30.45% |
| `GEMV` | `npu2-GEMV-M_1536-K_12288-num_aie_columns_8-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 14.30 µs | 3.38 µs | ⚪ -76.35% |
| `GEMV` | `npu2-GEMV-M_2048-K_8192-num_aie_columns_8-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 15.92 µs | 13.97 µs | ⚪ -12.27% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 2.54 µs | 1.35 µs | ⚪ -47.05% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 10.67 µs | 5.29 µs | ⚪ -50.47% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 2.04 µs | 4.29 µs | ⚪ +110.32% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.21 µs | 4.83 µs | ⚪ +50.74% |
| `Limbs` | `npu2-Limbs-rows_4096-line_320-num_aie_columns_8` | `Latency MAD` | 9.29 µs | 7.48 µs | ⚪ -19.42% |
| `Log` | `npu2-Log-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 17.67 µs | 3.43 µs | ⚪ -80.61% |
| `MHA` | `npu2-MHA-num_heads_1-seq_len_16384-num_pipelines_8` | `Latency MAD` | 49.65 µs | 26.31 µs | ⚪ -47.01% |
| `MHA` | `npu2-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_8` | `Latency MAD` | 81.94 µs | 196.39 µs | ⚪ +139.69% |
| `Magnitude` | `npu2-Magnitude-rows_4096-width_640-num_aie_columns_8` | `Latency MAD` | 2.09 µs | 4.54 µs | ⚪ +116.87% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 1.64 µs | 1.91 µs | ⚪ +16.81% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 1.99 µs | 6.35 µs | ⚪ +218.49% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 6.32 µs | 4.53 µs | ⚪ -28.37% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 7.16 µs | 3.65 µs | ⚪ -49.02% |
| `ReLU` | `npu2-ReLU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 6.43 µs | 2.80 µs | ⚪ -56.47% |
| `ResampleTaps` | `npu2-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 2.20 µs | 1.88 µs | ⚪ -14.41% |
| `RoPE` | `npu2-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 1.93 µs | 2.34 µs | ⚪ +21.02% |
| `RowwiseAdd` | `npu2-RowwiseAdd-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 5.40 µs | 6.93 µs | ⚪ +28.30% |
| `Sample` | `npu2-Sample-llama` | `Latency MAD` | 1.26 µs | 3.27 µs | ⚪ +160.16% |
| `SelectiveScan` | `npu2-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 5.87 µs | 4.32 µs | ⚪ -26.46% |
| `SiLU` | `npu2-SiLU-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 2.54 µs | 8.06 µs | ⚪ +217.71% |
| `Sigmoid` | `npu2-Sigmoid-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 1.92 µs | 4.04 µs | ⚪ +109.98% |
| `Softmax` | `npu2-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 1.81 µs | 1.44 µs | ⚪ -20.49% |
| `Tanh` | `npu2-Tanh-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 2.18 µs | 4.16 µs | ⚪ +90.84% |
| `flm.DequantBFP` | `npu2-flm.DequantBFP-K_6144-N_1536` | `Latency MAD` | 11.73 µs | 6.98 µs | ⚪ -40.45% |
| `flm.LMHead` | `npu2-flm.LMHead-dim_1536-vocab_262144-softcap_30.0` | `Latency MAD` | 27.43 µs | 29.91 µs | ⚪ +9.02% |
| `flm/gemm` | `M_1024-K_1536-N_6144-epilogue_none` | `Latency MAD` | 10.32 µs | 1.60 µs | ⚪ -84.52% |
| `flm/gemm` | `npu2-M_1024-K_1536-N_6144-epilogue_none-rounding_conv_even` | `Latency MAD` | 12.17 µs | 3.86 µs | ⚪ -68.27% |
| `flm/gemm` | `npu2-M_2048-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 16.03 µs | 8.36 µs | ⚪ -47.84% |
| `flm/layer` | `gemma4_e2b-global-700` | `Latency MAD` | 12.76 µs | 5.64 µs | ⚪ -55.79% |
| `flm/layer` | `gemma4_e2b-swa-700` | `Latency MAD` | 13.65 µs | 1.60 µs | ⚪ -88.29% |
| `flm/prefill_attn` | `kind_attn-L_begin_0-L_end_512-max_l_1024-num_kv_heads_1` | `Latency MAD` | 5.90 µs | 6.80 µs | ⚪ +15.37% |
| `flm/prefill_attn` | `kind_swa-L_begin_512-L_end_1024-max_l_2048-num_kv_heads_1` | `Latency MAD` | 3.68 µs | 13.38 µs | ⚪ +264.02% |
| `mha_prefill_lxl` | `separate-core-causal-defaults` | `Latency MAD` | 33.96 µs | 383.80 µs | ⚪ +1030.02% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 102.85 µs | 40.92 µs | ⚪ -60.21% |
| `mha_prefill_lxl` | `separate-core-unmasked-defaults` | `Latency MAD` | 102.47 µs | 109.11 µs | ⚪ +6.47% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 44.79 µs | 30.93 µs | ⚪ -30.93% |
| `mha_prefill_lxl` | `separate-projected-causal-defaults` | `Latency MAD` | 29.60 µs | 61.60 µs | ⚪ +108.13% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 277.58 µs | 78.84 µs | ⚪ -71.60% |
| `mha_prefill_lxl` | `separate-projected-unmasked-defaults` | `Latency MAD` | 28.89 µs | 32.68 µs | ⚪ +13.13% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 37.11 µs | 141.44 µs | ⚪ +281.12% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency MAD` | 1.91 µs | 26.87 µs | ⚪ +1304.31% |
| `mha_prefill_lxl` | `single-core-causal-profile` | `Latency` | 6488.74 µs | 5221.84 µs | 🟢 -19.52% |
| `mha_prefill_lxl` | `single-core-causal-profile` | `Latency MAD` | 600.30 µs | 9.81 µs | ⚪ -98.37% |
| `mha_prefill_lxl` | `single-core-unmasked-defaults` | `Latency` | 4995.41 µs | 5996.12 µs | 🔴 +20.03% |
| `mha_prefill_lxl` | `single-core-unmasked-defaults` | `Latency MAD` | 2.18 µs | 0.93 µs | ⚪ -57.30% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency` | 5607.80 µs | 4681.31 µs | 🟢 -16.52% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency MAD` | 5.31 µs | 4.01 µs | ⚪ -24.46% |
| `mha_prefill_lxl` | `single-projected-causal-defaults` | `Latency MAD` | 429.86 µs | 2.74 µs | ⚪ -99.36% |
| `mha_prefill_lxl` | `single-projected-causal-profile` | `Latency MAD` | 135.66 µs | 157.39 µs | ⚪ +16.02% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency MAD` | 377.00 µs | 3.95 µs | ⚪ -98.95% |
| `mha_prefill_lxl` | `single-projected-unmasked-profile` | `Latency MAD` | 193.67 µs | 8.01 µs | ⚪ -95.87% |

