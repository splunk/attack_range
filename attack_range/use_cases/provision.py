"""Output and the shared failure handling of the build, update, and destroy use cases."""

import abc
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Optional
from uuid import UUID

from attack_range.application.guest_provisioner import SharedPeer
from attack_range.application.range_store import RangeNotFound, RangeStore
from attack_range.domain.entities.common import Provider
from attack_range.domain.entities.range_record import RangeRecord
from attack_range.domain.value_objects.range_state import RangeState

Action = Literal["build", "destroy", "update", "share", "unshare", "stop", "provision"]
ConfigAction = Literal["added", "modified", "removed"]


@dataclass(frozen=True)
class ConfigChange:
    """One document in an update: a new document, an existing one with changed parameters, or a removal."""

    kind: str
    name: str
    action: ConfigAction
    parameters: tuple[str, ...] = ()


@dataclass(frozen=True)
class ProvisionOutputDto:
    action: Action
    success: bool
    location: Optional[Path] = None
    range_id: Optional[UUID] = None
    cyber_range: Optional[str] = None
    provider: Optional[Provider] = None
    state: Optional[RangeState] = None
    output: str = ""
    outputs: dict[str, Any] = field(default_factory=dict)
    error: Optional[str] = None
    changes: tuple[ConfigChange, ...] = ()
    peer: Optional[SharedPeer] = None
    """The person a share added or an unshare removed."""


class ProvisionOutputBoundary(abc.ABC):
    @abc.abstractmethod
    def present(self, dto: ProvisionOutputDto) -> None:
        pass

    @abc.abstractmethod
    def get_presented_value(self) -> Any:
        pass


def moved_on(store: RangeStore, record: RangeRecord) -> Optional[RangeRecord]:
    """The stored range when another command changed its state since `record` was stored, else None.

    The last state change is compared, not only the state. A stopped build that winds down
    after a new run made the range `building` again sees a different change than its own.
    """
    try:
        current = store.get(record.id)
    except RangeNotFound:
        return None
    if current.history[-1:] != record.history[-1:]:
        return current
    return None


def record_failure(store: RangeStore, record: RangeRecord, failed: RangeState, message: str) -> RangeRecord:
    """Move a range into a failed state and store it.

    When another command moved the stored range on meanwhile, for example `stop`,
    `destroy --force`, or a new run started after a stop, the stored range is kept and
    returned unchanged.
    """
    current = moved_on(store, record)
    if current is not None:
        return current
    record = record.transition(failed, message)
    store.update(record)
    return record


def interruption_message(error: BaseException) -> str:
    if isinstance(error, KeyboardInterrupt):
        return "interrupted"
    return f"stopped by {type(error).__name__}: {error}"
