# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `embedding_gemma2` | `name_living_room` | `Latency` | 1522375.08 µs | 1605171.55 µs | 🔴 +5.44% |
| `embedding_gemma2` | `past_the_window` | `Latency` | 2904801.94 µs | 3074063.57 µs | 🔴 +5.83% |
| `llama` | `llama_3.2_1b-prompt_1024_tokens_40` | `TPS` | 3.10 tokens/s | 3.26 tokens/s | 🟢 +5.00% |
| `llama` | `llama_3.2_1b-prompt_13_tokens_40` | `TTFT` | 1.61 s | 1.70 s | 🔴 +5.66% |
| `llama` | `llama_3.2_3b-prompt_13_tokens_1` | `TTFT` | 1.69 s | 1.90 s | 🔴 +12.96% |
| `llama` | `llama_3.2_3b-prompt_13_tokens_40` | `TTFT` | 1.74 s | 1.98 s | 🔴 +14.05% |

