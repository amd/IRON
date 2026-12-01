# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""A graph, and the images it compiles to: one version per input signature.

Versions share one scratch arena, so a weight is on the device once and a
state one version writes is where the next reads it: a full ELF places its
scratch there, an xclbin its weights and states.
"""

from __future__ import annotations

import contextlib
import dataclasses
import functools
import inspect
import itertools
import logging
from collections.abc import Callable, Iterator, Mapping, Sequence
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace
from typing import Annotated, Any, cast, get_args, get_origin

import aie.utils as aie_utils
import numpy as np
from aie.helpers.taplib import Affine, PerCall
from aie.iron.device import Device
from aie.utils import bfp
from ml_dtypes import bfloat16
from numpy.typing import DTypeLike

from ..declare.composition import Configuration, Region, RuntimePlan, Switch
from ..declare.operator import device_fit, graph_recorder
from ..declare.profile import Profile, Version
from ..declare.value import ExtentWord
from ..image.allocator import ALIGNMENT, ArenaPlan
from ..image.artifacts import Parameter
from ..image.callable import (
    FullELFCallable,
    FullELFRun,
    PerStepCallable,
    PerStepSlot,
    ScratchArena,
)
from ..image.compose import Packing
from ..image.link import FullELF, PerStep
from ..image.packaging import Kind, Plan, attached_part, plan, require_device
from ..image.sequence import Image
from ..image.step import BufferRef, Fusion
from .carried import CARRY, EmitSite, attach_emit, compose
from .coded import CodedWeight, Source
from .fold import apply_folds, chosen_folds, composed_folds
from .fusion import composed
from .fusion import fusions as graph_fusions
from .fusion_tunables import apply as apply_fusion_tunables
from .fusion_tunables import rebuild
from .handle import Carry, Dense, Handle, Range, State, Weight, _Param, is_operand
from .packing import apply as apply_packings
from .packing import configured, merges
from .record import HostStep, Limit, Recorder, Recording, version_key

logger = logging.getLogger(__name__)


def _shape_and_dtype(spec):
    if (
        isinstance(spec, tuple)
        and len(spec) == 2
        and isinstance(spec[0], (tuple, list))
    ):
        return tuple(spec[0]), spec[1]
    return tuple(spec), bfloat16


def _kind(dtype):
    # np.dtype.kind calls bfloat16 "V".
    return "f" if dtype == bfloat16 else np.dtype(dtype).kind


UPLOAD_PIECE = 64 * 2**20


def _store(
    view: np.ndarray,
    tensor,
    release: Callable[[np.ndarray], None] | None = None,
    piece_bytes: int = UPLOAD_PIECE,
) -> None:
    """Copy ``tensor`` into a buffer view, casting in place.

    ``astype`` would fault in a whole temporary; ``release`` gets each piece
    once copied.
    """
    flat = np.asarray(tensor).reshape(-1)
    if release is None:
        view[:] = flat
        return
    step = max(1, piece_bytes // flat.itemsize)
    for begin in range(0, flat.size, step):
        piece = flat[begin : begin + step]
        view[begin : begin + step] = piece
        release(piece)


@dataclasses.dataclass(frozen=True)
class _Parameters:
    """A body's inputs, which of them may be left out, and its per-call values.

    Read from its signature, along with their defaults.
    """

    inputs: list[str]
    values: dict[str, tuple[Kind, Any]]
    optional: frozenset[str]
    defaults: dict[str, int]
    ranges: dict[str, Range]

    @property
    def carried(self) -> list[str]:
        return [n for n, (kind, _) in self.values.items() if kind is Kind.CARRIED]

    def limits(self, owner: str, values: Mapping[str, Any]) -> list[Limit]:
        """Return the limit each declared ``Range`` puts on its value as a call gives it, a per-call expression (a constant is no call's)."""
        return [
            Limit(given + 0, declared.lo, declared.hi + 1, f"{owner}.{name}'s range")
            for name, declared in self.ranges.items()
            if isinstance(given := values.get(name), (PerCall, Affine))
        ]

    @classmethod
    def of(cls, owner: str, signature: inspect.Signature) -> _Parameters:
        """``signature``'s parameters, ``self`` left out, as a graph reads them.

        Raises:
            TypeError: The signature has a parameter a graph cannot trace.
        """
        params = list(signature.parameters.values())
        inputs = [
            p.name
            for p in params
            if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)
        ]
        keywords = inspect.signature(Graph.compile).parameters
        taken = [
            n
            for n in inputs
            if n in keywords and keywords[n].kind is not keywords[n].VAR_KEYWORD
        ]
        if taken:
            raise TypeError(
                f"{owner}.body: inputs {taken} are named as compile()'s "
                f"keywords, so no shape could be given them; rename them"
            )
        values = {}
        optional = set()
        defaults = {}
        ranges = {}
        for p in params:
            if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD):
                if p.default is None:
                    optional.add(p.name)
                elif p.default is not p.empty:
                    raise TypeError(
                        f"{owner}.body: input {p.name!r} defaults to "
                        f"{p.default!r}; an input may only default to None"
                    )
            elif p.kind is p.KEYWORD_ONLY:
                ann = p.annotation
                marks = ann.__metadata__ if get_origin(ann) is Annotated else ()
                kinds = [k for k in Kind if k.value in marks]
                if not kinds:
                    raise TypeError(
                        f"{owner}.body: keyword-only parameter {p.name!r} "
                        f"is a per-call value and must be annotated Scratchpad[T] "
                        f"or Carried[T]"
                    )
                dtype = get_args(ann)[0]
                if np.dtype(dtype).kind == "f":
                    raise TypeError(
                        f"{owner}.body: per-call value {p.name!r} cannot be "
                        f"floating point: the scratchpad encoding zeroes the top "
                        f"two bits of the value"
                    )
                values[p.name] = (kinds[0], dtype)
                if p.default is not p.empty:
                    defaults[p.name] = p.default
                ranges |= {p.name: m for m in marks if isinstance(m, Range)}
            elif p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
                raise TypeError(f"{owner}.body: *args/**kwargs are not traceable")
        return cls(inputs, values, frozenset(optional), defaults, ranges)


class _Unbound(_Param):
    """A ``param`` not yet bound: no storage, only its shape and dtype."""


def param(*shape, dtype=bfloat16, source: Source | None = None) -> np.ndarray:
    """Return a weight a graph holds, declared by shape for ``Graph.load_state_dict`` to bind, or ``param(array)`` holding ``array``.

    A graph refuses to hold a bare array. ``source`` says where in a file ``array``
    was read from, keying a cache of what is derived from it.
    """
    if len(shape) == 1 and isinstance(shape[0], np.ndarray):
        a = shape[0]
        held = a if isinstance(a, _Param) else a.view(_Param)
        if source is not None:
            held.source = source
        return held
    return np.broadcast_to(np.zeros((), dtype), shape).view(_Unbound)


def walk(
    root, graphs: bool = True, shared: list[str] | None = None
) -> Iterator[tuple[str, Any, Any, Any]]:
    """Yield ``(path, x, container, key)`` per state and tensor under ``root``.

    Walks through containers and graphs' public attributes, each container
    once (repeats' paths to ``shared``); without ``graphs``, a nested graph
    is yielded whole.
    """
    seen: set[int] = set()

    def visit(x, path, parent, key):
        if (
            isinstance(x, State)
            or (is_operand(x) and not isinstance(x, Handle))
            or (not graphs and isinstance(x, Graph) and x is not root)
        ):
            yield path, x, parent, key
            return
        if isinstance(x, (list, tuple)):
            items = enumerate(x)
        elif isinstance(x, dict):
            items = x.items()
        elif dataclasses.is_dataclass(x) and not isinstance(x, type):
            items = ((f.name, getattr(x, f.name)) for f in dataclasses.fields(x))
        elif isinstance(x, SimpleNamespace):
            items = vars(x).items()
        elif isinstance(x, Graph):
            items = ((k, v) for k, v in vars(x).items() if not k.startswith("_"))
        else:
            return
        if id(x) in seen:
            if shared is not None:
                shared.append(path)
            return
        seen.add(id(x))
        for k, item in items:
            yield from visit(item, f"{path}.{k}" if path else str(k), x, k)

    return visit(root, "", None, None)


class Graph:
    """A graph: a subclass whose ``body`` is recorded on handles.

    ``body``'s positional parameters are the inputs (one defaulting to None
    may be left out), its keyword-only ones the per-call values, its return
    the outputs; ``signature()`` may name them instead. Weights and states
    are what it holds, by attribute path (``self.layers[3].q`` is
    ``layers.3.q``); ``profile`` is a ``Profile`` or a directory of
    ``<device>.json`` ones. Called in another graph's body, it records there.
    """

    profile: Profile | Path | None = None

    def body(self, *inputs: Any, **values: Any) -> Any:
        raise NotImplementedError(f"{type(self).__name__} defines no body()")

    def signature(self) -> inspect.Signature:
        """Return the inputs and per-call values ``body`` takes, ``self`` left out.

        ``body``'s own parameters, unless a subclass names them here.
        """
        signature = inspect.signature(type(self).body, eval_str=True)
        return signature.replace(parameters=list(signature.parameters.values())[1:])

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        # A body of its own is checked as its class is made, unless the
        # class names its parameters in signature() instead.
        if "body" in cls.__dict__ and cls.signature is Graph.signature:
            signature = inspect.signature(cls.body, eval_str=True)
            parameters = list(signature.parameters.values())[1:]
            _Parameters.of(cls.__name__, signature.replace(parameters=parameters))

    def __repr__(self) -> str:
        recorded = dict.fromkeys([*self._versions, *self._references])
        shapes = "; ".join(
            ", ".join(f"{n}={shape} {dtype}" for n, shape, dtype in signature)
            for signature in recorded
        )
        return f"{self.name}({shapes})"

    @functools.cached_property
    def _parameters(self) -> _Parameters:
        return _Parameters.of(type(self).__name__, self.signature())

    @property
    def name(self) -> str:
        return type(self).__name__

    @functools.cached_property
    def _versions(self) -> dict[Version, CompiledGraph]:
        return {}

    @functools.cached_property
    def _references(self) -> dict[Version, Recording]:
        return {}

    @functools.cached_property
    def _coded(self) -> dict:
        """The coded rows derived from the weights, shared by every version."""
        return {}

    @functools.cached_property
    def _arena(self) -> ScratchArena:
        return ScratchArena(ArenaPlan(ALIGNMENT))

    @functools.cached_property
    def _carry(self) -> State | None:
        if not self._parameters.carried:
            return None
        return State((2, len(self._parameters.carried)), np.int32, CARRY)

    @property
    def versions(self) -> dict[Version, CompiledGraph]:
        return dict(self._versions)

    @property
    def arena(self) -> ScratchArena:
        return self._arena

    def held(self) -> dict[int, tuple[str, Any]]:
        """Each ``param``, ``weight`` and state held, by ``id``, with its path.

        Raises:
            TypeError: A ``param`` was never loaded, or a held array is no ``param``.
        """
        held: dict[int, tuple[str, Any]] = {}
        for path, x, _, _ in walk(self):
            if isinstance(x, _Unbound):
                raise TypeError(f"{self.name}: {path} was never loaded")
            if isinstance(x, np.ndarray) and not isinstance(x, _Param):
                raise TypeError(
                    f"{self.name}: {path} is an array, not a weight: "
                    f"wrap it in iron.param"
                )
            if isinstance(x, (_Param, Weight, State)):
                held.setdefault(id(x), (path, x))
        return held

    def release(self) -> None:
        """Free the device memory this graph's versions and arena hold.

        A call after it loads them again.
        """
        for version in self._versions.values():
            version.release()
        if "_arena" in vars(self):
            self._arena.release()

    def load_state_dict(self, tree, *, path: str = "") -> None:
        """Bind each ``param`` held, at any depth, to its tensor in ``tree``.

        The tensor is found at ``path`` (this graph's prefix, ``"model."``)
        plus its dotted path in ``tree``, cast as torch's ``copy_``; a param
        held at several paths binds once.

        Raises:
            ValueError: ``path`` lacks its trailing dot, the graph is already
                loaded, or a tensor is missing, extra, or of another shape or
                kind, one error naming every such path.
            TypeError: A param is in a tuple or a frozen dataclass.
        """
        if path and not path.endswith("."):
            raise ValueError(
                f"{self.name}: load_state_dict's path {path!r} must end in a dot"
            )
        if self.__dict__.get("_bound"):
            raise ValueError(f"{self.name}: already loaded")
        tensors = {n: t for n, t, _, _ in walk(tree) if n.startswith(path)}
        tied: dict[int, list[str]] = {}
        params: dict[str, _Unbound] = {}
        shared: list[str] = []
        for n, p, parent, _ in walk(self, shared=shared):
            if not isinstance(p, _Unbound):
                continue
            if isinstance(parent, tuple) or (
                dataclasses.is_dataclass(parent)
                and cast(Any, parent).__dataclass_params__.frozen
            ):
                raise TypeError(
                    f"{self.name}: {path}{n} is in a tuple or a frozen "
                    f"dataclass, which load_state_dict cannot rebind; hold it in a list"
                )
            tied.setdefault(id(p), []).append(path + n)
            params.setdefault(tied[id(p)][0], p)
        held = {n for paths in tied.values() for n in paths}
        missing = sorted(params.keys() - tensors.keys())
        extra = sorted(
            n
            for n in tensors.keys() - held
            if not any(n.startswith(f"{path}{s}.") for s in shared)
        )
        given = [(n, p, tensors[n]) for n, p in params.items() if n in tensors]
        shapes = [
            f"{n} {tuple(t.shape)}, not {p.shape}"
            for n, p, t in given
            if tuple(t.shape) != p.shape
        ]
        kinds = [
            f"{n} {t.dtype}, not {p.dtype}"
            for n, p, t in given
            if _kind(t.dtype) != _kind(p.dtype)
        ]
        if missing or extra or shapes or kinds:
            found = {
                "missing": missing,
                "extra": extra,
                "wrong shape": shapes,
                "wrong kind": kinds,
            }
            raise ValueError(
                f"{self.name}: cannot load: "
                + "; ".join(f"{k} {', '.join(v)}" for k, v in found.items() if v)
            )
        for first, *others in tied.values():
            tensors[first] = param(
                np.asanyarray(tensors[first]).astype(params[first].dtype, copy=False)
            )
            tensors.update(dict.fromkeys(others, tensors[first]))
        for n, x, parent, key in walk(self, graphs=False):
            if isinstance(x, Graph):
                if not x.__dict__.get("_bound"):
                    x.load_state_dict(tensors, path=f"{path}{n}.")
            elif not isinstance(x, _Unbound):
                continue
            elif isinstance(parent, (list, dict)):
                parent[key] = tensors[path + n]
            else:
                setattr(parent, key, tensors[path + n])
        self._bound = True

    def record(self, version: Version | None = None, /, **shapes) -> Recording:
        """Run ``body`` on handles of the given shapes.

        An optional input given none is None.

        Args:
            version: The graph version whose profile entries its steps take
                (``Profile.make``), for a part of that version recorded at
                other shapes; None for the version ``shapes`` make.
            **shapes: Each input's shape and dtype, by name.
        """
        shapes = {k: v for k, v in shapes.items() if v is not None}
        params = self._parameters
        missing = [
            p for p in params.inputs if p not in shapes and p not in params.optional
        ]
        unknown = [k for k in shapes if k not in params.inputs]
        if missing or unknown:
            raise TypeError(
                f"{self.name}: shapes for {missing} missing"
                + (f"; {unknown} are not inputs" if unknown else "")
            )
        inputs: list[Handle] = []
        args: list[Handle | None] = []
        for name in params.inputs:
            if name not in shapes:
                args.append(None)
                continue
            shape, dtype = _shape_and_dtype(shapes[name])
            inputs.append(Handle.whole(shape, dtype, name, "input"))
            args.append(inputs[-1])
        values = [PerCall(n, kind, dtype) for n, (kind, dtype) in params.values.items()]
        with Recorder(
            self.name,
            self._profile(),
            self.held(),
            params.inputs,
            self._coded,
            (
                version_key({h.name: (h.shape, h.dtype) for h in inputs})
                if version is None
                else version
            ),
        ) as recorder:
            given = {v.name: v for v in values}
            # A value's declared range holds every call to it.
            recorder.limits += params.limits(self.name, given)
            result = self.body(*args, **given)
        items, carry = self._split_carry(result)
        outputs = self._outputs(items, recorder)
        return recorder.finish(
            inputs,
            outputs,
            values,
            self._recorded_carry(carry, values, recorder),
            graph=self,
        )

    def _split_carry(self, result) -> tuple[list, Carry | None]:
        if result is None:
            items = []
        elif isinstance(result, (tuple, list)):
            items = list(result)
        else:
            items = [result]
        carry = items.pop() if items and isinstance(items[-1], Carry) else None
        if any(isinstance(item, Carry) for item in items):
            raise TypeError(f"{self.name}: iron.carry(...) is returned last")
        names = [] if carry is None else list(carry)
        carried = self._parameters.carried
        missing = [n for n in carried if n not in names]
        unknown = [n for n in names if n not in carried]
        if missing or unknown:
            raise TypeError(
                f"{self.name}: carries {names}, but its Carried values are "
                f"{carried}"
                + (f"; return iron.carry({missing[0]}=...)" if missing else "")
            )
        return items, carry

    def _recorded_carry(
        self, carry: Carry | None, values: list[PerCall], recorder: Recorder
    ) -> dict[str, Handle | Affine]:
        """Each next value: an expression of the values, or one element the graph computed."""
        if carry is None:
            return {}
        dtypes = {v.name: v.scalar_type for v in values}
        found: dict[str, Handle | Affine] = {}
        for name, nxt in carry.items():
            if isinstance(nxt, Affine):
                found[name] = nxt
                continue
            if not isinstance(nxt, Handle):
                raise TypeError(
                    f"{self.name}: the next {name} is {nxt!r}; carry an "
                    f"expression of the values or a handle the graph computed"
                )
            if nxt.layout != Dense() or nxt.role == "input" or nxt.elements != 1:
                raise TypeError(
                    f"{self.name}: the next {name} is {nxt!r}; a carried "
                    f"handle is one whole element the graph computed"
                )
            if bfp.dtype_name(nxt.dtype) != bfp.dtype_name(dtypes[name]):
                raise TypeError(
                    f"{self.name}: the next {name} is {nxt!r}, but {name} "
                    f"is {np.dtype(dtypes[name]).name}"
                )
            if nxt.role == "intermediate":
                _rename(nxt, recorder.fresh(f"carry_{name}"))
            found[name] = nxt
        return found

    def _outputs(self, items: list, recorder: Recorder) -> list:
        outputs = []
        for i, item in enumerate(items):
            if not isinstance(item, Handle) or item.layout != Dense():
                raise TypeError(
                    f"{self.name} returned {item!r}; a graph returns whole "
                    f"handles produced inside it"
                )
            if item.role == "input":
                raise TypeError(
                    f"{self.name} returns its input {item.name!r} unchanged"
                )
            if item.role == "intermediate":
                _rename(
                    item,
                    recorder.fresh(f"out{i}" if len(items) > 1 else "out"),
                )
            outputs.append(item)
        return outputs

    def compile(
        self,
        *,
        dev: Device | None = None,
        full_elf: bool | None = None,
        check: bool = False,
        teardown: bool = False,
        feeds: CompiledGraph | None = None,
        **shapes: Sequence[int] | tuple[Sequence[int], DTypeLike],
    ) -> CompiledGraph:
        """Compile and return the version for these input shapes.

        Compile all before the first call, as a later one grows (copies) the
        arena.

        Args:
            dev: The device, for this compile alone; else the current one.
            full_elf: One full ELF, else an xclbin per step; ``None`` derives it.
            check: Run each step on its own dispatch, raising at the first
                outside its ``tolerance()``.
            teardown: Undo a full ELF's configurations once their steps are
                done, rather than resetting the array before the next
                (``plan``'s own, refused for an xclbin per step).
            feeds: The version a full ELF's Emit starts; by default itself
                when it takes no tensor.
            **shapes: Each input's shape, or ``(shape, dtype)``.
        """
        with (
            aie_utils.set_current_device(dev)
            if dev is not None
            else contextlib.nullcontext()
        ):
            designs = self._planned(full_elf, check, shapes, teardown=teardown)
            built: list[CompiledGraph] = []
            for boxes, recording, chosen, fused, packing in designs:
                logger.info("%s", recording.report(chosen, self.name))
                emit, sized = self._emit(recording, chosen, feeds)
                if emit is not None and len(designs) > 1:
                    raise NotImplementedError(
                        f"{self.name}: a looping version with a design per range of "
                        f"its per-call values is not built yet"
                    )
                version = CompiledGraph(
                    recording,
                    chosen,
                    check=check,
                    arena=self._arena,
                    emit=emit,
                    fusions=fused,
                    packing=packing,
                )
                if sized is not None and len(version.parameters) != len(sized):
                    read = {p.name for p in version.parameters}
                    raise NotImplementedError(
                        f"{self.name}: the image reads {len(version.parameters)} of "
                        f"the {len(sized)} words its Emit was sized for; a word it "
                        f"reads only through a derivation cannot be fed yet (sized "
                        f"for but not read: "
                        f"{sorted(w.symbol for w in sized if w.symbol not in read)})"
                    )
                version.boxes = boxes
                built.append(version)
            version = built[0]
            version.ranged = built[1:]
            self._versions[version.recording.version] = version
            return version

    def _planned(
        self,
        full_elf: bool | None,
        check: bool,
        shapes: Mapping[str, Any],
        teardown: bool = False,
    ) -> list[
        tuple[
            tuple[tuple[str, tuple[int, int]], ...],
            Recording,
            Plan,
            tuple[Fusion, ...],
            Packing,
        ]
    ]:
        """Record the version for ``shapes`` as ``compile`` builds it on the current device: weights coded, profile applied, planned.

        A design per combination of the ranges of the profile's variants
        over its per-call values, each value it binds at compile time fixed
        (``Recording.selected``), with the ranges it serves; one design, of
        none, where there are none.
        """
        recording = self.record(**shapes)
        recording.code_weights()
        profile = self._profile()
        designs: list[tuple[tuple[tuple[str, tuple[int, int]], ...], Recording, Any]]
        designs = [((), recording, profile)]
        if not check and profile is not None:
            profile = profile.for_part(attached_part()).for_version(
                recording.version
            )
            names = {v.name for v in recording.values}
            sets = [v for v in profile.variants() if set(v.values) <= names]
            if sets or any(
                b.how == "compile" and b.value in names for b in profile.bindings()
            ):
                designs = []
                for combo in itertools.product(*(v.ranges for v in sets)):
                    boxes = tuple(
                        (name, span)
                        for v, (box, _) in zip(sets, combo, strict=True)
                        for name, span in zip(v.values, box, strict=True)
                    )
                    design, chosen = recording.selected(
                        profile, {name: hi for name, (_, hi) in boxes}
                    )
                    designs.append((boxes, design, chosen))
            else:
                designs = [((), recording, profile)]
        planned = []
        for boxes, design, design_profile in designs:
            fused: tuple[Fusion, ...] = ()
            packing = Packing()
            elf, torn, switch = full_elf, teardown, None
            if not check and design_profile is not None:
                design, fused, packing = apply_profile(
                    design, design_profile, require_device()
                )
                chosen_elf, chosen_teardown, switch = packaged(design, design_profile)
                elf = chosen_elf if elf is None else elf
                torn = torn or chosen_teardown
            chosen = plan(
                require_device(),
                design,
                elf,
                check,
                step_words=_step_words(design),
                fusions=fused,
                teardown=torn,
                switch=switch,
            )
            planned.append((boxes, design, chosen, fused, packing))
        return planned

    def held_bytes(
        self, versions: Sequence[Mapping[str, Any]], dev: Device | None = None
    ) -> int:
        """Return bytes the versions for ``versions`` (input shapes) hold on the device once loaded, laid out as ``compile`` builds them but not built.

        Their shared arena and each one's own buffers outside it (``Image.held_bytes``).
        """
        arena = ArenaPlan(ALIGNMENT)
        held = 0
        # The arena keys a resident by id(array): a freed version's ids may recur.
        recordings = []
        with (
            aie_utils.set_current_device(dev)
            if dev is not None
            else contextlib.nullcontext()
        ):
            for shapes in versions:
                for _, recording, chosen, fused, packing in self._planned(
                    None, False, shapes
                ):
                    recordings.append(recording)
                    held += unbuilt_image(
                        recording, chosen, arena=arena, fusions=fused, packing=packing
                    ).held_bytes()
        return held + arena.size

    def _emit(
        self, recording: Recording, chosen: Plan, feeds: CompiledGraph | None
    ) -> tuple[EmitSite | None, list[Word] | None]:
        """Append the Emit step a looping full ELF with carried values ends in.

        Sized for ``feeds``' words or its own; returns it and those own words.

        Raises:
            ValueError: ``feeds`` is not a full-ELF version of this graph, or
                this version does not loop.
        """
        loops = feeds is not None or not recording.inputs
        if not (chosen.full_elf and recording.carry and loops) or recording.host:
            if feeds is not None:
                raise ValueError(
                    f"{self.name}: only a full-ELF version with carried values "
                    f"and no host step feeds another"
                )
            return None, None
        sized = None
        if feeds is None:
            sized = _words(recording, share=True, extents=False)[0]
            slots = len(sized)
        elif feeds.emit is None or not any(feeds is v for v in self._versions.values()):
            raise ValueError(
                f"{self.name}: feeds= takes a full-ELF version of this graph, "
                f"got {feeds!r}"
            )
        else:
            slots = len(feeds.parameters)
        assert self._carry is not None
        emit = attach_emit(recording, self._parameters.carried, self._carry, slots)
        return emit, sized

    def _given(self, tensors) -> dict[str, Any]:
        params = self._parameters
        if len(tensors) > len(params.inputs):
            raise TypeError(
                f"{self.name} takes {len(params.inputs)} input(s), got {len(tensors)}"
            )
        given = {n: t for n, t in zip(params.inputs, tensors) if t is not None}
        missing = [
            p for p in params.inputs if p not in given and p not in params.optional
        ]
        if missing:
            raise TypeError(f"{self.name}: inputs {missing} missing")
        return given

    def __call__(self, *tensors, **values) -> Any:
        given = self._given(tensors)
        values = {**self._parameters.defaults, **values}
        _check_values(self.name, self._parameters.values, values)
        if graph_recorder.get() is not None:
            if self._parameters.carried:
                raise TypeError(
                    f"{self.name}: a graph called in another's body carries "
                    f"no values of its own; its caller carries them"
                )
            # Its values' declared ranges hold the caller's expressions.
            graph_recorder.get().limits += self._parameters.limits(self.name, values)
            return self.inline(
                self.body, *(given.get(n) for n in self._parameters.inputs), **values
            )
        shapes: dict[str, Any] = {
            name: (tuple(int(n) for n in t.shape), np.dtype(t.dtype).type)
            for name, t in given.items()
        }
        signature = version_key(shapes)
        version = self._versions.get(signature)
        if version is None:
            if any(v.is_loaded for v in self._versions.values()):
                loaded = "; ".join(
                    ", ".join(f"{n}={s} {d}" for n, s, d in v) or "no input"
                    for v in self._versions
                )
                given = ", ".join(f"{n}={s} {d}" for n, s, d in signature)
                raise ValueError(
                    f"{self.name}: no loaded version takes {given} (loaded: "
                    f"{loaded}); compile every shape before the first call"
                )
            logger.info("%s: compiling for %s", self.name, shapes)
            version = self.compile(**shapes)
        return version(*given.values(), **values)

    def inline(self, method: Callable, /, *args, **kwargs) -> Any:
        """Record ``method``, one of this graph's, into the graph being recorded.

        Recorded under a profile set on this instance, else the recording graph's, else
        this class's; the recording graph names its values.

        Raises:
            TypeError: No graph's body is being recorded.
        """
        recorder = graph_recorder.get()
        if recorder is None:
            raise TypeError(f"{self.name}: inline() records into a graph's body")
        if "profile" not in vars(self) and recorder.profile is not None:
            return method(*args, **kwargs)
        own = self._profile()
        if own is None:
            return method(*args, **kwargs)
        previous, recorder.profile = recorder.profile, own
        try:
            return method(*args, **kwargs)
        finally:
            recorder.profile = previous

    def reference(self, *tensors, dev=None, **values) -> Any:
        """Run the body on the host, each step through its operator's ``reference()``.

        Tiled for ``dev`` (else the current device) without needing an NPU;
        outputs are numpy arrays of their shape, cut to bounds.

        Raises:
            RuntimeError: No device is given or bound.
            TypeError: An input or per-call value is missing or unknown.
            IndexError: The values index or bound a view outside it.
        """
        given = {n: np.asarray(t) for n, t in self._given(tensors).items()}
        values = {**self._parameters.defaults, **values}
        _check_values(self.name, self._parameters.values, values)
        shapes: dict[str, Any] = {
            n: (t.shape, np.dtype(t.dtype).type) for n, t in given.items()
        }
        with (
            aie_utils.set_current_device(dev)
            if dev is not None
            else contextlib.nullcontext()
        ):
            require_device()
            signature = version_key(shapes)
            recording = self._references.get(signature)
            if recording is None:
                token = device_fit.set(False)
                try:
                    recording = self._references[signature] = self.record(**shapes)
                finally:
                    device_fit.reset(token)
            outputs, carry = recording.reference(given, values)
        return _results(outputs, Carry(**carry) if recording.carry else None)

    def _profile(self) -> Profile | None:
        profile = self.profile
        if isinstance(profile, (str, Path)):
            dev = require_device()
            path = Path(profile) / f"{dev.name}.json"
            if not path.exists():
                raise ValueError(f"{self.name}: no profile {path}")
            profile = Profile.load(path)
        return profile


def profile_folds(recording: Recording, profile: Profile) -> tuple[Fusion, ...]:
    """Return the folds ``profile`` applies to ``recording``, as its image does.

    Its folds chosen (``chosen_folds``), then each its entries compose
    (``composed_folds``) over steps none of those takes.

    Raises:
        Unresolvable: A fold an entry composes does not resolve.
    """
    folds = chosen_folds(recording, profile)
    folded = {s for f in folds for s in f.steps}
    return folds + tuple(
        f for f in composed_folds(recording, profile) if not folded & set(f.steps)
    )


def image_recording(
    recording: Recording, profile: Profile, batched: bool = False
) -> Recording:
    """Return the recording ``profile``'s image of ``recording`` is composed from: what ``fit`` analyses and every build composes.

    Its steps run as the graphs ``profile`` substitutes
    (``Recording.substituted``), its version as its schedule builds it
    (``Recording.scheduled``) where ``batched``, else a call at a time in
    the order its regions take (``Recording.ordered``), and its folds
    applied, each step as recorded: a build gives it its shape's entries'
    tunables, then its region's over them (``Profile.as_built``), and fit
    analyses it at its entries (``Profile.tuned``).

    Raises:
        NotImplementedError: Substituting, scheduling or ordering does not
            build it yet.
        ValueError: A substitution, its schedule, its order or a fold
            refuses it.
    """
    profile = profile.for_part(attached_part()).for_version(recording.version)
    recording = recording.substituted(profile)
    recording = recording.scheduled(profile) if batched else recording.ordered(profile)
    folds = profile_folds(recording, profile)
    if folds:
        recording = apply_folds(recording, folds)
    return recording


def apply_profile(
    recording: Recording, profile: Profile, dev, batched: bool = False
) -> tuple[Recording, tuple[Fusion, ...], Packing]:
    """Return ``recording`` as ``profile`` compiles it on ``dev``.

    The recording its image is composed from (``image_recording``, its calls
    batched where ``batched``), its composition entries' tunables and
    regions (``composed``), which win over a tunable entry's
    (``Profile.as_built``), its fusions and their steps'
    tunables, and its packings and configurations (``configured``). A
    fusion entry's fusion overlapping a composed region gives way to it. A
    region of one step whose runtime plan chooses a burst length, a
    transfer size, chunks or tasks in flight gives them to its step's
    operator (``Operator.burst_length``, ``Operator.transfer_bytes``,
    ``Operator.transfer_chunks``, ``Operator.transfers_in_flight``). A buffer a
    configuration keeps on chip is read from there by its steps
    (``Recording.resided``). An entry scoped to a device part applies only
    on that part (``attached_part``); where no runtime reads the part, none
    applies, and the log says which.
    """
    part = attached_part()
    if part is None:
        scoped = [e for e in profile.entries() if e.scope.device_part is not None]
        if scoped:
            logger.warning(
                "%s: no NPU runtime reads this host's part, so the profile's %d "
                "entries scoped to parts %s do not apply",
                recording.name,
                len(scoped),
                sorted({str(e.scope.device_part) for e in scoped}),
            )
    profile = profile.for_part(part).for_version(recording.version)
    recording = image_recording(recording, profile, batched)
    tunables, regions = composed(recording, profile, dev)
    built = {
        i: profile.as_built(step.op, tunables.get(i, {}), recording.version)
        for i, step in enumerate(recording.steps)
    }
    recording = rebuild(recording, {i: t for i, t in built.items() if t}, dev)
    # A region of one step whose runtime plan chooses a burst length, a
    # transfer size, chunks or tasks in flight: its operator's sequence takes
    # them, the first entry naming the step winning.
    access: dict[int, dict[str, int]] = {}
    for entry in profile.entries():
        root = entry.root
        if not isinstance(root, Region) or len(root.steps()) != 1:
            continue
        plan = root.runtime or RuntimePlan()
        chosen = {
            name: value
            for name, value in (
                ("burst_length", plan.burst),
                ("transfer_bytes", plan.transfer_bytes),
                ("transfer_chunks", None if plan.chunks == 1 else plan.chunks),
                ("transfers_in_flight", plan.in_flight),
            )
            if value is not None
        }
        for (s,) in recording.occurrences(entry) if chosen else ():
            for name, value in chosen.items():
                access.setdefault(s, {}).setdefault(name, value)
    if access:
        steps = list(recording.steps)
        rebuilt: dict[int, list] = {}
        for s, given in access.items():
            op = steps[s].op.replace(**given).resolved(dev)
            rebuilt.setdefault(id(recording.steps[s].op), []).append(op)
            steps[s] = dataclasses.replace(steps[s], op=op)
        recording = dataclasses.replace(recording, steps=steps)
        recording.rebind(rebuilt)
    # Each state laid out other than as recorded: each step walking it walks
    # it so, the host's reads and writes going through it. Each buffer a
    # configuration keeps on chip: its steps read it from there.
    with aie_utils.set_current_device(dev):
        recording = recording.laid(profile.state_layouts()).resided(profile)
    taken = {s for f in regions for s in f.steps}
    fused = regions + tuple(
        f for f in graph_fusions(recording, profile) if not taken & set(f.steps)
    )
    if fused:
        recording = apply_fusion_tunables(recording, profile, fused, dev)
    recording, packing = apply_packings(recording, profile, fused, dev)
    return recording, fused, configured(recording, profile, fused, packing, dev)


def packaged(
    recording: Recording, profile: Profile
) -> tuple[bool | None, bool, Switch | None]:
    """Return the packaging ``profile`` chooses for ``recording``: a full ELF or not, teardown, and how each configuration is entered.

    A full ELF where its version's schedule packages one, an xclbin per step
    where it packages that, and None where it chooses neither; teardown
    where a configuration entry it runs is torn down after use; the switch
    its configuration entries name (``Plan.switch``), or None. aiecc enters
    every configuration of an image alike, so an entry naming no switch, and
    a configuration no entry names, take the one another names. A full reload
    (``Switch.RELOAD``) leaves each configuration's PDI to the firmware, and
    one entered as control packets (``Switch.CONTROL_PACKETS``) streams it.
    One entered by its changed cores (``Switch.CHANGED_CORES``) is its
    teardown's: each configuration a teardown precedes keeps the core
    programs it shares with the one before (mlir-aie writes it ``after``
    that one).

    Raises:
        ValueError: Its version's schedules choose both packagings, or a
            configuration is entered by its changed cores and not torn down.
        NotImplementedError: Its configurations differ on teardown, or on
            how a call enters them: aiecc tears down, and loads, every
            configuration of an image alike.
    """
    profile = profile.for_part(attached_part())
    chosen = {
        s.packaging
        for s in profile.schedules()
        if s.version == recording.version and s.packaging is not None
    }
    if len(chosen) > 1:
        raise ValueError(f"{recording.name}: its schedules choose {sorted(chosen)}")
    teardown = {
        e.root.teardown
        for e in profile.entries()
        if isinstance(e.root, Configuration)
        and e.root.teardown is not None
        and recording.occurrences(e)
    }
    if len(teardown) > 1:
        raise NotImplementedError(
            f"{recording.name}: tearing down some of its configurations and not "
            f"others is not built yet: aiecc tears down every one or none"
        )
    switches = {
        e.root.switch
        for e in profile.entries()
        if isinstance(e.root, Configuration)
        and e.root.switch is not None
        and recording.occurrences(e)
    }
    if len(switches) > 1:
        raise NotImplementedError(
            f"{recording.name}: entering some of its configurations one way and "
            f"others another is not built yet: aiecc loads every one alike"
        )
    if switches == {Switch.CHANGED_CORES} and teardown != {True}:
        raise ValueError(
            f"{recording.name}: a configuration entered by its changed cores "
            f"keeps the programs the one before leaves, which only a teardown, "
            f"in place of the reset between them, leaves in place"
        )
    return (
        None if not chosen else chosen == {"full_elf"},
        teardown == {True},
        next(iter(switches), None),
    )


def unbuilt_image(
    recording: Recording,
    plan: Plan,
    *,
    check: bool = False,
    arena: ArenaPlan | None = None,
    fusions: Sequence[Fusion] = (),
    packing: Packing = Packing(),
) -> Image:
    """Return ``recording``'s image under ``plan`` as ``CompiledGraph`` builds it, laid out (``Image.prepare``) and not built.

    Its residents placed in ``arena`` where given, as a graph's versions share one.
    """
    _, shared = _words(recording, share=plan.full_elf, extents=not plan.full_elf)
    if not plan.full_elf:
        merged = merges(recording, fusions, packing, require_device())
        fusions = sorted((*fusions, *merged), key=lambda f: f.steps[0])
    packaging = (
        FullELF(
            commands=plan.commands,
            shared_words=shared,
            packing=packing,
            teardown=plan.teardown,
            switch=plan.switch,
        )
        if plan.full_elf
        else PerStep(check)
    )
    placement: dict[str, Any] = (
        {} if arena is None else dict(arena=arena, residents=recording.residents)
    )
    return Image(recording, packaging, fusions=fusions, **placement).prepare()


class CompiledGraph:
    """A recorded graph built into an image, ready to call.

    Called with the per-call values this version reads (``Recording.reads``);
    the graph's others go unused.
    """

    def __init__(
        self,
        recording: Recording,
        plan: Plan,
        check: bool = False,
        arena: ScratchArena | None = None,
        emit: EmitSite | None = None,
        fusions: Sequence[Fusion] = (),
        packing: Packing = Packing(),
    ):
        self.recording = recording
        self.plan = plan
        self.arena = arena
        self.emit = emit
        self.words, self.shared = _words(
            recording, share=plan.full_elf, extents=not plan.full_elf
        )
        self.sequence = unbuilt_image(
            recording,
            plan,
            check=check,
            arena=None if arena is None else arena.plan,
            fusions=fusions,
            packing=packing,
        ).compile()
        self.image = self.sequence.image
        self.artifacts = self.sequence.artifacts
        if plan.full_elf:
            # An extent read only through its derivations has no word.
            self.words = [
                w for w in self.words if w.symbol in self.artifacts.parameters
            ]
        self._callable = None
        self._addressed: dict[str, tuple[Any, int]] = {}
        # Shared with the arena when there is one: its weights are every image's.
        self._loaded: set = set() if arena is None else arena.loaded
        # The ranges of per-call values this design serves, and the version's
        # designs for the others (``Graph.compile``), which a call picks from.
        self.boxes: tuple[tuple[str, tuple[int, int]], ...] = ()
        self.ranged: list[CompiledGraph] = []

    @property
    def callable(self) -> FullELFCallable | PerStepCallable:
        """The loaded image, made on first use so a host without an NPU can compile."""
        if self._callable is None:
            self._callable = self.sequence.get_callable(self.arena)
        return self._callable

    def release(self) -> None:
        """Free this version's runs, image and the buffers it holds outside the arena, its other designs' too."""
        for design in self.ranged:
            design.release()
        if isinstance(self._callable, FullELFCallable):
            self._callable.release(force=True)
        self._callable = None
        self._addressed.clear()
        if self.arena is None:
            self._loaded.clear()

    @property
    def parameters(self) -> list[Parameter]:
        return self.artifacts.parameter_table

    @property
    def is_loaded(self) -> bool:
        return self._callable is not None

    def __repr__(self) -> str:
        inputs = ", ".join(
            f"{h.name}={h.shape} {bfp.dtype_name(h.dtype)}"
            for h in self.recording.inputs
        )
        report = self.recording.report(self.plan, f"{self.recording.name}({inputs})")
        if self.artifacts.directory is None:
            return report
        return f"{report}\n  built in {self.artifacts.directory}"

    def _ref(self, x) -> BufferRef:
        if isinstance(x, State):
            return BufferRef(self.recording.states[id(x)][1].name)
        if isinstance(x, Handle):
            return x.ref()
        key = id(x.array) if isinstance(x, Weight) else id(x)
        if key in self.recording.weights:
            return BufferRef(self.recording.weights[key][1].name)
        raise KeyError(f"{x!r} is not a state, weight or handle of this graph")

    def _storage(self, x):
        ref = self._ref(x)
        if ref.nbytes is not None:
            return self.callable.get_buffer(ref)
        return self.callable.get_storage(ref.root)

    def write(self, x, tensor) -> None:
        buf = self._storage(x)
        laid = self.recording.laid_out.get(self._ref(x).root)
        if laid is not None:
            layout, shape = laid
            tensor = np.asarray(tensor).reshape(-1)[layout.arrangement(shape)]
        _store(buf.numpy_view()[: int(np.prod(x.shape))], tensor)
        buf.to("npu")

    def read(self, x):
        """``x``'s buffer as the device left it: a view of its host memory, or, for a state laid out otherwise, a copy as recorded."""
        buf = self._storage(x)
        held = buf.numpy()[: int(np.prod(x.shape))]
        laid = self.recording.laid_out.get(self._ref(x).root)
        if laid is not None:
            layout, shape = laid
            logical = np.empty_like(held)
            logical[layout.arrangement(shape)] = held
            held = logical
        return held.reshape(tuple(x.shape))

    def push(self, x) -> None:
        """Send to the device what the host wrote into ``read(x)``'s view.

        Raises:
            NotImplementedError: ``x`` is a state laid out otherwise, whose
                ``read`` is a copy: ``write`` it.
        """
        if self._ref(x).root in self.recording.laid_out:
            raise NotImplementedError(
                f"pushing a host edit of {x!r}, laid out otherwise, is not built: "
                f"write it"
            )
        buf = self._storage(x)
        buf.numpy_view()  # marks the host copy the newer, so to() sends it
        buf.to("npu")

    def _copy_in(
        self,
        name,
        tensor,
        release: Callable[[np.ndarray], None] | None = None,
        piece_bytes: int = UPLOAD_PIECE,
        run: FullELFRun | PerStepSlot | None = None,
    ) -> None:
        call = self.callable
        if run is None:
            storage = call.get_storage(name)
        elif isinstance(run, FullELFRun):
            assert isinstance(call, FullELFCallable), "a run is a full ELF's"
            storage = call.get_storage(name, run)
        else:
            assert isinstance(call, PerStepCallable), "a slot is an xclbin per step's"
            storage = call.get_storage(name, run)
        _store(storage.numpy_view()[: np.size(tensor)], tensor, release, piece_bytes)

    def upload(
        self,
        release: Callable[[np.ndarray], None] | None = None,
        piece_bytes: int = UPLOAD_PIECE,
    ) -> None:
        """Copy every closed-over weight into its buffer, once per storage."""
        for key, (tensor, handle) in self.recording.weights.items():
            if key not in self._loaded:
                if isinstance(tensor, CodedWeight):
                    tensor = tensor.encode()
                self._copy_in(handle.name, tensor, release, piece_bytes)
                self._loaded.add(key)

    def load(
        self,
        release: Callable[[np.ndarray], None] | None = None,
        piece_bytes: int = UPLOAD_PIECE,
    ) -> CompiledGraph:
        """Load the image, upload its weights and open its hw_context now rather than on first call, its other designs' too."""
        for design in self.ranged:
            design.load(release, piece_bytes)
        call = self.callable
        self.upload(release, piece_bytes)
        if isinstance(call, FullELFCallable):
            # The first hw_context after the NPU autosuspends pays its resume (~130 ms).
            call.handle
        return self

    def __call__(self, *tensors, **values) -> Any:
        """Run the call on the design whose ranges hold ``values``.

        Raises:
            ValueError: No design's ranges hold ``values``.
        """
        if self.ranged:
            design = next(
                (
                    d
                    for d in (self, *self.ranged)
                    if all(lo <= values[n] <= hi for n, (lo, hi) in d.boxes)
                ),
                None,
            )
            if design is None:
                raise ValueError(
                    f"{self.recording.name}: no design's ranges hold {values}"
                )
            if design is not self:
                return design(*tensors, **values)
        self._stage(tensors, values)
        call = self.callable
        hosted: dict[int, list[HostStep]] = {}
        for s in self.recording.host:
            hosted.setdefault(s.at, []).append(s)
        if isinstance(call, FullELFCallable):
            edges = (0, *self.plan.commands, len(self.recording.steps))
            between = {
                edges.index(at): functools.partial(self._host, held, values)
                for at, held in hosted.items()
            }
            idle = (
                self.plan.idle(self.recording.steps, values)
                if self.plan.commands
                else frozenset()
            )
            call(idle=idle, between=between)
        else:
            call(
                idle=self.plan.idle(self.recording.steps, values, call.starts),
                between={
                    at: functools.partial(self._host, held, values)
                    for at, held in hosted.items()
                },
            )
        outputs = [self.callable.get_buffer(h.ref()) for h in self.recording.returned]
        if not self.recording.carry:
            return _results(outputs, None)
        return _results(outputs, self._next_values(values))

    def _host(self, steps: list[HostStep], values: Mapping[str, int]) -> None:
        """Run ``steps`` on the device's buffers, then push what they wrote.

        A state laid out otherwise (``Recording.laid_out``) is read as
        recorded and written back through its layout.
        """
        for s in steps:
            reads = []
            for h in s.reads:
                laid = self.recording.laid_out.get(h.name)
                if laid is None:
                    whole = self._storage(h).numpy()[: h.elements].reshape(h.shape)
                else:
                    whole = self._as_recorded(h, laid)
                reads.append(whole[h.valid_index(values)])
            with contextlib.ExitStack() as borrowed:
                writes = [
                    (
                        borrowed.enter_context(self._storage(h).overwrite())[
                            : h.elements
                        ].reshape(h.shape)
                        if h.name not in self.recording.laid_out
                        else self._as_recorded(h, self.recording.laid_out[h.name])
                    )
                    for h in s.writes
                ]
                s.fn(*reads, *writes)
            for h, written in zip(s.writes, writes):
                laid = self.recording.laid_out.get(h.name)
                if laid is not None:
                    layout, shape = laid
                    storage = self.callable.get_storage(h.name)
                    held = storage.numpy_view()[: int(np.prod(shape))]
                    start = h.ref().start // bfp.itemsize(h.dtype)
                    place = np.empty(held.size, dtype=np.int64)
                    place[layout.arrangement(shape)] = np.arange(held.size)
                    held[place[start : start + h.elements]] = written.reshape(-1)
                    storage.to("npu")
                    continue
                self._storage(h).to("npu")

    def _as_recorded(self, h: Handle, laid: tuple) -> np.ndarray:
        """Return the part ``h`` of a state laid out otherwise, as recorded: a copy."""
        layout, shape = laid
        held = self.callable.get_storage(h.name).numpy()[: int(np.prod(shape))]
        whole = np.empty_like(held)
        whole[layout.arrangement(shape)] = held
        start = h.ref().start // bfp.itemsize(h.dtype)
        return whole[start : start + h.elements].reshape(h.shape)

    def returned(
        self, run: FullELFRun | PerStepSlot | None = None
    ) -> dict[str, np.ndarray]:
        """Return a copy of each output the last call returned, by name, from ``run``'s own buffers where it holds them."""
        call = self.callable
        out = {}
        for h in self.recording.returned:
            if run is None:
                buf = call.get_buffer(h.ref())
            elif isinstance(run, FullELFRun):
                assert isinstance(call, FullELFCallable), "a run is a full ELF's"
                buf = call.get_buffer(h.ref(), run)
            else:
                assert isinstance(
                    call, PerStepCallable
                ), "a slot is an xclbin per step's"
                buf = call.get_buffer(h.ref(), run)
            out[h.name] = np.array(buf.numpy()[: int(np.prod(h.shape))]).reshape(
                h.shape
            )
        return out

    def start(self, run: FullELFRun, /, *tensors, **values) -> None:
        """Start a call of this full ELF on ``run`` without waiting for it.

        Raises:
            ValueError: A host step runs between its commands.
        """
        if self.recording.host:
            raise ValueError(
                f"{self.recording.name}: a host step runs between its commands; "
                f"call it, which waits on each"
            )
        self._stage(tensors, values, run)
        call = self.callable
        assert isinstance(call, FullELFCallable), "a run is a full ELF's"
        call.start(run, idle=self.plan.idle(self.recording.steps, values))

    def stage(self, slot: PerStepSlot, /, *tensors, **values) -> None:
        """Write a call of this xclbin per step into ``slot``, to run with others in flight (``PerStepCallable.run_in_flight``).

        Its buffers, and the dispatches the call leaves without work
        (``Plan.idle``), which the slot does not start.

        Raises:
            ValueError: A host step runs between its dispatches.
        """
        if self.recording.host:
            raise ValueError(
                f"{self.recording.name}: a host step runs between its dispatches; "
                f"call it, which waits on each"
            )
        self._stage(tensors, values, slot)
        call = self.callable
        assert isinstance(call, PerStepCallable), "a slot is an xclbin per step's"
        slot.idle = self.plan.idle(self.recording.steps, values, call.starts)

    def emit_to(self, target: CompiledGraph) -> None:
        """Program this version's Emit to start a call of ``target``."""
        if self.emit is None:
            raise ValueError(f"{self.recording.name}: this version has no Emit step")
        if target.recording.addresses:
            tables = sorted(
                {buffer for buffer, _, _ in target.recording.addresses.values()}
            )
            raise ValueError(
                f"{target.recording.name}: an Emit cannot start it: its gather by ids "
                f"the device made reads the address of {tables}, which the host "
                f"writes each call and no carried value holds"
            )
        program = compose(
            self.emit, self.recording.carry, target.words, target.parameters
        )
        self.write(self.emit.program, program)

    def _stage(
        self, tensors, values, run: FullELFRun | PerStepSlot | None = None
    ) -> None:
        if len(tensors) != len(self.recording.inputs):
            raise TypeError(
                f"{self.recording.name} takes {len(self.recording.inputs)} input(s), "
                f"got {len(tensors)}"
            )
        reads = self.recording.reads
        _check_values(
            self.recording.name, reads, {n: x for n, x in values.items() if n in reads}
        )
        unknown = set(values) - {v.name for v in self.recording.values}
        if unknown:
            raise TypeError(
                f"{self.recording.name}: per-call values {sorted(unknown)} unknown"
            )
        self.recording.check_limits(values)
        for handle, tensor in zip(self.recording.inputs, tensors):
            if tuple(tensor.shape) != handle.shape:
                raise ValueError(
                    f"{self.recording.name}: input {handle.name} was compiled for "
                    f"{handle.shape}, got {tuple(tensor.shape)}; a new shape is a "
                    f"new compile"
                )
            if not np.can_cast(tensor.dtype, handle.dtype, "same_kind"):
                dtype = np.dtype(handle.dtype)
                module = dtype.type.__module__.replace("numpy", "np")
                raise TypeError(
                    f"{self.recording.name}: input {handle.name} is {dtype}, got "
                    f"{tensor.dtype}; pass {handle.name}.astype({module}.{dtype})"
                )
        self.upload()
        for handle, tensor in zip(self.recording.inputs, tensors):
            held = self.recording.encoders.get(handle.name)
            if held is not None:
                tensor = np.concatenate(
                    [e(tensor, self._address(e.buffer), values) for e in held]
                )
            self._copy_in(handle.name, tensor, run=run)
        self._write_values(values, run)

    def _address(self, name: str) -> int:
        """Return the device address of buffer ``name``.

        Put until the arena holding it grows (a new view).
        """
        view = self.callable.get_storage(name)
        if name not in self._addressed or self._addressed[name][0] is not view:
            storage = view.storage
            root = storage.binding_handle(0, storage.nbytes)
            assert root is not None, "a device buffer"
            self._addressed[name] = (view, root.address() + view.storage_offset)
        return self._addressed[name][1]

    def _next_values(self, values: Mapping[str, int]) -> Carry:
        nxt: dict[str, int] = {}
        planes = None if self.emit is None else self.read(self.emit.carry)
        for name, expression in self.recording.carry.items():
            if isinstance(expression, Affine):
                nxt[name] = expression.evaluate(values)
            elif planes is not None:
                # Computed into the carry's second plane (see .carried).
                assert self.emit is not None
                nxt[name] = int(planes[1, self.emit.carried.index(name)])
            else:
                buf = self.callable.get_buffer(expression.ref())
                nxt[name] = int(buf.numpy().reshape(-1)[0])
        return Carry(**nxt)

    def _write_values(
        self, values, run: FullELFRun | PerStepSlot | None = None
    ) -> None:
        if self.emit is not None:
            n = len(self.emit.carried)
            head = self._storage(self.emit.carry).numpy_view()
            head[:n] = [values[name] for name in self.emit.carried]
        if not self.words:
            return
        values = dict(values)
        for name, (buffer, address_words, word) in self.recording.addresses.items():
            values[name] = address_words(self._address(buffer))[word]
        words = {w.symbol: np.dtype(w.dtype).type(w(values)) for w in self.words}
        (self.callable if run is None else run).write_values(words)


def _check_values(name: str, declared, values: Mapping[str, Any]) -> None:
    missing, unknown = set(declared) - set(values), set(values) - set(declared)
    if missing or unknown:
        raise TypeError(
            f"{name}: per-call values {sorted(missing)} missing"
            + (f"; {sorted(unknown)} unknown" if unknown else "")
        )


def _rename(handle: Handle, name: str) -> None:
    """Make an intermediate, and every view of its buffer, a graph output named ``name``."""
    handle.buffer.name, handle.buffer.role = name, "output"


def _results(outputs: list, carry: Carry | None):
    items = list(outputs) + ([] if carry is None else [carry])
    if not items:
        return None
    return items[0] if len(items) == 1 else tuple(items)


@dataclasses.dataclass(frozen=True)
class Linear:
    """A word as one graph value times a ratio plus an offset, rounded up."""

    value: str
    ratio: Fraction
    offset: Fraction
    dtype: str  # the word's, by name: two dtypes of one number are two words


@dataclasses.dataclass(frozen=True)
class Word:
    """A scratchpad word a call writes.

    Words with one ``linear`` form, or one clamped ``form``, share a word.
    """

    symbol: str
    dtype: Any
    compute: Callable[[Mapping[str, int]], Any]
    linear: Linear | None
    form: Affine | None = None

    def __call__(self, values: Mapping[str, int]) -> Any:
        return self.compute(values)


def _derived_form(op, name: str, counts: Mapping[str, Affine]) -> Affine | None:
    """Return the Emit form of ``op``'s derived value ``name``.

    ``None`` where no form expresses it.
    """
    try:
        got = op.derived_at(name, **counts)
    except TypeError:
        return None
    if isinstance(got, Affine):
        return got
    if isinstance(got, (int, np.integer)) and counts:  # the same every call
        return Affine(next(iter(counts.values())).value, 0, int(got))
    return None


def _words(
    recording: Recording, *, share: bool = False, extents: bool = True
) -> tuple[list[Word], dict[str, str]]:
    """Return the scratchpad words a call writes, and with ``share`` the symbols sharing one.

    A full ELF has 32 words for its whole image.
    """
    words: list[Word] = []
    for b in recording.bindings:
        if not extents and b.member.bounds is not None:
            continue
        e = b.expression
        linear = None
        if e.linear:
            linear = Linear(
                e.value.name,
                Fraction(e.scale),
                Fraction(e.bias),
                np.dtype(b.member.dtype).name,
            )
        words.append(
            Word(b.symbol, e.scalar_type, lambda v, e=e: e.evaluate(v), linear, e)
        )
    seen: set[int] = set()
    derived: set[str] = set()
    for b in recording.bindings:
        if id(b.op) in seen or b.member.bounds is None:
            continue
        seen.add(id(b.op))
        op = b.op.resolved()
        counts = {
            e.member.name: e.expression
            for e in recording.bindings
            if e.op is b.op and e.member.bounds is not None
        }

        def at(v, counts=counts):
            return {name: count.evaluate(v) for name, count in counts.items()}

        for name in sorted(op._per_call_derived() - op.bound_values.keys()):
            word = op.value(name)
            symbol = word.symbol
            if symbol in derived:
                continue  # another instance of the design, bound alike
            derived.add(symbol)
            linear = None
            if isinstance(word, ExtentWord):
                count = counts.get(word.extent)
                if count is not None and count.linear:
                    divisor = word.divisor(op)
                    linear = Linear(
                        count.value.name,
                        Fraction(count.scale, divisor),
                        Fraction(count.bias, divisor),
                        np.dtype(word.dtype).name,
                    )
            words.append(
                Word(
                    symbol,
                    word.dtype,
                    lambda v, op=op, name=name, at=at: op.derived_at(name, **at(v)),
                    linear,
                    _derived_form(op, name, counts),
                )
            )

    shared = _shared(words) if share else {}
    out: list[Word] = []
    written: set[str] = set()
    for w in words:
        symbol = shared.get(w.symbol, w.symbol)
        if symbol not in written:
            written.add(symbol)
            out.append(dataclasses.replace(w, symbol=symbol))
    return out, shared


def _step_words(recording: Recording) -> list[frozenset[str]]:
    """Return the scratchpad words each step's design reads on a full ELF.

    Grouped by the symbol each shares.
    """
    shared = _words(recording, share=True)[1]
    return [
        frozenset(
            shared.get(v.symbol, v.symbol)
            for v in step.op.resolved().values
            if v.per_call and not v.dispatch
        )
        for step in recording.steps
    ]


def _shared(words: list[Word]) -> dict[str, str]:
    """Group the symbol each word shares with the words of its one form.

    A ``Linear``, or the name of a clamped or wrapped expression or of a
    floor scaled past one.
    """
    shared: dict[str, str] = {}
    forms: dict[str, set[Linear | str | None]] = {}
    for w in words:
        found, e = w.linear, w.form
        if (
            found is None
            and e is not None
            and (e.clamped or e.mod is not None or e.mul not in (1, -1))
        ):
            # None of these has a Linear form; its name spells it whole.
            found = f"{e.name}_{np.dtype(w.dtype).name}"
        elif found is None and e is not None and e.mul in (1, -1):
            # ((s v + b) >> k) * m + a as a Linear, which rounds up: a
            # floor is the ceiling of (s v + b - 2^k + 1) / 2^k, and
            # -floor(x) is ceil(-x).
            d = 1 << e.down
            bias = e.bias * e.mul - (d - 1 if e.mul == 1 else 0)
            found = Linear(
                e.value.name,
                Fraction(e.scale * e.mul, d),
                Fraction(bias, d) + e.add,
                np.dtype(w.dtype).name,
            )
        forms.setdefault(w.symbol, set()).add(found)
    groups: dict[Linear | str, list[str]] = {}
    for symbol, found in forms.items():
        form = next(iter(found))
        if len(found) == 1 and form is not None:
            groups.setdefault(form, []).append(symbol)

    def spell(r: Fraction) -> str:
        # An identifier's: m for minus, d for over.
        den = f"d{r.denominator}" if r.denominator > 1 else ""
        return f"{'m' if r < 0 else ''}{abs(r.numerator)}{den}"

    for form, symbols in groups.items():
        if len(symbols) < 2:
            continue
        if isinstance(form, str):
            shared.update(dict.fromkeys(symbols, f"graph_{form}"))
        else:
            name = f"graph_{form.value}_x{spell(form.ratio)}"
            if form.offset:
                name += f"{'p' if form.offset > 0 else 'm'}{spell(abs(form.offset))}"
            shared.update(dict.fromkeys(symbols, f"{name}_{form.dtype}"))
    return shared
