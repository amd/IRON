# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `granite_hybrid` | `granite_4_0_h_1b_prompt_1024_tokens_1` | `TTFT` | 5.43 s | 5.03 s | 🟢 -7.43% |
| `llama` | `llama_3.2_1b` | `TPS` | 14.54 tokens/s | 21.08 tokens/s | 🟢 +44.95% |
| `llama` | `llama_3.2_1b` | `TTFT` | 0.28 s | 0.26 s | 🟢 -8.63% |
| `llama` | `llama_3.2_1b-prompt_1024_tokens_1` | `TTFT` | 0.28 s | 0.26 s | 🟢 -8.61% |
| `llama` | `llama_3.2_1b-prompt_1024_tokens_40` | `TPS` | 14.57 tokens/s | 21.08 tokens/s | 🟢 +44.70% |
| `llama` | `llama_3.2_1b-prompt_1024_tokens_40` | `TTFT` | 0.35 s | 0.47 s | 🔴 +32.90% |
| `llama` | `llama_3.2_1b-prompt_13_tokens_1` | `TTFT` | 0.24 s | 0.22 s | 🟢 -8.89% |
| `llama` | `llama_3.2_1b-prompt_13_tokens_40` | `TPS` | 14.65 tokens/s | 21.20 tokens/s | 🟢 +44.72% |
| `llama` | `llama_3.2_1b-prompt_13_tokens_40` | `TTFT` | 0.24 s | 0.22 s | 🟢 -9.24% |
| `llama` | `llama_3.2_3b` | `TPS` | 6.37 tokens/s | 8.65 tokens/s | 🟢 +35.71% |
| `llama` | `llama_3.2_3b-prompt_1024_tokens_1` | `TTFT` | 2.18 s | 2.05 s | 🟢 -6.19% |
| `llama` | `llama_3.2_3b-prompt_1024_tokens_40` | `TPS` | 6.37 tokens/s | 8.66 tokens/s | 🟢 +35.93% |
| `llama` | `llama_3.2_3b-prompt_13_tokens_1` | `TTFT` | 0.72 s | 0.67 s | 🟢 -7.20% |
| `llama` | `llama_3.2_3b-prompt_13_tokens_40` | `TPS` | 6.44 tokens/s | 8.79 tokens/s | 🟢 +36.61% |

