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


def test_a_failed_gateway_play_is_tried_three_times(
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
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setattr("attack_range_infrastructure.guests.time.sleep", lambda seconds: None)
    log = _Log()

    with pytest.raises(ProvisionerError, match="could not provision the wireguard gateway"):
        AnsibleGuestProvisioner(home, log=log)._ansible(tmp_path, "deploy", retry=False)

    assert count.read_text().strip() == "3"
    assert "ansible-playbook wireguard deploy failed, retrying (2/3)" in log.lines
    assert "ansible-playbook wireguard deploy failed, retrying (3/3)" in log.lines


def test_a_gateway_play_stops_retrying_when_it_succeeds(
    home, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    count = tmp_path / "runs"
    _script(
        tmp_path / "ansible-playbook",
        "#!/bin/sh\n"
        f"n=0; [ -f {count} ] && n=$(cat {count}); n=$((n + 1)); echo $n > {count}\n"
        '[ "$n" -ge 2 ] && exit 0\n'
        "exit 2\n",
    )
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setattr("attack_range_infrastructure.guests.time.sleep", lambda seconds: None)

    AnsibleGuestProvisioner(home)._ansible(tmp_path, "deploy", retry=False)

    assert count.read_text().strip() == "2"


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
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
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
