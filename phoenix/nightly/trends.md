# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `embedding_gemma2` | `past_the_window` | `Latency` | 3042424.88 µs | 2867967.13 µs | 🟢 -5.73% |
| `llama` | `llama_3.2_3b-prompt_13_tokens_1` | `TTFT` | 1.86 s | 1.65 s | 🟢 -11.31% |
| `llama` | `llama_3.2_3b-prompt_13_tokens_40` | `TTFT` | 1.95 s | 1.81 s | 🟢 -7.27% |

