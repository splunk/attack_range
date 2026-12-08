"""`provisioning.yaml`: the last provisioning run of each server of a range.

Each run replaces the entries of the servers it provisions and keeps the others, so the file
always shows the latest state of every server that was ever provisioned.
"""

import json
import threading
from dataclasses import asdict, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Optional, Sequence

import yaml

from attack_range.application.provisioner import ProvisionerError
from attack_range.application.provisioning_results import RoleResult, ServerProvisioning

_MAX_ERROR = 4000
_LOCKS: dict[Path, threading.Lock] = {}
_LOCKS_GUARD = threading.Lock()


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def short_error(text: str) -> str:
    """Keep the end of a long message: Ansible prints the failing task last."""
    text = text.strip()
    if len(text) <= _MAX_ERROR:
        return text
    return "…" + text[-_MAX_ERROR:]


class ProvisioningRecord:
    """Reads and updates `provisioning.yaml`. Servers provisioned together update it from several threads."""

    def __init__(self, path: Path) -> None:
        self.path = path
        with _LOCKS_GUARD:
            self._lock = _LOCKS.setdefault(path.resolve(), threading.Lock())

    def load(self) -> dict[str, ServerProvisioning]:
        with self._lock:
            return self._read()

    def put(self, *entries: ServerProvisioning) -> None:
        with self._lock:
            current = self._read()
            for entry in entries:
                current[entry.server] = entry
            self._write(current)

    def change(self, server: str, **fields: Any) -> None:
        """Change fields of one stored entry. A server without an entry is left alone."""
        with self._lock:
            current = self._read()
            if server not in current:
                return
            current[server] = replace(current[server], **fields)
            self._write(current)

    def _read(self) -> dict[str, ServerProvisioning]:
        if not self.path.is_file():
            return {}
        try:
            data = yaml.safe_load(self.path.read_text()) or {}
            servers = data.get("servers") or {}
            return {str(name): _entry(str(name), value) for name, value in servers.items()}
        except (yaml.YAMLError, AttributeError, KeyError, TypeError, ValueError) as error:
            raise ProvisionerError(f"cannot read the provisioning results in {self.path}: {error}") from error

    def _write(self, entries: dict[str, ServerProvisioning]) -> None:
        data = {"servers": {name: _document(entry) for name, entry in entries.items()}}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        partial = self.path.with_suffix(".yaml.tmp")
        partial.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True))
        partial.replace(self.path)


def roles_from_results(declared: Sequence[str], results: Optional[Path]) -> tuple[tuple[RoleResult, ...], Optional[str]]:
    """Role results from the JSON the callback wrote, in the order the server declares its roles.

    Returns the roles and the error of the play when a task outside any role failed, such as
    gathering facts. Without a results file every role is `not_run`.
    """
    data: dict[str, Any] = {}
    if results is not None and results.is_file():
        try:
            loaded = json.loads(results.read_text())
            data = loaded if isinstance(loaded, dict) else {}
        except (OSError, json.JSONDecodeError):
            data = {}
    reported = data.get("roles") if isinstance(data.get("roles"), list) else []
    roles = []
    for index, name in enumerate(declared):
        entry = reported[index] if index < len(reported) and isinstance(reported[index], dict) else {}
        roles.append(RoleResult(
            role=name,
            status=entry.get("status", "not_run") if entry.get("status") in ("succeeded", "failed", "not_run") else "not_run",
            ok=int(entry.get("ok", 0) or 0),
            changed=int(entry.get("changed", 0) or 0),
            failed=int(entry.get("failed", 0) or 0),
            skipped=int(entry.get("skipped", 0) or 0),
            error=entry.get("error") or None,
            failed_task=entry.get("failed_task") or None,
        ))
    error = None
    if data.get("failed") and not any(role.status == "failed" for role in roles):
        task = data.get("failed_task")
        message = data.get("error") or "the play failed"
        error = f"{task}: {message}" if task else str(message)
    return tuple(roles), error


def _entry(name: str, value: dict[str, Any]) -> ServerProvisioning:
    return ServerProvisioning(
        server=name,
        status=value["status"],
        started_at=str(value["started_at"]),
        finished_at=None if value.get("finished_at") is None else str(value["finished_at"]),
        attempts=int(value.get("attempts", 0)),
        roles=tuple(
            RoleResult(
                role=str(role["role"]),
                status=role["status"],
                ok=int(role.get("ok", 0)),
                changed=int(role.get("changed", 0)),
                failed=int(role.get("failed", 0)),
                skipped=int(role.get("skipped", 0)),
                error=role.get("error"),
                failed_task=role.get("failed_task"),
            )
            for role in value.get("roles") or []
        ),
        error=value.get("error"),
    )


def _document(entry: ServerProvisioning) -> dict[str, Any]:
    data = asdict(entry)
    data.pop("server")
    data["roles"] = [
        {key: value for key, value in role.items() if value is not None}
        for role in data["roles"]
    ]
    return data
