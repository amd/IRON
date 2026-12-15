# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `embedding_gemma2` | `long_document` | `Latency` | 1741370.78 µs | 1598572.71 µs | 🟢 -8.20% |
| `llama` | `llama_3.2_3b-prompt_13_tokens_1` | `TTFT` | 1.65 s | 1.87 s | 🔴 +13.07% |
| `llama` | `llama_3.2_3b-prompt_13_tokens_40` | `TTFT` | 1.48 s | 1.61 s | 🔴 +9.11% |

