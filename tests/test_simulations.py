"""Atomic Red Team runs on one server of a built range, through the API and the role."""

import json
import os
import subprocess
import time
from pathlib import Path
from typing import Any

import pytest
import yaml
from flask.testing import FlaskClient

from api.app import create_app
from attack_range.application.cyber_range import CyberRange
from attack_range.domain.entities.range_record import RangeRecord
from attack_range.domain.value_objects.range_state import RangeState
from attack_range_infrastructure import simulations as simulations_module
from attack_range_infrastructure.simulations import (
    LOCAL_ROLE,
    ROLE,
    TIMEOUT_SECONDS,
    AtomicSimulations,
    SimulationError,
    parse_request,
)
from attack_range_infrastructure.storage import AttackRangeHome, FileRangeDocuments, YamlRangeStore
from attack_range_infrastructure.storage.file_cyber_range_repository import FileCyberRangeRepository
from conftest import REPO, registered

TEMPLATE = REPO / "templates" / "aws" / "ar_aws_splunk_windows_domain"
"""splunk, win-dc, and win."""
ADDRESSES = {"splunk": "10.0.2.10", "win-dc": "10.0.2.12", "win": "10.0.2.14"}
GUID = "9e8894c0-50bd-4525-a96c-d4ac78ece388"
OTHER = "127b4afe-2346-4192-815c-69042bec570e"
API_KEY = "test-api-key"


@pytest.fixture
def domain_range() -> CyberRange:
    return registered(FileCyberRangeRepository().load(TEMPLATE, "aws"))


@pytest.fixture
def client(home_root: Path) -> FlaskClient:
    config = home_root / "config.yaml"
    config.write_text(config.read_text() + f"api_key: {API_KEY}\n")
    app = create_app()
    app.config["TESTING"] = True
    return app.test_client()


def _outputs() -> dict[str, Any]:
    return {"servers": {name: {"private_ip": address} for name, address in ADDRESSES.items()}}


def _result(**fields: Any) -> dict[str, Any]:
    result = {
        "technique": "T1059.003",
        "guid": "",
        "input_args": {},
        "success": True,
        "failed": False,
        "timed_out": False,
        "return_code": "0",
        "duration": "0:00:04.2",
        "stdout": "Executing test: T1059.003-1 Windows Batch Script\nDone executing test: T1059.003-1 Windows Batch Script",
        "stderr": "",
        "stdout_lines": ["ignored"],
        "error": "",
        "tests": [{"technique": "T1059.003", "test_number": "1", "test_name": "Windows Batch Script", "guid": GUID, "exit_code": "0"}],
        "prereqs": {"return_code": "0", "stdout": "Prerequisites met", "stderr": "", "skipped": "False"},
        "cleanup": {"return_code": "0", "stdout": "", "stderr": "", "skipped": False},
    }
    result.update(fields)
    return result


def _fake_play(monkeypatch: pytest.MonkeyPatch, results: list[dict[str, Any]] | None, returncode: int = 0, output: str = "") -> list[Path]:
    """Replace ansible-playbook: write the results the role would write, then exit."""
    folders: list[Path] = []

    def run(command: list[str], directory: Path, log: Any, environment: Any = None) -> subprocess.CompletedProcess[str]:
        assert command == ["ansible-playbook", "-i", "inventory.yml", "simulate.yml"]
        folders.append(directory)
        if results is not None:
            (directory / "results.json").write_text(json.dumps({"results": results}))
        return subprocess.CompletedProcess(command, returncode, output, "")

    monkeypatch.setattr(simulations_module, "stream_command", run)
    return folders


# Request checks


def test_a_technique_is_required() -> None:
    with pytest.raises(SimulationError, match="enter a MITRE ATT&CK technique id"):
        parse_request("win", " ", [GUID], None, None, None)


@pytest.mark.parametrize(
    ("technique", "guids", "message"),
    [
        ("T10", None, "not a MITRE ATT&CK technique"),
        ("T1059.3", None, "not a MITRE ATT&CK technique"),
        ("T1059; rm -rf /", None, "not a MITRE ATT&CK technique"),
        ("T1059", ["not-a-guid"], "not an atomic test guid"),
        ("T1059", [" "], "not an atomic test guid"),
    ],
)
def test_malformed_ids_are_refused(technique: str, guids: list[str] | None, message: str) -> None:
    with pytest.raises(SimulationError, match=message):
        parse_request("win", technique, guids, None, None, None)


def test_ids_are_normalized_and_defaults_apply() -> None:
    request = parse_request(" win ", "t1059.003", [GUID.upper(), GUID], None, "", {"count": 3, "verbose": True})

    assert request.server == "win"
    assert request.technique == "T1059.003"
    assert request.guids == (GUID,)
    assert request.label == "T1059.003 (1 test)"
    assert request.repository_owner == "redcanaryco"
    assert request.branch == "master"
    assert request.input_args == {"count": "3", "verbose": "true"}


@pytest.mark.parametrize(
    ("repository", "owner"),
    [
        ("https://github.com/acme/atomic-red-team", "acme"),
        ("https://github.com/acme/atomic-red-team.git", "acme"),
        ("github.com/acme/atomic-red-team/", "acme"),
        ("acme/atomic-red-team", "acme"),
        ("acme", "acme"),
    ],
)
def test_repository_forms(repository: str, owner: str) -> None:
    assert parse_request("win", "T1059", None, repository, None, None).repository_owner == owner


@pytest.mark.parametrize(
    ("repository", "branch", "message"),
    [
        ("https://github.com/acme/atomics", None, "must be named atomic-red-team"),
        ("https://gitlab.com/acme/atomic-red-team", None, "not a GitHub repository"),
        ("ac me", None, "not a GitHub user"),
        (None, "feature/new", "cannot download a branch whose name has '/'"),
    ],
)
def test_unsupported_sources_are_refused(repository: str | None, branch: str | None, message: str) -> None:
    with pytest.raises(SimulationError, match=message):
        parse_request("win", "T1059", None, repository, branch, None)


@pytest.mark.parametrize(
    ("args", "message"),
    [
        ({"bad name": "x"}, "letters, digits, and '_'"),
        ({"nested": {"a": 1}}, "needs a text value"),
        ({"long": "x" * 5000}, "longer than"),
    ],
)
def test_bad_input_args_are_refused(args: dict[str, Any], message: str) -> None:
    with pytest.raises(SimulationError, match=message):
        parse_request("win", "T1059", None, None, None, args)


# Running the role


def test_the_play_runs_the_local_role_once_against_the_server(
    home: AttackRangeHome, domain_range: CyberRange, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert domain_range.id is not None
    simulations = AtomicSimulations(home)
    request = parse_request("win", "T1059.003", [GUID, OTHER], "https://github.com/acme/atomic-red-team", "dev", {"output_file": "C:\\it's.txt"})
    created = simulations.create(domain_range.id, request, "20261214T100000Z-simulate")
    folders = _fake_play(monkeypatch, [_result(guid=GUID)])

    finished = simulations.run(domain_range, _outputs(), created["id"])

    folder = folders[0]
    play = yaml.safe_load((folder / "simulate.yml").read_text())
    role = play[0]["roles"][0]
    assert play[0]["hosts"] == "win"
    assert role == {
        "role": ROLE,
        "ar_atomic_red_team_repo_owner": "acme",
        "ar_atomic_red_team_branch": "dev",
        "ar_atomic_red_team_input_args": {"output_file": "C:\\it's.txt"},
        "ar_atomic_red_team_timeout_seconds": TIMEOUT_SECONDS,
        "ar_atomic_red_team_results_path": str(folder / "results.json"),
        "ar_atomic_red_team_atomics": [{"technique": "T1059.003", "guid": GUID}, {"technique": "T1059.003", "guid": OTHER}],
    }
    host = yaml.safe_load((folder / "inventory.yml").read_text())["all"]["hosts"]["win"]
    assert host["ansible_host"] == ADDRESSES["win"]
    assert host["ansible_connection"] == "winrm"
    assert (folder / "roles" / ROLE).resolve() == LOCAL_ROLE.resolve()
    assert oct((folder / "inventory.yml").stat().st_mode & 0o777) == "0o600"

    assert finished["status"] == "succeeded"
    assert finished["error"] is None
    assert finished["summary"] == {"total": 1, "tests": 1, "succeeded": 1, "errors": 0, "failed": 0, "timed_out": 0, "not_run": 0}
    assert finished["results"][0]["outcome"] == "succeeded"
    assert finished["results"][0]["issues"] == []
    result = finished["results"][0]
    assert result["return_code"] == 0
    assert result["prereqs"]["skipped"] is False
    assert "stdout_lines" not in result
    assert result["tests"][0]["test_name"] == "Windows Batch Script"
    assert result["tests"][0]["executed_at"] is None
    assert "pid" not in finished
    assert simulations.get(domain_range.id, created["id"]) == finished


def test_a_technique_alone_runs_every_atomic_of_it(
    home: AttackRangeHome, domain_range: CyberRange, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert domain_range.id is not None
    simulations = AtomicSimulations(home)
    created = simulations.create(domain_range.id, parse_request("splunk", "T1059.004", None, None, None, None), "log")
    folders = _fake_play(monkeypatch, [_result(technique="T1059.004")])

    simulations.run(domain_range, _outputs(), created["id"])

    role = yaml.safe_load((folders[0] / "simulate.yml").read_text())[0]["roles"][0]
    assert role["ar_atomic_red_team_techniques"] == ["T1059.004"]
    assert "ar_atomic_red_team_atomics" not in role
    assert role["ar_atomic_red_team_repo_owner"] == "redcanaryco"


def test_a_failed_atomic_fails_the_simulation(
    home: AttackRangeHome, domain_range: CyberRange, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert domain_range.id is not None
    simulations = AtomicSimulations(home)
    created = simulations.create(domain_range.id, parse_request("win", "T1059.003", None, None, None, None), "log")
    _fake_play(monkeypatch, [_result(success=False, failed=True, timed_out="True", return_code=-1, error="terminated (timed out)")])

    finished = simulations.run(domain_range, _outputs(), created["id"])

    assert finished["status"] == "failed"
    assert finished["error"] == "T1059.003 timed out"
    assert finished["summary"]["timed_out"] == 1


def test_a_failed_play_keeps_the_ansible_error(
    home: AttackRangeHome, domain_range: CyberRange, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert domain_range.id is not None
    simulations = AtomicSimulations(home)
    created = simulations.create(domain_range.id, parse_request("win", "T1059.003", None, None, None, None), "log")
    output = "TASK [Install]\nfatal: [win]: UNREACHABLE! => {}\nfatal: [win]: FAILED! => {\"msg\": \"winrm refused\"}\n"
    _fake_play(monkeypatch, None, returncode=2, output=output)

    finished = simulations.run(domain_range, _outputs(), created["id"])

    assert finished["status"] == "failed"
    assert finished["error"] == 'fatal: [win]: FAILED! => {"msg": "winrm refused"}'
    assert finished["results"] == []


def test_one_simulation_at_a_time_per_server(home: AttackRangeHome, domain_range: CyberRange) -> None:
    assert domain_range.id is not None
    simulations = AtomicSimulations(home)
    simulations.create(domain_range.id, parse_request("win", "T1059", None, None, None, None), "log")

    with pytest.raises(SimulationError, match="already running on 'win'") as refused:
        simulations.create(domain_range.id, parse_request("win", "T1003", None, None, None, None), "log")
    assert refused.value.status == 409
    simulations.create(domain_range.id, parse_request("splunk", "T1059", None, None, None, None), "log")
    assert sorted(entry["server"] for entry in simulations.list(domain_range.id)) == ["splunk", "win"]


def test_a_run_whose_process_is_gone_is_interrupted(home: AttackRangeHome, domain_range: CyberRange) -> None:
    assert domain_range.id is not None
    simulations = AtomicSimulations(home)
    created = simulations.create(domain_range.id, parse_request("win", "T1059", None, None, None, None), "log")
    path = simulations.directory(domain_range.id) / created["id"] / "simulation.json"
    record = json.loads(path.read_text())
    gone = subprocess.Popen(["true"])
    gone.wait()
    record["pid"] = gone.pid
    path.write_text(json.dumps(record))

    loaded = simulations.get(domain_range.id, created["id"])

    assert loaded["status"] == "interrupted"
    assert simulations.create(domain_range.id, parse_request("win", "T1003", None, None, None, None), "log")


def test_unknown_simulation_ids_are_not_found(home: AttackRangeHome, domain_range: CyberRange) -> None:
    assert domain_range.id is not None
    for simulation_id in ("../../range", "0" * 32):
        with pytest.raises(SimulationError) as missing:
            AtomicSimulations(home).get(domain_range.id, simulation_id)
        assert missing.value.status == 404


# API


def _built_range(home_root: Path, state: RangeState = RangeState.BUILT) -> RangeRecord:
    home = AttackRangeHome(home_root)
    record = RangeRecord.new(name="ar", provider="aws", location="eu-west-2", source=str(TEMPLATE), local_state=True)
    record = record.transition(RangeState.BUILDING)
    if state is not RangeState.BUILDING:
        record = record.transition(state, outputs=_outputs())
    YamlRangeStore(home).create(record)
    FileRangeDocuments(home, FileCyberRangeRepository()).import_documents(record.id, TEMPLATE)
    return record


def _key() -> dict[str, str]:
    return {"X-API-Key": API_KEY}


def test_the_api_runs_a_simulation_in_the_background(
    client: FlaskClient, home_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    record = _built_range(home_root)
    _fake_play(monkeypatch, [_result()])

    started = client.post(
        f"/ranges/{record.id}/simulations",
        json={"server": "win", "technique": "T1059.003", "guids": [GUID], "input_args": {"command": "whoami"}},
        headers=_key(),
    )

    assert started.status_code == 202, started.get_json()
    body = started.get_json()
    assert body["status"] == "running"
    assert body["timeout_seconds"] == 300
    assert body["repository"] == "https://github.com/redcanaryco/atomic-red-team"
    assert body["guids"] == [GUID]
    deadline = time.monotonic() + 5
    detail = body
    while detail["status"] == "running" and time.monotonic() < deadline:
        time.sleep(0.05)
        detail = client.get(f"/ranges/{record.id}/simulations/{body['id']}", headers=_key()).get_json()
    assert detail["status"] == "succeeded"
    assert detail["results"][0]["tests"][0]["test_name"] == "Windows Batch Script"
    listed = client.get(f"/ranges/{record.id}/simulations", headers=_key()).get_json()
    assert [entry["id"] for entry in listed["simulations"]] == [body["id"]]
    log = client.get(f"/ranges/{record.id}/logs/{body['log_id']}", headers=_key()).get_json()
    assert log["finished"] is True
    assert log["status"] == "succeeded"
    stored = YamlRangeStore(AttackRangeHome(home_root)).get(record.id)
    assert stored.state is RangeState.BUILT
    assert [change.state for change in stored.history][-3:] == [
        RangeState.BUILT, RangeState.SIMULATION, RangeState.BUILT,
    ]


def test_a_simulation_returns_a_failed_build_to_build_failed_with_its_error(
    client: FlaskClient, home_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = YamlRangeStore(AttackRangeHome(home_root))
    record = _built_range(home_root, RangeState.BUILT)
    store.update(record.transition(RangeState.BUILDING).transition(RangeState.BUILD_FAILED, "role failed on dc"))
    _fake_play(monkeypatch, [_result()])

    started = client.post(f"/ranges/{record.id}/simulations", json={"server": "win", "technique": "T1059.003"}, headers=_key())

    assert started.status_code == 202, started.get_json()
    deadline = time.monotonic() + 5
    while store.get(record.id).state is not RangeState.BUILD_FAILED and time.monotonic() < deadline:
        time.sleep(0.05)
    stored = store.get(record.id)
    assert stored.state is RangeState.BUILD_FAILED
    assert stored.error == "role failed on dc"
    assert RangeState.SIMULATION in [change.state for change in stored.history]


def test_a_range_left_in_simulation_by_a_stopped_api_is_returned(client: FlaskClient, home_root: Path) -> None:
    store = YamlRangeStore(AttackRangeHome(home_root))
    record = _built_range(home_root)
    store.update(record.transition(RangeState.SIMULATION))

    got = client.get(f"/ranges/{record.id}", headers=_key())

    assert got.status_code == 200
    assert got.get_json()["state"] == "built"
    assert store.get(record.id).state is RangeState.BUILT


def test_the_api_refuses_bad_simulations(client: FlaskClient, home_root: Path) -> None:
    record = _built_range(home_root)
    building = _built_range(home_root, RangeState.BUILDING)

    missing = client.post(f"/ranges/{record.id}/simulations", json={"server": "win"}, headers=_key())
    bad_server = client.post(f"/ranges/{record.id}/simulations", json={"server": "nope", "technique": "T1059"}, headers=_key())
    bad_id = client.post(f"/ranges/{record.id}/simulations", json={"server": "win", "technique": "T1059", "guids": ["x"]}, headers=_key())
    busy = client.post(f"/ranges/{building.id}/simulations", json={"server": "win", "technique": "T1059"}, headers=_key())
    unknown = client.get(f"/ranges/{record.id}/simulations/{'a' * 32}", headers=_key())

    assert missing.status_code == 422
    assert bad_server.status_code == 400
    assert "not in the range" in bad_server.get_json()["error"]
    assert bad_id.status_code == 400
    assert busy.status_code == 409
    assert unknown.status_code == 404
    assert client.get(f"/ranges/{record.id}/simulations", headers=_key()).get_json() == {"simulations": []}


def test_the_role_defaults_match_what_the_api_sends() -> None:
    defaults = yaml.safe_load((LOCAL_ROLE / "defaults" / "main.yml").read_text())
    for name in (
        "ar_atomic_red_team_repo_owner",
        "ar_atomic_red_team_branch",
        "ar_atomic_red_team_input_args",
        "ar_atomic_red_team_timeout_seconds",
        "ar_atomic_red_team_results_path",
        "ar_atomic_red_team_atomics",
        "ar_atomic_red_team_techniques",
    ):
        assert name in defaults
    for profile in ("profile.ps1", "Microsoft.PowerShell_profile.ps1"):
        assert (LOCAL_ROLE / "files" / profile).is_file()
    assert os.access(LOCAL_ROLE / "tasks" / "main.yml", os.R_OK)


# Catalog

YAML = """
attack_technique: T1059.003
display_name: "Command and Scripting Interpreter: Windows Command Shell"
atomic_tests:
- name: Create and Execute Batch Script
  auto_generated_guid: 9e8894c0-50bd-4525-a96c-d4ac78ece388
  description: |
    Creates and executes a simple batch script.
  supported_platforms: [windows]
  input_arguments:
    command_to_execute: {description: Command to execute within script., type: string, default: dir}
  executor: {name: powershell, elevation_required: true, command: x}
- name: Bash fallback
  auto_generated_guid: 127b4afe-2346-4192-815c-69042bec570e
  supported_platforms: [linux, macos]
  executor: {name: bash, command: y}
"""

MARKDOWN = """# T1059.003 - Windows Command Shell

## Description from ATT&CK

> Adversaries may abuse the [cmd](https://attack.mitre.org/software/S0106) shell.(Citation: SSH in Windows)
>
> Batch files   provide loops.

[Source](https://attack.mitre.org/techniques/T1059/003)
"""


def test_the_catalog_reads_tests_and_the_attack_description() -> None:
    from attack_range_infrastructure.atomic_catalog import AtomicCatalog

    AtomicCatalog._cache.clear()
    requested: list[str] = []

    def fetch(url: str) -> str | None:
        requested.append(url)
        return YAML if url.endswith(".yaml") else MARKDOWN

    technique = AtomicCatalog(fetch).technique("t1059.003", "acme", "dev")

    assert requested[0] == "https://raw.githubusercontent.com/acme/atomic-red-team/dev/atomics/T1059.003/T1059.003.yaml"
    assert technique["display_name"] == "Command and Scripting Interpreter: Windows Command Shell"
    assert technique["description"] == "Adversaries may abuse the cmd shell.\n\nBatch files provide loops."
    assert technique["url"] == "https://attack.mitre.org/techniques/T1059/003/"
    first, second = technique["tests"]
    assert first["guid"] == GUID
    assert first["platforms"] == ["windows"]
    assert first["elevation_required"] is True
    assert first["input_arguments"] == [{"name": "command_to_execute", "description": "Command to execute within script.", "type": "string", "default": "dir"}]
    assert second["number"] == 2 and second["platforms"] == ["linux", "macos"] and second["description"] == ""
    AtomicCatalog(fetch).technique("T1059.003", "acme", "dev")
    assert len(requested) == 2


def test_a_technique_without_atomics_is_not_found(client: FlaskClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from attack_range_infrastructure import atomic_catalog

    atomic_catalog.AtomicCatalog._cache.clear()
    monkeypatch.setattr(atomic_catalog.AtomicCatalog, "__init__", lambda self, fetch=None: setattr(self, "_fetch", lambda url: None))

    missing = client.get("/atomics/T9999?repository=acme&branch=dev", headers=_key())
    bad = client.get("/atomics/T1", headers=_key())

    assert missing.status_code == 404
    assert "acme/atomic-red-team@dev has no atomic tests for T9999" in missing.get_json()["error"]
    assert bad.status_code == 400


INDEX_CSV = """Tactic,Technique #,Technique Name,Test #,Test Name,Test GUID,Executor Name
stealth,T1070.004,Indicator Removal: File Deletion,4,Delete a single file - Windows cmd,9e8894c0-50bd-4525-a96c-d4ac78ece388,command_prompt
stealth,T1070.004,Indicator Removal: File Deletion,1,Delete a single file - Linux,127b4afe-2346-4192-815c-69042bec570e,sh
execution,T1059.003,Command and Scripting Interpreter: Windows Command Shell,1,Create and Execute Batch Script,d0eb3597-a1b3-4d65-b33b-2cda8d397f20,powershell
persistence,T1059.003,Command and Scripting Interpreter: Windows Command Shell,1,Create and Execute Batch Script,d0eb3597-a1b3-4d65-b33b-2cda8d397f20,powershell
cloud,T1530,Data from Cloud Storage,1,Azure blob,11111111-2222-3333-4444-555555555555,powershell
nonsense,X1,Broken,1,Broken,,sh
"""


def test_the_index_groups_tests_by_technique_with_tactics_and_platforms() -> None:
    from attack_range_infrastructure.atomic_catalog import AtomicCatalog

    AtomicCatalog._cache.clear()

    def fetch(url: str) -> str | None:
        name = url.rsplit("/", 1)[-1]
        if name == "index.csv":
            return INDEX_CSV
        if name == "windows-index.csv":
            return "\n".join(line for line in INDEX_CSV.splitlines() if "Windows" in line or line.startswith("Tactic"))
        if name == "linux-index.csv":
            return "\n".join(line for line in INDEX_CSV.splitlines() if "Linux" in line or line.startswith("Tactic"))
        return None

    index = AtomicCatalog(fetch).index("acme", "dev")

    assert index["tactics"] == ["execution", "persistence", "stealth", "cloud"]
    assert [entry["technique"] for entry in index["techniques"]] == ["T1059.003", "T1070.004", "T1530"]
    shell, deletion, cloud = index["techniques"]
    assert shell["tactics"] == ["execution", "persistence"]
    assert len(shell["tests"]) == 1 and shell["tests"][0]["platforms"] == ["windows"]
    assert [test["number"] for test in deletion["tests"]] == [1, 4]
    assert deletion["tests"][0]["platforms"] == ["linux"]
    assert cloud["tests"][0]["platforms"] == []
