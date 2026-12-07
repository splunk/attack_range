"""Run a CLI or API command inside a live log file under the home folder."""

from pathlib import Path
from typing import Any, Callable, Optional
from uuid import UUID

from attack_range.domain.entities.range_record import RangeRecord
from attack_range_infrastructure.logs import FileLog, LogFolder
from cli.container import Container


def range_logs(container: Container, range_id: UUID) -> LogFolder:
    return LogFolder(container.home().range_logs_dir(range_id))


def image_logs(container: Container) -> LogFolder:
    return LogFolder(container.home().image_logs_dir)


def new_log(folder: LogFolder, action: str, subject: str = "") -> Path:
    """Reserve an empty log file, so its id can be returned before the command writes to it."""
    path = folder.new_path(action, subject)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch()
    return path


def run_range_command(
    container: Container, record: RangeRecord, action: str, work: Callable[[], None]
) -> Path:
    """Run `work` for one range with its output in `ranges/<id>/logs/`. Returns the log path."""
    path = new_log(range_logs(container, record.id), action)
    run_logged(container, path, action, f"{record.name} ({record.id})", work, container.output_boundary())
    return path


def run_logged(
    container: Container,
    path: Path,
    action: str,
    subject: str,
    work: Callable[[], None],
    boundary: Any,
) -> None:
    """Run `work` with its output in the log at `path`. `boundary` holds the presented result."""
    log = container.log()
    if not isinstance(log, FileLog):
        work()
        return
    with log.session(path, action, subject) as outcome:
        work()
        outcome.status, outcome.error = outcome_of(_presented(boundary))


def _presented(boundary: Any) -> Any:
    getter = getattr(boundary, "get_presented_value", None)
    if callable(getter):
        return getter()
    return getattr(boundary, "presented", None)


def outcome_of(presented: Optional[Any]) -> tuple[str, Optional[str]]:
    """Closing status for a presented result: the range state when there is one."""
    if presented is None:
        return "finished", None
    state = getattr(presented, "state", None)
    error = getattr(presented, "error", None)
    if state is not None:
        return str(state), error
    return ("succeeded" if presented.success else "failed"), error
