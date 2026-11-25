<!--
SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
SPDX-License-Identifier: Apache-2.0
-->

# `iron.operators.flm.PrefillAttention`, `iron.operators.flm.PrefillSlidingAttention`

Ported from the `attn` and `swa` overlays of [FastFlowLM](https://github.com/ROCm/FastFlowLM)'s Gemma 4 engine.

> Note: This operator uses hand-placed and hand-allocated components.
> As a result it is less portable and less idiomatic than most of the other operators
> in this repository. If your goal is to learn IRON operator programming,
> other operators in this repository are likely better examples.

Causal prefill attention from a KV cache. The two operators reproduce
FastFlowLM's prefill attention overlays for Gemma 4, and build them at a head
dim of 128 too (Qwen3, the Llama-shaped models):

| Operator | Overlay | Head dim | Keys of the query at position `p` |
|---|---|---|---|
| `PrefillAttention` | global attention | 512 (default) or 128 | `0` to `p` |
| `PrefillSlidingAttention` | sliding-window attention | 256 (default) or 128 | `p - window + 1` to `p` |

At 128, both run the sliding-window design, 16 query rows per core;
`PrefillAttention` sets its window to `max_context`, which no query sees past.

```python
from iron.operators.flm import PrefillAttention, PrefillSlidingAttention

op = PrefillAttention(max_context=32768, num_heads=8, num_kv_heads=1)
# or
op = PrefillSlidingAttention(max_context=32768, num_heads=8, num_kv_heads=1, window=512)
# or, for a head dim of 128
op = PrefillAttention(max_context=32768, num_heads=32, num_kv_heads=8, head_dim=128)
op(o, q, kv, L_begin=0, L_end=2048, max_l=4096)
```

`max_context` and `window` must be multiples of 128.

## Dispatch parameters

One build serves every token range and every cache length up to `max_context`.
The runtime sequence takes three scalars. Each call passes them by keyword, and
the instruction stream is generated for those values:

| Parameter | Meaning |
|---|---|
| `L_begin` | first query token, a multiple of 128 |
| `L_end` | one past the last query token, a multiple of 128 |
| `max_l` | rows of the KV cache, at most `max_context` |

The host refuses a dispatch whose values break these bounds or whose query
range runs past `max_l`, before the array runs.

`max_context` sets the buffer sizes. `max_l` sets the
first row of V in the cache.

## In a graph: `PrefillAttentionPerCall`, `PrefillSlidingAttentionPerCall`

A full ELF cannot carry dispatch parameters. These two subclasses take the
same three values as per-call words instead, so one build serves every token
range inside a graph, its range read from scratchpad words:

```python
import numpy as np

import iron
from iron import Scratchpad
from iron.operators.flm import PrefillAttentionPerCall


class Prefill(iron.Graph):
    def body(
        self,
        q,
        kv,
        *,
        L_begin: Scratchpad[np.int32],
        L_end: Scratchpad[np.int32],
        max_l: Scratchpad[np.int32],
    ):
        return PrefillAttentionPerCall.step(
            q, kv, L_begin=L_begin, L_end=L_end, max_l=max_l,
            max_context=32768, num_heads=32, num_kv_heads=8, head_dim=128,
            max_q_rows=2048,
        )
```

`max_q_rows` (default `max_context`, a multiple of 128) sizes `q` and `o`:
the most query rows of a call. The values keep their bounds above, and the
host refuses a call that breaks them, or whose `L_end - L_begin` exceeds
`max_q_rows`, or whose `max_l` is below `L_end`.

Every round of a call streams the same keys, from the first key any of its
queries sees to `L_end`, so each stream is one task per head whose offset,
length and repeat count are per-call words; each core drops the key blocks
its round does not reach. Those dropped blocks cost time where a round needs
few of the keys streamed: a call's first rounds, and every round under a
window much shorter than the call.

## Layout

With `dh` the head dim:

| Buffer | Shape | Rows |
|---|---|---|
| `o` | `(tokens, num_heads, dh)` | token `L_begin` first |
| `q` | `(tokens, num_heads, dh)` | token `L_begin` first |
| `kv` | K `(max_l, num_kv_heads, dh)`, then V of the same shape | token 0 first |

Query head `h` reads KV head `h // (num_heads // num_kv_heads)`. The operator
writes `o` only for `L_end - L_begin` rows.

The scores carry no `1/sqrt(dh)` scale. To apply the scale, multiply `q` by it.

## Numerics

The cores round the scores, the probabilities and the output to bfloat16 and
accumulate in float32. `test.py` compares the output with the float32 reference
in `reference.py`.
