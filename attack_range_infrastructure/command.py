"""Run a command and send each line of its output to the provision log."""

import codecs
import os
import signal
import subprocess
import sys
from pathlib import Path
from typing import Optional

from attack_range.application.provisioner import CommandStopped, ProvisionLog


def stream_command(
    command: list[str],
    directory: Path,
    log: ProvisionLog,
    environment: Optional[dict[str, str]] = None,
) -> subprocess.CompletedProcess[str]:
    """Merge stdout and stderr and show each line as it arrives.

    A command that prints nothing keeps running until it exits. Output is read
    in pieces, so a long line cannot fill the pipe while the reader waits for
    a newline.

    Raises `CommandStopped` without starting the command once the run was stopped, so
    retries and later steps of a stopped build do not run.
    """
    if stop_requested(log):
        log.line(f"stopped: {command[0]} was not started")
        raise CommandStopped("stopped")
    pieces: list[str] = []
    decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
    with subprocess.Popen(
        [_program(command[0]), *command[1:]],
        cwd=directory,
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        bufsize=0,
        start_new_session=True,
    ) as process:
        assert process.stdout is not None
        pending = ""
        returncode = 1
        try:
            while True:
                chunk = process.stdout.read(4096)
                if not chunk:
                    break
                text = decoder.decode(chunk)
                pieces.append(text)
                pending = _emit(log, pending + text)
            tail = decoder.decode(b"", final=True)
            if tail:
                pieces.append(tail)
                pending += tail
            if pending:
                log.line(pending)
            returncode = process.wait()
        finally:
            if process.poll() is None:
                _stop(process)
                returncode = process.wait()
    return subprocess.CompletedProcess(command, returncode, "".join(pieces), "")


def _program(name: str) -> str:
    """Prefer the program installed next to this interpreter, such as ansible-playbook in the uv venv.

    A bare name is otherwise looked up on PATH, where a shim (pyenv, asdf) or another
    install can come first and run with a different Python.
    """
    if os.sep in name:
        return name
    candidate = Path(sys.executable).parent / name
    return str(candidate) if candidate.is_file() and os.access(candidate, os.X_OK) else name


def stop_requested(log: ProvisionLog) -> bool:
    """Whether the run `log` belongs to was stopped. A log without the check never is."""
    check = getattr(log, "stop_requested", None)
    return bool(check()) if callable(check) else False


def _emit(log: ProvisionLog, pending: str) -> str:
    """Log every complete line and return the unfinished tail."""
    pending = pending.replace("\r\n", "\n").replace("\r", "\n")
    if "\n" not in pending:
        return pending
    *lines, pending = pending.split("\n")
    for line in lines:
        log.line(line)
    return pending


def _stop(process: subprocess.Popen[str]) -> None:
    """Stop the command and the children it started."""
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            return
        process.wait()
