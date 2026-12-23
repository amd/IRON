# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu2-AXPY-size_8388608-num_aie_columns_8-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 2.12 µs | 16.97 µs | ⚪ +699.06% |
| `Clamp` | `npu2-Clamp-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 2.57 µs | 2.04 µs | ⚪ -20.66% |
| `Copy` | `npu2-Copy-bench_flat_4mi` | `Latency MAD` | 1.87 µs | 2.19 µs | ⚪ +17.12% |
| `DepthwiseConv1d` | `npu2-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_8` | `Latency MAD` | 7.23 µs | 1.71 µs | ⚪ -76.39% |
| `ElementwiseAdd` | `npu2-ElementwiseAdd-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 13.84 µs | 1.62 µs | ⚪ -88.30% |
| `ElementwiseMul` | `npu2-ElementwiseMul-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 8.07 µs | 11.16 µs | ⚪ +38.32% |
| `Emit` | `npu2-Emit-eight_carried` | `Latency MAD` | 4.05 µs | 3.36 µs | ⚪ -17.08% |
| `GELU` | `npu2-GELU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 9.51 µs | 0.93 µs | ⚪ -90.26% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Bandwidth` | 10.04 GB/s | 10.67 GB/s | 🟢 +6.21% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Latency` | 3445.44 µs | 3243.98 µs | 🟢 -5.85% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Latency MAD` | 6.74 µs | 10.37 µs | ⚪ +53.97% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Throughput` | 5609.55 GOP/s | 5957.92 GOP/s | 🟢 +6.21% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 26.15 µs | 13.11 µs | ⚪ -49.88% |
| `GEMV` | `npu2-GEMV-M_1536-K_12288-num_aie_columns_8-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 4.65 µs | 22.91 µs | ⚪ +392.24% |
| `GEMV` | `npu2-GEMV-M_2048-K_8192-num_aie_columns_8-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 2.82 µs | 1.11 µs | ⚪ -60.66% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 15.50 µs | 7.64 µs | ⚪ -50.72% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 9.53 µs | 15.73 µs | ⚪ +65.08% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 6.52 µs | 2.10 µs | ⚪ -67.78% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 5.30 µs | 3.84 µs | ⚪ -27.60% |
| `Limbs` | `npu2-Limbs-rows_4096-line_320-num_aie_columns_8` | `Latency MAD` | 2.37 µs | 7.73 µs | ⚪ +225.65% |
| `Log` | `npu2-Log-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 8.48 µs | 10.11 µs | ⚪ +19.20% |
| `MHA` | `npu2-MHA-num_heads_1-seq_len_16384-num_pipelines_8` | `Latency MAD` | 88.64 µs | 55.58 µs | ⚪ -37.30% |
| `MHA` | `npu2-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_8` | `Latency MAD` | 112.58 µs | 136.81 µs | ⚪ +21.52% |
| `Magnitude` | `npu2-Magnitude-rows_4096-width_640-num_aie_columns_8` | `Latency MAD` | 5.15 µs | 1.87 µs | ⚪ -63.71% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 5.82 µs | 1.57 µs | ⚪ -73.04% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 1.98 µs | 1.87 µs | ⚪ -5.57% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 3.81 µs | 4.83 µs | ⚪ +26.83% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 4.86 µs | 6.62 µs | ⚪ +36.28% |
| `ReLU` | `npu2-ReLU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 2.70 µs | 1.64 µs | ⚪ -39.26% |
| `Resample` | `npu2-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 26.35 µs | 23.24 µs | ⚪ -11.80% |
| `ResampleTaps` | `npu2-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 1.16 µs | 2.18 µs | ⚪ +88.72% |
| `RoPE` | `npu2-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 2.64 µs | 1.23 µs | ⚪ -53.34% |
| `RowwiseAdd` | `npu2-RowwiseAdd-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 5.46 µs | 17.03 µs | ⚪ +211.93% |
| `RowwiseMul` | `npu2-RowwiseMul-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 9.02 µs | 10.66 µs | ⚪ +18.11% |
| `Sample` | `npu2-Sample-llama` | `Latency MAD` | 3.95 µs | 6.70 µs | ⚪ +69.64% |
| `SelectiveScan` | `npu2-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency` | 1435.38 µs | 1508.43 µs | 🔴 +5.09% |
| `SelectiveScan` | `npu2-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 5.05 µs | 11.24 µs | ⚪ +122.31% |
| `SiLU` | `npu2-SiLU-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 2.41 µs | 4.32 µs | ⚪ +78.84% |
| `Sigmoid` | `npu2-Sigmoid-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 2.05 µs | 3.05 µs | ⚪ +48.88% |
| `Softmax` | `npu2-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 7.33 µs | 0.98 µs | ⚪ -86.61% |
| `Tanh` | `npu2-Tanh-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 2.95 µs | 3.63 µs | ⚪ +23.10% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Bandwidth` | 4.18 GB/s | 5.00 GB/s | 🟢 +19.65% |
| `copy_gather` | `test_a_prompt_chunk_s_rows_are_gathered_each_call` | `Latency` | 501.49 µs | 419.12 µs | 🟢 -16.43% |
| `flm.DequantBFP` | `npu2-flm.DequantBFP-K_6144-N_1536` | `Latency MAD` | 5.74 µs | 12.01 µs | ⚪ +109.16% |
| `flm.LMHead` | `npu2-flm.LMHead-dim_1536-vocab_262144-softcap_30.0` | `Latency MAD` | 22.77 µs | 27.31 µs | ⚪ +19.91% |
| `flm/gemm` | `M_1024-K_1536-N_6144-epilogue_none` | `Latency MAD` | 2.42 µs | 2.90 µs | ⚪ +19.63% |
| `flm/gemm` | `npu2-M_1024-K_1536-N_6144-epilogue_none-rounding_conv_even` | `Latency MAD` | 3.06 µs | 1.97 µs | ⚪ -35.66% |
| `flm/gemm` | `npu2-M_1024-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 7.74 µs | 6.11 µs | ⚪ -21.16% |
| `flm/gemm` | `npu2-M_2048-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 6.18 µs | 12.66 µs | ⚪ +104.79% |
| `flm/layer` | `gemma4_e2b-global-700` | `Latency MAD` | 2.95 µs | 8.31 µs | ⚪ +182.09% |
| `flm/layer` | `gemma4_e2b-swa-700` | `Latency MAD` | 4.03 µs | 9.19 µs | ⚪ +127.84% |
| `flm/prefill_attn` | `kind_attn-L_begin_0-L_end_512-max_l_1024-num_kv_heads_1` | `Latency MAD` | 4.68 µs | 6.22 µs | ⚪ +32.85% |
| `mha_prefill_lxl` | `separate-core-causal-defaults` | `Latency MAD` | 135.80 µs | 28.15 µs | ⚪ -79.27% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 170.82 µs | 51.30 µs | ⚪ -69.97% |
| `mha_prefill_lxl` | `separate-core-unmasked-defaults` | `Latency MAD` | 52.30 µs | 169.99 µs | ⚪ +225.00% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 35.16 µs | 23.55 µs | ⚪ -33.02% |
| `mha_prefill_lxl` | `separate-projected-causal-defaults` | `Latency MAD` | 37.24 µs | 46.59 µs | ⚪ +25.11% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 20.30 µs | 121.76 µs | ⚪ +499.65% |
| `mha_prefill_lxl` | `separate-projected-unmasked-defaults` | `Latency MAD` | 29.05 µs | 38.41 µs | ⚪ +32.23% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 99.28 µs | 80.89 µs | ⚪ -18.53% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency` | 5996.28 µs | 4387.83 µs | 🟢 -26.82% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency MAD` | 1.17 µs | 155.83 µs | ⚪ +13247.02% |
| `mha_prefill_lxl` | `single-core-causal-profile` | `Latency MAD` | 1069.21 µs | 4.85 µs | ⚪ -99.55% |
| `mha_prefill_lxl` | `single-core-unmasked-defaults` | `Latency` | 4995.51 µs | 3551.18 µs | 🟢 -28.91% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency` | 5995.69 µs | 4729.55 µs | 🟢 -21.12% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency MAD` | 2.90 µs | 7.82 µs | ⚪ +169.61% |
| `mha_prefill_lxl` | `single-projected-causal-defaults` | `Latency MAD` | 1.61 µs | 5.77 µs | ⚪ +257.47% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency MAD` | 4.35 µs | 6.54 µs | ⚪ +50.33% |
| `mha_prefill_lxl` | `single-projected-unmasked-profile` | `Latency MAD` | 6.36 µs | 4.69 µs | ⚪ -26.22% |

