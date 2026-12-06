# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `granite_hybrid` | `granite_4_0_h_1b_prompt_13_tokens_1` | `TTFT` | 4.15 s | 4.42 s | 🔴 +6.42% |
| `llama` | `llama_3.2_1b-prompt_1024_tokens_40` | `TTFT` | 0.79 s | 0.75 s | 🟢 -5.48% |
| `llama` | `llama_3.2_3b-prompt_1024_tokens_40` | `TTFT` | 2.30 s | 2.48 s | 🔴 +7.68% |
| `llama` | `llama_3.2_3b-prompt_13_tokens_1` | `TTFT` | 1.17 s | 1.27 s | 🔴 +8.98% |
| `llama` | `llama_3.2_3b-prompt_13_tokens_40` | `TTFT` | 1.24 s | 1.34 s | 🔴 +7.78% |

