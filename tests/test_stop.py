import os
from pathlib import Path
from typing import Optional
from uuid import UUID, uuid4

import pytest

from attack_range.application.provisioner import CommandStopped, ProvisionLog
from attack_range.domain.entities.range_record import RangeRecord
from attack_range.domain.value_objects.range_state import RangeState
from attack_range.use_cases.provision import ProvisionOutputBoundary, ProvisionOutputDto, record_failure
from attack_range.use_cases.stop import Stop, StopInputDto
from attack_range_infrastructure.command import stream_command
from attack_range_infrastructure.guests import AnsibleGuestProvisioner
from attack_range_infrastructure.logs import FileLog, LogFolder, stop_marker
from attack_range_infrastructure.processes import DirectoryCommandStopper
from mocks.in_memory_range_store import InMemoryRangeStore


class Boundary(ProvisionOutputBoundary):
    def __init__(self) -> None:
        self.presented: Optional[ProvisionOutputDto] = None

    def present(self, dto: ProvisionOutputDto) -> None:
        self.presented = dto

    def get_presented_value(self) -> Optional[ProvisionOutputDto]:
        return self.presented


class Stopper:
    def __init__(self) -> None:
        self.stopped: list[UUID] = []

    def stop(self, range_id: UUID) -> None:
        self.stopped.append(range_id)


class StoppedLog(ProvisionLog):
    def __init__(self) -> None:
        self.lines: list[str] = []

    def line(self, text: str) -> None:
        self.lines.append(text)

    def stop_requested(self) -> bool:
        return True


def _stored(store: InMemoryRangeStore, *states: RangeState) -> RangeRecord:
    record = RangeRecord.new(name="lab", provider="aws", location="eu-west-2", source="/tmp/lab")
    store.create(record)
    for state in states:
        record = record.transition(state)
        store.update(record)
    return record


def _stop(store: InMemoryRangeStore, range_id: UUID, stopper: Stopper) -> ProvisionOutputDto:
    boundary = Boundary()
    Stop(output_boundary=boundary, store=store, commands=stopper).execute(StopInputDto(range_id=range_id))
    assert boundary.presented is not None
    return boundary.presented


@pytest.mark.parametrize(
    ("states", "expected"),
    [
        ((RangeState.BUILDING,), RangeState.BUILD_FAILED),
        ((RangeState.BUILDING, RangeState.WAIT_FOR_VPN), RangeState.BUILD_FAILED),
        ((RangeState.BUILDING, RangeState.BUILT, RangeState.DESTROYING), RangeState.DESTROY_FAILED),
    ],
)
def test_stop_fails_the_running_range_and_stops_its_commands(
    states: tuple[RangeState, ...], expected: RangeState
) -> None:
    store = InMemoryRangeStore()
    record = _stored(store, *states)
    stopper = Stopper()

    presented = _stop(store, record.id, stopper)

    assert presented.success
    assert presented.action == "stop"
    assert presented.state is expected
    assert store.get(record.id).state is expected
    assert store.get(record.id).error == "stopped"
    assert stopper.stopped == [record.id]


def test_stop_refuses_a_range_that_runs_nothing() -> None:
    store = InMemoryRangeStore()
    record = _stored(store, RangeState.BUILDING, RangeState.BUILT)
    stopper = Stopper()

    presented = _stop(store, record.id, stopper)

    assert not presented.success
    assert "is built" in (presented.error or "")
    assert store.get(record.id).state is RangeState.BUILT
    assert stopper.stopped == []


def test_stop_reports_an_unknown_range() -> None:
    presented = _stop(InMemoryRangeStore(), uuid4(), Stopper())

    assert not presented.success
    assert "no cyber range with id" in (presented.error or "")


def test_the_stopped_command_does_not_overwrite_the_stop() -> None:
    store = InMemoryRangeStore()
    running = _stored(store, RangeState.BUILDING)
    _stop(store, running.id, Stopper())

    kept = record_failure(store, running, RangeState.BUILD_FAILED, "update failed")

    assert kept.state is RangeState.BUILD_FAILED
    assert kept.error == "stopped"
    assert store.get(running.id).error == "stopped"


def test_a_stopped_run_starts_no_command(tmp_path: Path) -> None:
    started = tmp_path / "started"
    log = StoppedLog()

    with pytest.raises(CommandStopped):
        stream_command(["touch", str(started)], tmp_path, log)

    assert not started.exists()
    assert "stopped: touch was not started" in log.lines


def test_stopping_marks_only_the_running_logs(tmp_path: Path) -> None:
    folder = LogFolder(tmp_path)
    finished = folder.new_path("build")
    with FileLog().session(finished, "build", "lab"):
        pass
    running_log = FileLog()
    running = folder.new_path("update")
    running_log.open(running, "update", "lab")
    assert not running_log.stop_requested()

    stopped = folder.stop_running()

    assert stopped == [running.stem]
    assert running_log.stop_requested()
    assert not stop_marker(finished).exists()
    assert [info.id for info in folder.list()] == sorted([finished.stem, running.stem], reverse=True)


def test_the_range_stopper_marks_the_running_logs(home) -> None:
    range_id = uuid4()
    log = FileLog()
    path = LogFolder(home.range_logs_dir(range_id)).new_path("build")
    log.open(path, "build", "lab")

    DirectoryCommandStopper(home).stop(range_id)

    assert log.stop_requested()


def test_a_stopped_play_is_not_retried(home, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The play is killed, so it fails. The next attempt must not start."""
    count = tmp_path / "runs"
    log = FileLog()
    path = tmp_path / "logs" / "20261208T120000Z-build.log"
    log.open(path, "build", "lab")
    script = tmp_path / "ansible-playbook"
    script.write_text(
        "#!/bin/sh\n"
        f"n=0; [ -f {count} ] && n=$(cat {count}); n=$((n + 1)); echo $n > {count}\n"
        f"touch {stop_marker(path)}\n"
        "exit 2\n"
    )
    script.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setattr("attack_range_infrastructure.guests.time.sleep", lambda seconds: None)

    with pytest.raises(CommandStopped):
        AnsibleGuestProvisioner(home, log=log)._ansible(tmp_path, "deploy", retry=False)

    assert count.read_text().strip() == "1"
