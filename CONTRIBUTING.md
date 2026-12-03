<!--
SPDX-FileCopyrightText: Copyright (C) 2025 Advanced Micro Devices, Inc. All rights reserved.
SPDX-License-Identifier: Apache-2.0
-->

# Contributing to IRON

We actively welcome community involvement in this project! If you have a question or a request, please open an issue. Before contributing to IRON, please read the guidelines below.

## Overview

### Pull request workflow
- **Target Branch**: Submit PRs to the `devel` branch
- **CI Requirements**: All CI tests must pass, including linting and formatting checks
- **Draft PRs**: Open draft PRs as soon as possible with "DRAFT:" prefix to get early feedback
- **Refactors**: Use "REFACTOR:" prefix for refactoring PRs to clearly indicate the nature of changes
- **PR Template**: Use the provided PR template with:
  - Short summary of changes
  - **Added**: New features or functionality
  - **Changed**: Modifications to existing behavior
  - **Removed**: Deprecated or deleted functionality
- **Issue References**: Always reference related Issues in your PR description using `#issue-number`

### Issue management
- Use the provided Issue template when creating new issues
- Provide clear reproduction steps for bugs
- Include relevant system information and error messages
- Tag issues appropriately (bug, enhancement, documentation, etc.)

## Add a model

A model is a package under `iron/applications/<name>/` over `iron.lm`. Most
Hugging Face decoders need a config and a model class; see
`iron/applications/llama/model.py`, which is the whole of Llama.

1. **Config.** Subclass `DecoderConfig`. Its fields are read from the
   checkpoint's `config.json` by name, or at `metadata={"json": ...}`;
   `not_json(default)` marks an IRON choice. One the config must make is
   `precision`, its projections' (`Config.precision`): it has no default,
   and the README says which the model's accuracy test chose and why.

2. **Model.** Subclass `CausalLM` (or `Encoder`, `Tower`),
   naming `config` and pointing `profile` at a `profiles/` directory. A
   prompt begins as the checkpoint's `tokenizer.json` begins a text. A decoder's
   layer is `layer_class(config, i)`, Llama's `DecoderLayer` by default
   (`iron/lm/blocks.py`); a layer that differs subclasses it and swaps the
   module that differs:

   ```python
   class Qwen3Layer(DecoderLayer):
       def __init__(self, c, i):
           attention = Attention(c, i, norms="qk", o_bias=c.attention_bias)
           super().__init__(c, i, attention)
   ```

   Its modules declare their weights by shape, under the checkpoint's
   names (`input_layernorm`, `self_attn.q_proj`, ...). Loading reports any
   tensor that is missing, extra or the wrong shape. If the checkpoint
   names a module differently, map its names in `renames`. Compute a
   tensor derived from loaded ones in the module's `load_state_dict`,
   after `super().load_state_dict()` (`iron/applications/gemma4/model.py`).
   A fused projection is one `Linear`, and `Linear.split` projects through
   each part's rows in turn (`iron/applications/gemma4/audio.py`). Write the model
   body with `iron.functional as F` and handle arithmetic (`x + y`), the
   way you would with `torch.nn.functional`. End the file with
   `lm.main(Llama)` on your class, its command line, and export it from the
   package's `__init__.py` with `__getattr__ = exports(__name__, __all__)`
   (`iron.lm.cli`).

3. **Tests.** A decoder's device-free test subclasses `Decoder`
   (`iron/tests/support/llama_reference.py`) with the model, a toy config
   and transformers' model type: it draws random weights
   (`Checkpoint.tree("random", seed)`) and compares the model run on the
   host (`OnHost`) with transformers' logits on the same weights, recorded
   once into `goldens/` beside the test by the `golden` fixture. See
   `tests/applications/llama/reference/test.py`. Record with
   `pytest <test> --record-goldens -p no:xdist` (transformers and torch
   are needed only then) and commit the `.npz`. A decoder that needs only
   the speed, accuracy and determinism checks is a row of `DECODERS` in
   `tests/applications/decoders/test.py`; any other device test goes in
   `tests/applications/<name>/test.py` and uses `iron.lm.testing`'s
   checks; `check_accuracy` judges the real checkpoint against the
   `golden.npz` recorded beside it. Per PR a model makes its shortest call
   (`prompt_13_tokens_1`); mark every other device check
   `@pytest.mark.extensive`, which runs nightly (AGENTS.md, "CI"). The host run uses each operator's
   reference, which does not model aie2p's bfp16 rounding in flm.ProjectionGEMM, so
   only the device test measures that error.

4. **Register.** Add the decoder to `APPLICATIONS` in
   `tests/applications/long_context/test.py`; a test fails unless it is
   there. Write its `profiles/` with
   `python -m iron.tune` ("Tune" in [Models](docs/models.md#running-testing-and-tuning-a-text-decoder)), give the
   package a README, and add a row to the model tables in README.md and
   docs/models.md.

A Llama-shaped decoder (Mistral v0.3, Qwen, SmolLM) needs only these
steps. Gemma 4 (`iron/applications/gemma4/model.py`) shows a
sandwich-normed, windowed layer with per-layer RoPE. Post-norm layers
(OLMo 2) need new code in `iron/lm/`.

## Add an operator and kernel

An operator is a class under `iron/operators/`; its compute kernel lives in
mlir-aie. An elementwise operator is a few lines (`iron/operators/relu.py`):

```python
class ReLU(UnaryElementwise):
    test = Testing(Sweep(), draw=lambda op: dict(centered=(op.x,)))

    def kernel(self):
        return eltwise.relu(self.tile_size)
```

1. **Kernel.** If no `aie.iron.kernels` factory computes it, add one in
   mlir-aie as its guide says ("Adding a kernel" in mlir-aie's
   [`programming_guide/kernels_library.md`](https://github.com/Xilinx/mlir-aie/blob/main/programming_guide/kernels_library.md)): the C++, the factory with its
   `KernelContract`, the export, and a case in
   `test/python/npu/kernel_cases.py`. The contract carries the reference
   and tolerance, so the IRON operator needs neither (see `relu` in
   `eltwise.py`). In IRON, bump `requirements.txt`'s mlir-aie pin to a
   wheel that has it (AGENTS.md, "Environment").
2. **Operator.** Subclass the closest family (`UnaryElementwise`,
   `BinaryElementwise`, ... in `iron/common/elementwise.py`) and return the
   factory from `kernel()`. A new data layout needs its own
   `Operator` with `In`/`Out` operands and `build()`; `gemm.py` and
   `mha.py` are the worked examples.
3. **Test.** Declare `test = Testing(...)` on the class;
   `iron/tests/operators/test_catalog.py` runs every operator's cases, and
   rule 6 of "Adding an operator" in [AGENTS.md](AGENTS.md) says which
   cases it needs. A shape it must refuse goes in
   `iron/tests/operators/test_rejected_shapes.py`.
4. **Register.** Import it in `iron/operators/__init__.py`.
5. **Use it.** Inside a graph's `body()`, `ReLU.step(x)` records a step.
   If models will call it, add a function to `iron/functional.py`.

The rules (operand declarations, tunables, shipped binaries, the hooks an
operator may override) are "Adding an operator" in [AGENTS.md](AGENTS.md).

## Style guide

### Formatting and hooks
Formatting and linting are enforced by [pre-commit](https://pre-commit.com/),
configured as in mlir-aie (`.pre-commit-config.yaml`).
`requirements.txt` installs it; register the hooks once per clone:
```bash
pre-commit install
```
Lightweight validators (YAML/TOML/JSON syntax, merge-conflict markers) run
on every commit; the formatters and linters run on `git push`, so CI should
never be the first place a lint issue shows up. To run them by hand:
```bash
pre-commit run --all-files --hook-stage pre-push
```
The hooks cover:
- **Python format**: [black](https://github.com/psf/black), default settings (88 columns).
- **Python lint**: [`ruff check`](https://docs.astral.sh/ruff/) (see below).
- **Python types**: [pyright](https://github.com/microsoft/pyright) (see below).
- **C++ format**: clang-format, following `.clang-format`.
- **Licences**: `reuse lint-file` on the pushed files (see "Licensing").
- **Workflows**: actionlint on `.github/workflows/`.
- **Hygiene**: trailing whitespace, final newlines, LF line endings, large files.

`git push --no-verify` skips them. CI runs every hook over the whole
repository (`ci-lint.yml`).

### Linting Python
Every Python file in the repository is linted with ruff, configured in
`pyproject.toml`'s `[tool.ruff]` with mlir-aie's rule set: pyflakes and
pycodestyle errors (`E`, `F`), import sorting (`I`), two pep8-naming checks
(`N802`, `N816`), and pydocstyle (`D`) in the Google convention, plus `D401`.
Docstrings are Google style (`Args:`, `Returns:`, `Raises:`): a one-line
summary in the imperative mood ("Return the ...", not "The ..."), a blank
line, then the detail. Ruff checks the style of a docstring you write, not
that one exists (`D100`-`D107` are off). `ruff check --fix` applies the
fixable findings. A justified exception is an inline `# noqa: <code> -- why`.

### Type checking Python
`iron/`, except `iron/tests/`, is type-checked with pyright in `standard`
mode (`pyproject.toml`'s `[tool.pyright]`), against the mlir_aie wheel
`requirements.txt` pins. In the environment the README sets up:
```bash
pyright
```
CI runs it on every Python version the pinned wheel is built for (3.11 to
3.14). Fix a type issue at its source; keep `# pyright: ignore[<rule>]`
for a gap in mlir-aie's typing, with the rule named.

## Licensing

### License headers
All source files must include the Apache 2.0 license header. We use the **REUSE** tool to ensure compliance:

**Required Headers:** two SPDX lines, as `reuse annotate` below writes them
(`//` in place of `#` for C++):
```python
# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0
```

**License Compliance Check:**
```bash
# Check license compliance
reuse lint

# Automatically annotate new files without licenses
reuse annotate --template ApacheAMD --copyright-prefix spdx-string-c --copyright "Advanced Micro Devices, Inc. All rights reserved." --license="Apache-2.0" --recursive --skip-unrecognised ./
```

## Additional resources

- [Apache License 2.0](LICENSE)
- [Code of Conduct](CODE_OF_CONDUCT.md)
- [Project Credits](CREDITS.md)
- [REUSE Specification](https://reuse.software/)
