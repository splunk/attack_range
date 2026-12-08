"""Ansible callback that records how each role of a server play ended.

attack-range enables it in the ansible.cfg of server plays. When the playbook ends it writes
`<ATTACK_RANGE_RESULTS_DIR>/<host>.json` for every host that ran a task. The roles are listed
in play order. Tasks of roles a role includes, or depends on, count for the role the play declares.

A failure that a block rescued, or that `ignore_errors` allowed, does not fail its role.
"""

from __future__ import annotations

import json
import os
from typing import Any

from ansible.plugins.callback import CallbackBase

DOCUMENTATION = """
    name: attack_range_results
    type: aggregate
    short_description: Write the result of each role, per host, for attack-range
    description:
      - Writes one JSON file per host to the folder named by ATTACK_RANGE_RESULTS_DIR.
    requirements:
      - ATTACK_RANGE_RESULTS_DIR is set in the environment
"""

RESULTS_ENV = "ATTACK_RANGE_RESULTS_DIR"
_MAX_MESSAGE = 2000


class CallbackModule(CallbackBase):
    CALLBACK_VERSION = 2.0
    CALLBACK_TYPE = "aggregate"
    CALLBACK_NAME = "attack_range_results"
    CALLBACK_NEEDS_ENABLED = True

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._directory = os.environ.get(RESULTS_ENV) or None
        self._role_index: dict[int, int] = {}
        self._role_names: list[str] = []
        self._hosts: dict[str, dict[str, Any]] = {}

    def v2_playbook_on_play_start(self, play: Any) -> None:
        self._role_index = {}
        self._role_names = []
        for index, role in enumerate(play.get_roles()):
            self._role_index.setdefault(id(role), index)
            self._role_names.append(role.get_name())

    def v2_runner_on_ok(self, result: Any) -> None:
        changed = bool(_result(result).get("changed"))
        self._count(result, "changed" if changed else "ok")

    def v2_runner_on_skipped(self, result: Any) -> None:
        self._count(result, "skipped")

    def v2_runner_on_failed(self, result: Any, ignore_errors: bool = False) -> None:
        if ignore_errors:
            self._count(result, "ok")
            return
        self._count(result, "failed", failure=True)

    def v2_runner_on_unreachable(self, result: Any) -> None:
        self._count(result, "failed", failure=True)

    def v2_playbook_on_stats(self, stats: Any) -> None:
        if self._directory is None:
            return
        os.makedirs(self._directory, exist_ok=True)
        for host, entry in self._hosts.items():
            summary = stats.summarize(host)
            failed = summary.get("failures", 0) > 0 or summary.get("unreachable", 0) > 0
            roles = []
            for index, role in enumerate(entry["roles"]):
                failing = failed and entry.get("failed_role") == index
                if failing:
                    status = "failed"
                elif role["started"]:
                    status = "succeeded"
                else:
                    status = "not_run"
                roles.append({
                    "role": role["role"],
                    "status": status,
                    "ok": role["ok"],
                    "changed": role["changed"],
                    "failed": role["failed"] if failing else 0,
                    "skipped": role["skipped"],
                    "error": entry.get("error") if failing else None,
                    "failed_task": entry.get("failed_task") if failing else None,
                })
            document = {
                "host": host,
                "failed": failed,
                "error": entry.get("error") if failed else None,
                "failed_task": entry.get("failed_task") if failed else None,
                "roles": roles,
            }
            path = os.path.join(self._directory, f"{host}.json")
            partial = f"{path}.tmp"
            with open(partial, "w", encoding="utf-8") as handle:
                json.dump(document, handle)
            os.replace(partial, path)

    def _entry(self, host: str) -> dict[str, Any]:
        entry = self._hosts.get(host)
        if entry is None:
            entry = {
                "roles": [
                    {"role": name, "started": False, "ok": 0, "changed": 0, "failed": 0, "skipped": 0}
                    for name in self._role_names
                ],
            }
            self._hosts[host] = entry
        return entry

    def _count(self, result: Any, outcome: str, failure: bool = False) -> None:
        host = _host(result).get_name()
        task = _task(result)
        entry = self._entry(host)
        index = self._declared_role(task)
        if index is not None and index < len(entry["roles"]):
            role = entry["roles"][index]
            role["started"] = True
            role[outcome] += 1
        if failure:
            # The last failure decides. An earlier one was rescued, or the play would have stopped there.
            entry["failed_role"] = index
            entry["failed_task"] = task.get_name()
            entry["error"] = _message(_result(result))

    def _declared_role(self, task: Any) -> int | None:
        """Index of the play role the task belongs to, walking out of included and dependent roles."""
        index = None
        node = task
        for _ in range(256):
            if node is None:
                break
            candidates = [getattr(node, "_role", None), *(getattr(node, "_dep_chain", None) or [])]
            for role in candidates:
                if role is not None and id(role) in self._role_index:
                    index = self._role_index[id(role)]
            node = getattr(node, "_parent", None)
        return index


def _host(result: Any) -> Any:
    return getattr(result, "host", None) or result._host


def _task(result: Any) -> Any:
    return getattr(result, "task", None) or result._task


def _result(result: Any) -> dict[str, Any]:
    data = getattr(result, "result", None)
    if not isinstance(data, dict):
        data = result._result
    return data if isinstance(data, dict) else {}


def _message(data: dict[str, Any]) -> str:
    """The reason a task failed, preferring the failed loop item over the loop summary."""
    items = data.get("results")
    if isinstance(items, list):
        for item in items:
            if isinstance(item, dict) and (item.get("failed") or item.get("unreachable")):
                return _message(item)
    parts = []
    for key in ("msg", "reason", "stderr"):
        value = data.get(key)
        if isinstance(value, str) and value.strip() and value.strip() not in parts:
            parts.append(value.strip())
    if not parts:
        for key in ("stdout", "exception"):
            value = data.get(key)
            if isinstance(value, str) and value.strip():
                parts.append(value.strip())
                break
    message = "\n".join(parts) or "task failed"
    return message[-_MAX_MESSAGE:]
