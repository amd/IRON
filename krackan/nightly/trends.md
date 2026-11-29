# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `granite` | `granite_4_2_3b_prompt_13_tokens_1` | `TTFT` | 1.98 s | 1.83 s | 🟢 -7.24% |
| `llama` | `llama_3.2_1b-prompt_1024_tokens_40` | `TTFT` | 0.73 s | 0.80 s | 🔴 +10.15% |
| `llama` | `llama_3.2_1b-prompt_13_tokens_1` | `TTFT` | 0.49 s | 0.52 s | 🔴 +7.09% |
| `llama` | `llama_3.2_3b-prompt_1024_tokens_1` | `TTFT` | 2.10 s | 2.24 s | 🔴 +6.47% |
| `llama` | `llama_3.2_3b-prompt_1024_tokens_40` | `TPS` | 2.77 tokens/s | 2.91 tokens/s | 🟢 +5.24% |
| `llama` | `llama_3.2_3b-prompt_1024_tokens_40` | `TTFT` | 2.43 s | 2.18 s | 🟢 -10.15% |

