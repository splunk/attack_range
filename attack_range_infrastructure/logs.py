"""Command logs written live to the home folder so the CLI user and the web console can follow them.

Each command writes one plain-text file. Every line starts with a UTC timestamp. The first
line names the command, and the last line, once it ends, says how it ended:

    2026-12-03T10:00:01Z === attack-range build ar (2f1c...) started ===
    2026-12-03T10:00:02Z terraform init ...
    2026-12-03T10:14:40Z === attack-range build finished: built ===

A log without the closing line is still running, or its process was killed.

`stop` leaves an empty `<log>.stop` file next to each log that is still running. The command
writing that log starts no further terraform or ansible process.
"""

import re
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import IO, Iterator, Optional

from attack_range.application.provisioner import NullProvisionLog, ProvisionLog

_STAMP = "%Y-%m-%dT%H:%M:%SZ"
_FILE_STAMP = "%Y%m%dT%H%M%SZ"
_SUBJECT = re.compile(r"[^A-Za-z0-9._-]+")
LOG_ID = re.compile(r"^\d{8}T\d{6}Z-[a-z]+(?:-[A-Za-z0-9._-]+)?(?:-\d+)?$")
_OPENING = re.compile(r"^(\S+) === attack-range (\w+) (.*) started ===$")
_CLOSING = re.compile(r"^\S+ === attack-range \w+ finished: ([^:]+?)(?:: (.*))? ===$")
_BUFFER_LIMIT = 5000
READ_LIMIT = 256 * 1024


class FileLog(ProvisionLog):
    """Forwards every line to `inner` and, while a command log is open, appends it to that file.

    Lines that arrive before `open` are kept and written first, so output from before the
    range id was known is not lost. Lines can come from several threads.
    """

    def __init__(self, inner: Optional[ProvisionLog] = None) -> None:
        self._inner = inner or NullProvisionLog()
        self._lock = threading.Lock()
        self._file: Optional[IO[str]] = None
        self._action = ""
        self._pending: list[str] = []
        self.path: Optional[Path] = None

    def line(self, text: str) -> None:
        self._inner.line(text)
        stamped = f"{_now()} {text}"
        with self._lock:
            if self._file is not None:
                self._write(stamped)
            elif len(self._pending) < _BUFFER_LIMIT:
                self._pending.append(stamped)

    def open(self, path: Path, action: str, subject: str) -> None:
        """Start the file at `path`. Any log already open is closed first."""
        self.close("abandoned")
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            self._file = path.open("a", encoding="utf-8")
            self._action = action
            self.path = path
            self._write(f"{_now()} === attack-range {action} {subject} started ===")
            for stamped in self._pending:
                self._write(stamped)
            self._pending.clear()
        self._inner.line(f"log: {path}")

    def stop_requested(self) -> bool:
        path = self.path
        return path is not None and stop_marker(path).exists()

    def close(self, status: str, error: Optional[str] = None) -> None:
        """Write the closing line and stop writing to the file."""
        with self._lock:
            if self._file is None:
                return
            detail = f": {_one_line(error)}" if error else ""
            self._write(f"{_now()} === attack-range {self._action} finished: {status}{detail} ===")
            self._file.close()
            self._file = None

    @contextmanager
    def session(self, path: Path, action: str, subject: str) -> Iterator["LogSession"]:
        """Open the log for one command and close it with the outcome the caller sets.

        An exception closes it as `interrupted` and is raised again.
        """
        self.open(path, action, subject)
        outcome = LogSession()
        try:
            yield outcome
        except BaseException as error:
            self.close("interrupted", str(error) or type(error).__name__)
            raise
        self.close(outcome.status, outcome.error)

    def _write(self, stamped: str) -> None:
        assert self._file is not None
        try:
            self._file.write(stamped + "\n")
            self._file.flush()
        except (OSError, ValueError):
            return


@dataclass
class LogSession:
    """How a logged command ended. The caller sets it before leaving `FileLog.session`."""

    status: str = "finished"
    error: Optional[str] = None


@dataclass(frozen=True)
class LogInfo:
    """One command log in a folder."""

    id: str
    action: str
    subject: str
    started_at: str
    finished: bool
    status: Optional[str]
    error: Optional[str]
    size: int


@dataclass(frozen=True)
class LogChunk:
    """Part of a log file from a byte offset. `offset` is where the next read starts."""

    id: str
    text: str
    offset: int
    size: int
    finished: bool
    status: Optional[str]
    error: Optional[str]


def stop_marker(path: Path) -> Path:
    """The file that tells the command writing the log at `path` to stop."""
    return path.with_name(path.name + ".stop")


class LogNotFound(LookupError):
    """Raised for a log id that is malformed or not in the folder."""


class LogFolder:
    """The command logs in one directory, named `<UTC time>-<action>[-<subject>].log`."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory

    def new_path(self, action: str, subject: str = "") -> Path:
        """A path for a log that starts now. It does not exist yet."""
        cleaned = _SUBJECT.sub("-", subject).strip("-.")[:60]
        stem = f"{datetime.now(UTC).strftime(_FILE_STAMP)}-{action}" + (f"-{cleaned}" if cleaned else "")
        path = self.directory / f"{stem}.log"
        counter = 2
        while path.exists():
            path = self.directory / f"{stem}-{counter}.log"
            counter += 1
        return path

    def list(self) -> list[LogInfo]:
        """Logs newest first."""
        if not self.directory.is_dir():
            return []
        infos = [self._info(path) for path in self.directory.glob("*.log") if LOG_ID.match(path.stem)]
        return sorted(infos, key=lambda info: info.id, reverse=True)

    def stop_running(self) -> "list[str]":
        """Mark every log that has no closing line as stopped. Returns their ids."""
        stopped: list[str] = []
        for info in self.list():
            if info.finished:
                continue
            try:
                stop_marker(self.directory / f"{info.id}.log").touch()
            except OSError:
                continue
            stopped.append(info.id)
        return stopped

    def read(self, log_id: str, offset: int = 0, limit: int = READ_LIMIT) -> LogChunk:
        """Text from byte `offset`, at most `limit` bytes, ending on a whole line when it can."""
        path = self._path(log_id)
        size = path.stat().st_size
        offset = min(max(offset, 0), size)
        with path.open("rb") as handle:
            handle.seek(offset)
            data = handle.read(limit)
        if offset + len(data) < size and b"\n" in data:
            data = data[: data.rindex(b"\n") + 1]
        finished, status, error = _closing(path)
        return LogChunk(
            id=log_id,
            text=data.decode("utf-8", errors="replace"),
            offset=offset + len(data),
            size=size,
            finished=finished,
            status=status,
            error=error,
        )

    def _path(self, log_id: str) -> Path:
        if not LOG_ID.match(log_id):
            raise LogNotFound(f"no log '{log_id}'")
        path = self.directory / f"{log_id}.log"
        if not path.is_file():
            raise LogNotFound(f"no log '{log_id}'")
        return path

    def _info(self, path: Path) -> LogInfo:
        action, subject, started = "", "", ""
        try:
            with path.open("r", encoding="utf-8", errors="replace") as handle:
                opening = _OPENING.match(handle.readline().rstrip("\n"))
        except OSError:
            opening = None
        if opening is not None:
            started, action, subject = opening.groups()
        else:
            parts = path.stem.split("-", 2)
            action = parts[1] if len(parts) > 1 else ""
        finished, status, error = _closing(path)
        return LogInfo(
            id=path.stem,
            action=action,
            subject=subject,
            started_at=started,
            finished=finished,
            status=status,
            error=error,
            size=path.stat().st_size,
        )


def _closing(path: Path) -> tuple[bool, Optional[str], Optional[str]]:
    """Whether the log has its closing line, and the status and error on it."""
    try:
        with path.open("rb") as handle:
            handle.seek(0, 2)
            size = handle.tell()
            handle.seek(max(0, size - 4096))
            tail = handle.read().decode("utf-8", errors="replace")
    except OSError:
        return False, None, None
    lines = tail.rstrip("\n").split("\n")
    closing = _CLOSING.match(lines[-1]) if lines else None
    if closing is None:
        return False, None, None
    return True, closing.group(1), closing.group(2)


def _now() -> str:
    return datetime.now(UTC).strftime(_STAMP)


def _one_line(text: str) -> str:
    return " ".join(text.split())
