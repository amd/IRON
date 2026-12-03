# Performance trends

Benchmarks that moved by at least 5% and by more than 2x the spread the runs measured:

| Operator | Parametrization | Metric | Previous | Current | Change |
|---|---|---|---|---|---|
| `granite` | `granite_4_2_3b_prompt_13_tokens_1` | `TTFT` | 2.02 s | 1.85 s | 🟢 -8.50% |
| `granite` | `granite_4_2_3b_prompt_13_tokens_40` | `TTFT` | 1.86 s | 1.99 s | 🔴 +7.06% |
| `granite_hybrid` | `granite_4_0_h_1b_prompt_1024_tokens_40` | `TTFT` | 5.79 s | 5.49 s | 🟢 -5.10% |
| `llama` | `llama_3.2_1b-prompt_13_tokens_40` | `TTFT` | 0.52 s | 0.49 s | 🟢 -6.56% |

