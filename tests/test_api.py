"""The HTTP API covers the CLI commands and documents them with OpenAPI."""

import json
import subprocess
import threading
import time
from pathlib import Path
from datetime import date
from uuid import UUID, uuid4

import pytest
import yaml
from flask.testing import FlaskClient

from api.app import create_app
from attack_range.domain.entities.range_record import RangeRecord
from attack_range.domain.value_objects.range_state import RangeState
from attack_range_infrastructure.storage import AttackRangeHome, FileRangeDocuments, YamlRangeStore
from attack_range.application.guest_provisioner import GatewayConfig
from attack_range_infrastructure.guests import AnsibleGuestProvisioner
from attack_range_infrastructure.storage.file_cyber_range_repository import FileCyberRangeRepository
from attack_range_infrastructure.terraform import TerraformProvisioner

REPO = Path(__file__).resolve().parents[1]
SPLUNK_MINIMAL = REPO / "templates" / "aws" / "ar_aws_splunk_minimal"

API_KEY = "test-api-key"


@pytest.fixture
def client(home_root: Path) -> FlaskClient:
    config = home_root / "config.yaml"
    config.write_text(config.read_text() + f"api_key: {API_KEY}\n")
    app = create_app()
    app.config["TESTING"] = True
    return app.test_client()


def test_documentation_is_public(client: FlaskClient) -> None:
    spec = client.get("/openapi/openapi.json")
    elements = client.get("/openapi/elements")

    assert spec.status_code == 200
    assert elements.status_code == 200
    document = spec.get_json()
    assert document["components"]["securitySchemes"]["apiKey"] == {
        "type": "apiKey",
        "in": "header",
        "name": "X-API-Key",
        "description": "API key stored in ~/.attack_range/config.yaml by attack-range init.",
    }
    paths = document["paths"]
    for path in (
        "/init",
        "/ranges",
        "/ranges/{range_id}",
        "/ranges/{range_id}/continue",
        "/ranges/{range_id}/add",
        "/ranges/{range_id}/change",
        "/ranges/{range_id}/remove",
        "/ranges/{range_id}/destroy",
        "/images",
        "/templates",
        "/templates/{name}",
        "/user/login",
    ):
        assert path in paths
    assert "post" in paths["/ranges"]
    assert "get" in paths["/ranges"]
    assert "delete" in paths["/images"]
    assert "/plan" not in paths
    assert "security" not in paths["/user/login"]["post"]


def test_login_returns_the_api_key(client: FlaskClient) -> None:
    logged_in = client.post("/user/login", json={"user": "Tester", "password": "Test123!"})
    assert logged_in.status_code == 200
    assert logged_in.get_json() == {"api_key": API_KEY}

    wrong_password = client.post("/user/login", json={"user": "tester", "password": "WrongPass1!"})
    assert wrong_password.status_code == 401
    assert wrong_password.get_json()["error"] == "Invalid user or password."

    wrong_user = client.post("/user/login", json={"user": "other", "password": "Test123!"})
    assert wrong_user.status_code == 401


def test_a_missing_or_wrong_key_is_rejected(client: FlaskClient) -> None:
    assert client.get("/ranges").status_code == 401
    refused = client.get("/ranges", headers={"X-API-Key": "nope"})
    assert refused.status_code == 401
    assert "Invalid API key" in refused.get_json()["error"]


def test_list_get_and_images_read_the_stored_ranges(client: FlaskClient, home_root: Path) -> None:
    built = RangeRecord.new(name="ar", provider="aws", location="eu-west-1", source="tmp/ar").transition(
        RangeState.BUILDING
    ).transition(RangeState.BUILT)
    destroyed = (
        RangeRecord.new(name="old", provider="aws", location="eu-west-1", source="tmp/ar")
        .transition(RangeState.BUILDING)
        .transition(RangeState.BUILT)
        .transition(RangeState.DESTROYING)
        .transition(RangeState.DESTROYED)
    )
    store = YamlRangeStore(AttackRangeHome(home_root))
    store.create(built)
    store.create(destroyed)

    listed = client.get("/ranges", headers=_key())
    assert listed.status_code == 200
    body = listed.get_json()
    assert [item["id"] for item in body["ranges"]] == [str(built.id)]
    assert body["ranges"][0]["state"] == "built"
    assert body["hidden"] == 0
    assert not (home_root / "ranges" / str(destroyed.id)).exists()

    everything = client.get("/ranges?all=true", headers=_key())
    assert {item["id"] for item in everything.get_json()["ranges"]} == {str(built.id)}

    found = client.get(f"/ranges/{built.id}", headers=_key())
    assert found.status_code == 200
    detail = found.get_json()
    assert detail["name"] == "ar"
    assert detail["documents_error"]

    missing = client.get(f"/ranges/{uuid4()}", headers=_key())
    assert missing.status_code == 404
    assert "no cyber range" in missing.get_json()["error"]

    images = client.get("/images", headers=_key())
    assert images.status_code == 200
    assert images.get_json() == {"images": [], "error": None}

    deleted = client.delete("/images?image=missing", headers=_key())
    assert deleted.status_code == 404
    assert "No uploaded image named missing" in deleted.get_json()["error"]


def test_building_cannot_be_destroyed_and_wait_for_vpn_can(
    client: FlaskClient, home_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = AttackRangeHome(home_root)
    store = YamlRangeStore(home)
    building = RangeRecord.new(
        name="ar", provider="aws", location="eu-central-1", source=str(SPLUNK_MINIMAL), local_state=True
    ).transition(RangeState.BUILDING)
    waiting = (
        RangeRecord.new(
            name="ar", provider="aws", location="eu-central-1", source=str(SPLUNK_MINIMAL), local_state=True
        )
        .transition(RangeState.BUILDING)
        .transition(RangeState.WAIT_FOR_VPN)
    )
    store.create(building)
    store.create(waiting)
    FileRangeDocuments(home, FileCyberRangeRepository()).import_documents(waiting.id, SPLUNK_MINIMAL)

    def run(self, args: list[str], directory: Path, stream: bool = True) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(args, 0, "", "")

    monkeypatch.setattr(TerraformProvisioner, "_run", run)
    refused = client.post(f"/ranges/{building.id}/destroy", headers=_key())
    assert refused.status_code == 400
    assert "cannot become destroying" in refused.get_json()["error"]
    assert store.get(building.id).state is RangeState.BUILDING

    destroyed = client.post(f"/ranges/{waiting.id}/destroy", headers=_key())
    assert destroyed.status_code == 202
    assert destroyed.get_json()["state"] == "destroying"
    assert _until(client, str(waiting.id), "destroyed")["state"] == "destroyed"


def test_force_destroys_a_building_range(
    client: FlaskClient, home_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = AttackRangeHome(home_root)
    store = YamlRangeStore(home)
    building = RangeRecord.new(
        name="ar", provider="aws", location="eu-central-1", source=str(SPLUNK_MINIMAL), local_state=True
    ).transition(RangeState.BUILDING)
    store.create(building)
    FileRangeDocuments(home, FileCyberRangeRepository()).import_documents(building.id, SPLUNK_MINIMAL)
    stopped: list = []

    def stop(self, range_id) -> None:
        stopped.append(range_id)

    monkeypatch.setattr("attack_range_infrastructure.processes.DirectoryCommandStopper.stop", stop)

    refused = client.post(f"/ranges/{building.id}/destroy", headers=_key())
    assert refused.status_code == 400
    assert stopped == []
    assert store.get(building.id).state is RangeState.BUILDING

    gate = threading.Event()

    def run(self, args: list[str], directory: Path, stream: bool = True) -> subprocess.CompletedProcess[str]:
        gate.wait(5)
        return subprocess.CompletedProcess(args, 0, "", "")

    monkeypatch.setattr(TerraformProvisioner, "_run", run)
    destroyed = client.post(f"/ranges/{building.id}/destroy?force=true", headers=_key())
    assert destroyed.status_code == 202
    assert destroyed.get_json()["state"] == "destroying"
    assert store.get(building.id).state is RangeState.DESTROYING
    assert stopped == [building.id]
    gate.set()
    assert _until(client, str(building.id), "destroyed")["state"] == "destroyed"


def test_update_returns_while_terraform_runs(
    client: FlaskClient, home_root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home = AttackRangeHome(home_root)
    store = YamlRangeStore(home)
    record = RangeRecord.new(
        name="ar", provider="aws", location="eu-west-2", source=str(SPLUNK_MINIMAL), local_state=True
    ).transition(RangeState.BUILDING).transition(RangeState.BUILT)
    store.create(record)
    FileRangeDocuments(home, FileCyberRangeRepository()).import_documents(record.id, SPLUNK_MINIMAL)
    gate = threading.Event()

    def run(self, args: list[str], directory: Path, stream: bool = True) -> subprocess.CompletedProcess[str]:
        gate.wait(5)
        stdout = "{}" if args and args[0] == "output" else ""
        return subprocess.CompletedProcess(args, 0, stdout, "")

    monkeypatch.setattr(TerraformProvisioner, "_run", run)

    started = time.monotonic()
    added = client.post(
        f"/ranges/{record.id}/add",
        json={"location": str(SPLUNK_MINIMAL), "sets": ["splunk-aws.spec.aws.instanceType=t3.large"]},
        headers=_key(),
    )
    assert time.monotonic() - started < 2
    assert added.status_code == 202
    assert added.get_json()["action"] == "update"
    assert added.get_json()["state"] == "building"
    assert store.get(record.id).state is RangeState.BUILDING

    busy = client.post(
        f"/ranges/{record.id}/add",
        json={"location": str(SPLUNK_MINIMAL), "sets": ["splunk-aws.spec.aws.instanceType=t3.medium"]},
        headers=_key(),
    )
    assert busy.status_code == 400
    assert "cannot be updated" in busy.get_json()["error"]

    gate.set()
    assert _until(client, str(record.id), "built")["state"] == "built"

    gate.clear()
    changed_file = tmp_path / "splunk.server-binding.aws.yaml"
    changed_file.write_text(
        (SPLUNK_MINIMAL / "splunk.server-binding.aws.yaml").read_text().replace("t3.xlarge", "t3.medium")
    )
    started = time.monotonic()
    changed = client.post(
        f"/ranges/{record.id}/change",
        json={"location": str(changed_file)},
        headers=_key(),
    )
    assert time.monotonic() - started < 2
    assert changed.status_code == 202
    assert store.get(record.id).state is RangeState.BUILDING
    gate.set()
    assert _until(client, str(record.id), "built")["state"] == "built"

    gate.clear()
    binding = yaml.safe_load((SPLUNK_MINIMAL / "splunk.server-binding.aws.yaml").read_text())
    binding["spec"]["aws"]["instanceType"] = "t3.small"
    sent = client.post(
        f"/ranges/{record.id}/change",
        json={"documents": {"splunk.server-binding.aws.json": json.dumps(binding)}},
        headers=_key(),
    )
    assert sent.status_code == 202
    gate.set()
    assert _until(client, str(record.id), "built")["state"] == "built"
    stored = client.get(f"/ranges/{record.id}", headers=_key()).get_json()["file_contents"]
    assert any("t3.small" in text for text in stored.values())

    for bad in ({"../escape.yaml": "x: 1"}, {"notes.txt": "hello"}, {}):
        refused = client.post(f"/ranges/{record.id}/add", json={"documents": bad}, headers=_key())
        assert refused.status_code == 400
    neither = client.post(f"/ranges/{record.id}/add", json={}, headers=_key())
    assert neither.status_code in (400, 422)

    gate.clear()
    started = time.monotonic()
    removed = client.post(
        f"/ranges/{record.id}/remove",
        json={"files": ["splunk.server.yaml", "splunk-aws.server-binding.yaml"]},
        headers=_key(),
    )
    assert time.monotonic() - started < 2
    assert removed.status_code == 202
    assert removed.get_json()["state"] == "building"
    gate.set()
    assert _until(client, str(record.id), "built")["state"] == "built"


def test_update_destroy_and_upload_report_a_missing_target(client: FlaskClient) -> None:
    range_id = uuid4()
    for action in ("add", "change"):
        response = client.post(
            f"/ranges/{range_id}/{action}",
            json={"location": "/tmp/does-not-exist"},
            headers=_key(),
        )
        assert response.status_code == 404
        assert response.get_json()["success"] is False
        assert "no cyber range" in response.get_json()["error"]

    removed = client.post(
        f"/ranges/{range_id}/remove",
        json={"files": ["ar.network.yaml"]},
        headers=_key(),
    )
    assert removed.status_code == 404

    destroyed = client.post(f"/ranges/{range_id}/destroy", headers=_key())
    assert destroyed.status_code == 404
    assert destroyed.get_json()["action"] == "destroy"

    uploaded = client.post(
        "/images",
        json={"vhd": "/tmp/missing.vhd", "region": "westeurope"},
        headers=_key(),
    )
    assert uploaded.status_code == 400
    assert "not a file" in uploaded.get_json()["error"]


def test_a_template_is_stored_once_and_builds_a_range(
    client: FlaskClient, home_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    documents = [
        document.model_dump(mode="json", by_alias=True, exclude_none=True)
        for document in FileCyberRangeRepository().documents(SPLUNK_MINIMAL)
    ]
    body = {"name": "splunk-minimal", "documents": documents, "files": {"note.txt": "hello"}}

    rejected = client.post("/templates", json={"name": "splunk-minimal", "documents": [{"kind": "Nope"}]}, headers=_key())
    assert rejected.status_code == 400
    assert not (home_root / "templates" / "splunk-minimal").exists()

    created = client.post("/templates", json=body, headers=_key())
    assert created.status_code == 200
    summary = created.get_json()
    info = summary.pop("info")
    assert summary == {"name": "splunk-minimal", "provider": "aws", "network": "ar"}
    assert info["name"] == "splunk-minimal"
    assert info["description"] == ""
    assert UUID(info["id"])
    assert info["date"] == date.today().isoformat()
    assert (home_root / "templates" / "splunk-minimal" / "template.yaml").is_file()
    stored_yaml = next((home_root / "templates" / "splunk-minimal").glob("*.yaml")).read_text()

    duplicate = client.post("/templates", json=body, headers=_key())
    assert duplicate.status_code == 409
    assert next((home_root / "templates" / "splunk-minimal").glob("*.yaml")).read_text() == stored_yaml

    listed = client.get("/templates", headers=_key())
    assert listed.status_code == 200
    names = {item["name"] for item in listed.get_json()["templates"]}
    assert "splunk-minimal" in names
    assert "aws/ar_aws_splunk_minimal" in names

    fetched = client.get("/templates/splunk-minimal", headers=_key())
    assert fetched.status_code == 200
    detail = fetched.get_json()
    assert any(document["kind"] == "Network" for document in detail["documents"])
    assert detail["files"] == {"note.txt": "hello"}
    assert all(name.endswith(".yaml") for name in detail["document_files"])
    assert "template.yaml" not in detail["document_files"]
    assert detail["info"] == info
    assert any("kind: Network\n" in text for text in detail["document_files"].values())
    assert "$PASSWORD$" in json.dumps(detail["documents"])

    from_files = {
        "name": "splunk-files",
        "document_files": {path.name: path.read_text() for path in SPLUNK_MINIMAL.glob("*.yaml")},
        "files": {"setup.sh": "echo hi"},
    }
    assert client.post("/templates", json=from_files, headers=_key()).status_code == 200
    from_files_detail = client.get("/templates/splunk-files", headers=_key()).get_json()
    assert from_files_detail["files"] == {"setup.sh": "echo hi"}
    assert len(from_files_detail["document_files"]) == len(list(SPLUNK_MINIMAL.glob("*.yaml"))) - 1
    shipped_info = yaml.safe_load((SPLUNK_MINIMAL / "template.yaml").read_text())
    assert from_files_detail["info"]["name"] == shipped_info["name"]
    assert from_files_detail["info"]["description"] == shipped_info["description"]
    assert from_files_detail["info"]["id"] != str(shipped_info["id"])

    described = client.post(
        "/templates",
        json={
            **body,
            "name": "described",
            "title": "My lab",
            "description": "For testing",
            "references": ["https://example.com/report/"],
        },
        headers=_key(),
    )
    assert described.status_code == 200
    assert described.get_json()["info"]["references"] == ["https://example.com/report/"]
    assert "references:\n- https://example.com/report/" in (
        home_root / "templates" / "described" / "template.yaml"
    ).read_text()
    bad_link = client.post(
        "/templates", json={**body, "name": "bad-link", "references": ["ftp://x"]}, headers=_key()
    )
    assert bad_link.status_code == 400
    assert "references" in bad_link.get_json()["error"]
    assert described.get_json()["info"]["name"] == "My lab"
    assert described.get_json()["info"]["description"] == "For testing"

    broken = client.post(
        "/templates", json={"name": "broken", "document_files": {"bad.yaml": "kind: [unclosed"}}, headers=_key()
    )
    assert broken.status_code == 400
    assert broken.get_json()["error"].startswith("bad.yaml: line 1")
    assert client.post("/templates", json={"name": "empty"}, headers=_key()).status_code == 422

    missing = client.post("/ranges", json={"template": "missing", "local_state": True}, headers=_key())
    assert missing.status_code == 404

    shipped = client.get("/templates/ar_aws_splunk_minimal", headers=_key())
    assert shipped.status_code == 200
    assert shipped.get_json()["name"] == "aws/ar_aws_splunk_minimal"
    assert shipped.get_json()["provider"] == "aws"
    assert shipped.get_json()["info"]["name"] == shipped_info["name"]
    by_provider = client.get("/templates/aws/ar_aws_splunk_minimal", headers=_key())
    assert by_provider.status_code == 200
    assert by_provider.get_json()["network"] == "ar"

    def run(self, args: list[str], directory: Path, stream: bool = True) -> subprocess.CompletedProcess[str]:
        stdout = ""
        if args[0] == "output":
            stdout = json.dumps({"servers": {"value": {"win": {"private_ip": "10.0.2.11", "public_ip": None}}}})
        return subprocess.CompletedProcess(args, 0, stdout, "")

    monkeypatch.setattr(TerraformProvisioner, "_run", run)
    built = client.post("/ranges", json={"template": "aws/ar_aws_splunk_minimal", "local_state": True}, headers=_key())
    assert built.status_code == 202
    accepted = built.get_json()
    assert accepted["state"] == "building"
    assert accepted["name"] == "ar"
    state = "building"
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        current = client.get(f"/ranges/{accepted['range_id']}", headers=_key())
        state = current.get_json()["state"]
        if state != "building":
            break
        time.sleep(0.05)
    assert state == "built"
    detail = current.get_json()
    assert detail["files"]
    assert set(detail["file_contents"]) == set(detail["files"])
    assert "splunk" in detail["file_contents"]["splunk.server.yaml"]
    kinds = {(document["kind"], document["metadata"]["name"]) for document in detail["documents"]}
    assert {("Network", "ar"), ("Server", "splunk")} <= kinds


def test_documents_that_do_not_parse_are_left_out() -> None:
    from api.service import _readable_documents

    documents = _readable_documents({
        "ar.network.yaml": "apiVersion: v0.1\nkind: Network\nmetadata: {name: ar}\nspec: {}\n",
        "broken.server.yaml": "kind: Server\n  metadata: [\n",
        "user_data/win.ps1": "Write-Host hello",
    })

    assert [document["kind"] for document in documents] == ["Network"]


def test_a_build_waits_for_wireguard_and_continues(client: FlaskClient, monkeypatch: pytest.MonkeyPatch) -> None:
    config_text = "[Interface]\nPrivateKey = test-key\n"
    connected = {"value": False}
    provisioned: list[dict[str, str]] = []

    def run(self, args: list[str], directory: Path, stream: bool = True) -> subprocess.CompletedProcess[str]:
        stdout = ""
        if args[0] == "output":
            stdout = json.dumps({
                "servers": {"value": {"splunk": {"private_ip": "10.0.2.12", "public_ip": None}}},
                "wireguard": {"value": {"public_ip": "203.0.113.10", "private_ip": "10.0.1.99"}},
            })
        return subprocess.CompletedProcess(args, 0, stdout, "")

    def provision_gateway(self, cyber_range, public_ip: str) -> GatewayConfig:
        path = self.home.wireguard_config(cyber_range.id)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(config_text)
        path.chmod(0o600)
        return GatewayConfig(text=config_text, path=path)

    def provision_servers(self, cyber_range, addresses: dict[str, str]) -> None:
        provisioned.append(addresses)

    def vpn_reaches(self, address: str) -> bool:
        return connected["value"]

    monkeypatch.setattr(TerraformProvisioner, "_run", run)
    monkeypatch.setattr(AnsibleGuestProvisioner, "provision_gateway", provision_gateway)
    monkeypatch.setattr(AnsibleGuestProvisioner, "provision_servers", provision_servers)
    monkeypatch.setattr(AnsibleGuestProvisioner, "vpn_reaches", vpn_reaches)

    started = client.post("/ranges", json={"template": "aws/ar_aws_splunk_minimal", "local_state": True}, headers=_key())
    assert started.status_code == 202
    range_id = started.get_json()["range_id"]
    detail = _until(client, range_id, "wait_for_vpn")
    assert detail["wireguard_config"] == config_text
    assert provisioned == []

    early = client.post(f"/ranges/{range_id}/continue", headers=_key())
    assert early.status_code == 409
    assert client.get(f"/ranges/{range_id}", headers=_key()).get_json()["state"] == "wait_for_vpn"

    connected["value"] = True
    continued = client.post(f"/ranges/{range_id}/continue", headers=_key())
    assert continued.status_code == 202
    assert continued.get_json()["state"] == "building"
    finished = _until(client, range_id, "built")
    assert finished["state"] == "built"
    assert provisioned == [{"splunk": "10.0.2.12"}]


def _until(client: FlaskClient, range_id: str, state: str) -> dict:
    deadline = time.monotonic() + 5
    body: dict = {}
    while time.monotonic() < deadline:
        response = client.get(f"/ranges/{range_id}", headers=_key())
        if state == "destroyed" and response.status_code == 404:
            return {"state": "destroyed"}
        body = response.get_json()
        if body.get("state") == state:
            return body
        time.sleep(0.05)
    raise AssertionError(f"range stayed {body.get('state')}")


def test_build_rejects_a_bad_name(client: FlaskClient) -> None:
    response = client.post(
        "/ranges",
        json={"template": "aws/ar_aws_splunk_minimal", "name": "Bad Name"},
        headers=_key(),
    )

    assert response.status_code == 400
    assert "lowercase letter or digit" in response.get_json()["error"]


def test_build_reports_a_missing_template(client: FlaskClient) -> None:
    response = client.post(
        "/ranges", json={"template": "aws/ar_aws_splunk_minimal", "sets": ["not-an-override"]}, headers=_key()
    )

    assert response.status_code == 400
    assert "NAME.PATH=VALUE" in response.get_json()["error"]

    response = client.post("/ranges", json={"template": "missing"}, headers=_key())

    assert response.status_code == 404
    assert "no template named missing" in response.get_json()["error"]


def test_build_refuses_a_path(client: FlaskClient, home_root: Path) -> None:
    template = Path(__file__).resolve().parents[1] / "templates" / "aws" / "ar_aws_splunk_minimal"

    for body in ({"location": str(template)}, {"location": str(template), "template": "aws/ar_aws_splunk_minimal"}):
        response = client.post("/ranges", json=body, headers=_key())
        assert response.status_code == 422
        assert "template only" in json.dumps(response.get_json())

    assert not (home_root / "ranges").exists() or not any((home_root / "ranges").iterdir())


def test_init_replaces_the_key_and_refuses_a_built_range(client: FlaskClient, home_root: Path) -> None:
    config = home_root / "config.yaml"
    original = config.read_text()

    rejected = client.post("/init", json={"user_name": "ada", "password": "short"}, headers=_key())
    assert rejected.status_code == 400
    assert config.read_text() == original

    rotated = client.post("/init", json={"user_name": "Ada", "password": "NewPass1!"}, headers=_key())
    assert rotated.status_code == 200
    stored = yaml.safe_load(config.read_text())
    assert stored["user_name"] == "ada"
    assert stored["password"] == "NewPass1!"
    assert stored["api_key"] == rotated.get_json()["api_key"]
    assert stored["api_key"] != API_KEY
    assert client.get("/ranges", headers=_key()).status_code == 401
    assert client.get("/ranges", headers={"X-API-Key": stored["api_key"]}).status_code == 200

    built = RangeRecord.new(name="ar", provider="aws", location="eu-west-1", source="tmp/ar").transition(
        RangeState.BUILDING
    ).transition(RangeState.BUILT)
    YamlRangeStore(AttackRangeHome(home_root)).create(built)
    before = config.read_text()
    blocked = client.post(
        "/init",
        json={"user_name": "ada", "password": "OtherPass1!"},
        headers={"X-API-Key": stored["api_key"]},
    )
    assert blocked.status_code == 409
    assert str(built.id) in blocked.get_json()["error"]
    assert config.read_text() == before


def test_no_stored_key_tells_the_operator_to_run_init(home_root: Path) -> None:
    app = create_app()
    app.config["TESTING"] = True
    client = app.test_client()

    response = client.get("/ranges", headers={"X-API-Key": API_KEY})

    assert response.status_code == 401
    assert "attack-range init" in response.get_json()["error"]
    assert str(home_root / "config.yaml") in response.get_json()["error"]


def test_local_console_may_call_the_api(client: FlaskClient) -> None:
    origin = "http://127.0.0.1:5173"
    preflight = client.options(
        "/ranges",
        headers={
            "Origin": origin,
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "X-API-Key",
        },
    )
    assert preflight.status_code == 204
    assert preflight.headers["Access-Control-Allow-Origin"] == origin
    assert "X-API-Key" in preflight.headers["Access-Control-Allow-Headers"]

    listed = client.get("/ranges", headers={**_key(), "Origin": origin})
    assert listed.status_code == 200
    assert listed.headers["Access-Control-Allow-Origin"] == origin

    foreign = client.get("/ranges", headers={**_key(), "Origin": "https://example.com"})
    assert "Access-Control-Allow-Origin" not in foreign.headers


def test_configured_console_origin_is_allowed(client: FlaskClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ATTACK_RANGE_CORS_ORIGINS", "https://range.example")
    response = client.get("/ranges", headers={**_key(), "Origin": "https://range.example"})
    assert response.headers["Access-Control-Allow-Origin"] == "https://range.example"


def _key() -> dict[str, str]:
    return {"X-API-Key": API_KEY}
