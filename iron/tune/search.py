# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0
"""The tuner as one search over compositions.

Each takes a graph's calls (``Timed``, every version) rather than one
recording. ``candidates`` yields every edit the calls admit, of every kind;
``fit`` refuses an edit
that cannot fit before any build (counts from the target model, then the
dataflow analysis, then the placer); ``check`` holds a built edit to the
untuned build (bit identity, or no input worse against the operators'
references); ``measure`` times a profile against another in pairs;
``search`` starts from the shipped profile, prices each edit in place
against the incumbent, and keeps the set that gains most.
"""

from __future__ import annotations

import contextlib
import dataclasses
import itertools
import json
import logging
import math
import subprocess
import time
from collections import Counter
from collections.abc import Collection, Hashable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum
from fractions import Fraction
from pathlib import Path
from typing import Any, Literal, Protocol

import numpy as np
from aie import ir
from aie.dialects.aie import (
    WireBundle,
    core_turn_savings,
    get_target_model,
    object_fifo_can_take_turns,
)
from aie.helpers.npdtypes import np_ndarray_type_get_dtype, np_ndarray_type_get_shape
from aie.helpers.taplib import Affine
from aie.iron import Buffer, Worker
from aie.iron.dataflow.objectfifo import ObjectFifo, ObjectFifoHandle, ObjectFifoLink
from aie.iron.device import Device
from aie.utils import bfp, set_current_device
from aie.utils.compile.jit.params import OperatorParam

from ..common.declare import Operator, Profile, Rtp, Unresolvable
from ..common.declare.composition import (
    Binding,
    Configuration,
    EdgeWaits,
    Entry,
    Hold,
    Inflow,
    Member,
    Refinement,
    Region,
    RuntimePlan,
    Schedule,
    Scope,
    StateLayout,
    Substitution,
    Switch,
    Unschedulable,
    Variants,
    Version,
    refinement,
    streamed_flags,
)
from ..common.declare.operand import (
    JOIN_PIECES,
    DescriptorRefused,
    PastMemtile,
    Staging,
    Undescribed,
    Unstageable,
    axis_of,
    in_place,
)
from ..common.declare.operator import coding_tunables
from ..common.design import BuiltArray, OperatorDesign
from ..common.graph.carried import CarriedLoop
from ..common.graph.coded import CodedWeight, encode_all
from ..common.graph.compiled import (
    CompiledGraph,
    _words,
    apply_profile,
    image_recording,
    packaged,
)
from ..common.graph.fold import apply_folds, composed_folds, fold_candidates, fold_chains
from ..common.graph.fusion import NoCoreHolds, composed, in_turn, keeps, narrowed
from ..common.graph.record import (
    CALL_SUFFIX,
    RESIDENT_ALIGN,
    Limit,
    NoMemtileHolds,
    NotLegalAtCapacity,
    Recording,
    kept_on_chip,
    pinned,
    rows_apart,
)
from ..common.graph.sdf import (
    BALANCED_POINTS,
    Analysis,
    Derivation,
    Designs,
    PinnedLane,
    Unbounded,
)
from ..common.image.compose import (
    CORE_NEIGHBOURS,
    CORE_PAST,
    DISSOLVED_PER_CALL_ON_XCLBIN,
    PLACERS,
    SHIM_ADDRESS_ALIGNMENT,
    UNREPLENISHED,
    KeptLane,
    call_ends,
    held_calls,
)
from ..common.image.packaging import SCRATCHPAD_WORDS, attached_part
from ..common.image.step import Edge, EdgeKind, Fusion, FusionKind, HandOff
from .autotune import (
    CONFIDENCE,
    Point,
    Shape,
    Timed,
    Trial,
    refusal,
    settings,
    shapes,
    time_shape,
)
from .costmodel import CostModel
from .ddr import Ceiling
from .failures import Kind, Ledger, device_timeout
from .fusions import (
    MEMTILE_PAST,
    Applied,
    Compared,
    NotBitIdentical,
    _bound_points,
    _random_tensor,
    compare_graphs,
    design_cores,
    drawn_inputs,
    group_fit_verdict,
)
from .measure import (
    SPENT,
    WATCHDOG_HEADROOM,
    Cache,
    CheckTooLong,
    CpuWaitRefused,
    NpuLock,
    Spent,
    Timing,
    standard_error,
    switch_cost,
    watchdog_s,
)
from .pace import Pace, Paced
from .survey import step_times


class Edit(Protocol):
    """One candidate change to a profile."""

    @property
    def touches(self) -> frozenset[int]:
        """The steps the edit affects, by index in the recording.

        An edit of a built region's edges or plan names them by place in the
        version its schedule builds (``Recording.places``).
        """
        ...

    @property
    def refinement(self) -> Refinement:
        """How the edited build relates to the untuned build."""
        ...

    def within(self, recording: Recording) -> frozenset[int] | None:
        """Return the steps of ``recording`` the edit can change; None where it can change any."""
        ...

    def apply(self, profile: Profile) -> Profile:
        """Return ``profile`` with the edit made."""
        ...


def _named(entries: Sequence[Entry], recording: Recording) -> frozenset[int]:
    """Return each step of ``recording`` a member of one of ``entries`` names by class and dims, in a version its scope applies in.

    What an entry may change at any match, edges aside: a member split by
    fission names the step it splits, and one naming an operator a fold
    makes names none, its fold's own members naming the steps it folds.
    """
    return frozenset(
        i
        for entry in entries
        if entry.scope.applies(recording.version)
        for m in entry.root.steps()
        for i, step in enumerate(recording.steps)
        if isinstance(step.op, m.cls)
        and Profile.matches(m.dims, Profile.dims(type(step.op), vars(step.op)))
    )


@dataclass(frozen=True)
class AddEntry:
    """An edit adding one composition entry to a profile, in place of those it revises.

    Attributes:
        entry: The entry added.
        touches: The steps it composes, by index in the recording it was
            found in.
        refinement: How the edited build relates to the untuned build.
        replaces: The entries it revises (another scope, another member's
            width, two configurations it merges): it takes the first's
            place and the rest are removed; none adds it after the rest.
    """

    entry: Entry
    touches: frozenset[int]
    refinement: Refinement = Refinement.EXACT
    replaces: tuple[Entry, ...] = ()

    def within(self, recording: Recording) -> frozenset[int] | None:
        """Return each step of ``recording`` a member of ``entry`` names, where it applies (``_named``)."""
        return _named((self.entry,), recording)

    def apply(self, profile: Profile) -> Profile:
        """Return a copy of ``profile`` with ``entry`` added, in the place of the first of ``replaces``, the rest removed.

        Raises:
            ValueError: ``profile`` does not hold one of ``replaces``: an
                earlier edit revised it, so this one gives way.
        """
        edited = profile.copy()
        if not self.replaces:
            edited.add_entry(self.entry)
            return edited
        first, *rest = self.replaces
        edited.replace_entry(first, self.entry)
        for entry in rest:
            edited.remove_entry(entry)
        return edited


@dataclass(frozen=True)
class SetTunables:
    """An edit giving one shape's tunables as a shape entry (``Profile.put``), in place of the entry naming exactly its dims in its scope.

    A build applies a shape's entries before any region's own tunables
    (``Profile.as_built``), which win over them, so a region over its steps
    composes with it whichever is taken first.

    Attributes:
        cls: The operator class.
        dims: The dims the entry names (``autotune.Shape.entry``).
        tunables: The setting it gives.
        touches: The steps of that shape, by index in the recording it was
            found in.
        member: The step as a region names it, at the setting.
        refinement: How the edited build relates to the untuned build.
        scope: The graph versions the entry applies in.
    """

    cls: type
    dims: dict[str, Any]
    tunables: dict[str, Any]
    touches: frozenset[int]
    member: Member
    refinement: Refinement = Refinement.EXACT
    scope: Scope = field(default_factory=Scope)

    def within(self, recording: Recording) -> frozenset[int] | None:
        """Return the steps of ``recording`` of the shape, where ``scope`` applies (``_named``)."""
        return _named((Entry(Member(self.cls, self.dims), self.scope),), recording)

    def apply(self, profile: Profile) -> Profile:
        """Return a copy of ``profile`` giving the shape ``tunables`` in ``scope``."""
        edited = profile.copy()
        edited.put(self.cls, self.scope, **self.dims, **self.tunables)
        return edited


@dataclass(frozen=True)
class Retile(AddEntry):
    """An edit giving a member a kept configuration narrows another setting of its tunables at that width, in the configuration's place (``AddEntry``).

    Attributes:
        member: The member retiled, by its index in the configuration's
            parts.
    """

    member: int = 0


@dataclass(frozen=True)
class Balance(AddEntry):
    """An edit adding a region window balanced (``balanced``), its widths, folds and knees found when the search takes it up (``resolve``), not when ``candidates`` yields it.

    Unresolved, its entry is the window as recorded, which it ranks and
    applies as; the search resolves it before it applies it.

    Attributes:
        match: The window's steps, in recorded order.
        domains: Each member's widths, ascending.
        recorded: Each member's width as recorded.
        pairs: The fold-admitted (producer, consumer) pairs, by member.
        resolved: Its entry is the balanced region.
        recording: The recording its steps are of (not in its repr).
        values: The call's per-call values (not in its repr).
        alone_at: Each member's period alone at each width, shared by a
            call's windows (``balanced``; not in its repr).
    """

    match: tuple[int, ...] = ()
    domains: tuple[tuple[int, ...], ...] = ()
    recorded: tuple[int | None, ...] = ()
    pairs: frozenset[tuple[int, int]] = frozenset()
    resolved: bool = False
    recording: Recording | None = field(default=None, repr=False, compare=False)
    values: Mapping[str, int] | None = field(default=None, repr=False, compare=False)
    alone_at: dict[tuple[str, int], Fraction | None] | None = field(
        default=None, repr=False, compare=False
    )

    def resolve(
        self, device: Device, designed: Designs, mixed: Mapping[int, float] | None
    ) -> Balance | None:
        """Return it with its entry the balanced region (``balanced``), or None where that is no faster than its steps apart and every one-width variant.

        Args:
            device: The device.
            designed: Each member design built alone once.
            mixed: The device's DDR rates (``Ceiling.mixed``), None unmeasured.
        """
        assert self.recording is not None and self.values is not None
        region = self.entry.root
        assert isinstance(region, Region), "a window is a region"
        best = balanced(
            region,
            self.recording,
            self.match,
            self.domains,
            self.recorded,
            self.pairs,
            device.cols * len(device.core_rows),
            device,
            self.values,
            designed,
            mixed,
            {} if self.alone_at is None else self.alone_at,
        )
        if best is None:
            return None
        return dataclasses.replace(
            self, entry=dataclasses.replace(self.entry, root=best), resolved=True
        )


@dataclass(frozen=True)
class AddEntries:
    """An edit adding several composition entries, each after the rest: one that pays only with the others.

    A fold with a configuration loading what it folds into (``joined``).

    Attributes:
        entries: The entries added, in order.
        touches: The steps they compose, by index in the recording they
            were found in.
        refinement: How the edited build relates to the untuned build.
    """

    entries: tuple[Entry, ...]
    touches: frozenset[int]
    refinement: Refinement = Refinement.EXACT

    def within(self, recording: Recording) -> frozenset[int] | None:
        """Return each step of ``recording`` a member of one of ``entries`` names, where it applies (``_named``)."""
        return _named(self.entries, recording)

    def apply(self, profile: Profile) -> Profile:
        """Return a copy of ``profile`` with ``entries`` added after its own."""
        edited = profile.copy()
        for entry in self.entries:
            edited.add_entry(entry)
        return edited


@dataclass(frozen=True)
class HoldEdge:
    """An edit holding one edge of a region the profile composes at another place (``Region.held``).

    Attributes:
        entry: The entry, as the profile holds it.
        index: The edge, by its index in the entry's root region.
        place: Where its value waits.
        touches: The steps the region composes, by place in the version
            its schedule builds (``Recording.scheduled``,
            ``Recording.places``): under fission or several calls a command,
            not the recorded steps' indices.
        refinement: How the edited build relates to the untuned build.
        part: Where the entry is a configuration, the region among its
            parts the edge is of, by index; None for a root region.
    """

    entry: Entry
    index: int
    place: Hold
    touches: frozenset[int]
    refinement: Refinement = Refinement.EXACT
    part: int | None = None

    def within(self, recording: Recording) -> frozenset[int] | None:
        """Return each step of ``recording`` a member of ``entry`` names, where it applies (``_named``)."""
        return _named((self.entry,), recording)

    def apply(self, profile: Profile) -> Profile:
        """Return a copy of ``profile`` with ``entry`` replaced by itself, the edge held at ``place`` (in its ``part``)."""
        edited = profile.copy()
        root = self.entry.root
        if self.part is None:
            assert isinstance(root, Region), "a root edge is a region's"
            revised = root.held(self.index, self.place)
        else:
            assert isinstance(root, Configuration), "a part is a configuration's"
            region = root.parts[self.part]
            assert isinstance(region, Region), "a part's edge is a region's"
            revised = dataclasses.replace(
                root,
                parts=tuple(
                    region.held(self.index, self.place) if k == self.part else p
                    for k, p in enumerate(root.parts)
                ),
            )
        edited.replace_entry(self.entry, dataclasses.replace(self.entry, root=revised))
        return edited


@dataclass(frozen=True)
class DepthEdge:
    """An edit holding one edge of a region the profile composes at another depth (``Region.deepened``).

    Attributes:
        entry: The entry, as the profile holds it.
        index: The edge, by its index in the entry's root region.
        depth: The objects it holds.
        touches: The steps the region composes, by place in the version
            its schedule builds (``Recording.scheduled``,
            ``Recording.places``): under fission or several calls a command,
            not the recorded steps' indices.
        refinement: How the edited build relates to the untuned build.
        part: Where the entry is a configuration, the region among its
            parts the edge is of, by index; None for a root region.
    """

    entry: Entry
    index: int
    depth: int
    touches: frozenset[int]
    refinement: Refinement = Refinement.EXACT
    part: int | None = None

    def within(self, recording: Recording) -> frozenset[int] | None:
        """Return each step of ``recording`` a member of ``entry`` names, where it applies (``_named``)."""
        return _named((self.entry,), recording)

    def apply(self, profile: Profile) -> Profile:
        """Return a copy of ``profile`` with ``entry`` replaced by itself, the edge ``depth`` deep (in its ``part``)."""
        edited = profile.copy()
        root = self.entry.root
        if self.part is None:
            assert isinstance(root, Region), "a root edge is a region's"
            revised = root.deepened(self.index, self.depth)
        else:
            assert isinstance(root, Configuration), "a part is a configuration's"
            region = root.parts[self.part]
            assert isinstance(region, Region), "a part's edge is a region's"
            revised = dataclasses.replace(
                root,
                parts=tuple(
                    region.deepened(self.index, self.depth) if k == self.part else p
                    for k, p in enumerate(root.parts)
                ),
            )
        edited.replace_entry(self.entry, dataclasses.replace(self.entry, root=revised))
        return edited


@dataclass(frozen=True)
class DepthInflow:
    """An edit reading one inflow of a region the profile composes at another depth (``Region.read_deepened``).

    Attributes:
        entry: The entry, as the profile holds it.
        index: The inflow, by its index in the entry's root region.
        depth: The objects its reader's end holds.
        touches: The steps the region composes, by place in the version
            its schedule builds (``Recording.scheduled``,
            ``Recording.places``): under fission or several calls a command,
            not the recorded steps' indices.
        refinement: How the edited build relates to the untuned build.
    """

    entry: Entry
    index: int
    depth: int
    touches: frozenset[int]
    refinement: Refinement = Refinement.EXACT

    def within(self, recording: Recording) -> frozenset[int] | None:
        """Return each step of ``recording`` a member of ``entry`` names, where it applies (``_named``)."""
        return _named((self.entry,), recording)

    def apply(self, profile: Profile) -> Profile:
        """Return a copy of ``profile`` with ``entry`` replaced by itself, the inflow read ``depth`` deep."""
        edited = profile.copy()
        root = self.entry.root
        assert isinstance(root, Region), "candidates yields it for regions alone"
        deepened = dataclasses.replace(
            self.entry, root=root.read_deepened(self.index, self.depth)
        )
        edited.replace_entry(self.entry, deepened)
        return edited


@dataclass(frozen=True)
class PlanRegion:
    """An edit setting one field of the runtime plan of a region the profile composes (``RuntimePlan``).

    Attributes:
        entry: The entry, as the profile holds it.
        field: The ``RuntimePlan`` field set.
        value: Its value.
        touches: The steps the region composes, by place in the version
            its schedule builds (``Recording.scheduled``,
            ``Recording.places``): under fission or several calls a command,
            not the recorded steps' indices.
        refinement: How the edited build relates to the untuned build.
    """

    entry: Entry
    field: str
    value: object
    touches: frozenset[int]
    refinement: Refinement = Refinement.EXACT

    def within(self, recording: Recording) -> frozenset[int] | None:
        """Return each step of ``recording`` a member of ``entry`` names, where it applies (``_named``)."""
        return _named((self.entry,), recording)

    def apply(self, profile: Profile) -> Profile:
        """Return a copy of ``profile`` with ``entry`` replaced by itself, its plan's ``field`` at ``value``."""
        edited = profile.copy()
        root = self.entry.root
        assert isinstance(root, Region), "candidates yields it for regions alone"
        plan = dataclasses.replace(
            root.runtime or RuntimePlan(), **{self.field: self.value}
        )
        planned = dataclasses.replace(
            self.entry, root=dataclasses.replace(root, runtime=plan)
        )
        edited.replace_entry(self.entry, planned)
        return edited


@dataclass(frozen=True)
class ScheduleVersion:
    """An edit setting one field of a version's schedule (``Schedule``), the version's default schedule where the profile holds none.

    Attributes:
        version: The version scheduled.
        field: The ``Schedule`` field set.
        value: Its value.
        touches: Every step of the version's recording.
        refinement: How the edited build relates to the untuned build.
    """

    version: Version
    field: str
    value: object
    touches: frozenset[int]
    refinement: Refinement = Refinement.EXACT

    def within(self, recording: Recording) -> frozenset[int] | None:
        """Return None in ``version``, whose schedule can change any step; none in another."""
        return None if recording.version == self.version else frozenset()

    def apply(self, profile: Profile) -> Profile:
        """Return a copy of ``profile`` with ``version``'s schedule's ``field`` at ``value``."""
        edited = profile.copy()
        held = [s for s in profile.schedules() if s.version == self.version]
        schedule = held[0] if held else Schedule(self.version)
        changed = dataclasses.replace(schedule, **{self.field: self.value})
        if held:
            edited.replace_schedule(schedule, changed)
        else:
            edited.add_schedule(changed)
        return edited


@dataclass(frozen=True)
class AddVariants:
    """An edit adding a set of variants: a design per range of per-call values (``Variants``).

    Attributes:
        variants: The set added.
        touches: The steps whose design a range changes, by index in the
            recording it was found in.
        refinement: How the edited build relates to the untuned build.
    """

    variants: Variants
    touches: frozenset[int]
    refinement: Refinement = Refinement.EXACT

    def within(self, recording: Recording) -> frozenset[int] | None:
        """Return None: a design per range can change any step reading the values."""
        return None

    def apply(self, profile: Profile) -> Profile:
        """Return a copy of ``profile`` with ``variants`` added, in place of each set it holds over any of the same values."""
        edited = profile.copy()
        for held in profile.variants():
            if set(held.values) & set(self.variants.values):
                edited.remove_variants(held)
        edited.add_variants(self.variants)
        return edited


@dataclass(frozen=True)
class ConfigureEntries:
    """An edit setting one field of the configurations some entries the profile holds are rooted at (``Configuration``).

    Attributes:
        entries: The entries, as the profile holds them; several where the
            field relates them (``concurrent``: an id they share).
        field: The ``Configuration`` field set.
        value: Its value.
        touches: The steps the configurations load, by index in the
            recording they were found in.
        refinement: How the edited build relates to the untuned build.
    """

    entries: tuple[Entry, ...]
    field: str
    value: object
    touches: frozenset[int]
    refinement: Refinement = Refinement.EXACT

    def within(self, recording: Recording) -> frozenset[int] | None:
        """Return each step of ``recording`` a member of one of ``entries`` names, where it applies (``_named``)."""
        return _named(self.entries, recording)

    def apply(self, profile: Profile) -> Profile:
        """Return a copy of ``profile`` with each of ``entries`` replaced by itself, its configuration's ``field`` at ``value``.

        Raises:
            ValueError: The profile does not hold one of ``entries``.
        """
        edited = profile.copy()
        for entry in self.entries:
            root = entry.root
            assert isinstance(root, Configuration), "candidates yields it for these"
            edited.replace_entry(
                entry,
                dataclasses.replace(
                    entry, root=dataclasses.replace(root, **{self.field: self.value})
                ),
            )
        return edited


@dataclass(frozen=True)
class BindValue:
    """An edit choosing how one per-call value reaches the design (``Binding``), in place of the binding the profile holds for it.

    Attributes:
        binding: The binding chosen.
        touches: The steps reading the value, by index in the recording it
            was found in.
        refinement: How the edited build relates to the untuned build.
        variants: The designs the binding needs (at compile time, a range
            per value, each the first step whose design the value changes,
            at that value's capacity), in place of any set the profile holds
            over the value; None keeps the profile's.
    """

    binding: Binding
    touches: frozenset[int]
    refinement: Refinement = Refinement.EXACT
    variants: Variants | None = None

    def within(self, recording: Recording) -> frozenset[int] | None:
        """Return None: a value bound otherwise can change any step reading it."""
        return None

    def apply(self, profile: Profile) -> Profile:
        """Return a copy of ``profile`` with ``binding`` its value's one binding, and ``variants`` its sets over the value where given."""
        edited = profile.copy()
        for held in profile.bindings():
            if held.value == self.binding.value:
                edited.remove_binding(held)
        edited.add_binding(self.binding)
        if self.variants is not None:
            for held in profile.variants():
                if self.binding.value in held.values:
                    edited.remove_variants(held)
            edited.add_variants(self.variants)
        return edited


@dataclass(frozen=True)
class LayOutState:
    """An edit choosing one persistent buffer's layout in every version (``StateLayout``), in place of the layout the profile holds for it.

    Attributes:
        layout: The layout chosen.
        touches: The steps reading or writing the buffer, by index in the
            recording it was found in.
        refinement: How the edited build relates to the untuned build.
    """

    layout: StateLayout
    touches: frozenset[int]
    refinement: Refinement = Refinement.EXACT

    def within(self, recording: Recording) -> frozenset[int] | None:
        """Return None: a state laid out otherwise can change any step walking it."""
        return None

    def apply(self, profile: Profile) -> Profile:
        """Return a copy of ``profile`` with ``layout`` its buffer's one layout."""
        edited = profile.copy()
        for held in profile.state_layouts():
            if held.buffer == self.layout.buffer:
                edited.remove_state_layout(held)
        edited.add_state_layout(self.layout)
        return edited


@dataclass(frozen=True)
class Substitute:
    """An edit running the steps of one shape as an equivalent graph of other operators (``Substitution``), composed as ``entries`` name.

    Attributes:
        substitution: The substitution added.
        touches: The steps of that shape, by index in the recording it was
            found in.
        refinement: How the edited build relates to the untuned build.
        entries: The entries composing the graph's steps, added with it.
    """

    substitution: Substitution
    touches: frozenset[int]
    refinement: Refinement = Refinement.NO_WORSE
    entries: tuple[Entry, ...] = ()

    def within(self, recording: Recording) -> frozenset[int] | None:
        """Return None: a substitution can change any step it replaces and each it feeds."""
        return None

    def apply(self, profile: Profile) -> Profile:
        """Return a copy of ``profile`` with ``substitution`` and ``entries`` added."""
        edited = profile.copy()
        edited.add_substitution(self.substitution)
        for entry in self.entries:
            edited.add_entry(entry)
        return edited


# A chosen depth is an edge's minimum times a power of two up to this many
# doublings, beside its knee; past what a core or memtile holds, fit refuses.
DEPTH_DOUBLINGS = 4

# The most values a per-call value may take for candidates to bind it at
# compile time: a design, an image, each.
COMPILE_VALUES = 4

# Each value's splits a two-value set of variants is tried at: those nearest
# halving the call's timed weight.
JOINT_SPLITS = 2

# A runtime plan's chunks, and a schedule's calls a command or merged into one,
# are powers of two up to this many doublings.
SCHEDULE_DOUBLINGS = 2

# Every convex step set of at most this many steps the recording's hand-offs
# or memory dependences join is proposed as a region; a window of
# consecutive steps runs to the array's cores.
CONNECTED_STEPS = 8

# A fold that does not gain alone is priced again with each of at most this
# many configurations loading what it folds into (``joined``).
JOINED_CONFIGURATIONS = 3

# Of one shape's settings the screen passes, this many are priced a round,
# the fastest alone first; the rest come next round, after its compositions.
SETTINGS_A_ROUND = 2

# Of what the budget has left, the share a round times shapes' settings
# alone, the costliest shape first; shapes it does not reach are timed next
# round, so the round's compositions are priced in it however cold the cost
# cache is.
SCREEN_SHARE = 0.2

# A round stops pricing one kind of edit (one shape's settings, one kind of
# composition) once this many of its edits in a row were priced and none
# gained; its time goes to the other kinds, and the next round prices it
# afresh on what that round kept.
STALL_AFTER = 8

# A balanced region is proposed over windows of at most this many steps
# (``balanced``): each member's widths are analysed alone, once a call.
BALANCED_STEPS = 6

# The stages a search's edits reach, in order (``Tally``).
TALLY_STAGES = ("proposed", "tried", "fit", "priced", "gained", "kept")

logger = logging.getLogger(__name__)

# How an edit is priced: IRON's verify timing, lighter than measure's own.
PRICING = Timing(rounds=4, calls=10)

# The seeded draws a no-worse change is held on, alternately typical and stress.
NO_WORSE_DRAWS = 4

# The |e| quantile a no-worse check compares beside the mean square.
NO_WORSE_QUANTILE = 0.999


@dataclass(frozen=True)
class Fit:
    """Whether a profile's compositions fit the device, decided before any build.

    Attributes:
        ok: Whether everything fits.
        stage: Where a refusal came from: the counts, the dataflow analysis,
            or the placer.
        why: The refusal, naming what does not fit.
        breakdown: The placer's penalty components, where it refused.
        apart: Each region's match no order gathers, its steps run apart
            (``Recording.gatherable``): the call's recording name and the
            match's steps in its scheduled recording.
        held: Whether holding the refused region's edges elsewhere may change
            the refusal; False where its steps alone are refused (not
            convex, a scope naming runs, a per-call read on a pack).
        fused: Each region it placed, as the composer builds it
            (``composed``), where everything fits.
    """

    ok: bool
    stage: Literal["counts", "analysis", "placer"] | None = None
    why: str | None = None
    breakdown: dict[str, int] = field(default_factory=dict)
    apart: tuple[tuple[str, tuple[int, ...]], ...] = ()
    held: bool = True
    fused: tuple[Fusion, ...] = ()


@dataclass(frozen=True)
class Check:
    """Whether a built profile computes what the untuned build does.

    Attributes:
        ok: Whether it passed.
        refinement: The rule it was held to.
        why: The first difference, where it failed.
    """

    ok: bool
    refinement: Refinement
    why: str | None = None


@dataclass(frozen=True)
class CallTime:
    """One call's time under a profile against a base's, from paired runs.

    Attributes:
        version: The call's version (``Recording.version``).
        base_us: The base's median microseconds a call, weighted over its points.
        delta_us: How much longer the profile takes a call, weighted over its
            points (each point's median paired difference); negative is faster.
        noise_us: The standard error of ``delta_us``; None from one round.
    """

    version: Version
    base_us: float
    delta_us: float
    noise_us: float | None

    @property
    def gains(self) -> bool:
        """Faster beyond the noise: by ``CONFIDENCE`` standard errors."""
        return self.noise_us is not None and self.delta_us < -CONFIDENCE * self.noise_us

    @property
    def loses(self) -> bool:
        """Slower beyond the noise, or slower at all where the noise is unknown."""
        return self.delta_us > (
            0.0 if self.noise_us is None else CONFIDENCE * self.noise_us
        )


@dataclass(frozen=True)
class Measured:
    """A profile's time against a base's, from paired runs.

    It gains where some call gains and none loses (``CallTime``): a version
    gains or keeps its time, as each must, whatever the others weigh.

    Attributes:
        ratio: The median of the paired ratios, profile over base, each
            point's weighed by the base's time there.
        seconds: The profile's median seconds a run of the calls.
        base_seconds: The base's median seconds a run of the calls.
        calls: Each call's time against the base's.
    """

    ratio: float
    seconds: float
    base_seconds: float
    calls: tuple[CallTime, ...] = ()

    @property
    def gains(self) -> bool:
        """Some call gains and none loses."""
        return any(c.gains for c in self.calls) and not any(c.loses for c in self.calls)

    @property
    def gaining(self) -> frozenset[Version]:
        """The versions of the calls that gain."""
        return frozenset(c.version for c in self.calls if c.gains)

    @property
    def change(self) -> float:
        """Each call's relative change in time, summed: every version counted alike."""
        return sum(c.delta_us / c.base_us for c in self.calls if c.base_us)


PLACEMENTS: Sequence[str] = ("sequential", "sa:1", "sa:2", "sa:3")

# The placer settings a build takes, whatever its packaging (``compose.PLACERS``):
# the sequential placer, else the annealing one at mlir-aie's default seed.
# ``sa:N`` is seed N.
BUILT_PLACERS: Mapping[str, str] = dict(zip(("sequential", "sa:1"), PLACERS))


def candidates(
    calls: Sequence[Timed],
    profile: Profile,
    device: Device,
    substitutes: bool = True,
    designed: Designs | None = None,
    hold: frozenset[type] = frozenset(),
    shares: Mapping[Hashable, float] | None = None,
) -> Iterator[Edit]:
    """Yield every edit of ``profile`` that ``calls`` admit on ``device``.

    A region edit names a window of consecutive recorded steps, no host step
    inside it and no more steps than the array has cores, or the steps of
    such a window its edges join to both its ends, or any other set of at
    most ``CONNECTED_STEPS`` steps hand-offs or memory dependences join (a
    step and each later one reading a buffer it writes, whole or in part: a
    KV cache a copy writes a row of and attention reads, say, composed
    through memory waits), where a legal order moves the others out of the
    way (``Recording.gatherable``), with an edge for
    each hand-off the recording makes inside it: one step the only writer of
    a whole, streamed buffer, a later step reading it whole or a slice of it,
    the two ends one buffer (or the reader's a part of it); or, the buffer state the graph holds, any step of the window
    reading it, the writer itself (a self-loop) or one before it in the
    window reading what it wrote the call before. Its edges are ordered by producer, then
    consumer, each a stream where the dataflow analysis finds the lanes meet
    as they are (an equal or broadcast hand-off, one object size at both
    ends) and staged otherwise, or
    where the analysis does not model the pair yet; whether the composer
    builds it is ``fit``'s to say, not this. Each member names its step's shape
    and nothing else (``Profile.dims`` of it, less the dimensions a host
    sizes, ``Timed.varying``, where the rest still names it alone; tunables
    None), so a region edit composes with an edit of the same steps'
    tunables, and an entry applies at any context a host fits. Each region
    follows at every other column count its members' domains share and each
    member's operator resolves at (as ``fit``'s counts hold it), every member at
    it, whatever its call gave (a region's widths override those, as a fusion's
    tunables do). Then each buffer's readers, as many as the array
    has cores and independent of one another, as a region run at once where
    a legal order gathers them and they are not consecutive already. Then
    each fold IRON admits (``fold_chains``), its steps apart in recorded order
    where an order gathers them, on one worker. Then each shape's tunables: a shape entry per
    setting ``autotune.settings`` resolves (the recorded one first, its
    coding held as recorded), touching every step of that shape and naming
    the dims that tell it from the others (``SetTunables``), but for a shape
    of a class ``hold`` names, left at the profile's settings. Each entry is yielded once, from the first call that
    admits it. First, for each region ``profile`` composes that a call's
    recording runs, each edge held at each other place (``HoldEdge``) and at
    each chosen depth, its analysis minimum times 2 to 2**DEPTH_DOUBLINGS
    and its knee (``DepthEdge``): one edge an edit, so the search composes
    several; the analysis's own kind and minimum are the region edit's. With
    them, each other value of each field of its runtime plan (``PlanRegion``):
    its awaits, its overlap (a prefetch only where a fill of it would run a
    phase early, ``Fusion.hoisted``; where none would as the region is
    phased, a prefetch with each edge held a phase later where one would,
    one ``AddEntry`` in its place), its chunks (powers of two up to
    2**SCHEDULE_DOUBLINGS), its tasks in flight (one up to the target model's
    task queue depth) and its chaining. Then, for each call's version, each
    other value of each field of its schedule (``ScheduleVersion``): its calls a
    command, calls overlapped (fewer than its calls a command), commands in
    flight, calls merged into one (``"merged_<k>x"``), each other version
    interleaved, and its packaging; ``fit`` refuses one that breaks a
    dependence.

    After each shape's tunables, each shape of a call as recorded (its
    ``Profile.dims``) run as each graph its operator declares equivalent
    (``Operator.equivalents``), where the profile substitutes that shape by
    none yet: a ``Substitute``, touching every step of the shape, exact where
    the graph is bit-identical and no-worse otherwise. One operator for
    another is proposed as it is. A graph of several steps run apart pays a
    configuration switch a step more than its operator (``CostModel``), so it
    is proposed composed: one ``Substitute`` for each region these edits
    propose over its steps at the shape's first match, whole; and as it is
    only where the step's own operator does not resolve on the device. Every
    other edit is of the calls as the profile's substitutions record them
    (``Recording.substituted``), so a later round composes a graph's steps
    as any others, and as its schedule then runs them again and splits them,
    each at its recorded place (``Recording.ordered``, not gathered): the
    steps ``fit`` and the composer match entries on, a part of a step split
    by fission named by its step and its share. A schedule names a step it
    recomputes by its first output, which no other step's substitution,
    split or gather renames.

    Before the schedules, after the configurations, each per-call value a
    call takes and ``profile`` does not vary yet, split in two ranges at each
    point of a grid inside its recorded range, each power of two, and three
    times one where a point the call is timed at lies above twice that one
    and within it (``AddVariants``): each range's
    entry the first step whose design its capacity changes
    (``Recording.at_capacity``), named by its ``Profile.dims``; a capacity
    the graph does not record, or that changes no step, is passed over. Then
    each two such values at once, each split at a power of two its own split
    changed a design at: four ranges, each entry the first step any of their
    capacities changes, as it is at its range's: only where the call's timed
    points lie on both sides of each value's split (a split no point falls
    below serves none), at the JOINT_SPLITS of each nearest halving the
    call's timed weight, each capacity recorded once. Then, still before the
    schedules, each persistent buffer laid out each other way that reorders
    it (``LayOutState``, as ``_state_layouts`` lists them).

    Last, the edits of what ``profile`` holds beyond its regions' edges and
    plans (its entries' scopes, its configurations' teardown, widths,
    concurrency and residency, its regions' member widths, transfer sizes
    and burst lengths) and of its values' bindings, as ``_chosen`` lists
    them.

    Before the schedules, after each call's tunables, its configurations,
    each the designs it loads together (``Configuration``): designs that
    share an array (IRON's ``array_key``) are one device, so each array's
    shapes alone, then the designs of each window of consecutive steps a
    region's window may be, two or more, a shape once and each region the
    profile composes whole in it (at each match it runs in a row) one part.
    Each is narrowed to co-reside (``narrowed``): as recorded where its
    designs' cores fit the array, else at the widest width at which they
    do, the narrowest where none does, for ``fit`` to refuse. They are
    yielded most saving first, by what their switches save as the device's
    cost model prices them (``CostModel``), every step of their designs
    run in them.

    Then each call's region shapes (#18). Independent regions run at once,
    each nested in one: two steps no path joins, as many steps apart as the
    array has cores, and each window's parts no path joins. Each shape's
    step split in halves by fission (``Member.part``): along a dimension
    every buffer it sizes leads with past its batches, exact, or along one
    no output takes in
    a contraction declaring ``output_dtype``, held no worse. Each buffer two
    or more steps read whole read once (``Inflow``): its readers no path
    joins as one region, and the window from its first reader to its last
    where a path joins them; a reader whose lanes differ from the first's
    reads it restaged. With the profile's regions' depths, each inflow but
    its buffer's first at its least depth times 1 to 2**DEPTH_DOUBLINGS and
    its knee (``DepthInflow``). After the schedules' other fields, each
    step reading only what no step writes, read whole by a later step, run
    again where it is read (a schedule's ``recompute``), and each two parts
    of different matches no path joins, the later first (its ``order``).

    Args:
        calls: The graph's calls, every version.
        profile: The profile the edits are of.
        device: The device.
        substitutes: Whether to propose substitutions; False where a
            substitution's own regions are sought, so one graph's proposal
            never runs another's.
        designed: The member designs its analyses build alone, shared with
            the search's (``Designs``); None builds them for this call.
        hold: The operator classes whose shapes' tunables are left as the
            profile gives them, as while their designs are still changing.
        shares: Each shape's share of the calls' time (by
            ``autotune.Shape.key``): given, each call's shape settings come
            first, the costliest shape's first, so a budget reaches them
            before the compositions.
    """
    if designed is None:
        designed = Designs()
    # What it yielded, each by its repr: an entry's member dims are a dict.
    proposed: set[str] = set()
    holds: set[str] = set()
    deepened: set[str] = set()
    planned: set[str] = set()
    substitutions: list[Substitution] = []
    cores = device.cols * len(device.core_rows)
    queue = get_target_model(device.resolve()).get_dma_task_queue_depth()
    # Read once a region is analysed: it asks the NPU for its power mode.
    ceiling: Ceiling | None = None
    looked = False
    sized: dict[Hashable, frozenset[str]] = {}
    for timed in calls:
        for key, names in timed.varying.items():
            sized[key] = sized.get(key, frozenset()) | names
    named_shapes = [
        (type(step.op), Profile.dims(type(step.op), vars(step.op)))
        for timed in calls
        for step in timed.recording.steps
    ]
    # Each step's operator as its device runs it: a shape entry names only
    # what tells its shape from theirs (``Shape.entry``).
    entry_ops = []
    with set_current_device(device):
        for timed in calls:
            for step in timed.recording.steps:
                try:
                    entry_ops.append(step.op.resolved(device))
                except ValueError:
                    entry_ops.append(step.op)
    # Each call as the profile's substitutions record it, which its schedule
    # recomputes by index, and its steps then run again and split, each at its
    # recorded place: the steps fit and the composer match entries on.
    as_run: list[tuple[Recording, Recording]] = []
    for timed in calls:
        try:
            with set_current_device(device):
                substituted = timed.recording.substituted(profile)
        except (NotImplementedError, ValueError):
            substituted = timed.recording  # fit refuses it or waits
        try:
            with set_current_device(device):
                rerun = substituted.ordered(profile, gather=False)
        except (NotImplementedError, ValueError):
            rerun = substituted  # fit refuses it or waits
        # Each step as its shape's entries tune it, as fit and the build take
        # it before a region's own tunables.
        as_run.append((profile.tuned(substituted), profile.tuned(rerun)))
    for timed, (substituted, recording) in zip(calls, as_run):
        # The entries as fit reads them: on the version the schedule builds
        # (``Recording.scheduled``), at the matches the composer builds
        # (``_built_matches``). A schedule no build runs proposes no edit of
        # them; fit refuses it.
        try:
            with set_current_device(device):
                built: Recording | None = substituted.scheduled(profile)
        except (NotImplementedError, Unresolvable, Unschedulable):
            built = None
        gathered: set[int] = set()
        for entry in profile.entries() if built is not None else ():
            root = entry.root
            if isinstance(root, Member):
                continue
            try:
                made, _, found, _ = _built_matches(built, entry, gathered)
            except (NotImplementedError, Unschedulable):
                continue
            # A carry across calls is built as another region, which its
            # entry's edits do not name.
            # A kept configuration's regions, each part's edges held and
            # deepened as a root region's (``part``).
            if isinstance(root, Configuration):
                targets = [
                    (part_at, part, built.occurrences(Entry(part, entry.scope)))
                    for part_at, part in enumerate(root.parts)
                    if isinstance(part, Region)
                ]
            elif isinstance(root, Region) and made is root:
                targets = [(None, root, found)]
            else:
                continue
            for part_at, root, found in targets:
                if not found:
                    continue
                touches = frozenset(s for match in found for s in built.places(match))
                # Every edge and inflow of the tree, nested regions' too, in
                # ``wiring``'s order, each as the one region of its steps names it.
                wired, fed = root.wiring()
                for index, (e, producer, consumer) in enumerate(wired):
                    # A lane its build pins to shim channels reaches its reader
                    # through host memory alone: it is held on chip nowhere.
                    pinned = False
                    if e.kind is EdgeKind.DDR and not e.across_calls:
                        ends = (found[0][producer], found[0][consumer])
                        ops = [built.steps[s].op for s in ends]
                        try:
                            Derivation(
                                Region(
                                    tuple(
                                        Member(
                                            type(op), Profile.dims(type(op), vars(op))
                                        )
                                        for op in ops
                                    ),
                                    (
                                        Edge(
                                            0,
                                            e.output,
                                            1,
                                            e.input,
                                            kind=EdgeKind.STAGED,
                                        ),
                                    ),
                                ),
                                built,
                                device,
                                timed.values,
                                match=ends,
                                designs=designed,
                            )
                        except PinnedLane:
                            pinned = True
                        except (NotImplementedError, ValueError):
                            pass
                    for place in Hold:
                        if pinned and place not in (Hold.DDR, Hold.MEMORY):
                            continue
                        if repr((entry, part_at, index, place)) in holds:
                            continue
                        if root.held(index, place) == root:
                            continue
                        holds.add(repr((entry, part_at, index, place)))
                        yield HoldEdge(entry, index, place, touches, part=part_at)
                plan = root.runtime or RuntimePlan()
                for name, values in (
                    ()
                    if part_at is not None
                    else (
                        ("waits", ("barrier", "per_channel")),
                        ("overlap", ("none", "prefetch", "pipelined")),
                        ("chunks", [1 << k for k in range(SCHEDULE_DOUBLINGS + 1)]),
                        ("in_flight", range(1, queue + 1)),
                        ("chained", (False, True)),
                    )
                ):
                    for value in values:
                        if (
                            value == vars(plan)[name]
                            or repr((entry, name, value)) in planned
                        ):
                            continue
                        planned.add(repr((entry, name, value)))
                        if name == "overlap" and value == "prefetch":
                            # Only where a fill would run a phase early: else it
                            # builds what no overlap builds. Where none does as the
                            # region is phased, each edge held a phase later with it,
                            # one edit: the later phase alone does not pay.
                            tried = [root] + [
                                r
                                for r in (
                                    root.held(index, Hold.LATER_PHASE)
                                    for index in range(len(wired))
                                )
                                if r != root
                            ]
                            for k, held_root in enumerate(tried):
                                prefetched = dataclasses.replace(
                                    entry,
                                    root=dataclasses.replace(
                                        held_root,
                                        runtime=dataclasses.replace(
                                            plan, overlap=value
                                        ),
                                    ),
                                )
                                trial = Profile()
                                trial.add_entry(prefetched)
                                # Hoisting reads no least depth, so the analyses
                                # holding them run only where a trial hoists.
                                try:
                                    with set_current_device(device):
                                        _, fused = composed(built, trial)
                                        if any(f.hoisted for f in fused):
                                            _, fused = composed(built, trial, device)
                                except (
                                    NotImplementedError,
                                    ValueError,
                                    Unresolvable,
                                    Unschedulable,
                                ):
                                    fused = ()
                                if not any(f.hoisted for f in fused):
                                    continue
                                if k == 0:
                                    yield PlanRegion(entry, name, value, touches)
                                    break
                                yield AddEntry(prefetched, touches, replaces=(entry,))
                            continue
                        yield PlanRegion(entry, name, value, touches)
                if not looked:
                    ceiling, looked = Ceiling.stored(device.name), True
                # Analysed as built: one region of its steps, in recorded order at
                # each match, each step at its rank there. Each match analysed
                # other than one before it (``_analysed_alike``) is analysed, and a
                # depth is the deepest any asks.
                analyses: list[tuple[list[int], Analysis]] = []
                alike: list[tuple[list[int], tuple]] = []
                analysed = True
                for each in found:
                    places = built.places(each)
                    rank = [sorted(places).index(place) for place in places]
                    signature = _analysed_alike(built, each)
                    if signature in alike:
                        continue
                    alike.append(signature)
                    try:
                        analysis = Derivation(
                            root.flattened(places),
                            built,
                            device,
                            timed.values,
                            None if ceiling is None else ceiling.mixed,
                            tuple(s for _, s in sorted(zip(places, each))),
                            designs=designed,
                        ).analysis()
                    except (NotImplementedError, Unresolvable, Unschedulable):
                        analysed = False  # depths wait on the analysis modelling it
                        break
                    analyses.append((rank, analysis))
                if not analysed:
                    continue
                for index, (edge, p, c) in enumerate(wired):
                    flats = [
                        (
                            dataclasses.replace(
                                edge, producer=rank[p], consumer=rank[c]
                            ),
                            a,
                        )
                        for rank, a in analyses
                    ]
                    leasts = [a.min_depth.get(flat) for flat, a in flats]
                    if None in leasts:
                        continue
                    depths = [max(leasts) << k for k in range(1, DEPTH_DOUBLINGS + 1)]
                    try:
                        with set_current_device(device):
                            depths.append(max(a.knee_depth[flat] for flat, a in flats))
                    except (NotImplementedError, KeyError):
                        pass  # no knee yet: the doublings alone
                    for depth in sorted(set(depths)):
                        if (
                            depth == edge.depth
                            or repr((entry, part_at, index, depth)) in deepened
                        ):
                            continue
                        deepened.add(repr((entry, part_at, index, depth)))
                        yield DepthEdge(entry, index, depth, touches, part=part_at)
                # Each inflow but its buffer's first, its reader's end as deep.
                for index, (inflow, c) in enumerate(fed if part_at is None else ()):
                    flats = [
                        (dataclasses.replace(inflow, consumer=rank[c]), a)
                        for rank, a in analyses
                    ]
                    leasts = [a.min_depth.get(flat) for flat, a in flats]
                    if None in leasts:
                        continue
                    depths = [max(leasts) << k for k in range(DEPTH_DOUBLINGS + 1)]
                    try:
                        with set_current_device(device):
                            depths.append(max(a.knee_depth[flat] for flat, a in flats))
                    except (NotImplementedError, KeyError):
                        pass  # no knee yet: the doublings alone
                    for depth in sorted(set(depths)):
                        key = (entry, -1 - index, depth)
                        if depth == inflow.depth or repr(key) in deepened:
                            continue
                        deepened.add(repr(key))
                        yield DepthInflow(entry, index, depth, touches)
        steps = recording.steps
        _, writers = recording.users()
        held = recording.held
        # A step a kept fold takes runs as the fold's: no other entry names it.
        try:
            with set_current_device(device):
                kept_folds = composed_folds(recording, profile)
        except Unresolvable:
            kept_folds = ()  # fit refuses the fold
        folded = {s for f in kept_folds for s in f.steps}
        # A part of a step split by fission is named by its step and its share.
        members = []
        for step in steps:
            whole = step.op if step.whole is None else step.whole
            members.append(
                dataclasses.replace(
                    _member(whole, device, sized, named_shapes), part=step.part
                )
            )
        # By share: each shape's settings first, the costliest shape's first.
        if shares is not None:
            yield from _shape_settings(
                steps,
                members,
                folded,
                hold,
                device,
                profile,
                sized,
                entry_ops,
                proposed,
                shares,
            )
        with set_current_device(device):
            folds = fold_candidates(recording)
        # Each kept configuration of steps alone, each run once in a row of
        # consecutive steps in its parts' order, with those steps: a window
        # of them fused is one of its parts (``in_turn``).
        packed: list[tuple[Entry, tuple[int, ...]]] = []
        for kept in profile.entries():
            packing = kept.root
            if not isinstance(packing, Configuration) or not all(
                isinstance(p, Member) for p in packing.parts
            ):
                continue
            runs = recording.runs(kept)
            steps_at = tuple(run[0] for run in runs if len(run) == 1)
            if (
                runs
                and len(steps_at) == len(packing.parts) == len(runs)
                and steps_at == tuple(range(steps_at[0], steps_at[0] + len(steps_at)))
            ):
                packed.append((kept, steps_at))
        # Each step's period alone at each width, analysed once a call for
        # every balanced window it falls in (``balanced``).
        alone_at: dict[tuple[str, int], Fraction | None] = {}
        kinds: dict[tuple[int, str, int, str], EdgeKind | None] = {}
        # Each pair's kind by its region's repr: given no match, its analysis
        # reads its first, so each layer's pair of one shape is one analysis.
        pair_kinds: dict[str, EdgeKind | None] = {}
        columns = []
        recorded = []
        for step in steps:
            # A region's widths override what a call gave, as a fusion's
            # tunables do, so the domain is the unpinned one. A step its device
            # cannot run takes no width (a substitution may run it).
            try:
                with set_current_device(device):
                    unpinned = step.op.replace(pinned=frozenset()).resolved(device)
                    domains = unpinned._domains(device)
                    recorded.append(
                        vars(step.op.resolved(device)).get("num_aie_columns")
                    )
            except ValueError:
                domains = {}
                recorded.append(None)
            # A width its operator refuses at this shape (its lines do not
            # divide), as ``fit``'s counts do, is no region's.
            widths = set()
            for width in domains.get("num_aie_columns", ()):
                try:
                    with set_current_device(device):
                        step.op._with_tunables(num_aie_columns=width).resolved(device)
                except ValueError:  # unresolvable or incompatible here
                    continue
                widths.add(width)
            columns.append(widths)

        def edges_among(group: list[int]) -> list[Edge]:
            """Return the edges among ``group``'s steps (ascending), by their places in it, ordered by producer, then consumer."""
            edges: list[Edge] = []
            for c in group:
                for sink, read in zip(steps[c].op.buffers, steps[c].refs()):
                    made = writers.get(read.root, [])
                    # An input streamed under a flag streams fed on chip
                    # (``Region.step_tunables``).
                    if (
                        not sink.fills
                        or len(made) != 1
                        or not sink.streamed
                        and sink.name not in streamed_flags(type(steps[c].op))
                    ):
                        continue
                    p = made[0]
                    # State a step of the group writes is carried: read
                    # from its writer earlier this call, or (the writer
                    # itself or later) from the call before.
                    if p not in group or read.root not in held and p >= c:
                        continue
                    for source, wrote in zip(steps[p].op.buffers, steps[p].refs()):
                        if not (
                            source.drains
                            and source.streamed
                            and wrote.root == read.root
                            and wrote.nbytes is None
                        ):
                            continue
                        pair = (p, source.name, c, sink.name)
                        if pair not in kinds:
                            loop = p == c
                            edge = Edge(0, source.name, int(not loop), sink.name)
                            region = Region(
                                (members[p],) if loop else (members[p], members[c]),
                                (edge,),
                            )
                            key = repr(region)
                            if key not in pair_kinds:
                                try:
                                    pair_of = Derivation(
                                        region,
                                        recording,
                                        device,
                                        timed.values,
                                        designs=designed,
                                    )
                                    shape = pair_of.analysis().hand_off[edge]
                                except PinnedLane:
                                    # No fifo carries a lane its build pins
                                    # to shim channels: host memory does.
                                    pair_kinds[key] = EdgeKind.DDR
                                except NotImplementedError:
                                    pair_kinds[key] = EdgeKind.STAGED
                                except (Unresolvable, Unschedulable):
                                    pair_kinds[key] = None
                                else:
                                    sizes = (
                                        pair_of.obj_elements[0].get(source.name),
                                        pair_of.obj_elements[int(not loop)].get(
                                            sink.name
                                        ),
                                    )
                                    pair_kinds[key] = (
                                        EdgeKind.STREAM
                                        if shape in (HandOff.EQUAL, HandOff.BROADCAST)
                                        and sizes[0] == sizes[1]
                                        else EdgeKind.STAGED
                                    )
                            kinds[pair] = pair_kinds[key]
                        if kinds[pair] is not None:
                            edges.append(
                                Edge(
                                    group.index(p),
                                    source.name,
                                    group.index(c),
                                    sink.name,
                                    kind=kinds[pair],
                                )
                            )
            return sorted(
                edges, key=lambda e: (e.producer, e.consumer, e.output, e.input)
            )

        for lo in range(len(steps)):
            for hi in range(lo + 1, min(lo + cores, len(steps))):
                if recording.crosses_host(lo, hi) or {lo, hi} & folded:
                    break
                edges = edges_among(list(range(lo, hi + 1)))
                entry = Entry(Region(tuple(members[lo : hi + 1]), tuple(edges)))
                # The steps the window's edges join to both its ends, the
                # others between moved out of the way where an order keeps
                # every dependence.
                joined = {0}
                for _ in range(hi - lo):
                    joined |= {
                        end
                        for e in entry.root.edges
                        if {e.producer, e.consumer} & joined
                        for end in (e.producer, e.consumer)
                    }
                if hi - lo in joined and len(joined) <= hi - lo:
                    gathered = sorted(lo + i for i in joined)
                    if recording.gatherable(gathered):
                        at = {lo + i: k for k, i in enumerate(sorted(joined))}
                        part = Entry(
                            Region(
                                tuple(members[s] for s in gathered),
                                tuple(
                                    dataclasses.replace(
                                        e,
                                        producer=at[lo + e.producer],
                                        consumer=at[lo + e.consumer],
                                    )
                                    for e in entry.root.edges
                                    if e.producer in joined
                                ),
                            )
                        )
                        if repr(part) not in proposed:
                            proposed.add(repr(part))
                            yield AddEntry(part, frozenset(gathered))
                if repr(entry) in proposed:
                    continue
                proposed.add(repr(entry))
                touches = frozenset(range(lo, hi + 1))
                yield AddEntry(entry, touches)
                for width in sorted(set.intersection(*columns[lo : hi + 1])):
                    if all(w == width for w in recorded[lo : hi + 1]):
                        continue  # the region as recorded, built once already
                    widened = Entry(
                        Region(
                            tuple(
                                dataclasses.replace(
                                    m, tunables={"num_aie_columns": width}
                                )
                                for m in members[lo : hi + 1]
                            ),
                            entry.root.edges,
                        )
                    )
                    if repr(widened) not in proposed:
                        proposed.add(repr(widened))
                        yield AddEntry(widened, touches)
                if (
                    hi - lo < BALANCED_STEPS
                    and entry.root.edges
                    and not touches & folded
                ):
                    # Its widths and knees are found when the search takes it
                    # up (``Balance.resolve``): an analysis a window.
                    if f"balance {entry.root!r}" not in proposed:
                        proposed.add(f"balance {entry.root!r}")
                        yield Balance(
                            entry,
                            touches,
                            match=tuple(range(lo, hi + 1)),
                            domains=tuple(
                                tuple(sorted(c)) for c in columns[lo : hi + 1]
                            ),
                            recorded=tuple(recorded[lo : hi + 1]),
                            pairs=frozenset(
                                (f.steps[0] - lo, f.steps[1] - lo)
                                for f in folds
                                if len(f.steps) == 2
                                and lo <= f.steps[0]
                                and f.steps[1] <= hi
                            ),
                            recording=recording,
                            values=timed.values,
                            alone_at=alone_at,
                        )
                    # Fused within each kept configuration loading its steps,
                    # as recorded: the window one of its parts.
                    for kept, steps_at in packed:
                        if not steps_at[0] <= lo < hi <= steps_at[-1] or (lo, hi) == (
                            steps_at[0],
                            steps_at[-1],
                        ):
                            continue
                        i, j = lo - steps_at[0], hi - steps_at[0] + 1
                        for region in (entry.root,):
                            within = Entry(
                                dataclasses.replace(
                                    kept.root,
                                    parts=(
                                        *kept.root.parts[:i],
                                        region,
                                        *kept.root.parts[j:],
                                    ),
                                ),
                                kept.scope,
                            )
                            if repr((within, kept)) in proposed:
                                continue
                            proposed.add(repr((within, kept)))
                            yield AddEntry(
                                within, frozenset(steps_at), replaces=(kept,)
                            )
        # Every other convex set of steps hand-offs or memory dependences
        # join, grown a neighbour at a time: a step joined to each later one
        # reading a buffer it writes, whole or in part.
        readers, _ = recording.users()
        dependences = recording.dependences()
        near: list[set[int]] = [set() for _ in steps]
        for root, wrote in writers.items():
            for w in wrote:
                for r in readers.get(root, []):
                    if 0 <= w < r:
                        near[w].add(r)
                        near[r].add(w)
        # Each step's dependents, transitively. The steps a path from a set
        # leaves to and re-enters it through are those an order must gather
        # with it: none, it is convex; more than the size allows, no set
        # grown from it is.
        reach: list[set[int]] = [set() for _ in steps]
        for i, j in sorted(dependences, reverse=True):
            reach[i] |= {j} | reach[j]
        grown = {frozenset([s]) for s in range(len(steps))}
        for _ in range(CONNECTED_STEPS - 1):
            grown = {g | {n} for g in grown for s in g for n in near[s] - g}
            between = {
                g: {o for o in set().union(*(reach[s] for s in g)) - g if reach[o] & g}
                for g in grown
            }
            grown = {g for g in grown if len(g) + len(between[g]) <= CONNECTED_STEPS}
            for group in sorted(sorted(g) for g in grown if not between[g]):
                if (
                    group == list(range(group[0], group[-1] + 1))
                    or recording.crosses_host(group[0], group[-1])
                    or folded & set(group)
                ):
                    continue
                entry = Entry(
                    Region(tuple(members[s] for s in group), tuple(edges_among(group)))
                )
                if repr(entry) not in proposed:
                    proposed.add(repr(entry))
                    yield AddEntry(entry, frozenset(group))
        # Each buffer's readers independent of one another, run at once.
        for reading in readers.values():
            together: list[int] = []
            for s in dict.fromkeys(r for r in reading if r >= 0 and r not in folded):
                if len(together) < cores and all(
                    (t, s) not in dependences for t in together
                ):
                    together.append(s)
            if (
                len(together) < 2
                or together == list(range(together[0], together[-1] + 1))
                or not recording.gatherable(together)
            ):
                continue
            entry = Entry(Region(tuple(members[s] for s in together)))
            if repr(entry) not in proposed:
                proposed.add(repr(entry))
                yield AddEntry(entry, frozenset(together))
        with set_current_device(device):
            chains = fold_chains(recording)
        for chain, edges in chains:
            if folded & set(chain):
                continue
            # A chain's steps may stand apart in recorded order, which the
            # schedule gathers; its region names them by place among its own.
            place = {s: k for k, s in enumerate(chain)}
            entry = Entry(
                Region(
                    tuple(members[s] for s in chain),
                    tuple(
                        Edge(place[e.producer], e.output, place[e.consumer], e.input)
                        for e in edges
                    ),
                    workers=(tuple(range(len(chain))),),
                )
            )
            if repr(entry) not in proposed:
                proposed.add(repr(entry))
                yield AddEntry(entry, frozenset(chain))
        if shares is None:
            yield from _shape_settings(
                steps,
                members,
                folded,
                hold,
                device,
                profile,
                sized,
                entry_ops,
                proposed,
            )
        # ---- Substitutions: each shape of the call as recorded run as each
        # graph its operator declares equivalent (``Operator.equivalents``),
        # where the profile neither runs that shape as one yet nor names it in
        # an entry (which the graph's steps would leave matching none).
        replaced = [
            s.member
            for s in profile.for_version(timed.recording.version).substitutions()
        ]
        entered = [m for e in profile.entries() for m in e.root.steps()]
        named = [
            _member(step.op, device, sized, named_shapes)
            for step in timed.recording.steps
        ]
        running = {id(step.op) for step in substituted.steps}
        kept = {id(step.op) for step in timed.recording.steps}
        for i, m in enumerate(named):
            if (
                not substitutes
                or m in replaced
                or any(named[k] == m for k in range(i))
                # An entry names the step by its full shape, a host's sizes too.
                or any(
                    issubclass(m.cls, n.cls)
                    and Profile.matches(
                        n.dims,
                        Profile.dims(
                            type(timed.recording.steps[i].op),
                            vars(timed.recording.steps[i].op),
                        ),
                    )
                    for n in entered
                )
            ):
                continue
            at = frozenset(k for k, n in enumerate(named) if n == m)
            for name, exact in timed.recording.steps[i].op.equivalents().items():
                substitution = Substitution(m, name)
                if substitution in substitutions:
                    continue
                substitutions.append(substitution)
                refined = Refinement.EXACT if exact else Refinement.NO_WORSE
                with_graph = profile.copy()
                with_graph.add_substitution(substitution)
                # Onto the steps the profile's substitutions already record,
                # so the graph's own are the steps it alone makes; as the real
                # pass, it substitutes recorded steps only, never another
                # graph's of the same shape.
                alone = Profile()
                alone.add_substitution(substitution)
                recorded = [
                    k for k, step in enumerate(substituted.steps) if id(step.op) in kept
                ]
                try:
                    with set_current_device(device):
                        graph = substituted.substituted(alone, recorded)
                except (NotImplementedError, ValueError):
                    yield Substitute(substitution, at, refined)  # for fit to say
                    continue
                made = [
                    k
                    for k, step in enumerate(graph.steps)
                    if id(step.op) not in running
                ]
                span = made[: len(made) // len(at)]
                # A step its device cannot run has no time a graph could lose
                # to: its graph is proposed as it is too.
                try:
                    with set_current_device(device):
                        timed.recording.steps[i].op.resolved(device)
                    runs = True
                except ValueError:
                    runs = False
                if len(span) == 1 or not runs:
                    yield Substitute(substitution, at, refined)
                if len(span) == 1:
                    continue
                # Run apart, a graph pays a configuration switch a step more
                # than its operator (``CostModel``); composed as one region
                # it pays none: it is proposed as each region over its steps.
                inner = candidates(
                    [dataclasses.replace(timed, recording=timed.recording)],
                    with_graph,
                    device,
                    substitutes=False,
                    designed=designed,
                )
                for edit in inner:
                    if not isinstance(edit, AddEntry) or not isinstance(
                        edit.entry.root, Region
                    ):
                        continue
                    if min(edit.touches) > span[0]:
                        break
                    if edit.touches == frozenset(span):
                        yield Substitute(substitution, at, refined, (edit.entry,))
                inner.close()
        # ---- End of substitutions.
        # A kept fold runs as the operator it folds into, which a build
        # configures (``image_recording`` folds first): a configuration names
        # that operator, over the folded recording, and touches its steps.
        image, image_members = recording, members
        recorded_of = [(i,) for i in range(len(steps))]
        if kept_folds:
            with set_current_device(device):
                image = apply_folds(recording, kept_folds)
            runs = {f.steps[0]: f.steps for f in kept_folds}
            recorded_of = [
                runs.get(i, (i,))
                for i in range(len(steps))
                if i in runs or i not in folded
            ]
            image_members = [
                (
                    members[at[0]]
                    if len(at) == 1
                    else dataclasses.replace(
                        _member(step.op, device, sized, named_shapes), part=step.part
                    )
                )
                for at, step in zip(recorded_of, image.steps, strict=True)
            ]
        piece_of: dict[int, tuple[Region, tuple[int, ...]]] = {}
        design_of: dict[int, tuple] = {}
        for k, entry in enumerate(profile.entries()):
            root = entry.root
            if not isinstance(root, Region):
                continue
            for match in image.occurrences(entry):
                if match == tuple(
                    range(match[0], match[0] + len(match))
                ) and not piece_of.keys() & set(match):
                    piece_of.update({s: (root, match) for s in match})
                    design_of.update({s: ("region", k) for s in match})
        with set_current_device(device):
            try:
                resolved = [step.op.resolved(device) for step in image.steps]
            except ValueError:
                continue  # a step its device cannot run loads in no configuration
            for s, op in enumerate(resolved):
                design_of.setdefault(s, ("array", op.array_key()))
            placed: dict[tuple, int] = {}
            for op in resolved:
                if op.array_key() not in placed:
                    placed[op.array_key()] = design_cores(op)
            cores_of: dict[tuple, int] = {}
            for s, design in design_of.items():
                if design[0] == "region" or design not in cores_of:
                    cores_of[design] = (
                        cores_of.get(design, 0) + placed[resolved[s].array_key()]
                    )
        # By the designs it loads together: its parts, and the step each of
        # their steps is.
        memberships: dict[frozenset, tuple[tuple[Region | Member, ...], list[int]]] = {}
        for s, design in design_of.items():
            if design[0] == "array" and frozenset([design]) not in memberships:
                at = []
                for t in range(len(image.steps)):
                    if design_of[t] == design and all(
                        image_members[t] != image_members[u] for u in at
                    ):
                        at.append(t)
                memberships[frozenset([design])] = (
                    tuple(image_members[t] for t in at),
                    at,
                )
        for lo in range(len(image.steps)):
            for hi in range(lo + 1, min(lo + cores, len(image.steps))):
                if image.crosses_host(lo, hi):
                    break
                if lo in piece_of and piece_of[lo][1][0] < lo:
                    break  # it cuts a region the profile composes
                if hi in piece_of and piece_of[hi][1][-1] > hi:
                    continue
                parts: list[Region | Member] = []
                at = []
                s = lo
                while s <= hi:
                    if s in piece_of:
                        root, match = piece_of[s]
                        parts.append(root)
                        at += match
                        s = match[-1] + 1
                        continue
                    if image_members[s] not in parts:
                        parts.append(image_members[s])
                        at.append(s)
                    s += 1
                designs = frozenset(design_of[t] for t in at)
                if len(designs) > 1:
                    memberships.setdefault(designs, (tuple(parts), at))
        # Two kept configurations of designs no other names, in one scope,
        # as one: a group past any one window, in place of both.
        merging: dict[frozenset, tuple[Entry, Entry]] = {}
        kept = []
        for e in profile.entries():
            if isinstance(e.root, Configuration) and e.root.by_shape:
                found = image.occurrences(e)
                if found:
                    kept.append((e, e.root.present(image.runs(e)), found[0]))
        for (first, ones, there), (second, others, here) in itertools.combinations(
            kept, 2
        ):
            if first.scope != second.scope or any(
                m.cls is n.cls and m.dims == n.dims
                for m in ones.steps()
                for n in others.steps()
            ):
                continue
            at = [*there, *here]
            designs = frozenset(design_of[t] for t in at)
            memberships[designs] = ((*ones.parts, *others.parts), at)
            merging[designs] = (first, second)
        model = CostModel.load(device.name)
        if model is None:
            model = CostModel()
        offers: list[tuple[float, Configuration, frozenset[int], tuple[Entry, ...]]] = (
            []
        )
        for designs, (parts, at) in memberships.items():
            configuration = Configuration(parts)
            width = (
                max(vars(resolved[s]).get("num_aie_columns") or 0 for s in at)
                if len(designs) > 1
                else 0
            )
            resolves = True
            while resolves:
                together: dict[tuple, int] = {}
                with set_current_device(device):
                    for s, m in zip(at, configuration.steps()):
                        try:
                            given = m.uncoded_tunables()
                            op = (
                                image.steps[s]
                                .op._with_tunables(**given)
                                .resolved(device)
                                if given
                                else resolved[s]
                            )
                        # A member the profile's region holds at tunables its
                        # step does not resolve at: fit refuses the region, so
                        # nothing loads it.
                        except ValueError:
                            resolves = False
                            break
                        if op.array_key() not in placed:
                            placed[op.array_key()] = design_cores(op)
                        together[design_of[s]] = placed[op.array_key()] + (
                            together.get(design_of[s], 0)
                            if design_of[s][0] == "region"
                            else 0
                        )
                if not resolves or sum(together.values()) <= cores or width <= 1:
                    break
                width -= 1
                try:
                    with set_current_device(device):
                        narrow = narrowed(
                            Configuration(parts, columns=width), tuple(at), image
                        )
                except NotImplementedError:
                    break  # a step declares no column count
                configuration = dataclasses.replace(narrow, columns=None)
            if not resolves:
                continue
            predicted = []
            for merged in (frozenset(), designs):
                group = {d: merged if d in merged else d for d in cores_of}
                order = [group[design_of[s]] for s in range(len(image.steps))]
                into = [b for a, b in zip([None, *order], order) if a != b]
                predicted.append(
                    model.predict(
                        {
                            "switches": len(into),
                            "switch_cores": sum(
                                sum(together.values()) if g == merged else cores_of[g]
                                for g in into
                            ),
                            "packed_steps": sum(
                                group[design_of[s]] == merged
                                for s in range(len(image.steps))
                                if len(merged) > 1
                            ),
                        }
                    )
                )
            touches = frozenset(
                r
                for s in range(len(image.steps))
                if design_of[s] in designs
                for r in recorded_of[s]
            )
            replaced = merging.get(designs, ())
            offers.append(
                (predicted[0] - predicted[1], configuration, touches, replaced)
            )
        for _, configuration, touches, replaced in sorted(offers, key=lambda o: -o[0]):
            entry = Entry(configuration, replaced[0].scope if replaced else Scope())
            key = repr((entry, replaced) if replaced else entry)
            if key not in proposed:
                proposed.add(key)
                yield AddEntry(entry, touches, replaces=replaced)
        # ---------------------------------------------------------- region shape
        # Independent regions run at once, each a region nested in one
        # (#18's partial order): two steps no path joins, as many steps apart
        # as the array has cores, and each window's parts no path joins.
        succeeding: dict[int, set[int]] = {}
        for i, j in dependences:
            succeeding.setdefault(i, set()).add(j)
        reach: list[set[int]] = [set() for _ in steps]
        for i in reversed(range(len(steps))):
            for j in succeeding.get(i, ()):
                reach[i] |= reach[j] | {j}
        nests: list[tuple[list[list[int]], frozenset[int]]] = []
        for lo in range(len(steps)):
            for hi in range(lo + 1, min(lo + cores, len(steps))):
                if recording.crosses_host(lo, hi):
                    break
                if hi not in reach[lo]:
                    nests.append(([[lo], [hi]], frozenset((lo, hi))))
        for lo in range(len(steps)):
            parts: list[list[int]] = [[lo]]
            for hi in range(lo + 1, min(lo + cores, len(steps))):
                if recording.crosses_host(lo, hi):
                    break
                joined = [p for p in parts if any(hi in reach[s] for s in p)]
                parts = [p for p in parts if p not in joined]
                parts.append(sorted({hi, *(s for p in joined for s in p)}))
                parts.sort()
                if len(parts) > 1 and any(len(p) > 1 for p in parts):
                    nests.append(
                        ([list(p) for p in parts], frozenset(range(lo, hi + 1)))
                    )
        for parts, touches in nests:
            if touches & folded:
                continue
            entry = Entry(
                Region(
                    tuple(
                        Region(
                            tuple(members[s] for s in part),
                            tuple(
                                sorted(
                                    (
                                        Edge(
                                            part.index(p),
                                            out,
                                            part.index(c),
                                            into,
                                            kind=kind,
                                        )
                                        for (p, out, c, into), kind in kinds.items()
                                        if kind is not None
                                        and p < c
                                        and {p, c} <= set(part)
                                    ),
                                    key=lambda e: (
                                        e.producer,
                                        e.consumer,
                                        e.output,
                                        e.input,
                                    ),
                                )
                            ),
                        )
                        for part in parts
                    )
                )
            )
            if repr(entry) not in proposed:
                proposed.add(repr(entry))
                yield AddEntry(entry, touches)
        # Fission (#18): each shape's step split in halves run at once, along
        # a dimension every buffer it sizes leads with past its batches, every
        # output among them, its reference computing the halves apart as
        # together (its rows), exact, or along one no output takes in a
        # contraction finishing nothing (a sum), held no worse; no coded
        # operand split.
        for s, step in enumerate(steps):
            op = step.op
            # A gather is all DMA, its feeds already spread over shim pairs.
            if step.part is not None or step.gather is not None:
                continue
            for name, p in op.declaration.params.items():
                value = vars(op)[name]
                if (
                    p.tunable
                    or p.derive is not None
                    or not isinstance(value, int)
                    or isinstance(value, bool)
                    or value < 2
                    or value % 2
                ):
                    continue
                axes = {b.name: axis_of(b.dims, name, op) for b in op.buffers}
                # A buffer's rows lead it past its batches.
                lead = {b.name: b.batch_axes for b in op.buffers}
                outputs = [b.name for b in op.buffers if b.drains]
                # Every output led by it (each part writes its own share), or
                # none sized by it in a contraction finishing nothing (a sum).
                rows = all(a is None or a == lead[n] for n, a in axes.items()) and all(
                    axes[b] == lead[b] for b in outputs
                )
                summed = (
                    "output_dtype" in op.declaration.params
                    and not ("finish" in op.declaration.params and vars(op)["finish"])
                    and any(a is not None for a in axes.values())
                    and all(axes[b] is None for b in outputs)
                )
                coded = any(b.coded and axes[b.name] is not None for b in op.buffers)
                if not rows and not summed or coded:
                    continue
                half = value // 2
                if not summed:
                    with set_current_device(device):
                        apart = rows_apart(op, name, [(0, half), (half, value)])
                    if apart is not None:
                        continue
                # A half, its partial sums in float32, resolves on the device.
                partial = (
                    {"output_dtype": np.float32}
                    if summed and "output_dtype" in op.declaration.params
                    else {}
                )
                try:
                    with set_current_device(device):
                        op.replace(**{name: half}, **partial).resolved(device)
                except ValueError as e:  # no operator, or none resolving here
                    logger.info("%s in halves of %s: %s", type(op).__name__, name, e)
                    continue
                entry = Entry(
                    Region(
                        tuple(
                            dataclasses.replace(members[s], part=(name, lo, lo + half))
                            for lo in (0, half)
                        )
                    )
                )
                if repr(entry) not in proposed:
                    proposed.add(repr(entry))
                    yield AddEntry(
                        entry,
                        frozenset(i for i, m in enumerate(members) if m == members[s]),
                        Refinement.NO_WORSE if summed else Refinement.EXACT,
                    )
        # Inflows: each buffer two or more steps read whole through one
        # input each, read once (``Region.shared_reads``): its readers no path
        # joins, as many as the array has cores, as one region run at once;
        # and the window from its first reader to its last, its edges with
        # it, where no step of it writes the buffer. A reader whose lanes do
        # not meet the first's as they are (lanes, objects, host order) reads
        # it restaged.
        for root, reading in readers.items():
            through: dict[int, tuple[str, tuple, tuple]] = {}
            for s in dict.fromkeys(r for r in reading if r >= 0 and r not in folded):
                named = [
                    (b.name, ref)
                    for b, ref in zip(steps[s].op.buffers, steps[s].refs())
                    if b.fills and ref.root == root
                ]
                if len(named) != 1 or named[0][1].nbytes is not None:
                    continue
                (name, _), member = named[0], members[s]
                lone = Region((member,), inflows=(Inflow(root, 0, name),))
                with set_current_device(device):
                    try:
                        op = steps[s].op._with_tunables(**lone.step_tunables()[0])
                    except ValueError:  # its operator refuses the flag here
                        continue
                    (b,) = [
                        b
                        for b in OperatorDesign(op.resolved(device)).op.buffers
                        if b.name == name
                    ]
                    if not b.streamed:
                        continue
                    # One its own sequence moves, in no declared order, waits.
                    try:
                        taps = tuple(str(tap) for _, tap, _, _ in b.transfers(device))
                    except (Undescribed, ValueError):
                        continue
                    through[s] = (
                        name,
                        (b.elements, bfp.dtype_name(b.dtype)),
                        (b.lanes, b.obj_type, taps),
                    )
            together: list[int] = []
            for s in through:
                if together and (
                    len(together) == cores
                    or s - together[0] >= cores
                    or through[s][1] != through[together[0]][1]
                    or any(s in reach[t] for t in together)
                ):
                    continue
                together.append(s)
            spans: list[tuple[list[int], tuple[Edge, ...]]] = []
            if len(together) > 1 and recording.gatherable(together):
                spans.append((together, ()))
            # Readers a path joins: the window from the first to the last,
            # with its own edges, the buffer written nowhere in it.
            first = min(through, default=0)
            window = [
                s
                for s in through
                if s - first < cores and through[s][1] == through[first][1]
            ]
            if (
                len(window) > 1
                and any(t in reach[r] for r in window for t in window)
                and not recording.crosses_host(window[0], window[-1])
                and not any(
                    root in steps[t].roots()[1]
                    for t in range(window[0], window[-1] + 1)
                )
            ):
                lo, hi = window[0], window[-1]
                spans.append(
                    (
                        list(range(lo, hi + 1)),
                        tuple(
                            sorted(
                                (
                                    Edge(p - lo, out, c - lo, into, kind=kind)
                                    for (p, out, c, into), kind in kinds.items()
                                    if kind is not None and lo <= p < c <= hi
                                ),
                                key=lambda e: (
                                    e.producer,
                                    e.consumer,
                                    e.output,
                                    e.input,
                                ),
                            )
                        ),
                    )
                )
            for at, edges in spans:
                read = [t for t in at if t in together or t in window]
                lanes = through[read[0]][2]
                entry = Entry(
                    Region(
                        tuple(members[t] for t in at),
                        edges,
                        tuple(
                            Inflow(
                                root,
                                k,
                                through[t][0],
                                (
                                    EdgeKind.STREAM
                                    if through[t][2] == lanes
                                    else EdgeKind.STAGED
                                ),
                            )
                            for k, t in enumerate(at)
                            if t in read
                        ),
                    )
                )
                if repr(entry) not in proposed:
                    proposed.add(repr(entry))
                    yield AddEntry(entry, frozenset(at))
    split: set[tuple[Version, tuple[str, ...], tuple[int, ...]]] = set()
    proposed_splits = 0
    for timed in calls:
        recording = timed.recording
        varied = {
            n
            for v in profile.for_version(recording.version).variants()
            for n in v.values
        }
        # Each value's span, and the powers of two a split changed a design at.
        spans: dict[str, tuple[int, int]] = {}
        points: dict[str, list[int]] = {}
        # The call re-recorded at each capacity, by the values bounded below
        # their tops: each capacity recorded once.
        sized_at: dict[tuple[tuple[str, int], ...], Recording] = {(): recording}
        for value in recording.values:
            span = recording.value_range(value.name)
            if value.name in varied or span is None:
                continue
            lo, top = span
            spans[value.name] = span
            # Three times a power of two where a point lies above the next
            # power of two and within it, its design a quarter smaller there.
            at = [v[value.name] for _, v in timed.timed_points() if value.name in v]
            grid = sorted(
                {1 << k for k in range(top.bit_length())}
                | {
                    3 << k
                    for k in range(top.bit_length())
                    if any(2 << k < v <= 3 << k for v in at)
                }
            )
            for b in grid:
                key = (recording.version, (value.name,), (b,))
                if not lo <= b < top or key in split:
                    continue
                split.add(key)
                try:
                    with set_current_device(device):
                        small = recording.at_capacity({value.name: b})
                except (NotImplementedError, Unschedulable):
                    continue
                sized_at[((value.name, b),)] = small
                changed = [
                    i
                    for i, (a, c) in enumerate(
                        zip(recording.steps, small.steps, strict=True)
                    )
                    if a.op.design_key() != c.op.design_key()
                ]
                if not changed:
                    continue
                if b & (b - 1) == 0:
                    points.setdefault(value.name, []).append(b)
                ops = [r.steps[changed[0]].op for r in (small, recording)]
                ranges = tuple(
                    (
                        ((low, high),),
                        Entry(Member(type(op), Profile.dims(type(op), vars(op)))),
                    )
                    for (low, high), op in zip(
                        ((lo, b), (b + 1, top)), ops, strict=True
                    )
                )
                proposed_splits += 1
                yield AddVariants(
                    Variants(values=(value.name,), ranges=ranges), frozenset(changed)
                )
        # Two values at once, where the call's timed points vary both: each
        # split at a power of two its own split changed a design at with
        # timed points on both sides, so each side serves some. Four boxes,
        # each its capacity's design; a box at a value's top is that value's
        # split alone (or the call itself), recorded once.
        timed_at = timed.timed_points()
        served: dict[str, list[int]] = {}
        for name, at in points.items():
            weighed = [(w, v.get(name, spans[name][1])) for w, v in timed_at]
            total = sum(w for w, _ in weighed)
            # The splits nearest halving the call's timed weight, which a
            # design per side serves most evenly.
            below = {b: sum(w for w, v in weighed if v <= b) for b in at}
            served[name] = sorted(
                (b for b in at if 0 < below[b] < total),
                key=lambda b: abs(2 * below[b] - total),
            )[:JOINT_SPLITS]
        for (first, (lo_a, top_a)), (second, (lo_b, top_b)) in itertools.combinations(
            [(n, spans[n]) for n in served if served[n]], 2
        ):
            for at_a, at_b in itertools.product(served[first], served[second]):
                key = (recording.version, (first, second), (at_a, at_b))
                if key in split:
                    continue
                split.add(key)
                boxes = [
                    (box_a, box_b)
                    for box_a in ((lo_a, at_a), (at_a + 1, top_a))
                    for box_b in ((lo_b, at_b), (at_b + 1, top_b))
                ]
                sized = []
                try:
                    for box_a, box_b in boxes:
                        bounds = tuple(
                            (name, hi)
                            for name, hi, top in (
                                (first, box_a[1], top_a),
                                (second, box_b[1], top_b),
                            )
                            if hi < top
                        )
                        if bounds not in sized_at:
                            with set_current_device(device):
                                sized_at[bounds] = recording.at_capacity(dict(bounds))
                        sized.append(sized_at[bounds])
                except (NotImplementedError, Unschedulable):
                    continue
                changed = sorted(
                    {
                        i
                        for r in sized
                        for i, (a, c) in enumerate(
                            zip(recording.steps, r.steps, strict=True)
                        )
                        if a.op.design_key() != c.op.design_key()
                    }
                )
                if not changed:
                    continue
                ops = [r.steps[changed[0]].op for r in sized]
                ranges = tuple(
                    (box, Entry(Member(type(op), Profile.dims(type(op), vars(op)))))
                    for box, op in zip(boxes, ops, strict=True)
                )
                proposed_splits += 1
                yield AddVariants(
                    Variants(values=(first, second), ranges=ranges),
                    frozenset(changed),
                )
    logger.info("candidates: %d splits of a per-call value", proposed_splits)
    yield from _state_layouts(calls, profile, device)
    versions = [t.recording.version for t in calls]
    for timed in calls:
        version = timed.recording.version
        held = [s for s in profile.schedules() if s.version == version]
        schedule = held[0] if held else Schedule(version)
        doublings = [1 << k for k in range(SCHEDULE_DOUBLINGS + 1)]
        for name, values in (
            ("calls_per_command", doublings),
            ("calls_overlapped", range(schedule.calls_per_command)),
            ("commands_in_flight", doublings),
            ("size", [None, *(f"merged_{k}x" for k in doublings[1:])]),
            (
                "interleave_with",
                [(), *((v,) for v in dict.fromkeys(versions) if v != version)],
            ),
            (
                "packaging",
                [
                    None,
                    "xclbin",
                    *(["full_elf"] if device.can_dispatch_full_elf else []),
                ],
            ),
        ):
            for value in values:
                if (
                    value == vars(schedule)[name]
                    or repr((version, name, value)) in planned
                ):
                    continue
                planned.add(repr((version, name, value)))
                yield ScheduleVersion(
                    version, name, value, frozenset(range(len(timed.recording.steps)))
                )
    # ---------------------------------------------------------- region shape
    # A schedule's recomputed steps and its order (#18): each step that reads
    # only what no step writes (nor a host step after it), read whole by a
    # later step, run again where it is read; and each two parts of different
    # entries no path joins nor a host step parts, the later run first. A step
    # recomputed is named by its first output; a part, by the steps it runs.
    for recording, rerun in as_run:
        version = recording.version
        held = [s for s in profile.schedules() if s.version == version]
        schedule = held[0] if held else Schedule(version)
        every = frozenset(range(len(recording.steps)))
        readers, writers = recording.users()
        for s, step in enumerate(recording.steps):
            reads, writes = step.roots()
            later = {r for root in writes for r in readers.get(root, []) if r > s}
            if (
                set(writes) & set(schedule.recompute)
                or not later
                or set(writes) & recording.held
                or any(set(writers.get(root, [])) - {-1} for root in reads)
                or any(
                    h.at > s and w.ref().root in reads
                    for h in recording.host
                    for w in h.writes
                )
                or any(h.ref().nbytes is not None for h in step.outputs)
                or any(
                    h.ref().root in writes and h.ref().nbytes is not None
                    for r in later
                    for h in recording.steps[r].slots
                )
            ):
                continue
            value = tuple(sorted((*schedule.recompute, step.outputs[0].ref().root)))
            if repr((version, "recompute", value)) not in planned:
                planned.add(repr((version, "recompute", value)))
                yield ScheduleVersion(version, "recompute", value, every)
        parts = rerun.parts(profile)
        if len(parts) < 2:
            continue
        succeeding: dict[int, set[int]] = {}
        for i, j in rerun.dependences():
            succeeding.setdefault(i, set()).add(j)
        reach: list[set[int]] = [set() for _ in rerun.steps]
        for i in reversed(range(len(rerun.steps))):
            for j in succeeding.get(i, ()):
                reach[i] |= reach[j] | {j}
        for a, (k, first) in enumerate(parts):
            for b, (n, second) in enumerate(parts):
                if (
                    k == n
                    or min(first) >= min(second)
                    or rerun.crosses_host(min(first), max(second))
                    or any(set(second) & reach[i] for i in first)
                    or any(set(first) & reach[j] for j in second)
                ):
                    continue
                value = (*schedule.order, (b, a))
                if repr((version, "order", value)) not in planned:
                    planned.add(repr((version, "order", value)))
                    yield ScheduleVersion(version, "order", value, every)
    yield from _chosen(calls, profile, device, as_run, designed, shares)


def balanced(
    region: Region,
    recording: Recording,
    match: Sequence[int],
    domains: Sequence[Sequence[int]],
    recorded: Sequence[int | None],
    pairs: frozenset[tuple[int, int]],
    cores: int,
    device: Device,
    values: Mapping[str, int],
    designed: Designs,
    mixed: Mapping[int, float] | None,
    alone_at: dict[tuple[str, int], Fraction | None],
) -> Region | None:
    """Return ``region`` with each member at the width that balances its stages, each consumer a fold admits sharing its producer's worker where that costs no period, and each edge at its knee; None where that is no faster than its steps apart and every one-width variant.

    Each member's period alone at each width (``alone_at``, by member and
    width, filled once a call: each layer's step of one shape is one
    analysis) is its stage's. From every member at its
    narrowest width, the slowest stage widens one width at a time while the
    members' cores fit the array and its period falls (a stage past its DDR
    plateau stays). A fold's consumer then shares its producer's worker,
    taking no core of its own, where the two stages' periods summed stay
    within the slowest. The region at those widths, its stream edges
    staged where the lanes no longer meet (``rekinded``), is analysed whole:
    its period must beat the slowest stage of each one-width variant whose
    cores fit and the sum of the steps' own periods as recorded, and each
    edge takes the analysis's knee depth.

    Args:
        region: The window's region, its members as recorded.
        recording: The recording its steps are of.
        match: Its steps, in recorded order.
        domains: Each member's widths, ascending.
        recorded: Each member's width as recorded.
        pairs: The fold-admitted (producer, consumer) pairs, by member.
        cores: The array's cores.
        device: The device.
        values: The call's per-call values.
        designed: Each member design built alone once.
        mixed: The device's DDR rates (``Ceiling.mixed``), None unmeasured.
        alone_at: Each member's period alone at each width, by its repr and width,
            filled as analysed; None where the analysis does not price it.
    """
    members = region.parts
    if not all(isinstance(m, Member) for m in members) or not all(domains):
        return None
    ops = [recording.steps[s].op for s in match]
    stage: dict[tuple[int, int], Fraction] = {}
    taking: dict[tuple[int, int], int] = {}
    for i, widths in enumerate(domains):
        for width in widths:
            key = (repr(members[i]), width)
            if key not in alone_at:
                alone = dataclasses.replace(
                    members[i], tunables={"num_aie_columns": width}
                )
                try:
                    with set_current_device(device):
                        alone_at[key] = (
                            Derivation(
                                Region((alone,), ()),
                                recording,
                                device,
                                values,
                                mixed,
                                (match[i],),
                                designs=designed,
                            )
                            .analysis()
                            .period
                        )
                except (NotImplementedError, Unresolvable, Unschedulable, ValueError):
                    alone_at[key] = None
            if alone_at[key] is None:
                return None  # a stage the analysis does not price
            stage[(i, width)] = alone_at[key]
            with set_current_device(device):
                taking[(i, width)] = designed.cores(
                    ops[i]._with_tunables(num_aie_columns=width).resolved(device),
                    device,
                )
    n = len(members)
    widths = [domain[0] for domain in domains]
    while True:
        slowest = max(range(n), key=lambda i: stage[(i, widths[i])])
        wider = [w for w in domains[slowest] if w > widths[slowest]]
        if not wider:
            break
        trial = [*widths[:slowest], wider[0], *widths[slowest + 1 :]]
        if (
            sum(taking[(i, w)] for i, w in enumerate(trial)) > cores
            or stage[(slowest, wider[0])] >= stage[(slowest, widths[slowest])]
        ):
            break
        widths = trial
    if sum(taking[(i, w)] for i, w in enumerate(widths)) > cores:
        return None
    period = max(stage[(i, w)] for i, w in enumerate(widths))
    # A fold's consumer on its producer's worker, at its width, where both
    # stages run in turn within the slowest.
    workers = []
    for p, c in sorted(pairs):
        if (
            widths[p] in domains[c]
            and stage[(p, widths[p])] + stage[(c, widths[p])] <= period
            and not any({p, c} & set(w) for w in workers)
        ):
            widths[c] = widths[p]
            workers.append((p, c))
    uniform = [
        max(stage[(i, w)] for i in range(n))
        for w in set.intersection(*(set(d) for d in domains))
        if sum(taking[(i, w)] for i in range(n)) <= cores
    ]
    apart = sum(stage[(i, w)] for i, w in enumerate(recorded) if (i, w) in stage)
    if len(set(widths)) == 1 and not workers:
        return None  # a one-width variant, proposed as it is
    parts = tuple(
        dataclasses.replace(m, tunables={"num_aie_columns": w})
        for m, w in zip(members, widths)
    )
    edges = rekinded(region.edges, parts, range(n), recording, device, values, designed)
    if edges is None:
        return None
    shaped = Region(parts, edges, workers=tuple(workers))
    try:
        with set_current_device(device):
            analysis = Derivation(
                shaped, recording, device, values, mixed, match, designs=designed
            ).analysis()
            whole = analysis.period
            knees = analysis.knee_depth
    except (NotImplementedError, Unresolvable, Unschedulable, ValueError):
        return None
    if whole >= min(uniform, default=whole + 1) or (
        None not in recorded and whole >= apart
    ):
        return None
    return dataclasses.replace(
        shaped,
        edges=tuple(dataclasses.replace(e, depth=knees.get(e, e.depth)) for e in edges),
    )


def rekinded(
    edges: Sequence[Edge],
    parts: Sequence[Member],
    moved: Collection[int],
    recording: Recording,
    device: Device,
    values: Mapping[str, int],
    designed: Designs,
) -> tuple[Edge, ...] | None:
    """Return ``edges`` with each stream edge touching a member of ``moved`` staged where its lanes no longer meet as they are at ``parts``' tunables; None where such a pair does not balance.

    A pair the dataflow analysis does not model is staged, as ``candidates``
    stages it.

    Args:
        edges: A region's edges, by member index.
        parts: Its members, at the tunables the edges are kinded at.
        moved: The members whose tunables changed.
        recording: The recording the region's steps are of.
        device: The device.
        values: The call's per-call values.
        designed: Each member design built alone once.
    """
    out: list[Edge] = []
    for e in edges:
        kind: EdgeKind | None = e.kind
        if (
            e.kind is EdgeKind.STREAM
            and {e.producer, e.consumer} & set(moved)
            and not e.across_calls
        ):
            loop = e.producer == e.consumer
            pair = Edge(0, e.output, int(not loop), e.input)
            try:
                pair_of = Derivation(
                    Region(
                        (
                            (parts[e.producer],)
                            if loop
                            else (parts[e.producer], parts[e.consumer])
                        ),
                        (pair,),
                    ),
                    recording,
                    device,
                    values,
                    designs=designed,
                )
                shape = pair_of.analysis().hand_off[pair]
            except NotImplementedError:
                kind = EdgeKind.STAGED
            except (Unresolvable, Unschedulable):
                kind = None
            else:
                if shape not in (
                    HandOff.EQUAL,
                    HandOff.BROADCAST,
                ) or pair_of.obj_elements[0].get(e.output) != pair_of.obj_elements[
                    int(not loop)
                ].get(
                    e.input
                ):
                    kind = EdgeKind.STAGED
        if kind is None:
            return None
        out.append(dataclasses.replace(e, kind=kind))
    return tuple(out)


def _member(
    op: Operator,
    device: Device,
    sized: Mapping[Hashable, frozenset[str]],
    shapes: Sequence[tuple[type, dict[str, Any]]],
) -> Member:
    """Return the member naming ``op``'s step: its shape (``Profile.dims``), less the dimensions a host sizes where those still name it alone.

    ``sized`` holds those by its resolved operator's class and dims, as
    ``Timed.varying`` does (a model's context, fitted to the host); left
    out, an entry matches the step at any context. They stay where the rest
    would match another of ``shapes``, every step's class and dims.
    """
    dims = Profile.dims(type(op), vars(op))
    if not sized:
        return Member(type(op), dims)
    try:
        with set_current_device(device):
            resolved = op.resolved(device)
    except ValueError:  # its device cannot run it
        resolved = op
    names = sized.get(
        (type(resolved), tuple(Profile.dims(type(resolved), vars(resolved)).items())),
        frozenset(),
    )
    kept = {n: v for n, v in dims.items() if n not in names}
    if names and not any(
        issubclass(cls, type(op))
        and not Profile.matches(dims, other)
        and Profile.matches(kept, other)
        for cls, other in shapes
    ):
        dims = kept
    return Member(type(op), dims)


def _shape_settings(
    steps: Sequence[Any],
    members: Sequence[Member],
    folded: set[int],
    hold: frozenset[type],
    device: Device,
    profile: Profile,
    sized: Mapping[Hashable, frozenset[str]],
    entry_ops: Sequence[Operator],
    proposed: set[str],
    shares: Mapping[Hashable, float] | None = None,
) -> Iterator[SetTunables]:
    """Yield each shape's settings in ``steps`` as shape entries (``SetTunables``), as ``candidates`` does, ``proposed`` read and added to.

    The shapes in recorded order, or costliest first by ``shares`` (by
    ``autotune.Shape.key``); a shape a kept fold takes (``folded``) or of a
    class ``hold`` names is left as it is.
    """
    shapes: dict[int, list[int]] = {}
    for i, m in enumerate(members):
        first = next(k for k in range(i + 1) if members[k] == m)
        shapes.setdefault(first, []).append(i)
    order = list(shapes.items())
    if shares is not None:
        order.sort(key=lambda item: -shares.get(Shape(steps[item[0]].op).key, 0.0))
    for first, at in order:
        recorded = steps[first].op
        if set(at) <= folded or isinstance(recorded, tuple(hold)):
            continue
        # Coding is a recording's, decided before the search: held.
        with set_current_device(device):
            try:
                found = settings(
                    recorded, device, frozenset(coding_tunables(type(recorded)))
                )
                resolved = recorded.resolved(device)
            except ValueError:
                found = []  # its device cannot run it at any setting
        if not found:
            continue
        shape = Shape(recorded)
        dims = shape.entry(
            [
                matched
                for cls, matched, _, _ in profile
                if issubclass(shape.cls, cls) and Profile.matches(matched, shape.dims)
            ],
            sized.get(
                (
                    type(resolved),
                    tuple(Profile.dims(type(resolved), vars(resolved)).items()),
                ),
                frozenset(),
            ),
            entry_ops,
        )
        for setting in found:
            if not setting or repr((shape.cls, dims, setting)) in proposed:
                continue
            proposed.add(repr((shape.cls, dims, setting)))
            moved = [n for n, v in setting.items() if vars(recorded)[n] != v]
            yield SetTunables(
                shape.cls,
                dims,
                setting,
                frozenset(at),
                dataclasses.replace(members[first], tunables=setting),
                (
                    Refinement.NO_WORSE
                    if any(
                        refinement(type(recorded), n) is Refinement.NO_WORSE
                        for n in moved
                    )
                    else Refinement.EXACT
                ),
            )


def _host_lanes(
    region: Region, match: Sequence[int], recording: Recording, device: Device
) -> list[tuple[str, int, int]]:
    """Return each host transfer lane of ``region``'s steps at ``match``: its operand, its bytes a call and its objects' bytes.

    An operand an edge or an inflow feeds, or an output an edge carries,
    moves on chip, not to or from the host.
    """
    wired, fed_by = region.wiring()
    fed = {(c, e.input) for e, _, c in wired} | {(c, i.input) for i, c in fed_by}
    sent = {(p, e.output) for e, p, _ in wired}
    lanes = []
    with set_current_device(device):
        for k, (s, given) in enumerate(zip(match, region.step_tunables())):
            op = recording.steps[s].op
            op = (op._with_tunables(**given) if given else op).resolved(device)
            for operand in op.buffers:
                if not operand.streamed or {(k, operand.name)} & (fed | sent):
                    continue
                each = operand.nbytes // operand.lanes
                obj = operand.nbytes * math.prod(operand.obj_shape) // operand.elements
                name = f"{type(op).__name__}.{operand.name} (step {k})"
                lanes += [(name, each, obj)] * operand.lanes
    return lanes


# Each laid-out design composed alone, by design key: what refuses or waits
# (``DescriptorRefused``, ``NotImplementedError``), or None where it composes.
_LAID_COMPOSED: dict[Hashable, tuple[bool, str] | None] = {}


def _state_layouts(
    calls: Sequence[Timed], profile: Profile, device: Device
) -> Iterator[LayOutState]:
    """Yield each persistent buffer laid out each other way that reorders it, where every step's walk of it builds (``Recording.laid``).

    Positions then elements, or elements then positions, untiled or its
    inner axis cut in runs of each object size a step reading or writing it
    moves, where they divide it, and the runs it keeps in order are whole
    4-byte words. Each layout is yielded once, from the first call whose
    steps touch the buffer.
    """
    offered: set[StateLayout] = set()
    for timed in calls:
        recording = profile.tuned(timed.recording)
        steps = recording.steps
        readers, writers = recording.users()
        # The layouts this call's version takes.
        held_layouts = {
            layout.buffer: layout
            for layout in profile.for_version(recording.version).state_layouts()
        }
        for _, h in recording.states.values():
            touching = sorted(
                {*readers.get(h.name, []), *writers.get(h.name, [])} - {-1}
            )
            with set_current_device(device):
                tokens = {
                    math.prod(operand.obj_shape)
                    for s in touching
                    for ref, operand in zip(
                        steps[s].refs(), steps[s].op.resolved(device).buffers
                    )
                    if ref.root == h.name and operand.streamed
                }
            for order in (("position", "element"), ("element", "position")):
                for tile in (None, *((t,) for t in sorted(tokens))):
                    layout = StateLayout(h.name, order, tile)
                    try:
                        kept = layout.kept(h.shape)
                    except ValueError:
                        continue  # the tile does not divide the axis it cuts
                    if (
                        kept
                        or (layout.run(h.shape) * bfp.itemsize(h.dtype)) % 4
                        or layout == held_layouts.get(h.name)
                        or layout in offered
                    ):
                        continue
                    if _laid_fit(recording, layout, device) is not None:
                        continue  # a step walks it as it does not build
                    offered.add(layout)
                    yield LayOutState(layout, frozenset(touching))


def _laid_fit(
    recording: Recording, layout: StateLayout, device: Device
) -> Fit | str | None:
    """Return ``recording`` laid out so as its build composes it: a ``Fit`` refusing it, why it waits, or None.

    Applied (``Recording.laid``), each design walking the state composed
    alone, its sequence issued as the build issues it, once a process
    (``_LAID_COMPOSED``): a walk no descriptor takes refuses it (the build's
    ``DescriptorRefused``), one not built yet waits.
    """
    try:
        with set_current_device(device):
            laid = recording.laid([layout])
    except NotImplementedError as e:
        return str(e)
    designs = {step.op.design_key(): step.op for step in laid.steps if step.op.relaid}
    for key, op in designs.items():
        if key not in _LAID_COMPOSED:
            try:
                with set_current_device(device):
                    BuiltArray(OperatorDesign(op)).program().resolve_program()
                _LAID_COMPOSED[key] = None
            except NotImplementedError as e:
                _LAID_COMPOSED[key] = (False, str(e))
            except DescriptorRefused as e:
                _LAID_COMPOSED[key] = (True, str(e))
        found = _LAID_COMPOSED[key]
        if found is not None:
            refused, why = found
            return Fit(False, "counts", why) if refused else why
    return None


def _chosen(
    calls: Sequence[Timed],
    profile: Profile,
    device: Device,
    as_run: Sequence[tuple[Recording, Recording]],
    designed: Designs | None = None,
    shares: Mapping[Hashable, float] | None = None,
) -> Iterator[Edit]:
    """Yield the edits of what ``profile`` holds beyond its regions' edges and plans, and of its choices beside its entries, as ``candidates`` orders them last.

    For each entry a call's recording runs, on its steps as the schedule
    runs them again and splits them (``as_run``, as ``candidates``
    proposes over them): its root at each other scope
    (``AddEntry`` in its place): every run, the call's version, the first
    and the last of several runs (a region or configuration of several
    steps: a shape's tunables apply to every run), and the attached part
    (``attached_part``). A configuration's each other teardown, switch (by
    its changed cores where it is torn down, else a firmware reload, or
    none) and partial width (a power of two below the
    device's columns, or none), and each
    buffer its steps only read, at least twice a command (a weight once a
    call), kept on chip where each step reading it reads it alone on its
    lanes (``kept_on_chip``) (``ConfigureEntries``); and with each later
    configuration independent of it, running at once under an id neither
    uses. A region
    of several steps, each member at each other column count its domain
    holds, the others as they are, each stream edge of it staged where the
    lanes no longer meet as they are (``AddEntry`` in its place), but where
    the dataflow analysis prices both at a call, one it says runs no faster
    there (a tie too: timed alone, it never gains). Its runtime plan's each
    transfer size, a power of two from its largest object to below its
    largest host lane, where the lanes of at most one operand fill a
    channel's queue (none in one step's own sequence), and each burst length
    the target model lists (its longest too, which names what None leaves to
    mlir-aie) (``PlanRegion``).

    Beside the entries, each per-call value bound each other way it builds
    (``BindValue``): at run time; per range where the profile's variants
    range over it; and at compile time where it takes at most
    COMPILE_VALUES values, with a design per value (its variants: each
    value's range named by the first step whose design a value changes, as
    it is at that value's capacity).
    """
    if designed is None:
        designed = Designs()
    model = get_target_model(device.resolve())
    queue = model.get_dma_task_queue_depth()
    part = attached_part()
    # Read once a region is priced: it asks the NPU for its power mode.
    ceiling: Ceiling | None = None
    looked = False
    entries = profile.entries()
    offered: list[tuple] = []
    # Its entries are matched on the steps fit matches them on (``candidates``'
    # ``as_run``, each step as its shape's entries tune it); its values and
    # states on each call as recorded, so tuned.
    for timed, (_, recording) in zip(calls, as_run, strict=True):
        steps = recording.steps
        readers, writers = recording.users()
        # Each retile, by its member's share of the calls' time where given.
        retiles: list[tuple[float, Retile]] = []
        # Each step's later readers of what it writes, root by root.
        after: list[set[int]] = [set() for _ in steps]
        for root, ws in writers.items():
            for s in set(ws):
                if 0 <= s < len(after):
                    after[s].update(r for r in readers.get(root, []) if r > s)
        found_at = {k: recording.occurrences(entry) for k, entry in enumerate(entries)}
        for k, entry in enumerate(entries):
            found = found_at[k]
            if not found:
                continue
            root = entry.root
            # A configuration naming designs touches every run of its steps.
            touches = frozenset(
                s
                for steps in (
                    recording.runs(entry)
                    if isinstance(root, Configuration) and root.by_shape
                    else found
                )
                for s in steps
            )
            unscoped = dataclasses.replace(entry, scope=Scope())
            # A configuration naming designs matches once: its runs are its steps'.
            count = (
                max(len(r) for r in recording.runs(unscoped))
                if isinstance(root, Configuration) and root.by_shape
                else len(recording.occurrences(unscoped))
            )
            scopes = [Scope(), Scope(versions=frozenset({recording.version}))]
            if count > 1 and len(root.steps()) > 1:
                scopes += [Scope(occurrences=(0,)), Scope(occurrences=(count - 1,))]
            if part is not None:
                scopes.append(Scope(device_part=part))
            for scope in scopes:
                if scope == entry.scope or ("scope", entry, scope) in offered:
                    continue
                offered.append(("scope", entry, scope))
                yield AddEntry(Entry(root, scope), touches, replaces=(entry,))
            if isinstance(root, Configuration):
                for name, values in (
                    ("teardown", (None, True, False)),
                    # Changed cores build as the teardown alone until shared
                    # cores are pinned to one tile, so they are not offered; a
                    # reload resets what a teardown undoes, and control
                    # packets load only a full ELF's configurations.
                    (
                        "switch",
                        (
                            None,
                            *(() if root.teardown else (Switch.RELOAD,)),
                            *(
                                (Switch.CONTROL_PACKETS,)
                                if device.can_dispatch_full_elf
                                else ()
                            ),
                        ),
                    ),
                    (
                        "columns",
                        (
                            None,
                            *(
                                1 << j
                                for j in range(device.cols.bit_length())
                                if 1 << j < device.cols
                            ),
                        ),
                    ),
                ):
                    held = vars(root)[name]
                    for value in values:
                        if value == held or (entry, name, value) in offered:
                            continue
                        offered.append((entry, name, value))
                        yield ConfigureEntries((entry,), name, value, touches)
                # Each member it narrows (``num_aie_columns``) at each other
                # setting of its tunables at that width: what tiles best at
                # the full width need not at the narrowed one.
                present = (
                    [j for j, run in enumerate(recording.runs(entry)) if run]
                    if root.by_shape
                    else []
                )
                for j, s in zip(present, found[0]):
                    m = root.parts[j]
                    assert isinstance(m, Member), "a configuration naming designs"
                    if "num_aie_columns" not in (m.tunables or {}):
                        continue
                    op = steps[s].op._with_tunables(**m.uncoded_tunables())
                    held_names = frozenset(
                        {"num_aie_columns", *coding_tunables(type(op))}
                    )
                    try:
                        with set_current_device(device):
                            at_width = settings(op, device, held_names)
                            now = op.resolved(device)
                    except ValueError:
                        continue  # it does not resolve at that width
                    for setting in at_width[1:]:
                        moved = {
                            n: v
                            for n, v in setting.items()
                            if n not in held_names and vars(now)[n] != v
                        }
                        if not moved:
                            continue
                        revised = Entry(
                            dataclasses.replace(
                                root,
                                parts=tuple(
                                    (
                                        dataclasses.replace(
                                            m, tunables={**(m.tunables or {}), **moved}
                                        )
                                        if i == j
                                        else p
                                    )
                                    for i, p in enumerate(root.parts)
                                ),
                            ),
                            entry.scope,
                        )
                        if ("tile", revised) in offered:
                            continue
                        offered.append(("tile", revised))
                        retiles.append(
                            (
                                (shares or {}).get(Shape(steps[s].op).key, 0.0),
                                Retile(
                                    revised,
                                    touches,
                                    (
                                        Refinement.NO_WORSE
                                        if any(
                                            refinement(type(op), n)
                                            is Refinement.NO_WORSE
                                            for n in moved
                                        )
                                        else Refinement.EXACT
                                    ),
                                    replaces=(entry,),
                                    member=j,
                                ),
                            )
                        )
                # Each buffer its steps only read, read at least twice a
                # command (a weight once a call), kept on chip, where each
                # step reading it reads it alone on its lanes (``kept_on_chip``).
                per_command = max(
                    (
                        sc.calls_per_command
                        for sc in profile.schedules()
                        if sc.version == recording.version
                    ),
                    default=1,
                )
                weights = {h.name for _, h in recording.weights.values()}
                for name in sorted(
                    {ref.root for s in touches for ref in steps[s].refs()}
                    - set(writers)
                    - set(root.resident)
                ):
                    if root.by_shape:
                        # A run reading it stands for its step, the others at
                        # their first: one naming designs matches once.
                        at = tuple(
                            next(
                                (
                                    s
                                    for s in run
                                    if any(ref.root == name for ref in steps[s].refs())
                                ),
                                run[0],
                            )
                            for run in recording.runs(entry)
                            if run
                        )
                        reading = [at]
                    else:
                        reading = [
                            match
                            for match in found
                            if any(
                                ref.root == name
                                for s in match
                                for ref in steps[s].refs()
                            )
                        ]
                    # Its steps' every run reads it, where it names designs.
                    counted = (
                        [
                            s
                            for s in touches
                            if any(ref.root == name for ref in steps[s].refs())
                        ]
                        if root.by_shape
                        else reading
                    )
                    reads = len(counted) * (per_command if name in weights else 1)
                    if reads < 2 or (entry, "resident", name) in offered:
                        continue
                    offered.append((entry, "resident", name))
                    kept = (*root.resident, name)
                    try:
                        with set_current_device(device):
                            narrow = narrowed(
                                dataclasses.replace(
                                    (
                                        root.present(recording.runs(entry))
                                        if root.by_shape
                                        else root
                                    ),
                                    resident=kept,
                                ),
                                reading[0],
                                recording,
                                (
                                    [r for r in recording.runs(entry) if r]
                                    if root.by_shape
                                    else None
                                ),
                            )
                            ops = Derivation(
                                Region(narrow.parts),
                                recording,
                                device,
                                timed.values,
                                match=tuple(reading[0]),
                                designs=designed,
                            ).ops
                            for op, s in zip(ops, reading[0], strict=True):
                                names = {
                                    b.name: ref.root
                                    for ref, b in zip(steps[s].refs(), op.buffers)
                                    if ref.root == name
                                }
                                if names:
                                    kept_on_chip(op, names)
                    except NotImplementedError:
                        continue
                    yield ConfigureEntries((entry,), "resident", kept, touches)
                if root.concurrent is None:
                    ids = [
                        e.root.concurrent
                        for e in entries
                        if isinstance(e.root, Configuration)
                        and e.root.concurrent is not None
                    ]
                    for j in range(k + 1, len(entries)):
                        other = entries[j]
                        if (
                            not isinstance(other.root, Configuration)
                            or other.root.concurrent is not None
                            or not found_at[j]
                            or ("concurrent", entry, other) in offered
                            or _independent(
                                [found[0], found_at[j][0]], after, recording, "they"
                            )
                            is not None
                        ):
                            continue
                        offered.append(("concurrent", entry, other))
                        yield ConfigureEntries(
                            (entry, other),
                            "concurrent",
                            max(ids, default=0) + 1,
                            touches | {s for match in found_at[j] for s in match},
                        )
            if not isinstance(root, Region):
                continue
            match = found[0]
            given = root.step_tunables()
            members = [p for p in root.parts if isinstance(p, Member)]
            if len(members) == len(root.parts) > 1:
                if not looked:
                    ceiling, looked = Ceiling.stored(device.name), True
                mixed = None if ceiling is None else ceiling.mixed
                # Where the analysis prices the region, a width it says runs
                # no faster never pays alone.
                try:
                    held = Derivation(
                        root,
                        recording,
                        device,
                        timed.values,
                        mixed,
                        match,
                        designs=designed,
                    ).analysis()
                    with set_current_device(device):
                        period: Fraction | None = held.period
                except (NotImplementedError, Unresolvable, Unschedulable):
                    period = None
                for i in range(len(members)):
                    op = steps[match[i]].op
                    with set_current_device(device):
                        unpinned = op.replace(pinned=frozenset()).resolved(device)
                        domain = set(
                            unpinned._domains(device).get("num_aie_columns", ())
                        )
                        recorded = vars(op.resolved(device)).get("num_aie_columns")
                    current = given[i].get("num_aie_columns", recorded)
                    for width in sorted(domain - {current}):
                        parts = tuple(
                            (
                                dataclasses.replace(
                                    p,
                                    tunables={
                                        **(p.tunables or {}),
                                        "num_aie_columns": width,
                                    },
                                )
                                if j == i
                                else p
                            )
                            for j, p in enumerate(members)
                        )
                        edges = rekinded(
                            root.edges,
                            parts,
                            {i},
                            recording,
                            device,
                            timed.values,
                            designed,
                        )
                        if edges is None:
                            continue  # the pair does not balance at this width
                        revised = Entry(
                            dataclasses.replace(root, parts=parts, edges=edges),
                            entry.scope,
                        )
                        if ("width", revised) in offered:
                            continue
                        if period is not None:
                            try:
                                with set_current_device(device):
                                    faster = (
                                        Derivation(
                                            revised.root,
                                            recording,
                                            device,
                                            timed.values,
                                            mixed,
                                            match,
                                            designs=designed,
                                        )
                                        .analysis()
                                        .period
                                        < period
                                    )
                            except NotImplementedError:
                                faster = True  # not priced: the search times it
                            except (Unresolvable, Unschedulable):
                                continue  # it cannot run at any depth
                            # A tie runs no faster alone, which is how the
                            # search times it: it would never keep one.
                            if not faster:
                                continue
                        offered.append(("width", revised))
                        yield AddEntry(revised, touches, replaces=(entry,))
            plan = root.runtime or RuntimePlan()
            # Transfer sizes from its largest object to below its largest lane,
            # where the lanes of at most one operand fill a channel's queue
            # (none in an operator's own sequence alone), which builds.
            try:
                lanes = _host_lanes(root, match, recording, device)
            # A member at tunables its step does not resolve at: fit refuses
            # the region, so no plan of it runs.
            except ValueError:
                continue
            own = len(match) == 1 and steps[match[0]].op.has_sequence_override()
            largest = max((b for _, b, _ in lanes), default=0)
            for value in (
                1 << j
                for j in range(largest.bit_length())
                if max((o for _, _, o in lanes), default=0) <= 1 << j < largest
            ):
                # A lane its queue's depth of tasks may share with another task.
                over = len({n for n, b, _ in lanes if -(-b // value) >= queue})
                if (
                    over > (0 if own else 1)
                    or value == plan.transfer_bytes
                    or (entry, "transfer_bytes", value) in offered
                ):
                    continue
                offered.append((entry, "transfer_bytes", value))
                yield PlanRegion(entry, "transfer_bytes", value, touches)
            for value in model.get_shim_burst_lengths():
                if value == plan.burst or (entry, "burst", value) in offered:
                    continue
                offered.append((entry, "burst", value))
                yield PlanRegion(entry, "burst", value, touches)
        for _, retile in sorted(retiles, key=lambda pair: -pair[0]):
            yield retile
    for timed in calls:
        recording = profile.tuned(timed.recording)
        steps = recording.steps
        readers, writers = recording.users()
        # The choices beside the entries this call's version takes.
        in_version = profile.for_version(recording.version)
        held_bindings = {b.value: b for b in in_version.bindings()}
        for value in recording.values:
            name = value.name
            held = held_bindings.get(name)
            current = "runtime" if held is None else held.how
            hows: list[Literal["runtime", "per_range"]] = ["runtime"]
            if any(name in v.values for v in in_version.variants()):
                hows.append("per_range")
            for how in hows:
                if how == current or ("binding", name, how) in offered:
                    continue
                offered.append(("binding", name, how))
                yield BindValue(Binding(name, how), frozenset(range(len(steps))))
            # At compile time, a design a value: where the value takes few
            # enough for an image each, the first step whose design a value
            # changes, at its capacity (at 0, as recorded: a call at 0 idles it).
            span = recording.value_range(name)
            if (
                current == "compile"
                or ("binding", name, "compile") in offered
                or span is None
                or span[1] - span[0] + 1 > COMPILE_VALUES
            ):
                continue
            offered.append(("binding", name, "compile"))
            sized: list[Recording] = []
            try:
                with set_current_device(device):
                    for at in range(span[0], span[1] + 1):
                        sized.append(
                            recording.at_capacity({name: at}) if at else recording
                        )
            except (NotImplementedError, Unschedulable):
                continue
            changed = sorted(
                {
                    i
                    for r in sized
                    for i, (a, c) in enumerate(
                        zip(recording.steps, r.steps, strict=True)
                    )
                    if a.op.design_key() != c.op.design_key()
                }
            )
            if not changed:
                continue
            ops = [r.steps[changed[0]].op for r in sized]
            yield BindValue(
                Binding(name, "compile"),
                frozenset(changed),
                variants=Variants(
                    values=(name,),
                    ranges=tuple(
                        (
                            ((at, at),),
                            Entry(Member(type(op), Profile.dims(type(op), vars(op)))),
                        )
                        for at, op in zip(range(span[0], span[1] + 1), ops, strict=True)
                    ),
                ),
            )


def fit(
    profile: Profile,
    calls: Sequence[Timed],
    device: Device,
    placements: Sequence[str] = PLACEMENTS,
    max_images: int | None = None,
    unbatched: dict[str, Fit] | None = None,
    designed: Designs | None = None,
) -> Fit:
    """Decide whether ``profile``'s compositions fit ``device``, before any build.

    A configuration naming designs (``Configuration.by_shape``) that names
    a shape more times than it runs in a call is refused by the counts
    first. Each step a substitution names first runs as its graph
    (``Recording.substituted``): a graph its operator refuses to record is
    refused by the counts, and each of its operators is resolved and placed
    alone. Each call's steps are then tuned as the profile's tunable entries
    name; a setting its operator cannot resolve or validate is refused by the
    counts, as is a region member's, and one that resolves is placed alone.
    The rest holds the version the call's schedule builds
    (``Recording.scheduled``): several calls a command, or calls merged into
    one, composed and placed as built.
    A region whose steps share one worker is IRON's fold of them
    (``composed_folds``), placed as the one operator it folds into. Each other
    region entry, at its first match in each call's recording no entry
    before it took a step of, then passes three stages in turn; one matching
    nowhere there that matches the call's steps with its own splits alone
    gives way to what the profile's other choices made of them (a step run
    again elsewhere, split otherwise or folded). The counts are
    lower bounds from the target model, so they never refuse what fits: the
    cores its steps record (steps sharing a worker counted once, at the most
    any of them takes), each edge held at a chosen depth against one
    tile's memory, and through a memtile against its buffer descriptors, each
    core's fifo ends moved by DMA against its buffer descriptors, an object
    each, and its channels, an end each, a worker's steps summed
    (``_bds_past``), each staged edge's rounds as ``Staging`` plans them
    against a memtile's memory, and its cascades: each from one core to another, at most one into and one
    out of a core, and a chain no longer than a path east and south across
    the array. The
    dataflow analysis then finds whether the region's steps are convex (no
    step outside it on a path between two of them), whether it balances, whether each
    stream or cascade edge's lanes meet as they are, and
    whether it runs at its chosen
    depths, the rest at their minimum. A stream between steps on one worker
    may restage its lanes in L1, held to each core's channels, memory,
    buffer descriptors and locks (``_restaged_on_cores``). The placer last places the composed
    module, where the composer builds the region as IRON's fusions do: under
    each of ``placements`` the build takes in turn (``BUILT_PLACERS``), the
    sequential placer, then the annealing one where it refuses.

    Before any call, a runtime plan's burst length must be one the target
    model lists for a shim DMA (counts). Each state layout
    (``StateLayout``): one whose tile does
    not divide the axis it cuts is refused by the counts, and one laying its
    buffer out other than as recorded waits. Then each entry's own choices:
    a configuration resident into
    the next across its own teardown on a device with no full-ELF dispatch
    to carry it, or wider than the array; a runtime
    plan keeping more tasks in flight than a channel's queue holds, or
    chaining more chunks than a shim tile has buffer descriptors; chosen
    phases that put a consumer before its producer (a stream into a later
    phase's reader holds the producer's call in the reader's end: the
    analysis's least depth, held to a core's memory). A configuration at its
    first match (``_configuration_fit``)
    has parts run at once independent, its cores counted, what it keeps on
    chip read or written by its steps and within its columns' memtiles, and
    its steps placed
    as one device configuration; configurations concurrent under one id must
    be independent of each other, their chosen columns disjoint, and are
    placed as one pack. A plan's per-channel awaits must not reuse a channel
    the host fills in more tasks than it keeps in flight: a fill reports
    done before its data leaves the shim. A version's schedule must not run a
    part before one it reads, nor name a part its entries do not run
    (``Recording.ordered``), nor run again a step reading what a step of the
    call writes (``Recording.recomputed``), nor
    overlap or merge calls where a step writes a buffer that outlasts the
    call, and on an xclbin per step it takes no teardown and no
    residency; its calls a command (``Recording.repeated``) must write no
    more scratchpad words than a command holds, nor, where the driver's
    watchdog is readable and every step has a cached standalone time
    (``measure.Cache``, packaged as the schedule runs it), outrun the
    watchdog over ``WATCHDOG_HEADROOM`` as the tuner's preflight holds a
    command; where either is unknown, as there, nothing is refused and the
    log says which. A pack (a region of
    no edges) on an xclbin per step reads no per-call value at run time: a
    dispatch parameter, which a pack's one sequence does not carry. A phased
    region on an xclbin per step (a device with no full ELF, or a schedule
    naming one) runs its phases as the xclbin's entries, a dispatch each.

    Each call's weights an operator reads coded by declaration (``Decode``),
    with no flag to read them plain, must each code within its rows'
    capacity: the counts refuse the first row that does not. A step that
    reads its weight coded (under its coded flag, or fed on chip by a step
    reading coded by declaration) must share its array (``array_key`` as
    recorded) with no step reading plain: coding is part of the array, so
    coding part of a shared array splits it, and a packing that fit runs
    out of cores. A split proposed with it would be taken, but a split is
    not representable yet, so the counts refuse every such profile.

    Its values' own choices, before any entry: no more values bound at run
    time than a call's scratchpad holds (``SCRATCHPAD_WORDS``, a word
    each); each set of variants' ranges tiling what a call may take of its
    values (``Recording.value_range``, an extent's 0 included: a call
    bounded at 0 runs), as boxes inside it, none
    overlapping, holding all of it; a value bound at compile time served
    by one design a value; a value bound per range ranged over by a set of
    variants, whose designs it selects; and no more images held at once than
    ``max_images``, a version holding a design per combination of one
    range from each set of variants over its values, as its build picks
    each set's range at once (``Recording.ranges_at``). Then each
    combination's design at its capacity: the call re-recorded from its
    graph where each value takes at most its range's top
    (``Recording.selected``), which each range's entry must match, fitted
    under those entries and the rest of the profile as its build applies it
    (its compositions named at that capacity, each its capacity matches;
    another version's schedules and values' bindings left to that version),
    at its ranges' values alone; a design not legal there
    (``NotLegalAtCapacity``) is refused by the counts, or as its own fit
    refuses it.

    A region's transfer size and burst (``RuntimePlan``) are composed as the
    build issues them (``OperatorRuntime.transfer``, ``issue_held``), so
    what the issue order does not build yet waits: tasks that cut an
    object, two steps' operands past their channels' queues, one past its
    queue in an operator's own sequence run alone, or a transfer placed or
    sized per call behind held tasks.

    An entry scoped to some runs of its shape that sets a shape's tunables
    (one step's region) is refused by the analysis: a shape's tunables apply
    to every run of it. Where entries are scoped to device parts, the
    profile each part builds (``Profile.for_part``: its own entries and the
    unscoped ones), and the one a part none names builds, are each fitted;
    the first refusal names its part.

    A refusal from any stage of any entry wins over what is not fitted yet;
    only where nothing refuses is the first of those raised.

    Args:
        profile: The profile whose compositions are fitted.
        calls: The graph's calls, every version.
        device: The device.
        placements: The placer's settings a fit may try.
        max_images: The images the host may hold loaded at once; None for no limit.
        unbatched: The call-a-command fits already made for these calls on
            ``device``, by their profile (``Profile.dumps``), which this one
            reads and adds to; None to keep none.
        designed: The member designs its analyses build alone, shared with
            the search's (``Designs``); None builds them for this fit.

    Raises:
        ValueError: An entry (with its own splits alone) or a substitution
            matches none of the calls' steps, a schedule none of their
            versions, a region names other than a phase per edge, a binding
            or a set of variants names a value no call gives, a state layout
            a buffer no call holds as state, or one the calls hold at two
            shapes.
        NotImplementedError: What is not fitted yet, where nothing refuses:
            a state laid out other than as recorded,
            a schedule's choices past its packaging, a range's design at a
            capacity ``Recording.selected`` does not record or fix (a value
            bound at compile time read other than as an extent), a
            configuration the composer does not build, an entry rooted at a step, a split by
            fission ``Recording.fissioned`` does not build, a placer setting
            the build does not take
            (``BUILT_PLACERS``), a region the composer does not build, and
            what the analysis does not model (``Derivation``).
    """
    if designed is None:
        designed = Designs()
    for entry in profile.entries():
        root = entry.root
        if not (isinstance(root, Configuration) and root.by_shape):
            continue
        for call in calls:
            found = call.recording.occurrences(entry)
            if not found:
                continue
            present = [
                m
                for m, run in zip(root.steps(), call.recording.runs(entry), strict=True)
                if run
            ]
            for k, s in enumerate(found[0]):
                if s in found[0][:k]:
                    m = present[k]
                    return Fit(
                        False,
                        "counts",
                        f"a configuration names {m.cls.__name__} {dict(m.dims)} "
                        f"where its other members take every run of it in "
                        f"{call.recording.name}: it loads each run's design once",
                        held=False,
                    )
    parts = sorted({e.scope.device_part for e in profile.entries()} - {None}, key=str)
    if parts:
        # Each part builds its own entries and the unscoped ones
        # (``Profile.for_part``): each such profile must fit, as no build
        # applies their union. A refusal on any wins over a wait on another.
        waits: list[str] = []
        for part in (None, *parts):
            applied = profile.for_part(part, unscoped=True)
            try:
                fitted = fit(
                    applied, calls, device, placements, max_images, designed=designed
                )
            except NotImplementedError as e:
                waits.append(str(e))
                continue
            if not fitted.ok:
                return dataclasses.replace(
                    fitted, why=f"on {part or 'a part none names'}: {fitted.why}"
                )
        if waits:
            raise NotImplementedError(waits[0])
        return Fit(True)
    # Graph.compile builds a call a command (``image_recording``): where a
    # schedule batches calls, that image is fitted first.
    batching = [
        s for s in profile.schedules() if s.calls_per_command > 1 or s.size is not None
    ]
    if batching:
        alone = profile.copy()
        for s in batching:
            alone.replace_schedule(
                s,
                dataclasses.replace(
                    s, calls_per_command=1, calls_overlapped=0, size=None
                ),
            )
        # An entry carrying across a command's calls that no call alone holds
        # is the batched image's: Graph.compile's composes none of it.
        for entry in alone.entries():
            if (
                isinstance(entry.root, Region)
                and any(e.across_calls for e in entry.root.edges)
                and not any(t.recording.occurrences(entry) for t in calls)
            ):
                alone.remove_entry(entry)
        # A profile its operators' catalog does not name keeps no record.
        try:
            key = alone.dumps()
        except ValueError:
            key = None
        once = None if unbatched is None or key is None else unbatched.get(key)
        if once is None:
            once = fit(
                alone,
                calls,
                device,
                placements,
                max_images,
                unbatched=unbatched,
                designed=designed,
            )
            if unbatched is not None and key is not None:
                unbatched[key] = once
        if not once.ok:
            return dataclasses.replace(
                once, why=f"a call a command, as Graph.compile builds it: {once.why}"
            )
    # Each wait's reason, or the wait itself where it names its edge.
    waiting: list[str | NotImplementedError] = []
    for timed in calls:
        runtime = [
            b.value
            for b in profile.for_version(timed.recording.version).bindings()
            if b.how == "runtime"
        ]
        if len(runtime) > SCRATCHPAD_WORDS:
            return Fit(
                False,
                "counts",
                f"{len(runtime)} values are bound at run time, a scratchpad word "
                f"each; a call's scratchpad holds {SCRATCHPAD_WORDS}",
            )
    given = {v.name for timed in calls for v in timed.recording.values}
    for name in [b.value for b in profile.bindings()] + [
        n for variants in profile.variants() for n in variants.values
    ]:
        if name not in given:
            raise ValueError(
                f"the profile binds or varies {name!r}, which no call gives"
            )
    states: dict[str, set[tuple[int, ...]]] = {}
    item: dict[str, int] = {}
    for timed in calls:
        for _, h in timed.recording.states.values():
            states.setdefault(h.name, set()).add(h.shape)
            item[h.name] = bfp.itemsize(h.dtype)
    for layout in profile.state_layouts():
        if layout.buffer not in states:
            raise ValueError(
                f"the profile lays out {layout.buffer!r}, which no call holds as state"
            )
        laying = [
            timed
            for timed in calls
            if layout in profile.for_version(timed.recording.version).state_layouts()
        ]
        held = {
            h.shape
            for timed in laying
            for _, h in timed.recording.states.values()
            if h.name == layout.buffer
        }
        if not held:
            continue
        if len(held) > 1:
            raise ValueError(
                f"the profile lays out {layout.buffer!r}, which the calls it applies "
                f"in hold at shapes {sorted(held)}; a layout is one for every "
                f"version it applies in"
            )
        (shape,) = held
        try:
            kept = layout.kept(shape)
        except ValueError as e:
            return Fit(False, "counts", str(e))
        if kept:
            continue
        run = layout.run(shape) * item[layout.buffer]
        if run % 4:
            return Fit(
                False,
                "counts",
                f"{layout} keeps runs of {run} bytes of {layout.buffer!r} in order; "
                f"the shim's DMA moves whole 4-byte words, so no step's walk of it "
                f"is a pattern",
            )
        for timed in laying:
            found = _laid_fit(timed.recording, layout, device)
            if isinstance(found, Fit):
                return found
            if found is not None:
                waiting.append(found)
    images = 0
    versions: set[Version] = set()
    ranged: list[Timed] = []
    # The knee's rates, read once a region is analysed (``candidates``).
    ceiling: Ceiling | None = None
    looked = False
    for timed in calls:
        recording = timed.recording
        if recording.version in versions:
            continue
        versions.add(recording.version)
        # The choices beside the entries this call's version takes.
        in_version = profile.for_version(recording.version)
        names = {v.name for v in recording.values}
        admitted = {n: recording.value_range(n) for n in names}
        designs = 1
        spans: dict[str, list[tuple[int, int]]] = {}
        twice = [
            n
            for n, k in Counter(
                n for variants in in_version.variants() for n in variants.values
            ).items()
            if k > 1 and n in names
        ]
        if twice:
            return Fit(
                False,
                "counts",
                f"{recording.name}: {twice[0]} is varied by two sets of variants; "
                f"one set holds every range of a value",
            )
        for variants in in_version.variants():
            if not set(variants.values) <= names:
                continue
            spaces = [admitted[name] for name in variants.values]
            unbounded = [n for n, s in zip(variants.values, spaces) if s is None]
            if unbounded:
                return Fit(
                    False,
                    "counts",
                    f"{recording.name} bounds {unbounded[0]} by no limit, so no "
                    f"ranges tile it",
                )
            boxes = [box for box, _ in variants.ranges]
            why = _untiled(boxes, [s for s in spaces if s is not None])
            if why is not None:
                return Fit(
                    False,
                    "counts",
                    f"the ranges over {', '.join(variants.values)} in "
                    f"{recording.name} do not tile what a call may take: {why}",
                )
            designs *= len(variants.ranges)
            for k, name in enumerate(variants.values):
                spans.setdefault(name, []).extend(box[k] for box in boxes)
        if spans:
            ranged.append(timed)
        images += designs
        for binding in in_version.bindings():
            if binding.how == "per_range" and binding.value in names:
                if binding.value not in spans:
                    return Fit(
                        False,
                        "counts",
                        f"{binding.value} is bound per range, but no variants range "
                        f"over it in {recording.name}; a design per range is a set "
                        f"of variants",
                    )
            if binding.how != "compile" or binding.value not in names:
                continue
            whole = admitted[binding.value]
            for lo, hi in spans.get(binding.value) or (
                [] if whole is None else [whole]
            ):
                if lo != hi:
                    return Fit(
                        False,
                        "counts",
                        f"{binding.value} is bound at compile time, a design a value, "
                        f"but one design serves {lo} to {hi}; give it a design per "
                        f"value (Variants)",
                    )
    if max_images is not None and images > max_images:
        return Fit(
            False,
            "counts",
            f"its calls hold {images} images at once, a design apiece; the host "
            f"holds {max_images}",
        )
    matched: set[int] = set()
    scheduled: set[int] = set()
    # Entries the composer builds in some call or may (a call waits on it),
    # and each one's first match that runs apart: one built in no call is
    # refused.
    built_or_waiting: set[int] = set()
    apart_from: list[tuple[str, tuple[int, ...]]] = []
    first_apart: dict[int, tuple[str, tuple[int, ...]]] = {}
    for timed in ranged:
        recording = timed.recording
        # The profile but another version's schedules: each combination's
        # design is fitted with what the profile composes, at its capacity.
        alone = profile.copy()
        for number, schedule in enumerate(profile.schedules()):
            if schedule.version != recording.version:
                alone.remove_schedule(schedule)
            else:
                scheduled.add(number)
        try:
            for _, values in timed.timed_points():
                recording.ranges_at(alone, values)
        except NotImplementedError as e:
            waiting.append(e)
        for picked, at in _range_tops(recording, profile, {}):
            where = (
                f"its range{'s' if len(picked) > 1 else ''} "
                f"{' and '.join(str(box) for _, box in picked)}"
            )
            try:
                with set_current_device(device):
                    variant, chosen = recording.selected(alone, at)
                # As its build applies the profile: the entries its capacity
                # matches, and bindings of the values it takes.
                # An entry a range's design runs is matched, as in the build,
                # and whether it is built there is that design's fit's to say.
                for index, entry in enumerate(chosen.entries()):
                    if variant.occurrences(entry):
                        matched.add(index)
                        built_or_waiting.add(index)
                for entry in chosen.entries():
                    if not variant.occurrences(entry):
                        chosen.remove_entry(entry)
                per_call = {v.name: v for v in variant.values}
                for binding in chosen.bindings():
                    if binding.value not in per_call:
                        chosen.remove_binding(binding)
                # Its design runs only at its range's values.
                within = dataclasses.replace(
                    variant,
                    limits=[
                        *variant.limits,
                        *(
                            Limit(Affine(per_call[n]), lo, hi + 1, f"its range {box}")
                            for variants, box in picked
                            for n, (lo, hi) in zip(variants.values, box)
                        ),
                    ],
                )
                fitted = fit(
                    chosen,
                    [dataclasses.replace(timed, recording=within, values=at)],
                    device,
                    placements,
                    designed=designed,
                )
            except NotImplementedError as e:
                waiting.append(e)
                continue
            except NotLegalAtCapacity as e:
                return Fit(False, "counts", f"{where}: {e}")
            if not fitted.ok:
                return dataclasses.replace(
                    fitted, why=f"{recording.name}, {where}: {fitted.why}"
                )
    model = get_target_model(device.resolve())
    rows = range(model.rows())
    mem_row = next(r for r in rows if model.is_mem_tile(0, r))
    cores_on_array = sum(
        model.is_core_tile(c, r) for c in range(model.columns()) for r in rows
    )
    cascade_cols = model.columns()
    cascade_rows = sum(model.is_core_tile(0, r) for r in rows)
    core_row = next(r for r in rows if model.is_core_tile(0, r))
    core_bds = model.get_num_bds(0, core_row)
    core_channels = (
        model.get_num_dest_switchbox_connections(0, core_row, WireBundle.DMA),
        model.get_num_source_switchbox_connections(0, core_row, WireBundle.DMA),
    )
    core_locks = model.get_num_locks(0, core_row)
    locks = model.get_max_lock_value()
    shim_row = next(r for r in rows if model.is_shim_noc_tile(0, r))
    queue = model.get_dma_task_queue_depth()
    entries = profile.entries()
    substitutions_in = {
        t.recording.version: profile.for_version(t.recording.version).substitutions()
        for t in calls
    }
    # An entry naming a shape a substitution replaces, in a version both
    # apply in, names steps its graph leaves no call holding: its graph's
    # steps are the ones to name.
    for entry in entries:
        for n in entry.root.steps():
            for substitution in profile.substitutions():
                if not any(
                    entry.scope.applies(v) and substitution in held
                    for v, held in substitutions_in.items()
                ):
                    continue
                m = substitution.member
                common = n.dims.keys() & m.dims.keys()
                if issubclass(n.cls, m.cls) and Profile.matches(
                    {k: n.dims[k] for k in common}, m.dims
                ):
                    return Fit(
                        False,
                        "counts",
                        f"an entry names {n.cls.__name__} {n.dims}, which a "
                        f"substitution runs as {substitution.by!r}",
                    )
    concurrent: dict[int, list[Configuration]] = {}
    for entry in entries:
        root = entry.root
        if isinstance(root, Configuration):
            if root.teardown and root.resident and not device.can_dispatch_full_elf:
                return Fit(
                    False,
                    "analysis",
                    f"it keeps {', '.join(root.resident)} on chip into the next "
                    f"configuration, across its own teardown, on "
                    f"{device.resolve()}, which dispatches no full ELF to carry it",
                )
            if root.columns is not None and root.columns > model.columns():
                return Fit(
                    False,
                    "counts",
                    f"it takes {root.columns} columns; {device.resolve()} has "
                    f"{model.columns()}",
                )
            if root.concurrent is not None:
                concurrent.setdefault(root.concurrent, []).append(root)
        parts: list[Configuration | Region | Member] = [root]
        while parts:
            part = parts.pop()
            if isinstance(part, Member):
                continue
            parts += part.parts
            if not isinstance(part, Region):
                continue
            plan = part.runtime
            if (
                plan is not None
                and plan.burst is not None
                and plan.burst not in model.get_shim_burst_lengths()
            ):
                return Fit(
                    False,
                    "counts",
                    f"its runtime plan bursts {plan.burst} bytes; a shim DMA on "
                    f"{device.resolve()} bursts "
                    f"{', '.join(map(str, model.get_shim_burst_lengths()))}",
                )
            if plan is not None and plan.transfer_bytes and plan.chunks != 1:
                return Fit(
                    False,
                    "counts",
                    f"its runtime plan cuts each transfer both into tasks of "
                    f"{plan.transfer_bytes} bytes and into {plan.chunks} chunks",
                )
            if plan is not None and (plan.in_flight or 0) > queue:
                return Fit(
                    False,
                    "counts",
                    f"its runtime plan keeps {plan.in_flight} tasks in flight a "
                    f"channel; a channel's task queue holds {queue}",
                )
            if (
                plan is not None
                and plan.chained
                and plan.chunks > model.get_num_bds(0, shim_row)
            ):
                return Fit(
                    False,
                    "counts",
                    f"its runtime plan chains {plan.chunks} chunks into one task, a "
                    f"buffer descriptor each; a shim tile has "
                    f"{model.get_num_bds(0, shim_row)}",
                )
            held = [
                i
                for i in part.inflows
                if i.kind not in (EdgeKind.STREAM, EdgeKind.STAGED)
            ]
            if held:
                return Fit(
                    False,
                    "analysis",
                    f"{held[0]} is held in {held[0].kind.value}: an inflow is read "
                    f"on chip, as a stream or staged; a buffer read in host memory "
                    f"is each reader's own read",
                )
            if part.phases is None:
                continue
            if len(part.phases) != len(part.edges):
                raise ValueError(
                    f"{part} names {len(part.phases)} phases for "
                    f"{len(part.edges)} edges, a phase per edge"
                )
            phase: dict[int, int] = {}
            for e, p in zip(part.edges, part.phases):
                if phase.setdefault(e.consumer, p) != p:
                    return Fit(
                        False,
                        "analysis",
                        f"step {e.consumer}'s edges name phases "
                        f"{phase[e.consumer]} and {p}; a step runs in one phase",
                    )
            for e, p in zip(part.edges, part.phases):
                made = phase.get(e.producer, 0)
                if not e.across_calls and made > p:
                    return Fit(
                        False,
                        "analysis",
                        f"{e} runs its consumer in phase {p}, before its producer "
                        f"in phase {made}",
                    )
    for schedule in profile.schedules():
        if schedule.packaging == "full_elf" and not device.can_dispatch_full_elf:
            return Fit(
                False,
                "counts",
                f"its schedule packages a full ELF; {device.resolve()} has no "
                f"full-ELF dispatch",
            )
    substituting: set[int] = set()
    placed: list[Fusion] = []
    for timed in calls:
        # Each step a substitution names runs as its graph: the graph's
        # operators each resolve and place alone, and the rest is fitted on
        # the steps they record.
        recorded = {id(step.op) for step in timed.recording.steps}
        applying = profile.for_version(timed.recording.version).substitutions()
        for n, substitution in enumerate(profile.substitutions()):
            if substitution in applying and any(
                isinstance(step.op, substitution.member.cls)
                and Profile.matches(
                    substitution.member.dims,
                    Profile.dims(type(step.op), vars(step.op)),
                )
                for step in timed.recording.steps
            ):
                substituting.add(n)
        # A call its variants range over runs only its ranges' designs, each
        # fitted above as its build applies the profile.
        if any(t is timed for t in ranged):
            continue
        try:
            with set_current_device(device):
                substituted = timed.recording.substituted(profile)
                for step in substituted.steps:
                    if id(step.op) in recorded:
                        continue
                    refused = refusal(step.op.resolved(device))
                    if refused is not None:
                        return Fit(
                            False,
                            "placer",
                            f"{timed.recording.name}: {type(step.op).__name__}, "
                            f"of a graph it is substituted by: {refused}",
                        )
        except NotImplementedError as e:
            # Unrecorded, the call's steps are unknown: nothing is unmatched.
            waiting.append(str(e))
            matched |= set(range(len(profile.entries())))
            scheduled |= set(range(len(profile.schedules())))
            continue
        except ValueError as e:
            return Fit(
                False,
                "counts",
                f"{timed.recording.name}: as the graphs it is substituted by: {e}",
            )
        raw, timed = timed.recording, dataclasses.replace(timed, recording=substituted)
        recording = timed.recording
        coded = {
            weight: recording.declared_coded(h)
            for weight, h in recording.weights.values()
            if isinstance(weight, CodedWeight)
        }
        for weight, why in encode_all(w for w, ops in coded.items() if ops).items():
            return Fit(
                False,
                "counts",
                f"{recording.name}: {type(coded[weight][0]).__name__} reads "
                f"{weight.name} coded by declaration, and {why}",
            )
        # Each step at its shape's entries resolves and places alone; then
        # each, unresolved, as the build takes it before a region's own
        # tunables (``Profile.as_built``).
        for step in recording.steps:
            tunables = profile.moved(step.op, recording.version)
            if not tunables:
                continue
            try:
                with set_current_device(device):
                    resolved = step.op._with_tunables(**tunables).resolved(device)
            except ValueError as e:  # unresolvable or incompatible here
                return Fit(
                    False, "counts", f"{type(step.op).__name__} at {tunables}: {e}"
                )
            with set_current_device(device):
                refused = refusal(resolved)
            if refused is not None:
                return Fit(
                    False,
                    "placer",
                    f"{type(step.op).__name__} at {tunables}: {refused}",
                )
        recorded, recording = recording, profile.tuned(recording)
        steps = list(recording.steps)
        # Each step that reads its weight coded: under its own flag, or fed
        # on chip by a step reading coded by declaration (Decode).
        coded = {
            i
            for i, step in enumerate(steps)
            if any(
                b.coded and isinstance(b.declared_coded, OperatorParam)
                for b in step.op.buffers
            )
        }
        for entry in profile.entries():
            if isinstance(entry.root, Member):
                continue
            edges, _ = entry.root.wiring()
            for match in timed.recording.occurrences(entry):
                for _, p, c in edges:
                    if any(
                        b.declared_coded is True for b in steps[match[p]].op.buffers
                    ):
                        coded.add(match[c])
        with set_current_device(device):
            arrays = [s.op.resolved(device).array_key() for s in timed.recording.steps]
        for i in sorted(coded):
            plain = [
                j for j, key in enumerate(arrays) if key == arrays[i] and j not in coded
            ]
            if plain:
                return Fit(
                    False,
                    "counts",
                    f"{recording.name}: steps {i} and {plain[0]} share an array, and "
                    f"coding the weight step {i} reads but not step {plain[0]}'s "
                    f"splits it",
                )
        # A command outlasting the driver's watchdog is refused before its
        # schedule builds it, a recording as long as its calls.
        for schedule in profile.schedules():
            if schedule.version != recording.version or schedule.calls_per_command <= 1:
                continue
            limit = watchdog_s()
            unknown = "the driver's watchdog is not readable" if limit is None else None
            total_us = 0.0
            if unknown is None:
                try:
                    cache = Cache.here()
                except (OSError, subprocess.CalledProcessError, RuntimeError):
                    unknown = "xrt-smi reports no platform to key cached times"
            # Each step timed as the schedule packages it.
            elf = device.can_dispatch_full_elf and schedule.packaging != "xclbin"
            for i, step in enumerate(recording.steps if unknown is None else ()):
                with set_current_device(device):
                    measured = cache.get(
                        cache.key(step.op, dict(timed.values), full_elf=elf)
                    )
                if measured is None:
                    unknown = f"step {i} has no cached standalone time"
                    break
                total_us += measured.t_step_us
            if unknown is not None:
                logger.info(
                    "fit: %s's %d calls a command are not held to the watchdog: %s",
                    recording.name,
                    schedule.calls_per_command,
                    unknown,
                )
            elif (
                limit is not None
                and limit
                < WATCHDOG_HEADROOM * schedule.calls_per_command * total_us / 1e6
            ):
                return Fit(
                    False,
                    "counts",
                    f"its {schedule.calls_per_command} calls a command take "
                    f"about {schedule.calls_per_command * total_us / 1e6:.2f} "
                    f"s; the driver's watchdog ({limit:g} s) allows "
                    f"1/{WATCHDOG_HEADROOM:g} of it",
                )
        # The rest is fitted on the recording its image is composed from
        # (``image_recording``): its version as its schedule runs it, its
        # regions' steps gathered (``Recording.ordered``), its folds applied,
        # each step then at its shape's entries (``Profile.tuned``; a part
        # fission splits off at its own). A fold or a split is found in it as
        # scheduled, before folding.
        single = recorded
        try:
            single.ordered(profile)
        except Unschedulable as e:
            return Fit(False, "analysis", str(e))
        batched = True
        try:
            with set_current_device(device):
                prefold = single.scheduled(profile)
        except NotImplementedError as e:
            waiting.append(e)
            prefold, batched = single, False
        except (Unresolvable, Unschedulable) as e:
            return Fit(False, "counts", f"{single.name} as its schedule builds it: {e}")
        # Packaged as built: its configurations torn down and entered alike.
        streams = torn = False
        try:
            elf, torn, switch = packaged(single, profile)
        except NotImplementedError as e:
            waiting.append(e)
        except ValueError as e:
            return Fit(False, "analysis", str(e))
        else:
            if torn and switch is Switch.RELOAD:
                return Fit(
                    False,
                    "analysis",
                    "a configuration entered by a firmware reload beside one torn "
                    "down after use: the reload resets the array the teardown "
                    "would undo",
                )
            streams = switch is Switch.CONTROL_PACKETS
            if streams and (elf is False or not device.can_dispatch_full_elf):
                return Fit(
                    False,
                    "analysis",
                    f"a configuration entered as control packets, which load a "
                    f"full ELF's configurations, on "
                    f"{'an xclbin per step' if elf is False else device.resolve()}, "
                    f"which loads none",
                )
        try:
            with set_current_device(device):
                imaged = image_recording(raw, profile, batched)
                recording = profile.tuned(imaged)
        except ValueError as e:
            return Fit(False, "counts", f"{single.name} as its image is built: {e}")
        # Each step's tunables as the build gives them: every composition entry
        # naming the step, the first naming each tunable winning (``composed``).
        # Where the composer refuses the profile, fit's own checks say why.
        try:
            with set_current_device(device):
                built_tunables: dict[int, dict[str, Any]] = composed(imaged, profile)[0]
        except (NotImplementedError, Unschedulable, Unresolvable, ValueError):
            built_tunables = {}
        # Its states laid out as built: each region composed below walks them
        # so, under its own runtime plan.
        try:
            with set_current_device(device):
                recording = recording.laid(
                    profile.for_version(raw.version).state_layouts()
                )
        except NotImplementedError as e:
            waiting.append(e)
        # Each call of a command reads the call's values under its own names.
        values = (
            {
                name + CALL_SUFFIX.format(j): v
                for j in range(recording.calls)
                for name, v in timed.values.items()
            }
            if recording.calls > 1
            else dict(timed.values)
        )
        readers, writers = recording.users()
        try:
            pins, kept_lanes = _resident_lanes(recording, profile, device)
        except NoMemtileHolds as e:
            return Fit(False, "counts", f"{recording.name}: {e}")
        except NotImplementedError as e:
            waiting.append(str(e))
            pins, kept_lanes = {}, ()
        try:
            streams = streams and _reconfigures(
                dataclasses.replace(timed, recording=raw), profile, device
            )
        except NotImplementedError as e:
            waiting.append(str(e))
            streams = False
        # Every configuration holds each kept lane on its memtile.
        on_memtile = Counter[int]()
        for lane in kept_lanes:
            nbytes = lane.count * np.dtype(lane.dtype).itemsize
            on_memtile[lane.column] += -(-nbytes // RESIDENT_ALIGN) * RESIDENT_ALIGN
        held_in = {
            EdgeKind.STREAM: ("a core tile", model.get_local_memory_size(), None),
            EdgeKind.STAGED: (
                (
                    "a memtile"
                    if not on_memtile
                    else "a memtile beside the lanes kept on chip"
                ),
                model.get_mem_tile_size()
                - min(on_memtile[c] for c in range(device.cols)),
                model.get_num_bds(0, mem_row),
            ),
        }
        applied: list[Configuration | Region | Member] = []
        together: dict[int, list[tuple[tuple[tuple[int, ...], ...], Entry]]] = {}
        # Each step's later readers of what it writes, root by root.
        after: list[set[int]] = [set() for _ in recording.steps]
        for root, ws in writers.items():
            for s in set(ws):
                if 0 <= s < len(after):
                    after[s].update(r for r in readers.get(root, []) if r > s)
        # The steps the composer builds regions over, entry by entry.
        gathered: set[int] = set()
        for index, entry in enumerate(profile.entries()):
            turns: tuple[tuple[int, int], ...] = ()
            # A region its image folds is fitted as the fold.
            if isinstance(entry.root, Region) and entry.root.workers:
                alone = Profile()
                alone.add_entry(entry)
                try:
                    with set_current_device(device):
                        folds = composed_folds(prefold, alone)
                except Unresolvable as e:  # IRON's fold, unresolvable here
                    return Fit(False, "counts", f"the fold of its steps: {e}")
                # Not a fold: the composer joins its cores, counted below.
                if folds:
                    matched.add(index)
                    built_or_waiting.add(index)
                    with set_current_device(device):
                        folded = apply_folds(prefold, folds[:1]).steps[
                            folds[0].steps[0]
                        ]
                        refused = refusal(folded.op)
                    if refused is not None and set(placements) != {"sequential"}:
                        waiting.append(
                            f"the sequential placer refuses the fold ({refused}); "
                            f"trying the others is not built yet"
                        )
                    elif refused is not None:
                        return Fit(False, "placer", refused)
                    continue
            # Fitted at the matches the composer builds it at, a carry across
            # a command's calls as the one region over them.
            try:
                region, found, free, apart = _built_matches(recording, entry, gathered)
            except NotImplementedError as e:
                matched.add(index)
                built_or_waiting.add(index)
                waiting.append(e)
                continue
            except Unschedulable as e:
                return Fit(False, "analysis", str(e))
            # Spanned over a command's calls, it is another region than the
            # entry's (``Region.repeated``), at the one match.
            across = region is not entry.root
            if not found:
                # Matching the call's steps as its own splits make them, it
                # gives way to what the profile's other choices made of them:
                # a step run again elsewhere, split otherwise, or folded.
                solo = Profile()
                solo.add_entry(entry)
                try:
                    with set_current_device(device):
                        own = single.ordered(solo, gather=False)
                except NotImplementedError as e:
                    matched.add(index)
                    built_or_waiting.add(index)
                    waiting.append(e)
                    continue
                except Unschedulable as e:
                    return Fit(False, "analysis", str(e))
                if own.occurrences(entry):
                    matched.add(index)
                continue
            matched.add(index)
            apart_from += [(recording.name, a) for a in apart]
            if apart:
                first_apart.setdefault(index, (recording.name, apart[0]))
            # One each of whose matches another's region took gives way.
            if not free:
                continue
            built_or_waiting.add(index)
            found = free
            if isinstance(region, Configuration) and region.by_shape:
                region = region.present(recording.runs(entry))
            match = found[0]
            inside = set(match)
            applied.append(region)
            xclbin = any(
                s.version == recording.version and s.packaging == "xclbin"
                for s in profile.schedules()
            )
            for part in (region, *(() if isinstance(region, Member) else region.parts)):
                if (
                    (xclbin or not device.can_dispatch_full_elf)
                    and isinstance(part, Configuration)
                    and part.teardown
                ):
                    return Fit(
                        False,
                        "analysis",
                        "a configuration torn down after use on an xclbin per "
                        "step, which leaves no configuration to undo",
                    )
                if xclbin and isinstance(part, Configuration) and part.resident:
                    return Fit(
                        False,
                        "analysis",
                        "a configuration keeping buffers on chip on an xclbin per "
                        "step, whose steps each load their own",
                    )
                if (
                    xclbin
                    and part is region
                    and isinstance(part, Region)
                    and not part.edges
                    and len(part.steps()) > 1
                ):
                    compiled = {
                        b.value
                        for b in profile.for_version(recording.version).bindings()
                        if b.how == "compile"
                    }
                    for s in found[0]:
                        op = recording.steps[s].op
                        read = [
                            b.expression.value.name
                            for b in recording.bindings
                            if b.op is op and b.expression.value.name not in compiled
                        ]
                        if read:
                            return Fit(
                                False,
                                "analysis",
                                f"step {s} ({type(op).__name__}) reads per-call "
                                f"value {read[0]!r} at run time, a dispatch parameter "
                                f"on an xclbin per step, which a pack does not carry",
                                held=False,
                            )
            frontier = [o for s in inside for o in after[s] if o not in inside]
            seen = set(frontier)
            # A configuration's parts run in turn, steps outside it between them.
            while frontier and not (
                isinstance(region, Configuration) and region.concurrent is None
            ):
                o = frontier.pop()
                if after[o] & inside:
                    return Fit(
                        False,
                        "analysis",
                        f"its steps are not convex: step {o} "
                        f"({type(recording.steps[o].op).__name__}), outside it, lies "
                        f"on a path between two of them",
                        held=False,
                    )
                frontier += [n for n in after[o] - inside if n not in seen]
                seen |= after[o] - inside
            if isinstance(region, Member):
                waiting.append("fitting an entry rooted at a Member is not built yet")
                continue
            if isinstance(region, Configuration) and region.concurrent is not None:
                together.setdefault(region.concurrent, []).append((found, entry))
            if isinstance(region, Configuration):
                verdict = _configuration_fit(
                    region,
                    found[0],
                    recording,
                    values,
                    after,
                    device,
                    cores_on_array // model.columns(),
                    placements,
                    pins,
                    kept_lanes,
                    streams,
                    torn,
                    designed,
                    (
                        [r for r in recording.runs(entry) if r]
                        if region.by_shape
                        else None
                    ),
                )
                if isinstance(verdict, Fit):
                    return verdict
                waiting += verdict
                if region.concurrent is not None or all(
                    isinstance(p, Member) for p in region.parts
                ):
                    continue
                try:
                    region, turns = in_turn(region, recording.places(found[0]))
                except NotImplementedError as e:
                    waiting.append(e)
                    continue
            if entry.scope.occurrences is not None:
                steps_of = region.steps()
                given = region.step_tunables()[0] if len(steps_of) == 1 else {}
                if given:
                    return Fit(
                        False,
                        "analysis",
                        f"it names runs {list(entry.scope.occurrences)} of "
                        f"{steps_of[0].cls.__name__}'s shape and sets "
                        f"{sorted(given)}: a shape's tunables apply to every run "
                        f"of it, in every version, so one width set must fit "
                        f"every run",
                        held=False,
                    )
            # Built at each of its matches: nested regions run at once beside
            # their siblings, placed as the one region of their steps in the
            # match's recorded order, as a flat one's steps are. Each match
            # analysed other than one before it (its order, its steps' designs,
            # buffers or per-call bindings) is fitted.
            variants, analysed = [], []
            for each in found:
                order, alike = _analysed_alike(recording, each)
                if (order, alike) in analysed:
                    continue
                analysed.append((order, alike))
                try:
                    flat = region.flattened(recording.places(each))
                except Unschedulable as e:
                    return Fit(False, "analysis", str(e))
                variants.append((flat, tuple(each[i] for i in order), each))
            for region, chosen, match in variants:
                found = (chosen,)
                ops = []
                for s, m, own in zip(found[0], region.steps(), region.step_tunables()):
                    # An entry before it naming the step's tunables wins, as
                    # in the build: a kept configuration's widths, say.
                    given = built_tunables.get(s, own)
                    op = recording.steps[s].op
                    try:
                        with set_current_device(device):
                            ops.append(
                                op._with_tunables(
                                    **profile.as_built(op, given, recording.version)
                                ).resolved(device)
                            )
                    except ValueError as e:  # unresolvable or incompatible here
                        return Fit(
                            False,
                            "counts",
                            f"step {s} of its region over steps {list(found[0])}: "
                            f"{m.cls.__name__}{f' at {given}' if given else ''}: {e}",
                        )
                core = {s: min(worker) for worker in region.workers for s in worker}
                links = [
                    (core.get(e.producer, e.producer), core.get(e.consumer, e.consumer))
                    for e in region.edges
                    if e.kind is EdgeKind.CASCADE
                ]
                for p, c in links:
                    if p == c:
                        return Fit(
                            False,
                            "counts",
                            f"a cascade runs from one core to the next; steps "
                            f"{p} and {c} share one",
                        )
                for end, side in ((0, "output"), (1, "input")):
                    ends = Counter(link[end] for link in links)
                    if ends and max(ends.values()) > 1:
                        step, n = ends.most_common(1)[0]
                        return Fit(
                            False,
                            "counts",
                            f"a core has one cascade {side}; step {step}'s takes {n}",
                        )
                following = dict(links)
                reach = cascade_cols + cascade_rows - 1
                for first in following:
                    chain, at = [first], first
                    while at in following and following[at] not in chain:
                        at = following[at]
                        chain.append(at)
                    if at in following or len(chain) > reach:
                        return Fit(
                            False,
                            "counts",
                            f"a cascade chain of {len(chain)} cores"
                            + (", closing a cycle," if at in following else "")
                            + f" runs only east or south, through at most {reach} "
                            f"cores of {device.resolve()}'s {cascade_cols} columns and "
                            f"{cascade_rows} rows",
                        )
                # A step no other is spliced or cascaded into builds as it does
                # alone (``Derivation``), so its cores count before the analysis;
                # with no worker shared, none dissolves. Steps sharing a worker
                # take its first's cores (``Derivation``), so at least the fewest
                # any of them takes alone: refused on that before the analysis.
                alone = None
                try:
                    if not links:
                        with set_current_device(device):
                            built = [designed.cores(op, device) for op in ops]
                        fewest = {
                            s: min(built[t] for t in worker)
                            for worker in region.flattened().workers
                            for s in worker
                        }
                        least = region.cores(
                            [fewest.get(s, k) for s, k in enumerate(built)]
                        )
                        if least > cores_on_array:
                            return Fit(
                                False,
                                "counts",
                                f"its steps take {least} cores"
                                + (" at least" if region.workers else "")
                                + f"; {device.resolve()} has {cores_on_array}",
                            )
                        if not region.workers:
                            alone = built
                    if alone is None or region.cores(alone) <= cores_on_array:
                        if not looked:
                            ceiling, looked = Ceiling.stored(device.name), True
                        derivation = Derivation(
                            region,
                            recording,
                            device,
                            values,
                            None if ceiling is None else ceiling.mixed,
                            found[0],
                            designs=designed,
                        )
                        offset = [
                            e
                            for e, (_, word) in derivation.through.items()
                            if word is not None
                        ]
                        if offset and (xclbin or not device.can_dispatch_full_elf):
                            waiting.append(
                                f"{offset[0]}: {DISSOLVED_PER_CALL_ON_XCLBIN}"
                            )
                            continue
                        alone = [
                            len(recorded.cores) for _, recorded in derivation.recorded
                        ]
                except NoCoreHolds as e:
                    return Fit(False, "analysis", str(e))
                except NotImplementedError as e:
                    waiting.append(e)
                    continue
                except Unresolvable as e:
                    return Fit(
                        False,
                        "analysis",
                        f"its region over steps {list(found[0])} does not resolve: {e}",
                    )
                except Unschedulable as e:
                    return Fit(
                        False,
                        "analysis",
                        f"its region over steps {list(found[0])}: {e}",
                    )
                except Unbounded as e:
                    # Named: the region is analysed at no value of it.
                    return Fit(False, "analysis", str(e))
                needed = region.cores(alone)
                if needed > cores_on_array:
                    return Fit(
                        False,
                        "counts",
                        f"its steps take {needed} cores; {device.resolve()} has "
                        f"{cores_on_array}",
                    )
                plan = region.runtime
                if (
                    plan is not None
                    and plan.waits == "per_channel"
                    and not plan.chained
                ):
                    on_chip = {
                        (p, e.output)
                        for e, p, _ in derivation.wired
                        if e.kind is not EdgeKind.DDR
                    } | {
                        (c, e.input)
                        for e, _, c in derivation.wired
                        if e.kind is not EdgeKind.DDR
                    }
                    for s, ((_, recorded), lanes) in enumerate(
                        zip(derivation.recorded, derivation.lanes)
                    ):
                        owner = {
                            f: name for name, fifos in lanes.items() for f in fifos
                        }
                        tasks = Counter(
                            t.fifo
                            for t in recorded.transfers
                            if t.kind == "fill"
                            and (s, owner.get(t.fifo)) not in on_chip
                        )
                        for fifo, n in tasks.items():
                            if n * plan.chunks > (plan.in_flight or queue):
                                return Fit(
                                    False,
                                    "analysis",
                                    f"step {s} ({type(derivation.ops[s]).__name__}) "
                                    f"fills {fifo.name} from the host in "
                                    f"{n * plan.chunks} tasks a call, "
                                    f"{plan.in_flight or queue} in flight, each "
                                    f"awaited on its own channel: the channel is "
                                    f"reused once a fill reports done, which it does "
                                    f"before its data leaves the shim, not a sure await",
                                )
                position = {s: i for i, s in enumerate(found[0])}
                # Each step's phase as the composer lifts the region's chosen ones
                # past its memory waits and its parts' turns (``composed``).
                phase = region.step_phases(
                    [
                        (position[a], position[b])
                        for a, b in recording.memory_waits(found[0], region.edges)
                    ]
                    + list(turns)
                )
                # A lane's first on-chip reader of several objects a phase after
                # its producer holds the producer's call, whatever depth is chosen
                # (``compose.held_calls``, as the composer builds it): counted as
                # built, below, not at its chosen or least depth.
                wired = {
                    dataclasses.replace(e, producer=p, consumer=c): (e, p, c)
                    for e, p, c in derivation.wired
                }
                with set_current_device(device):
                    later = (
                        []
                        if phase is None
                        else [
                            wired[e]
                            for e in held_calls(
                                [
                                    e
                                    for e in region.edges
                                    if not e.across_calls
                                    and e.kind is not EdgeKind.DDR
                                    and wired[e][0] not in derivation.read_through
                                ],
                                sorted(range(len(found[0])), key=found[0].__getitem__),
                                {
                                    k: array.op
                                    for k, (array, _) in enumerate(derivation.recorded)
                                },
                                dict(enumerate(phase)),
                                set(keeps(recording, derivation.match, region)),
                                {(c, name) for c, name, _ in derivation.slices},
                            )
                        ]
                    )
                unplaceable = []
                for edge, p, c in derivation.wired:
                    if edge.depth is None or (edge, p, c) in later:
                        continue
                    why = _held_past(
                        derivation, edge, (p, c), edge.depth, held_in, locks
                    )
                    if why is not None:
                        return Fit(False, "counts", why)
                # An edge with no chosen depth is built at least one object deep.
                # A core's channels shared by packets wait at the placer, after
                # what the analysis refuses.
                try:
                    why = _bds_past(
                        derivation,
                        {e: e.depth or 1 for e, _, _ in derivation.wired},
                        core_bds,
                        core_channels,
                        model.get_local_memory_size(),
                        (model.get_mem_tile_size(), model.get_num_bds(0, mem_row)),
                    )
                except NotImplementedError as e:
                    why = None
                    unplaceable.append(str(e))
                # Past a core's locks is refused whatever its channels wait on.
                why = why or _locks_past(derivation, core_locks)
                if why is not None:
                    return Fit(False, "counts", why)
                for edge, p, c in derivation.wired:
                    if edge.kind is not EdgeKind.STAGED or edge.across_calls:
                        continue
                    (source,) = [
                        b
                        for b in derivation.recorded[p][0].op.buffers
                        if b.name == edge.output
                    ]
                    (sink,) = [
                        b
                        for b in derivation.recorded[c][0].op.buffers
                        if b.name == edge.input
                    ]
                    try:
                        with set_current_device(device):
                            Staging(source, sink)
                    except PastMemtile as e:
                        return Fit(False, "counts", str(e))
                    except Unstageable:
                        # Staging's other refusals are the composer's, at the placer.
                        continue
                # Restages held in L1, on the cores their two steps share.
                on_cores: list[tuple[Edge, int, int]] = []
                # A region with no edge or inflow hands nothing on-chip: nothing to
                # analyse.
                if region.edges or region.inflows:
                    try:
                        analysis = derivation.analysis()
                    except NotImplementedError as e:
                        waiting.append(e)
                        continue
                    except Unschedulable as e:
                        return Fit(
                            False,
                            "analysis",
                            f"its region over steps {list(found[0])}: {e}",
                        )
                    if analysis.why is not None:
                        return Fit(False, "analysis", analysis.why)
                    # One image serves every call: its edges balance at each value
                    # the recording admits, not the call's alone.
                    unbalanced = waits = None
                    for name in sorted(v.name for v in recording.values):
                        admitted = recording.value_range(name)
                        if admitted is None:
                            continue
                        points = derivation.balanced_at(name, *admitted)
                        if points is None:
                            waits = waits or (
                                f"holding its balance over {name} in "
                                f"{list(admitted)} takes more than {BALANCED_POINTS} "
                                f"analyses; it waits"
                            )
                            continue
                        for at in points:
                            if values.get(name) == at:
                                continue
                            try:
                                why = (
                                    Derivation(
                                        region,
                                        recording,
                                        device,
                                        {**values, name: at},
                                        derivation.rates,
                                        derivation.match,
                                        designs=designed,
                                    )
                                    .analysis()
                                    .why
                                )
                            except NotImplementedError as e:
                                waits = waits or f"at {name} = {at}, {e}"
                                continue
                            if why is not None:
                                unbalanced = f"at {name} = {at}, {why}"
                                break
                        if unbalanced is not None:
                            break
                    if unbalanced is not None:
                        return Fit(False, "analysis", unbalanced)
                    if waits is not None:
                        waiting.append(waits)
                        continue
                    for edge, p, c in derivation.wired:
                        if edge.kind not in (EdgeKind.STREAM, EdgeKind.CASCADE):
                            continue
                        # A broadcast's lanes meet as they are, each read by
                        # several: a cascade's relay is one of them.
                        shape = analysis.hand_off[edge]
                        held = edge.kind is EdgeKind.STREAM and any(
                            {p, c} <= set(group) for group in region.workers
                        )
                        # Held on one worker, a joined output's cores a reader is
                        # not spliced into, and lanes meeting in order, object for
                        # object, but in objects of another shape, are restaged
                        # all the same (compose.fused_configuration).
                        if shape in (HandOff.EQUAL, HandOff.BROADCAST):
                            if not held or edge in derivation.spliced:
                                continue
                        if (
                            shape in (HandOff.EQUAL, HandOff.BROADCAST)
                            and (p, edge.output) not in derivation.per_core
                        ):
                            (made,) = [
                                b
                                for b in derivation.recorded[p][0].op.buffers
                                if b.name == edge.output
                            ]
                            (read,) = [
                                b
                                for b in derivation.recorded[c][0].op.buffers
                                if b.name == edge.input
                            ]
                            if (
                                made.lanes != read.lanes
                                or math.prod(made.obj_shape)
                                != math.prod(read.obj_shape)
                                or read.mismatch(made, derivation.device) is None
                            ):
                                continue
                        if held:
                            on_cores.append((edge, p, c))
                            continue
                        return Fit(
                            False,
                            "analysis",
                            f"{edge} is a {edge.kind.value}, whose lanes meet as "
                            f"they are; its {shape.value} hand-off needs a restage",
                        )
                    # Below its least depth an edge deadlocks however deep the rest.
                    chosen = {
                        e: e.depth
                        for e in [
                            *(e for e, _, _ in derivation.wired),
                            *(i for i, _ in derivation.fed),
                        ]
                        if e.depth is not None
                        and e in analysis.channels
                        and e not in [edge for edge, _, _ in later]
                    }
                    below = [
                        f"{e} is held {depth} deep, below its least depth, "
                        f"{analysis.min_depth[e]}"
                        for e, depth in chosen.items()
                        if e in analysis.min_depth and depth < analysis.min_depth[e]
                    ]
                    if below:
                        return Fit(
                            False,
                            "analysis",
                            f"at its chosen depths, it deadlocks: {below[0]}",
                        )
                    why = analysis.deadlock(chosen)
                    if why is not None:
                        return Fit(False, "analysis", f"at its chosen depths, it {why}")
                    # An edge with no chosen depth runs at no less than the
                    # analysis's least: what it is built at must hold that.
                    for edge, p, c in derivation.wired:
                        least = analysis.min_depth.get(edge)
                        if (
                            edge.depth is not None
                            or least is None
                            or (edge, p, c) in later
                        ):
                            continue
                        why = _held_past(
                            derivation, edge, (p, c), least, held_in, locks
                        )
                        if why is not None:
                            return Fit(
                                False,
                                "analysis",
                                f"at the least depth it runs at, {why}",
                            )
                kept = keeps(recording, derivation.match, region)
                # Every restage is counted: one past a core's memory, descriptors
                # or locks is refused whatever another waits on. One past its
                # channels is refused only where none waits: what shares a core's
                # channel (packets, turns) is not counted yet, so that count is no
                # lower bound to set against a wait.
                past, unbuilt = [], []
                for edge, p, c in on_cores:
                    try:
                        counted = _restaged_on_cores(
                            derivation, edge, (p, c), (p, edge.output) in kept, model
                        )
                    except NotImplementedError as e:
                        unbuilt.append(str(e))
                        continue
                    if counted is not None:
                        past.append(counted)
                for edge in derivation.spliced:
                    try:
                        counted = _spliced_on_cores(derivation, edge, model)
                    except NotImplementedError as e:
                        unbuilt.append(str(e))
                        continue
                    if counted is not None:
                        past.append(counted)
                # A reader of several objects a phase after its producer, its
                # lane's first not kept, holds the producer's call whatever depth
                # is chosen (``later``): counted as built. Restaged in a staged
                # fusion, in the memtile pools (Staging's later), each round a
                # descriptor for each end joined in and each sent out; else the
                # reader's own end on its core, filled by DMA. Past either, the
                # call could still wait elsewhere, which the composer does not
                # build; nor does it build a restage read a phase later for a
                # reader holding no call (not its output's first, or kept).
                staged = EdgeKind.STAGED in {
                    e.kind for e in region.edges if not e.across_calls
                } or any(i.kind is EdgeKind.STAGED for i in region.inflows)
                for edge, p, c in derivation.wired:
                    (source,) = [
                        b
                        for b in derivation.recorded[p][0].op.buffers
                        if b.name == edge.output
                    ]
                    (sink,) = [
                        b
                        for b in derivation.recorded[c][0].op.buffers
                        if b.name == edge.input
                    ]
                    if (edge, p, c) not in later:
                        if (
                            phase is not None
                            and phase[c] > phase[p]
                            and edge.kind is EdgeKind.STAGED
                            and not edge.across_calls
                            and (c, edge.input)
                            not in {(k, name) for k, name, _ in derivation.slices}
                            and not all(
                                n <= math.prod(sink.obj_shape)
                                for n in sink.moved_per_lane(device).values()
                            )
                            and sink.mismatch(source, device) is not None
                        ):
                            unbuilt.append(
                                f"{edge} is read a phase after it is written, "
                                f"restaged for a reader not its output's first: its "
                                f"memtile takes the call in the producer's objects at "
                                f"its end in; holding the call elsewhere is not built "
                                f"yet"
                            )
                        continue
                    written = math.prod(source.obj_shape)
                    call = max(
                        -(-n // written) for n in source.moved_per_lane(device).values()
                    )
                    item = bfp.itemsize(source.dtype)
                    unplaced = None
                    if not staged or sink.mismatch(source, device) is None:
                        depth = max(edge.depth or 0, call)
                        where, tile = (
                            f"its reader's end holds {depth} objects",
                            "a core tile",
                        )
                        counts = [
                            (
                                "bytes",
                                depth * written * item,
                                model.get_local_memory_size(),
                            ),
                            ("buffer descriptors", depth, core_bds),
                            ("objects", depth, locks),
                        ]
                    else:
                        try:
                            with set_current_device(derivation.device):
                                staging = Staging(source, sink, later=True)
                        except Unstageable:
                            continue  # fit's Staging counts and the composer refuse it
                        pools = staging.pooled(edge.depth)
                        holds = staging.memory(pools)
                        descriptors = staging.descriptors(pools)
                        unplaced = staging.unplaced(pools)
                        where = f"its memtile pools hold {max(pools)} rounds"
                        tile = "a memtile"
                        counts = [
                            ("bytes", holds, held_in[EdgeKind.STAGED][1]),
                            (
                                "buffer descriptors",
                                descriptors,
                                held_in[EdgeKind.STAGED][2],
                            ),
                            ("rounds", max(pools), locks),
                        ]
                    over = [
                        (
                            f"{n} {what}; {tile} has {most}"
                            if what in ("bytes", "buffer descriptors")
                            else f"more {what} than a lock counts ({most})"
                        )
                        for what, n, most in counts
                        if n > most
                    ] + ([unplaced] if unplaced is not None else [])
                    if over:
                        unbuilt.append(
                            f"{edge} is read a phase after it is written: {where}, "
                            f"{over[0]}; holding the call elsewhere is not built yet"
                        )
                firm = [why for what, why in past if not what.endswith("channels")]
                if firm:
                    return Fit(False, "counts", firm[0])
                if unbuilt:
                    waiting.append(unbuilt[0])
                    continue
                if past:
                    return Fit(False, "counts", past[0][1])
                for edge, p, c in derivation.wired:
                    made = derivation.obj_elements[p].get(edge.output)
                    taken = derivation.obj_elements[c].get(edge.input)
                    if (
                        edge.kind not in (EdgeKind.STREAM, EdgeKind.CASCADE)
                        or made is None
                        or taken is None
                        or made == taken
                        or edge in [e for e, _, _ in on_cores]
                        or edge in derivation.read_through
                    ):
                        continue
                    # One fifo delivers the producer's objects as the reader's
                    # (the dialect's asymmetric fifo), either a whole number of the
                    # other: a stream from one core to another, read nowhere else,
                    # in a region the composer streams
                    # (``compose.fused_configuration``).
                    if edge.kind is EdgeKind.CASCADE:
                        why = "the cascade carries one object size"
                    elif made % taken and taken % made:
                        why = (
                            "an asymmetric fifo's ends each take a whole number of "
                            "the other's objects"
                        )
                    elif EdgeKind.STAGED in {e.kind for e in region.edges}:
                        why = "beside staged edges the composer stages it too"
                    elif any({p, c} <= set(group) for group in region.workers):
                        why = "on one worker its two ends are one buffer"
                    elif (p, edge.output) in kept or (
                        sum(
                            (q, e.output) == (p, edge.output)
                            for e, q, _ in derivation.wired
                        )
                        > 1
                    ):
                        why = "read elsewhere too, its fifo has one object size"
                    else:
                        why = None
                    if why is not None:
                        unplaceable.append(
                            f"{edge}: a {edge.kind.value} whose ends' objects differ "
                            f"({made} elements and {taken}) is not built yet: {why}"
                        )
                kinds = {e.kind for e in region.edges if not e.across_calls}
                if "sequential" not in placements:
                    unplaceable.append(
                        "placing with anything but the sequential placer is not built yet"
                    )
                # The placer takes its steps as they run: an order may have moved
                # them from the recorded order the region's indices follow.
                position = {s: i for i, s in enumerate(found[0])}
                running = sorted(range(len(found[0])), key=found[0].__getitem__)
                to = {k: n for n, k in enumerate(running)}
                # The composer's own phases, chosen ones lifted past what the
                # region names no edge for, as its steps run, and its DDR edges'
                # fills; a region it composes as no fusion (one step) keeps its
                # chosen phases.
                chosen = region.step_phases()
                phases = None if chosen is None else tuple(chosen[k] for k in running)
                filled: tuple[tuple[int, str, int], ...] = ()
                hoisted: tuple[tuple[int, str], ...] = ()
                # Each edge with no chosen depth at the least the build reads it at.
                least: dict[tuple[int, str, int, str], int] = {}
                if not unplaceable:
                    alone = Profile()
                    if not across:
                        # Composed at the match fit chose, not at those another
                        # entry takes.
                        every = recording.occurrences(
                            dataclasses.replace(
                                entry,
                                scope=dataclasses.replace(
                                    entry.scope, occurrences=None
                                ),
                            )
                        )
                        alone.add_entry(
                            dataclasses.replace(
                                entry,
                                scope=dataclasses.replace(
                                    entry.scope, occurrences=(every.index(match),)
                                ),
                            )
                        )
                    else:
                        alone.add_entry(entry)
                    try:
                        with set_current_device(device):
                            _, fused = composed(recording, alone, device)
                        for f in fused:
                            if set(f.steps) == set(found[0]):
                                placed.append(f)
                                phases, filled = f.phases, f.filled
                                hoisted = f.hoisted
                                least = {
                                    (
                                        to[position[e.producer]],
                                        e.output,
                                        to[position[e.consumer]],
                                        e.input,
                                    ): depth
                                    for e, depth in zip(f.edges, f.least)
                                    if depth is not None
                                }
                    except NotImplementedError as e:
                        unplaceable.append(str(e))
                    except ValueError as e:
                        # One image serves every call: its depths hold at every
                        # value it is built for, so one bounded nowhere refuses it.
                        return Fit(False, "analysis", str(e))
                if unplaceable:
                    waiting += unplaceable
                    continue
                # A fill hoisted a phase early lands each lane's call in a
                # memtile pool, which forwards it to the lane's core. A pool no
                # deeper than a lock counts is walked whole, a descriptor id an
                # end; a deeper one takes an id an object at either end, from
                # the ids its channel shares. The tile's ends together are the
                # placer's to count (aie-objectfifo-allocate).
                walked = model.get_max_lock_value()
                shared = max(
                    last - first
                    for first, last in (
                        model.get_bd_id_range_for_channel(0, mem_row, c)
                        for c in range(
                            model.get_num_dest_switchbox_connections(
                                0, mem_row, WireBundle.DMA
                            )
                        )
                    )
                )
                for s, name in hoisted:
                    op = derivation.ops[position[s]]
                    (buffer,) = [b for b in op.buffers if b.name == name]
                    per_object = math.prod(buffer.obj_shape)
                    item = buffer.nbytes // buffer.elements
                    for lane, moved in buffer.moved_per_lane(device).items():
                        pool = -(-moved // per_object)
                        pooled = pool * per_object * item
                        if pooled > model.get_mem_tile_size() or (
                            pool > walked and pool > shared
                        ):
                            return Fit(
                                False,
                                "counts",
                                f"step {s} ({type(op).__name__}) fills {name} a phase "
                                f"early, its lane {lane}'s call into a memtile pool of "
                                f"{pool} objects, {pooled} bytes; a memtile holds "
                                f"{model.get_mem_tile_size()} bytes, and a pool past "
                                f"{walked} objects is not walked whole, each end "
                                f"taking a descriptor id an object of the {shared} its "
                                f"channel shares",
                            )
                ordered = [
                    (position[a], position[b])
                    for a, b in recording.memory_waits(found[0], region.edges)
                ] + list(turns)
                tried = [s for s in placements if s in BUILT_PLACERS]
                # As the composer builds it: an inflow restaged makes it staged.
                if EdgeKind.STAGED in kinds or any(
                    i.kind is EdgeKind.STAGED for i in region.inflows
                ):
                    placed_as = FusionKind.STAGED
                elif kinds or ordered:
                    placed_as = FusionKind.STREAM
                else:
                    placed_as = FusionKind.PACK if region.inflows else None
                # Its transfers cut and burst as its plan chooses, so the
                # composition issues them as the build does (``OperatorRuntime``).
                plan = region.runtime or RuntimePlan()
                access = {
                    name: value
                    for name, value in (
                        ("transfer_bytes", plan.transfer_bytes),
                        ("burst_length", plan.burst),
                        ("transfer_chunks", None if plan.chunks == 1 else plan.chunks),
                        ("transfers_in_flight", plan.in_flight),
                    )
                    if value
                }
                with set_current_device(device):
                    try:
                        placed_ops = [
                            op.replace(**access).resolved(device) if access else op
                            for op in derivation.ops
                        ]
                        refused = group_fit_verdict(
                            [placed_ops[k] for k in running],
                            kind=placed_as,
                            # A carry across calls is filled and drained
                            # around the call, as the composer builds it; the
                            # rest keep their kinds and depths, as the build's.
                            edges=[
                                dataclasses.replace(
                                    e, producer=to[e.producer], consumer=to[e.consumer]
                                )
                                for e in region.edges
                                if e.kind is not EdgeKind.DDR and not e.across_calls
                            ],
                            kept=[(to[p], output) for p, output in kept],
                            waits=[
                                *(
                                    (to[e.producer], to[e.consumer])
                                    for e in region.edges
                                    if e.kind is EdgeKind.DDR and not e.across_calls
                                ),
                                *((to[a], to[b]) for a, b in ordered),
                            ],
                            # A step alone on a worker is a step on its own cores.
                            workers=tuple(
                                tuple(to[s] for s in g)
                                for g in region.workers
                                if len(g) > 1
                            ),
                            phases=phases,
                            placers=tuple(BUILT_PLACERS[s] for s in tried),
                            slices=[(to[c], i, at) for c, i, at in derivation.slices],
                            filled=[
                                (to[position[s]], name, depth)
                                for s, name, depth in filled
                            ],
                            inflows=[
                                (to[first], into, to[i.consumer], i.input, i.depth)
                                for first, into, i in region.shared_reads(ordered)
                            ],
                            bypassed=[
                                (to[e.producer], e.output, to[e.consumer], e.input)
                                for e in derivation.bypassed
                            ],
                            least=least,
                            held=kept_lanes,
                            streams=streams,
                            hoisted=[(to[position[s]], name) for s, name in hoisted],
                        )
                    except NotImplementedError as e:
                        waiting.append(e)
                        continue
                    except DescriptorRefused as e:
                        return Fit(False, "placer", f"composing it: {e}")
                if refused is None:
                    continue
                # More memtile ends than channels, or a core tile's own DMA past
                # its locks or descriptors: no placer places it.
                if MEMTILE_PAST in refused or CORE_PAST in refused:
                    return Fit(False, "counts", refused)
                # Past them only with ends between two cores, or an out-of-order
                # channel no core replenishes: a wait, naming them.
                if CORE_NEIGHBOURS in refused or UNREPLENISHED in refused:
                    waiting.append(refused)
                    continue
                untried = [s for s in placements if s not in BUILT_PLACERS]
                if untried:
                    waiting.append(
                        f"the placer refuses it under {', '.join(tried)} ({refused}); "
                        f"trying {', '.join(untried)} is not built yet: the build places "
                        f"only as {', '.join(BUILT_PLACERS)} do"
                    )
                else:
                    return Fit(False, "placer", refused)
        for group, at_once in together.items():
            packed = {s for matches, _ in at_once for m in matches for s in m}
            # Their one pack gives way to a region over any of its steps.
            if gathered & packed:
                continue
            # Every step of every match runs at once in it.
            refused = _independent(
                [(s,) for s in sorted(packed)],
                after,
                recording,
                f"configurations concurrent as {group}",
            )
            if refused is not None:
                return refused
            alone = Profile()
            for _, entry in at_once:
                alone.add_entry(entry)
            try:
                with set_current_device(device):
                    tunables, packs = composed(recording, alone)
            except NotImplementedError as e:
                waiting.append(e)
                continue
            tried = [s for s in placements if s in BUILT_PLACERS]
            untried = [s for s in placements if s not in BUILT_PLACERS]
            for pack in packs:
                if not tried:
                    waiting.append(
                        f"placing steps {pack.steps} at once under "
                        f"{', '.join(untried)} is not built yet: the build places "
                        f"only as {', '.join(BUILT_PLACERS)} do"
                    )
                    continue
                with set_current_device(device):
                    ops = [
                        recording.steps[s]
                        .op._with_tunables(**tunables.get(s, {}))
                        .resolved(device)
                        for s in pack.steps
                    ]
                    refused = group_fit_verdict(
                        ops,
                        kind=FusionKind.PACK,
                        placers=tuple(BUILT_PLACERS[s] for s in tried),
                        held=kept_lanes,
                        streams=streams,
                    )
                if refused is not None and untried:
                    waiting.append(
                        f"the placer refuses steps {pack.steps} at once under "
                        f"{', '.join(tried)} ({refused}); trying "
                        f"{', '.join(untried)} is not built yet"
                    )
                elif refused is not None:
                    return Fit(False, "placer", refused)
        # A step no entry names builds as its own configuration, holding the kept lanes.
        if kept_lanes:
            entered = {
                s
                for entry in profile.entries()
                for steps in recording.runs(entry)
                for s in steps
            }
            alone: dict[Hashable, Operator] = {}
            with set_current_device(device):
                for s, step in enumerate(recording.steps):
                    if s not in entered and not step.op.reference_only:
                        op = step.op.resolved(device)
                        alone.setdefault(op.design_key(), op)
                for op in alone.values():
                    refused = group_fit_verdict([op], held=kept_lanes, streams=streams)
                    if refused is None:
                        continue
                    why = (
                        f"{type(op).__name__} beside the lanes kept on chip: {refused}"
                    )
                    if set(placements) != {"sequential"}:
                        waiting.append(
                            f"the sequential placer refuses {why}; trying "
                            f"{', '.join(s for s in placements if s != 'sequential')} "
                            f"is not built yet"
                        )
                    else:
                        return Fit(False, "placer", why)
        carried = recording.carried()
        for number, schedule in enumerate(profile.schedules()):
            if schedule.version != recording.version:
                continue
            scheduled.add(number)
            for what, kept in (
                ("overlapping calls", schedule.calls_overlapped),
                (f"a merge of calls into {schedule.size!r}", schedule.size),
            ):
                if kept and carried:
                    root, w = carried[0]
                    return Fit(
                        False,
                        "analysis",
                        f"{what} breaks a dependence: step {w} "
                        f"({type(recording.steps[w].op).__name__}) writes {root}, "
                        f"which outlasts the call, so a call depends on the one "
                        f"before",
                    )
            if schedule.calls_per_command > 1:
                if recording.calls > 1:
                    words, _ = _words(recording, share=True, extents=False)
                    if len(words) > SCRATCHPAD_WORDS:
                        return Fit(
                            False,
                            "counts",
                            f"its {schedule.calls_per_command} calls a command "
                            f"write {len(words)} scratchpad words; a command's "
                            f"scratchpad holds {SCRATCHPAD_WORDS}",
                        )
            waiting += [
                f"building a schedule's {what} is not built yet"
                for what, kept in (
                    ("calls overlapped", schedule.calls_overlapped),
                    ("versions interleaved", schedule.interleave_with),
                )
                if kept
            ]
            if schedule.commands_in_flight != 1 and (
                schedule.packaging == "xclbin" or not device.can_dispatch_full_elf
            ):
                # Each dispatch runs every command's in turn: what a later step
                # writes for the next call would reach its earlier steps late.
                if carried:
                    root, w = carried[0]
                    waiting.append(
                        f"building a schedule's commands in flight on an xclbin "
                        f"per step holding {root}, which step {w} "
                        f"({type(recording.steps[w].op).__name__}) writes, from "
                        f"one call to the next is not built yet"
                    )
                if recording.host:
                    waiting.append(
                        "building a schedule's commands in flight on an xclbin "
                        "per step around a host step is not built yet"
                    )
    for index, (name, steps) in first_apart.items():
        if index not in built_or_waiting:
            return Fit(
                False,
                "analysis",
                f"no match of it is gatherable: its steps at {list(steps)} of "
                f"{name} run apart, a step outside them on a path between two",
                held=False,
            )
    # A width left to the placer was placed with its pack, above.
    for group, at_once in concurrent.items():
        taken = sum(c.columns for c in at_once if c.columns is not None)
        if len(at_once) > 1 and taken > model.columns():
            return Fit(
                False,
                "placer",
                f"the configurations running at once as {group} take {taken} "
                f"columns; {device.resolve()} has {model.columns()}, so they cannot "
                f"be disjoint",
            )
    unmatched = [e for n, e in enumerate(profile.entries()) if n not in matched]
    unmatched += [
        s for n, s in enumerate(profile.substitutions()) if n not in substituting
    ]
    if unmatched:
        raise ValueError(f"{unmatched[0]} matches none of the calls' steps")
    unscheduled = [s for n, s in enumerate(profile.schedules()) if n not in scheduled]
    if unscheduled:
        raise ValueError(f"{unscheduled[0]} schedules none of the calls' versions")
    if waiting:
        first = waiting[0]
        if isinstance(first, NotImplementedError):
            raise first
        raise NotImplementedError(first)
    return Fit(True, apart=tuple(apart_from), fused=tuple(placed))


def _reached(steps: Sequence[int], after: Sequence[set[int]]) -> set[int]:
    """Return ``steps`` and every step on a path (``after``, each step's later readers) from one of them."""
    reached = set(steps)
    frontier = list(steps)
    while frontier:
        found = after[frontier.pop()] - reached
        reached |= found
        frontier += found
    return reached


def _independent(
    spans: Sequence[tuple[int, ...]],
    after: Sequence[set[int]],
    recording: Recording,
    what: str,
) -> Fit | None:
    """Return the refusal of ``spans``, steps run at once as ``what``, where a step of one is on a path from another's; None where they are independent."""
    for k, span in enumerate(spans):
        reached = _reached(span, after)
        for j, other in enumerate(spans):
            depends = sorted(reached & set(other)) if j != k else []
            if depends:
                return Fit(
                    False,
                    "analysis",
                    f"{what} run at once, but step {depends[0]} "
                    f"({type(recording.steps[depends[0]].op).__name__}) depends on "
                    f"steps {span}: what runs at once must be independent, no "
                    f"written data shared",
                )
    return None


def _untiled(
    boxes: Sequence[tuple[tuple[int, int], ...]], space: Sequence[tuple[int, int]]
) -> str | None:
    """Return how ``boxes``, ranges of per-call values, fail to tile ``space``, the values a call may take; None where they tile it.

    Each lies inside it, none overlaps another, and together they hold as
    many values as it does, so no value is left out.
    """
    for box in boxes:
        if len(box) != len(space):
            return f"a range names {len(box)} values, not {len(space)}"
        if any(
            lo > hi or lo < least or hi > most
            for (lo, hi), (least, most) in zip(box, space)
        ):
            return f"{box} is not within {tuple(space)}"
    for a, b in itertools.combinations(boxes, 2):
        if all(max(x[0], y[0]) <= min(x[1], y[1]) for x, y in zip(a, b)):
            return f"{a} and {b} overlap"
    held = sum(math.prod(hi - lo + 1 for lo, hi in box) for box in boxes)
    whole = math.prod(most - least + 1 for least, most in space)
    if held != whole:
        return f"they hold {held} of the {whole} values within {tuple(space)}"
    return None


def _built_matches(recording: Recording, entry: Entry, gathered: set[int]) -> tuple[
    Configuration | Region | Member,
    tuple[tuple[int, ...], ...],
    tuple[tuple[int, ...], ...],
    tuple[tuple[int, ...], ...],
]:
    """Return what ``entry`` is built as in ``recording``, its matches, those the composer builds it at, and those no order gathers.

    ``recording`` as its schedule runs it (``Recording.scheduled``). A carry across a command's calls is built as the one region over its
    calls (``Recording.spanned``). Otherwise a region, or a configuration
    holding regions (the composer builds it as the region of its parts in
    turn), is built at each match no entry before it took a step of
    (``gathered``, which this adds to) and an order gathers: the composer
    runs the others apart. ``fit`` and ``candidates`` read the same
    matches through this.

    Raises:
        NotImplementedError: ``spanned`` does not build the carry yet.
        Unschedulable: ``spanned`` refuses it.
    """
    root = entry.root
    spanned = recording.spanned(entry)
    if spanned is not None:
        root, every = spanned[0], (spanned[1],)
    else:
        every = recording.occurrences(entry)
    if not isinstance(root, Region) and (
        not isinstance(root, Configuration)
        or all(isinstance(p, Member) for p in root.parts)
    ):
        return root, every, every, ()
    free, apart = [], []
    for match in every:
        if gathered & set(match):
            continue
        if (
            spanned is None
            and len(match) > 1
            and not recording.gatherable(sorted(match))
        ):
            apart.append(match)
            continue
        free.append(match)
        gathered.update(match if len(match) > 1 else ())
    return root, every, tuple(free), tuple(apart)


def _analysed_alike(
    recording: Recording, match: Sequence[int]
) -> tuple[list[int], tuple]:
    """Return the order ``match``'s places give its steps, and what a region's analysis and build read off them there.

    Each step in that order: its design (``Operator.design_key``), its
    per-call bindings, and each buffer it names: its size, its offset from
    the match's first in that buffer (layers sliced from one stacked buffer
    alike) and within the shim's address granule (``SHIM_ADDRESS_ALIGNMENT``:
    a misaligned layer builds apart from an aligned one), the match's first
    buffer that is it (which steps share one), and
    whether the host holds it or a step outside the match reads it (a drain
    kept beside the region's own). Two matches alike in all analyse and
    build alike, so one stands for the other.
    """
    places = recording.places(match)
    order = sorted(range(len(match)), key=places.__getitem__)
    steps = [recording.steps[match[i]] for i in order]
    readers, _ = recording.users()
    refs = [ref for step in steps for ref in step.refs()]
    roots = list(dict.fromkeys(ref.root for ref in refs))
    first = {root: min(ref.start for ref in refs if ref.root == root) for root in roots}
    visible = {
        root: root in recording.held
        or any(r not in match for r in readers.get(root, []))
        for root in roots
    }
    return order, tuple(
        (
            step.op.design_key(),
            tuple(
                sorted(
                    (b.member.name, repr(b.expression))
                    for b in recording.bindings
                    if b.op is step.op
                )
            ),
            tuple(
                (
                    ref.nbytes,
                    ref.start - first[ref.root],
                    ref.start % SHIM_ADDRESS_ALIGNMENT,
                    roots.index(ref.root),
                    visible[ref.root],
                )
                for ref in step.refs()
            ),
        )
        for step in steps
    )


def _held_past(
    derivation: Derivation,
    edge: Edge,
    ends: tuple[int, int],
    depth: int,
    held_in: Mapping[EdgeKind, tuple[str, int, int | None]],
    locks: int,
) -> str | None:
    """Return why ``edge``, ``depth`` objects deep, is past where it is held: a tile's memory or descriptors, or a lock's count; else None.

    A fifo end of ``depth`` objects starts its producer's lock at that many
    free ones, so a lock's range bounds it as a tile's memory does. A staged
    edge whose lanes do not meet as they are is restaged, as the composer
    restages it (``Operand.feed``), its memtile pooling ``Staging``'s rounds
    (``Staging.pooled``): the rounds its chosen depth takes, else its
    default, which must hold the ``depth`` the analysis needs. Each pool's
    round takes a lock count, and a buffer descriptor for each end it joins
    in and each it sends out, each end's from the ids its memtile channel
    submits (``Staging.unplaced``). One whose lanes meet is held at its
    reader's end in a core tile, as a stream is.

    A join nested in levels (``Staging.joined``: more ends than a memtile
    takes, or read out by a walk) holds a pool at each level, each level a
    link on a memtile of its own placement. Counted per placed level, the
    outermost holds the most, a whole round a slot: a lower bound however
    placed. Where the placer puts two levels on one memtile, its buffer
    allocation, in fit's placer stage (``places``), counts their sum.

    Args:
        derivation: The region's derivation.
        edge: The edge.
        ends: Its producer's and consumer's steps in ``derivation``.
        depth: The objects in flight from its producer.
        held_in: Per edge kind, the tile that holds it, its memory and its
            buffer descriptors (None where not counted).
        locks: A lock's most count.
    """
    producer, consumer = ends
    # Spliced, an edge holds each core's own tile.
    elements = (
        int(np.prod(derivation.spliced[edge][0][2].shape))
        if edge in derivation.spliced
        else derivation.obj_elements[producer].get(edge.output)
    )
    if edge.kind not in held_in or elements is None:
        return None
    tile, memory, bds = held_in[edge.kind]
    (source,) = [b for b in derivation.ops[producer].buffers if b.name == edge.output]
    held = depth * elements * np.dtype(source.dtype).itemsize
    pooled = descriptors = depth
    unplaced = None
    if edge.kind is EdgeKind.STAGED and edge not in derivation.spliced:
        (made,) = [
            b
            for b in derivation.recorded[producer][0].op.buffers
            if b.name == edge.output
        ]
        (taken,) = [
            b
            for b in derivation.recorded[consumer][0].op.buffers
            if b.name == edge.input
        ]
        if taken.mismatch(made, derivation.device) is None:
            tile, memory, bds = held_in[EdgeKind.STREAM]
            staging = None
        else:
            try:
                with set_current_device(derivation.device):
                    staging = Staging(made, taken)
            except Unstageable:
                # Its refusals are fit's Staging counts' and the composer's.
                staging = None
        if staging is not None:
            built = staging.pooled(edge.depth)
            for needs, pool in zip(staging.pooled(depth), built, strict=True):
                if needs > pool:
                    return (
                        f"{edge} holds {depth} objects, {needs} rounds; with no "
                        f"chosen depth {tile} pools {pool}"
                    )
            pooled = max(built)
            held = staging.memory(built)
            descriptors = staging.descriptors(built)
            unplaced = staging.unplaced(built)
    held_as = f"{depth} objects" + (
        "" if pooled == depth else f" in {pooled} rounds of {tile}'s pool"
    )
    if held > memory:
        return f"{edge} holds {held_as}, {held} bytes; {tile} holds {memory}"
    if bds is not None and descriptors > bds:
        return (
            f"{edge} holds {held_as}, {descriptors} buffer descriptors; {tile} has "
            f"{bds}"
        )
    if unplaced is not None:
        return f"{edge} holds {held_as}: {unplaced}"
    if pooled > locks:
        return f"{edge} holds {held_as}, more than a lock counts ({locks})"
    return None


def _takes_turns(handle: ObjectFifoHandle) -> bool:
    """Return whether ``handle``'s end may take turns on one of its core's channels with others, as the placer gives them.

    Its peer is a memtile link and the dialect lets its fifo take turns
    (``object_fifo_can_take_turns``).
    """
    producer, *consumers = handle.all_of_endpoints()
    peer = producer if handle.handle_type == "cons" else consumers[0]
    return isinstance(peer, ObjectFifoLink) and object_fifo_can_take_turns(
        handle.object_fifo.op.operation
    )


def _spliced_on_cores(
    derivation: Derivation, edge: Edge, model
) -> tuple[str, str] | None:
    """Return the channels a core ``edge``'s splice is past under every placement, and why; else None.

    Each core runs its producer's body and the spliced step's stage
    (``Derivation.spliced``): a fifo with an end off the array or in a
    memtile takes a channel on it, one both ends of which it holds none.
    Ends that may take turns (``_takes_turns``) hold one channel between
    them, as ``_bds_past`` counts ends of several steps' programs on one
    core, the placer stage deciding. Past a core's channels by its
    producer's own fifos, it is refused; past them only with the stage's,
    it waits: the stage's fifos may share a channel with them over packets,
    which is not counted yet.

    Args:
        derivation: The region's derivation.
        edge: The spliced edge.
        model: The device's target model.

    Raises:
        NotImplementedError: The stage's fifos take a core past its
            channels its producer's own leave it.
    """
    ends = [s for e, p, c in derivation.wired if e is edge for s in (p, c)]
    off = {
        f
        for step in ends
        for f in (
            *(t.fifo for t in derivation.recorded[step][1].transfers),
            *(
                h.object_fifo
                for link in derivation.recorded[step][1].links
                for h in (*link.srcs, *link.dsts)
            ),
        )
    }
    col, row = 0, next(r for r in range(model.rows()) if model.is_core_tile(0, r))
    most = {
        "cons": model.get_num_dest_switchbox_connections(col, row, WireBundle.DMA),
        "prod": model.get_num_source_switchbox_connections(col, row, WireBundle.DMA),
    }
    for k, (writer, stage, _) in enumerate(derivation.spliced[edge]):
        handles = [*writer.fifos, *stage.fifos]
        here = Counter(h.object_fifo for h in handles)
        taken, own = Counter(), Counter()
        for side, count in ((handles, taken), (writer.fifos, own)):
            ends = [
                h for h in side if h.object_fifo in off and here[h.object_fifo] == 1
            ]
            for kind in ("cons", "prod"):
                of_kind = [h for h in ends if h.handle_type == kind]
                turning = sum(_takes_turns(h) for h in of_kind)
                count[kind] = len(of_kind) - max(turning - 1, 0)
        for kind, what in (("cons", "input channels"), ("prod", "output channels")):
            if own[kind] > most[kind]:
                return what, (
                    f"{edge}, spliced into its producer's cores, takes "
                    f"{own[kind]} {what} on core {k} of its steps' worker, "
                    f"however it is placed; a core tile has {most[kind]}"
                )
            if taken[kind] > most[kind]:
                raise NotImplementedError(
                    f"{edge}, spliced into its producer's cores, takes "
                    f"{taken[kind]} {what} on core {k} of its steps' worker, of "
                    f"{most[kind]}: its stage's sharing one of its producer's "
                    f"over packets is not built yet"
                )
    return None


def _restaged_on_cores(
    derivation: Derivation,
    edge: Edge,
    ends: tuple[int, int],
    kept: bool,
    model,
    homes: Mapping[tuple[str, int], int] | None = None,
) -> tuple[str, str] | None:
    """Return what of a core ``edge``'s restage, held in L1 on the cores its two steps share, is past under every placement, and why; else None.

    Counted as ``Staging`` holds it lane by lane: a source lane cut into
    several pieces distributes them from its core, and a sink lane taking
    several joins them on its own core, on its source lane's where its first
    piece leads that lane's slot (``Staging.pairs``), else alone; there,
    a join every piece of which lands by DMA sits on a free core tile beside
    it (``Staging.beside``), which holds its pool, landings and locks. Each
    pool is the edge's chosen depth in rounds, or the objects a source lane
    moves a call as the composer chooses it (its slots, where it delivers
    each round's whole, ``Staging.delivers``), and a call's rounds at least. A
    pair's leading piece (``Staging.pairs``) is a slot of its pool, in
    place; any other piece takes a buffer descriptor a round at each end
    and a channel. A source lane of rank 1 is kept in its link's pool, read
    elsewhere too only in a distribute's, its other readers a segment
    there; any other reaches the link by DMA, back into its own core, a
    pool of its own. A pool holds a lock pair a slot on its core where a
    DMA there fills or drains that slot; one only cores touch may hold its
    pair on any tile they reach, as the lock allocator places it, as may a
    runtime-parameter barrier only its core and the sequence touch. Each
    core also holds its steps' other fifos, once where both ends are on it,
    and a lock pair, a channel and descriptors for each with an end off the
    array or in a memtile; one an on-chip stream or cascade carries, or
    between two cores of a step, may be free in the fused build (in one
    core, or a neighbour's memory), so it is not counted.

    A link between two cores (a distribute of several pieces, a join not
    beside its core) may sit on either's tile, as the composer's counts
    choose (``compose.choose_homes``): homed on the other core, its pool and
    each piece it moves are met in place there, a lock pair a segment and no
    descriptor or channel, below the build wherever a piece still moves by
    DMA. A restage is past only where it is under every choice of homes,
    each counted as above.

    Channels are shared as the build shares them (``compose.short_channels``):
    a core's ends a call deep (``compose.call_ends``) share one channel
    each way, the pieces a join takes on it out of order over packets with
    its inputs, and the pieces leaving it as it releases them (a whole
    lane, or a piece of a lane kept in its pool) pushed with its outputs;
    each pool holds a call, so no packet waits on a full pool and stalls
    the others. A core is refused past its channels only where its steps'
    own fifos are; the restage's flows past them wait on sharing one of
    theirs, over packets or by turns, which is not counted. These are lower
    bounds: what a placement adds the placer counts.

    Args:
        derivation: The region's derivation.
        edge: The restaged edge.
        ends: Its producer's and consumer's steps in ``derivation``.
        kept: Whether the host drains the producer's output too.
        model: The device's target model.
        homes: The links homed on the other core, by ``("distribute",
            source lane)`` or ``("join", sink lane)``, to that core's index;
            None to count every choice of them.

    Returns:
        For the first core past a core tile's, its input or output channels,
        bytes, buffer descriptors or locks, and why, under every choice of
        homes (the first core of each, both named); or None.

    Raises:
        NotImplementedError: What ``Staging.held_fifos`` or the composer
            does not build: a slice, a restage ``Staging`` does not plan or
            does not hold in L1 (``Staging.held_gap``), an output the host
            drains too, pieces past a core's channels on circuits that share
            one only where packets are not built yet (into a join of whole
            source lanes or of a pool read through a DMA), or the restage's
            flows past a core's channels that its steps' own fifos leave room
            for, sharing one of theirs.
    """
    p, c = ends
    region = derivation.region
    # Not built, yet still counted: what is past a core under every plan is
    # refused all the same.
    unbuilt = kept
    # An output read elsewhere too shares only a distribute's pool with its
    # other readers; a whole lane leading a join reaches it by DMA, back into
    # its own core.
    fanned = (
        sum(
            (e.producer, e.output) == (edge.producer, edge.output) for e in region.edges
        )
        != 1
    )
    (source,) = [
        b for b in derivation.recorded[p][0].op.buffers if b.name == edge.output
    ]
    (sink,) = [b for b in derivation.recorded[c][0].op.buffers if b.name == edge.input]
    produce, consume = math.prod(source.obj_shape), math.prod(sink.obj_shape)
    sliced = (c, edge.input) in {(k, name) for k, name, _ in derivation.slices}
    whole = math.prod(source.obj_shape)
    if sliced:
        # A slice read in place on its producer's core: a view of its one
        # object a call, the reader's one object (Slicing, held).
        if (
            source.lanes != 1
            or sink.lanes != 1
            or produce != source.elements
            or consume != sink.elements
            or kept
        ):
            raise NotImplementedError(
                f"{edge}: a slice held in L1 is not built yet but as one lane's "
                f"one object a call, read whole by one lane and drained nowhere "
                f"else: {source.name} moves {source.elements // produce} objects "
                f"of {produce} on {source.lanes} lanes and {sink.name} takes "
                f"{sink.elements // consume} of {consume} on {sink.lanes}"
            )
        pairs, rounds, pieces, planned = [(0, 0)], [1], [], True
        item = bfp.itemsize(sink.dtype)
        joined, taken_of, given_of, staging = False, {0: produce}, {0: consume}, None
        restages = []
    else:
        # A joined output's cores are its lanes (Staging's cores).
        joined = (p, edge.output) in derivation.per_core
        try:
            with set_current_device(derivation.device):
                staging = Staging(
                    source,
                    sink,
                    held=True,
                    cores=source.join if joined else None,
                    delivered=not kept,
                )
                # Its lanes deliver their slots as the composer offers them
                # (``Staging.delivers``): one slot to each restage held in L1
                # reading the output, which one through memtiles takes as
                # the output's object.
                slot = staging.delivers
                # The output's other readers' restages, by edge.
                restages: list[tuple[Edge, Staging]] = []
                for other, _, c_other in derivation.wired:
                    if slot is None:
                        break
                    if (other.producer, other.output) != (
                        edge.producer,
                        edge.output,
                    ) or other == edge:
                        continue
                    (read,) = [
                        b
                        for b in derivation.recorded[c_other][0].op.buffers
                        if b.name == other.input
                    ]
                    # A slice's reader reads its own fifo, as the composer
                    # builds it: the output delivers no slot.
                    if (c_other, other.input) in {
                        (k, name) for k, name, _ in derivation.slices
                    }:
                        slot = None
                        continue
                    try:
                        if other.kind is EdgeKind.STAGED:
                            restages.append(
                                (other, Staging(source, read, reading=slot))
                            )
                        elif other.kind is EdgeKind.STREAM and any(
                            {other.producer, other.consumer} <= set(group)
                            for group in region.workers
                        ):
                            held_other = Staging(
                                source, read, held=True, delivered=True
                            )
                            if held_other.delivers != slot:
                                slot = None
                            restages.append((other, held_other))
                        else:
                            slot = None
                    except Unstageable:
                        slot = None
                if slot is None and staging.delivers is not None:
                    staging = Staging(
                        source,
                        sink,
                        held=True,
                        cores=source.join if joined else None,
                    )
        except Unstageable as e:
            raise NotImplementedError(
                f"{edge}: a restage held in L1 that Staging does not plan is not "
                f"built yet: {e}"
            ) from e
        planned = staging.held_gap() is None
        pairs, rounds, item = staging.pairs, staging.rounds, staging.item
        # Unplanned, the steps' own fifos alone are counted.
        pieces = staging.pieces if planned else []
        produce = staging.produce
        if staging.delivers is not None:
            # Each lane delivers its slot of a round whole: its pool's object.
            produce = whole = math.prod(np_ndarray_type_get_shape(staging.delivers))
        taken_of = {k: t for ins, ts, _, _ in staging.groups for k, t in zip(ins, ts)}
        given_of = {j: g for _, _, outs, gs in staging.groups for j, g in zip(outs, gs)}
    chosen = edge.depth
    if chosen is None:
        chosen = max(
            -(-n // whole) for n in source.moved_per_lane(derivation.device).values()
        )
    deep = max([chosen, *rounds])
    # The output's other readers' pools, where its lanes may land a slot an
    # object a descriptor (``JOIN_PIECES``): each its edge's chosen depth, a
    # call's objects where it chooses none, and its rounds at least.
    pools = (
        [
            max(
                [
                    (
                        max(
                            -(-n // whole)
                            for n in source.moved_per_lane(derivation.device).values()
                        )
                        if other.depth is None
                        else other.depth
                    ),
                    *restage.rounds,
                ]
            )
            for other, restage in restages
        ]
        if JOIN_PIECES
        else []
    )
    lanes = (
        derivation.per_core.get((p, edge.output), derivation.lanes[p][edge.output]),
        derivation.lanes[c][edge.input],
    )
    # Source lane k on core k; a sink lane on its pair's core, else its own.
    paired = {j: k for k, j in pairs}
    core = [paired.get(j, len(lanes[0]) + j) for j in range(len(lanes[1]))]
    cores = len(lanes[0]) + len(lanes[1])
    on_chip = {
        fifo
        for e, q, r in derivation.wired
        if _meets_on_chip(derivation, e, q, r)
        for fifo in (
            *derivation.lanes[q].get(e.output, []),
            *derivation.lanes[r].get(e.input, []),
        )
    }
    # A fifo with an end off the array or in a memtile moves by DMA; one
    # between two cores of a step may be a neighbour's memory.
    off = {
        f
        for step in ends
        for f in (
            *(t.fifo for t in derivation.recorded[step][1].transfers),
            *(
                h.object_fifo
                for link in derivation.recorded[step][1].links
                for h in (*link.srcs, *link.dsts)
            ),
        )
    }
    on_core: list[list] = [[] for _ in range(cores)]
    # Each core's workers, by step: the bodies it runs, and the
    # runtime-parameter barriers it holds.
    run_on: list[dict[int, Worker]] = [{} for _ in range(cores)]
    for step, fifos, at in ((p, lanes[0], range(len(lanes[0]))), (c, lanes[1], core)):
        for k, fifo in zip(at, fifos):
            # A lane several cores read: the first on core k, the rest apart.
            for n, worker in enumerate(
                w.owner
                for w in derivation.recorded[step][1].cores
                if any(h.object_fifo is fifo for h in w.owner.fifos)
            ):
                if n:
                    on_core.append([])
                    run_on.append({})
                at_core = len(on_core) - 1 if n else k
                run_on[at_core][step] = worker
                on_core[at_core] += [
                    h
                    for h in worker.fifos
                    if h.object_fifo not in on_chip
                    and h.object_fifo not in (*lanes[0], *lanes[1])
                ]
    # Each step's ends a call deep, by fifo and side, that a core's channel
    # may share as the build shares them (``compose.call_ends``).
    cut = Counter(k for k, *_ in pieces)
    taking = Counter(j for _, j, *_ in pieces)
    on_cores = Counter(
        id(h.object_fifo)
        for step in ends
        for w in derivation.recorded[step][1].cores
        for h in w.owner.fifos
        if isinstance(h, ObjectFifoHandle)
    )
    # Each step's reads beside their writer: a lane an edge feeds from a step
    # on its worker, read on the core its writer's joins (``Derivation.pairs``)
    # and not another producer lane's, as the composer marks it; a lane on a
    # core of its own is no reader beside its writer.
    worked = {s: min(w) for w in region.workers for s in w}
    beside: dict[int, set[int]] = {}
    for e, q, r in derivation.wired:
        # A step spliced into its producer's cores reads no lane beside them.
        if (
            e.kind is EdgeKind.STREAM
            and not e.across_calls
            and e not in derivation.spliced
            and worked.get(q, q) == worked.get(r, r)
        ):
            matched = derivation.pairs(e, q, r)
            writes = {id(made) for made, _ in matched}
            beside.setdefault(r, set()).update(
                id(read)
                for made, read in matched
                if read is made or id(read) not in writes
            )
    fed = _fed_apart(derivation)
    calls = {
        (id(fifo), side)
        for step in ends
        for _, fifo, side, _ in call_ends(
            derivation.recorded[step][0],
            on_cores,
            beside.get(step, ()),
            derivation.device,
            fed=fed.get(step, ()),
        )
    }
    # Per core, the channels its steps' own ends take each, and its ends a
    # call deep sharing one, by way.
    inputs, outputs, held, bds, locks = ([0] * len(on_core) for _ in range(5))
    calls_in, calls_out = [0] * len(on_core), [0] * len(on_core)
    # A core's stack, its bodies' largest or the target's default, and each
    # body's words and buffers (an Rtp's among them), as the build lays them:
    # a buffer several cores take is placed once, on the first.
    placed: set[int] = set()
    for k, workers in enumerate(run_on):
        stacks = [w.stack_size for w in workers.values() if w.stack_size is not None]
        held[k] += max(stacks) if stacks else model.get_default_core_stack_size()
        for w in workers.values():
            for arg in w.fn_args:
                words = arg.buffer if isinstance(arg, Rtp) else arg
                if isinstance(words, Buffer) and id(words) not in placed:
                    placed.add(id(words))
                    held[k] += math.prod(words.shape) * bfp.itemsize(words.dtype)
    for k, handles in enumerate(on_core):
        here = Counter(h.object_fifo for h in handles)
        for h in handles:
            # Both ends on this core: one buffer and lock pair, no channel.
            if here[h.object_fifo] > 1 and h.handle_type == "cons":
                continue
            held[k] += h.depth * math.prod(h.shape) * bfp.itemsize(h.dtype)
            if here[h.object_fifo] == 1 and h.object_fifo in off:
                locks[k] += 2
                bds[k] += h.depth
                way = calls_in if h.handle_type == "cons" else calls_out
                if (id(h.object_fifo), h.handle_type) not in calls:
                    way = inputs if h.handle_type == "cons" else outputs
                way[k] += 1
    # A joined output's core walking its objects as its lane does (a chain
    # of descriptors an object where deeper than one), or delivering several
    # a round, moves by DMA, as does a piece landing by a walk (``landed``).
    walked = (
        {
            k
            for k in range(len(lanes[0]))
            if source.join.core_walk is not None or taken_of[k] != produce
        }
        if joined
        else set()
    )
    landed = staging.placed if staging is not None else {}
    walk_bds = staging.walk_bds if staging is not None else {}
    # A joined output's core's own fifo is as deep as its join keeps it, the
    # chosen depth at least (Operand.fifos): moved by DMA, its pool and its
    # walk's descriptors are its own, once however many pieces it sends.
    own = (
        [
            max(source.join.depths[k % len(source.join.depths)], deep)
            for k in range(len(lanes[0]))
        ]
        if joined
        else [deep] * len(lanes[0])
    )
    # A source lane of rank 1 moved by nothing that forces a DMA is kept in
    # its link's pool on its core (``Staging._shares``), read elsewhere too
    # only by a distribute's, each other reader a lock pair's segment of it;
    # any other reaches the link by DMA, back into its own core: a pool of
    # its own, its end leaving a call deep where its output is one.
    lead = {k: j for k, j in pairs}
    pooled = [
        not kept
        and len(source.obj_shape) == 1
        and in_place(f)
        and k not in walked
        and (cut[k] > 1 or not fanned)
        and not (cut[k] == 1 and (k, lead.get(k)) in landed)
        for k, f in enumerate(lanes[0])
    ]
    released = [(id(f), "prod") in calls for f in lanes[0]]
    # A join every piece of which lands by DMA sits on a free core tile beside
    # its lane's core (``Staging.beside``), which holds its pool, landings and
    # locks.
    beside = staging.beside if staging is not None and planned else set()
    for j in sorted(beside):
        core[j] = len(on_core)
        on_core.append([])
        for counted in (inputs, outputs, held, bds, locks, calls_in, calls_out):
            counted.append(0)
    if homes is None:
        # Each link between this core and others, to the first other: a
        # distribute of a source the host or another edge reads too stays on
        # its writer's tile, which alone pools its readers.
        links: dict[tuple[str, int], int] = {}
        for k in cut:
            others = {core[j] for q, j, *_ in pieces if q == k} - {k}
            if cut[k] > 1 and not fanned and not kept and others:
                links[("distribute", k)] = min(others)
        for j in taking:
            others = {k for k, i, *_ in pieces if i == j} - {core[j]}
            if taking[j] > 1 and j not in beside and others:
                links[("join", j)] = min(others)
        if links:
            masks = (
                list(itertools.product((False, True), repeat=len(links)))
                if len(links) <= 4
                else [
                    tuple(i == n for i in range(len(links)))
                    for n in range(-1, len(links))
                ]
                + [(True,) * len(links)]
            )
            outcomes: list[tuple[str, str] | NotImplementedError | None] = []
            for mask in masks:
                try:
                    outcomes.append(
                        _restaged_on_cores(
                            derivation,
                            edge,
                            ends,
                            kept,
                            model,
                            {
                                link: other
                                for (link, other), move in zip(
                                    links.items(), mask, strict=True
                                )
                                if move
                            },
                        )
                    )
                except NotImplementedError as e:
                    outcomes.append(e)
            if None in outcomes:
                return None
            past_all = [o for o in outcomes if isinstance(o, tuple)]
            if len(past_all) < len(outcomes):
                raise next(o for o in outcomes if isinstance(o, NotImplementedError))
            what, why = past_all[0]
            homed = past_all[-1][1].removeprefix(f"{edge}, restaged in L1: ")
            return what, (
                f"{why}; with its links between cores homed on another core's "
                f"tile, {homed}"
            )
        homes = {}
    # The restage's flows per core: into it, those a join takes sharing one
    # channel over packets (``taken``) and the rest a channel each
    # (``alone``); out of it, those it pushes as it releases them sharing one
    # (``sent``) and the rest a channel each (``apart``).
    taken, alone, sent, apart = ([0] * len(on_core) for _ in range(4))
    # A segment a DMA fills or drains holds its lock pair on its pool's tile;
    # one only cores fill and drain may hold it on any tile they reach, so
    # it is not counted: the pieces a distribute kept in place sends, not
    # the one its own core reads, nor its other readers' segments.
    # Another edge reading the source by DMA (through a memtile, its lanes not
    # meeting core to core) walks a segment of a pool kept in place too.
    dma_readers = sum(
        e != edge
        and (e.producer, e.output) == (edge.producer, edge.output)
        and not _meets_on_chip(derivation, e, q, r)
        for e, q, r in derivation.wired
    )
    for k in cut:
        if ("distribute", k) in homes:
            held[homes[("distribute", k)]] += deep * taken_of[k] * item
            locks[homes[("distribute", k)]] += 2 * cut[k]
        elif cut[k] > 1:
            held[k] += deep * taken_of[k] * item
            read_here = pooled[k] and k in lead and (k, lead[k]) not in landed
            locks[k] += 2 * (cut[k] - read_here + (dma_readers if pooled[k] else 0))
    for k in range(len(lanes[0])):
        if (
            k in cut
            and (cut[k] > 1 or k in lead)
            and not pooled[k]
            and k not in walked
            and ("distribute", k) not in homes
        ):
            held[k] += own[k] * produce * item
            locks[k] += 2
            lands = 1 if cut[k] > 1 else walk_bds.get((k, lead[k]), 1)
            bds[k] += own[k] + deep * lands
            alone[k] += 1
            (sent if released[k] else apart)[k] += 1
    # A sink lane joins its pieces, or forwards a whole source lane, into a
    # pool on its core; one distributed piece alone is the sink's fifo.
    joins = {
        j
        for k, j, *_ in pieces
        if (taking[j] > 1 or cut[k] == 1) and ("join", j) not in homes
    }
    for j in {j for kind, j in homes if kind == "join"}:
        held[homes[("join", j)]] += deep * given_of[j] * item
        locks[homes[("join", j)]] += 2 * taking[j]
    for j in joins:
        held[core[j]] += deep * given_of[j] * item
        # Its pieces arrive by DMA but a whole lane leading it in place, read
        # in place where the sink lane's objects are of rank 1.
        led = (
            len(sink.obj_shape) == 1
            and j not in beside
            and any(
                cut[k] == 1 and to == 0 and pooled[k]
                for k, i, _, to, _ in pieces
                if i == j
            )
        )
        locks[core[j]] += 2 * (taking[j] - led)
    # Pieces moved by DMA take a channel each on circuits. Out of order over
    # packets, those a join takes on one core share one channel, its core's
    # inputs a call deep with them; those leaving a core as it releases
    # them (a whole lane, or a piece of one kept in its pool) share one
    # with its outputs a call deep, pushed: each pool holds a call, so no
    # packet waits on a full pool and stalls the others.
    # A join shares its channel only into a pool its core reads in place: of
    # pieces a distribute sends, or whole lanes riding out-of-order flows
    # (``Staging.whole_joined``).
    shares = [True] * len(on_core)
    # The whole source lanes a join takes by DMA, by joining core.
    whole_in = [0] * len(on_core)
    sends: set[int] = set()
    for k, j, at, to, size in pieces:
        # Homed, a join meets its leading piece and its home core's in place;
        # any other lands there by DMA from its own core.
        into = homes.get(("join", j), core[j])
        if ("distribute", k) in homes or (
            ("join", j) in homes and (k == into or to == 0)
        ):
            continue
        whole = cut[k] == 1
        # A pair's leading piece is a slot of its pool, on one core: in
        # place, a whole lane's reach counted with its pool, but for a
        # distribute's of a lane not of rank 1, which moves by DMA from the
        # link's pool back into the core, or of a walked or landed one.
        if at == 0 and to == 0 and k not in walked and (whole or (k, j) not in landed):
            if not whole and len(source.obj_shape) != 1:
                held[k] += deep * size * item
                locks[k] += 2
                bds[k] += 2 * deep
                alone[k] += 1
                apart[k] += 1
            continue
        (sent if (released[k] if whole else pooled[k]) else apart)[k] += 1
        if taking[j] > 1:
            taken[into] += 1
            whole_in[into] += whole
        else:
            alone[into] += 1
        if taking[j] > 1 and len(sink.obj_shape) != 1:
            shares[into] = False
        bds[into] += deep * walk_bds.get((k, j), 1)
        if k in walked:
            if k not in sends:
                sends.add(k)
                bds[k] += own[k] * walk_bds.get(None, 1)
                held[k] += own[k] * produce * item
                locks[k] += 2
            if not whole:
                bds[k] += deep
        else:
            bds[k] += deep
            if whole:
                held[k] += deep * produce * item
                locks[k] += 2
        if not whole and taking[j] == 1:
            held[into] += deep * size * item
            locks[into] += 2
    # A sink lane whose objects are not of rank 1 reads its pool as its own
    # type, by DMA on its core: a channel each way, the pool's descriptors
    # out, and its own end in, as deep as its build reads it.
    if len(sink.obj_shape) != 1:
        for j in joins:
            # The deepest of its consumer ends on the core, as built.
            end = max(
                h.depth
                for w in derivation.recorded[c][1].cores
                for h in w.owner.fifos
                if h.object_fifo is lanes[1][j] and h.handle_type == "cons"
            )
            alone[core[j]] += 1
            apart[core[j]] += 1
            bds[core[j]] += deep + end
            held[core[j]] += end * consume * item
            locks[core[j]] += 2
    col, row = 0, next(r for r in range(model.rows()) if model.is_core_tile(0, r))
    most_in = model.get_num_dest_switchbox_connections(col, row, WireBundle.DMA)
    most_out = model.get_num_source_switchbox_connections(col, row, WireBundle.DMA)
    # Past circuits, whole lanes delivering slots of several of their objects
    # ride out-of-order flows into the join, each object landing by a
    # descriptor of its own on the slot's one lock pair (``JOIN_PIECES``).
    # One fifo carries a lane to every reader's join, whose out-of-order
    # destinations land as many descriptors, the deepest pool's: what that
    # adds past this pool's, by core, descriptors and bytes. A send to each
    # reader would not add it.
    matching = [(0, 0)] * len(on_core)
    if JOIN_PIECES and staging is not None and staging.delivers is not None:
        per_slot = math.prod(np_ndarray_type_get_shape(staging.delivers)) // math.prod(
            source.obj_shape
        )
        deepest = max([deep, *pools])
        for k in range(len(on_core)):
            if inputs[k] + alone[k] + taken[k] + (calls_in[k] > 0) > most_in:
                bds[k] += deep * (per_slot - 1) * whole_in[k]
                matching[k] = (
                    (deepest - deep) * per_slot * whole_in[k],
                    sum(
                        (deepest - deep) * given_of[j] * item
                        for j in joins
                        if core[j] == k
                    ),
                )
    waits = []
    for k in range(len(on_core)):
        # Each count with the restage's flows, and its steps' own fifos'.
        bare_in, bare_out = inputs[k] + (calls_in[k] > 0), outputs[k] + (
            calls_out[k] > 0
        )
        for what, n, bare, most in (
            (
                "input channels",
                inputs[k] + alone[k] + (taken[k] + calls_in[k] > 0),
                bare_in,
                most_in,
            ),
            (
                "output channels",
                outputs[k] + apart[k] + (sent[k] + calls_out[k] > 0),
                bare_out,
                most_out,
            ),
            ("bytes", held[k], held[k], model.get_local_memory_size()),
            ("buffer descriptors", bds[k], bds[k], model.get_num_bds(col, row)),
            ("locks", locks[k], locks[k], model.get_num_locks(col, row)),
        ):
            if bare > most:
                takes = (
                    f"its steps' own fifos take {bare} {what}, their ends a call "
                    f"deep sharing one,"
                    if what.endswith("channels")
                    else f"takes {n} {what}"
                )
                return what, (
                    f"{edge}, restaged in L1: {takes} on core {k} of its steps' "
                    f"worker, however it is placed; a core tile has {most}"
                )
            # The steps' own fifos fit: the restage's flows share one of
            # theirs, over packets or by turns, which is not counted yet.
            if n > most:
                waits.append(
                    f"its flows on core {k} sharing one of the {bare} {what} its "
                    f"steps' own fifos take, of {most}, over packets or by turns"
                )
        if (
            not shares[k]
            and inputs[k] + alone[k] + taken[k] + (calls_in[k] > 0) > most_in
        ):
            waits.append(f"{taken[k]} pieces joined on core {k} into one input channel")
        # Past circuits, whole lanes ride out-of-order flows into the join: one
        # out-of-order descriptor fills one whole receiving descriptor, so a
        # lane delivering slots of several of its objects cannot, but where
        # the dialect lands them one descriptor an object.
        if (
            not JOIN_PIECES
            and staging is not None
            and staging.delivers is not None
            and whole_in[k]
            and inputs[k] + alone[k] + taken[k] + (calls_in[k] > 0) > most_in
        ):
            waits.append(
                f"{whole_in[k]} lanes joined on core {k} out of order, each "
                f"delivering slots of several of its objects, which an "
                f"out-of-order flow does not take"
            )
        more_bds, more_bytes = matching[k]
        if (
            bds[k] + more_bds > model.get_num_bds(col, row)
            or held[k] + more_bytes > model.get_local_memory_size()
        ):
            waits.append(
                f"{whole_in[k]} lanes joined on core {k} out of order, each one "
                f"fifo to every reader's join, landing as many descriptors as "
                f"its deepest pool: {bds[k] + more_bds} buffer descriptors and "
                f"{held[k] + more_bytes} bytes, past a core tile's "
                f"{model.get_num_bds(col, row)} and "
                f"{model.get_local_memory_size()}, where a send to each reader "
                f"would take {bds[k]} and {held[k]}"
            )
    if waits:
        raise NotImplementedError(
            f"{edge}: a restage held in L1 on packet-shared core channels "
            f"({'; '.join(waits)}) is not built yet"
        )
    if staging is not None and not planned:
        raise NotImplementedError(f"{edge}: {staging.held_gap()}")
    if not sliced and unbuilt:
        raise NotImplementedError(
            f"{edge}: a restage held in L1 of an output read elsewhere too, by "
            f"the host, is not built yet"
        )


def _bds_past(
    derivation: Derivation,
    depths: Mapping[Edge, int],
    bds: int,
    channels: tuple[int, int],
    memory: int,
    memtile: tuple[int, int],
) -> str | None:
    """Return why a core of ``derivation``'s fused region moves more by DMA than a core tile can; else None.

    Each object of a fifo end a core moves by DMA is a buffer descriptor of
    its tile. An end is counted where every other end of its fifo is off the
    core array (a memtile link or the host): one meeting another core may
    share its memory, free of the DMA, so it is not counted. A stream's
    consumer reads its producer's lane fifo at the edge's depth in
    ``depths``, counted where no core produces that fifo; a stream's
    producer and a cascade's ends are on-chip. Steps sharing a worker run a
    consumer's lane on the producer core its first element pairs it with
    (``Staging.pairs``), else on a core of its own; a step spliced into its
    producer's cores on each of them. A lane paired with lanes on several
    cores runs with all of them, on one.

    On a core several steps share, the ends summed, each end whose fifo's
    other end is the host or a memtile link takes a channel, as does a
    reader beside its writer of an output the host keeps too. Ends whose
    peer is a memtile link take turns on one channel as the placer gives
    them (``object_fifo_can_take_turns``): where one step's program moves
    them all, as many as the placer's own decision for its core spares
    (``core_turn_savings``); ends of several steps' programs, one core once
    composed, which no one module holds, one channel, the placer stage
    deciding. Past a core
    tile's channels on a side, the composer shares one among the ends that
    move the fewest bytes a call, as many as bring it within them: its
    steps' ends a call deep, as the build shares them (``compose.call_ends``,
    the one rule ``short_channels`` and ``_restaged_on_cores`` read too). A shared end holds a pool of a call's objects (its
    depth at least) on the core, an object and a buffer descriptor each,
    and a shared fill as many on a memtile, a descriptor each way. Sharing
    as the composer does, a whole call an end, all but one of the ends on
    one channel hold their calls: a bound on that sharing, not on every way
    a channel could be shared. A lower bound otherwise: what the placer
    adds it counts itself.

    Args:
        derivation: The region's derivation, each step built alone.
        depths: Each edge's depth in the fused build.
        bds: The buffer descriptors a core tile has.
        channels: The input and output DMA channels a core tile has.
        memory: A core tile's memory, in bytes.
        memtile: A memtile's memory, in bytes, and its buffer descriptors.

    Returns:
        The first core, or memtile a shared fill takes, past its buffer
        descriptors, channels or memory, named by its steps and lane; or
        None.

    Raises:
        NotImplementedError: A core whose ends on a side outnumber its
            channels, sharing one among ends the composer does not share
            yet (a fill several cores read or not from the host, an output
            read on chip or joined, a count only the call knows).
    """
    region = derivation.region
    group = {s: min(worker) for worker in region.workers for s in worker}
    workers = [
        list(
            dict.fromkeys(
                core.owner for core in recorded.cores if isinstance(core.owner, Worker)
            )
        )
        for _, recorded in derivation.recorded
    ]
    core = {id(w): (s, k) for s, ws in enumerate(workers) for k, w in enumerate(ws)}
    for edge, p, c in sorted(derivation.wired, key=lambda wired: wired[2]):
        if (
            edge.kind is not EdgeKind.STREAM
            or edge.across_calls
            or edge in derivation.read_through
            or group.get(p, p) != group.get(c, c)
        ):
            continue
        # A spliced step runs on its producer's cores by construction.
        joined = [
            (writer, stage) for writer, stage, _ in derivation.spliced.get(edge, [])
        ]
        if edge not in derivation.spliced:
            outs = derivation.lanes[p].get(edge.output, [])
            ins = derivation.lanes[c].get(edge.input, [])
            pairs = list(zip(outs, ins))
            if len(outs) != len(ins):
                (made,) = [
                    b
                    for b in derivation.recorded[p][0].op.buffers
                    if b.name == edge.output
                ]
                (taken,) = [
                    b
                    for b in derivation.recorded[c][0].op.buffers
                    if b.name == edge.input
                ]
                try:
                    with set_current_device(derivation.device):
                        paired = Staging(made, taken).pairs
                except ValueError:
                    paired = []
                pairs = [(outs[k], ins[j]) for k, j in paired]
            for out, inp in pairs:
                writing = [
                    w for w in workers[p] if any(h.object_fifo is out for h in w.fifos)
                ]
                reading = [
                    w for w in workers[c] if any(h.object_fifo is inp for h in w.fifos)
                ]
                if writing and reading:
                    joined.append((writing[0], reading[0]))
        # A reader paired with several writers runs with all of them: one core.
        for writer, reader in joined:
            was, now = core[id(reader)], core[id(writer)]
            core = {w: now if k == was else k for w, k in core.items()}
    made_on_cores = {
        h.object_fifo
        for ws in workers
        for w in ws
        for h in w.fifos
        if isinstance(h, ObjectFifoHandle) and h.handle_type == "prod"
    }
    readers, _ = derivation.recording.users()
    within = set(derivation.match)
    kept: set[ObjectFifo] = set()
    beside_pools: dict[ObjectFifo, int] = {}
    on_chip: set[ObjectFifo] = set()
    read_at: dict[ObjectFifo, int] = {}
    for edge, p, c in derivation.wired:
        # A step dissolved into its neighbour's DMA leaves that DMA's ends off
        # the array.
        if (
            edge.across_calls
            or edge.kind not in (EdgeKind.STREAM, EdgeKind.CASCADE)
            or edge in derivation.read_through
        ):
            continue
        made = derivation.lanes[p].get(edge.output, [])
        taken = derivation.lanes[c].get(edge.input, [])
        root = derivation.refs[p][edge.output].root
        if set(readers.get(root, [])) - within or root in derivation.recording.held:
            kept.update(made)
            # A reader beside its writer of an output the host keeps too
            # receives it by DMA, its pool the edge's depth: its own fill as
            # built alone stands in.
            if edge.kind is EdgeKind.STREAM and group.get(p, p) == group.get(c, c):
                kept.update(taken)
                beside_pools.update({f: max(depths[edge], f.depth) for f in taken})
        on_chip.update(made)
        if (
            edge.kind is EdgeKind.CASCADE
            or group.get(p, p) == group.get(c, c)
            or any(f in made_on_cores for f in made)
        ):
            on_chip.update(taken)
        else:
            read_at |= {f: depths[edge] for f in taken}
    hosted = {t.fifo for _, recorded in derivation.recorded for t in recorded.transfers}
    # Each step's ends a call deep, by fifo and side, a core's channel may
    # share as the build shares them (``compose.call_ends``): the one rule.
    on_cores = Counter(
        id(h.object_fifo)
        for ws in workers
        for w in ws
        for h in w.fifos
        if isinstance(h, ObjectFifoHandle)
    )
    # Each step's reads beside their writer: a lane an edge feeds from a step
    # on its worker, read on the core its writer's joins (``Derivation.pairs``)
    # and not another producer lane's, as the composer marks it; a lane on a
    # core of its own is no reader beside its writer.
    beside: dict[int, set[int]] = {}
    for e, p, c in derivation.wired:
        # A step spliced into its producer's cores reads no lane beside them.
        if (
            e.kind is EdgeKind.STREAM
            and not e.across_calls
            and e not in derivation.spliced
            and group.get(p, p) == group.get(c, c)
        ):
            matched = derivation.pairs(e, p, c)
            writes = {id(made) for made, _ in matched}
            beside.setdefault(c, set()).update(
                id(read)
                for made, read in matched
                if read is made or id(read) not in writes
            )
    fed = _fed_apart(derivation)
    calls = {
        (id(fifo), side): size
        for s, (array, _) in enumerate(derivation.recorded)
        for _, fifo, side, size in call_ends(
            array,
            on_cores,
            beside.get(s, ()),
            derivation.device,
            fed=fed.get(s, ()),
        )
    }
    moved: dict[tuple[int, int], int] = {}
    steps: dict[tuple[int, int], set[int]] = {}
    # Per core and side, each end taking a channel: its bytes a call, the
    # objects and bytes its pool would hold shared, the descriptors counted
    # for it already, why it may not share (None where it may), and the
    # worker moving it where it may take turns.
    ends: dict[
        tuple[tuple[int, int], str],
        list[tuple[int, int, int, int, str | None, Worker | None]],
    ] = {}
    for s, ws in enumerate(workers):
        operands = {
            fifo: b
            for b in derivation.recorded[s][0].op.buffers
            for fifo in derivation.lanes[s].get(b.name, [])
        }
        for worker in ws:
            key = core[id(worker)]
            steps.setdefault(key, set()).add(s)
            for h in worker.fifos:
                if not isinstance(h, ObjectFifoHandle):
                    continue
                fifo = h.object_fifo
                cores = [
                    e
                    for e in h.all_of_endpoints()
                    if isinstance(e, Worker) and e is not worker
                ]
                counted = 0
                if fifo in read_at:
                    counted = read_at[fifo]
                # A host fill several cores read reaches each by its own DMA.
                elif fifo not in on_chip and (not cores or fifo in hosted):
                    counted = h.depth
                # A reader beside its writer of an output the host keeps too
                # receives it by DMA, its pool its own.
                elif fifo in beside_pools:
                    counted = beside_pools[fifo]
                elif fifo not in kept or (
                    h.handle_type == "cons"
                    and not any(core[id(e)] == key for e in cores if id(e) in core)
                ):
                    continue
                moved[key] = moved.get(key, 0) + counted
                operand = operands.get(fifo)
                try:
                    count = (
                        None
                        if operand is None
                        else operand.moved_per_lane(derivation.device).get(
                            derivation.lanes[s][operand.name].index(fifo), 0
                        )
                    )
                except ValueError:
                    count = None
                if count is None:
                    gap = "a count only the call knows"
                elif h.handle_type == "cons":
                    gap = (
                        "a fill not from the host"
                        if fifo not in hosted or fifo in kept
                        else "a fill several cores read" if cores else None
                    )
                else:
                    gap = (
                        "an output read on chip or kept"
                        if fifo in on_chip or fifo in kept
                        else (
                            "a joined drain"
                            if operand is not None and operand.drain_join > 1
                            else None
                        )
                    )
                shared = calls.get((id(fifo), h.handle_type))
                if shared is not None:
                    gap = None
                elif gap is None:
                    gap = "an end the build does not share a call deep"
                turns = worker if _takes_turns(h) else None
                item = bfp.itemsize(h.dtype)
                pool = max(h.depth, -(-(count or 0) // math.prod(h.shape)))
                ends.setdefault((key, h.handle_type), []).append(
                    (
                        (count or 0) * item if shared is None else shared,
                        pool,
                        pool * math.prod(h.shape) * item,
                        counted,
                        gap,
                        turns,
                    )
                )
    shared_bytes: dict[tuple[int, int], int] = {}
    waits = []
    for (key, side), taking in ends.items():
        most, what = (
            (channels[1], "output") if side == "prod" else (channels[0], "input")
        )
        if len(steps[key]) < 2 or len(taking) <= most:
            continue
        candidates = [t for t in taking if t[5] is not None]
        movers = {id(t[5]): t[5] for t in candidates}
        why = None
        if len(movers) == 1:
            # One step's program moves them all: the placer's own decision.
            (mover,) = movers.values()
            tile = mover.tile.op.operation
            (program,) = [
                op.operation
                for op in tile.parent.regions[0].blocks[0].operations
                if op.operation.name == "aie.core"
                and op.operation.operands[0].owner == tile
            ]
            spared, why = core_turn_savings(program, side == "cons", len(taking))
        else:
            spared = max(len(candidates) - 1, 0)
        taken = len(taking) - spared
        if taken <= most:
            continue
        # Each end on a channel of its own: which take turns is the placer's,
        # so where some do, the ends that may not are the others.
        apart = taking if spared == 0 else [t for t in taking if t[5] is None]
        names = ", ".join(
            f"{t} ({type(derivation.ops[t]).__name__})" for t in sorted(steps[key])
        )
        where = (
            f"steps {names}'s core {key[1]} takes {taken} {what} channels "
            f"by DMA{'' if why is None else f' (no turns: {why})'}; a core tile "
            f"has {most}"
        )
        need = taken - most + 1
        shareable = sorted((t for t in apart if t[4] is None), key=lambda t: t[:4])
        if need > len(shareable):
            # Of the ends sharing one channel, all but one hold their calls.
            least = sum(sorted(t[2] for t in taking)[: taken - most])
            if least > memory:
                return (
                    f"{where}, and sharing one by packets holds a call of each fifo "
                    f"but one, {least} bytes at the least; a core tile holds {memory}"
                )
            gaps = sorted({t[4] for t in taking if t[4] is not None}) or [
                "an end that takes turns"
            ]
            waits.append(f"{where}: sharing a core's channel with {gaps[0]}")
            continue
        took = shareable[:need]
        # Whether each end's pool, shared, is past a memtile's bytes or
        # descriptors where it forwards a fill.
        past = [
            side == "cons" and (t[2] > memtile[0] or 2 * t[1] > memtile[1])
            for t in apart
        ]
        if any(past[apart.index(t)] for t in took):
            # An end the build does not share yet, its pool within a memtile,
            # may take the place: a wait on that end, not a bound.
            gaps = sorted(
                {t[4] for t, beyond in zip(apart, past) if t[4] and not beyond}
            )
            if gaps:
                waits.append(f"{where}: sharing a core's channel with {gaps[0]}")
                continue
            # Enough shareable ends a memtile holds, past the fewest bytes a
            # call the build shares: a wait on that choice, not a bound.
            if (
                sum(not beyond for t, beyond in zip(apart, past) if t[4] is None)
                >= need
            ):
                waits.append(
                    f"{where}: sharing a core's channel among the ends a memtile "
                    f"holds, not the fewest bytes a call"
                )
                continue
        for _, pool, pooled, counted, _, _ in took:
            moved[key] = moved.get(key, 0) + pool - counted
            shared_bytes[key] = shared_bytes.get(key, 0) + pooled
            if side == "cons" and (pooled > memtile[0] or 2 * pool > memtile[1]):
                return (
                    f"{where}, and a fill sharing one holds its call on a memtile, "
                    f"{pool} objects, {pooled} bytes, two buffer descriptors each; "
                    f"a memtile holds {memtile[0]} bytes and has {memtile[1]}"
                )
    for key, n in moved.items():
        if n > bds:
            names = ", ".join(
                f"{t} ({type(derivation.ops[t]).__name__})" for t in sorted(steps[key])
            )
            return (
                f"step{'s' if len(steps[key]) > 1 else ''} {names}'s core {key[1]} "
                f"moves {n} objects by DMA, a buffer descriptor each; a core tile "
                f"has {bds}"
            )
    for key, held in shared_bytes.items():
        if held > memory:
            names = ", ".join(
                f"{t} ({type(derivation.ops[t]).__name__})" for t in sorted(steps[key])
            )
            return (
                f"steps {names}'s core {key[1]} shares a channel by packets, each "
                f"fifo on it holding a call, {held} bytes; a core tile holds "
                f"{memory}"
            )
    if waits:
        raise NotImplementedError(f"{waits[0]} is not built yet")
    return None


def _fed_apart(derivation: Derivation) -> dict[int, set[str]]:
    """Return each step's inputs, by name, an edge feeds from a step on other cores (``compose.call_ends``'s ``fed``).

    A stream or staged edge between steps of different workers, through a
    memtile or core to core; not a slice's reader, fed the slice's own fifo,
    nor an edge read through a member's walk or carried across calls.
    """
    region = derivation.region
    group = {s: min(worker) for worker in region.workers for s in worker}
    sliced = {(c, name) for c, name, _ in derivation.slices}
    fed: dict[int, set[str]] = {}
    for e, p, c in derivation.wired:
        if (
            e.kind in (EdgeKind.STREAM, EdgeKind.STAGED)
            and not e.across_calls
            and e not in derivation.read_through
            and group.get(p, p) != group.get(c, c)
            and (c, e.input) not in sliced
        ):
            fed.setdefault(c, set()).add(e.input)
    return fed


def _meets_on_chip(derivation: Derivation, edge: Edge, p: int, c: int) -> bool:
    """Return whether ``edge``'s lanes may meet core to core in the fused build.

    A stream or cascade does, and so does a staged edge whose lanes need no
    restage (``Operand.mismatch``). An end streaming on no fifo of its own
    (riding another's lanes, held whole, or on shim channels or a route)
    meets none, as the analysis waits on it.
    """
    if edge.kind in (EdgeKind.STREAM, EdgeKind.CASCADE):
        return True
    if edge.kind is not EdgeKind.STAGED or edge.across_calls:
        return False
    (source,) = [
        b for b in derivation.recorded[p][0].op.buffers if b.name == edge.output
    ]
    (sink,) = [b for b in derivation.recorded[c][0].op.buffers if b.name == edge.input]
    if not all(
        b.streamed and all(isinstance(h, ObjectFifoHandle) for h in b.lane_handles)
        for b in (source, sink)
    ):
        return False
    return sink.mismatch(source, derivation.device) is None


def _locks_past(derivation: Derivation, locks: int) -> str | None:
    """Return why a core of ``derivation``'s fused region holds more locks than a core tile has; else None.

    A pool a DMA on the core fills or drains holds its lock pair there: a
    fifo end the core moves by DMA (every other end of its fifo off the core
    array, as ``_bds_past`` counts it) and a stream's consumer end where no
    core produces its lane, each fifo once. A pool only cores fill and
    drain (an edge's lane between steps on one core, one meeting another
    core) may hold its pair on any core tile they reach, as the lock
    allocator places it, as may a runtime-parameter barrier only its core
    and the sequence touch, and a restage held in L1 is counted by
    ``_restaged_on_cores``, so none is counted here: a lower bound, what the
    placer adds it counts itself.

    Args:
        derivation: The region's derivation, each step built alone.
        locks: The locks a core tile has.

    Returns:
        The first core past ``locks``, named by its steps and lane, or None.
    """
    region = derivation.region
    group = {s: min(worker) for worker in region.workers for s in worker}
    made_on_cores = {
        h.object_fifo
        for _, recorded in derivation.recorded
        for core in recorded.cores
        if isinstance(core.owner, Worker)
        for h in core.owner.fifos
        if isinstance(h, ObjectFifoHandle) and h.handle_type == "prod"
    }
    on_chip: set[ObjectFifo] = set()
    read_at: set[ObjectFifo] = set()
    for edge, p, c in derivation.wired:
        if (
            edge.across_calls
            or edge in derivation.read_through
            or not _meets_on_chip(derivation, edge, p, c)
        ):
            continue
        made = derivation.lanes[p].get(edge.output, [])
        taken = derivation.lanes[c].get(edge.input, [])
        on_chip.update(made)
        if (
            group.get(p, p) == group.get(c, c)
            or edge.kind is EdgeKind.CASCADE
            or any(f in made_on_cores for f in made)
        ):
            on_chip.update(taken)
        else:
            read_at.update(taken)
    pools: dict[tuple[int, int], set[ObjectFifo]] = {}
    for s, (_, recorded) in enumerate(derivation.recorded):
        own = list(
            dict.fromkeys(
                core.owner for core in recorded.cores if isinstance(core.owner, Worker)
            )
        )
        for k, worker in enumerate(own):
            key = (group.get(s, s), k)
            for h in worker.fifos:
                if not isinstance(h, ObjectFifoHandle):
                    continue
                fifo = h.object_fifo
                if fifo in read_at or (
                    fifo not in on_chip
                    and not any(
                        isinstance(e, Worker)
                        for e in h.all_of_endpoints()
                        if e is not worker
                    )
                ):
                    pools.setdefault(key, set()).add(fifo)
    for (s, k), fifos in pools.items():
        n = 2 * len(fifos)
        if n > locks:
            steps = [t for t in range(len(derivation.ops)) if group.get(t, t) == s]
            names = ", ".join(
                f"{t} ({type(derivation.ops[t]).__name__})" for t in steps
            )
            return (
                f"step{'s' if len(steps) > 1 else ''} {names}'s core {k} holds {n} "
                f"locks, a pair a pool; a core tile has {locks}"
            )
    return None


def _reconfigures(call: Timed, profile: Profile, device: Device) -> bool:
    """Whether ``call``'s full ELF under ``profile`` configures the array at every call, as the composer decides (``Composition``).

    Applied as its build applies it (``Applied.of``). Where it runs more than
    one design or fusion, or a traced step: one is configured by the first
    dispatch alone, so its loads neither expand nor stream.

    Raises:
        NotImplementedError: Its build waits on applying ``profile``
            (``Recording.selected``, ``apply_profile``).
    """
    with set_current_device(device):
        selected, chosen = call.recording.selected(
            profile, call.values, [values for _, values in call.timed_points()]
        )
        applied, fused, _ = apply_profile(selected, chosen, device, batched=True)
        inside = {s for fusion in fused for s in fusion.steps}
        names = {
            OperatorDesign(step.op).name
            for s, step in enumerate(applied.steps)
            if s not in inside
        } | {
            fusion.name(
                [OperatorDesign(applied.steps[s].op).name for s in fusion.steps]
            )
            for fusion in fused
        }
    return len(names) > 1 or any(step.op.trace is not None for step in applied.steps)


def _resident_lanes(
    recording: Recording, profile: Profile, device: Device
) -> tuple[dict[str, tuple[int, ...]], tuple[KeptLane, ...]]:
    """Return the memtile column each lane of each buffer ``profile``'s configurations keep on chip is pinned to, and those lanes.

    As the build pins them (``Recording.resided``): each read by its
    configuration's first match (every run of a step, where it names designs:
    ``Configuration.by_shape``), its members' tunables as the configuration
    gives them (``narrowed``). A buffer whose reader is not kept yet
    (``kept_on_chip``) is left out, for its configuration's fit to wait on.
    Every configuration fitted holds each lane it does not read
    (``compose.hold``), as the build's do.

    Raises:
        NoMemtileHolds: No assignment of the lanes to memtiles holds them
            all, as the build refuses (``pinned``).
        NotImplementedError: Pinning them runs past the search's steps.
    """
    nbytes: dict[str, list[int]] = {}
    kept: dict[str, tuple[str, tuple[int, ...], Any]] = {}
    together: list[set[str]] = []
    for entry in profile.entries():
        root = entry.root
        found = recording.occurrences(entry)
        if not isinstance(root, Configuration) or not root.resident or not found:
            continue
        together.append(set(root.resident))
        try:
            with set_current_device(device):
                runs = [(s,) for s in found[0]]
                if root.by_shape:
                    root = root.present(recording.runs(entry))
                    runs = [r for r in recording.runs(entry) if r]
                members = narrowed(root, found[0], recording, runs).steps()
                # Every run of a step naming its design reads what it keeps.
                for s, m in (
                    (s, m) for run, m in zip(runs, members, strict=True) for s in run
                ):
                    op = recording.steps[s].op
                    given = m.uncoded_tunables()
                    op = (op._with_tunables(**given) if given else op).resolved(device)
                    names = {
                        b.name: ref.root
                        for ref, b in zip(recording.steps[s].refs(), op.buffers)
                        if ref.root in root.resident
                    }
                    if not names:
                        continue
                    operands = {b.name: b for b in op.buffers}
                    for (name, symbol, each, _), buffer in zip(
                        kept_on_chip(op, names).resident, names.values(), strict=True
                    ):
                        item = bfp.itemsize(operands[name].dtype)
                        nbytes[buffer] = [n * item for n in each]
                        dtype = np_ndarray_type_get_dtype(operands[name].obj_type)
                        kept[buffer] = symbol, each, dtype
        except NotImplementedError:
            continue
    pins = pinned(nbytes, device, together)
    return pins, tuple(
        KeptLane(symbol, k, count, dtype, pins[buffer][k])
        for buffer, (symbol, counts, dtype) in kept.items()
        for k, count in enumerate(counts)
    )


def _configuration_fit(
    configuration: Configuration,
    match: tuple[int, ...],
    recording: Recording,
    values: Mapping[str, int],
    after: Sequence[set[int]],
    device: Device,
    core_rows: int,
    placements: Sequence[str],
    pins: Mapping[str, tuple[int, ...]],
    held: Sequence[KeptLane],
    streams: bool,
    torn: bool,
    designed: Designs | None = None,
    runs: Sequence[Sequence[int]] | None = None,
) -> Fit | list[str]:
    """Return ``configuration``'s refusal at ``match``, its steps in ``recording``, or what is not fitted of it yet.

    Parts that run at once (``Configuration.concurrent``) must be
    independent: no step of one on a path (``after``) from another's, and a
    part's nested regions must choose one runtime plan, as one region of
    steps runs one (``Region.flattened``). The
    cores its steps take are then counted against the array, or the
    ``columns`` it is given, ``core_rows`` cores each: steps of one array
    share its cores unless they run at once, and a region's steps each take
    their own, as a fusion's members do, steps sharing a worker counted once.
    A configuration of steps alone is placed last, as one device
    configuration, as a packing is.

    Args:
        configuration: The configuration fitted.
        match: The recording's step each of its steps is, depth-first.
        recording: The recording it is matched in.
        values: The call's per-call values (``Timed.values``).
        after: Each step's readers later in the recording.
        device: The device.
        core_rows: The core tiles a column holds.
        placements: The placer's settings a fit may try.
        pins: The memtile column each lane of each buffer the profile keeps
            on chip is pinned to, by buffer (``pinned``), its readers placed
            on them as built.
        held: Those lanes, a placeholder of each its steps do not read held
            where it is placed, as every configuration of the build holds
            them.
        streams: Its image loads each configuration as control packets, the
            overlay placed and routed beside it.
        torn: Its image tears its configurations down, any of them asking
            (``packaged``).
        designed: The member designs its analysis builds alone (``Designs``).
        runs: Each of its steps' every run, where it names designs
            (``Configuration.by_shape``, ``Recording.runs``): each run's design
            loads with the rest, another run's where its own call gives it
            other tunables, and each is counted, kept on chip and placed as
            the one at ``match`` is. None counts its steps at ``match`` alone.

    Returns:
        A ``Fit`` refusing it, or each thing not fitted yet.
    """
    if designed is None:
        designed = Designs()
    spans = []
    at = 0
    for part in configuration.parts:
        spans.append(match[at : at + len(part.steps())])
        at += len(part.steps())
    if configuration.concurrent is not None:
        refused = _independent(spans, after, recording, "its parts")
        if refused is not None:
            return refused
    for part in configuration.parts:
        if isinstance(part, Region):
            try:
                part.flattened()
            except ValueError as e:  # its regions choose different runtime plans
                return Fit(False, "analysis", str(e))
    try:
        with set_current_device(device):
            configuration = narrowed(configuration, match, recording, runs)
        derivation = Derivation(
            Region(configuration.parts),
            recording,
            device,
            values,
            match=tuple(match),
            designs=designed,
        )
    except NotImplementedError as e:
        return [str(e)]
    cores = [len(recorded.cores) for _, recorded in derivation.recorded]
    # Each step it loads and its operator: every run, where it names designs.
    every = list(zip(match, derivation.ops, strict=True))
    for k, (run, m) in enumerate(
        zip(runs, configuration.steps(), strict=True) if runs is not None else ()
    ):
        given = m.uncoded_tunables()
        with set_current_device(device):
            every += [
                (
                    s,
                    (
                        recording.steps[s].op._with_tunables(**given)
                        if given
                        else recording.steps[s].op
                    ).resolved(device),
                )
                for s in run
                if s != match[k]
            ]
    arrays: dict[object, int] = {}
    own = 0
    at = 0
    for part in configuration.parts:
        steps = range(at, at + len(part.steps()))
        at += len(part.steps())
        if isinstance(part, Member) and configuration.concurrent is None:
            key = derivation.ops[steps[0]].array_key()
            arrays[key] = max(arrays.get(key, 0), cores[steps[0]])
            continue
        own += (
            part.cores(cores[steps.start : steps.stop])
            if isinstance(part, Region)
            else cores[steps[0]]
        )
    for _, op in every[len(match) :]:
        arrays[op.array_key()] = max(arrays.get(op.array_key(), 0), design_cores(op))
    needed = own + sum(arrays.values())
    width = device.cols if configuration.columns is None else configuration.columns
    wider = [
        op
        for _, op in every
        if "num_aie_columns" in op.declaration.tunables and op.num_aie_columns > width
    ]
    if wider:
        return Fit(
            False,
            "counts",
            f"{type(wider[0]).__name__} takes {wider[0].num_aie_columns} columns; "
            f"its configuration has {width}",
        )
    if needed > width * core_rows:
        return Fit(
            False,
            "counts",
            f"its steps take {needed} cores; "
            + (
                f"{device.resolve()} has {width * core_rows}"
                if configuration.columns is None
                else f"its {width} columns hold {width * core_rows}"
            ),
        )
    # The bytes of each buffer its steps read or write, the most one moves.
    sizes: dict[str, int] = {}
    for s, _ in every:
        step = recording.steps[s]
        for ref, operand in zip(step.refs(), step.op.buffers):
            sizes[ref.root] = max(sizes.get(ref.root, 0), operand.nbytes)
    for name in configuration.resident:
        if name not in sizes:
            return Fit(
                False,
                "counts",
                f"it keeps {name!r} on chip, which none of its steps reads or writes",
            )
    unbuilt = [
        f"building a configuration with {what} is not built yet"
        for what, kept in (
            (
                "buffers resident on chip and regions among its parts",
                configuration.resident
                and not all(isinstance(p, Member) for p in configuration.parts),
            ),
            (
                # A teardown, in place of the reset between configurations,
                # keeps what a reset clears.
                f"buffers resident on chip on {device.name}, whose reset clears "
                f"data memory, untorn down",
                configuration.resident
                and not configuration.teardown
                and not get_target_model(device.resolve()).reset_keeps_data_memory(),
            ),
            (
                f"buffers resident on chip on {device.name}, which dispatches "
                f"no full ELF,",
                configuration.resident and not device.can_dispatch_full_elf,
            ),
            (
                # The build runs it wrong on npu2 (COMPILER-FAILURES): aiecc's
                # teardown skips draining cores whose loops have no end.
                "buffers resident on chip in an image torn down between its "
                "configurations,",
                configuration.resident and torn and len(recording.steps) > 1,
            ),
        )
        if kept
    ]
    # Each step reading a buffer kept on chip reads it from there, as built.
    _, writers = recording.users()
    written = sorted(set(writers) & set(configuration.resident))
    if written:
        unbuilt.append(
            f"keeping {written[0]}, which step {writers[written[0]][0]} writes, "
            f"resident on chip across configurations is not built yet"
        )
    elif configuration.resident:
        for k, (s, op) in enumerate(every):
            names = {
                b.name: ref.root
                for ref, b in zip(recording.steps[s].refs(), op.buffers)
                if ref.root in configuration.resident
            }
            if not names:
                continue
            try:
                with set_current_device(device):
                    every[k] = (s, kept_on_chip(op, names, pins))
            except NotImplementedError as e:
                unbuilt.append(str(e))
                break
        # Each lane holds the stream its reader is sent a call, a memtile's
        # worth at most (a GEMV re-sends its matrix every batch).
        lanes: dict[str, list[int]] = {}
        for _, op in every:
            items = {b.name: bfp.itemsize(b.dtype) for b in op.buffers}
            for name, symbol, counts, _ in op.resident:
                lanes[symbol] = [n * items[name] for n in counts]
        memtile = get_target_model(device.resolve()).get_mem_tile_size()
        kept = sum(sum(each) for each in lanes.values())
        if any(n > memtile for each in lanes.values() for n in each) or kept > (
            width * memtile
        ):
            return Fit(
                False,
                "counts",
                f"it keeps {kept} bytes on chip ({', '.join(configuration.resident)}), "
                f"its lanes' streams a call, a lane of {max(map(max, lanes.values()))}; "
                f"a memtile holds {memtile}, the memtiles of its {width} columns "
                f"{width * memtile}",
            )
    if (
        unbuilt
        or configuration.concurrent is not None
        or not all(isinstance(p, Member) for p in configuration.parts)
    ):
        # Parts run at once are placed as their pack, and regions among its
        # parts as the one region they run in (``in_turn``), in fit.
        return unbuilt
    tried = [s for s in placements if s in BUILT_PLACERS]
    untried = [s for s in placements if s not in BUILT_PLACERS]
    if not tried:
        return [
            f"placing it under {', '.join(untried)} is not built yet: the build "
            f"places only as {', '.join(BUILT_PLACERS)} do"
        ]
    with set_current_device(device):
        designs = {OperatorDesign(op).name: op for _, op in every}
        refused = group_fit_verdict(
            list(designs.values()),
            placers=tuple(BUILT_PLACERS[s] for s in tried),
            held=held,
            streams=streams,
        )
    if refused is not None and untried:
        return [
            f"the placer refuses it under {', '.join(tried)} ({refused}); trying "
            f"{', '.join(untried)} is not built yet: the build places only as "
            f"{', '.join(BUILT_PLACERS)} do"
        ]
    if refused is not None:
        return Fit(False, "placer", refused)
    return []


def check(
    profile: Profile,
    base: Profile,
    calls: Sequence[Timed],
    device: Device,
    refinement: Refinement,
    base_calls: Sequence[Timed] | None = None,
    lock: NpuLock | None = None,
) -> Check:
    """Hold ``calls`` built under ``profile`` to ``base_calls`` built under ``base``, run on the NPU on the same inputs.

    ``profile`` must fit first (``fit``). Each call is built both ways
    (``Applied``, the profile's composition entries included) and each side
    run on the same seeded inputs and states at its own call's points: its
    values (each of its points', ``Timed.timed_points``), then those with
    each of its bounds halved (``_bound_points``). A base call's values pair
    with its call's in order, and its halved bounds with the call's that cut
    the same returned output extents (else by name); each pair must cut
    every returned output alike. Every output within its bound, carried
    buffer and state must be bit-identical (``_bit_identical``). A version
    whose schedule runs several calls a command or keeps commands in flight
    runs its draws so batched instead, against them called one at a time
    (``_batched``), and a base that batches calls ``profile`` runs one at a
    time the other way about. Calls that hold state run in order instead, each side at
    its own values, its states carried into its next call (``_in_order``).
    A call checked apart that carries values to the next
    (``Recording.carry``) and is not given them starts each at both ends of
    its recorded range (``_started``), as a first call may. Held to
    ``NO_WORSE``, each call is instead no worse than the base's against its
    reference at each pair of points (``_no_worse``), each side's calls one
    at a time; a version the profile batches then holds its batches
    bit-identical to its calls one at a time (``_batched``), as ``EXACT``
    does. Where a profile has variants, each pair of points runs on the
    design its values select (``Recording.ranges_at``): a call whose points
    select several is checked as one call per design, each at its own pairs.

    Args:
        profile: The profile checked.
        base: The profile it is held to.
        calls: The graph's calls.
        device: The device.
        refinement: The rule it is held to.
        base_calls: The calls ``base`` runs, where they are not ``calls``
            (the operator a graph replaces): one for each of ``calls``, in
            their order. Each returns its call's outputs; held ``EXACT`` it
            takes its call's inputs as they are, held ``NO_WORSE`` it reads
            some of them, by name.
        lock: Held from each side's first run until its builds are
            released (``NpuLock``); none taken where None.

    Raises:
        ValueError: ``profile`` does not fit, an entry matches none of the
            calls (``fit``), a call leaves the host nothing to compare, or
            ``base_calls`` does not pair with ``calls`` as above (or pairs
            calls of one version with base calls of several, holds other
            states, or is checked at points that do not pair with its
            call's).
        NotImplementedError: What is not checked yet: a no-worse call that
            carries state (``_no_worse``), a call checked apart that carries
            a value to the next with no range recorded to start it in, a call
            holding state at points of several designs, and what ``fit`` or
            the composer (``composed``) does not take yet.
    """
    fitted = fit(profile, calls, device)
    if not fitted.ok:
        raise ValueError(f"the profile does not fit ({fitted.stage}): {fitted.why}")
    for call in calls:
        recording = call.recording
        if not (recording.outputs or recording.feedback or recording.states):
            raise ValueError(
                f"{recording.name} leaves the host no output, carried buffer or "
                f"state to compare"
            )
    olds = list(calls if base_calls is None else base_calls)
    if len(olds) != len(calls):
        raise ValueError(
            f"{len(calls)} calls and {len(olds)} base calls: base_calls holds one "
            f"for each call, in their order"
        )
    pairs = list(zip(calls, olds, strict=True))
    versions: dict[Version, Version] = {}
    for call, old in pairs:
        new, was = call.recording, old.recording
        if versions.setdefault(new.version, was.version) != was.version:
            raise ValueError(
                f"{new.name}: calls of its version pair with base calls of several "
                f"versions, so neither side builds the version once"
            )
        takes, gives = (
            [(h.name, tuple(h.shape), np.dtype(h.dtype)) for h in r.inputs]
            for r in (was, new)
        )
        if refinement is Refinement.NO_WORSE:
            unread = [t[0] for t in takes if t not in gives]
        else:
            unread = [] if takes == gives else [t[0] for t in takes]
        if unread:
            raise ValueError(
                f"{was.name} is held against {new.name}, which does not give it "
                f"{', '.join(unread)} by name, shape and dtype"
                + ("" if refinement is Refinement.NO_WORSE else ", in order")
            )
        returns, returned = (
            {(h.name, tuple(h.shape), np.dtype(h.dtype)) for h in r.returned}
            for r in (was, new)
        )
        if returns != returned:
            raise ValueError(
                f"{was.name} returns {sorted(n for n, *_ in returns)} and "
                f"{new.name} {sorted(n for n, *_ in returned)}: not one result to "
                f"hold them to"
            )
        holds, holding = (
            {(h.name, tuple(h.shape), np.dtype(h.dtype)) for _, h in r.states.values()}
            for r in (was, new)
        )
        if holds != holding:
            raise ValueError(
                f"{was.name} holds states {sorted(n for n, *_ in holds)} and "
                f"{new.name} {sorted(n for n, *_ in holding)}: not one set of "
                f"states to start them from"
            )
    checked = []
    for call, old in pairs:
        _, batching = _one_at_a_time(profile, call.recording.version)
        merging = [
            s
            for s in base.schedules()
            if s.version == old.recording.version
            and (s.calls_per_command > 1 or s.size is not None)
        ]
        # The base batching what the profile runs one at a time: held the
        # other way about, its batches to these calls apart (bit-identity is
        # symmetric).
        mirrored = (
            merging[:1] if refinement is Refinement.EXACT and not batching else []
        )
        if refinement is Refinement.EXACT and not batching and not mirrored:
            call, old = _started(call), _started(old)
        timed, halved = [], []
        for side in (old, call):
            timed.append([v for _, v in side.timed_points()])
            # A halved bound is known across the two sides by the returned
            # output extents it cuts, else by its name.
            by = {}
            for point in _bound_points(side.recording, side.values):
                name = next(k for k in point if point[k] != side.values[k])
                cuts = frozenset(
                    (h.name, axis)
                    for h in side.recording.returned
                    for axis, bound in h.valid.items()
                    if bound.value.name == name
                )
                by[cuts or name] = (name, point)
            halved.append(by)
        unpaired = [
            sorted(n for k, (n, _) in mine.items() if k not in theirs)
            for mine, theirs in ((halved[0], halved[1]), (halved[1], halved[0]))
        ]
        if len(timed[0]) != len(timed[1]) or any(unpaired):
            raise ValueError(
                f"{old.recording.name} is checked at "
                f"{len(timed[0]) + len(halved[0])} points and "
                f"{call.recording.name} at {len(timed[1]) + len(halved[1])}"
                + (
                    f", halving {unpaired[0]} and {unpaired[1]}, which cut no "
                    f"output extent the other side's bounds cut"
                    if any(unpaired)
                    else ""
                )
                + ": a base call's points pair with its call's in order, one "
                "for one"
            )
        at = list(zip(*timed, strict=True)) + [
            (halved[0][k][1], point) for k, (_, point) in halved[1].items()
        ]
        returned = {h.name: h for h in call.recording.returned}
        for values in [(old.values, call.values), *at]:
            wrong = []
            for h in old.recording.returned:
                # An axis whose bound is not given (a call's points give it)
                # is whole, as _bound_points leaves it.
                cut = [
                    tuple(
                        (
                            len(range(*slice(side.valid[axis].evaluate(v)).indices(n)))
                            if axis in side.valid and side.valid[axis].value.name in v
                            else n
                        )
                        for axis, n in enumerate(side.shape)
                    )
                    for side, v in ((h, values[0]), (returned[h.name], values[1]))
                ]
                if cut[0] != cut[1]:
                    wrong.append(f"{h.name} ({cut[0]} against {cut[1]})")
            if wrong:
                raise ValueError(
                    f"{old.recording.name} at {dict(values[0])} and "
                    f"{call.recording.name} at {dict(values[1])} select other "
                    f"extents of {', '.join(wrong)}: a pair of points cuts each "
                    f"returned output alike"
                )
        checked.append((call, old, at, batching, mirrored))
    # A call whose points select several designs (Variants) is checked as one
    # call per design, each at its own pairs of points.
    split = []
    for call, old, at, batching, mirrored in checked:
        designs: dict[tuple, list] = {}
        for values in at:
            key = tuple(
                tuple(box for box, _ in side.recording.ranges_at(chosen, v))
                for side, chosen, v in (
                    (old, base, values[0]),
                    (call, profile, values[1]),
                )
            )
            designs.setdefault(key, []).append(values)
        if len(designs) == 1:
            split.append((call, old, at, batching, mirrored))
            continue
        if call.recording.states or old.recording.states:
            raise NotImplementedError(
                f"{call.recording.name}: checking a call that holds state at points "
                f"of several designs is not built yet: split by design, its calls "
                f"would carry the state out of order"
            )
        split += [
            (
                dataclasses.replace(call, values=pairs[0][1], points=()),
                dataclasses.replace(old, values=pairs[0][0], points=()),
                pairs,
                batching,
                mirrored,
            )
            for pairs in designs.values()
        ]
    checked = split
    if refinement is Refinement.NO_WORSE:
        for call, old, at, batching, _ in checked:
            one, _ = _one_at_a_time(profile, call.recording.version)
            held, _ = _one_at_a_time(base, old.recording.version)
            why = _no_worse(one, held, call, old, device, at, lock)
            if why is None and batching:
                why = _batched(
                    profile,
                    one,
                    call,
                    call,
                    device,
                    batching[0],
                    [(v, v) for _, v in at],
                    lock,
                )
            if why is not None:
                return Check(False, refinement, why)
        return Check(True, refinement)
    apart = []
    for call, old, at, batching, mirrored in checked:
        if mirrored:
            why = _batched(
                base,
                profile,
                old,
                call,
                device,
                mirrored[0],
                [(c, o) for o, c in at],
                lock,
            )
        elif batching:
            why = _batched(profile, base, call, old, device, batching[0], at, lock)
        else:
            apart.append((call, old, at))
            continue
        if why is not None:
            return Check(False, refinement, why)
    if len(apart) > 1 and any(call.recording.states for call, _, _ in apart):
        why = _in_order(
            profile, base, [(call, old) for call, old, _ in apart], device, lock
        )
        return Check(why is None, refinement, why)
    for call, old, at in apart:
        why = _bit_identical(profile, base, call, old, device, at, lock)
        if why is not None:
            return Check(False, refinement, why)
    return Check(True, refinement)


def _started(call: Timed) -> Timed:
    """Return ``call`` at its two points: each value it carries and is not given at both ends of its recorded range.

    The carry is ``Recording.carry``, the range ``Recording.limits``. A
    first call may start it anywhere in that range, so an offset read
    wrongly at one end shows at the other.

    Raises:
        NotImplementedError: It carries a value it is not given and no
            recorded range says where it may start.
    """
    recording = call.recording
    unfed = sorted(set(recording.carry) - set(call.values))
    ends = {
        name: sorted(
            {
                k
                for limit in recording.limits
                if limit.plus is None and limit.expression.value.name == name
                for k in (limit.lo, limit.hi - 1)
                if limit.evaluate({name: k}) == k
            }
        )
        for name in unfed
    }
    bare = [name for name, at in ends.items() if not at]
    if bare:
        raise NotImplementedError(
            f"{recording.name}: checking calls that carry {', '.join(bare)} "
            f"from one to the next, one call apart, is not built yet: no first "
            f"call starts the carry, and no recorded range says where it may"
        )
    if not unfed:
        return call
    points = [
        {**call.values, **{name: at[k] for name, at in ends.items()}} for k in (0, -1)
    ]
    for point in points:
        recording.check_limits(point)
    return dataclasses.replace(
        call,
        values=points[0],
        points=tuple(Point(1 / len(points), p) for p in points),
    )


def _one_at_a_time(
    profile: Profile, version: Version
) -> tuple[Profile, list[Schedule]]:
    """Return ``profile`` with ``version``'s calls run one a command, one in flight and unmerged, and the schedules that batched them."""
    one = profile.copy()
    batching = [
        s
        for s in profile.schedules()
        if s.version == version
        and (s.commands_in_flight > 1 or s.calls_per_command > 1 or s.size is not None)
    ]
    for s in batching:
        one.replace_schedule(
            s,
            dataclasses.replace(
                s, calls_per_command=1, commands_in_flight=1, size=None
            ),
        )
    return one, batching


def _batched(
    profile: Profile,
    base: Profile,
    call: Timed,
    old: Timed,
    device: Device,
    schedule: Schedule,
    at: Sequence[tuple[Mapping[str, int], Mapping[str, int]]],
    lock: NpuLock | None = None,
) -> str | None:
    """Return how ``call``'s draws, run as ``schedule`` batches them under ``profile``, first differ from ``old``'s apart under ``base``, or None.

    ``calls * (2 * commands_in_flight + 1)`` calls, ``calls`` the version's
    a command (``Recording.calls``: back to back, or merged into one), each on
    its seeded draw, in turn at each pair of points ``at`` (``old``'s, then
    ``call``'s), so calls of one command differ, from one set of seeded
    states:
    batched through ``CarriedLoop.calls`` (where the version carries values,
    the first call's, the Emit giving the rest), ``calls`` a command and
    ``commands_in_flight`` commands in flight; apart each an ordinary call.
    Every returned output of each call within its bound, and every state
    after the last, must be bit-identical. A base that batches the version's
    calls too runs them one at a time (``_one_at_a_time``): a fault both
    batchings share does not pass.
    """
    recording = call.recording
    one, _ = _one_at_a_time(base, old.recording.version)
    with set_current_device(device):
        graphs = (
            Applied.of(old, one, device).built(device),
            Applied.of(call, profile, device).built(device),
        )
    per, depth = graphs[1].recording.calls, schedule.commands_in_flight
    draws = [drawn_inputs(recording, seed) for seed in range(per * (2 * depth + 1))]
    paired = [at[k % len(at)] for k in range(len(draws))]
    rng = np.random.default_rng(len(draws))
    states = {h.name: _random_tensor(h, rng) for _, h in recording.states.values()}
    owns = [{h.name: s for s, h in g.recording.states.values()} for g in graphs]
    with lock or contextlib.nullcontext():
        try:
            for graph, own in zip(graphs, owns, strict=True):
                for name, content in states.items():
                    graph.write(own[name], content)
            apart = []
            for tensors, (values, _) in zip(draws, paired, strict=True):
                graphs[0](*tensors, **values)
                returned = graphs[0].returned()
                apart.append(
                    {
                        h.name: returned[h.name][h.valid_index(values)]
                        for h in old.recording.returned
                    }
                )
            with set_current_device(device):
                loop = CarriedLoop(graphs[1], graphs[1], depth)
                batched = loop.calls(
                    [
                        (
                            (tensors, values)
                            if k == 0 or graphs[1].emit is None
                            else ((), {})
                        )
                        for k, (tensors, (_, values)) in enumerate(
                            zip(draws, paired, strict=True)
                        )
                    ]
                )
            for k, (want, got, (_, values)) in enumerate(
                zip(apart, batched, paired, strict=True)
            ):
                differ = [
                    h.name
                    for h in recording.returned
                    if not np.array_equal(
                        want[h.name], got[h.name][h.valid_index(values)]
                    )
                ]
                if differ:
                    return (
                        f"{recording.name}: call {k} of {len(draws)}, {per} a command "
                        f"and {depth} in flight: {', '.join(differ)} not bit-identical"
                    )
            differ = [
                name
                for name in states
                if not np.array_equal(
                    graphs[0].read(owns[0][name]), graphs[1].read(owns[1][name])
                )
            ]
            if differ:
                return (
                    f"{recording.name}: after {len(draws)} calls, {per} a command and "
                    f"{depth} in flight: {', '.join(differ)} not bit-identical"
                )
        finally:
            for graph in graphs:
                graph.release()
    return None


def _bit_identical(
    profile: Profile,
    base: Profile,
    call: Timed,
    old: Timed,
    device: Device,
    at: Sequence[tuple[Mapping[str, int], Mapping[str, int]]],
    lock: NpuLock | None = None,
) -> str | None:
    """Return how ``call`` under ``profile`` first differs from ``old`` under ``base``, or None.

    Each runs at its own of each pair of points ``at`` (``old``'s, then
    ``call``'s). Both take one seeded draw of ``old``'s inputs, and before
    each point one set of seeded states, by name (``_differ``).
    """
    recording = old.recording
    inputs = drawn_inputs(recording, 0)
    rng = np.random.default_rng(1)
    states = {h.name: _random_tensor(h, rng) for _, h in recording.states.values()}
    with set_current_device(device):
        graphs = (
            Applied.of(old, base, device).built(device),
            Applied.of(call, profile, device).built(device),
        )
        begun = time.perf_counter()
        owns = [{h.name: s for s, h in g.recording.states.values()} for g in graphs]
        with lock or contextlib.nullcontext():
            try:
                for values in at:
                    for graph, own, given in zip(graphs, owns, values, strict=True):
                        for name, content in states.items():
                            graph.write(own[name], content)
                        graph(*inputs, **given)
                    differ = _differ(*graphs, old.recording, call.recording, values)
                    if differ:
                        return (
                            f"{call.recording.name}: {', '.join(differ)} not "
                            f"bit-identical to it as before at {values[1]}"
                            + (
                                ""
                                if values[0] == values[1]
                                else f" (before {values[0]})"
                            )
                        )
            finally:
                for graph in graphs:
                    graph.release()
                Spent.charge(timing_s=time.perf_counter() - begun)
    return None


def _differ(
    before: CompiledGraph,
    after: CompiledGraph,
    old: Recording,
    new: Recording,
    at: tuple[Mapping[str, int], Mapping[str, int]],
) -> list[str]:
    """Return what ``after``'s last call, built from ``new`` and run at ``at[1]``, left the host other than ``before``'s, from ``old`` at ``at[0]``, by name.

    Each output within its bound (past it an operator may write whole
    tiles), each buffer carried to the next call and each state; a name
    only one side leaves differs too.
    """
    left = []
    for graph, recording, values in ((before, old, at[0]), (after, new, at[1])):
        held = {h.name: graph.read(h)[h.valid_index(values)] for h in recording.outputs}
        held.update(
            (h.ref().root, graph.read(h))
            for step in recording.steps
            for h in step.slots
            if h.ref().root in recording.feedback and h.ref().nbytes is None
        )
        held.update((h.name, graph.read(s)) for s, h in graph.recording.states.values())
        left.append(held)
    return [
        name
        for name in dict.fromkeys([*left[0], *left[1]])
        if name not in left[0]
        or name not in left[1]
        or not np.array_equal(left[0][name], left[1][name])
    ]


def _no_worse(
    profile: Profile,
    base: Profile,
    call: Timed,
    old: Timed,
    device: Device,
    at: Sequence[tuple[Mapping[str, int], Mapping[str, int]]],
    lock: NpuLock | None = None,
) -> str | None:
    """Return why ``call`` under ``profile`` is worse than ``old`` under ``base`` against the recording's reference, or None where it is no worse.

    Each runs at its own of each pair of points ``at`` (``old``'s, then
    ``call``'s), on every draw.

    A change upstream of a step that ``selects`` is held bit-identical
    instead, in what the selecting step reads as in every output: an error
    there, however small, can flip a choice. Otherwise, on each of
    ``NO_WORSE_DRAWS`` seeded draws (odd ones stress, their floats scaled
    over four decades), each returned output's error against
    ``Recording.reference`` must be no larger than ``old``'s in mean square
    and in its ``NO_WORSE_QUANTILE`` quantile of |e|, and finite; a
    bit-identical output ties. The reference is ``old``'s recording's, the
    untuned build's. An input whose contents ``call`` gives
    (``Timed.contents``) holds them on every draw, unscaled, and ``old``
    reads the inputs it takes by name.

    Raises:
        NotImplementedError: The call carries a buffer or a state to the
            next, which this does not hold yet.
    """
    recording = call.recording
    if recording.states or recording.feedback:
        raise NotImplementedError(
            "holding a call that carries state to no-worse is not built yet"
        )
    with set_current_device(device):
        before, after = Applied.of(old, base, device), Applied.of(call, profile, device)
        olds, news = before.fingerprint(device), after.fingerprint(device)
    # Steps are the applied recordings', as the fingerprints index them. A
    # substitution, a step split or one run again builds other steps, none
    # paired one to one: every one is changed then.
    applied = after.recording
    if old.recording is recording and len(olds[0]) == len(news[0]):
        changed = {
            i for i, (a, b) in enumerate(zip(olds[0], news[0], strict=True)) if a != b
        } | {i for f in set(olds[1]) ^ set(news[1]) for i in f.steps}
    else:
        changed = set(range(len(applied.steps)))
    readers, _ = applied.users()
    reached = set(changed)
    frontier = list(changed)
    while frontier:
        for root in applied.steps[frontier.pop()].roots()[1]:
            for j in readers.get(root, []):
                if j >= 0 and j not in reached:
                    reached.add(j)
                    frontier.append(j)
    selecting = sorted(j for j in reached if applied.steps[j].op.selects)
    # Each buffer a selecting step reads, by root: held bit-identical, as
    # every output then is.
    watched = {
        slot.ref().root
        for j in selecting
        for b, slot in zip(
            applied.steps[j].op.buffers, applied.steps[j].slots, strict=True
        )
        if b.fills
    }
    given = {
        h.name: call.contents[h.ref().root]
        for h in recording.inputs
        if h.ref().root in call.contents
    }
    with set_current_device(device):
        graphs = before.built(device), after.built(device)
    with lock or contextlib.nullcontext():
        try:
            for draw in range(NO_WORSE_DRAWS):
                rng = np.random.default_rng(draw)
                tensors = {
                    h.name: t
                    for h, t in zip(
                        recording.inputs, drawn_inputs(recording, draw), strict=True
                    )
                }
                tensors.update(given)
                if draw % 2:
                    for h in recording.inputs:
                        if h.name in given:
                            continue
                        if np.dtype(h.dtype).kind == "f" or np.dtype(h.dtype).name == (
                            "bfloat16"
                        ):
                            scale = 10.0 ** rng.uniform(-2, 2, h.shape)
                            tensors[h.name] = (
                                tensors[h.name].astype(np.float64) * scale
                            ).astype(h.dtype)
                for point in at:
                    where = f" at {dict(point[1])}" if point[1] else ""
                    got = []
                    for graph, side, built, values in zip(
                        graphs, (old, call), (before, after), point, strict=True
                    ):
                        graph(
                            *(tensors[h.name] for h in side.recording.inputs), **values
                        )
                        read = {
                            h.name: np.array(graph.read(h)[h.valid_index(values)])
                            for h in side.recording.returned
                        }
                        for step in built.recording.steps:
                            for slot in step.slots:
                                if (
                                    slot.ref().root in watched
                                    and slot.ref().nbytes is None
                                ):
                                    read.setdefault(
                                        f"{slot.ref().root} (selected from)",
                                        np.array(graph.read(slot)),
                                    )
                        got.append(read)
                    if watched:
                        differ = sorted(
                            name
                            for name in got[0].keys() | got[1].keys()
                            if name not in got[0]
                            or name not in got[1]
                            or got[0][name].view(np.uint8).tobytes()
                            != got[1][name].view(np.uint8).tobytes()
                        )
                        if differ:
                            return (
                                f"{recording.name}: the change reaches step "
                                f"{selecting[0]} "
                                f"({type(applied.steps[selecting[0]].op).__name__}), "
                                f"which selects, so only an exact change is taken "
                                f"there; on draw {draw}{where} {', '.join(differ)} differ"
                            )
                        continue
                    want, _ = old.recording.reference(tensors, point[0])
                    for h, ref in zip(old.recording.returned, want, strict=True):
                        u, t = got[0][h.name], got[1][h.name]
                        if np.array_equal(u.view(np.uint8), t.view(np.uint8)):
                            continue
                        exact = np.asarray(ref, dtype=np.float64)
                        errors = [np.abs(x.astype(np.float64) - exact) for x in (u, t)]
                        ms = [float(np.mean(e**2)) for e in errors]
                        tail = [
                            float(np.quantile(e, NO_WORSE_QUANTILE)) for e in errors
                        ]
                        if (
                            not np.isfinite([*ms, *tail]).all()
                            or ms[1] > ms[0]
                            or tail[1] > tail[0]
                        ):
                            return (
                                f"{recording.name}: {h.name} is worse than before on "
                                f"draw {draw}{where}: mean square {ms[1]:.3g} against "
                                f"{ms[0]:.3g}, {NO_WORSE_QUANTILE} |e| {tail[1]:.3g} "
                                f"against {tail[0]:.3g}"
                            )
        finally:
            for graph in graphs:
                graph.release()
    return None


def _in_order(
    profile: Profile,
    base: Profile,
    pairs: Sequence[tuple[Timed, Timed]],
    device: Device,
    lock: NpuLock | None = None,
) -> str | None:
    """Run each pair's call under ``profile`` and its base call under ``base``, in order, states carried; return the first difference, or None.

    Each side carries its states into its next call. Each version is built
    once each way, so a repeated call keeps what it carries. The calls start
    from one set of seeded states, shared by name across versions, and each
    side takes the call's seeded inputs at its own call's values; after
    each, every output within its bound, carried buffer and state must be
    bit-identical (``_differ``).
    """
    rng = np.random.default_rng(0)
    seeded: dict[str, np.ndarray] = {}
    for call, _ in pairs:
        for _, h in call.recording.states.values():
            seeded.setdefault(h.name, _random_tensor(h, rng))
    sides = [dict(seeded), dict(seeded)]
    built: dict = {}
    with lock or contextlib.nullcontext():
        try:
            for k, (call, old) in enumerate(pairs):
                recording = call.recording
                version = recording.version
                if version not in built:
                    with set_current_device(device):
                        built[version] = (
                            Applied.of(old, base, device).built(device),
                            Applied.of(call, profile, device).built(device),
                        )
                graphs = built[version]
                inputs = drawn_inputs(recording, k)
                owns = [
                    {h.name: s for s, h in g.recording.states.values()} for g in graphs
                ]
                at = (old.values, call.values)
                for graph, own, states, values in zip(
                    graphs, owns, sides, at, strict=True
                ):
                    for name, state in own.items():
                        graph.write(state, states[name])
                    graph(*inputs, **values)
                differ = _differ(graphs[0], graphs[1], old.recording, recording, at)
                for graph, own, states in zip(graphs, owns, sides):
                    states.update((n, graph.read(s).copy()) for n, s in own.items())
                if differ:
                    return (
                        f"{recording.name}, call {k} of {len(pairs)}: "
                        f"{', '.join(differ)} not bit-identical"
                    )
        finally:
            for graphs in built.values():
                for graph in graphs:
                    graph.release()
    return None


@dataclass(frozen=True)
class Switches:
    """How often a call's version switches design between calls, under a profile's variants.

    Attributes:
        rates: The switches into each design per call, by design (each set
            of variants' range, ``Recording.ranges_at``).
        at: Values selecting each design.
        ordered: Counted along the calls' order; else estimated from the
            points' shares as independent draws.
    """

    rates: dict[tuple, float]
    at: dict[tuple, dict[str, int]]
    ordered: bool

    @classmethod
    def of(cls, call: Timed, profile: Profile) -> Switches:
        """Return ``call``'s switches under ``profile``.

        In the calls' order where its recording carries every value a set
        of variants is over to the next call as an expression of that value
        alone (``Recording.carry``, as a decode position steps): from each
        timed point, its varied values stepped call by call while they stay
        in their recorded range (``Recording.value_range``), each change of
        design counted into the new one, over the calls stepped, weighted
        by the point. Else each pair of consecutive calls is taken as two
        independent draws of the points: a design's share times the rest.
        """
        recording = call.recording
        names = {v.name for v in recording.values}
        varied = [
            n
            for variants in profile.for_version(recording.version).variants()
            if set(variants.values) <= names
            for n in variants.values
        ]
        steps = {
            n: e
            for n in varied
            if isinstance(e := recording.carry.get(n), Affine) and e.value.name == n
        }
        ordered = bool(varied) and len(steps) == len(varied)
        spans = {n: recording.value_range(n) for n in varied}
        rates: dict[tuple, float] = {}
        at: dict[tuple, dict[str, int]] = {}
        points = call.timed_points()
        total = sum(w for w, _ in points)
        if not ordered:
            shares: dict[tuple, float] = {}
            for weight, values in points:
                key = tuple(box for box, _ in recording.ranges_at(profile, values))
                shares[key] = shares.get(key, 0.0) + weight / total
                at.setdefault(key, values)
            rates = {k: share * (1 - share) for k, share in shares.items()}
            return cls(rates, at, False)
        length = max(hi - lo + 1 for lo, hi in (s for s in spans.values() if s))
        for weight, values in points:
            keys = []
            current = dict(values)
            while len(keys) < length and all(
                span is None or span[0] <= current[n] <= span[1]
                for n, span in spans.items()
            ):
                key = tuple(box for box, _ in recording.ranges_at(profile, current))
                at.setdefault(key, dict(current))
                keys.append(key)
                current = {
                    **current,
                    **{n: e.evaluate(current) for n, e in steps.items()},
                }
            for before, after in zip(keys, keys[1:]):
                if before != after:
                    rates[after] = rates.get(after, 0.0) + weight / total / len(keys)
            for key in keys:
                rates.setdefault(key, 0.0)
        return cls(rates, at, True)


def measure(
    profile: Profile,
    base: Profile,
    calls: Sequence[Timed],
    device: Device,
    timing: Timing = Timing(),
    refinement: Refinement = Refinement.EXACT,
    lock: NpuLock | None = None,
    curtail: bool = False,
    model: CostModel | None = None,
) -> Measured:
    """Time ``calls`` built under ``profile`` against them built under ``base``, in pairs.

    ``profile`` must fit (``fit``). Each call is built both ways and timed
    interleaved on the NPU at each of its points, checked bit-identical as
    it goes where ``refinement`` is exact (``compare_graphs``); where either
    way batches the call's version (several calls a command, or commands in
    flight), batched, a call's time its batch's over its calls
    (``_time_batched``). A call's time is its points' medians,
    weighted; ``ratio`` weighs each point's median paired ratio by the
    base's time there, and each call's change is its own (``CallTime``:
    its points' median paired differences, weighted, and their standard
    error), so no call's time hides another's. Where ``profile`` has variants, each point runs on
    the design its values select (``Recording.ranges_at``), a call timed as
    one call per design; one that switches designs between calls
    (``Switches``: along the calls' order where its recording carries the
    varied values, else as independent draws of its points) adds what each
    switch costs on the device (``measure.switch_cost``, measured, into the
    cores of the design's first array, ``design_cores``). A call built
    alike both ways (``Applied.fingerprint``) is not timed: its change is
    none, and ``ratio`` and the seconds are over the calls timed.

    Args:
        profile: The profile timed.
        base: The profile it is timed against.
        calls: The graph's calls.
        device: The device.
        timing: How long each call is timed.
        refinement: How ``profile`` relates to ``base``: a no-worse one is
            timed without holding it bit-identical (``check`` holds it).
        lock: Held from each pair's first run until its builds are released
            (``NpuLock``); none taken where None.
        curtail: Price it cheaply, as search does each edit before taking
            one: a call whose changed steps none follow its points (a
            context) is timed at its shortest point alone, its change a fixed
            cost, and a point whose first round finds ``profile`` clearly the
            slower is timed no further (``compare_graphs``).
        model: Given a sample by each call of one design timed whose
            configurations ``profile`` changes (``switch_features``), its
            change no smaller than its noise: the change, with its time
            beyond what its steps' standalone times move
            (``survey.step_times``, at the points it was timed at; none
            where the host refuses that timing); None gives none.

    Raises:
        ValueError: ``profile`` does not fit.
        NotBitIdentical: An exact call is not bit-identical built both ways.
        NotImplementedError: What ``fit`` or the composer does not take yet.
    """
    fitted = fit(profile, calls, device)
    if not fitted.ok:
        raise ValueError(f"the profile does not fit ({fitted.stage}): {fitted.why}")
    seconds = base_seconds = weighted = 0.0
    timed: list[CallTime] = []
    for call in calls:
        known = Compared()
        parts = _by_design(call, (base, profile))
        switches = Switches.of(call, profile)
        switch_us = 0.0
        if any(switches.rates.values()):
            with set_current_device(device):
                fixed_us, per_core_us = switch_cost(
                    device, cache=Cache.here(), log=logger.info, lock=lock
                )
            for key, rate in switches.rates.items():
                if not rate:
                    continue
                into = dataclasses.replace(call, values=switches.at[key], points=())
                with set_current_device(device):
                    first = Applied.of(into, profile, device).recording.steps[0].op
                    cores = design_cores(first.resolved(device))
                switch_us += rate * (fixed_us + per_core_us * cores)
        with set_current_device(device):
            pairs = [
                (
                    part,
                    (Applied.of(part, base, device), Applied.of(part, profile, device)),
                )
                for part in parts
            ]
            prints = [
                (a.fingerprint(device), b.fingerprint(device)) for _, (a, b) in pairs
            ]
        if not switch_us and all(a == b for a, b in prints):
            # It builds this call as the base does: no change to time.
            timed.append(CallTime(call.recording.version, 0.0, 0.0, 0.0))
            continue
        if (
            curtail
            and len(pairs) == 1
            and not switch_us
            and fixed_cost(call, *pairs[0][1], device)
        ):
            call = call.shortest()
            pairs = [(call, pairs[0][1])]
        for part, applied in pairs:
            if any(a.recording.calls > 1 or a.commands_in_flight > 1 for a in applied):
                _time_batched(
                    part,
                    applied,
                    device,
                    timing,
                    known,
                    refinement is Refinement.EXACT,
                    lock,
                )
            else:
                with set_current_device(device):
                    compare_graphs(
                        part,
                        applied[0].built(device),
                        applied[1].built(device),
                        timing=timing,
                        known=known,
                        log=logger.info,
                        lock=lock,
                        exact=refinement is Refinement.EXACT,
                        curtail=curtail,
                    )
        base_us = 0.0
        for weight, values in call.timed_points():
            point = tuple(sorted(values.items()))
            was, now = known.medians[point]
            base_us += weight * was
            base_seconds += weight * was / 1e6
            seconds += weight * now / 1e6
            weighted += weight * was * known.ratios[point] / 1e6
        seconds += switch_us / 1e6
        weighted += switch_us / 1e6
        found = known.weighted(call)
        assert found is not None, "every point of the call is timed above"
        delta_us, noise_us = found
        timed.append(
            CallTime(call.recording.version, base_us, delta_us + switch_us, noise_us)
        )
        # A change its noise hides is no sample.
        if (
            model is not None
            and len(pairs) == 1
            and noise_us is not None
            and noise_us <= abs(delta_us)
        ):
            was, now = (switch_features(a, device) for a in pairs[0][1])
            change = {f: now[f] - was[f] for f in was}
            if any(change.values()):
                try:
                    with set_current_device(device):
                        alone = [
                            sum(
                                step_times(
                                    call,
                                    held,
                                    device,
                                    full_elf=device.can_dispatch_full_elf,
                                    timing=Timing(),
                                    repeats=9,
                                    cache=Cache.here(),
                                    log=logger.info,
                                    lock=lock,
                                ).values()
                            )
                            for held in (base, profile)
                        ]
                except (CpuWaitRefused, CheckTooLong) as e:
                    logger.warning(
                        "search: no cost-model sample, its timing refused: %s", e
                    )
                else:
                    model.add(change, delta_us - (alone[1] - alone[0]))
    return Measured(
        weighted / base_seconds if base_seconds else 1.0,
        seconds,
        base_seconds,
        tuple(timed),
    )


def _per_call(measured: Measured) -> str:
    """Return each call's change in ``measured``, its version's inputs, delta and noise, for a log line."""
    return "; ".join(
        f"{', '.join(f'{n}{list(shape)}' for n, shape, _ in c.version) or 'no inputs'}: "
        f"{c.delta_us:+.1f} ± "
        f"{'?' if c.noise_us is None else f'{c.noise_us:.1f}'} us of {c.base_us:.1f}"
        for c in measured.calls
    )


def _by_design(call: Timed, profiles: Sequence[Profile]) -> list[Timed]:
    """Return ``call`` as one call per design its timed points select under ``profiles`` together, or ``call`` where they select one.

    A design is what ``Recording.ranges_at`` selects under each profile.

    Each at its own points, its values its first's, so ``Applied.of`` builds
    each as one design.
    """
    designs: dict[tuple, list[tuple[float, dict[str, int]]]] = {}
    for weight, values in call.timed_points():
        key = tuple(
            tuple(box for box, _ in call.recording.ranges_at(profile, values))
            for profile in profiles
        )
        designs.setdefault(key, []).append((weight, values))
    if len(designs) == 1:
        return [call]
    return [
        dataclasses.replace(
            call,
            values=points[0][1],
            points=tuple(Point(w, v) for w, v in points),
        )
        for points in designs.values()
    ]


def _time_batched(
    call: Timed,
    applied: tuple[Applied, Applied],
    device: Device,
    timing: Timing,
    known: Compared,
    exact: bool,
    lock: NpuLock | None = None,
) -> None:
    """Time ``call`` as each of ``applied`` (before, after) dispatches it, a call's time its batch's over its calls, into ``known``.

    At each of the call's points (``Timed.timed_points``), one batch of at
    least ``timing.calls`` calls, whole commands of both
    (``Recording.repeated``), each on its own seeded draw, runs through
    ``CarriedLoop.calls`` with each one's commands in flight, ``timing.rounds``
    rounds interleaved, half each way round, each from the same seeded states.
    A round before them is not timed: it makes each loop's runs, and where
    ``exact`` every call's returned outputs, within their bounds, must be
    bit-identical between the two. ``known`` takes each point's two medians,
    their difference and the median of the paired ratios.

    Raises:
        NotBitIdentical: ``exact``, and a call's returned output differs.
        NotImplementedError: One carries values, so its later calls take the
            Emit's values rather than the batch's.
    """
    recording = call.recording
    with set_current_device(device):
        graphs = [a.built(device) for a in applied]
    with lock or contextlib.nullcontext():
        try:
            if any(g.emit is not None for g in graphs):
                raise NotImplementedError(
                    f"{recording.name}: pricing batched calls of a version that carries "
                    f"values is not built yet"
                )
            per = math.lcm(*(g.recording.calls for g in graphs))
            count = per * max(1, math.ceil(timing.calls / per))
            draws = [drawn_inputs(recording, seed) for seed in range(count)]
            rng = np.random.default_rng(count)
            states = {
                h.name: _random_tensor(h, rng) for _, h in recording.states.values()
            }
            owns = [{h.name: s for s, h in g.recording.states.values()} for g in graphs]
            with set_current_device(device):
                loops = [
                    CarriedLoop(g, g, a.commands_in_flight)
                    for g, a in zip(graphs, applied, strict=True)
                ]
                for _, values in call.timed_points():
                    batch = [(tensors, values) for tensors in draws]
                    seconds: tuple[list[float], list[float]] = ([], [])
                    for r in range(timing.rounds + 1):
                        got = {}
                        for side in (1, 0) if r % 2 else (0, 1):
                            for name, content in states.items():
                                graphs[side].write(owns[side][name], content)
                            begun = time.perf_counter()
                            got[side] = loops[side].calls(batch)
                            seconds[side].append((time.perf_counter() - begun) / count)
                        if r or not exact:
                            continue
                        for k, (want, have) in enumerate(
                            zip(got[0], got[1], strict=True)
                        ):
                            differ = [
                                h.name
                                for h in recording.returned
                                if not np.array_equal(
                                    want[h.name][h.valid_index(values)],
                                    have[h.name][h.valid_index(values)],
                                )
                            ]
                            if differ:
                                raise NotBitIdentical(
                                    f"{recording.name}: call {k} of {count} batched at "
                                    f"{values}: {', '.join(differ)} not bit-identical"
                                )
                    was, now = (np.array(s[1:]) * 1e6 for s in seconds)
                    point = tuple(sorted(values.items()))
                    known.medians[point] = (
                        float(np.median(was)),
                        float(np.median(now)),
                    )
                    known.ratios[point] = float(np.median(now / was))
                    paired = list(now - was)
                    known.points[point] = (
                        float(np.median(paired)),
                        standard_error(paired),
                    )
                    logger.info(
                        "measure: %s batched at %s: %.1f us a call before, %.1f after "
                        "(%d calls a command and %d in flight against %d and %d)",
                        recording.name,
                        values,
                        *known.medians[point],
                        graphs[1].recording.calls,
                        applied[1].commands_in_flight,
                        graphs[0].recording.calls,
                        applied[0].commands_in_flight,
                    )
        finally:
            for graph in graphs:
                graph.release()


@dataclass
class _Held:
    """The held forms of a region edit ``fit`` refused or waited on, each one move of holds (``Region.held_forms``) its steps' cores may fit.

    Attributes:
        calls: The graph's calls, every version.
        device: The device.
        placed: The cores each step's array places built alone, by call,
            step and tunables; None where those do not resolve.
    """

    calls: Sequence[Timed]
    device: Device
    placed: dict[tuple[int, int, str], int | None] = field(default_factory=dict)

    def forms(
        self, edit: Edit, profile: Profile, role: tuple[type, str] | None = None
    ) -> list[AddEntry]:
        """Return ``edit``'s held forms, each an edit of its own, at the first call running its region, past none whose cores the array cannot hold.

        A form is passed over where its steps take more cores than the array
        has however its analysis turns out (``least``), or where one of its
        steps does not resolve there: ``fit`` would refuse either at its
        counts. ``profile`` is the one ``edit`` is made to; its shape entries
        tune the steps first (``Profile.as_built``). Given a ``role`` (a wait's
        edge's, ``EdgeWaits``), only forms holding that role's edges. A form
        ``candidates`` yields later with the same ``repr`` is not fitted
        again (``search``'s ``tried``).
        """
        if not isinstance(edit, AddEntry) or not isinstance(edit.entry.root, Region):
            return []
        for call, timed in enumerate(self.calls):
            found = timed.recording.occurrences(edit.entry)
            if found:
                break
        else:
            return []
        cores = self.device.cols * len(self.device.core_rows)
        forms = edit.entry.root.held_forms(role)
        held = []
        for form in forms:
            least = self.least(call, form, found[0], profile)
            if least is not None and least <= cores:
                held.append(
                    dataclasses.replace(
                        edit, entry=dataclasses.replace(edit.entry, root=form)
                    )
                )
        logger.info(
            "search: %s: %d held forms, %d past the array's cores or unresolved",
            edit,
            len(forms),
            len(forms) - len(held),
        )
        return held

    def fitting_first(self, edits: Sequence[Edit], profile: Profile) -> list[Edit]:
        """Return ``edits`` with each region whose steps take more cores than the array has however its analysis turns out (``least``) after all the others, each part in its order.

        ``fit`` refuses such a region at its counts whatever else the round
        prices, so the edits that can fit are fitted first.

        Args:
            edits: A round's edits, in the order they are to be fitted.
            profile: The profile they are edits of.
        """
        cores = self.device.cols * len(self.device.core_rows)
        past = []
        for edit in edits:
            # A balanced window's widths are found later, narrow ones too.
            if (
                not isinstance(edit, AddEntry)
                or not isinstance(edit.entry.root, Region)
                or isinstance(edit, Balance)
            ):
                continue
            for call, timed in enumerate(self.calls):
                found = timed.recording.occurrences(edit.entry)
                if found:
                    least = self.least(call, edit.entry.root, found[0], profile)
                    if least is not None and least > cores:
                        past.append(edit)
                    break
        out = {id(e) for e in past}
        return [e for e in edits if id(e) not in out] + past

    def least(
        self, call: int, region: Region, at: Sequence[int], profile: Profile
    ) -> int | None:
        """Return the fewest cores ``fit`` can count ``region``'s steps taking in call ``call``; None where ``fit`` refuses it before.

        That is where a step does not resolve at its tunables there, or the
        region's nested regions choose different runtime plans. Each step takes its array's built alone, as ``profile`` and the region
        tune it (``Profile.as_built``), and the steps sharing a worker the
        first one's: the producer the others are spliced into or restaged
        on, never fewer (``Derivation``). A step whose build waits takes none.

        Args:
            call: The call, by index in ``calls``.
            region: The region.
            at: The recorded step each of its steps is, depth-first.
            profile: The profile the region is added to.
        """
        try:
            flat = region.flattened()
        except ValueError:  # its regions choose different runtime plans
            return None
        alone = []
        recording = self.calls[call].recording
        for s, given in zip(at, flat.step_tunables(), strict=True):
            op = recording.steps[s].op
            built = profile.as_built(op, given, recording.version)
            key = (call, s, repr(sorted(built.items())))
            if key not in self.placed:
                with set_current_device(self.device):
                    try:
                        tuned = op._with_tunables(**built).resolved(self.device)
                    except ValueError:  # unresolvable or incompatible here
                        self.placed[key] = None
                    else:
                        try:
                            self.placed[key] = len(
                                BuiltArray(OperatorDesign(tuned)).workers
                            )
                        except NotImplementedError:  # its build waits
                            self.placed[key] = 0
            count = self.placed[key]
            if count is None:
                return None
            alone.append(count)
        first = {s: min(worker) for worker in flat.workers for s in worker}
        return flat.cores([alone[first.get(s, s)] for s in range(len(alone))])


def partition(
    profile: Profile, calls: Sequence[Timed], device: Device
) -> tuple[Profile, Profile]:
    """Return ``profile`` as what ``calls`` may run and the rest, two profiles.

    The rest is what no call runs: another graph's in a profile several
    share, or another version's. A composition entry is the rest where its
    scope names none of the calls' versions, or one of its steps names a
    shape no call records, as recorded or as the profile's substitutions
    record it (``Recording.substituted``); a substitution where no call
    records its shape; a schedule where it schedules none of their versions;
    a set of variants or a binding where it names a value no call takes; a
    state layout where no call holds its buffer as state; a substitution,
    set of variants, binding or state layout scoped to none of the calls'
    versions too; a shape entry
    (``Profile.add``) where it matches no step as a call of a version it
    applies in constructs it (``Profile.tunables_for``). Fusion and packing
    entries stay with what the calls run: one no step matches gives nothing.

    Args:
        profile: The profile split.
        calls: The graph's calls.
        device: The device the substitutions record on.
    """
    versions = {timed.recording.version for timed in calls}
    given = {v.name for timed in calls for v in timed.recording.values}
    states = {h.name for timed in calls for _, h in timed.recording.states.values()}
    recorded: list[tuple[type, dict[str, Any]]] = []
    every: list[tuple[type, dict[str, Any]]] = []
    constructed: list[tuple[Version, type, dict[str, Any]]] = []
    for timed in calls:
        steps = list(timed.recording.steps)
        recorded += [(type(s.op), Profile.dims(type(s.op), vars(s.op))) for s in steps]
        try:
            with set_current_device(device):
                steps += timed.recording.substituted(profile).steps
        except (NotImplementedError, ValueError):
            pass  # fit refuses its substitutions or waits on them
        ops = [s.op if s.whole is None else s.whole for s in steps]
        every += [(type(op), Profile.dims(type(op), vars(op))) for op in ops]
        constructed += [
            (
                timed.recording.version,
                type(op),
                Profile.dims(type(op), {n: vars(op)[n] for n in op.given}),
            )
            for op in ops
        ]
    running, rest = profile.copy(), Profile()
    for cls, dims, tunables, scope in profile:
        if not any(
            scope.applies(v) and issubclass(c, cls) and Profile.matches(dims, d)
            for v, c, d in constructed
        ):
            running.remove(cls, dims, scope)
            rest.add(cls, scope, **dims, **tunables)
    for entry in profile.entries():
        if any(entry.scope.applies(v) for v in versions) and all(
            any(issubclass(c, m.cls) and Profile.matches(m.dims, d) for c, d in every)
            for m in entry.root.steps()
        ):
            continue
        running.remove_entry(entry)
        rest.add_entry(entry)
    for substitution in profile.substitutions():
        m = substitution.member
        if (
            substitution.versions is not None and not substitution.versions & versions
        ) or not any(
            issubclass(c, m.cls) and Profile.matches(m.dims, d) for c, d in recorded
        ):
            running.remove_substitution(substitution)
            rest.add_substitution(substitution)
    for schedule in profile.schedules():
        if schedule.version not in versions:
            running.remove_schedule(schedule)
            rest.add_schedule(schedule)
    for variants in profile.variants():
        if (
            variants.versions is not None and not variants.versions & versions
        ) or not set(variants.values) <= given:
            running.remove_variants(variants)
            rest.add_variants(variants)
    for binding in profile.bindings():
        if (
            binding.versions is not None and not binding.versions & versions
        ) or binding.value not in given:
            running.remove_binding(binding)
            rest.add_binding(binding)
    for layout in profile.state_layouts():
        if (
            layout.versions is not None and not layout.versions & versions
        ) or layout.buffer not in states:
            running.remove_state_layout(layout)
            rest.add_state_layout(layout)
    return running, rest


def search(
    calls: Sequence[Timed],
    start: Profile,
    device: Device,
    budget_s: float | None = None,
    max_images: int | None = None,
    timing: Timing = PRICING,
    hold: frozenset[type] = frozenset(),
    lock: NpuLock | None = None,
    ledger: Ledger | None = None,
    progress: Path | None = None,
    by_share: bool = False,
    hung: Path | None = None,
    settings_a_round: int | None = SETTINGS_A_ROUND,
    screen_share: float | None = SCREEN_SHARE,
    pace: Pace | None = None,
    stall_after: int | None = STALL_AFTER,
    tally: Tally | None = None,
) -> Profile:
    """Return the fastest profile found from ``start`` that passes every check.

    In rounds, each from the profile the last one kept (``start`` first):
    each edit ``candidates`` yields from it is applied to it, fitted
    (``fit``; one that waits or is refused is passed over, as is one that
    builds what the profile builds; a region one is a stepping stone, each of
    its held forms, one move of holds whose steps' cores the array may hold,
    an edit fitted and priced next, as one, where a hold may change the
    refusal (``Fit.held``) and, a wait naming its edge (``EdgeWaits``), only
    at that edge's role) and measured in place against it
    (``measure``, cheaply: a fixed cost at each call's shortest point, a
    clearly slower edit after one round). One gains where some call runs faster beyond the paired
    timing's noise and none slower (``Measured.gains``), however the calls'
    times weigh; an added entry faster in some versions and slower in others
    is priced again, next, scoped to the versions it gains in, and a shape's
    setting so as a shape entry scoped to them; a fold that does not gain
    alone is priced again, next, with each of the first configurations
    loading what it folds into (``joined``), as one edit. One
    that does not build, or builds wrong, is refused and logged. The gainers are
    then taken best first (``Measured.change``), but a configuration over
    steps a gaining region or fold names after it (``taken_in_order``), each
    applied to the profile so far (a region and
    a shape's tunables, a shape entry, compose whichever is taken first; a
    region over steps an earlier one holds gives way to it): one
    the profile so far does not fit with (``fit``), or that builds what it
    builds, is passed over; a take is
    checked by its refinement (``check``), one held ``NO_WORSE`` against
    ``start`` and one held ``EXACT`` against the latest ``NO_WORSE`` take
    (``start`` before one), and measured against the profile so far, and
    kept where it still gains, without each entry it leaves composing
    nowhere (``pruned``: a region whose steps it splits, folds or runs
    again); one whose check is not built yet is passed over, and one that
    does not build on what it joins, or builds wrong, is refused and logged. The next
    round's ``candidates`` reach what composes on a take (a hold of an edge
    of a region it adds); an edit an earlier round priced is not priced
    again. The search ends at a round that keeps nothing, or at
    ``budget_s``. What of ``start`` no call runs (``partition``: another
    graph's entries, or another version's) is searched over by none and
    returned as it is, before what the search keeps, so the first entry
    naming a step of another graph is still its own; ``start`` itself where
    it keeps nothing.

    Args:
        calls: The graph's calls, every version.
        start: The profile searched from.
        device: The device.
        budget_s: The most the pricing takes, in seconds; None for no limit.
        max_images: The images the host may hold loaded at once; None for no limit.
        timing: How each edit is timed against what it joins (``measure``).
        hold: The operator classes whose shapes' tunables the search leaves
            as ``start`` gives them (``candidates``).
        lock: Held around each check's and pricing's runs on the NPU, from
            the first until its builds are released, so another process
            taking it never dispatches meanwhile; none taken where None.
        ledger: Where each edit that does not build, hangs the device, or
            builds wrong (priced, or at its check) is recorded with its
            profile (``Ledger.refused``); none kept where None.
        by_share: Survey each round's profile first (a round whose survey
            timing the host refuses is not surveyed): each shape's share of
            the calls' standalone step time (``survey.step_times``) puts its
            settings before the compositions, the costliest shape's first
            (``candidates``' ``shares``); the round's edits are then ordered
            by the most each can save (``Headroom.order``), and one that can
            save less in every call than any pricing so far has told from
            its noise is passed over (``Headroom.out_of_reach``); a setting
            no faster than the
            profile's own standalone (``autotune.time_shape``, cached; for
            ``screen_share`` of the budget left a round, its first shape
            timed whatever, a shape it has not reached or finished screened
            next round) is passed over before it is built
            in place; a
            member a kept configuration narrows, retiled, is ordered by its
            share and passed over so at its width (``_retile_alone``); of
            what one shape's screen passes, ``settings_a_round`` are priced
            a round, the fastest alone first, and the rest next round, so
            the compositions after its settings are priced the same round
            (a round that keeps nothing but leaves settings to come is not
            the last); one line a round logs each shape's share and what it
            left to come; and each priced change of
            configurations refits the device's cost model
            (``measure``'s ``model``), saved for the next round's
            candidates, as its packer refitted it; none of it where False.
        progress: Where the profile kept so far is written after each take,
            what the search returns were it to stop there, so a run that dies
            leaves what it found; none written where None.
        hung: Where each edit that timed the device out is kept, by its
            repr, a JSON string a line: one it holds is never priced, and
            one that times out is added before the search stops on it (a
            hung run leaves the device hung until its process ends), so a
            run resumed from ``progress`` passes it over; a shape whose
            settings timed alone (``by_share``) hung it so, its later
            settings priced in place rather than timed alone; none kept
            where None.
        settings_a_round: Of one shape's settings the screen passes, how
            many are priced a round (``by_share``); None prices all of
            them in the round.
        screen_share: Of the budget left at a round's start, the share it
            times shapes' settings alone (``by_share``); None, or no
            ``budget_s``, times each shape's at once.
        stall_after: A round stops pricing one kind of edit once this
            many of its edits in a row were priced and none gained
            (``Stalls``), its time going to the other kinds, but for a
            stone; the next round, on what this one kept, prices them
            afresh, so a round that stalled one is not the last. None
            stalls none.
        pace: Where each edit handled is recorded, with its kind, its
            graph (the calls' recordings' names) and its seconds, of them
            those the tune counts on builds and timing (``measure.SPENT``),
            a take as ``take <kind>``; none kept where None.
        tally: Where each edit is counted by kind at each stage it reaches
            (``Tally``): proposed, tried, fit, priced, gained and kept; none
            counted where None.

    Raises:
        NotImplementedError: ``max_images`` is given (counting the images a
            profile loads is not built yet).
    """
    if max_images is not None:
        raise NotImplementedError(
            "counting the images a profile loads is not built yet"
        )
    begun = time.perf_counter()
    # What no call runs is kept as it is: fit holds every entry to a call.
    running, rest = partition(start, calls, device)
    incumbent = running
    # Every round's analyses build each member design alone once.
    designed = Designs()
    # What exact takes match bit for bit: start, until a NO_WORSE take moves
    # the outputs off it.
    moved = running
    tried = Tried()
    if hung is not None and hung.exists():
        tried.edits.update(json.loads(line) for line in hung.read_text().splitlines())
    held = _Held(calls, device)
    # What the tune spends on builds and timing, where it counts them; the
    # edit being handled, from when it was taken up.
    spent = SPENT.get() or Spent()
    handling: _Handling | None = None
    graph = "/".join(sorted({c.recording.name for c in calls}))
    # Each shape's settings timed alone, where by_share.
    screens = Screens()
    with set_current_device(device):
        surveyed = shapes(calls, device) if by_share else []
    # Refitted by each priced change of configurations and saved, which the
    # next round's candidates order their configurations by, where by_share.
    model = (CostModel.load(device.name) or CostModel()) if by_share else None
    # The device's DDR rates a balanced window is resolved at, read once.
    rates: Ceiling | None = None
    balancing = False
    rounds = 0
    while budget_s is None or time.perf_counter() - begun < budget_s:
        base = incumbent
        rounds += 1
        priced: list[tuple[float, Edit]] = []
        now = time.perf_counter()
        screens.round(
            None
            if budget_s is None or screen_share is None
            else now + screen_share * (budget_s - (now - begun))
        )
        # One shape's settings the screen passed this round (what it gains
        # alone, unjudged last, in candidates' order, and the edit), priced
        # the fastest alone first once the shape's are all screened.
        surviving: list[tuple[float, int, Edit]] = []
        survived: str | None = None
        released: list[Edit] = []
        waiting: Edit | None = None
        later: Counter[str] = Counter()
        # A round's edits share their call-a-command profiles (``fit``).
        unbatched: dict[str, Fit] = {}
        headroom = None
        if by_share:
            try:
                headroom = Headroom.surveyed(calls, base, device, lock)
            except (CpuWaitRefused, CheckTooLong) as e:
                logger.warning(
                    "search: this round not surveyed, its timing refused: %s", e
                )
        shares = None if headroom is None else headroom.shares
        edits: Iterator[Edit] = candidates(
            calls,
            base,
            device,
            designed=designed,
            hold=hold,
            shares=shares,
        )
        out_of_reach = 0
        stalls = Stalls(stall_after)
        if headroom is not None:
            found: list[Edit] = []
            try:
                for proposed in edits:
                    found.append(proposed)
                    if tally is not None:
                        tally.add("proposed", proposed)
            except NotImplementedError as e:
                logger.info("search: %s", e)
            ordered = held.fitting_first(headroom.order(found), base)
            logger.info(
                "search: ordered round %d's %d edits by the most each can save",
                rounds,
                len(ordered),
            )
            edits = iter(ordered)
        # A region refused or waited on is a stepping stone: its held forms
        # are fitted in the same round, before the next edit.
        stones: list[Edit] = []
        while budget_s is None or time.perf_counter() - begun < budget_s:
            if handling is not None and pace is not None:
                pace.add(handling.done(spent))
            handling = None
            stone = bool(stones)
            screened = False
            edit: Edit | None
            if stone:
                edit = stones.pop(0)
                if tally is not None:
                    tally.add("proposed", edit)
            elif released:
                edit, screened = released.pop(0), True
            elif waiting is not None:
                edit, waiting = waiting, None
            else:
                try:
                    edit = next(edits)
                    if tally is not None and headroom is None:
                        tally.add("proposed", edit)
                except StopIteration:
                    edit = None
                except NotImplementedError as e:
                    logger.info("search: %s", e)
                    edit = None
            # A shape whose settings hung the device timed alone is priced in
            # place, a setting at a time, from then on.
            alone = None
            if isinstance(edit, SetTunables):
                alone = repr(("timed alone", edit.cls.__name__, edit.member.dims))
            elif isinstance(edit, Retile):
                m = edit.entry.root.steps()[edit.member]
                alone = repr(("timed alone", m.cls.__name__, m.dims, m.tunables))
            if surviving and (edit is None or alone != survived):
                # Past the shape's settings: its fastest alone first.
                surviving.sort(key=lambda s: (-s[0], s[1]))
                released = [e for _, _, e in surviving[:settings_a_round]]
                for _, _, e in surviving[settings_a_round:]:
                    tried.edits.discard(repr(e))
                    later[str(survived)] += 1
                surviving = []
                waiting = edit
                continue
            if edit is None:
                break
            passed = tried.passes(edit, headroom, stalls, screened, stone)
            if passed is Passed.OUT_OF_REACH:
                out_of_reach += 1
            if passed is not None:
                continue
            # A setting the screen passed comes back released: tried once.
            if tally is not None and not screened:
                tally.add("tried", edit)
            handling = _Handling.of(kind_of(edit), len(edit.touches), graph, spent)
            judged = Alone(None)
            if (
                by_share
                and alone is not None
                and alone not in tried.edits
                and not screened
            ):
                try:
                    judged = (
                        _alone(
                            edit,
                            base,
                            calls,
                            surveyed,
                            device,
                            screens,
                            lock,
                            ledger,
                        )
                        if isinstance(edit, SetTunables)
                        else _retile_alone(edit, calls, device, screens, lock, ledger)
                    )
                except (CpuWaitRefused, CheckTooLong) as e:
                    logger.warning(
                        "search: %s not timed alone, priced in place: %s", edit, e
                    )
                except RuntimeError as e:
                    if device_timeout(e):
                        _hung(hung, alone)
                    raise
            if judged.slower:
                logger.info("search: %s is no faster alone: passed over", edit)
                continue
            if judged.later:
                tried.edits.discard(repr(edit))
                later[alone] += 1
                continue
            if (
                by_share
                and settings_a_round is not None
                and alone is not None
                and not stone
                and not screened
            ):
                rank = -math.inf if judged.gain_us is None else judged.gain_us
                surviving.append((rank, len(surviving), edit))
                survived = alone
                continue
            if isinstance(edit, Balance) and not edit.resolved:
                if not balancing:
                    rates, balancing = Ceiling.stored(device.name), True
                planning = time.perf_counter()
                try:
                    found_shape = edit.resolve(
                        device, designed, None if rates is None else rates.mixed
                    )
                finally:
                    spent.plan_s += time.perf_counter() - planning
                if found_shape is None:
                    logger.info("search: %s balances no faster: passed over", edit)
                    continue
                edit = found_shape
            edited = edit.apply(base)
            planning = time.perf_counter()
            try:
                fitted = fit(
                    edited, calls, device, unbatched=unbatched, designed=designed
                )
            except NotImplementedError as e:
                logger.info("search: %s waits: %s", edit, e)
                # A wait naming its edge is held only at that edge's role.
                if not stone:
                    stones += held.forms(
                        edit, base, e.role if isinstance(e, EdgeWaits) else None
                    )
                continue
            finally:
                spent.plan_s += time.perf_counter() - planning
            if not fitted.ok:
                logger.info(
                    "search: %s refused at %s: %s", edit, fitted.stage, fitted.why
                )
                if not stone and fitted.held:
                    stones += held.forms(edit, base)
                continue
            if tally is not None:
                tally.add("fit", edit)
            try:
                planning = time.perf_counter()
                alike = built_alike(edited, base, calls, device)
                spent.plan_s += time.perf_counter() - planning
                if alike:
                    continue  # it builds what its base builds
                sampled = 0 if model is None else len(model.samples)
                measured = measure(
                    edited,
                    base,
                    calls,
                    device,
                    timing=timing,
                    refinement=edit.refinement,
                    lock=lock,
                    curtail=True,
                    model=model,
                )
                if model is not None and len(model.samples) > sampled:
                    model = CostModel.saved(device.name, model.samples[sampled:])
            except NotBitIdentical as e:
                logger.warning("search: refused, built wrong: %s: %s", edit, e)
                if ledger is not None:
                    ledger.refused(
                        Kind.MISMATCH, device.name, str(e), f"search: {edit}", edited
                    )
                continue
            except NotImplementedError as e:
                logger.info("search: %s waits: %s", edit, e)
                continue
            except (CpuWaitRefused, CheckTooLong) as e:
                # The host's state, not the edit's: no gain, as for any.
                logger.warning(
                    "search: not priced, its timing refused: %s: %s", edit, e
                )
                continue
            except (ValueError, RuntimeError, ir.MLIRError) as e:
                logger.warning("search: refused, does not build: %s: %s", edit, e)
                if ledger is not None:
                    ledger.refused(
                        Kind.HANG if device_timeout(e) else Kind.BUILD,
                        device.name,
                        str(e),
                        f"search: {edit}",
                        edited,
                    )
                if device_timeout(e):
                    _hung(hung, repr(edit))
                    raise
                continue
            logger.info(
                "search: %.3f for %s; %s",
                measured.ratio,
                edit,
                _per_call(measured),
            )
            tried.priced(measured)
            stalls.priced(edit, measured.gains)
            if tally is not None:
                tally.add("priced", edit)
                if measured.gains:
                    tally.add("gained", edit)
            if (
                not stone
                and not measured.gains
                and isinstance(edit, AddEntry)
                and isinstance(edit.entry.root, Region)
                and edit.entry.root.workers
            ):
                # A fold can pay only where what it folds into loads with its
                # neighbours, the configuration it saves a switch of.
                stones += joined(edit, base, calls, device, designed)
            if measured.gains:
                priced.append((measured.change, edit))
            elif not stone and measured.gaining and isinstance(edit, SetTunables):
                # Faster in some versions, slower in others: priced again
                # applying in those it gains in alone.
                versions = measured.gaining & (edit.scope.versions or measured.gaining)
                stones.append(dataclasses.replace(edit, scope=Scope(versions=versions)))
            elif not stone and measured.gaining and isinstance(edit, AddEntry):
                scope = edit.entry.scope
                versions = measured.gaining & (scope.versions or measured.gaining)
                stones.append(
                    dataclasses.replace(
                        edit,
                        entry=dataclasses.replace(
                            edit.entry,
                            scope=dataclasses.replace(scope, versions=versions),
                        ),
                    )
                )
            elif measured.gaining and isinstance(edit, AddEntries):
                stones.append(
                    dataclasses.replace(
                        edit,
                        entries=tuple(
                            dataclasses.replace(
                                e,
                                scope=dataclasses.replace(
                                    e.scope,
                                    versions=measured.gaining
                                    & (e.scope.versions or measured.gaining),
                                ),
                            )
                            for e in edit.entries
                        ),
                    )
                )
        if handling is not None and pace is not None:
            pace.add(handling.done(spent))
        handling = None
        for edit in taken_in_order(priced, [c.recording for c in calls]):
            if handling is not None and pace is not None:
                pace.add(handling.done(spent))
            handling = _Handling.of(
                f"take {kind_of(edit)}", len(edit.touches), graph, spent
            )
            try:
                edited = edit.apply(incumbent)
            except ValueError as e:
                # An earlier take replaced the entry it edits; the next round
                # proposes it again on what that take left.
                logger.info("search: %s gives way: %s", edit, e)
                # Priced again next round, against what the take left.
                tried.edits.discard(repr(edit))
                continue
            # Priced against the round's base, it joins what the takes before
            # it left, which may not fit with it.
            planning = time.perf_counter()
            try:
                fitted = fit(
                    edited, calls, device, unbatched=unbatched, designed=designed
                )
            except NotImplementedError as e:
                logger.info("search: %s waits on what it joins: %s", edit, e)
                tried.edits.discard(repr(edit))
                continue
            finally:
                spent.plan_s += time.perf_counter() - planning
            if not fitted.ok:
                logger.info(
                    "search: %s refused on what it joins at %s: %s",
                    edit,
                    fitted.stage,
                    fitted.why,
                )
                # A gainer an earlier take displaced is priced again next
                # round, against the base that take left.
                tried.edits.discard(repr(edit))
                continue
            planning = time.perf_counter()
            alike = built_alike(edited, incumbent, calls, device)
            spent.plan_s += time.perf_counter() - planning
            if alike:
                continue  # an earlier take decides what it names
            against = moved if edit.refinement is Refinement.EXACT else running
            try:
                checked = check(
                    edited, against, calls, device, edit.refinement, lock=lock
                )
            except NotImplementedError as e:
                logger.info("search: %s waits on its check: %s", edit, e)
                continue
            except (CpuWaitRefused, CheckTooLong) as e:
                logger.warning("search: %s not taken, its check refused: %s", edit, e)
                continue
            except (ValueError, RuntimeError, ir.MLIRError) as e:
                logger.warning(
                    "search: %s not taken, does not build on what it joins: %s",
                    edit,
                    e,
                )
                if ledger is not None:
                    ledger.refused(
                        Kind.HANG if device_timeout(e) else Kind.BUILD,
                        device.name,
                        str(e),
                        f"search, its check on what it joins: {edit}",
                        edited,
                    )
                if device_timeout(e):
                    _hung(hung, repr(edit))
                    raise
                continue
            if not checked.ok:
                logger.info("search: %s fails its check: %s", edit, checked.why)
                if ledger is not None:
                    ledger.refused(
                        Kind.MISMATCH,
                        device.name,
                        checked.why or "",
                        f"search, its check against {checked.refinement.value}: {edit}",
                        edited,
                    )
                continue
            try:
                measured = measure(
                    edited,
                    incumbent,
                    calls,
                    device,
                    timing=timing,
                    refinement=edit.refinement,
                    lock=lock,
                )
            except NotBitIdentical as e:
                logger.warning(
                    "search: %s not taken, built wrong on what it joins: %s", edit, e
                )
                if ledger is not None:
                    ledger.refused(
                        Kind.MISMATCH,
                        device.name,
                        str(e),
                        f"search, on what it joins: {edit}",
                        edited,
                    )
                continue
            except (CpuWaitRefused, CheckTooLong) as e:
                logger.warning("search: %s not taken, its timing refused: %s", edit, e)
                continue
            except (ValueError, RuntimeError, ir.MLIRError) as e:
                logger.warning(
                    "search: %s not taken, does not build on what it joins: %s",
                    edit,
                    e,
                )
                if ledger is not None:
                    ledger.refused(
                        Kind.HANG if device_timeout(e) else Kind.BUILD,
                        device.name,
                        str(e),
                        f"search, on what it joins: {edit}",
                        edited,
                    )
                if device_timeout(e):
                    _hung(hung, repr(edit))
                    raise
                continue
            logger.info(
                "search: %.3f on what it joins for %s; %s",
                measured.ratio,
                edit,
                _per_call(measured),
            )
            if not measured.gains:
                continue
            # What it displaces (a region whose steps it splits, folds or
            # runs again) composes nowhere now: the profile drops it.
            incumbent = pruned(edited, calls, device)
            if tally is not None:
                tally.add("kept", edit)
            if edit.refinement is not Refinement.EXACT:
                moved = incumbent
            if progress is not None:
                rest.join(incumbent).save(progress)
        if handling is not None and pace is not None:
            pace.add(handling.done(spent))
        handling = None
        logger.info(
            "search: round %d by share: %s; left to come: %s",
            rounds,
            ", ".join(
                f"{cls.__name__} "
                + " ".join(f"{n}={v}" for n, v in dims)
                + f" {share:.1%}"
                for (cls, dims), share in sorted(
                    (shares or {}).items(), key=lambda item: -item[1]
                )
            )
            or "not surveyed",
            ", ".join(f"{n} of {shape}" for shape, n in later.items()) or "none",
        )
        if stalls.stalled:
            logger.info(
                "search: kinds stalled in round %d: %s",
                rounds,
                ", ".join(
                    f"{n} of {key} after {stall_after} priced in a row gained nothing"
                    for key, n in stalls.stalled.items()
                ),
            )
        if out_of_reach:
            logger.info(
                "search: passed over round %d's %d edits that each save less "
                "than a pricing can tell from its noise",
                rounds,
                out_of_reach,
            )
        # Settings left to come are priced next round, even on this base.
        # Edits a stall passed over are priced next round, even on this base.
        if incumbent is base and not later and not stalls.stalled:
            break
    if incumbent is running:
        return start
    return rest.join(incumbent)


def kind_of(edit: Edit) -> str:
    """Return what ``edit`` edits, as a pace record names it: its class, and an added entry's root kind."""
    if isinstance(edit, AddEntry) and not isinstance(edit, Retile):
        return f"{type(edit).__name__}/{type(edit.entry.root).__name__}"
    return type(edit).__name__


@dataclass(frozen=True)
class _Handling:
    """An edit a search has taken up: its kind, steps and graph, when, and what the tune had spent fitting, on builds and timing by then."""

    kind: str
    steps: int
    graph: str
    began: float
    plan_s: float
    build_s: float
    timing_s: float

    @classmethod
    def of(cls, kind: str, steps: int, graph: str, spent: Spent) -> _Handling:
        """Return an edit of ``kind`` over ``steps`` steps of ``graph``'s calls taken up now, against ``spent`` so far."""
        return cls(
            kind,
            steps,
            graph,
            time.perf_counter(),
            spent.plan_s,
            spent.build_s,
            spent.timing_s,
        )

    def done(self, spent: Spent) -> Paced:
        """Return it handled now: its seconds since taken up, and what ``spent`` grew by."""
        return Paced(
            self.kind,
            self.steps,
            time.perf_counter() - self.began,
            spent.plan_s - self.plan_s,
            spent.build_s - self.build_s,
            spent.timing_s - self.timing_s,
            self.graph,
        )


def _hung(path: Path | None, known: str) -> None:
    """Add ``known``, what timed the device out (an edit's repr, or a shape timed alone), to what ``search`` never tries again (its ``hung``), where ``path`` is given."""
    if path is None:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a") as f:
        f.write(json.dumps(known) + "\n")


def taken_in_order(
    priced: Sequence[tuple[float, Edit]], recordings: Sequence[Recording]
) -> list[Edit]:
    """Return the gainers ``priced`` (each with its ``Measured.change``) in the order a round takes them: best first, but each configuration over steps a gaining region names, that region gaining at least as much, after every such region.

    A configuration taken first holds the region's steps' designs loaded
    beside its others, so the region no longer fits on what it joins; a
    region taken first is a part the next round's configurations load
    (``candidates``), so the packing's gain comes back on top of it. A
    configuration gaining more than every region over its steps is taken
    first, as measured: a region it displaces is priced again next round on
    what it left (``search``).

    Args:
        priced: The round's gainers, each with its change.
        recordings: Each call's recording, which the edits' steps are named in.
    """
    ranked = sorted(priced, key=lambda pair: pair[0])
    regions = [
        (change, edit)
        for change, edit in ranked
        if isinstance(edit, AddEntry) and isinstance(edit.entry.root, Region)
    ]
    deferred = [
        edit
        for change, edit in ranked
        if isinstance(edit, AddEntry)
        and isinstance(edit.entry.root, Configuration)
        and any(
            gained <= change
            and (edit.within(recording) or frozenset())
            & (region.within(recording) or frozenset())
            for gained, region in regions
            for recording in recordings
        )
    ]
    out = {id(edit) for edit in deferred}
    return [edit for _, edit in ranked if id(edit) not in out] + deferred


def joined(
    fold: AddEntry,
    profile: Profile,
    calls: Sequence[Timed],
    device: Device,
    designed: Designs | None = None,
) -> list[AddEntries]:
    """Return ``fold`` added with each configuration that loads what it folds into, one edit each.

    The first ``JOINED_CONFIGURATIONS`` configurations ``candidates`` offers
    over ``profile`` with ``fold`` kept whose steps take all of the fold's,
    held no worse where either is (``Refinement.NO_WORSE``), else exact:
    each names the operator the fold makes (configurations are matched on
    the folded recording). A fold saves a switch only where that operator
    loads with its neighbours, so priced alone it can lose what their
    configuration saves.
    """
    out = []
    edits = candidates(
        calls, fold.apply(profile), device, substitutes=False, designed=designed
    )
    for edit in edits:
        if (
            isinstance(edit, AddEntry)
            and isinstance(edit.entry.root, Configuration)
            and fold.touches <= edit.touches
        ):
            out.append(
                AddEntries(
                    (fold.entry, edit.entry),
                    fold.touches | edit.touches,
                    # A part that moves outputs can pass no worse alone.
                    (
                        Refinement.NO_WORSE
                        if Refinement.NO_WORSE in (fold.refinement, edit.refinement)
                        else Refinement.EXACT
                    ),
                )
            )
            if len(out) == JOINED_CONFIGURATIONS:
                break
    edits.close()
    return out


@dataclass(frozen=True)
class Headroom:
    """The most an edit can save in each call, under a round's base.

    An edit saves at most the standalone time of each step of a call it can
    change (``Edit.within``; ``survey.step_times``) and a configuration
    switch into each (``measure.switch_cost``, at the step's cores): it
    runs a step in no less than no time, and moves no other step's run or
    the switch into it.

    Attributes:
        recordings: Each call's recording as the base builds it.
        runs_us: Each step's standalone microseconds a call, by call.
        switches_us: Each step's switch into its configuration at most, by call.
        shares: Each shape's largest share of a call's standalone step
            time, by ``autotune.Shape.key``.
    """

    recordings: tuple[Recording, ...]
    runs_us: tuple[tuple[float, ...], ...]
    switches_us: tuple[tuple[float, ...], ...]
    shares: Mapping[Hashable, float]

    @classmethod
    def surveyed(
        cls,
        calls: Sequence[Timed],
        profile: Profile,
        device: Device,
        lock: NpuLock | None,
    ) -> Headroom:
        """Return ``calls``' headroom under ``profile``, each design timed alone (``survey.step_times``, cached) and the switch timed once (cached)."""
        recordings, runs_us, switches_us = [], [], []
        shares: dict[Hashable, float] = {}
        with set_current_device(device):
            fixed_us, per_core_us = switch_cost(
                device, cache=Cache.here(), log=logger.info, lock=lock
            )
        for call in calls:
            with set_current_device(device):
                times = step_times(
                    call,
                    profile,
                    device,
                    full_elf=device.can_dispatch_full_elf,
                    timing=Timing(),
                    repeats=9,
                    cache=Cache.here(),
                    log=logger.info,
                    lock=lock,
                )
                built, _, _ = call.under(profile, device)
                ops = [step.op.resolved(device) for step in built.recording.steps]
                names = [OperatorDesign(op).name for op in ops]
                cores = [design_cores(op) for op in ops]
            runs = Counter(names)
            recordings.append(built.recording)
            runs_us.append(tuple(times.get(n, 0.0) / runs[n] for n in names))
            switches_us.append(tuple(fixed_us + per_core_us * c for c in cores))
            total = sum(times.values())
            per: dict[Hashable, float] = {}
            for key, name in {
                (Shape(step.op).key, name)
                for step, name in zip(built.recording.steps, names)
            }:
                per[key] = per.get(key, 0.0) + times.get(name, 0.0)
            for key, us in per.items():
                shares[key] = max(shares.get(key, 0.0), us / total if total else 0.0)
        return cls(tuple(recordings), tuple(runs_us), tuple(switches_us), shares)

    @classmethod
    def cached(
        cls, calls: Sequence[Timed], profile: Profile, device: Device, cache: Cache
    ) -> Headroom:
        """Return ``calls``' headroom under ``profile`` from what ``cache`` holds alone, timing nothing.

        A step whose design ``cache`` holds at none of its points has no
        time (``nan``), so an edit changing it saves an unknown amount; the
        switch is ``cache``'s, else the device's cost model's terms
        (``CostModel.load``).
        """
        switch = cache.get_switch_cost(Cache.switch_cost_key(device, False))
        if switch is None:
            terms = (CostModel.load(device.name) or CostModel()).terms
            switch = (terms["switches"], terms["switch_cores"])
        fixed_us, per_core_us = switch
        recordings, runs_us, switches_us = [], [], []
        shares: dict[Hashable, float] = {}
        full_elf = device.can_dispatch_full_elf
        for call in calls:
            with set_current_device(device):
                built, _, _ = call.under(profile, device)
                runs: list[float] = []
                cores: list[int] = []
                for step in built.recording.steps:
                    op = step.op.resolved(device)
                    inputs = built.op_inputs(step.op)
                    got = [
                        (weight, cache.get(cache.key(op, values, inputs, full_elf)))
                        for weight, values in built.op_points(step.op)
                    ]
                    runs.append(
                        math.nan
                        if any(m is None for _, m in got)
                        else sum(weight * m.t_step_us for weight, m in got)
                    )
                    cores.append(design_cores(op))
            recordings.append(built.recording)
            runs_us.append(tuple(runs))
            switches_us.append(tuple(fixed_us + per_core_us * c for c in cores))
            total = sum(r for r in runs if not math.isnan(r))
            per: dict[Hashable, float] = {}
            for step, us in zip(built.recording.steps, runs):
                if not math.isnan(us):
                    key = Shape(step.op).key
                    per[key] = per.get(key, 0.0) + us
            for key, us in per.items():
                shares[key] = max(shares.get(key, 0.0), us / total if total else 0.0)
        return cls(tuple(recordings), tuple(runs_us), tuple(switches_us), shares)

    def saved_us(
        self,
        edit: Edit,
        called: Mapping[Version, float] | None = None,
        by_kind: bool = False,
    ) -> dict[Version, float] | None:
        """Return the most ``edit`` can save in each call, by version; None where it can change any step, or one of no known time.

        An edit saves at most its steps' runs and switches. That bound is
        what a pass over (``out_of_reach``) reads: it never stops an edit
        that could gain. Ranked (``by_kind``), it is less what the edit's
        kind usually leaves standing, a heuristic and no bound: a
        configuration loads designs together and changes no run, so it
        saves their switches alone; a region of two or more steps as
        recorded (no member's tunables given) runs each match about as long
        as its slowest step; and a fold (a region one worker runs) keeps
        its producer's run and switch, saving its consumers'. A fusion that
        keeps its slowest step's DDR traffic on chip runs faster than that
        step alone, so neither holds as a bound.

        Args:
            edit: The edit.
            called: Each version's call time as last measured. Given it, an
                edit over more than one step of a call saves at most the
                steps' runs it can remove and every microsecond of the call
                no step runs (the switches, the host's gaps between
                dispatches), which fusing the steps can remove: the call's
                time less every step's run; unbounded (``inf``) in a
                version with no time measured.
            by_kind: Less what the edit's kind usually leaves standing, to
                rank edits by (``order``).
        """
        root = (
            edit.entry.root
            if by_kind and isinstance(edit, AddEntry) and not isinstance(edit, Retile)
            else None
        )
        out: dict[Version, float] = {}
        for recording, runs, switches in zip(
            self.recordings, self.runs_us, self.switches_us
        ):
            steps = edit.within(recording)
            if steps is None:
                return None
            saved = sum(runs[s] + switches[s] for s in steps)
            if math.isnan(saved):
                return None
            # The runs and switches its kind leaves standing, each match's.
            standing_runs = standing_switches = 0.0
            if isinstance(root, Configuration) and root.concurrent is None:
                standing_runs = sum(runs[s] for s in steps)
            elif (
                isinstance(root, Region)
                and len(steps) > 1
                and all(m.tunables is None for m in root.steps())
            ):
                matches = recording.occurrences(edit.entry) or [sorted(steps)]
                folded = len(root.workers) == 1 and len(root.workers[0]) == len(
                    root.steps()
                )
                for match in matches:
                    if folded:
                        standing_runs += runs[min(match)]
                        standing_switches += switches[min(match)]
                    else:
                        standing_runs += max(runs[t] for t in match)
            saved -= standing_runs + standing_switches
            if called is not None and len(steps) > 1:
                saved = (
                    sum(runs[s] for s in steps)
                    - standing_runs
                    + max(
                        0.0,
                        called[recording.version]
                        - sum(r for r in runs if not math.isnan(r)),
                    )
                    if recording.version in called
                    else math.inf
                )
            out[recording.version] = saved
        return out

    def order(self, edits: Sequence[Edit]) -> list[Edit]:
        """Return ``edits`` by the share of the calls' time each can save at most, the most first; one that can change any step after them, as given.

        A share is each call's most saved over its steps' runs and switches,
        less what its kind usually leaves standing (``saved_us``'s
        ``by_kind``), summed over calls, as ``Measured.change`` counts every
        version alike. Equal shares keep their order, so one shape's
        settings stay together.
        """
        totals = [
            sum(r for r in runs if not math.isnan(r)) + sum(switches)
            for runs, switches in zip(self.runs_us, self.switches_us)
        ]
        ranked: list[tuple[float, int, Edit]] = []
        rest: list[Edit] = []
        for k, edit in enumerate(edits):
            saved = self.saved_us(edit, by_kind=True)
            if saved is None:
                rest.append(edit)
                continue
            share = sum(
                saved[r.version] / total
                for r, total in zip(self.recordings, totals)
                if total
            )
            ranked.append((-share, k, edit))
        ranked.sort(key=lambda item: (item[0], item[1]))
        return [edit for _, _, edit in ranked] + rest

    def out_of_reach(
        self,
        edit: Edit,
        floors: Mapping[Version, float],
        called: Mapping[Version, float],
    ) -> bool:
        """Return whether ``edit`` can save less than ``floors`` in every call it can change: no pricing can tell its gain from the noise (``CallTime.gains``).

        Args:
            edit: The edit.
            floors: Each version's least change a pricing has told from its
                noise so far (``CONFIDENCE`` standard errors); a version
                with none yet takes any edit.
            called: Each version's call time as last measured, whose time no
                step owns an edit over several steps can also save
                (``saved_us``).
        """
        saved = self.saved_us(edit, called)
        if saved is None:
            return False
        return all(
            us == 0.0 or (version in floors and us < floors[version])
            for version, us in saved.items()
        )


@dataclass
class Tally:
    """A search's edits by kind (``kind_of``), counted at each stage they reach (``TALLY_STAGES``).

    Proposed is every edit a round's ``candidates`` yields and every stone
    taken up; tried, one the search takes up rather than passes over; fit,
    one ``fit`` admits; priced, one measured; gained, one measured to gain;
    kept, one taken onto the profile.

    Attributes:
        counts: Each kind's count at each stage.
    """

    counts: dict[str, Counter[str]] = field(default_factory=dict)

    def add(self, stage: str, edit: Edit) -> None:
        """Count ``edit`` at ``stage``."""
        self.counts.setdefault(kind_of(edit), Counter())[stage] += 1

    def table(self) -> list[str]:
        """Return the counts as text lines, a kind a line, the most proposed first."""
        width = max([len("kind"), *map(len, self.counts)])
        lines = [f"{'kind':<{width}}  " + "  ".join(f"{s:>8}" for s in TALLY_STAGES)]
        for kind, counted in sorted(
            self.counts.items(), key=lambda item: (-item[1]["proposed"], item[0])
        ):
            lines.append(
                f"{kind:<{width}}  "
                + "  ".join(f"{counted[s]:>8}" for s in TALLY_STAGES)
            )
        return lines


@dataclass
class Stalls:
    """One round's priced edits that did not gain, in a row, by kind (``Stalls.key``).

    Attributes:
        after: How many in a row stall a kind; None stalls none.
        misses: Each kind's priced edits since its last gain that did not gain.
        stalled: The edits a stalled kind passed over, by kind.
    """

    after: int | None
    misses: Counter[Hashable] = field(default_factory=Counter)
    stalled: Counter[Hashable] = field(default_factory=Counter)

    @staticmethod
    def key(edit: Edit) -> Hashable:
        """Return ``edit``'s kind as a stall counts it: one shape's settings (a setting, or a retile of one member), else what it edits (``kind_of``)."""
        if isinstance(edit, SetTunables):
            return ("settings", edit.cls.__name__, repr(edit.dims))
        if isinstance(edit, Retile):
            m = edit.entry.root.steps()[edit.member]
            return ("retile", m.cls.__name__, repr(m.dims))
        return kind_of(edit)

    def priced(self, edit: Edit, gains: bool) -> None:
        """Count ``edit`` priced: a gain clears its kind's misses, else adds one."""
        key = self.key(edit)
        self.misses[key] = 0 if gains else self.misses[key] + 1

    def passes_over(self, edit: Edit, stone: bool = False) -> bool:
        """Return whether ``edit``'s kind is stalled, counting it passed over where so.

        A stone (a held form, a priced edit's version-scoped or joined
        re-pricing) never is: no later round proposes it again.
        """
        key = self.key(edit)
        if stone or self.after is None or self.misses[key] < self.after:
            return False
        self.stalled[key] += 1
        return True


class Passed(Enum):
    """Why a search takes up an edit and does not price it (``Tried.passes``)."""

    TRIED = "tried"
    OUT_OF_REACH = "out of reach"
    STALLED = "stalled"


@dataclass
class Tried:
    """What a search has taken up over its rounds, and what its pricings have told: which edits it prices.

    Attributes:
        edits: Each edit taken up, by its repr (an ``Entry`` is
            unhashable), and what hung the device (``search``'s ``hung``).
        floors: Each version's least change a pricing has told from its
            noise so far (``CONFIDENCE`` standard errors).
        called: Each version's call time as a pricing last measured its
            base.
    """

    edits: set[str] = field(default_factory=set)
    floors: dict[Version, float] = field(default_factory=dict)
    called: dict[Version, float] = field(default_factory=dict)

    def passes(
        self,
        edit: Edit,
        headroom: Headroom | None,
        stalls: Stalls,
        screened: bool = False,
        stone: bool = False,
    ) -> Passed | None:
        """Return why ``edit`` is not priced now, taking it up; None where it is priced.

        One taken up before is not priced again, but a setting its screen
        released (``screened``). One that saves less in every call than a
        pricing can tell from its noise (``Headroom.out_of_reach``, where
        the round is surveyed) or whose kind ``stalls`` has stalled
        (``Stalls.passes_over``) is passed over and not kept as taken up: a
        later round, its floors lower or its kind priced afresh, takes it up
        again.

        Args:
            edit: The edit.
            headroom: The round's headroom; None where it is not surveyed.
            stalls: The round's stalls.
            screened: Its screen released it, so it was taken up before.
            stone: A stepping stone, which never stalls.
        """
        known = repr(edit)
        if not screened:
            if known in self.edits:
                return Passed.TRIED
            self.edits.add(known)
        if headroom is not None and headroom.out_of_reach(
            edit, self.floors, self.called
        ):
            self.edits.discard(known)
            return Passed.OUT_OF_REACH
        if stalls.passes_over(edit, stone):
            self.edits.discard(known)
            return Passed.STALLED
        return None

    def priced(self, measured: Measured) -> None:
        """Take what a pricing told: each call's noise floor where it is the least yet, and its base's time."""
        for c in measured.calls:
            if c.noise_us is not None:
                self.floors[c.version] = min(
                    self.floors.get(c.version, math.inf), CONFIDENCE * c.noise_us
                )
            if c.base_us:
                self.called[c.version] = c.base_us


@dataclass
class Screens:
    """Each shape's settings timed alone (``autotune.time_shape``, cached under ``NPU_CACHE_HOME``), kept across a search's rounds.

    Attributes:
        trials: Each shape's timed settings, by its key and theirs.
        capped: The shapes whose timing stopped at a round's ``until``,
            with what it timed, which the next round's timing resumes from.
        until: This round's deadline for timing settings alone, a
            ``time.perf_counter()``; None for none.
        began: Whether this round has timed a shape: one met past
            ``until`` waits for the next round, but a round's first is
            timed, so each round times some.
    """

    trials: dict[Hashable, dict[tuple, Trial]] = field(default_factory=dict)
    capped: dict[Hashable, dict[tuple, Trial]] = field(default_factory=dict)
    until: float | None = None
    began: bool = False

    def round(self, until: float | None) -> None:
        """Begin a round timing settings alone until ``until``, each capped shape timed again from where it stopped."""
        for key in self.capped:
            self.trials.pop(key, None)
        self.until, self.began = until, False

    def timed(
        self,
        key: Hashable,
        shape: Shape,
        device: Device,
        lock: NpuLock | None,
        ledger: Ledger | None,
    ) -> dict[tuple, Trial] | None:
        """Return ``shape``'s settings timed alone, kept by ``key``; None where this round met it past ``until``, so it waits for the next."""
        if key in self.trials:
            return self.trials[key]
        if self.began and self.until is not None and time.perf_counter() > self.until:
            return None
        self.began = True
        earlier = self.capped.pop(key, {})
        self.trials[key] = {
            tuple(sorted(t.tunables.items())): t
            for t in time_shape(
                shape,
                device,
                full_elf=device.can_dispatch_full_elf,
                cache=Cache.here(),
                log=logger.info,
                lock=lock,
                ledger=ledger,
                raise_hang=True,
                deadline=self.until,
                timed=list(earlier.values()),
            )
        }
        if self.until is not None and time.perf_counter() > self.until:
            self.capped[key] = self.trials[key]
        return self.trials[key]


@dataclass(frozen=True)
class Alone:
    """What timing an edit's setting alone decided (``_alone``, ``_retile_alone``).

    Attributes:
        gain_us: How much faster alone the setting is than the one it
            replaces, past ``CONFIDENCE`` standard errors, in the version
            it gains most in; at most 0 where it is no faster in any, and
            None where it was not judged (priced in place as it is).
        later: Its shape's screen reached its time cap this round before
            timing it: it is screened next round.
    """

    gain_us: float | None
    later: bool = False

    @property
    def slower(self) -> bool:
        """It is no faster alone in any version: passed over."""
        return self.gain_us is not None and self.gain_us <= 0


def _alone(
    edit: SetTunables,
    profile: Profile,
    calls: Sequence[Timed],
    known: Sequence[Shape],
    device: Device,
    screens: Screens,
    lock: NpuLock | None,
    ledger: Ledger | None,
) -> Alone:
    """Return how much faster standalone ``edit``'s setting is than the one ``profile`` gives its shape, in the version of ``calls`` it gains most in (``Alone``).

    Its shape is the one of ``known`` (``autotune.shapes`` of the calls) its
    member names; each of its settings timed alone once (``screens``, by
    its shape), and screened later where the round's timing alone has not
    reached it. Not judged where a composition entry
    ``profile`` holds covers a step of its
    shape in a call as fit composes it (``image_recording``), since the
    setting may pay only there, or where that recording does not build;
    where its setting or one the profile gives was not timed (its shape's
    operators share no such setting); or where no call it applies in
    records its shape.
    """
    with set_current_device(device):
        found = [
            s
            for s in known
            if s.cls is edit.cls and Profile.matches(edit.member.dims, s.dims)
        ]
        if not found:
            return Alone(None)
        shape = found[0]
        # Each call as fit composes it (``image_recording``).
        try:
            composing = [image_recording(c.recording, profile) for c in calls]
        except (NotImplementedError, ValueError):
            return Alone(None)  # fit decides it
        if any(
            {i for i, s in enumerate(r.steps) if Shape(s.op).key == shape.key}
            & {
                i
                for entry in profile.entries()
                for steps in r.runs(entry)
                for i in steps
            }
            for r in composing
        ):
            return Alone(None)
        timed = screens.timed(shape.key, shape, device, lock, ledger)
        if timed is None:
            return Alone(None, later=True)
        # Each version's own step of the shape, as the profile tunes it there.
        held = [
            op._with_tunables(**profile.moved(op, version)).resolved(device)
            for version, op in {
                c.recording.version: next(
                    (s.op for s in c.recording.steps if Shape(s.op).key == shape.key),
                    None,
                )
                for c in calls
                if edit.scope.applies(c.recording.version)
            }.items()
            if op is not None
        ]
    own = timed.get(tuple(sorted(edit.tunables.items())))
    given = [
        timed.get(tuple(sorted((n, vars(h)[n]) for n in edit.tunables))) for h in held
    ]
    if shape.key in screens.capped and (own is None or None in given):
        return Alone(None, later=True)
    if own is None or not given or None in given:
        return Alone(None)
    if own.refused is not None:
        return Alone(-math.inf)
    return Alone(
        max(
            g.delta_us
            - own.delta_us
            - CONFIDENCE
            * math.sqrt((own.noise_us or 0.0) ** 2 + (g.noise_us or 0.0) ** 2)
            for g in given
            if g is not None
        )
    )


def switch_features(applied: Applied, device: Device) -> dict[str, float]:
    """Return what a call built as ``applied`` pays beyond its steps' own times depends on (``costmodel.FEATURES``).

    Counted over the built steps, each in its configuration: a fusion's steps
    one, a packing group's designs one, any other design its own. The
    switches into a configuration, the cores of those switched into, the
    steps run in one of several designs, and on an xclbin per step the
    dispatches: each step's own but where it follows a step of its
    configuration of several designs.
    """
    fused = {s: ("fusion", f.steps) for f in applied.fused for s in f.steps}
    with set_current_device(device):
        ops = [step.op.resolved(device) for step in applied.recording.steps]
        names = [OperatorDesign(op).name for op in ops]
        cores = {name: design_cores(op) for name, op in zip(names, ops)}
    grouped = {name: ("group", g) for g in applied.packing.groups for name in g}
    keys = [
        fused.get(s, grouped.get(name, ("alone", name))) for s, name in enumerate(names)
    ]
    designs: dict[tuple, set[str]] = {}
    for key, name in zip(keys, names):
        designs.setdefault(key, set()).add(name)
    switches = switch_cores = dispatches = 0
    for a, b in zip([None, *keys], keys):
        if a != b:
            switches += 1
            switch_cores += sum(cores[n] for n in designs[b])
            dispatches += 1
        elif len(designs[b]) == 1:
            dispatches += 1
    full_elf = (
        device.can_dispatch_full_elf if applied.full_elf is None else applied.full_elf
    )
    return {
        "switches": switches,
        "switch_cores": switch_cores,
        "packed_steps": sum(len(designs[k]) > 1 for k in keys),
        "dispatches": 0 if full_elf else dispatches,
    }


def _retile_alone(
    edit: Retile,
    calls: Sequence[Timed],
    device: Device,
    screens: Screens,
    lock: NpuLock | None,
    ledger: Ledger | None,
) -> Alone:
    """Return how much faster standalone ``edit``'s member is at its new setting than at the one it replaces, at the width the configuration narrows it to (``Alone``).

    Each setting of its shape at that width timed alone once
    (``autotune.time_shape``, its width and coding held, cached under
    ``NPU_CACHE_HOME``), kept in ``screens`` by its shape and width, and
    screened later where the round's timing alone has not reached it; not
    judged where either
    setting was not timed or no call records its shape.
    """
    root = edit.entry.root
    old = edit.replaces[0].root
    assert isinstance(root, Configuration) and isinstance(
        old, Configuration
    ), "candidates retiles configurations naming designs"
    new, was = root.steps()[edit.member], old.steps()[edit.member]
    found = next(
        (
            (call, step.op)
            for call in calls
            for step in call.recording.steps
            if isinstance(step.op, new.cls)
            and Profile.matches(new.dims, Profile.dims(type(step.op), vars(step.op)))
        ),
        None,
    )
    if found is None:
        return Alone(None)
    call, op = found
    with set_current_device(device):
        at = op._with_tunables(**was.uncoded_tunables())
        shape = Shape(at)
        shape.members.append((at, call.op_points(op), call.op_inputs(op)))
        shape.pinned = frozenset({"num_aie_columns", *coding_tunables(type(op))})
        key = (shape.key, "at", vars(at.resolved(device))["num_aie_columns"])
        timed = screens.timed(key, shape, device, lock, ledger)
        if timed is None:
            return Alone(None, later=True)
        mine = at._with_tunables(**new.uncoded_tunables()).resolved(device)
        held = at.resolved(device)
    own, given = (
        next(
            (
                t
                for t in timed.values()
                if all(vars(o)[n] == v for n, v in t.tunables.items())
            ),
            None,
        )
        for o in (mine, held)
    )
    if key in screens.capped and (own is None or given is None):
        return Alone(None, later=True)
    if own is None or given is None:
        return Alone(None)
    if own.refused is not None:
        return Alone(-math.inf)
    noise = math.sqrt((own.noise_us or 0.0) ** 2 + (given.noise_us or 0.0) ** 2)
    return Alone(given.delta_us - own.delta_us - CONFIDENCE * noise)


def fixed_cost(call: Timed, before: Applied, after: Applied, device: Device) -> bool:
    """Return whether ``call``'s change from ``before`` to ``after``, two builds of it, is a fixed cost, which its shortest point shows.

    That is where no step it changes, in its design (``OperatorDesign``) or
    in the fusion it runs in (its ``Fusion``: members, edges, their holds
    and depths), follows the call's points (``Timed.op_points``:
    a step a context sizes); False where the builds' steps differ in number
    from the call's.
    """
    varying = {
        i
        for i, step in enumerate(call.recording.steps)
        if len(call.op_points(step.op)) > 1
    }
    with set_current_device(device):
        was, now = (
            [
                (
                    OperatorDesign(s.op.resolved(device)).identity,
                    next((f for f in a.fused if i in f.steps), None),
                )
                for i, s in enumerate(a.recording.steps)
            ]
            for a in (before, after)
        )
    if not len(was) == len(now) == len(call.recording.steps):
        return False
    return not {i for i, (a, b) in enumerate(zip(was, now)) if a != b} & varying


def built_alike(
    first: Profile, second: Profile, calls: Sequence[Timed], device: Device
) -> bool:
    """Return whether ``first`` and ``second`` build one image and dispatch it alike for every call (``Applied.fingerprint``).

    Each design the call's timed points select under either is compared
    apart (``_by_design``).
    """
    with set_current_device(device):
        return all(
            Applied.of(c, first, device).fingerprint(device)
            == Applied.of(c, second, device).fingerprint(device)
            for call in calls
            for c in _by_design(call, (first, second))
        )


def _range_tops(
    recording: Recording, profile: Profile, values: Mapping[str, int]
) -> list[
    tuple[tuple[tuple[Variants, tuple[tuple[int, int], ...]], ...], dict[str, int]]
]:
    """Return each combination of one range from each set of ``profile``'s variants over ``recording``'s values, with the values at its top.

    The build picks each set's range at once (``Recording.ranges_at``), so
    each combination is a design. Its values are ``values``, each value
    ``recording`` bounds at the top of its range, and each value a set
    ranges over at the top of the combination's range; there are none where
    no set ranges over ``recording``'s values.
    """
    names = {v.name for v in recording.values}
    sets = [
        v
        for v in profile.for_version(recording.version).variants()
        if set(v.values) <= names
    ]
    if not sets:
        return []
    top = {
        **values,
        **{
            v.name: span[1]
            for v in recording.values
            if (span := recording.value_range(v.name)) is not None
        },
    }
    out = []
    for combination in itertools.product(*(v.ranges for v in sets)):
        picked = tuple(
            (variants, box)
            for variants, (box, _) in zip(sets, combination, strict=True)
        )
        out.append(
            (
                picked,
                {
                    **top,
                    **{
                        n: hi
                        for variants, box in picked
                        for n, (_, hi) in zip(variants.values, box, strict=True)
                    },
                },
            )
        )
    return out


def pruned(profile: Profile, calls: Sequence[Timed], device: Device) -> Profile:
    """Return ``profile`` without each entry it builds alike without (``built_alike``).

    So without each entry composing nowhere, as the composer decides it: the
    first entry naming a step builds it, and a split, a fold or a run again
    of its steps takes them from an entry naming them as recorded. Each is
    dropped in turn from what the ones before left, where that still builds
    as ``profile`` does; one whose profile does not build without it stays.

    An entry is dropped only where every device part it applies on builds
    alike without it, each part's profile built here as ``fit`` fits it
    (``Profile.for_part``), and so the one a part none names builds: an
    entry scoped to another part than this host's is pruned as one scoped
    here.

    Each call is built at each design its whole range runs: at its timed
    points, and, timed or not, at the top of each combination of one range
    from each set of ``profile``'s variants over its values, every other
    value at the top of its range, as the build picks each set's range at
    once (``Recording.ranges_at``).
    """
    parts = sorted({e.scope.device_part for e in profile.entries()} - {None}, key=str)
    whole = [
        dataclasses.replace(
            call,
            points=(
                *(Point(weight, values) for weight, values in call.timed_points()),
                *(
                    Point(0.0, at)
                    for _, at in _range_tops(
                        call.recording, profile, call.timed_points()[0][1]
                    )
                ),
            ),
        )
        for call in calls
    ]
    kept = profile
    for entry in profile.entries():
        without = kept.copy()
        without.remove_entry(entry)
        try:
            if all(
                built_alike(
                    without.for_part(part, unscoped=True),
                    kept.for_part(part, unscoped=True),
                    whole,
                    device,
                )
                for part in (None, *parts)
                if entry.scope.device_part in (None, part)
            ):
                kept = without
        except (NotImplementedError, ValueError):
            continue
    return kept
