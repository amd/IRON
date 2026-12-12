# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `granite` | `granite_4_2_3b_prompt_1024_tokens_1` | `TTFT` | 4.82 s | 5.68 s | 🔴 +17.90% |
| `granite` | `granite_4_2_3b_prompt_1024_tokens_40` | `TTFT` | 6.29 s | 5.22 s | 🟢 -16.91% |
| `granite` | `granite_4_2_3b_prompt_13_tokens_40` | `TTFT` | 4.89 s | 4.59 s | 🟢 -6.12% |
| `llama` | `llama_3.2_1b-prompt_1024_tokens_40` | `TPS` | 3.14 tokens/s | 3.36 tokens/s | 🟢 +6.96% |
| `llama` | `llama_3.2_3b-prompt_1024_tokens_1` | `TTFT` | 2.97 s | 2.79 s | 🟢 -6.20% |
| `llama` | `llama_3.2_3b-prompt_13_tokens_1` | `TTFT` | 1.66 s | 1.91 s | 🔴 +14.55% |

