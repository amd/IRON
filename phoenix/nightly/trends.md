# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `embedding_gemma2` | `long_document` | `Latency` | 1725471.73 µs | 1610610.78 µs | 🟢 -6.66% |
| `llama` | `llama_3.2_3b-prompt_13_tokens_1` | `TTFT` | 1.82 s | 1.66 s | 🟢 -8.42% |
| `llama` | `llama_3.2_3b-prompt_13_tokens_40` | `TTFT` | 2.01 s | 1.75 s | 🟢 -13.22% |
| `long_context` | `llama_3.2_1b_each_step-65536` | `TTFT` | 16.21 s | 17.45 s | 🔴 +7.60% |

