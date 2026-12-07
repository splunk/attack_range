"""The perimeter of a built range can be changed in place, without a modified file."""

import json
import subprocess
import time
from pathlib import Path

import pytest
from flask.testing import FlaskClient

from api.app import create_app
from attack_range_infrastructure.guests import AnsibleGuestProvisioner
from attack_range_infrastructure.terraform import TerraformProvisioner

API_KEY = "test-api-key"
HEADERS = {"X-API-Key": API_KEY}


@pytest.fixture
def client(home_root: Path, monkeypatch: pytest.MonkeyPatch) -> FlaskClient:
    def run(self, args: list[str], directory: Path, stream: bool = True) -> subprocess.CompletedProcess[str]:
        stdout = json.dumps({"servers": {"value": {}}}) if args[0] == "output" else ""
        return subprocess.CompletedProcess(args, 0, stdout, "")

    monkeypatch.setattr(TerraformProvisioner, "_run", run)
    monkeypatch.setattr(AnsibleGuestProvisioner, "provision_servers", lambda self, cyber_range, addresses: None)
    config = home_root / "config.yaml"
    config.write_text(config.read_text() + f"api_key: {API_KEY}\n")
    app = create_app()
    app.config["TESTING"] = True
    return app.test_client()


def _wait(client: FlaskClient, range_id: str) -> dict:
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        detail = client.get(f"/ranges/{range_id}", headers=HEADERS).get_json()
        if detail["state"] not in ("created", "building"):
            return detail
        time.sleep(0.02)
    raise AssertionError("range did not finish")


def test_api_changes_the_perimeter_with_sets_only(client: FlaskClient, home_root: Path) -> None:
    accepted = client.post(
        "/ranges", json={"template": "aws/ar_aws_splunk_minimal", "local_state": True}, headers=HEADERS
    ).get_json()
    range_id = accepted["range_id"]
    assert _wait(client, range_id)["network"]["perimeter"] == ["0.0.0.0/0"]

    response = client.post(
        f"/ranges/{range_id}/change",
        json={"sets": ['ar.spec.perimeter={"sources": ["198.51.100.4/32", "203.0.113.0/24"]}']},
        headers=HEADERS,
    )
    assert response.status_code == 202, response.get_json()
    assert response.get_json()["action"] == "update"

    detail = _wait(client, range_id)
    assert detail["state"] == "built", detail
    assert detail["network"]["perimeter"] == ["198.51.100.4/32", "203.0.113.0/24"]
    stored = "\n".join(path.read_text() for path in (home_root / "ranges" / range_id).rglob("*.yaml"))
    assert "198.51.100.4/32" in stored


def test_api_refuses_an_invalid_perimeter_and_an_empty_change(client: FlaskClient) -> None:
    range_id = client.post(
        "/ranges", json={"template": "aws/ar_aws_splunk_minimal", "local_state": True}, headers=HEADERS
    ).get_json()["range_id"]
    _wait(client, range_id)

    inside = client.post(
        f"/ranges/{range_id}/change",
        json={"sets": ['ar.spec.perimeter={"sources": ["10.0.2.0/24"]}']},
        headers=HEADERS,
    )
    assert inside.status_code == 400 and "inside the address space" in inside.get_json()["error"]
    assert client.post(f"/ranges/{range_id}/change", json={}, headers=HEADERS).status_code in (400, 422)


def test_api_build_replaces_the_template_perimeter(client: FlaskClient) -> None:
    range_id = client.post(
        "/ranges",
        json={
            "template": "aws/ar_aws_splunk_minimal",
            "local_state": True,
            "sets": ['*.spec.perimeter={"sources": ["198.51.100.4/32"]}'],
        },
        headers=HEADERS,
    ).get_json()["range_id"]

    assert _wait(client, range_id)["network"]["perimeter"] == ["198.51.100.4/32"]
