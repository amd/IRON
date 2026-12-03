# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Profiles: tunable values for operator shapes, applied as an operator is made.

A call's own value wins, then the profile's, then ``Operator.resolve``. An
entry matches what a call constructs with, so a dimension that defaults from
another (MHA's ``seq_len``) is keyed by the one given (``seq_pad``).
"""

from __future__ import annotations

import dataclasses
import json
import types
import typing
from dataclasses import MISSING
from enum import Enum
from pathlib import Path
from types import FunctionType
from typing import (
    TYPE_CHECKING,
    Any,
    Iterator,
    Literal,
    Mapping,
    Sequence,
    TypeVar,
    get_args,
    get_origin,
    get_type_hints,
)

import numpy as np
from aie.helpers.taplib import TensorAccessPattern

from .composition import (
    Binding,
    Entry,
    Member,
    Schedule,
    Scope,
    StateLayout,
    Substitution,
    Variants,
    Version,
)
from .operator import coding_tunables

if TYPE_CHECKING:
    from ..graph.record import Recording
    from .operator import Operator

_Op = TypeVar("_Op", bound="Operator")


def _normalized(value: Any) -> Any:
    """Return ``value`` with each list (JSON's rendering of a tuple) turned recursively into a tuple.

    A dim or a tunable loaded from a file must still match the same value a live
    operator holds.
    """
    if isinstance(value, (list, tuple)):
        return tuple(_normalized(v) for v in value)
    return value


def _load_versions(versions: list | None) -> list[Version] | None:
    """Return ``versions`` turned from JSON's list form into the live ``Version`` tuples a ``Scope`` takes, None kept as is.

    A version is a dict key, so it must come back exact.
    """
    if versions is None:
        return None
    return [
        tuple((n, tuple(shape), dtype) for n, (shape, dtype) in v.items())
        for v in versions
    ]


def _dump_versions(versions: frozenset[Version] | None) -> dict[str, Any]:
    """Return ``{"versions": [...]}`` for ``versions``, JSON-safe; empty where ``versions`` is None so a caller can splat it in unconditionally."""
    if versions is None:
        return {}
    return {
        "versions": [
            {n: [list(shape), dtype] for n, shape, dtype in v} for v in sorted(versions)
        ]
    }


def _with_enum_fields(cls: type, fields: dict[str, Any]) -> dict[str, Any]:
    """Return ``fields`` with each Enum-domain value turned from JSON's string into its member."""
    for key, param in cls.declaration.params.items():
        domain = param.domain
        if key in fields and isinstance(domain, type) and issubclass(domain, Enum):
            fields[key] = domain(fields[key])
    return fields


_COMPOSITION_KEYS = (
    "compositions",
    "schedules",
    "variants",
    "bindings",
    "state_layouts",
    "substitutions",
)


def _composition_to_json(value: Any, hint: Any, names: Mapping[type, str]) -> Any:
    """Return ``value``, of type ``hint``, in JSON's form.

    A dataclass is an object of its fields that differ from their defaults; an
    operator class its catalog name; an enum its value; a tuple or frozenset a
    list; one of several dataclasses an object naming its ``kind``.

    Raises:
        ValueError: A member's operator is not in the catalog.
    """
    origin, args = get_origin(hint), get_args(hint)
    if value is None:
        return None
    if hint is type:
        if value not in names:
            raise ValueError(f"{value.__qualname__} is not in iron.operators.CATALOG")
        return names[value]
    if origin in (typing.Union, types.UnionType):
        options = [a for a in args if a is not type(None)]
        if len(options) == 1:
            return _composition_to_json(value, options[0], names)
        return {
            "kind": type(value).__name__,
            **_composition_to_json(value, type(value), names),
        }
    if origin is tuple:
        each = args[:-1] * len(value) if args[-1:] == (...,) else args
        return [_composition_to_json(v, h, names) for v, h in zip(value, each)]
    if origin is frozenset:
        return sorted(_composition_to_json(v, args[0], names) for v in value)
    if origin is dict:
        return {k: _plain(v, names) for k, v in value.items()}
    if isinstance(value, Enum):
        return value.value
    if dataclasses.is_dataclass(value):
        hints = get_type_hints(type(value))
        out = {}
        for f in dataclasses.fields(value):
            held = vars(value)[f.name]
            default = (
                f.default_factory() if f.default_factory is not MISSING else f.default
            )
            if held != default:
                out[f.name] = _composition_to_json(held, hints[f.name], names)
        return out
    return value


def _plain(value: Any, names: Mapping[type, str]) -> Any:
    """Return a dim's or a tunable's ``value`` JSON-safe: an enum its value, a tuple a list, a numpy type, access pattern or finish step an object naming it.

    Raises:
        ValueError: An access pattern whose sizes are symbolic, or a finish
            step whose consumer is not in the catalog (``names``).
    """
    from ..elementwise import FinishStep  # elementwise imports this package

    if isinstance(value, Enum):
        return value.value
    if isinstance(value, tuple):
        return [_plain(v, names) for v in value]
    if isinstance(value, FinishStep):
        if value.consumer not in names:
            raise ValueError(
                f"{value.consumer.__qualname__} is not in iron.operators.CATALOG"
            )
        return {
            "FinishStep": {
                "consumer": names[value.consumer],
                "dims": [[n, _plain(v, names)] for n, v in value.dims],
                "at": value.at,
                "binary": value.binary,
            }
        }
    if isinstance(value, type) and issubclass(value, np.generic):
        return {"dtype": np.dtype(value).name}
    if isinstance(value, TensorAccessPattern):
        if value.is_symbolic:
            raise ValueError(f"{value} is symbolic: a profile names concrete shapes")
        return {
            "TensorAccessPattern": [
                list(value.tensor_dims),
                value.offset,
                list(value.sizes),
                list(value.strides),
            ]
        }
    return value


def _live(value: Any, catalog: Mapping[str, type]) -> Any:
    """Return a dim or a tunable as ``_plain`` wrote it, live: a list a tuple, and a dtype's, access pattern's or finish step's object the thing it names.

    Raises:
        ValueError: A finish step's consumer not in ``catalog``.
    """
    from ..elementwise import FinishStep  # elementwise imports this package

    if isinstance(value, list):
        return tuple(_live(v, catalog) for v in value)
    if isinstance(value, dict) and set(value) == {"FinishStep"}:
        step = value["FinishStep"]
        if step["consumer"] not in catalog:
            raise ValueError(f"no operator {step['consumer']!r} in iron.operators")
        return FinishStep(
            catalog[step["consumer"]],
            tuple((n, _live(v, catalog)) for n, v in step["dims"]),
            step["at"],
            step["binary"],
        )
    if isinstance(value, dict) and set(value) == {"dtype"}:
        return np.dtype(value["dtype"]).type
    if isinstance(value, dict) and set(value) == {"TensorAccessPattern"}:
        return TensorAccessPattern(*value["TensorAccessPattern"])
    return value


def _composition_from_json(data: Any, hint: Any, catalog: Mapping[str, type]) -> Any:
    """Return ``data``, JSON's form of a ``hint``, as the live value ``_composition_to_json`` took.

    Raises:
        ValueError: An operator not in the catalog, a ``kind`` not among
            the field's types, or a field the type does not have.
    """
    origin, args = get_origin(hint), get_args(hint)
    if data is None:
        return None
    if hint is type:
        if data not in catalog:
            raise ValueError(f"no operator {data!r} in iron.operators")
        return catalog[data]
    if origin in (typing.Union, types.UnionType):
        options = [a for a in args if a is not type(None)]
        if len(options) == 1:
            return _composition_from_json(data, options[0], catalog)
        fields = dict(data)
        kind = fields.pop("kind", None)
        chosen = [a for a in options if a.__name__ == kind]
        if not chosen:
            raise ValueError(
                f"a {kind!r} is none of {', '.join(a.__name__ for a in options)}"
            )
        return _composition_from_json(fields, chosen[0], catalog)
    if origin is tuple:
        each = args[:-1] * len(data) if args[-1:] == (...,) else args
        return tuple(_composition_from_json(d, h, catalog) for d, h in zip(data, each))
    if origin is frozenset:
        return frozenset(_composition_from_json(d, args[0], catalog) for d in data)
    if origin is dict:
        return {k: _live(v, catalog) for k, v in data.items()}
    if origin is Literal:
        return data
    if isinstance(hint, type) and issubclass(hint, Enum):
        return hint(data)
    if isinstance(hint, type) and dataclasses.is_dataclass(hint):
        hints = get_type_hints(hint)
        unknown = set(data) - set(hints)
        if unknown:
            raise ValueError(f"a {hint.__name__} has no {', '.join(sorted(unknown))}")
        fields = {
            name: _composition_from_json(value, hints[name], catalog)
            for name, value in data.items()
        }
        if hint is Member:
            fields["dims"] = _with_enum_fields(fields["cls"], fields["dims"])
            if fields.get("tunables") is not None:
                fields["tunables"] = _with_enum_fields(
                    fields["cls"], fields["tunables"]
                )
        return hint(**fields)
    return data


def _one_layout_a_buffer(layouts: Sequence[StateLayout]) -> None:
    """Refuse two layouts naming one persistent buffer in one version.

    One scoped to some versions takes them from one scoped to none
    (``Profile.for_version``).

    Raises:
        ValueError: Two layouts name one buffer, both scoped to no versions
            or both to a version in common.
    """
    for k, layout in enumerate(layouts):
        for other in layouts[:k]:
            if other.buffer != layout.buffer or (layout.versions is None) != (
                other.versions is None
            ):
                continue
            if layout.versions is None or layout.versions & (other.versions or ()):
                raise ValueError(
                    f"two layouts name the persistent buffer {layout.buffer!r}: "
                    f"every version that touches it shares one"
                )


class Profile:
    """Tunable values by operator shape, as ``(cls, dims, tunables, scope)`` entries.

    An open tunable comes from the most specific match (a dimension left out matches
    any, a subclass its base's), an entry scoped to graph versions over one that is
    not at equal dims; equally specific ones that disagree raise.
    """

    def __init__(self) -> None:
        self._entries: list[tuple[type, dict[str, Any], dict[str, Any], Scope]] = []
        self._compositions: list[Entry] = []
        self._schedules: list[Schedule] = []
        self._variants: list[Variants] = []
        self._bindings: list[Binding] = []
        self._state_layouts: list[StateLayout] = []
        self._substitutions: list[Substitution] = []

    def copy(self) -> Profile:
        """Return a profile holding the same entries, which adding to leaves this one as it is."""
        new = Profile()
        for name, held in vars(self).items():
            vars(new)[name] = list(held)
        return new

    def add_entry(self, entry: Entry) -> None:
        """Add a composition entry."""
        self._compositions.append(entry)

    def entries(self) -> list[Entry]:
        """Return the composition entries, in the order they were added."""
        return list(self._compositions)

    def for_version(self, version: Version) -> Profile:
        """Return a copy holding only the substitutions, variants, bindings and state layouts that apply in graph version ``version``.

        Those scoped to no versions or to it; one scoped to it in place of
        those scoped to none for the same shape, values, value or buffer.
        """
        kept = self.copy()
        for name, key in (
            ("_substitutions", "member"),
            ("_variants", "values"),
            ("_bindings", "value"),
            ("_state_layouts", "buffer"),
        ):
            held = [
                c
                for c in vars(self)[name]
                if c.versions is None or version in c.versions
            ]
            scoped = {repr(vars(c)[key]) for c in held if c.versions is not None}
            vars(kept)[name] = [
                c
                for c in held
                if c.versions is not None or repr(vars(c)[key]) not in scoped
            ]
        return kept

    def for_part(self, part: str | None, *, unscoped: bool = False) -> Profile:
        """Return a copy holding only the composition entries that apply on device part ``part``.

        An entry scoped to another part is left out; ``part`` None (no
        runtime reads one) leaves out every entry scoped to a part.

        Args:
            part: The device part.
            unscoped: Clear the part of each entry kept, so the copy builds
                on any host as ``part`` builds it.
        """
        kept = self.copy()
        kept._compositions = [
            (
                dataclasses.replace(
                    e, scope=dataclasses.replace(e.scope, device_part=None)
                )
                if unscoped
                else e
            )
            for e in self._compositions
            if e.scope.device_part in (None, part)
        ]
        return kept

    def replace_entry(self, old: Entry, new: Entry) -> None:
        """Replace the composition entry ``old`` with ``new``, in its place.

        Raises:
            ValueError: ``old`` is not one of its entries.
        """
        self._compositions[self._compositions.index(old)] = new

    def remove_entry(self, entry: Entry) -> None:
        """Remove the composition entry ``entry``.

        Raises:
            ValueError: ``entry`` is not one of its entries.
        """
        self._compositions.remove(entry)

    def add_schedule(self, schedule: Schedule) -> None:
        """Add a version's schedule."""
        self._schedules.append(schedule)

    def schedules(self) -> list[Schedule]:
        """Return the versions' schedules."""
        return list(self._schedules)

    def replace_schedule(self, old: Schedule, new: Schedule) -> None:
        """Replace the schedule ``old`` with ``new``, in its place.

        Raises:
            ValueError: ``old`` is not one of its schedules.
        """
        self._schedules[self._schedules.index(old)] = new

    def remove_schedule(self, schedule: Schedule) -> None:
        """Remove the schedule ``schedule``.

        Raises:
            ValueError: ``schedule`` is not one of its schedules.
        """
        self._schedules.remove(schedule)

    def add_variants(self, variants: Variants) -> None:
        """Add a design per range of per-call values."""
        self._variants.append(variants)

    def variants(self) -> list[Variants]:
        """Return the per-call variants."""
        return list(self._variants)

    def remove_variants(self, variants: Variants) -> None:
        """Remove the set of variants ``variants``.

        Raises:
            ValueError: ``variants`` is not one of its sets.
        """
        self._variants.remove(variants)

    def add_binding(self, binding: Binding) -> None:
        """Add how a per-call value reaches a design."""
        self._bindings.append(binding)

    def bindings(self) -> list[Binding]:
        """Return the per-call value bindings."""
        return list(self._bindings)

    def remove_binding(self, binding: Binding) -> None:
        """Remove the binding ``binding``.

        Raises:
            ValueError: ``binding`` is not one of its bindings.
        """
        self._bindings.remove(binding)

    def add_state_layout(self, layout: StateLayout) -> None:
        """Add the one layout a persistent buffer has in every version."""
        self._state_layouts.append(layout)

    def state_layouts(self) -> list[StateLayout]:
        """Return the persistent buffers' layouts."""
        return list(self._state_layouts)

    def add_substitution(self, substitution: Substitution) -> None:
        """Add steps of one shape run as an equivalent graph.

        Raises:
            ValueError: Its member names tunables (a substitution is by shape
                alone), or the profile already runs that shape as a graph.
        """
        if substitution.member.tunables:
            raise ValueError(
                f"{substitution} names tunables; a substitution replaces steps "
                f"by shape alone"
            )
        held = [s for s in self._substitutions if s.member == substitution.member]
        if held:
            raise ValueError(
                f"{substitution.member.cls.__name__} {substitution.member.dims} "
                f"already runs as {held[0].by!r}; a shape runs as one graph"
            )
        self._substitutions.append(substitution)

    def substitutions(self) -> list[Substitution]:
        """Return the steps run as equivalent graphs."""
        return list(self._substitutions)

    def remove_substitution(self, substitution: Substitution) -> None:
        """Remove the substitution ``substitution``.

        Raises:
            ValueError: ``substitution`` is not one of its substitutions.
        """
        self._substitutions.remove(substitution)

    def remove_state_layout(self, layout: StateLayout) -> None:
        """Remove the state layout ``layout``.

        Raises:
            ValueError: ``layout`` is not one of its state layouts.
        """
        self._state_layouts.remove(layout)

    def make(
        self, cls: type[_Op], *, version: Version | None = None, **kwargs: Any
    ) -> _Op:
        """Build ``cls(**kwargs)`` with its open tunables filled from this profile.

        Standalone use of what a graph's recorder applies implicitly to every
        step it constructs.

        Args:
            cls: The operator class.
            version: The graph version (``Recording.version``) it is made in;
                None outside one, where only entries scoped to none apply.
            **kwargs: Its fields.
        """
        given = {name: value for name, value in kwargs.items() if value is not None}
        pinned = frozenset(given.keys() & set(cls.declaration.tunables))
        return cls(**{**self.tunables_for(cls, given, version), **given}, pinned=pinned)

    def add(self, cls: type, scope: Scope = Scope(), **fields: Any) -> None:
        """Add an entry for ``cls``.

        Args:
            cls: The operator class.
            scope: The graph versions it applies in, every one by default.
            **fields: ``param()`` values to match (one left out matches any
                value) and ``tunable()`` values to give.

        Raises:
            TypeError: A field is none of ``cls``'s, one is derived or fixed
                by the class, or none is a tunable.
            ValueError: ``scope`` limits it to occurrences or a device part.
        """
        self._entries.append((cls, *self._fields(cls, fields), self._scoped(scope)))

    def put(self, cls: type, scope: Scope = Scope(), **fields: Any) -> None:
        """Add an entry for ``cls`` as ``add`` does, in place of the one naming exactly its dimensions in ``scope``, whose tunables it does not give that one keeps.

        Raises:
            TypeError: As ``add``.
            ValueError: As ``add``.
        """
        dims, tunables = self._fields(cls, fields)
        scope = self._scoped(scope)
        for k, (held, matched, given, at) in enumerate(self._entries):
            if (
                held is cls
                and at == scope
                and matched.keys() == dims.keys()
                and self.matches(matched, dims)
            ):
                self._entries[k] = (held, matched, {**given, **tunables}, at)
                return
        self._entries.append((cls, dims, tunables, scope))

    def remove(
        self, cls: type, dims: Mapping[str, Any], scope: Scope = Scope()
    ) -> None:
        """Remove the entry for ``cls`` naming exactly ``dims`` in ``scope``.

        Raises:
            ValueError: It holds no such entry.
        """
        for k, (held, matched, _, at) in enumerate(self._entries):
            if (
                held is cls
                and at == scope
                and matched.keys() == dims.keys()
                and self.matches(matched, dims)
            ):
                del self._entries[k]
                return
        raise ValueError(
            f"no entry for {cls.__name__} names exactly {dict(dims)} in {scope}"
        )

    def join(self, other: Profile) -> Profile:
        """Return a copy holding this profile's choices, then ``other``'s, each kind after its own."""
        joined = self.copy()
        for name, held in vars(other).items():
            vars(joined)[name] = vars(joined)[name] + list(held)
        return joined

    @staticmethod
    def _fields(
        cls: type, fields: Mapping[str, Any]
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Return ``fields`` as an entry for ``cls`` takes them: the dimensions it matches and the tunables it gives.

        Raises:
            TypeError: As ``add``.
        """
        dims, tunables, unknown, fixed = {}, {}, [], []
        for name, value in fields.items():
            param = cls.declaration.params.get(name)
            if name in cls.declaration.tunables:
                tunables[name] = value
            elif param is not None and param.tunable:
                fixed.append(name)
            elif param is not None:
                dims[name] = value
            else:
                unknown.append(name)
        if unknown:
            raise TypeError(f"{cls.__name__} declares no field {unknown}")
        if fixed:
            raise TypeError(
                f"{cls.__name__}.{fixed} are derived or fixed by the class, not "
                f"tunables a profile gives"
            )
        if not tunables:
            raise TypeError(f"an entry for {cls.__name__} must give a tunable")
        return dims, tunables

    @staticmethod
    def _scoped(scope: Scope) -> Scope:
        """Return ``scope`` as a shape entry holds it, its versions a frozenset.

        Raises:
            ValueError: It limits the entry to occurrences or a device part: a
                step takes its shape's entries as it is made, before either
                is known.
        """
        if scope.occurrences is not None or scope.device_part is not None:
            raise ValueError(
                f"a shape entry scopes to graph versions alone, not {scope}"
            )
        return Scope(versions=scope.versions, except_versions=scope.except_versions)

    def tunables_for(
        self, cls: type, given: Mapping[str, Any], version: Version | None = None
    ) -> dict[str, Any]:
        """Resolve the tunables for the ``cls`` a call with ``given`` keywords makes in graph version ``version``.

        Each comes from the most specific entry naming it that applies in
        ``version``; None is outside any, where only entries scoped to none
        apply.
        """
        dims = self.dims(cls, given)
        chosen: dict[str, tuple[tuple[int, bool], Any]] = {}
        for base, matched, tunables, scope in self._entries:
            if not issubclass(cls, base) or not self.matches(matched, dims):
                continue
            if not scope.applies(version):
                continue
            rank = (len(matched), scope.versions is not None)
            for name, value in tunables.items():
                if name not in chosen or rank > chosen[name][0]:
                    chosen[name] = (rank, value)
                elif rank == chosen[name][0] and chosen[name][1] != value:
                    raise ValueError(
                        f"profile is ambiguous for {cls.__name__} {dims}: "
                        f"{name}={chosen[name][1]} and {name}={value} from "
                        f"entries of equal specificity"
                    )
        return {name: value for name, (_, value) in chosen.items()}

    def moved(self, op: Operator, version: Version) -> dict[str, Any]:
        """Return the tunables this profile's entries move ``op``, a step of graph version ``version``, to: those its shape takes there (``tunables_for``) that it neither pins nor already holds.

        A coding tunable (``In(coded=)``) is left at its recorded value
        everywhere, as a build does (``fusion_tunables.rebuild``): coding is
        decided per array before the search, through
        ``Recording.code_weights``, not by a shape entry.
        """
        given = {n: vars(op)[n] for n in op.given}
        coding = coding_tunables(type(op))
        return {
            n: v
            for n, v in self.tunables_for(type(op), given, version).items()
            if n not in op.pinned and n not in coding and vars(op)[n] != v
        }

    def as_built(
        self, op: Operator, given: Mapping[str, Any], version: Version
    ) -> dict[str, Any]:
        """Return the tunables a build gives ``op``, a step of graph version ``version`` as recorded: its shape's entries' there (``moved``), then ``given`` over them.

        ``given`` is a region's for it. Taken on the recorded operator,
        unresolved, so a tunable resolved at the entries' widths resolves
        again at the region's.
        """
        return {**self.moved(op, version), **given}

    def tuned(self, recording: Recording) -> Recording:
        """Return ``recording`` with each step at its shape's entries' tunables in its version (``moved``), unresolved, as a build takes it before a region's own."""
        steps = list(recording.steps)
        replaced: dict[int, list[Operator]] = {}
        version = recording.version
        for i, step in enumerate(steps):
            moved = self.moved(step.op, version)
            if moved:
                op = step.op._with_tunables(**moved)
                replaced.setdefault(id(step.op), []).append(op)
                steps[i] = dataclasses.replace(step, op=op)
        if not replaced:
            return recording
        tuned = dataclasses.replace(recording, steps=steps)
        tuned.rebind(replaced)
        return tuned

    @staticmethod
    def dims(kind: type, given: Mapping[str, Any]) -> dict[str, Any]:
        """Collect every dimension (``param()``) a ``kind`` call with ``given`` makes.

        This is what an entry is matched against: one it leaves out is its
        default, ``None`` where a function computes it.
        """
        dims = {}
        for name, p in kind.declaration.params.items():
            if p.tunable:
                continue
            if name in given:
                dims[name] = given[name]
            elif p.derive is not None or isinstance(p.default, FunctionType):
                # Unknown until made, so an entry naming it matches only a call
                # giving it: entries key on what a call constructs with.
                dims[name] = None
            elif p.default is not MISSING:
                dims[name] = p.default
        return dims

    @staticmethod
    def matches(matched: Mapping[str, Any], dims: Mapping[str, Any]) -> bool:
        """Whether an entry's ``matched`` dimensions cover ``dims``, normalizing a JSON round-tripped list to compare equal to a live tuple."""
        return all(
            name in dims and _normalized(dims[name]) == _normalized(v)
            for name, v in matched.items()
        )

    @classmethod
    def load(cls, path: str | Path) -> Profile:
        """Load the profile ``save`` wrote to ``path``."""
        from ...operators import CATALOG  # the operators import this module

        with open(path) as f:
            data = json.load(f)
        if not isinstance(data, dict) or not {"entries"} <= set(data) <= {
            "entries",
            *_COMPOSITION_KEYS,
        }:
            raise ValueError(f"{path}: a profile is {{'entries': [...]}}")
        profile = cls()
        for entry in data["entries"]:
            fields = dict(entry)
            name = fields.pop("operator")
            versions = _load_versions(fields.pop("versions", None))
            excepted = _load_versions(fields.pop("except_versions", None))
            if name not in CATALOG:
                raise ValueError(f"{path}: no operator {name!r} in iron.operators")
            op_cls = CATALOG[name]
            profile.add(
                op_cls,
                Scope(
                    versions=None if versions is None else frozenset(versions),
                    except_versions=None if excepted is None else frozenset(excepted),
                ),
                **_with_enum_fields(op_cls, fields),
            )
        try:
            for entry in data.get("compositions", ()):
                profile.add_entry(_composition_from_json(entry, Entry, CATALOG))
            for schedule in data.get("schedules", ()):
                profile.add_schedule(
                    _composition_from_json(schedule, Schedule, CATALOG)
                )
            for variants in data.get("variants", ()):
                profile.add_variants(
                    _composition_from_json(variants, Variants, CATALOG)
                )
            for binding in data.get("bindings", ()):
                profile.add_binding(_composition_from_json(binding, Binding, CATALOG))
            for layout in data.get("state_layouts", ()):
                profile.add_state_layout(
                    _composition_from_json(layout, StateLayout, CATALOG)
                )
            for substitution in data.get("substitutions", ()):
                profile.add_substitution(
                    _composition_from_json(substitution, Substitution, CATALOG)
                )
            _one_layout_a_buffer(profile._state_layouts)
        except ValueError as e:
            raise ValueError(f"{path}: {e}") from e
        return profile

    def save(self, path: str | Path) -> None:
        """Write the profile as JSON (``dumps``).

        Raises:
            ValueError: An entry's operator is not in
                ``iron.operators.CATALOG``.
            ValueError: Two state layouts name one buffer.
        """
        with open(path, "w") as f:
            f.write(self.dumps())

    def dumps(self) -> str:
        """Return the profile as JSON, one entry to a line, then its compositions where there are any.

        Raises:
            ValueError: An entry's operator is not in
                ``iron.operators.CATALOG``.
            ValueError: Two state layouts name one buffer.
        """
        from ...operators import CATALOG  # the operators import this module

        _one_layout_a_buffer(self._state_layouts)
        names = {cls: name for name, cls in CATALOG.items()}

        lines = []
        for cls, dims, tunables, scope in self._entries:
            if cls not in names:
                raise ValueError(f"{cls.__qualname__} is not in iron.operators.CATALOG")
            name = names[cls]
            lines.append(
                json.dumps(
                    {
                        "operator": name,
                        **dims,
                        **tunables,
                        **_dump_versions(scope.versions),
                        **{
                            f"except_{k}": v
                            for k, v in _dump_versions(scope.except_versions).items()
                        },
                    }
                )
            )
        body = '{"entries": [' + ",".join(f"\n  {s}" for s in lines) + "\n]"
        held = (
            ("compositions", Entry, self._compositions),
            ("schedules", Schedule, self._schedules),
            ("variants", Variants, self._variants),
            ("bindings", Binding, self._bindings),
            ("state_layouts", StateLayout, self._state_layouts),
            ("substitutions", Substitution, self._substitutions),
        )
        for key, hint, values in held:
            if values:
                rows = [
                    json.dumps(_composition_to_json(v, hint, names)) for v in values
                ]
                body += f',\n"{key}": [' + ",".join(f"\n  {s}" for s in rows)
                body += "\n]"
        return body + "}\n"

    def __iter__(
        self,
    ) -> Iterator[tuple[type, dict[str, Any], dict[str, Any], Scope]]:
        return iter(self._entries)

    def __len__(self) -> int:
        return len(self._entries)

    def __repr__(self) -> str:
        names = dict.fromkeys(cls.__name__ for cls, _, _, _ in self._entries)
        return f"Profile({', '.join(names)})"
