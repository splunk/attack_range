"""Atomic Red Team runs against one server of a built range.

Each run is a folder under `ranges/<id>/simulations/<simulation id>/` that holds the play,
its inventory, the results the role wrote, and `simulation.json`, the record the API serves.
The run uses the `attack_range_atomic_red_team` role: the copy in this checkout when there is
one, otherwise the role cloned from the attack_range repository.
"""

import json
import os
import re
import shutil
import subprocess
import threading
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Optional
from uuid import UUID, uuid4

import yaml

from attack_range.application.cyber_range import CyberRange
from attack_range.application.provisioner import NullProvisionLog, ProvisionLog, ProvisionerError
from attack_range.domain.entities.server import AnsibleStep, Server
from attack_range_infrastructure.ansible_config import ansible_cfg
from attack_range_infrastructure.atomic_outcome import assess
from attack_range_infrastructure.command import stream_command
from attack_range_infrastructure.guests import _connection
from attack_range_infrastructure.keys import PRIVATE_KEY
from attack_range_infrastructure.storage.home import AttackRangeHome

ROLE = "attack_range_atomic_red_team"
LOCAL_ROLE = Path(__file__).resolve().parent.parent / "ansible_roles" / ROLE
ROLE_REPOSITORY = "https://github.com/splunk/attack_range"
ROLE_REVISION = "ar_v6"
ROLE_PATH = f"ansible_roles/{ROLE}"

TIMEOUT_SECONDS = 300
"""How long Invoke-AtomicTest lets the atomic test run before it stops it."""
DEFAULT_OWNER = "redcanaryco"
DEFAULT_BRANCH = "master"
REPOSITORY_NAME = "atomic-red-team"

RECORD = "simulation.json"
RESULTS = "results.json"
_ID = re.compile(r"^[0-9a-f]{32}$")
_TECHNIQUE = re.compile(r"^T\d{4}(?:\.\d{3})?$")
_OWNER = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")
_BRANCH = re.compile(r"^[A-Za-z0-9._-]{1,100}$")
_REPOSITORY_URL = re.compile(
    r"^(?:https?://)?(?:www\.)?github\.com/(?P<owner>[^/\s]+)/(?P<name>[^/\s]+?)(?:\.git)?/?$"
)
_ARG_NAME = re.compile(r"^[A-Za-z0-9_]{1,64}$")
_MAX_ARGS = 50
_MAX_ARG_VALUE = 4096
_MAX_OUTPUT = 256 * 1024
_CREATE_LOCK = threading.Lock()
"""Each API request has its own container, so the check for a running simulation is guarded here."""
_ERROR_LINE = re.compile(r"^(?:\S+ )?(?:fatal|failed): \[[^\]]+\].*$", re.MULTILINE)


class SimulationError(Exception):
    """A request that cannot run. `status` is the HTTP status the API answers with."""

    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


_MAX_GUIDS = 100


@dataclass(frozen=True)
class SimulationRequest:
    """One Atomic Red Team run: a technique, and the atomic tests of it to run.

    Without `guids` every atomic test of the technique runs.
    """

    server: str
    technique: str
    guids: tuple[str, ...] = ()
    repository_owner: str = DEFAULT_OWNER
    branch: str = DEFAULT_BRANCH
    input_args: dict[str, str] = field(default_factory=dict)

    @property
    def label(self) -> str:
        if not self.guids:
            return self.technique
        return f"{self.technique} ({len(self.guids)} {'test' if len(self.guids) == 1 else 'tests'})"


def technique_id(value: Optional[str]) -> str:
    """A MITRE ATT&CK technique id such as T1059 or T1059.003, in upper case."""
    technique = (value or "").strip().upper()
    if not technique:
        raise SimulationError("enter a MITRE ATT&CK technique id such as T1059.003")
    if not _TECHNIQUE.match(technique):
        raise SimulationError(f"'{technique}' is not a MITRE ATT&CK technique id such as T1059 or T1059.003")
    return technique


def atomics_source(repository: Optional[str], branch: Optional[str]) -> tuple[str, str]:
    """The GitHub owner and branch of the atomic-red-team repository to use."""
    branch = (branch or "").strip() or DEFAULT_BRANCH
    if not _BRANCH.match(branch):
        raise SimulationError(
            f"branch '{branch}' is not supported: use letters, digits, '.', '_', and '-' only. "
            "Install-AtomicsFolder cannot download a branch whose name has '/'"
        )
    return _repository_owner(repository), branch


def parse_request(
    server: str,
    technique: Optional[str],
    guids: Optional[list[str]],
    repository: Optional[str],
    branch: Optional[str],
    input_args: Optional[dict[str, Any]],
) -> SimulationRequest:
    """Check what the caller sent. A technique is required. `guids` choose some of its atomic tests."""
    server = server.strip()
    if not server:
        raise SimulationError("choose a server to run the simulation on")
    parsed_technique = technique_id(technique)
    parsed_guids: list[str] = []
    for raw in guids or []:
        text = str(raw).strip()
        try:
            guid = str(UUID(text))
        except ValueError as error:
            raise SimulationError(f"'{text}' is not an atomic test guid") from error
        if guid not in parsed_guids:
            parsed_guids.append(guid)
    if guids is not None and len(guids) > 0 and not parsed_guids:
        raise SimulationError("choose at least one atomic test")
    if len(parsed_guids) > _MAX_GUIDS:
        raise SimulationError(f"at most {_MAX_GUIDS} atomic tests can run at once")
    owner, branch_name = atomics_source(repository, branch)
    return SimulationRequest(
        server=server,
        technique=parsed_technique,
        guids=tuple(parsed_guids),
        repository_owner=owner,
        branch=branch_name,
        input_args=_input_args(input_args),
    )


def repository_url(owner: str) -> str:
    return f"https://github.com/{owner}/{REPOSITORY_NAME}"


def _repository_owner(repository: Optional[str]) -> str:
    """The GitHub owner of an atomic-red-team repository given as a URL, `owner/name`, or `owner`."""
    text = (repository or "").strip()
    if not text:
        return DEFAULT_OWNER
    match = _REPOSITORY_URL.match(text)
    if match is not None:
        owner, name = match.group("owner"), match.group("name")
    elif text.count("/") == 1:
        owner, name = text.split("/")
    elif "/" not in text:
        owner, name = text, REPOSITORY_NAME
    else:
        raise SimulationError(f"'{text}' is not a GitHub repository such as https://github.com/redcanaryco/atomic-red-team")
    if not _OWNER.match(owner):
        raise SimulationError(f"'{owner}' is not a GitHub user or organization")
    if name.lower() != REPOSITORY_NAME:
        raise SimulationError(
            f"the repository must be named {REPOSITORY_NAME}: Install-AtomicsFolder downloads "
            f"https://github.com/<owner>/{REPOSITORY_NAME}. '{name}' cannot be installed"
        )
    return owner


def _input_args(values: Optional[dict[str, Any]]) -> dict[str, str]:
    if not values:
        return {}
    if not isinstance(values, dict):
        raise SimulationError("input arguments must be a mapping of names to values")
    if len(values) > _MAX_ARGS:
        raise SimulationError(f"at most {_MAX_ARGS} input arguments are supported")
    parsed: dict[str, str] = {}
    for name, value in values.items():
        key = str(name).strip()
        if not _ARG_NAME.match(key):
            raise SimulationError(f"input argument '{key}' must use letters, digits, and '_' only")
        if value is None or isinstance(value, (dict, list)):
            raise SimulationError(f"input argument '{key}' needs a text value")
        text = str(value).lower() if isinstance(value, bool) else str(value)
        if len(text) > _MAX_ARG_VALUE:
            raise SimulationError(f"input argument '{key}' is longer than {_MAX_ARG_VALUE} characters")
        parsed[key] = text
    return parsed


def target_refusal(cyber_range: CyberRange, outputs: dict[str, Any], name: str) -> Optional[str]:
    """Why the simulation cannot run on server `name`, or None."""
    server = next((server for server in cyber_range.servers if server.metadata.name == name), None)
    if server is None:
        return f"server '{name}' is not in the range"
    if any(isinstance(step, AnsibleStep) and step.connection == "local" for step in server.spec.provisioning):
        return f"server '{name}' is provisioned from the controller and cannot run Atomic Red Team"
    if _address(outputs, name) is None:
        return f"server '{name}' has no address yet"
    return None


def _address(outputs: dict[str, Any], name: str) -> Optional[str]:
    published = outputs.get("servers")
    entry = published.get(name) if isinstance(published, dict) else None
    private_ip = entry.get("private_ip") if isinstance(entry, dict) else None
    return private_ip if isinstance(private_ip, str) and private_ip else None


class AtomicSimulations:
    """Stores simulation records and runs the Atomic Red Team role for them."""

    def __init__(self, home: AttackRangeHome, log: Optional[ProvisionLog] = None) -> None:
        self.home = home
        self.log = log or NullProvisionLog()

    def directory(self, range_id: UUID) -> Path:
        return self.home.range_dir(range_id) / "simulations"

    def create(self, range_id: UUID, request: SimulationRequest, log_id: str) -> dict[str, Any]:
        """Store a new run as `running`. Refused while the server runs another simulation."""
        with _CREATE_LOCK:
            if any(entry["server"] == request.server and entry["status"] == "running" for entry in self.list(range_id)):
                raise SimulationError(f"a simulation is already running on '{request.server}'", 409)
            simulation_id = uuid4().hex
            record: dict[str, Any] = {
                "id": simulation_id,
                "range_id": str(range_id),
                "server": request.server,
                "technique": request.technique,
                "guids": list(request.guids),
                "repository": repository_url(request.repository_owner),
                "repository_owner": request.repository_owner,
                "branch": request.branch,
                "input_args": dict(request.input_args),
                "timeout_seconds": TIMEOUT_SECONDS,
                "status": "running",
                "error": None,
                "created_at": _now(),
                "finished_at": None,
                "log_id": log_id,
                "pid": os.getpid(),
                "summary": None,
                "results": [],
            }
            folder = self.directory(range_id) / simulation_id
            folder.mkdir(parents=True, exist_ok=False)
            folder.chmod(0o700)
            self._save(folder, record)
            return _public(record)

    def list(self, range_id: UUID) -> list[dict[str, Any]]:
        """Every run of the range, newest first, without the output of each atomic."""
        directory = self.directory(range_id)
        if not directory.is_dir():
            return []
        records = []
        for folder in directory.iterdir():
            if not _ID.match(folder.name):
                continue
            record = self._load(folder)
            if record is not None:
                records.append(_brief(record))
        return sorted(records, key=lambda entry: entry["created_at"], reverse=True)

    def get(self, range_id: UUID, simulation_id: str) -> dict[str, Any]:
        folder = self._folder(range_id, simulation_id)
        record = self._load(folder)
        if record is None:
            raise SimulationError(f"no simulation '{simulation_id}'", 404)
        return _public(record)

    def run(self, cyber_range: CyberRange, outputs: dict[str, Any], simulation_id: str) -> dict[str, Any]:
        """Run the role for a stored request and store how it ended. Returns the record."""
        if cyber_range.id is None:
            raise ProvisionerError(f"cyber range '{cyber_range.name}' has no id")
        folder = self._folder(cyber_range.id, simulation_id)
        record = self._load(folder)
        if record is None:
            raise SimulationError(f"no simulation '{simulation_id}'", 404)
        try:
            completed = self._play(cyber_range, outputs, folder, record)
        except BaseException as error:
            self._finish(folder, record, None, str(error) or type(error).__name__)
            raise
        return self._finish(folder, record, completed, None)

    def _play(
        self, cyber_range: CyberRange, outputs: dict[str, Any], folder: Path, record: dict[str, Any]
    ) -> subprocess.CompletedProcess[str]:
        assert cyber_range.id is not None
        server = next((server for server in cyber_range.servers if server.metadata.name == record["server"]), None)
        refusal = target_refusal(cyber_range, outputs, record["server"])
        if server is None or refusal is not None:
            raise ProvisionerError(refusal or f"server '{record['server']}' is not in the range")
        address = _address(outputs, record["server"])
        assert address is not None
        key = self.home.keys_dir(cyber_range.id) / PRIVATE_KEY
        self._install_role(folder)
        _write_play(folder, server, address, key, record)
        environment = os.environ.copy()
        environment.update({"ANSIBLE_NOCOLOR": "1", "ANSIBLE_FORCE_COLOR": "0", "PYTHONUNBUFFERED": "1"})
        label = record["technique"] + (f" ({len(record['guids'])} tests)" if record.get("guids") else "")
        self.log.line(f"atomic red team {label} on {record['server']} ({record['repository']}@{record['branch']})")
        try:
            return stream_command(
                ["ansible-playbook", "-i", "inventory.yml", "simulate.yml"], folder, self.log, environment
            )
        except FileNotFoundError as error:
            raise ProvisionerError("ansible-playbook is required to run a simulation") from error

    def _install_role(self, folder: Path) -> None:
        """Link the role from this checkout, or clone it when attack-range runs from a package."""
        roles = folder / "roles"
        roles.mkdir(exist_ok=True)
        source = LOCAL_ROLE
        if not (source / "tasks" / "main.yml").is_file():
            checkout = folder / "src"
            if checkout.exists():
                shutil.rmtree(checkout)
            completed = stream_command(
                ["git", "clone", "--depth", "1", "--branch", ROLE_REVISION, ROLE_REPOSITORY, str(checkout)],
                folder,
                self.log,
            )
            if completed.returncode != 0:
                raise ProvisionerError(f"could not clone the {ROLE} role from {ROLE_REPOSITORY}")
            source = checkout / ROLE_PATH
        (roles / ROLE).symlink_to(source.resolve(), target_is_directory=True)

    def _finish(
        self,
        folder: Path,
        record: dict[str, Any],
        completed: Optional[subprocess.CompletedProcess[str]],
        error: Optional[str],
    ) -> dict[str, Any]:
        results = _read_results(folder / RESULTS)
        record["results"] = results
        record["summary"] = _summary(results)
        record["finished_at"] = _now()
        if error is None and completed is not None and completed.returncode != 0:
            error = _play_error(completed.stdout) or f"ansible-playbook exited with code {completed.returncode}"
        if error is None and not results:
            error = "the role reported no atomic test results"
        if error is None:
            failed = [result for result in results if not result.get("success")]
            if failed:
                error = _result_error(failed)
        record["status"] = "failed" if error else "succeeded"
        record["error"] = error
        self._save(folder, record)
        return _public(record)

    def _folder(self, range_id: UUID, simulation_id: str) -> Path:
        if not _ID.match(simulation_id):
            raise SimulationError(f"no simulation '{simulation_id}'", 404)
        return self.directory(range_id) / simulation_id

    def _load(self, folder: Path) -> Optional[dict[str, Any]]:
        try:
            record = json.loads((folder / RECORD).read_text())
        except (OSError, json.JSONDecodeError):
            return None
        if not isinstance(record, dict):
            return None
        if record.get("status") == "running" and not _alive(record.get("pid")):
            record["status"] = "interrupted"
            record["error"] = record.get("error") or "the API stopped before the simulation finished"
        return record

    @staticmethod
    def _save(folder: Path, record: dict[str, Any]) -> None:
        path = folder / RECORD
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(record, indent=2))
        temporary.chmod(0o600)
        temporary.replace(path)


def _write_play(folder: Path, server: Server, address: str, key: Path, record: dict[str, Any]) -> None:
    """Write the inventory and play that run the role once against the server."""
    host = _connection(server, address, key)
    for step in server.spec.provisioning:
        if isinstance(step, AnsibleStep) and "ansible_python_interpreter" in step.vars:
            host["ansible_python_interpreter"] = step.vars["ansible_python_interpreter"]
    role: dict[str, Any] = {
        "role": ROLE,
        "ar_atomic_red_team_repo_owner": record["repository_owner"],
        "ar_atomic_red_team_branch": record["branch"],
        "ar_atomic_red_team_input_args": record["input_args"],
        "ar_atomic_red_team_timeout_seconds": record["timeout_seconds"],
        "ar_atomic_red_team_results_path": str(folder / RESULTS),
    }
    if record.get("guids"):
        role["ar_atomic_red_team_atomics"] = [{"technique": record["technique"], "guid": guid} for guid in record["guids"]]
    else:
        role["ar_atomic_red_team_techniques"] = [record["technique"]]
    name = server.metadata.name
    inventory = {"all": {"hosts": {name: host}}}
    play = [{"hosts": name, "gather_facts": True, "roles": [role]}]
    (folder / "ansible.cfg").write_text(ansible_cfg(folder / "roles"))
    for filename, content in (("inventory.yml", inventory), ("simulate.yml", play)):
        path = folder / filename
        path.write_text(yaml.safe_dump(content, sort_keys=False))
        path.chmod(0o600)


def _read_results(path: Path) -> list[dict[str, Any]]:
    """The atomics the role ran, with their output trimmed to a size a browser shows well."""
    try:
        data = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return []
    results = data.get("results") if isinstance(data, dict) else None
    if not isinstance(results, list):
        return []
    cleaned = []
    for result in results:
        if not isinstance(result, dict):
            continue
        entry = {key: value for key, value in result.items() if key not in ("stdout_lines", "stderr_lines")}
        for key in ("technique", "guid", "started_at", "finished_at", "duration", "error"):
            entry[key] = _text(entry.get(key))
        for key in ("stdout", "stderr"):
            entry[key] = _trim(entry.get(key))
        for key in ("success", "failed", "timed_out"):
            entry[key] = _flag(entry.get(key))
        entry["return_code"] = _number(entry.get("return_code"))
        for phase in ("prereqs", "cleanup"):
            step = entry.get(phase)
            entry[phase] = None if not isinstance(step, dict) else {
                "return_code": _number(step.get("return_code")),
                "stdout": _trim(step.get("stdout")),
                "stderr": _trim(step.get("stderr")),
                "skipped": _flag(step.get("skipped")),
            }
        tests = entry.get("tests")
        entry["tests"] = [
            {key: None if test.get(key) in (None, "") else str(test.get(key)) for key in _TEST_FIELDS}
            for test in (tests if isinstance(tests, list) else [])
            if isinstance(test, dict)
        ]
        input_args = entry.get("input_args")
        entry["input_args"] = input_args if isinstance(input_args, dict) else {}
        cleaned.append(assess(entry))
    return cleaned


def _summary(results: list[dict[str, Any]]) -> dict[str, int]:
    """Counts per atomic test where Invoke-AtomicTest logged the tests, otherwise per run."""
    outcomes = []
    for result in results:
        tests = result.get("tests") or []
        outcomes.extend([test.get("outcome") or result.get("outcome") for test in tests] or [result.get("outcome")])
    return {
        "total": len(results),
        "tests": sum(len(result.get("tests") or []) for result in results),
        "succeeded": outcomes.count("succeeded"),
        "errors": outcomes.count("errors"),
        "failed": outcomes.count("failed"),
        "timed_out": outcomes.count("timed_out"),
        "not_run": outcomes.count("not_run"),
    }


def _result_error(failed: list[dict[str, Any]]) -> str:
    first = failed[0]
    label = " ".join(part for part in (first.get("technique"), (first.get("guid") or "")[:8]) if part) or "atomic"
    more = f" and {len(failed) - 1} more" if len(failed) > 1 else ""
    outcome = first.get("outcome")
    if outcome == "timed_out" or first.get("timed_out"):
        return f"{label} timed out{more}"
    if outcome == "errors":
        issue = next(iter(first.get("issues") or []), None)
        detail = f": {issue['message'][:300]}" if issue else ""
        return f"{label} exited 0 but printed errors{detail}{more}"
    if outcome == "not_run":
        return f"{label} ran no atomic test, check that a test fits the server's platform{more}"
    reason = (first.get("error") or first.get("stderr") or "").strip().splitlines()
    detail = f": {reason[0][:300]}" if reason else f" (exit code {first.get('return_code')})"
    return f"{label} failed{detail}{more}"


def _play_error(output: str) -> Optional[str]:
    """The last task failure Ansible printed, shortened to one line."""
    matches = _ERROR_LINE.findall(output)
    if not matches:
        return None
    line = " ".join(matches[-1].split())
    return line[:500]


_TEST_FIELDS = ("technique", "test_number", "test_name", "guid", "exit_code", "executed_at")


def _text(value: Any) -> str:
    return "" if value is None else str(value)


def _flag(value: Any) -> bool:
    """Ansible may hand a boolean back as text."""
    if isinstance(value, str):
        return value.strip().lower() in ("true", "yes", "1")
    return bool(value)


def _number(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return -1


def _trim(text: Any) -> str:
    value = text if isinstance(text, str) else ""
    if len(value) <= _MAX_OUTPUT:
        return value
    return value[:_MAX_OUTPUT] + f"\n… output cut at {_MAX_OUTPUT // 1024} KiB"


_OUTPUT_FIELDS = ("stdout", "stderr", "prereqs", "cleanup")


def _brief(record: dict[str, Any]) -> dict[str, Any]:
    """The record without the output of each atomic, which `get` returns."""
    brief = _public(record)
    brief["results"] = [
        {key: value for key, value in result.items() if key not in _OUTPUT_FIELDS}
        for result in brief.get("results") or []
    ]
    return brief


def _public(record: dict[str, Any]) -> dict[str, Any]:
    public = {key: value for key, value in record.items() if key != "pid"}
    results = record.get("results") or []
    if any("outcome" not in result for result in results):
        # Recorded before outcomes were judged from the output.
        public["results"] = [assess(dict(result)) for result in results]
        public["summary"] = _summary(public["results"])
    return public


def _alive(pid: Any) -> bool:
    if not isinstance(pid, int) or pid <= 0:
        return False
    if pid == os.getpid():
        return True
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


__all__ = [
    "AtomicSimulations",
    "SimulationError",
    "SimulationRequest",
    "TIMEOUT_SECONDS",
    "parse_request",
    "atomics_source",
    "repository_url",
    "target_refusal",
    "technique_id",
]
