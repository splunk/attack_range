"""Recording how each server's provisioning ended, and running it again for chosen servers."""

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any, Optional
from uuid import UUID

import pytest
import yaml

from attack_range.application.cyber_range import CyberRange
from attack_range.application.guest_provisioner import GatewayConfig, GuestProvisioner
from attack_range.application.provisioner import ProvisionLog, ProvisionerError
from attack_range.application.provisioning_results import RoleResult, ServerProvisioning
from attack_range.application.range_documents import RangeDocuments
from attack_range.domain.entities.range_record import RangeRecord
from attack_range.domain.value_objects.range_state import RangeState
from attack_range.use_cases.get_range import GetRangeOutputDto
from attack_range.use_cases.provision import ProvisionOutputBoundary, ProvisionOutputDto
from attack_range.use_cases.reprovision import Reprovision, ReprovisionInputDto
from attack_range_infrastructure.ansible_config import ansible_cfg
from attack_range_infrastructure.guests import RESULTS_DIR, RESULTS_ENV, AnsibleGuestProvisioner
from attack_range_infrastructure.keys import RangeKeyPair
from attack_range_infrastructure.provisioning_record import ProvisioningRecord, roles_from_results
from attack_range_infrastructure.storage import AttackRangeHome
from attack_range_infrastructure.storage.file_cyber_range_repository import FileCyberRangeRepository
from conftest import REPO, registered
from mocks.in_memory_range_store import InMemoryRangeStore

TEMPLATE = REPO / "templates" / "aws" / "ar_aws_splunk_windows_domain"
"""splunk, win-dc, and win, which follows win-dc. Each declares two roles."""


@pytest.fixture
def domain_range() -> CyberRange:
    return registered(FileCyberRangeRepository().load(TEMPLATE, "aws"))


ADDRESSES = {"splunk": "10.0.2.10", "win-dc": "10.0.2.12", "win": "10.0.2.14"}


def _results(directory: Path, host: str, roles: list[dict[str, Any]], failed: bool = False) -> None:
    folder = directory / RESULTS_DIR
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{host}.json").write_text(json.dumps({"host": host, "failed": failed, "roles": roles}))


def test_the_record_keeps_servers_a_later_run_did_not_provision(tmp_path: Path) -> None:
    record = ProvisioningRecord(tmp_path / "provisioning.yaml")
    record.put(
        ServerProvisioning(server="a", status="succeeded", started_at="2026-12-01T10:00:00+00:00", attempts=1,
                           roles=(RoleResult(role="r", status="succeeded", ok=3, changed=1),)),
        ServerProvisioning(server="b", status="failed", started_at="2026-12-01T10:00:00+00:00", error="boom"),
    )
    record.put(ServerProvisioning(server="b", status="pending", started_at="2026-12-02T10:00:00+00:00"))
    record.change("b", status="succeeded", attempts=2)
    record.change("missing", status="failed")

    loaded = ProvisioningRecord(tmp_path / "provisioning.yaml").load()

    assert set(loaded) == {"a", "b"}
    assert loaded["a"].roles == (RoleResult(role="r", status="succeeded", ok=3, changed=1),)
    assert loaded["b"].status == "succeeded"
    assert loaded["b"].attempts == 2
    assert loaded["b"].error is None
    data = yaml.safe_load((tmp_path / "provisioning.yaml").read_text())
    assert data["servers"]["a"]["roles"] == [{"role": "r", "status": "succeeded", "ok": 3, "changed": 1, "failed": 0, "skipped": 0}]


def test_an_unreadable_record_is_an_error(tmp_path: Path) -> None:
    path = tmp_path / "provisioning.yaml"
    path.write_text("servers: [not, a, mapping]\n")

    with pytest.raises(ProvisionerError, match="cannot read the provisioning results"):
        ProvisioningRecord(path).load()


def test_roles_follow_the_declared_order_and_default_to_not_run(tmp_path: Path) -> None:
    _results(tmp_path, "win", [{"role": "windows", "status": "succeeded", "ok": 4}])

    roles, error = roles_from_results(["windows", "domain_join"], tmp_path / RESULTS_DIR / "win.json")

    assert [(role.role, role.status, role.ok) for role in roles] == [
        ("windows", "succeeded", 4), ("domain_join", "not_run", 0),
    ]
    assert error is None
    assert roles_from_results(["windows"], tmp_path / "absent.json")[0] == (RoleResult(role="windows", status="not_run"),)


def test_a_failure_outside_every_role_is_the_play_error(tmp_path: Path) -> None:
    folder = tmp_path / RESULTS_DIR
    folder.mkdir()
    (folder / "win.json").write_text(json.dumps({
        "failed": True, "failed_task": "Gathering Facts", "error": "unreachable",
        "roles": [{"role": "windows", "status": "not_run"}],
    }))

    roles, error = roles_from_results(["windows"], folder / "win.json")

    assert roles[0].status == "not_run"
    assert error == "Gathering Facts: unreachable"


class _Plays(AnsibleGuestProvisioner):
    """Writes the callback results a real play would, and fails the servers in `fail`."""

    def __init__(self, home: AttackRangeHome, fail: set[str], flaky: set[str] = frozenset()) -> None:
        super().__init__(home)
        self.fail = fail
        self.flaky = set(flaky)
        self.seen: dict[str, list[dict[str, Any]]] = {}

    def _install_role(self, directory: Path, step) -> None:
        return

    def _run(self, directory: Path, command: list[str], title: str, log: Optional[ProvisionLog] = None):
        if command[0] != "ansible-playbook":
            return subprocess.CompletedProcess(command, 0, "", "")
        name = command[command.index("--limit") + 1] if "--limit" in command else "splunk"
        if name in self.flaky:
            self.flaky.discard(name)
            return subprocess.CompletedProcess(command, 2, "transient", "")
        failed = name in self.fail
        roles = [
            {"role": "first", "status": "succeeded", "ok": 2, "changed": 1},
            {"role": "second", "status": "failed" if failed else "succeeded", "failed": int(failed),
             "error": "boom" if failed else None, "failed_task": "second : install" if failed else None},
        ]
        _results(directory, name, roles, failed)
        return subprocess.CompletedProcess(command, 2 if failed else 0, "PLAY RECAP failed" if failed else "", "")


def test_each_server_is_recorded_with_its_roles_and_attempts(
    home: AttackRangeHome, domain_range: CyberRange, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("attack_range_infrastructure.guests.RETRY_PAUSE", 0)
    RangeKeyPair(home.keys_dir(domain_range.id)).ensure()
    guests = _Plays(home, fail={"win-dc"}, flaky={"splunk"})

    with pytest.raises(ProvisionerError):
        guests.provision_servers(domain_range, ADDRESSES)

    results = guests.provisioning(domain_range.id)
    assert results["splunk"].status == "succeeded"
    assert results["splunk"].attempts == 2
    assert [role.status for role in results["splunk"].roles] == ["succeeded", "succeeded"]
    assert results["win-dc"].status == "failed"
    assert results["win-dc"].attempts == 3
    assert results["win-dc"].error == "attack_range_domain_controller / second : install: boom"
    assert [role.role for role in results["win-dc"].roles] == ["attack_range_windows", "attack_range_domain_controller"]
    assert results["win"].status == "not_started"
    assert results["win"].error == "ansible-playbook win did not start because win-dc failed"
    assert all(role.status == "not_run" for role in results["win"].roles)
    assert "callbacks_enabled = attack_range_results" in (home.range_dir(domain_range.id) / "ansible" / "ansible.cfg").read_text()


def _ansible_runs() -> bool:
    """ansible-playbook is on PATH and starts: a pyenv shim without Ansible behind it does not."""
    if shutil.which("ansible-playbook") is None:
        return False
    try:
        return subprocess.run(["ansible-playbook", "--version"], capture_output=True, timeout=60).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def test_a_run_that_stops_before_the_plays_leaves_no_server_pending(
    home: AttackRangeHome, domain_range: CyberRange
) -> None:
    class Broken(AnsibleGuestProvisioner):
        def _play(self, directory: Path, command, title, log=None, attempts=None) -> None:
            pass  # Collections install without Ansible.

        def _install_role(self, directory: Path, step) -> None:
            raise ProvisionerError("git clone splunk failed")

    RangeKeyPair(home.keys_dir(domain_range.id)).ensure()

    with pytest.raises(ProvisionerError):
        Broken(home).provision_servers(domain_range, {"splunk": "10.0.2.10"})

    entry = Broken(home).provisioning(domain_range.id)["splunk"]
    assert entry.status == "not_started"
    assert "git clone splunk failed" in (entry.error or "")


@pytest.mark.skipif(not _ansible_runs(), reason="ansible-playbook is not installed")
def test_the_callback_records_each_role_of_a_real_play(tmp_path: Path) -> None:
    roles = tmp_path / "roles"
    for name, tasks in {
        "inner": "- debug: msg=inner\n",
        "first": (
            "- command: 'true'\n"
            "- include_role: {name: inner}\n"
            "- command: 'false'\n  ignore_errors: true\n"
            "- block:\n    - command: 'false'\n  rescue:\n    - debug: msg=rescued\n"
        ),
        "second": "- shell: 'echo boom >&2; exit 3'\n  when: inventory_hostname == 'bad'\n- debug: msg=ok\n",
        "third": "- debug: msg=third\n",
    }.items():
        (roles / name / "tasks").mkdir(parents=True)
        (roles / name / "tasks" / "main.yml").write_text(tasks)
    (tmp_path / "ansible.cfg").write_text(ansible_cfg(roles, record_results=True))
    (tmp_path / "inventory.yml").write_text(
        "all:\n  hosts:\n    good: {ansible_connection: local}\n    bad: {ansible_connection: local}\n"
    )
    (tmp_path / "play.yml").write_text("- hosts: all\n  gather_facts: false\n  roles: [first, second, third]\n")
    environment = {**__import__("os").environ, RESULTS_ENV: str(tmp_path / RESULTS_DIR), "ANSIBLE_CONFIG": str(tmp_path / "ansible.cfg")}

    subprocess.run(
        ["ansible-playbook", "-i", "inventory.yml", "play.yml"],
        cwd=tmp_path, env=environment, capture_output=True, text=True, check=False,
    )

    good, _ = roles_from_results(["first", "second", "third"], tmp_path / RESULTS_DIR / "good.json")
    bad, _ = roles_from_results(["first", "second", "third"], tmp_path / RESULTS_DIR / "bad.json")
    assert [role.status for role in good] == ["succeeded", "succeeded", "succeeded"]
    assert [role.status for role in bad] == ["succeeded", "failed", "not_run"]
    assert good[0].ok == 4 and good[0].changed == 1
    assert "boom" in (bad[1].error or "")


class _Documents(RangeDocuments):
    def __init__(self, cyber_range: CyberRange) -> None:
        self.cyber_range = cyber_range

    def import_documents(self, range_id: UUID, source: Path) -> None: ...
    def import_content(self, range_id: UUID, source: Path) -> None: ...
    def paths(self, range_id: UUID) -> list[Path]:
        return []

    def load(self, range_id: UUID, provider) -> CyberRange:
        return self.cyber_range

    def read(self, range_id: UUID):
        return [], {}

    def replace(self, range_id: UUID, documents, files) -> None: ...
    def delete(self, range_id: UUID) -> None: ...


class _Boundary(ProvisionOutputBoundary):
    presented: Optional[ProvisionOutputDto] = None

    def present(self, dto: ProvisionOutputDto) -> None:
        self.presented = dto

    def get_presented_value(self) -> Optional[ProvisionOutputDto]:
        return self.presented


class _Guests(GuestProvisioner):
    def __init__(self, results: dict[str, ServerProvisioning], fail: bool = False) -> None:
        self.results = results
        self.fail = fail
        self.provisioned: list[dict[str, str]] = []

    def provision_gateway(self, cyber_range: CyberRange, public_ip: str) -> GatewayConfig:
        raise AssertionError("the gateway is not provisioned again")

    def existing_gateway(self, cyber_range: CyberRange) -> GatewayConfig | None:
        return None

    def vpn_reaches(self, address: str) -> bool:
        return True

    def provision_servers(self, cyber_range: CyberRange, addresses: dict[str, str]) -> None:
        self.provisioned.append(addresses)
        for name in addresses:
            self.results[name] = ServerProvisioning(server=name, status="failed" if self.fail else "succeeded", started_at="now")
        if self.fail:
            raise ProvisionerError("ansible-playbook servers failed")

    def provisioning(self, range_id: UUID) -> dict[str, ServerProvisioning]:
        return dict(self.results)


def _built(cyber_range: CyberRange, state: RangeState = RangeState.BUILT) -> RangeRecord:
    record = RangeRecord.new(name="lab", provider="aws", location="us-west-2", source=str(TEMPLATE))
    record = record.model_copy(update={"id": cyber_range.id, "outputs": {
        "servers": {name: {"private_ip": address} for name, address in ADDRESSES.items()},
    }})
    record = record.transition(RangeState.BUILDING)
    return record.transition(state, "earlier failure" if state is RangeState.BUILD_FAILED else None)


def _reprovision(cyber_range: CyberRange, record: RangeRecord, guests: _Guests) -> tuple[Reprovision, InMemoryRangeStore, _Boundary]:
    store = InMemoryRangeStore()
    store.create(record)
    boundary = _Boundary()
    return Reprovision(boundary, _Documents(cyber_range), store, guests), store, boundary


def test_reprovision_runs_only_the_chosen_servers(domain_range: CyberRange) -> None:
    guests = _Guests({})
    use_case, store, boundary = _reprovision(domain_range, _built(domain_range), guests)

    use_case.execute(ReprovisionInputDto(range_id=domain_range.id, servers=("win",)))

    assert guests.provisioned == [{"win": "10.0.2.14"}]
    assert store.get(domain_range.id).state is RangeState.BUILT
    assert boundary.presented.action == "provision" and boundary.presented.success
    assert store.stored_states[-2:] == ["building", "built"]


def test_a_successful_reprovision_repairs_a_failed_range(domain_range: CyberRange) -> None:
    earlier = {"win": ServerProvisioning(server="win", status="failed", started_at="then")}
    use_case, store, _ = _reprovision(domain_range, _built(domain_range, RangeState.BUILD_FAILED), _Guests(earlier))

    use_case.execute(ReprovisionInputDto(range_id=domain_range.id, servers=("win",)))

    assert store.get(domain_range.id).state is RangeState.BUILT


def test_a_server_that_still_failed_keeps_the_range_failed(domain_range: CyberRange) -> None:
    earlier = {"win-dc": ServerProvisioning(server="win-dc", status="failed", started_at="then")}
    use_case, store, boundary = _reprovision(domain_range, _built(domain_range), _Guests(earlier))

    use_case.execute(ReprovisionInputDto(range_id=domain_range.id, servers=("win",)))

    record = store.get(domain_range.id)
    assert record.state is RangeState.BUILD_FAILED
    assert record.error == "provisioning of win-dc failed earlier. Provision it again"
    assert boundary.presented.success


def test_a_failed_reprovision_fails_the_range(domain_range: CyberRange) -> None:
    use_case, store, boundary = _reprovision(domain_range, _built(domain_range), _Guests({}, fail=True))

    use_case.execute(ReprovisionInputDto(range_id=domain_range.id, servers=("win",)))

    assert store.get(domain_range.id).state is RangeState.BUILD_FAILED
    assert not boundary.presented.success
    assert boundary.presented.error == "ansible-playbook servers failed"


@pytest.mark.parametrize(
    ("servers", "message"),
    [
        ((), "choose at least one server"),
        (("nope",), "server 'nope' is not in the range"),
    ],
)
def test_reprovision_refuses_unknown_servers(domain_range: CyberRange, servers: tuple[str, ...], message: str) -> None:
    guests = _Guests({})
    use_case, store, boundary = _reprovision(domain_range, _built(domain_range), guests)

    use_case.execute(ReprovisionInputDto(range_id=domain_range.id, servers=servers))

    assert message in (boundary.presented.error or "")
    assert guests.provisioned == []
    assert store.get(domain_range.id).state is RangeState.BUILT


def test_reprovision_refuses_a_server_without_an_address(domain_range: CyberRange) -> None:
    record = _built(domain_range)
    record = record.model_copy(update={"outputs": {"servers": {"splunk": {"private_ip": "10.0.2.10"}}}})
    use_case, _, boundary = _reprovision(domain_range, record, _Guests({}))

    use_case.execute(ReprovisionInputDto(range_id=domain_range.id, servers=("win",)))

    assert boundary.presented.error == "server 'win' has no address yet. Update the range to create it first"


def test_reprovision_refuses_a_range_that_is_building(domain_range: CyberRange) -> None:
    record = _built(domain_range).transition(RangeState.BUILDING)
    use_case, _, boundary = _reprovision(domain_range, record, _Guests({}))

    use_case.execute(ReprovisionInputDto(range_id=domain_range.id, servers=("win",)))

    assert "is building and cannot be provisioned" in (boundary.presented.error or "")


def test_the_range_detail_lists_every_server_with_roles(domain_range: CyberRange) -> None:
    from api.service import _provisioning

    record = _built(domain_range)
    got = GetRangeOutputDto(
        success=True,
        range_id=domain_range.id,
        record=record,
        cyber_range=domain_range,
        provisioning={
            "win": ServerProvisioning(
                server="win", status="running", started_at="then",
                roles=(RoleResult(role="attack_range_windows", status="succeeded", ok=2),),
            ),
        },
    )

    views = {view["server"]: view for view in _provisioning(got)}

    assert list(views) == ["splunk", "win-dc", "win"]
    assert views["splunk"]["status"] == "never"
    assert [role["role"] for role in views["win-dc"]["roles"]] == ["attack_range_windows", "attack_range_domain_controller"]
    assert views["win"]["status"] == "interrupted"
    assert views["win"]["roles"] == [{"role": "attack_range_windows", "status": "succeeded", "ok": 2, "changed": 0, "failed": 0, "skipped": 0}]
    assert all(view["can_provision"] for view in views.values())
