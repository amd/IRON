# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `granite` | `granite_4_2_3b_prompt_1024_tokens_40` | `TTFT` | 6.33 s | 5.71 s | 🟢 -9.76% |
| `llama` | `llama_3.2_3b-prompt_1024_tokens_40` | `TTFT` | 3.25 s | 2.56 s | 🟢 -21.39% |
| `llama` | `llama_3.2_3b-prompt_13_tokens_1` | `TTFT` | 1.80 s | 1.95 s | 🔴 +8.03% |
| `llama` | `llama_3.2_3b-prompt_13_tokens_40` | `TTFT` | 1.86 s | 1.58 s | 🟢 -15.26% |

