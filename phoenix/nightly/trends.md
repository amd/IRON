# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `embedding_gemma2` | `long_document` | `Latency` | 1744305.31 µs | 1854739.29 µs | 🔴 +6.33% |
| `granite` | `granite_4_2_3b_prompt_1024_tokens_1` | `TTFT` | 5.83 s | 5.54 s | 🟢 -5.05% |
| `granite` | `granite_4_2_3b_prompt_1024_tokens_40` | `TTFT` | 6.27 s | 5.86 s | 🟢 -6.47% |
| `llama` | `llama_3.2_3b-prompt_1024_tokens_40` | `TTFT` | 3.21 s | 3.03 s | 🟢 -5.52% |
| `llama` | `llama_3.2_3b-prompt_13_tokens_1` | `TTFT` | 1.65 s | 1.50 s | 🟢 -8.79% |
| `llama` | `llama_3.2_3b-prompt_13_tokens_40` | `TTFT` | 1.81 s | 1.69 s | 🟢 -6.68% |

