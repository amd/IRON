# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `granite_hybrid` | `granite_4_0_h_1b_prompt_1024_tokens_1` | `TTFT` | 5.00 s | 5.27 s | 🔴 +5.38% |
| `llama` | `llama_3.2_1b-prompt_1024_tokens_1` | `TTFT` | 0.56 s | 0.53 s | 🟢 -6.22% |
| `llama` | `llama_3.2_1b-prompt_13_tokens_40` | `TTFT` | 0.52 s | 0.49 s | 🟢 -5.06% |
| `llama` | `llama_3.2_3b-prompt_13_tokens_1` | `TTFT` | 1.21 s | 1.27 s | 🔴 +5.52% |

