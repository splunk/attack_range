"""Ansible configuration written for each range play."""

from pathlib import Path


def ansible_cfg(roles_path: Path, collections_path: Path | None = None) -> str:
    """Return ansible.cfg for one play.

    Each task opens its own SSH connection and does not allocate a TTY. A shared
    ControlMaster with a forced TTY stays open after the remote command exits, so
    Ansible never sees the task finish.

    ServerAlive probes the session while a task runs. A peer that stops answering
    fails the task instead of leaving the play waiting on a dead connection.
    """
    lines = [
        "[defaults]",
        "host_key_checking = False",
        "timeout = 30",
        "retry_files_enabled = False",
        "interpreter_python = auto_silent",
        f"roles_path = {roles_path}",
    ]
    if collections_path is not None:
        lines.append(f"collections_path = {collections_path}")
    lines.extend([
        "",
        "[ssh_connection]",
        "pipelining = True",
        "usetty = False",
        "ssh_args = -C -o ControlMaster=no -o ControlPersist=no "
        "-o ServerAliveInterval=30 -o ServerAliveCountMax=3",
    ])
    return "\n".join(lines) + "\n"
