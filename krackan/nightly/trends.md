# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `granite_hybrid` | `granite_4_0_h_1b_prompt_13_tokens_40` | `TTFT` | 4.11 s | 4.32 s | 🔴 +5.12% |
| `llama` | `llama_3.2_1b-prompt_1024_tokens_40` | `TTFT` | 0.79 s | 0.73 s | 🟢 -7.53% |
| `llama` | `llama_3.2_1b-prompt_13_tokens_40` | `TTFT` | 0.49 s | 0.53 s | 🔴 +7.37% |
| `llama` | `llama_3.2_3b-prompt_13_tokens_1` | `TTFT` | 1.22 s | 1.14 s | 🟢 -6.29% |

