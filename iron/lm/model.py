# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""``Model``, a model's graph, every version compiled and loaded before the first call.

Built from a checkpoint's files (``load``), which generates from a prompt;
``OnHost`` is the model with no device; and ``Tokenizer`` is a prompt's text
to its ids.
"""

import argparse
import dataclasses
import datetime
import functools
import importlib
import json
import logging
import math
import os
import time
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar, Self, cast

import numpy as np
from aie.iron.device import Device

import iron
from iron.common.declare import Profile
from iron.common.declare.composition import Switch
from iron.common.image.packaging import require_device
from iron.tune.autotune import Timed
from iron.tune.plan import Coding

from .checkpoint import Checkpoint, weights_file
from .config import Config, DecoderConfig
from .generation import Sampler
from .golden import Golden, HuggingFace

logger = logging.getLogger(__name__)


# What a host keeps beside a model's arena: the OS, Python and XRT, the
# checkpoint's pages as they upload, a test's host copies.
HOST_RESERVE = 8 << 30

# What this process itself keeps beside the arena, inside a cgroup that
# already excludes the rest of the host: the interpreter, aie.utils and a
# bound device cost 130 MB RSS; a small operator's compile, 183 MB; with
# torch and transformers imported too, as a golden-recording test does,
# 337 MB. Rounded up with margin for a bigger compile or several xdist
# workers.
CGROUP_RESERVE = 512 << 20
CGROUP = Path("/sys/fs/cgroup")
PROC_CGROUP = Path("/proc/self/cgroup")


def _cgroup_limit(root: Path = CGROUP, proc_cgroup: Path = PROC_CGROUP) -> int | None:
    """Return this process's cgroup memory ceiling.

    Cgroup v2's ``memory.max`` (the lowest set from its own cgroup to the
    root) or else v1's ``memory.limit_in_bytes``; ``None`` where neither
    bounds it.
    """
    unified = (root / "cgroup.controllers").exists()
    try:
        lines = proc_cgroup.read_text().splitlines()
    except FileNotFoundError:
        return None
    own = None
    for line in lines:
        _, controllers, path = line.split(":", 2)
        if (controllers == "") if unified else ("memory" in controllers.split(",")):
            own = path
            break
    if own is None:
        return None
    name, base = (
        ("memory.max", root) if unified else ("memory.limit_in_bytes", root / "memory")
    )
    limits, path = [], own
    while True:
        try:
            text = (base / path.lstrip("/") / name).read_text().strip()
        except OSError:
            text = "max"
        if text != "max":
            limits.append(int(text))
        if path in ("", "/"):
            break
        path = str(Path(path).parent)
    return min(limits) if limits else None


def host_budget() -> int:
    """Return the bytes a model's arena may use on this host.

    Physical memory minus ``HOST_RESERVE``, or the cgroup's limit minus
    ``CGROUP_RESERVE`` when a cgroup caps this process, whichever is smaller.
    """
    phys = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") - HOST_RESERVE
    limit = _cgroup_limit()
    return phys if limit is None else min(phys, limit - CGROUP_RESERVE)


def prompt_text(chars: int, skip: int = 0) -> str:
    """``chars`` characters of ``prompt.txt``, from ``skip`` on, repeated past its end.

    The text every model's long inputs are drawn from.
    """
    text = Path(__file__).with_name("prompt.txt").read_text()
    return (text * -(-(skip + chars) // len(text)))[skip : skip + chars]


def _models_extra(name: str):
    """Import ``name``, one of the packages of IRON's ``models`` extra.

    Raises:
        ImportError: ``name`` is not installed; the message says how to install it.
    """
    try:
        return importlib.import_module(name)
    except ImportError as e:
        raise ImportError(
            f"{name} is in IRON's models extra: pip install -e '.[models]' "
            "from an IRON checkout"
        ) from e


class Tokenizer:
    """Text to a prompt's token ids, as transformers' tokenizer begins them, and back.

    Over ``encoding``, a ``TokenizerJson``. ``chat_template`` is the
    checkpoint's own.
    """

    def __init__(
        self,
        encoding: "TokenizerJson",
        chat_template: str | None = None,
        bos_token: str = "",
    ):
        self.encoding = encoding
        self.chat_template, self.bos_token = chat_template, bos_token

    def __call__(self, text: str) -> list[int]:
        return self.encoding.prompt(text)

    def decode(self, tokens) -> str:
        return self.encoding.decode(list(tokens))

    def chat(self, messages: list[dict]) -> list[int]:
        """Return the ids of ``messages``, each ``{"role": ..., "content": ...}``.

        As ``chat_template`` renders them (jinja2, the ``models`` extra), the
        assistant's turn opened after them.

        Raises:
            ValueError: The checkpoint has no chat template.
            ImportError: jinja2 is not installed.
            jinja2.TemplateError: The template refuses ``messages``
                (its ``raise_exception``).
        """
        if self.chat_template is None:
            raise ValueError("the checkpoint has no chat template")
        _models_extra("jinja2")
        from jinja2 import TemplateError  # the models extra's: optional

        def raise_exception(message):
            raise TemplateError(message)

        text = _chat_template(self.chat_template).render(
            messages=messages,
            add_generation_prompt=True,
            bos_token=self.bos_token,
            raise_exception=raise_exception,
            strftime_now=lambda f: datetime.datetime.now().strftime(f),
        )
        return self.encoding.encode(text)


@functools.lru_cache(maxsize=8)
def _chat_template(source: str):
    """``source`` compiled once, in jinja2's sandbox, as transformers sets it up.

    A ``{% generation %}`` block (SmolLM3's) renders its body.
    """
    # The models extra's: optional.
    from jinja2 import nodes
    from jinja2.ext import Extension
    from jinja2.sandbox import ImmutableSandboxedEnvironment

    class Generation(Extension):
        tags = {"generation"}

        def parse(self, parser):
            lineno = next(parser.stream).lineno
            body = parser.parse_statements(("name:endgeneration",), drop_needle=True)
            return nodes.Scope(body).set_lineno(lineno)

    env = ImmutableSandboxedEnvironment(
        trim_blocks=True,
        lstrip_blocks=True,
        extensions=["jinja2.ext.loopcontrols", Generation],
    )
    return env.from_string(source)


class TokenizerJson:
    """A Hugging Face ``tokenizer.json``, over ``tokenizers`` (not ``transformers``).

    Text to token ids, and back.
    """

    def __init__(self, path):
        tokenizers = _models_extra("tokenizers")
        self._tokenizer = tokenizers.Tokenizer.from_file(str(path))

    def encode(self, text: str) -> list[int]:
        """``text``'s ids, each added token it names its own id."""
        return self._tokenizer.encode(text, add_special_tokens=False).ids

    def prompt(self, text: str) -> list[int]:
        """``encode(text)`` after the special tokens the post-processor puts before a text.

        A BOS, or none (Qwen's), as transformers' ``tokenizer(text)`` begins.
        Any it puts after a text are left off.
        """
        encoded = self._tokenizer.encode(text)
        words = encoded.sequence_ids
        lead = words.index(0) if 0 in words else len(words)
        return encoded.ids[:lead] + self.encode(text)

    def decode(self, tokens) -> str:
        return self._tokenizer.decode(tokens)

    def token(self, id: int) -> str | None:
        """Return the text of token ``id``."""
        return self._tokenizer.id_to_token(id)


@dataclasses.dataclass(frozen=True)
class Stats:
    """A generation's timings.

    The seconds to the first token, the tokens per second drawn after it
    (NaN for one token), and ``tokens``, how many were drawn: those past
    the first ``eos`` too where they were drawn anyway.
    """

    ttft: float
    tokens_per_s: float
    tokens: int


class Model(iron.Graph):
    """A model compiled as several versions of one graph, one per input shape.

    ``load`` builds it from a checkpoint's files, or from random weights at a
    seed (``random_weights``) for checks without real weights.
    """

    # Renames applied to the checkpoint's tensor names before loading: each
    # key is a run of dotted name parts, matched anywhere in a name, and its
    # value is the name the model's modules use instead.
    renames: ClassVar[dict[str, str]] = {}
    checkpoint: Checkpoint | None = None
    random_weights: int | None = None
    tokenizer: Tokenizer | None = None
    stats: Stats | None = None
    # Set by a subclass. On the class, config is the Config class or one
    # shape; on an instance, it is the instance's shape. weights is the tree
    # of weights the instance holds.
    config: Any
    weights: Any

    if TYPE_CHECKING:  # a subclass's

        def __init__(self, config: Any, weights: Any) -> None: ...

    def _draw(self, *args: Any, **kwargs: Any) -> Iterator[int]:
        """Draw tokens after a prompt's; a model that generates overrides it.

        Raises:
            NotImplementedError: The model does not generate (an encoder).
        """
        raise NotImplementedError(f"{type(self).__name__} does not generate tokens")

    @property
    def hugging_face(self) -> type:
        """What loads the checkpoint into transformers to record its goldens.

        A subclass needing another import (torch, transformers) only to
        record overrides this as a property of its own.
        """
        return HuggingFace

    @property
    def draws_at_once(self) -> bool:
        """Whether, after a non-EOS first token, ``generate`` draws the rest before the second arrives.

        Even those past ``eos`` cost no more to read.
        """
        return False

    @classmethod
    def load(
        cls,
        path,
        *,
        random_weights: int | None = None,
        max_seq_len: int | None = None,
        full_elf: bool | None = None,
        switch: Switch | None = None,
    ) -> Self:
        """``from_checkpoint``'s model compiled and loaded, weights uploaded.

        ``full_elf`` is every version's packaging and ``switch`` how a call
        enters each of its configurations (``load_versions``).
        """
        model = cls.from_checkpoint(
            path, random_weights=random_weights, max_seq_len=max_seq_len
        )
        assert model.checkpoint is not None, "from_checkpoint gives it one"
        return model.load_versions(
            release=model.checkpoint.release, full_elf=full_elf, switch=switch
        )

    @classmethod
    def from_checkpoint(
        cls,
        path: str | Path,
        *,
        random_weights: int | None = None,
        max_seq_len: int | None = None,
        config: Mapping[str, Any] | None = None,
        budget: int | None = None,
    ) -> Self:
        """Return the model of a Hugging Face repository's files, not yet loaded.

        Its context is ``max_seq_len`` or else fitted to ``budget`` (``fit``).

        Args:
            path: A directory holding ``config.json``, weights and
                ``tokenizer.json``, or a repository id to download them from.
            random_weights: A seed: weights (and no tokenizer) drawn at it in
                the checkpoint's shapes instead of read.
            max_seq_len: The longest context served, at most the
                checkpoint's own.
            config: Fields of the checkpoint's config given other values
                (``config_argument``'s).
            budget: The bytes its arena may hold without ``max_seq_len``
                (default ``host_budget()``); half of it where two models
                are held at once.

        Raises:
            ValueError: ``max_seq_len`` is past the checkpoint's own.
        """
        directory = Path(path)
        if not directory.is_dir():
            snapshot_download = _models_extra("huggingface_hub").snapshot_download
            files = [
                "*config.json",
                "model*.safetensors*",
                "tokenizer.json",
                "chat_template.jinja",
            ]
            directory = Path(snapshot_download(str(path), allow_patterns=files))
        weights = weights_file(directory)
        shape = dataclasses.replace(cls.default_config(weights), **(config or {}))
        if max_seq_len is None:
            shape = cls.fit(shape, weights, budget)
        else:
            assert isinstance(shape, DecoderConfig), "a context is a decoder's"
            if max_seq_len > shape.max_seq_len:
                raise ValueError(
                    f"max_seq_len {max_seq_len} is past the model's "
                    f"{shape.max_seq_len}"
                )
            shape = dataclasses.replace(shape, max_seq_len=max_seq_len)
        checkpoint = Checkpoint(weights)
        # A shallower config than the checkpoint's reads its first layers.
        layers = (config or {}).get("num_hidden_layers")
        tree = (
            checkpoint.tree(layers=layers)
            if random_weights is None
            else checkpoint.tree("random", random_weights, layers=layers)
        )
        model = cls(shape, tree)
        model.checkpoint, model.random_weights = checkpoint, random_weights
        if random_weights is None:
            settings = directory / "tokenizer_config.json"
            jinja = directory / "chat_template.jinja"
            found = json.loads(settings.read_text()) if settings.exists() else {}
            # As transformers: chat_template.jinja over tokenizer_config.json's.
            template = (
                jinja.read_text() if jinja.exists() else found.get("chat_template")
            )
            # transformers renders tokenizer_config.json's bos_token, which
            # may be null or absent (nothing) or an added token's record.
            b = found.get("bos_token")
            bos_token = (b["content"] if isinstance(b, dict) else b) or ""
            encoding = TokenizerJson(directory / "tokenizer.json")
            model.tokenizer = Tokenizer(encoding, template, bos_token)
        return model

    @functools.cached_property
    def eos(self) -> set[int]:
        """The tokens generation stops at.

        The checkpoint's ``eos_token_id``, one or a list, from its
        ``generation_config.json`` or else its ``config.json``; none without
        a checkpoint or either.
        """
        if self.checkpoint is None:
            return set()
        directory = Path(self.checkpoint.path).parent
        for name in ("generation_config.json", "config.json"):
            path = directory / name
            if path.exists():
                eos = json.loads(path.read_text()).get("eos_token_id")
                if eos is not None:
                    return set(eos) if isinstance(eos, list) else {eos}
        return set()

    @classmethod
    def default_config(cls, weights_path) -> Config:
        """``cls.config`` itself, if it is already one shape.

        Else that class's own, built from ``weights_path``'s checkpoint
        directory (``Config.from_checkpoint``).
        """
        if isinstance(cls.config, type):
            return cls.config.from_checkpoint(weights_path)
        return cls.config

    @classmethod
    def fit(
        cls,
        config: Config,
        weights_path,
        budget: int | None = None,
        builds: int = 1,
        coded: bool = False,
    ) -> Config:
        """Return ``config`` at its native context, or the longest whole number of prompt chunks whose model and ``builds`` builds fit ``budget``.

        ``budget`` is ``host_budget()`` by default. The model holds its weights on the
        host once, plain and coded; each build
        holds a version laid out on the device, as ``compile`` builds it. With
        ``coded``, as a tune holds it: every codeable weight held plain and coded on
        the host, and each build the larger of its plain and coded layouts.
        """
        if not isinstance(config, DecoderConfig):
            return config
        native, C = config.max_seq_len, config.prefill_chunk
        if native < 2 * C:
            return config
        tree = Checkpoint(weights_path).tree("unread", layers=config.num_hidden_layers)
        dev = require_device()
        budget = host_budget() if budget is None else budget

        def need(length: int) -> int:
            model = cls(dataclasses.replace(config, max_seq_len=length), tree)
            profiles = [model.profile]
            if coded:
                stock = model._profile() or Profile()

                def record(profile: Profile) -> list[Timed]:
                    model.profile = profile
                    return [Timed(model.record(**s)) for s in model.shapes()]

                coding = Coding(record(stock), dev, stock)
                profiles.append(
                    coding.profile(coding.recordable(record, dev, log=logger.info))
                )
            per_build = host = 0
            for profile in profiles:
                model.profile = profile
                # Some weights follow the context (a rotary table's rows); a coded
                # one is held plain and coded both until a build codes it.
                weights = model.record(**model.shapes()[0]).weights.values()
                host = max(host, sum(h.nbytes for _, h in weights))
                per_build = max(per_build, model.held_bytes(model.shapes(), dev))
            return host + builds * per_build

        at_native = need(native)
        if at_native <= budget:
            logger.info(
                "max_seq_len %d, the model's native context: %.1f GiB of a %.1f GiB "
                "budget",
                native,
                at_native / 2**30,
                budget / 2**30,
            )
            return config
        # Laid-out pools grow nearly, not exactly, linearly: the estimate only
        # starts the search, each length taken is measured.
        one, two = need(C), need(2 * C)
        per_position = max(two - one, 1) / C
        fits = int((budget - (one - per_position * C)) // per_position) // C * C
        fits = min(max(fits, C), native - C)
        while fits >= C and need(fits) > budget:
            fits -= C
        while C <= fits and fits + C < native and need(fits + C) <= budget:
            fits += C
        if fits < C:
            raise ValueError(
                f"{one / 2**30:.1f} GiB of weights and one {C}-position chunk "
                f"do not fit a {budget / 2**30:.1f} GiB budget"
            )
        logger.warning(
            "max_seq_len %d, not the native %d: the model would hold %.1f GiB "
            "there, past this host's %.1f GiB budget (physical memory less %.0f "
            "GiB); --max-seq-len asks for up to %d",
            fits,
            native,
            at_native / 2**30,
            budget / 2**30,
            HOST_RESERVE / 2**30,
            native,
        )
        return dataclasses.replace(config, max_seq_len=fits)

    def cpu_reference(self):
        """Return what the model is judged by.

        With drawn weights, its own graph on the host (``OnHost``); else
        ``hugging_face``'s logits recorded beside the checkpoint
        (``golden.npz``), keyed by ``config.json`` and
        ``Checkpoint.fingerprint``.
        """
        if self.random_weights is not None:

            class Host(OnHost, type(self)):
                pass

            return Host(self.config, self.weights)
        assert self.checkpoint is not None, "a model without drawn weights loaded one"
        directory = Path(self.checkpoint.path).parent
        return Golden(
            directory / "golden.npz",
            lambda: self.hugging_face.load(directory),
            ((directory / "config.json").read_text(), self.checkpoint.fingerprint()),
        )

    def prompt(self, chars: int, skip: int = 0) -> list[int]:
        """``chars`` characters of ``prompt.txt`` from ``skip`` on, tokenized.

        With no tokenizer, ``chars // 3`` tokens drawn at the weights' seed
        and ``skip`` (roughly what the text would encode to).
        """
        if self.tokenizer is None:
            assert (
                self.random_weights is not None
            ), "without a tokenizer, weights drawn at random"
            rng = np.random.default_rng((self.random_weights, skip))
            return list(rng.integers(0, self.config.vocab_size, chars // 3))
        return self.tokenizer(prompt_text(chars, skip))

    def generate(
        self,
        prompt: str | list[dict] | list[int],
        max_tokens: int,
        sampler: Sampler | None = None,
        **inputs: Any,
    ):
        """``stream``'s pieces joined.

        The text drawn after a text prompt or chat messages, else the token
        ids drawn.
        """
        pieces = list(self._stream(prompt, max_tokens, sampler, inputs, False))
        return "".join(pieces) if _is_text(prompt) else pieces

    def stream(
        self,
        prompt: str | list[dict] | list[int],
        max_tokens: int,
        sampler: Sampler | None = None,
        **inputs: Any,
    ) -> Iterator:
        """Draw up to ``max_tokens`` after ``prompt``.

        Each yielded as it is drawn, through the first of ``eos``, and its
        timings into ``stats`` once the last is drawn.

        Args:
            prompt: Text or a list of chat messages (rendered by the
                checkpoint's chat template, ``Tokenizer.chat``), yielded as
                text piece by piece; or token ids, yielded as ids.
            max_tokens: The most tokens to draw.
            sampler: How each is drawn; None is greedy.
            inputs: What the model takes beside the tokens
                (``Multimodal``'s ``raw``).

        Raises:
            RuntimeError: Text or messages, and no tokenizer.
        """
        return self._stream(prompt, max_tokens, sampler, inputs, True)

    def _stream(self, prompt, max_tokens, sampler, inputs, each: bool) -> Iterator:
        """``stream``'s pieces; with ``each`` False, ``generate``'s.

        Which may come all at once, after the last is drawn (``_draw``).
        """
        self.stats = None
        text = _is_text(prompt)
        if text and self.tokenizer is None:
            raise RuntimeError(f"{type(self).__name__}: no tokenizer; give token ids")
        # Read only for text, which has one.
        tokenizer = cast(Tokenizer, self.tokenizer)
        if not text:
            tokens = prompt
        elif isinstance(prompt, str):
            tokens = tokenizer(prompt)
        else:
            tokens = tokenizer.chat(prompt)
        sampler = Sampler(temperature=0) if sampler is None else sampler
        # The text of drawn[held:] is yet to be shown; drawn[seen:held] is
        # decoded with it, since a token's text can depend on the one before.
        drawn, seen, held, count = [], 0, 0, 0
        # Past eos, tokens drawn at once still count in the time they took.
        at_once = not each and self.draws_at_once
        began = first = last = time.perf_counter()
        for token in self._draw(tokens, max_tokens, sampler, each, **inputs):
            last = time.perf_counter()
            count += 1
            if count == 1:
                first = last
            if drawn and drawn[-1] in self.eos:
                continue
            drawn.append(token)
            if not text:
                yield token
            else:
                shown = tokenizer.decode(drawn[seen:held])
                piece = tokenizer.decode(drawn[seen:])[len(shown) :]
                # A token can end partway through a character; the next completes it.
                if not piece.endswith("\ufffd"):
                    if piece:
                        yield piece
                    seen, held = held, len(drawn)
            if token in self.eos and (count == 1 or not at_once):
                break
        if text and held < len(drawn):
            shown = tokenizer.decode(drawn[seen:held])
            if piece := tokenizer.decode(drawn[seen:])[len(shown) :]:
                yield piece
        later = count - 1
        rate = later / (last - first) if later else math.nan
        self.stats = Stats(first - began, rate, count)

    @classmethod
    def tune_arguments(cls, parser: argparse.ArgumentParser) -> None:
        """Add the flags the model's ``tune_calls`` follow from (``python -m iron.tune``)."""
        raise NotImplementedError(f"{cls.__name__} is not tuned")

    @classmethod
    def tune_calls(
        cls,
        parser: argparse.ArgumentParser,
        args: argparse.Namespace,
        profile: Profile | None = None,
    ) -> list[Timed]:
        """Return the calls its designs are timed in (``python -m iron.tune``), recorded under ``profile``, else its own."""
        raise NotImplementedError(f"{cls.__name__} is not tuned")

    def shapes(self) -> list[dict]:
        """Return the input shapes of each version, the decode step (no input) first.

        A later version on token ids (``ids`` or ``placed``) feeds off it
        where it is a full ELF, its Emit starting there.
        """
        raise NotImplementedError(f"{type(self).__name__} defines no shapes()")

    def load_versions(
        self,
        *,
        release: Callable[[np.ndarray], None] | None = None,
        full_elf: bool | None = None,
        switch: Switch | None = None,
        dev: Device | None = None,
    ) -> Self:
        """Compile every version, then load each, in one arena, and hand them to ``loaded``.

        Every version is placed before the arena's buffers are made, so none
        grows them, which would copy them.

        Args:
            release: Given each piece of each weight once it is on the device.
            full_elf: Each version's packaging (``Graph.compile``).
            switch: How a call enters each version's configurations, whatever
                its profile names (``Graph.compile``).
            dev: The device every version compiles for, else the current one.
        """
        if dev is None:
            dev = require_device()
        compiled, decode = [], None
        for shapes in self.shapes():
            prompt = "ids" in shapes or "placed" in shapes
            version = self.compile(
                dev=dev,
                feeds=decode if prompt else None,
                full_elf=full_elf,
                switch=switch,
                **shapes,
            )
            if not shapes and version.emit is not None:
                decode = version
            compiled.append(version)
        try:
            for version in compiled:
                version.load(release=release)
            self.loaded(compiled)
        except BaseException:
            self.release()
            raise
        return self

    def loaded(self, versions: list) -> None:
        """Run on ``versions``, in ``shapes()``'s order, once ``load_versions`` has them.

        Nothing by default.
        """

    def __repr__(self) -> str:
        config = vars(self).get("config")
        fields = []
        if isinstance(config, DecoderConfig):
            fields.append(f"max_seq_len={config.max_seq_len}")
        loaded = self._versions and all(v.is_loaded for v in self._versions.values())
        fields.append("loaded" if loaded else "not loaded")
        return f"{self.name}({', '.join(fields)})"


def _is_text(prompt) -> bool:
    """Whether ``prompt`` is text or chat messages, not token ids."""
    if isinstance(prompt, str):
        return True
    return isinstance(prompt, list) and isinstance(next(iter(prompt), None), dict)


class OnHost:
    """A model with its versions stood in by its graph's reference (``Graph.reference``).

    The model with no NPU, mixed in before the model's own class; it
    compiles nothing, and ``generate`` draws on the host.
    """

    if TYPE_CHECKING:  # the model's, mixed in after

        def logits(self, tokens) -> np.ndarray: ...

        def reference(self, *tensors, dev=None, **values) -> Any: ...

    @property
    def draws_at_once(self) -> bool:
        return False

    def _draw(self, tokens, max_tokens: int, sampler: Sampler, each=True):
        history = [int(t) for t in tokens]
        for _ in range(max_tokens):
            history.append(sampler(self.logits(history)))
            yield history[-1]

    def __call__(self, *tensors, **values):
        logits, carry = self.reference(*tensors, **values)
        return _HostOutput(logits), carry

    def load_versions(
        self, *, release=None, full_elf=None, switch=None, dev=None
    ) -> Self:
        return self


class _HostOutput:
    """What a version returns: a buffer read with ``numpy()``."""

    def __init__(self, array):
        self.array = array

    def numpy(self):
        return self.array
