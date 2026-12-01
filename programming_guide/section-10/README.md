<!--
SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
SPDX-License-Identifier: Apache-2.0
-->

# Section 10 - Tuning a Model

Every profile so far was written by hand: Section 7 gave `AXPY` a
`tile_size` and `num_aie_columns` by eye, and Section 9 named a fusion
itself. A model's profile has an entry for every shape its decoder builds,
too many to pick by hand, so `python -m iron.tune <application>` does it
on the attached NPU, searching the compositions its calls admit, and writes
`profiles/<device>.json` back. This section tunes one operator with
`python -m iron.tune.cli`, then a whole toy graph with
`iron.tune.cli.tune`, which searches the graph's settings and the
compositions its steps admit.

## Tuning one operator

```bash
python -m iron.tune.cli GEMV M=128 K=64 \
    num_aie_columns=1 num_channels=1 feed_b=false coded_a=false \
    --rounds 2 --calls 10
```

`GEMV`'s `fields` give its shape (`M`, `K`) and hold four of its tunables at
one setting each, so only `tile_size_input` and `tile_size_output` are
searched, over every value that divides `M`. One run on a Strix Halo NPU2
printed:

```
power mode: turbo
{'tile_size_input': 8, 'tile_size_output': 8}:     -4.87 ± 5.66 us
{'tile_size_input': 4, 'tile_size_output': 16}:     -3.47 ± 3.67 us
{'tile_size_input': 4, 'tile_size_output': 8}:     -2.95 ± 4.29 us
{'tile_size_input': 8, 'tile_size_output': 16}:     -2.23 ± 2.48 us
{'tile_size_input': 4, 'tile_size_output': 4}:     -2.15 ± 3.71 us
{'tile_size_input': 16, 'tile_size_output': 16}:     -1.83 ± 2.76 us
{'tile_size_input': 2, 'tile_size_output': 4}:     -0.71 ± 1.16 us
{'tile_size_input': 2, 'tile_size_output': 8}:     -0.56 ± 1.70 us
{'tile_size_input': 2, 'tile_size_output': 2}:     +0.00 ± 0.00 us  (recorded)
{'tile_size_input': 1, 'tile_size_output': 16}:     +1.32 ± 1.28 us
{'tile_size_input': 2, 'tile_size_output': 16}:     +1.79 ± 4.15 us
{'tile_size_input': 1, 'tile_size_output': 8}:     +2.24 ± 1.73 us
{'tile_size_input': 1, 'tile_size_output': 4}:     +3.35 ± 0.85 us
{'tile_size_input': 1, 'tile_size_output': 2}:     +4.15 ± 2.00 us
```

Each line is one setting of the tunables left open, timed against the
setting `GEMV(M=128, K=64, ...)` itself resolved to without any of them
given (`(recorded)`, always `+0.00`); the number after it is how much
faster (negative) or slower that setting ran, and the `±` figure is its
noise. Sorted fastest first, the top line is the one worth keeping: here,
`tile_size_input=8, tile_size_output=8`, which a profile (Section 7) would
take as
`profile.add(GEMV, M=128, K=64, num_aie_columns=1, num_channels=1, tile_size_input=8, tile_size_output=8)`.

## Walkthrough of [tune_graph.py](./tune_graph.py)

A model's own tune searches a decoder's calls this same way, over every
shape its graph builds at once. `MiniMLP` is Section 9's `SwiGLU` at a
width small enough to tune in about a minute: two `GEMV`s, `SiLU` and a
multiply.

```python
class MiniMLP(iron.Graph):
    """``silu(w_gate @ x) * (w_up @ x)``, SwiGLU's shape (Section 9) sized to tune quickly."""

    def __init__(self, w_gate, w_up):
        self.w_gate, self.w_up = iron.param(w_gate), iron.param(w_up)

    def body(self, x):
        gate = GEMV.step(self.w_gate, x)
        up = GEMV.step(self.w_up, x)
        return SiLU.step(gate) * up
```

A tune takes two callables from the graph. `record(profile)` gives its
calls: a model's own `tune_calls` builds one per version (a decode step,
a prompt chunk); a toy graph's is just its one recording, wrapped in a
`Timed`.

```python
def record(profile: Profile) -> list[Timed]:
    w_gate, w_up = weights()
    graph = MiniMLP(w_gate, w_up)
    graph.profile = profile
    return [Timed(graph.record(x=(HIDDEN,)))]
```

`validate(origin, found)` is the graph's battery: the profile the tune
began from against the one it would write. A decoder's is
`iron.lm.validate` on real weights; `MiniMLP`'s runs both profiles on the
device, bit for bit, and holds the found one to `graph.reference()`.

```python
def validate(origin: Profile, found: Profile) -> dict:
    before, _ = checked(origin)
    after, verdict = checked(found)
    return {
        "bit_identical": np.array_equal(before.view(np.uint16), after.view(np.uint16)),
        "no_worse": bool(verdict),
    }
```

`main` adds the tune's flags (`graph_arguments`: where it starts and
writes, its budget, how each edit is timed, what it holds) and passes both
to `iron.tune.cli.tune`:

```python
parser = argparse.ArgumentParser(description="Section 10: tuning a toy graph")
tune_cli.graph_arguments(parser, Path(scratch))
args = parser.parse_args(argv)
path = tune_cli.tune(args, record, args.profiles, validate)
```

Run with `--hold GEMV` (so the search leaves `GEMV`'s own tunables at what
the starting profile gives it, here nothing) and a 90 second `--budget`:

```bash
python programming_guide/section-10/tune_graph.py --rounds 2 --calls 10 --budget 90 --hold GEMV
```

It first tries the profile with each weight it can read coded (see
"Coded weights" below), then searches: each round prices edits to the
shapes that take the largest share of the calls' time first, and logs
the round's shares:

```
search: round 1 by share: GEMV M=256 K=64 a_view=None b_view=None output_dtype=<class 'ml_dtypes.bfloat16'> num_batches=None repeat=1 num_matrices=None finish=() c_dtype=<class 'ml_dtypes.bfloat16'> uses_extra=False rides=False 83.1%, ElementwiseMul finish=() uses_extra=False rides=False size=256 dtype=<class 'ml_dtypes.bfloat16'> y_dtype=<class 'ml_dtypes.bfloat16'> 8.8%, SiLU finish=() uses_extra=False rides=False size=256 8.2%; left to come: none
```

It then times what it kept against where it started, holds it to
`validate`, and writes `<device>.json` and its report. One run's
`<device>.report.txt`:

```
tune of /tmp/tmptnritdv_/npu2.json, from the shipped profile

added:
  Entry(root=Region(parts=(Member(cls=<class 'iron.operators.gemv.GEMV'>, dims={'M': 256, 'K': 64, 'a_view': None, 'b_view': None, 'output_dtype': <class 'ml_dtypes.bfloat16'>, 'num_batches': None, 'repeat': 1, 'num_matrices': None, 'finish': (), 'c_dtype': <class 'ml_dtypes.bfloat16'>, 'uses_extra': False, 'rides': False}, tunables={'num_aie_columns': 2}, runs_on='npu', part=None), Member(cls=<class 'iron.operators.gemv.GEMV'>, dims={'M': 256, 'K': 64, 'a_view': None, 'b_view': None, 'output_dtype': <class 'ml_dtypes.bfloat16'>, 'num_batches': None, 'repeat': 1, 'num_matrices': None, 'finish': (), 'c_dtype': <class 'ml_dtypes.bfloat16'>, 'uses_extra': False, 'rides': False}, tunables={'num_aie_columns': 2}, runs_on='npu', part=None), Member(cls=<class 'iron.operators.silu.SiLU'>, dims={'finish': (), 'uses_extra': False, 'rides': False, 'size': 256}, tunables={'num_aie_columns': 2}, runs_on='npu', part=None), Member(cls=<class 'iron.operators.elementwise_mul.ElementwiseMul'>, dims={'finish': (), 'uses_extra': False, 'rides': False, 'size': 256, 'dtype': <class 'ml_dtypes.bfloat16'>, 'y_dtype': <class 'ml_dtypes.bfloat16'>}, tunables={'num_aie_columns': 2}, runs_on='npu', part=None)), edges=(Edge(producer=0, output='C', consumer=2, input='x', kind=<EdgeKind.STAGED: 'staged'>, depth=None), Edge(producer=1, output='C', consumer=3, input='b', kind=<EdgeKind.STAGED: 'staged'>, depth=None), Edge(producer=2, output='y', consumer=3, input='a', kind=<EdgeKind.STREAM: 'stream'>, depth=None)), inflows=(), workers=(), phases=None, runtime=None), scope=Scope(versions=frozenset([(('x', (64,), 'bfloat16'),)]), occurrences=None, device_part=None, except_versions=None))
dropped:
against the seed, each version:
  CallTime(version=(('x', (64,), 'bfloat16'),), base_us=356.79999999999995, delta_us=-241.74999999999997, noise_us=15.893200095431697)
57 s, budget 90.0
```

`added` is what changed: one composition entry, a `Region` over all four
steps at two columns each. Each `GEMV`'s output is staged into the step
reading it (`EdgeKind.STAGED`: their lanes rejoined through memory tiles),
and `SiLU` streams into the multiply. The entry is scoped to this call's
one version (`x[64]`). `against the seed` is the version's time with it,
against the profile the search started from: 241.7 us faster, of 356.8 us.

### Checking the result

`tune` writes `<device>.json` only once `validate` holds what it found
bit-identical to the profile it began from or, where it kept a change
held no worse, no worse than it; otherwise `<device>.json` stays as it
was and the found profile stays in `<device>.found.json`. `main` still
checks the written profile against a numpy reference itself, as any
device run must:

```python
tuned = Profile.load(path)
...
_, verdict = checked(tuned)
print(f"tuned profile vs. graph.reference(): {verdict.detail}")
```

which printed `tuned profile vs. graph.reference(): ok`: the region
changed where `MiniMLP`'s intermediates live and how the device is
configured, not what any step computes.

## Compositions scoped to a version

The entry above carries `scope=Scope(versions=...)` naming the call's one
input shape; in `npu2.json` it is a `"compositions"` entry with
`"scope": {"versions": [[["x", [64], "bfloat16"]]]}`. A decoder's decode
step and its prompt chunk run the same arrays at very different extents,
so a grouping timed on one is scoped to it: the search scopes what it adds
to the versions it priced it in (`iron.tune.cli.scoped_to`), and
`Entry(root, Scope(versions=...))` takes the same scope by hand.

## Coded weights

A `GEMV` whose profile entry sets `"coded_a": true` reads its weight as
mlir-aie's coded rows, about 0.76x the bytes, bit-identical output: a
decode step whose time is mostly its weight reads gets faster for it.
`tune_graph.py`'s tune tries it first, before it searches:

```
coded: GEMV M=256 K=64
coded seed: MiniMLP CallTime(version=(('x', (64,), 'bfloat16'),), base_us=369.01, delta_us=13.374499999999955, noise_us=11.58286855573971)
```

Coded, the call ran 13.4 ± 11.6 us slower, so the search started from the
profile as it was: `MiniMLP`'s weight is a few dozen kilobytes, nowhere
near large enough for the read to dominate the way a real decoder's does.
Checking a checkpoint fits and setting it is [AGENTS.md](../../AGENTS.md)'s
"Coded weights" walkthrough; from a profile with it set, `python -m
iron.tune <application>` searches around the smaller weight and
`python -m iron.lm.validate <application> --checkpoint DIR --candidate
PROFILE_DIR` checks the result bit-identical on real weights.

## One compile for many runs

`tune` and `python -m iron.tune` both spend their time before a single call: once
`<device>.json` is written, `graph.compile(...)` (Section 3) builds against
it once and every later call, at any shape that version covers, runs
without tuning or compiling again. A model loads its tuned profile the same
way at startup; `tune_graph.py`'s own `graph.compile(x=(HIDDEN,))` after the
search is the same call, on the profile the search just wrote.

## <u>Exercises</u>

1. Run `python -m iron.tune.cli GEMV M=128 K=64 num_aie_columns=1
   num_channels=1 feed_b=false coded_a=false --rounds 2 --calls 10` on an
   attached NPU2. Drop `feed_b=false` and compare: `feed_b=true` opens a
   wider search, including settings a shim channel must be spent on.
2. Run `python3 tune_graph.py` without `--hold GEMV`. `GEMV`'s own
   tunables are searched too: the tune takes longer, and where a setting
   wins, its report's `added` gains a `tunables GEMV {"K": 64, "M": 256, ...}`
   line (gate and up share that one shape).
3. Pass `--profiles ./my-profile` and re-run. `my-profile/npu2.json` is
   kept after the run; open it and find the `"compositions"` entry this
   section walks through, by eye this time.

-----
[Prev](../section-9/) &middot; [Top](..)
