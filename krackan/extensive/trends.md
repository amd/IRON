# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu2-AXPY-size_8388608-num_aie_columns_8-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 12.29 µs | 10.88 µs | ⚪ -11.49% |
| `Clamp` | `npu2-Clamp-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 10.73 µs | 8.57 µs | ⚪ -20.09% |
| `Copy` | `npu2-Copy-bench_flat_4mi` | `Latency MAD` | 4.58 µs | 5.80 µs | ⚪ +26.69% |
| `DepthwiseConv1d` | `npu2-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_8` | `Latency MAD` | 1.65 µs | 12.47 µs | ⚪ +656.55% |
| `ElementwiseAdd` | `npu2-ElementwiseAdd-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 2.98 µs | 4.19 µs | ⚪ +40.93% |
| `ElementwiseMul` | `npu2-ElementwiseMul-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 2.62 µs | 15.59 µs | ⚪ +494.06% |
| `Emit` | `npu2-Emit-eight_carried` | `Latency MAD` | 3.22 µs | 3.82 µs | ⚪ +18.72% |
| `GELU` | `npu2-GELU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.13 µs | 3.67 µs | ⚪ +17.45% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Bandwidth` | 10.69 GB/s | 11.69 GB/s | 🟢 +9.36% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Latency` | 3236.76 µs | 2959.69 µs | 🟢 -8.56% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Latency MAD` | 10.96 µs | 12.89 µs | ⚪ +17.59% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Throughput` | 5971.21 GOP/s | 6530.18 GOP/s | 🟢 +9.36% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 75.03 µs | 888.95 µs | ⚪ +1084.83% |
| `GEMV` | `npu2-GEMV-M_1536-K_12288-num_aie_columns_8-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 11.93 µs | 16.62 µs | ⚪ +39.35% |
| `GEMV` | `npu2-GEMV-M_2048-K_8192-num_aie_columns_8-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 5.30 µs | 3.16 µs | ⚪ -40.46% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 8.07 µs | 1.41 µs | ⚪ -82.50% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 5.00 µs | 6.08 µs | ⚪ +21.62% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 5.92 µs | 2.71 µs | ⚪ -54.31% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 5.39 µs | 2.18 µs | ⚪ -59.44% |
| `Limbs` | `npu2-Limbs-rows_4096-line_320-num_aie_columns_8` | `Latency MAD` | 11.50 µs | 5.04 µs | ⚪ -56.14% |
| `Log` | `npu2-Log-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.80 µs | 2.75 µs | ⚪ -27.66% |
| `MHA` | `npu2-MHA-num_heads_1-seq_len_16384-num_pipelines_8` | `Latency MAD` | 80.38 µs | 25.59 µs | ⚪ -68.16% |
| `MHA` | `npu2-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_8` | `Latency MAD` | 106.99 µs | 123.20 µs | ⚪ +15.16% |
| `Magnitude` | `npu2-Magnitude-rows_4096-width_640-num_aie_columns_8` | `Latency MAD` | 8.52 µs | 4.00 µs | ⚪ -53.06% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 4.28 µs | 2.45 µs | ⚪ -42.73% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 9.72 µs | 6.99 µs | ⚪ -28.13% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 3.26 µs | 3.54 µs | ⚪ +8.58% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 1.75 µs | 5.55 µs | ⚪ +216.22% |
| `ReLU` | `npu2-ReLU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 1.27 µs | 4.65 µs | ⚪ +265.84% |
| `Resample` | `npu2-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 32.89 µs | 66.02 µs | ⚪ +100.72% |
| `ResampleTaps` | `npu2-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 4.74 µs | 3.54 µs | ⚪ -25.37% |
| `RoPE` | `npu2-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 2.32 µs | 2.53 µs | ⚪ +9.29% |
| `RowwiseAdd` | `npu2-RowwiseAdd-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 2.75 µs | 2.97 µs | ⚪ +7.84% |
| `RowwiseMul` | `npu2-RowwiseMul-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 6.31 µs | 8.27 µs | ⚪ +31.05% |
| `Sample` | `npu2-Sample-llama` | `Latency MAD` | 2.64 µs | 1.68 µs | ⚪ -36.38% |
| `SelectiveScan` | `npu2-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 6.30 µs | 8.21 µs | ⚪ +30.40% |
| `SiLU` | `npu2-SiLU-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 3.03 µs | 5.97 µs | ⚪ +97.34% |
| `Sigmoid` | `npu2-Sigmoid-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 4.08 µs | 5.22 µs | ⚪ +28.02% |
| `Softmax` | `npu2-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 2.01 µs | 4.41 µs | ⚪ +119.55% |
| `Tanh` | `npu2-Tanh-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 4.17 µs | 3.30 µs | ⚪ -20.90% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Bandwidth` | 4.74 GB/s | 4.99 GB/s | 🟢 +5.32% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Latency` | 442.37 µs | 420.01 µs | 🟢 -5.06% |
| `flm.LMHead` | `npu2-flm.LMHead-dim_1536-vocab_262144-softcap_30.0` | `Latency MAD` | 32.46 µs | 39.73 µs | ⚪ +22.41% |
| `flm/gemm` | `M_1024-K_1536-N_6144-epilogue_none` | `Latency MAD` | 1.86 µs | 0.98 µs | ⚪ -47.15% |
| `flm/gemm` | `npu2-M_1024-K_1536-N_6144-epilogue_none-rounding_conv_even` | `Latency MAD` | 6.42 µs | 4.56 µs | ⚪ -29.01% |
| `flm/gemm` | `npu2-M_1024-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 6.78 µs | 4.03 µs | ⚪ -40.57% |
| `flm/layer` | `gemma4_e2b-global-700` | `Latency MAD` | 17.15 µs | 14.96 µs | ⚪ -12.74% |
| `flm/layer` | `gemma4_e2b-swa-700` | `Latency MAD` | 1.89 µs | 9.47 µs | ⚪ +400.00% |
| `flm/prefill_attn` | `kind_attn-L_begin_0-L_end_512-max_l_1024-num_kv_heads_1` | `Latency MAD` | 15.40 µs | 7.14 µs | ⚪ -53.63% |
| `flm/prefill_attn` | `kind_swa-L_begin_512-L_end_1024-max_l_2048-num_kv_heads_1` | `Latency MAD` | 2.51 µs | 5.63 µs | ⚪ +124.23% |
| `mha_prefill_lxl` | `separate-core-causal-defaults` | `Latency MAD` | 89.07 µs | 46.67 µs | ⚪ -47.60% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 60.11 µs | 337.98 µs | ⚪ +462.28% |
| `mha_prefill_lxl` | `separate-core-unmasked-defaults` | `Latency MAD` | 90.57 µs | 22.48 µs | ⚪ -75.18% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 189.11 µs | 22.51 µs | ⚪ -88.10% |
| `mha_prefill_lxl` | `separate-projected-causal-defaults` | `Latency MAD` | 48.89 µs | 91.12 µs | ⚪ +86.39% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 49.27 µs | 78.07 µs | ⚪ +58.44% |
| `mha_prefill_lxl` | `separate-projected-unmasked-defaults` | `Latency MAD` | 250.96 µs | 36.10 µs | ⚪ -85.62% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 47.82 µs | 101.04 µs | ⚪ +111.28% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency MAD` | 3.97 µs | 2.64 µs | ⚪ -33.47% |
| `mha_prefill_lxl` | `single-core-causal-profile` | `Latency MAD` | 9.79 µs | 71.53 µs | ⚪ +630.32% |
| `mha_prefill_lxl` | `single-core-unmasked-defaults` | `Latency MAD` | 1.87 µs | 3.34 µs | ⚪ +78.57% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency MAD` | 7.20 µs | 5.17 µs | ⚪ -28.18% |
| `mha_prefill_lxl` | `single-projected-causal-defaults` | `Latency MAD` | 10.61 µs | 699.35 µs | ⚪ +6491.07% |
| `mha_prefill_lxl` | `single-projected-causal-profile` | `Latency` | 8114.25 µs | 7367.50 µs | 🟢 -9.20% |
| `mha_prefill_lxl` | `single-projected-causal-profile` | `Latency MAD` | 155.92 µs | 8.11 µs | ⚪ -94.80% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency` | 4681.56 µs | 5593.62 µs | 🔴 +19.48% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency MAD` | 3.01 µs | 6.00 µs | ⚪ +99.47% |
| `mha_prefill_lxl` | `single-projected-unmasked-profile` | `Latency MAD` | 5.99 µs | 7.17 µs | ⚪ +19.72% |

