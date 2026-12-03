# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `embedding_gemma2` | `long_document` | `Latency` | 1700115.93 µs | 1810927.19 µs | 🔴 +6.52% |
| `embedding_gemma2` | `name_living_room` | `Latency` | 1452038.05 µs | 1556229.28 µs | 🔴 +7.18% |
| `granite` | `granite_4_2_3b_prompt_1024_tokens_40` | `TTFT` | 5.36 s | 6.33 s | 🔴 +18.13% |
| `llama` | `llama_3.2_1b-prompt_13_tokens_1` | `TTFT` | 1.54 s | 1.71 s | 🔴 +11.23% |
| `llama` | `llama_3.2_1b-prompt_13_tokens_40` | `TTFT` | 1.74 s | 1.64 s | 🟢 -5.58% |
| `llama` | `llama_3.2_3b-prompt_1024_tokens_40` | `TTFT` | 2.50 s | 3.25 s | 🔴 +30.23% |
| `llama` | `llama_3.2_3b-prompt_13_tokens_40` | `TTFT` | 1.60 s | 1.86 s | 🔴 +16.60% |
| `long_context` | `llama_3.2_3b_each_step-16384` | `TTFT` | 51.15 s | 41.37 s | 🟢 -19.13% |

