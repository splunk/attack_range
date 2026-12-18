import os
import threading
from pathlib import Path

import pytest

from attack_range.application.provisioner import NullProvisionLog, ProvisionerError
from attack_range_infrastructure.command import stream_command
from attack_range_infrastructure.guests import AnsibleGuestProvisioner


def _script(path: Path, body: str) -> Path:
    path.write_text(body)
    path.chmod(0o755)
    return path


def test_a_quiet_command_runs_until_it_finishes(tmp_path: Path) -> None:
    script = _script(tmp_path / "slow", "#!/bin/sh\nsleep 0.4\necho finished\n")

    result = stream_command([str(script)], tmp_path, NullProvisionLog())

    assert result.returncode == 0
    assert "finished" in result.stdout


def test_a_long_line_does_not_stall_the_reader(tmp_path: Path) -> None:
    script = _script(
        tmp_path / "long",
        "#!/bin/sh\ni=0\nwhile [ \"$i\" -lt 70 ]; do printf '%01000d' 0; i=$((i + 1)); done\n",
    )
    finished: list = []

    def run() -> None:
        finished.append(stream_command([str(script)], tmp_path, NullProvisionLog()))

    worker = threading.Thread(target=run, daemon=True)
    worker.start()
    worker.join(5)

    assert not worker.is_alive()
    assert finished[0].returncode == 0
    assert len(finished[0].stdout) == 70000


def test_a_program_next_to_the_interpreter_beats_one_on_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A pyenv shim earlier on PATH must not replace ansible-playbook from the uv venv."""
    venv = tmp_path / "venv"
    shims = tmp_path / "shims"
    venv.mkdir()
    shims.mkdir()
    _script(venv / "tool", "#!/bin/sh\necho venv\n")
    _script(shims / "tool", "#!/bin/sh\necho shim\n")
    monkeypatch.setenv("PATH", f"{shims}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setattr("attack_range_infrastructure.command.sys.executable", str(venv / "python"))

    result = stream_command(["tool"], tmp_path, NullProvisionLog())

    assert result.stdout.strip() == "venv"


def test_a_failed_gateway_play_is_not_retried(
    home, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    count = tmp_path / "runs"
    _script(
        tmp_path / "ansible-playbook",
        "#!/bin/sh\n"
        f"n=0; [ -f {count} ] && n=$(cat {count}); n=$((n + 1)); echo $n > {count}\n"
        'echo "unreachable=0 failed=1"\n'
        "exit 2\n",
    )
    monkeypatch.setattr("attack_range_infrastructure.command.sys.executable", str(tmp_path / "python"))
    monkeypatch.setattr("attack_range_infrastructure.guests.time.sleep", lambda seconds: None)
    log = _Log()

    with pytest.raises(ProvisionerError, match="could not provision the wireguard gateway"):
        AnsibleGuestProvisioner(home, log=log)._ansible(tmp_path, "deploy", retry=False)

    assert count.read_text().strip() == "1"
    assert not any("retrying" in line for line in log.lines)


def test_an_unreachable_gateway_keeps_waiting_for_ssh(
    home, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    count = tmp_path / "runs"
    _script(
        tmp_path / "ansible-playbook",
        "#!/bin/sh\n"
        f"n=0; [ -f {count} ] && n=$(cat {count}); n=$((n + 1)); echo $n > {count}\n"
        '[ "$n" -ge 4 ] && exit 0\n'
        'echo "Failed to connect to the host via ssh"\n'
        "exit 3\n",
    )
    monkeypatch.setattr("attack_range_infrastructure.command.sys.executable", str(tmp_path / "python"))
    monkeypatch.setattr("attack_range_infrastructure.guests.time.sleep", lambda seconds: None)
    log = _Log()

    AnsibleGuestProvisioner(home, log=log)._ansible(tmp_path, "deploy", retry=True)

    assert count.read_text().strip() == "4"
    assert log.lines.count("wireguard gateway is not reachable yet, retrying") == 3
    assert not any("failed, retrying" in line for line in log.lines)


class _Log:
    def __init__(self) -> None:
        self.lines: list[str] = []

    def line(self, text: str) -> None:
        self.lines.append(text)
