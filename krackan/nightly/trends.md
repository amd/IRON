# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `granite` | `granite_4_2_3b_prompt_13_tokens_1` | `TTFT` | 2.02 s | 1.84 s | 🟢 -8.97% |
| `granite` | `granite_4_2_3b_prompt_13_tokens_40` | `TTFT` | 1.83 s | 2.00 s | 🔴 +9.12% |
| `llama` | `llama_3.2_3b-prompt_13_tokens_1` | `TTFT` | 1.27 s | 1.21 s | 🟢 -5.18% |
| `llama` | `llama_3.2_3b-prompt_13_tokens_40` | `TTFT` | 1.34 s | 1.25 s | 🟢 -6.57% |

