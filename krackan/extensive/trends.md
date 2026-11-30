# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu2-AXPY-size_8388608-num_aie_columns_8-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 16.67 µs | 8.56 µs | ⚪ -48.64% |
| `Clamp` | `npu2-Clamp-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 4.79 µs | 4.00 µs | ⚪ -16.51% |
| `Copy` | `npu2-Copy-bench_flat_4mi` | `Latency MAD` | 2.29 µs | 2.79 µs | ⚪ +22.11% |
| `DepthwiseConv1d` | `npu2-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_8` | `Latency MAD` | 6.05 µs | 1.44 µs | ⚪ -76.24% |
| `ElementwiseAdd` | `npu2-ElementwiseAdd-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 1.58 µs | 6.43 µs | ⚪ +307.42% |
| `ElementwiseMul` | `npu2-ElementwiseMul-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 9.39 µs | 6.14 µs | ⚪ -34.61% |
| `Emit` | `npu2-Emit-eight_carried` | `Latency MAD` | 5.44 µs | 4.11 µs | ⚪ -24.32% |
| `GELU` | `npu2-GELU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 6.54 µs | 5.70 µs | ⚪ -12.88% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 10.10 µs | 18.98 µs | ⚪ +87.95% |
| `GEMV` | `npu2-GEMV-M_1536-K_12288-num_aie_columns_8-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 3.41 µs | 8.12 µs | ⚪ +137.85% |
| `GEMV` | `npu2-GEMV-M_2048-K_8192-num_aie_columns_8-tile_size_input_1-tile_size_output_256` | `Latency MAD` | 1.52 µs | 3.38 µs | ⚪ +121.67% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 5.57 µs | 6.06 µs | ⚪ +8.73% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 4.61 µs | 5.46 µs | ⚪ +18.35% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 4.89 µs | 7.68 µs | ⚪ +56.99% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 2.67 µs | 2.39 µs | ⚪ -10.32% |
| `Log` | `npu2-Log-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 71.28 µs | 27.51 µs | ⚪ -61.41% |
| `MHA` | `npu2-MHA-num_heads_1-seq_len_16384-num_pipelines_8` | `Latency MAD` | 64.33 µs | 78.75 µs | ⚪ +22.42% |
| `MHA` | `npu2-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_8` | `Latency MAD` | 106.59 µs | 114.35 µs | ⚪ +7.28% |
| `Magnitude` | `npu2-Magnitude-rows_4096-width_640-num_aie_columns_8` | `Latency MAD` | 1.30 µs | 7.03 µs | ⚪ +439.96% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Bandwidth` | 0.16 GB/s | 0.18 GB/s | 🟢 +7.22% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency` | 100.27 µs | 93.52 µs | 🟢 -6.73% |
| `Merge` | `npu2-Merge-rows_2048-placeholders_((258881, 2048), (258880, 2560))` | `Latency MAD` | 1.59 µs | 2.80 µs | ⚪ +76.64% |
| `PatchPositions` | `npu2-PatchPositions-rows_2560-out_height_672-out_width_912` | `Latency MAD` | 2.14 µs | 9.00 µs | ⚪ +320.54% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 1.63 µs | 2.55 µs | ⚪ +56.60% |
| `ReLU` | `npu2-ReLU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.77 µs | 2.91 µs | ⚪ -22.72% |
| `Resample` | `npu2-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 15.68 µs | 12.38 µs | ⚪ -21.05% |
| `RoPE` | `npu2-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 1.90 µs | 2.51 µs | ⚪ +32.13% |
| `RowwiseAdd` | `npu2-RowwiseAdd-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 4.23 µs | 3.18 µs | ⚪ -24.87% |
| `RowwiseMul` | `npu2-RowwiseMul-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 3.58 µs | 9.20 µs | ⚪ +156.82% |
| `Sample` | `npu2-Sample-llama` | `Latency MAD` | 1.72 µs | 1.49 µs | ⚪ -13.09% |
| `SelectiveScan` | `npu2-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 4.23 µs | 4.78 µs | ⚪ +12.91% |
| `SiLU` | `npu2-SiLU-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 3.83 µs | 6.25 µs | ⚪ +63.23% |
| `Sigmoid` | `npu2-Sigmoid-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 3.45 µs | 1.52 µs | ⚪ -55.81% |
| `Softmax` | `npu2-Softmax-rows_4096-cols_512-num_aie_columns_2-num_channels_2` | `Latency MAD` | 3.18 µs | 2.06 µs | ⚪ -35.01% |
| `Tanh` | `npu2-Tanh-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 1.63 µs | 2.89 µs | ⚪ +77.28% |
| `flm.DequantBFP` | `npu2-flm.DequantBFP-K_6144-N_1536` | `Latency MAD` | 12.87 µs | 15.25 µs | ⚪ +18.49% |
| `flm.LMHead` | `npu2-flm.LMHead-dim_1536-vocab_262144-softcap_30.0` | `Latency MAD` | 22.04 µs | 29.38 µs | ⚪ +33.27% |
| `flm/gemm` | `M_1024-K_1536-N_6144-epilogue_none` | `Latency MAD` | 1.74 µs | 10.05 µs | ⚪ +478.06% |
| `flm/gemm` | `npu2-M_1024-K_1536-N_6144-epilogue_none-rounding_conv_even` | `Latency MAD` | 7.19 µs | 8.47 µs | ⚪ +17.76% |
| `flm/gemm` | `npu2-M_1024-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 5.14 µs | 3.56 µs | ⚪ -30.76% |
| `flm/gemm` | `npu2-M_2048-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 17.45 µs | 13.18 µs | ⚪ -24.49% |
| `flm/layer` | `gemma4_e2b-global-700` | `Latency MAD` | 13.89 µs | 12.62 µs | ⚪ -9.12% |
| `flm/layer` | `gemma4_e2b-swa-700` | `Latency MAD` | 17.88 µs | 2.34 µs | ⚪ -86.89% |
| `flm/prefill_attn` | `kind_attn-L_begin_0-L_end_512-max_l_1024-num_kv_heads_1` | `Latency MAD` | 5.79 µs | 3.39 µs | ⚪ -41.43% |
| `flm/prefill_attn` | `kind_swa-L_begin_512-L_end_1024-max_l_2048-num_kv_heads_1` | `Latency MAD` | 8.28 µs | 5.69 µs | ⚪ -31.28% |
| `mha_prefill_lxl` | `separate-core-causal-defaults` | `Latency MAD` | 71.99 µs | 52.16 µs | ⚪ -27.55% |
| `mha_prefill_lxl` | `separate-core-unmasked-defaults` | `Latency MAD` | 19.79 µs | 67.56 µs | ⚪ +241.36% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 25.55 µs | 35.08 µs | ⚪ +37.31% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 20.64 µs | 42.67 µs | ⚪ +106.69% |
| `mha_prefill_lxl` | `separate-projected-unmasked-defaults` | `Latency MAD` | 9.04 µs | 69.44 µs | ⚪ +668.04% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 69.80 µs | 29.77 µs | ⚪ -57.35% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency MAD` | 1005.03 µs | 1.82 µs | ⚪ -99.82% |
| `mha_prefill_lxl` | `single-core-causal-profile` | `Latency` | 6986.84 µs | 5217.84 µs | 🟢 -25.32% |
| `mha_prefill_lxl` | `single-core-unmasked-defaults` | `Latency MAD` | 1.67 µs | 2.58 µs | ⚪ +54.17% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency` | 5640.19 µs | 4672.74 µs | 🟢 -17.15% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency MAD` | 309.64 µs | 5.98 µs | ⚪ -98.07% |
| `mha_prefill_lxl` | `single-projected-causal-profile` | `Latency MAD` | 7.66 µs | 8.05 µs | ⚪ +5.10% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency` | 5996.10 µs | 4661.59 µs | 🟢 -22.26% |
| `mha_prefill_lxl` | `single-projected-unmasked-profile` | `Latency MAD` | 350.93 µs | 5.41 µs | ⚪ -98.46% |

