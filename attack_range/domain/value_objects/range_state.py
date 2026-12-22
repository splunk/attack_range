"""Lifecycle states of a registered cyber range and the transitions between them."""

from enum import StrEnum


class RangeState(StrEnum):
    CREATED = "created"
    BUILDING = "building"
    WAIT_FOR_VPN = "wait_for_vpn"
    BUILT = "built"
    BUILD_FAILED = "build_failed"
    SIMULATION = "simulation"
    DESTROYING = "destroying"
    DESTROYED = "destroyed"
    DESTROY_FAILED = "destroy_failed"


TRANSITIONS: dict[RangeState, frozenset[RangeState]] = {
    RangeState.CREATED: frozenset({RangeState.BUILDING, RangeState.BUILD_FAILED}),
    RangeState.BUILDING: frozenset({RangeState.WAIT_FOR_VPN, RangeState.BUILT, RangeState.BUILD_FAILED}),
    RangeState.WAIT_FOR_VPN: frozenset({RangeState.BUILDING, RangeState.BUILD_FAILED, RangeState.DESTROYING}),
    RangeState.BUILT: frozenset({RangeState.BUILDING, RangeState.SIMULATION, RangeState.DESTROYING}),
    RangeState.BUILD_FAILED: frozenset({RangeState.BUILDING, RangeState.SIMULATION, RangeState.DESTROYING}),
    RangeState.SIMULATION: frozenset({RangeState.BUILT, RangeState.BUILD_FAILED, RangeState.DESTROYING}),
    RangeState.DESTROYING: frozenset({RangeState.DESTROYED, RangeState.DESTROY_FAILED}),
    RangeState.DESTROY_FAILED: frozenset({RangeState.DESTROYING}),
    RangeState.DESTROYED: frozenset(),
}
"""States each state may move to. `destroyed` is final.

A range leaves `simulation` for the state it had before the simulation started.
"""
