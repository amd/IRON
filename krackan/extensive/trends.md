# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu2-AXPY-size_8388608-num_aie_columns_8-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 10.03 µs | 3.61 µs | ⚪ -64.06% |
| `Clamp` | `npu2-Clamp-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 2.77 µs | 2.38 µs | ⚪ -14.28% |
| `Copy` | `npu2-Copy-bench_flat_4mi` | `Latency MAD` | 1.74 µs | 2.00 µs | ⚪ +15.30% |
| `DepthwiseConv1d` | `npu2-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_8` | `Latency MAD` | 3.21 µs | 1.82 µs | ⚪ -43.22% |
| `ElementwiseAdd` | `npu2-ElementwiseAdd-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 7.59 µs | 4.28 µs | ⚪ -43.63% |
| `ElementwiseMul` | `npu2-ElementwiseMul-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 11.32 µs | 7.88 µs | ⚪ -30.39% |
| `Emit` | `npu2-Emit-eight_carried` | `Latency MAD` | 2.26 µs | 4.97 µs | ⚪ +119.99% |
| `GELU` | `npu2-GELU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 2.44 µs | 5.53 µs | ⚪ +126.20% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Bandwidth` | 8.99 GB/s | 11.72 GB/s | 🟢 +30.26% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Latency` | 3847.47 µs | 2953.64 µs | 🟢 -23.23% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Latency MAD` | 74.86 µs | 19.32 µs | ⚪ -74.19% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Throughput` | 5023.39 GOP/s | 6543.56 GOP/s | 🟢 +30.26% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Bandwidth` | 8.73 GB/s | 6.95 GB/s | 🔴 -20.41% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency` | 2882.79 µs | 3621.90 µs | 🔴 +25.64% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 46.89 µs | 78.94 µs | ⚪ +68.36% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Throughput` | 5959.46 GOP/s | 4743.34 GOP/s | 🔴 -20.41% |
| `GEMV` | `npu2-GEMV-M_1536-K_12288-num_aie_columns_8-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 8.75 µs | 16.27 µs | ⚪ +86.02% |
| `GEMV` | `npu2-GEMV-M_2048-K_8192-num_aie_columns_8-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 7.89 µs | 6.05 µs | ⚪ -23.34% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 13.65 µs | 8.74 µs | ⚪ -35.98% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 4.34 µs | 1.33 µs | ⚪ -69.43% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 3.62 µs | 8.31 µs | ⚪ +129.83% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 5.42 µs | 9.70 µs | ⚪ +79.01% |
| `Limbs` | `npu2-Limbs-rows_4096-line_320-num_aie_columns_8` | `Latency MAD` | 6.60 µs | 11.20 µs | ⚪ +69.62% |
| `Log` | `npu2-Log-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 33.14 µs | 3.22 µs | ⚪ -90.28% |
| `MHA` | `npu2-MHA-num_heads_1-seq_len_16384-num_pipelines_8` | `Latency MAD` | 50.15 µs | 58.66 µs | ⚪ +16.96% |
| `MHA` | `npu2-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_8` | `Latency MAD` | 93.52 µs | 145.57 µs | ⚪ +55.66% |
| `Magnitude` | `npu2-Magnitude-rows_4096-width_640-num_aie_columns_8` | `Latency MAD` | 3.67 µs | 1.40 µs | ⚪ -61.75% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 1.61 µs | 1.90 µs | ⚪ +17.97% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 2.21 µs | 2.75 µs | ⚪ +24.49% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 3.32 µs | 2.54 µs | ⚪ -23.50% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 1.90 µs | 8.77 µs | ⚪ +360.43% |
| `ReLU` | `npu2-ReLU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 1.86 µs | 1.53 µs | ⚪ -17.86% |
| `Resample` | `npu2-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 30.15 µs | 11.13 µs | ⚪ -63.08% |
| `ResampleTaps` | `npu2-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 1.07 µs | 0.87 µs | ⚪ -18.84% |
| `RoPE` | `npu2-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 1.26 µs | 3.17 µs | ⚪ +151.07% |
| `RowwiseAdd` | `npu2-RowwiseAdd-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 7.30 µs | 3.53 µs | ⚪ -51.65% |
| `RowwiseMul` | `npu2-RowwiseMul-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 4.28 µs | 6.23 µs | ⚪ +45.69% |
| `Sample` | `npu2-Sample-llama` | `Latency MAD` | 1.56 µs | 0.85 µs | ⚪ -45.84% |
| `SiLU` | `npu2-SiLU-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 7.56 µs | 5.04 µs | ⚪ -33.33% |
| `Sigmoid` | `npu2-Sigmoid-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 16.39 µs | 1.89 µs | ⚪ -88.44% |
| `Softmax` | `npu2-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 1.43 µs | 0.92 µs | ⚪ -36.04% |
| `Tanh` | `npu2-Tanh-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.21 µs | 4.19 µs | ⚪ +30.77% |
| `flm.DequantBFP` | `npu2-flm.DequantBFP-K_6144-N_1536` | `Latency MAD` | 4.93 µs | 14.08 µs | ⚪ +185.31% |
| `flm.LMHead` | `npu2-flm.LMHead-dim_1536-vocab_262144-softcap_30.0` | `Latency MAD` | 31.59 µs | 22.60 µs | ⚪ -28.44% |
| `flm/gemm` | `M_1024-K_1536-N_6144-epilogue_none` | `Latency MAD` | 1.65 µs | 0.73 µs | ⚪ -55.61% |
| `flm/gemm` | `npu2-M_1024-K_1536-N_6144-epilogue_none-rounding_conv_even` | `Latency MAD` | 1.99 µs | 2.10 µs | ⚪ +5.27% |
| `flm/gemm` | `npu2-M_1024-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 14.70 µs | 5.55 µs | ⚪ -62.25% |
| `flm/gemm` | `npu2-M_2048-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 10.92 µs | 5.46 µs | ⚪ -50.02% |
| `flm/layer` | `gemma4_e2b-global-700` | `Latency MAD` | 15.71 µs | 2.57 µs | ⚪ -83.64% |
| `flm/layer` | `gemma4_e2b-swa-700` | `Latency MAD` | 7.59 µs | 3.98 µs | ⚪ -47.62% |
| `flm/prefill_attn` | `kind_attn-L_begin_0-L_end_512-max_l_1024-num_kv_heads_1` | `Latency MAD` | 5.98 µs | 6.40 µs | ⚪ +7.03% |
| `flm/prefill_attn` | `kind_swa-L_begin_512-L_end_1024-max_l_2048-num_kv_heads_1` | `Latency MAD` | 6.69 µs | 3.96 µs | ⚪ -40.82% |
| `mha_prefill_lxl` | `separate-core-causal-defaults` | `Latency MAD` | 45.00 µs | 25.15 µs | ⚪ -44.12% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 40.44 µs | 321.63 µs | ⚪ +695.28% |
| `mha_prefill_lxl` | `separate-core-unmasked-defaults` | `Latency MAD` | 10.37 µs | 29.58 µs | ⚪ +185.16% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 19.59 µs | 68.88 µs | ⚪ +251.67% |
| `mha_prefill_lxl` | `separate-projected-causal-defaults` | `Latency MAD` | 224.51 µs | 184.37 µs | ⚪ -17.88% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 45.46 µs | 51.64 µs | ⚪ +13.60% |
| `mha_prefill_lxl` | `separate-projected-unmasked-defaults` | `Latency MAD` | 69.46 µs | 52.88 µs | ⚪ -23.88% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 181.54 µs | 77.00 µs | ⚪ -57.59% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency MAD` | 6.24 µs | 42.36 µs | ⚪ +579.09% |
| `mha_prefill_lxl` | `single-core-unmasked-defaults` | `Latency MAD` | 3.35 µs | 2.66 µs | ⚪ -20.62% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency` | 4682.58 µs | 5601.55 µs | 🔴 +19.63% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency MAD` | 4.46 µs | 5.12 µs | ⚪ +14.71% |
| `mha_prefill_lxl` | `single-projected-causal-defaults` | `Latency MAD` | 3.93 µs | 490.07 µs | ⚪ +12360.40% |
| `mha_prefill_lxl` | `single-projected-causal-profile` | `Latency MAD` | 11.01 µs | 8.39 µs | ⚪ -23.77% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency MAD` | 35.23 µs | 400.46 µs | ⚪ +1036.80% |
| `mha_prefill_lxl` | `single-projected-unmasked-profile` | `Latency MAD` | 27.08 µs | 8.80 µs | ⚪ -67.49% |

