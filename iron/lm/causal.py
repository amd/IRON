# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""A decoder-only language model on the NPU, as one graph.

A call with no tensor is a decode step; ``prefill_chunk`` token ``ids``
are a prompt chunk from ``start``, of which a call runs the first
``rows``. Both draw the next token on the device and carry it and
``position + 1`` into the next call.
"""

import dataclasses
import logging
from collections.abc import Iterator
from typing import Any, ClassVar, Self

import numpy as np
from aie.iron.kernels.sample import ROW_WORDS
from ml_dtypes import bfloat16

import iron
import iron.functional as F
from iron import Carried, Profile, Scratchpad
from iron.common.graph import CarriedLoop, CompiledGraph, Handle
from iron.common.graph.compiled import walk
from iron.common.graph.handle import State
from iron.operators.copy import Copy
from iron.operators.sample import Sample

from .blocks import DecoderLayer, Embedding, KVCache, Linear, RMSNorm, Rope
from .checkpoint import Checkpoint, renamed, weights_file
from .config import DecoderConfig
from .generation import Sampler
from .model import Model, host_budget
from .session import Session

logger = logging.getLogger(__name__)


@dataclasses.dataclass(kw_only=True)
class Call:
    """One call's values, built once in ``body`` and read by every memory module.

    A memory module is one keeping state from call to call (``KVCache``,
    ``Checkpoints``, ``Rope``): a prompt chunk's ``rows`` from ``start``, or
    the decode step's one at ``position``.
    """

    prompt: bool
    # The first position the call runs; a decode step's is its ``position``.
    start: Any
    rows: Any
    # The last position the call runs; None for an encoder's, which no cache
    # reads (``Encoder.forward``).
    position: Any
    # The row a prompt chunk's first position reads of a stacked RoPE table.
    rope_start: Any = None
    # By each Rope a layer holds, its rows of the call (Rope.rows).
    ropes: dict = dataclasses.field(default_factory=dict)
    # The token ids the call embeds, a prompt chunk's rows or the decode
    # step's token, placeholders included where a tower's rows replace
    # their embeddings (``from_rows``); None for a tower's call.
    ids: Any = None
    # The token value the call was given: the decode step's, or a prompt
    # chunk's last; None where no token is given (an encoder's call).
    token: Any = None
    # The embedding rows the layers start from (``forward``).
    embeddings: Any = None


@dataclasses.dataclass(frozen=True)
class Checkpoints:
    """A state a decoder carries from position to position, a slot per prompt-chunk boundary.

    Slot ``k`` holds it after the positions up to ``k * chunk`` run so far,
    slot 0 (never written) before the sequence.
    """

    slots: State
    chunk: int

    @classmethod
    def of(
        cls, shape: tuple[int, ...], max_seq_len: int, chunk: int, dtype=bfloat16
    ) -> "Checkpoints":
        """Return a state of ``shape``.

        A slot for every boundary of ``chunk``-position prompt chunks up to
        ``max_seq_len`` positions.

        Raises:
            ValueError: ``chunk`` is not a power of two, which a decode step's
                slot (``position // chunk``) needs.
        """
        if chunk < 1 or chunk & (chunk - 1):
            raise ValueError(
                f"Checkpoints: a {chunk}-position chunk is no power of two"
            )
        slots = (max_seq_len - 1) // chunk + 2
        return cls(iron.state((slots, *shape), dtype), chunk)

    def at(self, call: Call) -> tuple[Handle, Handle]:
        """Return the slot ``call`` reads and the slot it writes, in a graph's body.

        The one read holds the state before its first position, the one
        written the state after its last. A call ends within the chunk it
        starts in (``CausalLM`` splits them).
        """
        C = self.chunk
        return self.slots[(call.start - 1) // C + 1], self.slots[call.position // C + 1]

    def restart(self, held: int, ran: int) -> int:
        """Where a call may start to change the positions from ``held`` on, after ``ran`` positions ran.

        There where the last call ended, else at the boundary before it.
        """
        return held if held == ran else held // self.chunk * self.chunk

    def slot(self, position: int) -> int:
        """Return the slot holding the state after the first ``position`` positions."""
        return 0 if position == 0 else (position - 1) // self.chunk + 1


class CausalConv1d(iron.Graph):
    """A depth-wise causal convolution of ``kernel`` taps over a call's rows.

    Each of ``channels`` its own taps (``weight``, torch's
    ``(channels, 1, kernel)``), plus ``bias`` where it holds one. The
    ``kernel - 1`` rows before a call are its ``state``, a slot per
    prompt-chunk boundary; ``CausalLM`` gives every one of a model the
    scratch ``F.causal_conv1d`` stages a call in (``window``, ``tail``).

    Raises:
        ValueError: ``prefill_chunk`` is smaller than ``kernel - 1``, the
            history the staging window must hold.
    """

    window: State
    tail: State

    def __init__(self, c, channels: int, kernel: int, bias: bool = False):
        if c.prefill_chunk < kernel - 1:
            raise ValueError(
                f"CausalConv1d: prefill_chunk {c.prefill_chunk} is smaller than "
                f"kernel - 1 ({kernel - 1})"
            )
        self.weight = iron.param(channels, 1, kernel)
        self.bias = iron.param(channels) if bias else None
        self.state = Checkpoints.of(
            (kernel - 1, channels), c.max_seq_len, c.prefill_chunk
        )

    def load_state_dict(self, tree, *, path: str = "") -> None:
        super().load_state_dict(tree, path=path)
        # A row per tap, each the row RowwiseMul takes.
        C, _, K = self.weight.shape
        self.taps = iron.param(np.ascontiguousarray(self.weight.reshape(C, K).T))

    def body(self, x, call):
        read, write = self.state.at(call)
        state = F.ConvState(read, write, self.window, self.tail)
        y = F.causal_conv1d(x, self.taps, state)
        return y if self.bias is None else y + self.bias


class Decoder(iron.Graph):
    """A decoder's modules on ``c``'s shape, as a checkpoint's ``model`` names them.

    ``embed_tokens``, ``layers``, layer ``i`` a ``layer(c, i)``, and the
    final ``norm``.
    """

    def __init__(self, c: DecoderConfig, layer: type[DecoderLayer]):
        self.embed_tokens = Embedding(c.vocab_size, c.hidden_size)
        self.layers = [layer(c, i) for i in range(c.num_hidden_layers)]
        self.norm = RMSNorm(c.hidden_size, c.eps)


class CausalLM(Model):
    """A decoder on ``config``'s shape: ``model``, ``lm_head`` and ``rotary_emb``.

    ``model`` is a ``decoder_class`` of ``layer_class`` layers each holding
    its own ``KVCache``; ``rotary_emb`` is the RoPE table, None with no
    ``rope_theta``.
    """

    decoder_class: ClassVar[type[Decoder]] = Decoder
    layer_class: ClassVar[type[DecoderLayer]] = DecoderLayer
    layers: list

    def __init__(self, config: DecoderConfig, weights):
        self.config = config
        self.weights = weights
        self.rotary_emb = None if config.rope_theta is None else self.rotary(config)
        # Zero until the host writes draws: a row of zeros is greedy.
        self.draws = iron.state((config.max_seq_len, ROW_WORDS), np.int32)
        self.drawn = iron.state((config.max_seq_len,), np.int32)
        # The versions ``use`` runs, which every session calls.
        self.prompt_chunk: CompiledGraph | None = None
        self.decode_step: CompiledGraph | None = None
        self.placed_chunk: CompiledGraph | None = None
        self.placeholders: tuple[int, ...] = ()
        # By the version a device loop starts from, its loop (``loop``).
        self._loops: dict[int, CarriedLoop] = {}
        # The session whose tokens the caches hold, and the one ``logits``
        # and ``generate`` run in.
        self.holder: Session | None = None
        self.session = Session(self)
        self.model = self.decoder_class(config, self.layer_class)
        for layer in self.model.layers:
            layer.rope = self.rotary_emb
        self.lm_head = Linear(
            config.hidden_size, config.vocab_size, False, precision=config.precision
        )
        if config.tie_word_embeddings:
            self.lm_head.weight = self.model.embed_tokens.weight
        self.load_state_dict(renamed(weights, self.renames))
        if config.vocab_size % 2:
            # An odd vocabulary's logits end mid-word; a zero row makes them
            # whole words, and Sample draws none from it.
            head = np.asarray(self.lm_head.weight)
            self.lm_head.weight = iron.param(np.pad(head, ((0, 1), (0, 0))))
        self.layers = self.model.layers
        # The scratch every causal conv of a shape stages its calls in.
        scratch = {}
        for conv in {id(p): p for _, _, p, _ in walk(self)}.values():
            if isinstance(conv, CausalConv1d):
                (K, C), chunk = conv.taps.shape, config.prefill_chunk
                if (K, C) not in scratch:
                    scratch[K, C] = iron.state((2, chunk, C)), iron.state((K - 1, C))
                conv.window, conv.tail = scratch[K, C]

    @property
    def recurrent(self) -> list[Checkpoints | KVCache]:
        """Each state a layer carries from position to position, which restarts only at some (``restart``).

        ``Checkpoints``, and a ``KVCache`` keeping a ring.
        """
        found = {}
        for _, _, p, _ in walk(self):
            if (
                isinstance(p, Checkpoints)
                or isinstance(p, KVCache)
                and p.ring is not None
            ):
                found.setdefault(id(p), p)
        return list(found.values())

    def layer(self, call: Call, i: int, w, x):
        """Layer ``i``, the module ``w``, on ``x``."""
        return w(x, call)

    def head(self, x):
        """Run the final norm, then the output head (the embedding, if tied)."""
        return self.lm_head(self.model.norm(x))

    def positions(self, x, call: Call):
        """``x``, the rows ``call`` runs, with the model's absolute positions placed.

        Unchanged by default.
        """
        return x

    def lookup(self, ids):
        """Return the embedding rows of ``ids``.

        Bounded as ``ids`` is, or of the decode step's token.
        """
        return self.model.embed_tokens(ids)

    def body(
        self,
        ids: Handle | None = None,
        *,
        token: Carried[np.int32],
        position: Carried[np.int32],
        start: Scratchpad[np.int32] = np.int32(0),
        rows: Scratchpad[np.int32] = np.int32(1),
        rope_start: Scratchpad[np.int32] = np.int32(0),
    ):
        prompt = ids is not None
        call = Call(
            prompt=prompt,
            start=start if prompt else position,
            rows=rows,
            position=position,
            rope_start=rope_start,
            ids=ids[:rows] if prompt else token,
            token=token,
        )
        if prompt:
            return self.forward(self.lookup(call.ids), call)
        return self.forward(
            self.lookup(token).reshape(1, self.config.hidden_size), call
        )

    def from_rows(self, x, ids, *, token, position, start, rows, rope_start):
        """Run a prompt chunk's call on its embedding rows ``x``, bounded to ``rows``.

        In place of the lookup of its ``ids``; ``token`` is the decode
        step's, unread here.
        """
        return self.forward(
            x,
            Call(
                prompt=True,
                start=start,
                rows=rows,
                position=position,
                rope_start=rope_start,
                ids=ids,
            ),
        )

    def forward(self, x: Handle, call: Call):
        """Run the layers, the head and the draw over ``x``, the rows ``call`` runs.

        Each memory module reads ``call``.
        """
        c = self.config
        call.embeddings = x
        for rope in (layer.rope for layer in self.layers):
            if rope is not None and rope not in call.ropes:
                call.ropes[rope] = rope.rows(call)
        x = self.positions(x, call)
        for i, weights in enumerate(self.layers):
            x = self.layer(call, i, weights, x)
        if call.prompt:
            x = Copy.step(x[call.rows - 1]).reshape(
                1, c.hidden_size
            )  # the last row's logits alone
        return self.draw(self.head(x), call)

    def draw(self, logits, call: Call):
        """Return what a call returns: ``logits`` and the token drawn from them.

        ``logits`` is ``head``'s output; the token is drawn from it on the
        device, carried with the next position.
        """
        c = self.config
        _, drawn = Sample.step(
            logits.reshape(c.vocab_size + c.vocab_size % 2),
            self.draws,
            self.drawn,
            row=call.position * ROW_WORDS,
            at=call.position,
            drawable=c.vocab_size,
        )
        return logits, iron.carry(token=drawn, position=call.position + 1)

    def rotary(self, config: DecoderConfig) -> Rope:
        """``rotary_emb``, the RoPE table every layer holds: ``Rope``'s."""
        return Rope(config)

    def rope_row(self, n: int, begin: int) -> int:
        """Return the RoPE table row a chunk from ``begin`` reads first.

        Of an ``n``-token prompt (``Rope.table_start``).
        """
        rope = self.rotary_emb
        return begin + (0 if rope is None else rope.table_start(n))

    @classmethod
    def tune_arguments(cls, parser) -> None:
        """Add the flags ``tune_calls`` follows from (``calls.arguments``)."""
        from .calls import arguments  # which imports this module

        arguments(parser)

    def sibling(self, weights) -> Self:
        """Return this model at another context of whole chunks whose graph holds the same states: half, else double.

        A sliding window's cache rings only past three rings' rows, so halving can
        drop its ring, which doubling keeps.

        Args:
            weights: The tree this model's constructor took (a subclass may keep
                only part of it).

        Raises:
            ValueError: Neither context keeps this graph's states.
        """
        L, C = self.config.max_seq_len, self.config.prefill_chunk
        mine = [path for path, *_ in walk(self)]
        for other in (L // 2, 2 * L):
            if other < C or other % C:
                continue
            twin = type(self)(
                dataclasses.replace(self.config, max_seq_len=other), weights
            )
            if [path for path, *_ in walk(twin)] == mine:
                return twin
        raise ValueError(
            f"{type(self).__name__}: no context but {L} keeps its graph's states"
        )

    @classmethod
    def tune_calls(cls, parser, args, profile: Profile | None = None) -> list:
        """``calls.calls`` on ``args``, built on the checkpoint's weights (read lazily).

        What a coded weight's capacity and a build's timing follow; recorded under
        ``profile``, else the model's own.
        """
        from .calls import calls  # which imports this module

        weights = weights_file(args.checkpoint)
        config = dataclasses.replace(cls.default_config(weights), **dict(args.config))
        # A tune's checks hold a call built under two profiles, and validate two models.
        config = cls.fit(config, weights, host_budget(), builds=2, coded=True)
        assert isinstance(config, DecoderConfig), "a decoder's"
        layers = config.num_hidden_layers
        model = cls(config, Checkpoint(weights).tree(layers=layers))
        L, C = config.max_seq_len, config.prefill_chunk
        context = L if args.context is None else args.context
        if not C <= context <= L or context % C:
            parser.error(
                f"--context {context} is not whole {C}-token chunks within "
                f"max_seq_len {L}"
            )
        sampler = Sampler(args.temperature, args.top_k)
        sibling = model.sibling(Checkpoint(weights).tree(layers=layers))
        if profile is not None:
            model.profile = sibling.profile = profile
        return calls(
            model,
            args.position,
            args.token,
            context,
            args.points,
            sampler,
            sibling,
            args.versions,
        )

    def shapes(self) -> list[dict]:
        """Return the input shapes of each version.

        The decode step's (none), then the prompt chunk's token ids.
        """
        return [{}, dict(ids=((self.config.prefill_chunk,), np.int32))]

    def loaded(self, versions: list) -> None:
        """Run ``logits`` and ``generate`` on the decode step and the prompt chunk.

        See ``use``.
        """
        self.use(*versions)

    def use(
        self,
        decode: CompiledGraph,
        prompt: CompiledGraph,
        placed: CompiledGraph | None = None,
        placeholders: tuple[int, ...] = (),
    ) -> None:
        """Run ``logits`` and ``generate`` on these versions, in one arena.

        The versions are this model's own, or those of a graph recording it
        in their bodies (a multimodal model's); each prompt version feeds
        ``decode``.

        Args:
            decode: The decode step.
            prompt: A prompt chunk, on ``ids``.
            placed: A prompt chunk holding any of ``placeholders``, on its
                ``ids`` and ``before``, the count of each placeholder before
                the chunk.
            placeholders: The placeholder tokens, in ``before``'s order.
        """
        self.decode_step, self.prompt_chunk = decode, prompt
        self.placed_chunk, self.placeholders = placed, tuple(placeholders)
        self._loops, self.holder = {}, None
        if not decode.plan.full_elf:
            logger.info("%s", decode.plan.report("decode"))

    def call_values(self) -> dict:
        """Return the per-call values every call gives beyond the standard ones.

        The standard ones are the token, position, start, rows and
        rope_start; none beyond them by default.
        """
        return {}

    def __call__(self, ids=None, before=None, **values) -> Any:
        """One call of the prompt version, the placed one, or else the decode step.

        The prompt version runs on ``ids`` (``Session.prompt_ids``), the
        placed one on ``ids`` and ``before`` (``use``); either way,
        ``call_values`` fills in where ``values`` give none of their own.

        Raises:
            RuntimeError: Neither version is loaded: ``load_versions()``
                first, which compiles them with the packaging asked for.
        """
        if self.decode_step is None:
            raise RuntimeError(f"{type(self).__name__}: load_versions() first")
        values = {**self.call_values(), **values}
        if ids is None:
            return self.decode_step(**values)
        if before is not None:
            assert self.placed_chunk is not None
            return self.placed_chunk(ids, before, **values)
        assert self.prompt_chunk is not None
        return self.prompt_chunk(ids, **values)

    @property
    def device_loop(self) -> bool:
        """Whether ``generate`` can draw on the device: a full-ELF decode step."""
        if self.decode_step is None:
            raise RuntimeError(f"{type(self).__name__}: load_versions() first")
        return self.decode_step.emit is not None

    @property
    def draws_at_once(self) -> bool:
        """A device loop's: ``generate`` reads its draws once the last is drawn."""
        return self.device_loop

    def release(self) -> None:
        """Free the device loops' runs, then the graph's memory."""
        self._loops.clear()
        super().release()

    def loop(self, version: CompiledGraph) -> CarriedLoop:
        """Return the device loop of decode steps ``version`` starts, made once.

        Its runs are bound to the versions, which every session shares.
        """
        if id(version) not in self._loops:
            assert self.decode_step is not None, "loaded with the version it starts"
            self._loops[id(version)] = CarriedLoop(version, self.decode_step, depth=2)
        return self._loops[id(version)]

    def logits(self, tokens) -> np.ndarray:
        """Return the logits after the last of ``tokens``, the whole history.

        Run in ``session`` (``Session.logits``).
        """
        return self.session.logits(tokens)

    def _draw(
        self, tokens, max_tokens: int, sampler: Sampler, each: bool = True
    ) -> Iterator[int]:
        """``Model.stream``'s draws, in ``session`` (``Session.draw``)."""
        return self.session.draw(tokens, max_tokens, sampler, each)

    def forget(self, position: int) -> None:
        """Hold nothing the caches have from ``position`` on.

        Whichever session's tokens they hold (``Session.forget``).
        """
        if self.holder is not None:
            self.holder.forget(position)
