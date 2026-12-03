# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""The elementwise template: what an operator that names one kernel gets."""

import re

import numpy as np
import pytest
from aie.iron.device import from_name
from aie.utils.compile.utils import resolve_target_arch
from ml_dtypes import bfloat16

import iron
from iron import Scratchpad
from iron.common import UnaryElementwise, Unresolvable
from iron.common.design import OperatorDesign
from iron.common.testing import vectors
from iron.operators.elementwise_add import ElementwiseAdd
from iron.operators.gelu import GELU
from iron.operators.relu import ReLU
from iron.operators.sigmoid import Sigmoid
from iron.operators.silu import SiLU
from iron.operators.tanh import Tanh

pytestmark = pytest.mark.usefixtures("npu2")
NPU2 = from_name("npu2", n_cols=8)


def test_a_tunable_free_operator_takes_the_widest_split_that_leaves_whole_lines():
    for size, cols in ((256, 1), (1024, 4), (2048, 8), (3072, 6), (8192, 8)):
        op = ReLU(size=size).resolved(NPU2)
        assert (op.num_aie_columns, op.num_channels, op.tile_size) == (cols, 1, 256)
        assert op.lines % op.cores == 0
    assert ElementwiseAdd(size=2048).resolved(NPU2).num_aie_columns == 8


def test_a_size_the_default_line_does_not_split_takes_a_narrower_one():
    """Gemma 3's 1152-wide rows: 192-element lines on six columns."""
    op = ReLU(size=1152).resolved(NPU2)
    assert (op.num_aie_columns, op.tile_size) == (6, 192)
    assert op.lines % op.cores == 0


def test_given_columns_take_the_widest_line_that_splits_each_cores_share():
    """SiLU over 1024 elements at eight columns: each core's 128 elements take 128-element lines.

    The default 256-element line splits the whole but not a core's share.
    """
    op = SiLU(size=1024, num_aie_columns=8).resolved(NPU2)
    assert (op.num_aie_columns, op.tile_size) == (8, 128)
    assert op.lines % op.cores == 0
    assert SiLU(size=1024).resolved(NPU2).tile_size == 256


def test_the_refusals_name_what_to_change():
    with pytest.raises(ValueError, match="give a tile_size= or num_aie_columns="):
        ReLU(size=1000).resolved(NPU2)
    with pytest.raises(Unresolvable, match="none is bound and none was given"):
        ReLU(size=1024).resolve(None)  # what resolved() asks on a host with no device


def test_the_trip_count_is_a_resident_the_build_writes():
    op = ReLU(size=2048, tile_size=512).resolved(NPU2)
    assert op.cores == 4 and op.lines == 4
    assert op.residents == {"count": 1}
    # The preamble writes it into each core's runtime-parameter buffer.
    one_core = ReLU(size=2560, num_aie_columns=1, tile_size=256)
    assert re.search(
        r"aiex\.npu\.rtp_write\(@\w+, 0, %c10_i32\)",
        str(OperatorDesign(one_core).module()),
    )


def test_an_operator_written_by_inheritance_inherits_the_sweep():
    class Neg(UnaryElementwise):
        def kernel(self):
            raise NotImplementedError

        def reference(self, x):
            return -x

    assert Neg.test is not None
    cases = Neg.test.resolve(Neg, NPU2)
    assert all(c.kwargs["tile_size"] <= Neg.tile_cap for c in cases)


def test_a_bounded_operand_makes_the_trip_count_per_call():
    """``x[:n]`` bounds the template's extent.

    The count each core reads and the tiles each lane moves become words
    the host writes per call.
    """

    class G(iron.Graph):
        def body(self, x, *, n: Scratchpad[np.int32]):
            return ReLU.step(x[:n], tile_size=256, num_aie_columns=2)

    g = G()

    t = g.record(x=(4096,))
    (op,) = t.operators
    assert {k: e.name for k, e in op.bound_extents.items()} == {"valid": "n"}
    assert [v.name for v in op.values] == ["valid", "count", "valid_x", "valid_y"]
    assert op.derived_at("count", valid=1024) == 1024 // (2 * 256)
    assert op.derived_at("valid_x", valid=1024) == 1024 // (2 * 256)
    assert op.residents == {}  # nothing is written once per build
    # Unbounded, the same class is what it was: one resident, no words.
    plain = ReLU(size=4096, tile_size=256, num_aie_columns=2).resolved(NPU2)
    assert plain.valid == 4096 and plain.residents == {"count": 8}
    assert [v.name for v in plain.values] == []


@pytest.mark.parametrize("device", ["npu1", "npu2"])
@pytest.mark.parametrize("cls", [GELU, SiLU, Tanh, Sigmoid], ids=lambda c: c.__name__)
def test_an_activation_is_judged_by_its_devices_row(request, device, cls):
    dev = request.getfixturevalue(device)
    op = cls(size=2048).resolved(dev)
    kernel = op.layout().kernel()
    row = kernel.contract_for(resolve_target_arch(dev))
    assert op.tolerance() == row.tolerance
    v = vectors(op)
    (x,), (y,) = v.inputs.values(), v.outputs.values()
    lines = x.reshape(-1, kernel.arg_shape(0)[0])
    want = np.asarray(row.reference(lines)).astype(y.dtype)
    np.testing.assert_array_equal(y.reshape(want.shape), want)


class Bounded(iron.Graph):
    """A binary and a unary step over the first ``n`` rows of 128."""

    def body(self, x, y, *, n: Scratchpad[np.int32]):
        return ReLU.step(ElementwiseAdd.step(x[:n], y[:n]))


@pytest.mark.parametrize("n", [1, 9, 128])
def test_a_reference_takes_valid_rows_short_of_a_whole_line(n):
    rng = np.random.default_rng(n)
    x, y = (rng.standard_normal((128, 128)).astype(bfloat16) for _ in range(2))
    got = Bounded().reference(x, y, n=n)
    added = (x[:n].astype(np.float32) + y[:n].astype(np.float32)).astype(bfloat16)
    want = np.maximum(added, bfloat16(0))
    np.testing.assert_array_equal(np.asarray(got).view(np.uint16), want.view(np.uint16))
