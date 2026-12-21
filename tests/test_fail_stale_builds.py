from datetime import UTC, datetime, timedelta

from attack_range.domain.entities.range_record import RangeRecord
from attack_range.domain.value_objects.range_state import RangeState
from attack_range.use_cases.fail_stale_builds import (
    BUILDING_LIMIT,
    FailStaleBuilds,
    FailStaleBuildsOutputBoundary,
    FailStaleBuildsOutputDto,
)
from mocks.in_memory_range_store import InMemoryRangeStore

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)


class RecordingBoundary(FailStaleBuildsOutputBoundary):
    def __init__(self) -> None:
        self.presented: FailStaleBuildsOutputDto | None = None

    def present(self, dto: FailStaleBuildsOutputDto) -> None:
        self.presented = dto

    def get_presented_value(self) -> FailStaleBuildsOutputDto | None:
        return self.presented


def building_since(minutes: int, *steps: RangeState) -> RangeRecord:
    record = RangeRecord.new(name="ar", provider="aws", location="eu-central-1", source="/t")
    record = record.transition(RangeState.BUILDING)
    for step in steps:
        record = record.transition(step)
    started = NOW - timedelta(minutes=minutes)
    history = []
    for change in record.history:
        at = started if change.state is RangeState.BUILDING else change.at
        history.append(change.model_copy(update={"at": at}))
    return record.model_copy(update={"history": history, "updated_at": history[-1].at})


def run(store: InMemoryRangeStore) -> FailStaleBuildsOutputDto:
    boundary = RecordingBoundary()
    FailStaleBuilds(output_boundary=boundary, store=store, clock=lambda: NOW).execute()
    assert boundary.presented is not None
    return boundary.presented


def test_a_range_building_longer_than_120_minutes_fails() -> None:
    store = InMemoryRangeStore()
    stale = building_since(121)
    fresh = building_since(120)
    store.create(stale)
    store.create(fresh)

    presented = run(store)

    assert BUILDING_LIMIT == timedelta(minutes=120)
    assert [record.id for record in presented.failed] == [stale.id]
    assert store.get(stale.id).state is RangeState.BUILD_FAILED
    assert store.get(stale.id).error == "building for longer than 120 minutes"
    assert store.get(fresh.id).state is RangeState.BUILDING


def test_the_latest_building_start_is_what_counts() -> None:
    store = InMemoryRangeStore()
    record = building_since(200, RangeState.WAIT_FOR_VPN, RangeState.BUILDING)
    recent = NOW - timedelta(minutes=10)
    history = record.history[:-1] + [record.history[-1].model_copy(update={"at": recent})]
    record = record.model_copy(update={"history": history, "updated_at": recent})
    waiting = building_since(200, RangeState.WAIT_FOR_VPN)
    store.create(record)
    store.create(waiting)

    presented = run(store)

    assert presented.failed == []
    assert store.get(record.id).state is RangeState.BUILDING
    assert store.get(waiting.id).state is RangeState.WAIT_FOR_VPN
