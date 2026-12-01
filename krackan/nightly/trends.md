# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `granite` | `granite_4_2_3b_prompt_1024_tokens_1` | `TTFT` | 2.92 s | 2.77 s | 🟢 -5.26% |
| `granite` | `granite_4_2_3b_prompt_13_tokens_1` | `TTFT` | 2.00 s | 1.83 s | 🟢 -8.74% |
| `llama` | `llama_3.2_3b-prompt_1024_tokens_40` | `TTFT` | 2.12 s | 2.38 s | 🔴 +12.11% |
| `llama` | `llama_3.2_3b-prompt_13_tokens_1` | `TTFT` | 1.23 s | 1.17 s | 🟢 -5.08% |

