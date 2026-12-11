# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu2-AXPY-size_8388608-num_aie_columns_8-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 11.45 µs | 6.92 µs | ⚪ -39.59% |
| `Clamp` | `npu2-Clamp-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 5.39 µs | 7.59 µs | ⚪ +40.77% |
| `Copy` | `npu2-Copy-bench_flat_4mi` | `Latency MAD` | 5.24 µs | 2.99 µs | ⚪ -42.93% |
| `ElementwiseAdd` | `npu2-ElementwiseAdd-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 10.81 µs | 5.78 µs | ⚪ -46.55% |
| `Emit` | `npu2-Emit-eight_carried` | `Latency MAD` | 2.72 µs | 1.37 µs | ⚪ -49.75% |
| `GELU` | `npu2-GELU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 4.89 µs | 3.47 µs | ⚪ -29.18% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Bandwidth` | 12.87 GB/s | 8.71 GB/s | 🔴 -32.32% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency` | 1955.43 µs | 2889.04 µs | 🔴 +47.74% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 6.75 µs | 12.66 µs | ⚪ +87.52% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Throughput` | 8785.74 GOP/s | 5946.58 GOP/s | 🔴 -32.32% |
| `GEMV` | `npu2-GEMV-M_1536-K_12288-num_aie_columns_8-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 2.64 µs | 5.26 µs | ⚪ +99.07% |
| `GEMV` | `npu2-GEMV-M_2048-K_8192-num_aie_columns_8-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 3.52 µs | 2.39 µs | ⚪ -32.04% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 2.28 µs | 17.43 µs | ⚪ +666.29% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 3.92 µs | 2.92 µs | ⚪ -25.58% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 5.74 µs | 1.97 µs | ⚪ -65.62% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 2.01 µs | 2.79 µs | ⚪ +38.58% |
| `Limbs` | `npu2-Limbs-rows_4096-line_320-num_aie_columns_8` | `Latency MAD` | 5.16 µs | 9.08 µs | ⚪ +76.01% |
| `Log` | `npu2-Log-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 4.78 µs | 2.75 µs | ⚪ -42.42% |
| `MHA` | `npu2-MHA-num_heads_1-seq_len_16384-num_pipelines_8` | `Latency MAD` | 28.98 µs | 85.85 µs | ⚪ +196.22% |
| `Magnitude` | `npu2-Magnitude-rows_4096-width_640-num_aie_columns_8` | `Latency MAD` | 1.48 µs | 3.38 µs | ⚪ +128.45% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 1.75 µs | 2.20 µs | ⚪ +25.69% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 1.37 µs | 2.51 µs | ⚪ +82.74% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 6.11 µs | 5.15 µs | ⚪ -15.66% |
| `ReLU` | `npu2-ReLU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 2.41 µs | 1.03 µs | ⚪ -57.16% |
| `Resample` | `npu2-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 58.90 µs | 23.51 µs | ⚪ -60.09% |
| `ResampleTaps` | `npu2-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 1.78 µs | 3.29 µs | ⚪ +84.79% |
| `RoPE` | `npu2-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 1.45 µs | 2.52 µs | ⚪ +73.40% |
| `RowwiseAdd` | `npu2-RowwiseAdd-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 8.15 µs | 10.34 µs | ⚪ +27.00% |
| `RowwiseMul` | `npu2-RowwiseMul-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 8.37 µs | 6.40 µs | ⚪ -23.58% |
| `Sample` | `npu2-Sample-llama` | `Latency MAD` | 2.16 µs | 4.54 µs | ⚪ +109.73% |
| `SiLU` | `npu2-SiLU-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 5.50 µs | 6.47 µs | ⚪ +17.77% |
| `Sigmoid` | `npu2-Sigmoid-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.87 µs | 3.19 µs | ⚪ -17.63% |
| `Softmax` | `npu2-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 1.75 µs | 1.96 µs | ⚪ +11.98% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Latency` | 421.01 µs | 442.62 µs | 🔴 +5.13% |
| `flm.DequantBFP` | `npu2-flm.DequantBFP-K_6144-N_1536` | `Latency MAD` | 6.92 µs | 12.53 µs | ⚪ +81.18% |
| `flm/layer` | `gemma4_e2b-global-700` | `Latency MAD` | 9.87 µs | 15.27 µs | ⚪ +54.72% |
| `flm/layer` | `gemma4_e2b-swa-700` | `Latency MAD` | 13.88 µs | 7.43 µs | ⚪ -46.43% |
| `flm/prefill_attn` | `kind_attn-L_begin_0-L_end_512-max_l_1024-num_kv_heads_1` | `Latency MAD` | 5.08 µs | 6.69 µs | ⚪ +31.77% |
| `flm/prefill_attn` | `kind_swa-L_begin_512-L_end_1024-max_l_2048-num_kv_heads_1` | `Latency MAD` | 11.71 µs | 8.40 µs | ⚪ -28.31% |
| `mha_prefill_lxl` | `separate-core-causal-defaults` | `Latency MAD` | 57.63 µs | 20.98 µs | ⚪ -63.60% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 43.64 µs | 60.07 µs | ⚪ +37.66% |
| `mha_prefill_lxl` | `separate-core-unmasked-defaults` | `Latency MAD` | 121.87 µs | 87.29 µs | ⚪ -28.38% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 145.02 µs | 22.49 µs | ⚪ -84.49% |
| `mha_prefill_lxl` | `separate-projected-causal-defaults` | `Latency MAD` | 69.97 µs | 81.56 µs | ⚪ +16.57% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 69.63 µs | 35.04 µs | ⚪ -49.67% |
| `mha_prefill_lxl` | `separate-projected-unmasked-defaults` | `Latency MAD` | 40.51 µs | 37.02 µs | ⚪ -8.62% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 190.34 µs | 128.43 µs | ⚪ -32.52% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency` | 4995.45 µs | 4200.26 µs | 🟢 -15.92% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency MAD` | 0.64 µs | 2.26 µs | ⚪ +253.00% |
| `mha_prefill_lxl` | `single-core-causal-profile` | `Latency` | 6130.15 µs | 5260.60 µs | 🟢 -14.18% |
| `mha_prefill_lxl` | `single-core-causal-profile` | `Latency MAD` | 11.83 µs | 4.43 µs | ⚪ -62.57% |
| `mha_prefill_lxl` | `single-core-unmasked-defaults` | `Latency` | 4995.22 µs | 3530.34 µs | 🟢 -29.33% |
| `mha_prefill_lxl` | `single-core-unmasked-defaults` | `Latency MAD` | 1.50 µs | 3.13 µs | ⚪ +108.78% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency MAD` | 4.83 µs | 4.24 µs | ⚪ -12.14% |
| `mha_prefill_lxl` | `single-projected-causal-defaults` | `Latency MAD` | 5.00 µs | 3.89 µs | ⚪ -22.25% |
| `mha_prefill_lxl` | `single-projected-causal-profile` | `Latency MAD` | 208.03 µs | 641.52 µs | ⚪ +208.38% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency` | 5993.39 µs | 4679.71 µs | 🟢 -21.92% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency MAD` | 4.56 µs | 8.34 µs | ⚪ +82.76% |
| `mha_prefill_lxl` | `single-projected-unmasked-profile` | `Latency MAD` | 6.68 µs | 5.81 µs | ⚪ -13.05% |

