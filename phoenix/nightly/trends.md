# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `embedding_gemma2` | `long_document` | `Latency` | 1537067.38 µs | 1715360.42 µs | 🔴 +11.60% |
| `embedding_gemma2` | `name_short` | `Latency` | 4615598.81 µs | 4955727.99 µs | 🔴 +7.37% |
| `granite` | `granite_4_2_3b_prompt_1024_tokens_40` | `TTFT` | 5.22 s | 6.12 s | 🔴 +17.25% |
| `llama` | `llama_3.2_1b-prompt_13_tokens_1` | `TTFT` | 1.70 s | 1.60 s | 🟢 -5.57% |
| `llama` | `llama_3.2_3b-prompt_13_tokens_1` | `TTFT` | 1.91 s | 1.50 s | 🟢 -21.23% |
| `llama` | `llama_3.2_3b-prompt_13_tokens_40` | `TTFT` | 1.77 s | 1.54 s | 🟢 -12.82% |

