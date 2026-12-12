# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu2-AXPY-size_8388608-num_aie_columns_8-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 6.06 µs | 12.29 µs | ⚪ +102.80% |
| `Clamp` | `npu2-Clamp-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 4.86 µs | 10.73 µs | ⚪ +120.73% |
| `Copy` | `npu2-Copy-bench_flat_4mi` | `Latency MAD` | 5.07 µs | 4.58 µs | ⚪ -9.76% |
| `DepthwiseConv1d` | `npu2-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_8` | `Latency MAD` | 1.75 µs | 1.65 µs | ⚪ -5.72% |
| `ElementwiseAdd` | `npu2-ElementwiseAdd-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 3.33 µs | 2.98 µs | ⚪ -10.69% |
| `ElementwiseMul` | `npu2-ElementwiseMul-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 2.29 µs | 2.62 µs | ⚪ +14.38% |
| `Emit` | `npu2-Emit-eight_carried` | `Latency MAD` | 2.13 µs | 3.22 µs | ⚪ +51.00% |
| `GELU` | `npu2-GELU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 2.85 µs | 3.13 µs | ⚪ +9.66% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Latency MAD` | 1293.21 µs | 10.96 µs | ⚪ -99.15% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Bandwidth` | 12.81 GB/s | 8.64 GB/s | 🔴 -32.52% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency` | 1964.57 µs | 2911.52 µs | 🔴 +48.20% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 5.36 µs | 75.03 µs | ⚪ +1300.81% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Throughput` | 8744.86 GOP/s | 5900.66 GOP/s | 🔴 -32.52% |
| `GEMV` | `npu2-GEMV-M_2048-K_8192-num_aie_columns_8-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 11.36 µs | 5.30 µs | ⚪ -53.36% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 1.36 µs | 8.07 µs | ⚪ +492.11% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 6.40 µs | 5.00 µs | ⚪ -21.90% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 2.95 µs | 5.92 µs | ⚪ +101.00% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.95 µs | 5.39 µs | ⚪ +36.45% |
| `Limbs` | `npu2-Limbs-rows_4096-line_320-num_aie_columns_8` | `Latency MAD` | 5.10 µs | 11.50 µs | ⚪ +125.52% |
| `Log` | `npu2-Log-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 2.24 µs | 3.80 µs | ⚪ +69.43% |
| `MHA` | `npu2-MHA-num_heads_1-seq_len_16384-num_pipelines_8` | `Latency MAD` | 46.18 µs | 80.38 µs | ⚪ +74.07% |
| `MHA` | `npu2-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_8` | `Latency MAD` | 115.27 µs | 106.99 µs | ⚪ -7.18% |
| `Magnitude` | `npu2-Magnitude-rows_4096-width_640-num_aie_columns_8` | `Latency MAD` | 3.46 µs | 8.52 µs | ⚪ +146.03% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 6.92 µs | 4.28 µs | ⚪ -38.17% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 5.15 µs | 9.72 µs | ⚪ +88.81% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 6.12 µs | 3.26 µs | ⚪ -46.72% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 4.97 µs | 1.75 µs | ⚪ -64.71% |
| `ReLU` | `npu2-ReLU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.55 µs | 1.27 µs | ⚪ -64.19% |
| `Resample` | `npu2-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 26.62 µs | 32.89 µs | ⚪ +23.58% |
| `ResampleTaps` | `npu2-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 3.85 µs | 4.74 µs | ⚪ +23.17% |
| `RoPE` | `npu2-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 7.71 µs | 2.32 µs | ⚪ -69.93% |
| `RowwiseAdd` | `npu2-RowwiseAdd-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 4.53 µs | 2.75 µs | ⚪ -39.35% |
| `RowwiseMul` | `npu2-RowwiseMul-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 3.79 µs | 6.31 µs | ⚪ +66.32% |
| `Sample` | `npu2-Sample-llama` | `Latency MAD` | 1.93 µs | 2.64 µs | ⚪ +37.13% |
| `SelectiveScan` | `npu2-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 19.98 µs | 6.30 µs | ⚪ -68.49% |
| `SiLU` | `npu2-SiLU-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 3.81 µs | 3.03 µs | ⚪ -20.62% |
| `Sigmoid` | `npu2-Sigmoid-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.40 µs | 4.08 µs | ⚪ +20.08% |
| `Softmax` | `npu2-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 1.69 µs | 2.01 µs | ⚪ +18.92% |
| `flm.DequantBFP` | `npu2-flm.DequantBFP-K_6144-N_1536` | `Latency MAD` | 16.81 µs | 12.39 µs | ⚪ -26.28% |
| `flm.LMHead` | `npu2-flm.LMHead-dim_1536-vocab_262144-softcap_30.0` | `Latency MAD` | 19.44 µs | 32.46 µs | ⚪ +66.94% |
| `flm/gemm` | `M_1024-K_1536-N_6144-epilogue_none` | `Latency MAD` | 2.62 µs | 1.86 µs | ⚪ -29.08% |
| `flm/gemm` | `npu2-M_1024-K_1536-N_6144-epilogue_none-rounding_conv_even` | `Latency MAD` | 2.47 µs | 6.42 µs | ⚪ +160.05% |
| `flm/gemm` | `npu2-M_1024-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 5.17 µs | 6.78 µs | ⚪ +30.98% |
| `flm/gemm` | `npu2-M_2048-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 11.54 µs | 9.38 µs | ⚪ -18.72% |
| `flm/layer` | `gemma4_e2b-global-700` | `Latency MAD` | 5.99 µs | 17.15 µs | ⚪ +186.44% |
| `flm/layer` | `gemma4_e2b-swa-700` | `Latency MAD` | 2.58 µs | 1.89 µs | ⚪ -26.62% |
| `flm/prefill_attn` | `kind_swa-L_begin_512-L_end_1024-max_l_2048-num_kv_heads_1` | `Latency MAD` | 2.25 µs | 2.51 µs | ⚪ +11.29% |
| `mha_prefill_lxl` | `separate-core-causal-defaults` | `Latency MAD` | 60.21 µs | 89.07 µs | ⚪ +47.94% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 76.18 µs | 60.11 µs | ⚪ -21.09% |
| `mha_prefill_lxl` | `separate-core-unmasked-defaults` | `Latency MAD` | 141.72 µs | 90.57 µs | ⚪ -36.09% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 65.09 µs | 189.11 µs | ⚪ +190.52% |
| `mha_prefill_lxl` | `separate-projected-causal-defaults` | `Latency MAD` | 41.42 µs | 48.89 µs | ⚪ +18.03% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 84.21 µs | 49.27 µs | ⚪ -41.48% |
| `mha_prefill_lxl` | `separate-projected-unmasked-defaults` | `Latency MAD` | 34.52 µs | 250.96 µs | ⚪ +627.09% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 43.89 µs | 47.82 µs | ⚪ +8.96% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency` | 5132.83 µs | 4214.70 µs | 🟢 -17.89% |
| `mha_prefill_lxl` | `single-core-causal-profile` | `Latency` | 6611.23 µs | 5256.52 µs | 🟢 -20.49% |
| `mha_prefill_lxl` | `single-core-causal-profile` | `Latency MAD` | 387.21 µs | 9.79 µs | ⚪ -97.47% |
| `mha_prefill_lxl` | `single-core-unmasked-defaults` | `Latency MAD` | 1.54 µs | 1.87 µs | ⚪ +21.10% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency MAD` | 4.86 µs | 7.20 µs | ⚪ +47.98% |
| `mha_prefill_lxl` | `single-projected-causal-defaults` | `Latency MAD` | 630.85 µs | 10.61 µs | ⚪ -98.32% |
| `mha_prefill_lxl` | `single-projected-causal-profile` | `Latency` | 7350.98 µs | 8114.25 µs | 🔴 +10.38% |
| `mha_prefill_lxl` | `single-projected-causal-profile` | `Latency MAD` | 7.93 µs | 155.92 µs | ⚪ +1866.29% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency MAD` | 4.72 µs | 3.01 µs | ⚪ -36.30% |
| `mha_prefill_lxl` | `single-projected-unmasked-profile` | `Latency MAD` | 33.09 µs | 5.99 µs | ⚪ -81.89% |

