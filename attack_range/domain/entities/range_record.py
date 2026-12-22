"""Record of one registered cyber range: identity, where it came from, and its lifecycle."""

from datetime import UTC, datetime
from typing import Any, Optional
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

from attack_range.domain.value_objects.range_state import TRANSITIONS, RangeState

from .common import Provider


class InvalidTransition(ValueError):
    """Raised when a range is asked to move to a state its current state does not allow."""


def _now() -> datetime:
    return datetime.now(UTC)


class StateChange(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    state: RangeState
    at: datetime
    message: Optional[str] = None


# States that `destroy --force` may destroy even though a normal destroy refuses them.
FORCEABLE_DESTROY = frozenset({RangeState.BUILDING, RangeState.DESTROYING})


class RangeRecord(BaseModel):
    """A cyber range built from a template. Change it only through `transition`."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    name: str
    user_name: str = ""
    """User name from the config at build time. Destroy keeps using it so resource names stay the same."""
    provider: Provider
    location: str
    source: str
    """The template path the documents were copied from."""
    local_state: bool = False
    state: RangeState
    error: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    outputs: dict[str, Any] = Field(default_factory=dict)
    history: list[StateChange] = Field(default_factory=list)

    @classmethod
    def new(
        cls,
        name: str,
        provider: Provider,
        location: str,
        source: str,
        local_state: bool = False,
        user_name: str = "",
    ) -> "RangeRecord":
        """Register a range under a fresh id, in state `created`."""
        now = _now()
        return cls(
            id=uuid4(),
            name=name,
            user_name=user_name,
            provider=provider,
            location=location,
            source=source,
            local_state=local_state,
            state=RangeState.CREATED,
            created_at=now,
            updated_at=now,
            history=[StateChange(state=RangeState.CREATED, at=now)],
        )

    def end_simulation(self) -> "RangeRecord":
        """Return a copy back in the state the range had before `simulation`, with its error.

        Only `destroying` leaves `simulation` otherwise, so the change before the last one is
        the state the simulation started from.
        """
        if self.state is not RangeState.SIMULATION:
            raise InvalidTransition(f"range {self.id} is {self.state}, not {RangeState.SIMULATION}")
        before = next(
            (change for change in reversed(self.history[:-1]) if change.state is not RangeState.SIMULATION),
            None,
        )
        if before is None or before.state not in (RangeState.BUILT, RangeState.BUILD_FAILED):
            return self.transition(RangeState.BUILT)
        return self.transition(before.state, before.message)

    def can_transition(self, to: RangeState) -> bool:
        return to in TRANSITIONS[self.state]

    def transition(
        self,
        to: RangeState,
        message: Optional[str] = None,
        outputs: Optional[dict[str, Any]] = None,
        force: bool = False,
    ) -> "RangeRecord":
        """Return a copy in state `to`. `message` becomes the error of a failed state.

        `force` allows `building` to become `destroying`, and `destroying` to start over as
        `destroying` (a destroy that hangs or whose process is gone). Other transitions stay unchanged.
        """
        forced = force and to is RangeState.DESTROYING and self.state in FORCEABLE_DESTROY
        if not forced and not self.can_transition(to):
            raise InvalidTransition(f"range {self.id} is {self.state} and cannot become {to}")
        now = _now()
        failed = to in (RangeState.BUILD_FAILED, RangeState.DESTROY_FAILED)
        return self.model_copy(update={
            "state": to,
            "error": message if failed else None,
            "updated_at": now,
            "outputs": self.outputs if outputs is None else outputs,
            "history": [*self.history, StateChange(state=to, at=now, message=message)],
        })
