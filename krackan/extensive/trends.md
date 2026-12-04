# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `AXPY` | `npu2-AXPY-size_8388608-num_aie_columns_8-tile_size_4096-scalar_factor_3.0` | `Latency MAD` | 2.78 µs | 2.22 µs | ⚪ -20.00% |
| `Clamp` | `npu2-Clamp-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096-low_-0.75-high_1.25` | `Latency MAD` | 5.08 µs | 6.12 µs | ⚪ +20.39% |
| `Copy` | `npu2-Copy-bench_flat_4mi` | `Latency MAD` | 2.95 µs | 2.70 µs | ⚪ -8.32% |
| `DepthwiseConv1d` | `npu2-DepthwiseConv1d-rows_768-channels_1024-num_aie_columns_8` | `Latency MAD` | 4.43 µs | 1.53 µs | ⚪ -65.54% |
| `ElementwiseAdd` | `npu2-ElementwiseAdd-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 2.54 µs | 7.98 µs | ⚪ +213.64% |
| `ElementwiseMul` | `npu2-ElementwiseMul-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 3.72 µs | 4.00 µs | ⚪ +7.52% |
| `Emit` | `npu2-Emit-eight_carried` | `Latency MAD` | 3.24 µs | 4.41 µs | ⚪ +35.99% |
| `GELU` | `npu2-GELU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 2.66 µs | 12.03 µs | ⚪ +353.01% |
| `GEMM` | `npu2-GEMM-M_1024-K_1536-N_6144` | `Latency MAD` | 225.63 µs | 14.01 µs | ⚪ -93.79% |
| `GEMM` | `npu2-GEMM-M_2048-K_2048-N_2048-b_col_maj_True` | `Latency MAD` | 10.24 µs | 44.53 µs | ⚪ +334.69% |
| `GEMV` | `npu2-GEMV-M_1536-K_12288-num_aie_columns_8-tile_size_input_1-tile_size_output_64` | `Latency MAD` | 2.73 µs | 1.93 µs | ⚪ -29.06% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_1024` | `Latency MAD` | 16.38 µs | 1.26 µs | ⚪ -92.29% |
| `GEMV` | `npu2-GEMV-M_8192-K_2048-num_aie_columns_8-tile_size_input_4-tile_size_output_512-num_channels_2` | `Latency MAD` | 7.13 µs | 1.15 µs | ⚪ -83.90% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 6.02 µs | 2.95 µs | ⚪ -51.04% |
| `LayerNorm` | `npu2-LayerNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 1.98 µs | 4.46 µs | ⚪ +125.57% |
| `Limbs` | `npu2-Limbs-rows_4096-line_320-num_aie_columns_8` | `Latency MAD` | 8.32 µs | 9.22 µs | ⚪ +10.83% |
| `MHA` | `npu2-MHA-num_heads_1-seq_len_16384-num_pipelines_8` | `Latency MAD` | 35.69 µs | 25.50 µs | ⚪ -28.55% |
| `MHA` | `npu2-MHA-num_heads_8-num_KV_heads_2-seq_len_16384-num_pipelines_8` | `Latency MAD` | 118.91 µs | 105.16 µs | ⚪ -11.56% |
| `Magnitude` | `npu2-Magnitude-rows_4096-width_640-num_aie_columns_8` | `Latency MAD` | 1.10 µs | 6.30 µs | ⚪ +473.80% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096-weighted_True` | `Latency MAD` | 3.57 µs | 7.38 µs | ⚪ +106.99% |
| `RMSNorm` | `npu2-RMSNorm-rows_2048-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 2.29 µs | 3.18 µs | ⚪ +38.97% |
| `ReLU` | `npu2-ReLU-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 11.29 µs | 2.58 µs | ⚪ -77.18% |
| `Resample` | `npu2-Resample-height_3024-width_4032-out_height_672-out_width_912` | `Latency MAD` | 35.68 µs | 23.31 µs | ⚪ -34.66% |
| `ResampleTaps` | `npu2-ResampleTaps-in_size_4032-out_size_912` | `Latency MAD` | 22.51 µs | 3.45 µs | ⚪ -84.66% |
| `RoPE` | `npu2-RoPE-rows_4096-cols_512-angle_rows_8` | `Latency MAD` | 2.37 µs | 3.06 µs | ⚪ +28.95% |
| `RowwiseAdd` | `npu2-RowwiseAdd-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 6.76 µs | 2.86 µs | ⚪ -57.67% |
| `RowwiseMul` | `npu2-RowwiseMul-rows_2048-num_aie_columns_4-num_channels_2-tile_size_4096` | `Latency MAD` | 10.12 µs | 12.22 µs | ⚪ +20.74% |
| `Sample` | `npu2-Sample-llama` | `Latency MAD` | 2.26 µs | 0.99 µs | ⚪ -56.22% |
| `SelectiveScan` | `npu2-SelectiveScan-rows_64-heads_16-head_dim_64-state_size_64-groups_2` | `Latency MAD` | 15.68 µs | 11.69 µs | ⚪ -25.43% |
| `SiLU` | `npu2-SiLU-size_8388608-num_aie_columns_8-tile_size_4096` | `Latency MAD` | 5.16 µs | 5.70 µs | ⚪ +10.37% |
| `Sigmoid` | `npu2-Sigmoid-size_8388608-num_aie_columns_8-num_channels_2-tile_size_4096` | `Latency MAD` | 4.51 µs | 1.79 µs | ⚪ -60.27% |
| `flm.DequantBFP` | `npu2-flm.DequantBFP-K_6144-N_1536` | `Latency MAD` | 12.22 µs | 13.93 µs | ⚪ +14.02% |
| `flm.LMHead` | `npu2-flm.LMHead-dim_1536-vocab_262144-softcap_30.0` | `Latency MAD` | 24.59 µs | 26.05 µs | ⚪ +5.97% |
| `flm/gemm` | `M_1024-K_1536-N_6144-epilogue_none` | `Latency MAD` | 2.64 µs | 0.83 µs | ⚪ -68.66% |
| `flm/gemm` | `npu2-M_1024-K_1536-N_6144-epilogue_none-rounding_conv_even` | `Latency MAD` | 3.74 µs | 1.50 µs | ⚪ -59.96% |
| `flm/gemm` | `npu2-M_1024-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 4.19 µs | 5.23 µs | ⚪ +24.87% |
| `flm/gemm` | `npu2-M_2048-K_2560-N_10240-epilogue_none-rounding_conv_even` | `Latency MAD` | 19.04 µs | 208.13 µs | ⚪ +993.30% |
| `flm/layer` | `gemma4_e2b-swa-700` | `Latency MAD` | 10.87 µs | 10.15 µs | ⚪ -6.54% |
| `flm/prefill_attn` | `kind_attn-L_begin_0-L_end_512-max_l_1024-num_kv_heads_1` | `Latency MAD` | 16.39 µs | 7.17 µs | ⚪ -56.25% |
| `flm/prefill_attn` | `kind_swa-L_begin_512-L_end_1024-max_l_2048-num_kv_heads_1` | `Latency MAD` | 6.49 µs | 9.15 µs | ⚪ +40.96% |
| `mha_prefill_lxl` | `separate-core-causal-defaults` | `Latency MAD` | 71.26 µs | 75.85 µs | ⚪ +6.44% |
| `mha_prefill_lxl` | `separate-core-causal-profile` | `Latency MAD` | 116.43 µs | 40.20 µs | ⚪ -65.47% |
| `mha_prefill_lxl` | `separate-core-unmasked-defaults` | `Latency MAD` | 47.47 µs | 109.21 µs | ⚪ +130.09% |
| `mha_prefill_lxl` | `separate-core-unmasked-profile` | `Latency MAD` | 56.48 µs | 33.58 µs | ⚪ -40.54% |
| `mha_prefill_lxl` | `separate-projected-causal-defaults` | `Latency MAD` | 61.00 µs | 27.26 µs | ⚪ -55.31% |
| `mha_prefill_lxl` | `separate-projected-causal-profile` | `Latency MAD` | 36.55 µs | 66.69 µs | ⚪ +82.47% |
| `mha_prefill_lxl` | `separate-projected-unmasked-defaults` | `Latency MAD` | 107.84 µs | 42.05 µs | ⚪ -61.00% |
| `mha_prefill_lxl` | `separate-projected-unmasked-profile` | `Latency MAD` | 35.43 µs | 86.01 µs | ⚪ +142.74% |
| `mha_prefill_lxl` | `single-core-causal-defaults` | `Latency MAD` | 882.77 µs | 3.09 µs | ⚪ -99.65% |
| `mha_prefill_lxl` | `single-core-causal-profile` | `Latency MAD` | 424.94 µs | 31.46 µs | ⚪ -92.60% |
| `mha_prefill_lxl` | `single-core-unmasked-defaults` | `Latency MAD` | 3.34 µs | 370.54 µs | ⚪ +10992.47% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency` | 5995.92 µs | 4683.54 µs | 🟢 -21.89% |
| `mha_prefill_lxl` | `single-core-unmasked-profile` | `Latency MAD` | 3.84 µs | 2.88 µs | ⚪ -25.01% |
| `mha_prefill_lxl` | `single-projected-causal-defaults` | `Latency` | 6322.16 µs | 5405.03 µs | 🟢 -14.51% |
| `mha_prefill_lxl` | `single-projected-causal-defaults` | `Latency MAD` | 6.22 µs | 4.11 µs | ⚪ -33.99% |
| `mha_prefill_lxl` | `single-projected-causal-profile` | `Latency MAD` | 14.24 µs | 6.39 µs | ⚪ -55.15% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency` | 5992.13 µs | 4673.27 µs | 🟢 -22.01% |
| `mha_prefill_lxl` | `single-projected-unmasked-defaults` | `Latency MAD` | 7.32 µs | 2.18 µs | ⚪ -70.19% |
| `mha_prefill_lxl` | `single-projected-unmasked-profile` | `Latency MAD` | 22.29 µs | 7.38 µs | ⚪ -66.87% |

