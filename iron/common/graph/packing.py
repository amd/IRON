# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Grouping the designs a profile's configurations load together.

Each configuration's designs, grouped into one device configuration, which a full ELF
then configures once for every step of them in a row, and an xclbin dispatches once
(``merges``).
"""

from __future__ import annotations

from collections.abc import Sequence

from ..declare import Profile
from ..declare.composition import Configuration
from ..design import OperatorDesign
from ..image.compose import CoResidenceError, Packing, placer_and_transport
from ..image.step import Fusion, FusionKind
from .record import Recording

#: Host buffers one xclbin kernel takes at most (aiecc's ``kMaxHostBOs``).
HOST_BUFFERS = 16


def configured(
    recording: Recording, profile: Profile, fused: Sequence[Fusion], dev
) -> Packing:
    """Return the packing that loads each configuration ``profile``'s entries name together.

    At each match of a configuration entry (``Recording.occurrences``), its
    steps' designs are one group, a step inside a fusion of ``fused`` by its
    fusion's symbol; groups sharing a design are one. One naming designs
    (``Configuration.by_shape``) groups every run of its steps
    (``Recording.runs``). The groups are in the order their designs first run.
    """
    fusion_of = {i: f for f in fused for i in f.steps}
    groups: list[dict[str, None]] = []
    for entry in profile.entries():
        if not isinstance(entry.root, Configuration):
            continue
        matches = recording.occurrences(entry)
        if entry.root.by_shape and matches:
            matches = (tuple(sorted(s for run in recording.runs(entry) for s in run)),)
        for match in matches:
            group: dict[str, None] = {}
            for i in match:
                f = fusion_of.get(i)
                steps = (i,) if f is None else f.steps
                names = [
                    OperatorDesign(recording.steps[j].op.resolved(dev)).name
                    for j in steps
                ]
                group[names[0] if f is None else f.name(names)] = None
            for other in [g for g in groups if g.keys() & group.keys()]:
                groups.remove(other)
                group = other | group
            groups.append(group)
    if not groups:
        return Packing()
    first: dict[str, int] = {}
    for i in range(len(recording.steps)):
        f = fusion_of.get(i)
        names = [
            OperatorDesign(recording.steps[j].op.resolved(dev)).name
            for j in ((i,) if f is None else f.steps)
        ]
        first.setdefault(names[0] if f is None else f.name(names), i)
    groups.sort(key=lambda g: min(first.get(n, len(recording.steps)) for n in g))
    return Packing(tuple(tuple(g) for g in groups if len(g) > 1))


def merges(
    recording: Recording, fused: Sequence[Fusion], packing: Packing, dev
) -> tuple[Fusion, ...]:
    """Return each run of two or more consecutive steps outside ``fused`` whose designs ``packing`` groups together, as one ``MERGE``.

    An xclbin's form of a packing: the group configured once and its steps in a row
    dispatched once, back to back. A version running several calls a command
    back to back (``Recording.repeated``) groups each design with itself, so a
    step its calls repeat in a row (a one-step version's) is one dispatch a
    command. A host step between two ends a run, and so does a
    step that would take the run past what one xclbin kernel carries: more host
    buffers than ``HOST_BUFFERS`` (a merged sequence passes each step's own), or a
    design that leaves its configuration unplaced, since one sequence keeps each shim
    end sending into the array in flight to its end (mlir-aie's ``ShimTransferSpans``),
    so its designs cannot take turns on a shim channel as a full ELF's separate
    sequences do. Each run carries the transport it places under
    (``Fusion.packets``, ``Fusion.drains``, ``Fusion.fills``), which its xclbin's
    build keeps (``FusedDesign.module``).

    Raises:
        CoResidenceError: ``packing.required``, and a design leaves its group's
            run unplaced.
    """
    repeated = recording.calls > 1 and not recording.stacked
    if not packing.groups and not repeated:
        return ()
    inside = {i for f in fused for i in f.steps}
    groups: list[tuple[str, ...] | None] = []
    designs: list[OperatorDesign] = []
    for i, step in enumerate(recording.steps):
        op = step.op.resolved(dev)
        designs.append(OperatorDesign(op))
        group = (
            None
            if i in inside or op.reference_only
            else packing.group_of(designs[i].name)
        )
        # A dispatch parameter is one a dispatch: a merged run carries none.
        alone = repeated and not op.values
        groups.append(
            group if group is not None and (len(group) > 1 or alone) else None
        )
    hosted = [sum(not b.on_chip for b in s.op.buffers) for s in recording.steps]
    found: list[Fusion] = []
    # By the run's designs: each layer repeats the last one's; the run as it
    # places, under the transport it takes, or None.
    placed: dict[tuple[str, ...], Fusion | None] = {}
    lo = 0
    # Each design's first step in the run: a design's steps all run on its one array.
    firsts: dict[str, int] = {designs[0].name: 0} if designs else {}
    taken: Fusion | None = None
    for hi in range(1, len(groups) + 1):
        if (
            hi < len(groups)
            and groups[hi] is not None
            and groups[hi] == groups[lo]
            and not recording.crosses_host(hi - 1, hi)
            and sum(hosted[lo : hi + 1]) <= HOST_BUFFERS
        ):
            if designs[hi].name in firsts:
                continue
            steps = (*firsts.values(), hi)
            key = tuple(designs[j].name for j in steps)
            if key not in placed:
                # Placed as a full ELF builds it, as fit places it: the same
                # arrays and shim ends, without the dispatch scalars an xclbin
                # binds only at its build.
                _, chosen, refused = placer_and_transport(
                    Fusion(FusionKind.MERGE, steps), [designs[j] for j in steps]
                )
                placed[key] = chosen if refused is None else None
            if placed[key] is not None:
                taken = placed[key]
                firsts[designs[hi].name] = hi
                continue
            if packing.required:
                raise CoResidenceError(
                    f"packing {', '.join(key)} does not place as one xclbin's run"
                )
        if groups[lo] is not None and hi - lo > 1:
            found.append(
                Fusion(
                    FusionKind.MERGE,
                    tuple(range(lo, hi)),
                    packets=None if taken is None else taken.packets,
                    drains=None if taken is None else taken.drains,
                    fills=None if taken is None else taken.fills,
                )
            )
        lo = hi
        firsts = {designs[hi].name: hi} if hi < len(designs) else {}
        taken = None
    return tuple(found)
