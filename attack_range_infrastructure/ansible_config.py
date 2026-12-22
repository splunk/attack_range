"""Ansible configuration written for each range play."""

from pathlib import Path


RESULTS_CALLBACK = "attack_range_results"
CALLBACK_PLUGINS = Path(__file__).resolve().parent / "config" / "callback_plugins"
"""Folder of the callback that records the result of each role."""

DEFAULT_COLLECTIONS_PATHS = "~/.ansible/collections:/usr/share/ansible/collections"
"""Ansible's default collection search path, searched after a range's own collections."""


def ansible_cfg(
    roles_path: Path, collections_path: Path | None = None, *, record_results: bool = False
) -> str:
    """Return ansible.cfg for one play.

    `record_results` enables the callback that writes each host's role results to the
    folder in ATTACK_RANGE_RESULTS_DIR.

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
        # The setting replaces Ansible's default search path, so keep the defaults after the
        # range's own folder: the API image installs its collections in /usr/share/ansible.
        lines.append(f"collections_path = {collections_path}:{DEFAULT_COLLECTIONS_PATHS}")
    if record_results:
        lines.append(f"callback_plugins = {CALLBACK_PLUGINS}")
        lines.append(f"callbacks_enabled = {RESULTS_CALLBACK}")
    lines.extend([
        "",
        "[ssh_connection]",
        "pipelining = True",
        "usetty = False",
        "ssh_args = -C -o ControlMaster=no -o ControlPersist=no "
        "-o ServerAliveInterval=30 -o ServerAliveCountMax=3",
    ])
    return "\n".join(lines) + "\n"
