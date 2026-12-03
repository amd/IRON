# SPDX-FileCopyrightText: Copyright (C) 2026 Advanced Micro Devices, Inc. All rights reserved.
# SPDX-License-Identifier: Apache-2.0

"""``switch_cost``'s probes entered each way (``Switch``), device-free: each way is its own cache entry, and a probe image enters as asked."""

import aie.utils as aie_utils
import pytest
from aie.iron.device import NPU2

from iron.common.declare.composition import Switch
from iron.common.image.compose import Composition
from iron.tune.measure import Cache, Standalone, _switch_cost_probes


def test_each_way_of_entering_a_configuration_is_its_own_cache_entry():
    dev = NPU2()
    with aie_utils.set_current_device(dev):
        keys = {
            switch: Cache.switch_cost_key(dev, switch=switch)
            for switch in (None, *Switch)
        }
        assert keys[None] == Cache.switch_cost_key(dev)
        assert len(set(keys.values())) == len(keys)
        assert Cache.switch_cost_key(
            dev, True, Switch.CONTROL_PACKETS
        ) != Cache.switch_cost_key(dev, False, Switch.CONTROL_PACKETS)


@pytest.mark.parametrize(
    "switch,streams,expands",
    [
        (None, False, True),
        (Switch.CONTROL_PACKETS, True, False),
        (Switch.RELOAD, False, False),
    ],
    ids=["expanded", "control_packets", "reload"],
)
def test_a_probe_alternation_enters_its_configurations_as_asked(
    switch, streams, expands
):
    """The 1-core add alternated with the 1-column one: its loads expand by default, stream as control packets, or are the firmware's to reload."""
    dev = NPU2()
    with aie_utils.set_current_device(dev):
        x, narrow, _ = (op.resolved(dev) for op in _switch_cost_probes(dev))
        run = Standalone(
            "sw_kinds", [x, narrow, x, narrow], build_only=True, switch=switch
        )
        composition = Composition(run.sequence)
    assert (composition.streams, composition.expands) == (streams, expands)
