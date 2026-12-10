# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `granite` | `granite_4_2_3b_prompt_1024_tokens_1` | `TTFT` | 5.78 s | 4.71 s | 🟢 -18.51% |
| `granite` | `granite_4_2_3b_prompt_1024_tokens_40` | `TTFT` | 5.46 s | 6.25 s | 🔴 +14.58% |
| `llama` | `llama_3.2_3b-prompt_13_tokens_40` | `TTFT` | 1.73 s | 2.01 s | 🔴 +16.33% |
| `long_context` | `llama_3.2_1b_each_step-65536` | `TTFT` | 17.47 s | 16.21 s | 🟢 -7.18% |

