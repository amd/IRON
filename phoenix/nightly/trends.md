# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `llama` | `llama_3.2_3b-prompt_1024_tokens_40` | `TTFT` | 2.56 s | 3.19 s | 🔴 +24.88% |
| `llama` | `llama_3.2_3b-prompt_13_tokens_1` | `TTFT` | 1.95 s | 1.69 s | 🟢 -13.09% |
| `llama` | `llama_3.2_3b-prompt_13_tokens_40` | `TTFT` | 1.58 s | 1.74 s | 🔴 +10.07% |

