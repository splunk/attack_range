"""Mark ranges that have been building for too long as build_failed."""

import abc
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Callable

from attr import define
from attr import field as attr_field

from attack_range.application.range_store import RangeStore
from attack_range.domain.entities.range_record import RangeRecord
from attack_range.domain.value_objects.range_state import RangeState

BUILDING_LIMIT = timedelta(minutes=120)


@dataclass(frozen=True)
class FailStaleBuildsOutputDto:
    failed: list[RangeRecord] = field(default_factory=list)


class FailStaleBuildsOutputBoundary(abc.ABC):
    @abc.abstractmethod
    def present(self, dto: FailStaleBuildsOutputDto) -> None:
        pass

    @abc.abstractmethod
    def get_presented_value(self) -> Any:
        pass


def _now() -> datetime:
    return datetime.now(UTC)


def building_started(record: RangeRecord) -> datetime | None:
    """When the range last entered building. A later visit starts the 120 minutes again."""
    started = None
    for change in record.history:
        if change.state is RangeState.BUILDING:
            started = change.at
    if started is None:
        return None
    if started.tzinfo is None:
        return started.replace(tzinfo=UTC)
    return started.astimezone(UTC)


@define
class FailStaleBuilds:
    """Move a range to build_failed once it has been building for longer than 120 minutes."""

    _output_boundary: FailStaleBuildsOutputBoundary
    _store: RangeStore
    _clock: Callable[[], datetime] = attr_field(default=_now)

    def execute(self) -> None:
        now = self._clock()
        if now.tzinfo is None:
            now = now.replace(tzinfo=UTC)
        else:
            now = now.astimezone(UTC)
        failed: list[RangeRecord] = []
        for record in self._store.list():
            if record.state is not RangeState.BUILDING:
                continue
            started = building_started(record)
            if started is None or now - started <= BUILDING_LIMIT:
                continue
            record = record.transition(RangeState.BUILD_FAILED, "building for longer than 120 minutes")
            self._store.update(record)
            failed.append(record)
        self._output_boundary.present(FailStaleBuildsOutputDto(failed=failed))
