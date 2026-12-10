# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `gemma4` | `gemma4-long-40` | `TPS` | 6.02 tokens/s | 5.55 tokens/s | 🔴 -7.80% |
| `gemma4` | `gemma4-long-40` | `TTFT` | 4.72 s | 5.51 s | 🔴 +16.80% |
| `gemma4` | `gemma4-short-1` | `TTFT` | 4.53 s | 5.14 s | 🔴 +13.47% |
| `granite` | `granite_4_2_3b_prompt_13_tokens_40` | `TTFT` | 1.79 s | 2.00 s | 🔴 +11.56% |
| `granite_hybrid` | `granite_4_0_h_1b_prompt_1024_tokens_40` | `TTFT` | 5.32 s | 5.66 s | 🔴 +6.37% |
| `llama` | `llama_3.2_1b-prompt_13_tokens_1` | `TTFT` | 0.49 s | 0.53 s | 🔴 +7.34% |

