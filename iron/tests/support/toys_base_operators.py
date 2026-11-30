# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""Toys for the base operators the other toys do not reach: ``Gather`` and ``flm.ProjectionGEMM``.

Each recorded as a model records it, alone (``alone``) or beside the
neighbour it feeds in a model: an embedding lookup into a residual add, and
a prompt projection into its activation.
"""

from __future__ import annotations

import numpy as np
from ml_dtypes import bfloat16

import iron
from iron.common import Operator, Precision
from iron.common.declare import Profile
from iron.common.declare.composition import Edge, Entry, Region
from iron.common.graph.record import Recording
from iron.common.image.step import EdgeKind
from iron.operators import ElementwiseAdd, ElementwiseMul, ReLU, RMSNorm, SiLU
from iron.operators.copy import Copy, Gather
from iron.operators.flm.gemm.design import Epilogue
from iron.operators.flm.gemm.op import ProjectionGEMM
from iron.tests.support.toys_edges import member


class Lookup(iron.Graph):
    """The rows of a table a call's ids name, ``Copy(table[ids])``: a ``Gather`` as a model records it."""

    def __init__(self, table: np.ndarray):
        self.table = iron.weight(table)

    def body(self, ids):
        return Copy.step(self.table[ids])


class Embedded(iron.Graph):
    """The rows a call's ids name, added to ``x``: an embedding lookup into a residual add."""

    def __init__(self, table: np.ndarray):
        self.table = iron.weight(table)

    def body(self, ids, x):
        return ElementwiseAdd.step(Copy.step(self.table[ids]), x)


class EmbeddedAfterAnActivation(iron.Graph):
    """A SiLU of ``w``, read only by a ReLU after the lookup's add: a schedule may run it again there."""

    def __init__(self, table: np.ndarray):
        self.table = iron.weight(table)

    def body(self, ids, x, w):
        activated = SiLU.step(w)
        return ElementwiseAdd.step(Copy.step(self.table[ids]), x), ReLU.step(activated)


class Beside(iron.Graph):
    """The rows a call's ids name, and an add of ``x`` and ``z`` that reads none of them, recorded after it or, ``gather_last``, before."""

    def __init__(self, table: np.ndarray, gather_last: bool = False):
        self.table = iron.weight(table)
        self.gather_last = gather_last

    def body(self, ids, x, z):
        if self.gather_last:
            added = ElementwiseAdd.step(x, z)
            return Copy.step(self.table[ids]), added
        return Copy.step(self.table[ids]), ElementwiseAdd.step(x, z)


class BesideChain(iron.Graph):
    """The rows a call's ids name, beside an add of ``x`` and ``z`` multiplied by ``w``, which read none of them."""

    def __init__(self, table: np.ndarray):
        self.table = iron.weight(table)

    def body(self, ids, x, z, w):
        return Copy.step(self.table[ids]), ElementwiseMul.step(
            ElementwiseAdd.step(x, z), w
        )


class Projected(iron.Graph):
    """``x`` times a weight as a checkpoint stores it, into SiLU: a prompt projection and its activation."""

    def __init__(self, weight: np.ndarray, profile: Profile):
        self.weight = iron.weight(weight)
        self.profile = profile

    def body(self, x):
        y = ProjectionGEMM.step(
            x,
            self.weight,
            b_col_maj=True,
            epilogue_modes=(Epilogue.NONE,),
            precision=Precision.MEDIUM,
        )
        return SiLU.step(y)


class ProjectedNorm(iron.Graph):
    """``x`` times a weight as a checkpoint stores it, into an RMSNorm over its rows: a reader not spliced into the projection's cores."""

    def __init__(self, weight: np.ndarray):
        self.weight = iron.weight(weight)

    def body(self, x):
        y = ProjectionGEMM.step(
            x,
            self.weight,
            b_col_maj=True,
            epilogue_modes=(Epilogue.NONE,),
            precision=Precision.MEDIUM,
        )
        return RMSNorm.step(y)


def alone(op: Operator) -> Recording:
    """Return ``op`` recorded alone as a model calls it.

    A ``Gather`` by ids a call gives, which the compiled graph encodes
    against its table's device address each call; any other its own buffers
    (``Recording.of_step``).
    """
    if isinstance(op, Gather):
        rows = np.random.default_rng(0).standard_normal((op.table_rows, op.row))
        return Lookup(rows.astype(op.dtype)).record(ids=((op.rows,), np.int32))
    return Recording.of_step(op)


def embedded(rows: int = 64, table_rows: int = 1024, row: int = 256) -> Recording:
    """Return ``Embedded`` recorded for ``rows`` ids of a ``(table_rows, row)`` table."""
    held = np.random.default_rng(0).standard_normal((table_rows, row))
    return Embedded(held.astype(bfloat16)).record(
        ids=((rows,), np.int32), x=((rows, row), bfloat16)
    )


def embedded_after_an_activation(
    rows: int = 64, table_rows: int = 1024, row: int = 256
) -> Recording:
    """Return ``EmbeddedAfterAnActivation`` recorded for ``rows`` ids of a ``(table_rows, row)`` table."""
    held = np.random.default_rng(0).standard_normal((table_rows, row))
    return EmbeddedAfterAnActivation(held.astype(bfloat16)).record(
        ids=((rows,), np.int32),
        x=((rows, row), bfloat16),
        w=((rows, row), bfloat16),
    )


def beside(
    rows: int = 64, table_rows: int = 1024, row: int = 256, gather_last: bool = False
) -> Recording:
    """Return ``Beside`` recorded for ``rows`` ids of a ``(table_rows, row)`` table, the gather after the add where ``gather_last``."""
    held = np.random.default_rng(0).standard_normal((table_rows, row))
    return Beside(held.astype(bfloat16), gather_last).record(
        ids=((rows,), np.int32), x=((rows, row), bfloat16), z=((rows, row), bfloat16)
    )


def beside_chain(rows: int = 64, table_rows: int = 1024, row: int = 256) -> Recording:
    """Return ``BesideChain`` recorded for ``rows`` ids of a ``(table_rows, row)`` table."""
    held = np.random.default_rng(0).standard_normal((table_rows, row))
    shape = ((rows, row), bfloat16)
    return BesideChain(held.astype(bfloat16)).record(
        ids=((rows,), np.int32), x=shape, z=shape, w=shape
    )


def projected(
    M: int = 256, K: int = 512, N: int = 512, profile: Profile | None = None
) -> Recording:
    """Return ``Projected`` recorded for an ``(M, K)`` ``x`` and an ``(N, K)`` weight, under ``profile``."""
    weight = np.random.default_rng(1).standard_normal((N, K)).astype(bfloat16)
    given = Profile() if profile is None else profile
    return Projected(weight, given).record(x=((M, K), bfloat16))


def projected_norm(M: int = 256, K: int = 512, N: int = 512) -> Recording:
    """Return ``ProjectedNorm`` recorded for an ``(M, K)`` ``x`` and an ``(N, K)`` weight."""
    weight = np.random.default_rng(1).standard_normal((N, K)).astype(bfloat16)
    return ProjectedNorm(weight).record(x=((M, K), bfloat16))


def pair(recording: Recording, output: str, input: str, kind: EdgeKind) -> Entry:
    """Return the region of ``recording``'s two steps, the first's ``output`` fed to the second's ``input``."""
    first, second = (step.op for step in recording.steps)
    return Entry(
        Region(
            parts=(member(first), member(second)),
            edges=(Edge(0, output, 1, input, kind=kind),),
        )
    )
