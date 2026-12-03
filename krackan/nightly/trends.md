# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `granite` | `granite_4_2_3b_prompt_13_tokens_1` | `TTFT` | 1.83 s | 2.02 s | 🔴 +10.47% |
| `granite_hybrid` | `granite_4_0_h_1b_prompt_1024_tokens_40` | `TTFT` | 5.47 s | 5.79 s | 🔴 +5.85% |
| `llama` | `llama_3.2_1b-prompt_1024_tokens_1` | `TTFT` | 0.53 s | 0.57 s | 🔴 +6.22% |
| `llama` | `llama_3.2_3b-prompt_13_tokens_1` | `TTFT` | 1.17 s | 1.23 s | 🔴 +5.05% |
| `llama` | `llama_3.2_3b-prompt_13_tokens_40` | `TTFT` | 1.27 s | 1.18 s | 🟢 -7.37% |

