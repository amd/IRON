# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `embedding_gemma2` | `long_document` | `Latency` | 1854739.29 µs | 1700115.93 µs | 🟢 -8.34% |
| `embedding_gemma2` | `name_living_room` | `Latency` | 1545750.03 µs | 1452038.05 µs | 🟢 -6.06% |
| `granite` | `granite_4_2_3b_prompt_1024_tokens_1` | `TTFT` | 5.54 s | 5.82 s | 🔴 +5.01% |
| `granite` | `granite_4_2_3b_prompt_1024_tokens_40` | `TTFT` | 5.86 s | 5.36 s | 🟢 -8.62% |
| `llama` | `llama_3.2_1b-prompt_13_tokens_1` | `TTFT` | 1.72 s | 1.54 s | 🟢 -10.67% |
| `llama` | `llama_3.2_3b-prompt_1024_tokens_40` | `TTFT` | 3.03 s | 2.50 s | 🟢 -17.61% |
| `llama` | `llama_3.2_3b-prompt_13_tokens_1` | `TTFT` | 1.50 s | 1.76 s | 🔴 +16.90% |
| `llama` | `llama_3.2_3b-prompt_13_tokens_40` | `TTFT` | 1.69 s | 1.60 s | 🟢 -5.32% |
| `long_context` | `llama_3.2_3b_each_step-16384` | `TTFT` | 41.44 s | 51.15 s | 🔴 +23.45% |

