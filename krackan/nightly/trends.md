# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `gemma4` | `gemma4-long-40` | `TPS` | 5.55 tokens/s | 6.02 tokens/s | 🟢 +8.43% |
| `gemma4` | `gemma4-long-40` | `TTFT` | 5.52 s | 4.72 s | 🟢 -14.43% |
| `gemma4` | `gemma4-short-1` | `TTFT` | 5.12 s | 4.53 s | 🟢 -11.49% |
| `granite` | `granite_4_2_3b_prompt_13_tokens_1` | `TTFT` | 1.88 s | 2.01 s | 🔴 +6.96% |
| `granite` | `granite_4_2_3b_prompt_13_tokens_40` | `TTFT` | 1.95 s | 1.79 s | 🟢 -8.00% |
| `llama` | `llama_3.2_1b-prompt_1024_tokens_1` | `TTFT` | 0.53 s | 0.57 s | 🔴 +7.69% |
| `llama` | `llama_3.2_1b-prompt_1024_tokens_40` | `TTFT` | 0.74 s | 0.79 s | 🔴 +7.65% |
| `llama` | `llama_3.2_1b-prompt_13_tokens_1` | `TTFT` | 0.52 s | 0.49 s | 🟢 -6.43% |
| `llama` | `llama_3.2_1b-prompt_13_tokens_40` | `TTFT` | 0.49 s | 0.53 s | 🔴 +6.53% |
| `llama` | `llama_3.2_3b-prompt_1024_tokens_40` | `TTFT` | 2.50 s | 2.30 s | 🟢 -7.99% |
| `llama` | `llama_3.2_3b-prompt_13_tokens_1` | `TTFT` | 1.27 s | 1.19 s | 🟢 -6.61% |

