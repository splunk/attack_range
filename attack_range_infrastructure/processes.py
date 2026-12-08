"""Find and stop processes that belong to one range directory."""

import os
import signal
import subprocess
import time
from pathlib import Path
from uuid import UUID

from attack_range_infrastructure.logs import LogFolder
from attack_range_infrastructure.storage.home import AttackRangeHome


def stop_commands(directory: Path) -> None:
    """Stop processes whose cwd or command line is inside `directory`.

    Descendants are stopped too. The current process and its parents are left
    running, so a destroy command can stop a build without stopping itself.
    """
    root = directory.resolve()
    if not root.is_dir():
        return
    table = _process_table()
    protected = _ancestors(table)
    roots = {pid for pid in _pids(root) if pid not in protected and pid > 1}
    pids = {pid for pid in _descendants(roots, table) if pid not in protected and pid > 1}
    _signal(pids, signal.SIGTERM)
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and _alive(pids):
        time.sleep(0.1)
    _signal({pid for pid in pids if _alive({pid})}, signal.SIGKILL)


class DirectoryCommandStopper:
    """Stops commands running inside a range's home directory.

    The running command logs are marked first, so the build, update, or share that owns
    them does not retry the killed process or start the next one.
    """

    def __init__(self, home: AttackRangeHome) -> None:
        self._home = home

    def stop(self, range_id: UUID) -> None:
        LogFolder(self._home.range_logs_dir(range_id)).stop_running()
        stop_commands(self._home.range_dir(range_id))


def _process_table() -> dict[int, int]:
    """Return pid to parent pid for every visible process."""
    completed = subprocess.run(
        ["ps", "-ax", "-o", "pid=,ppid="],
        capture_output=True,
        text=True,
        check=False,
    )
    table: dict[int, int] = {}
    for line in completed.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 2:
            table[int(parts[0])] = int(parts[1])
    return table


def _ancestors(table: dict[int, int]) -> set[int]:
    """The current process and the parents above it."""
    found = {os.getpid()}
    pid = os.getpid()
    while pid > 1:
        parent = table.get(pid)
        if parent is None or parent in found:
            break
        found.add(parent)
        pid = parent
    return found


def _descendants(roots: set[int], table: dict[int, int]) -> set[int]:
    children: dict[int, list[int]] = {}
    for pid, parent in table.items():
        children.setdefault(parent, []).append(pid)
    found = set(roots)
    pending = list(roots)
    while pending:
        parent = pending.pop()
        for child in children.get(parent, []):
            if child not in found:
                found.add(child)
                pending.append(child)
    return found


def _pids(root: Path) -> set[int]:
    needle = str(root)
    found: set[int] = set()
    if Path("/proc").is_dir():
        found.update(_pids_from_proc(needle))
    else:
        found.update(_pids_from_ps(needle))
        found.update(_pids_from_lsof(needle))
    return found


def _pids_from_proc(needle: str) -> set[int]:
    found: set[int] = set()
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        pid = int(entry.name)
        try:
            cwd = os.readlink(entry / "cwd")
            command = (entry / "cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace")
        except OSError:
            continue
        if cwd == needle or cwd.startswith(needle + os.sep) or needle in command:
            found.add(pid)
    return found


def _pids_from_ps(needle: str) -> set[int]:
    completed = subprocess.run(
        ["ps", "-ax", "-o", "pid=,command="],
        capture_output=True,
        text=True,
        check=False,
    )
    found: set[int] = set()
    for line in completed.stdout.splitlines():
        pid_text, separator, command = line.strip().partition(" ")
        if separator and needle in command:
            found.add(int(pid_text))
    return found


def _pids_from_lsof(needle: str) -> set[int]:
    completed = subprocess.run(
        ["lsof", "-Fn", "-d", "cwd"],
        capture_output=True,
        text=True,
        check=False,
    )
    found: set[int] = set()
    pid: int | None = None
    for line in completed.stdout.splitlines():
        if line.startswith("p"):
            pid = int(line[1:])
        elif line.startswith("n") and pid is not None:
            path = line[1:]
            if path == needle or path.startswith(needle + os.sep):
                found.add(pid)
    return found


def _signal(pids: set[int], sig: int) -> None:
    for pid in pids:
        try:
            os.kill(pid, sig)
        except ProcessLookupError:
            continue


def _alive(pids: set[int]) -> bool:
    for pid in pids:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            continue
        else:
            return True
    return False
