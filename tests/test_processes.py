import os
import signal
import subprocess
from pathlib import Path

from attack_range_infrastructure.processes import stop_commands


def test_stop_commands_stops_a_process_in_the_range_directory(tmp_path: Path) -> None:
    script = tmp_path / "sleep.sh"
    script.write_text("#!/bin/sh\nsleep 30\n")
    script.chmod(0o755)
    process = subprocess.Popen([str(script)], cwd=tmp_path, start_new_session=True)
    try:
        stop_commands(tmp_path)
        process.wait(timeout=6)
    finally:
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait(timeout=2)

    assert process.returncode is not None
    assert os.getpid() > 0
