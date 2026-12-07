"""Sharing a range: perimeter rules, peer addresses, and the share and unshare API end to end."""

import json
import subprocess
import time
from ipaddress import IPv4Network
from pathlib import Path

import pytest
import yaml
from flask.testing import FlaskClient

from api.app import create_app
from attack_range.application.guest_provisioner import SharedPeer
from attack_range.use_cases.share import (
    ANYWHERE,
    ShareError,
    checked_peer_name,
    parse_source,
    perimeter_with,
    perimeter_without,
)
from attack_range_infrastructure.guests import AnsibleGuestProvisioner
from attack_range_infrastructure.terraform import TerraformProvisioner
from attack_range_infrastructure.terraform.wireguard import load_gateway, next_peer_address, role_variables

API_KEY = "test-api-key"
HEADERS = {"X-API-Key": API_KEY}
SPACE = IPv4Network("10.0.0.0/16")


def _peer(name: str, source: str, added: bool = True) -> SharedPeer:
    return SharedPeer(name=name, address="10.255.255.3/32", source=source, added_source=added, created_at="")


def test_a_bare_address_is_a_host_and_zero_means_anywhere() -> None:
    assert parse_source("198.51.100.4") == IPv4Network("198.51.100.4/32")
    assert parse_source(" 198.51.100.0/24 ") == IPv4Network("198.51.100.0/24")
    assert parse_source("0.0.0.0") == ANYWHERE
    assert parse_source("0.0.0.0/0") == ANYWHERE
    for bad in ("", "198.51.100.4/33", "198.51.100.1/24", "example.com"):
        with pytest.raises(ShareError):
            parse_source(bad)


def test_share_names_must_be_safe_file_names() -> None:
    assert checked_peer_name("alice-2") == "alice-2"
    for bad in ("Alice", "-alice", "alice-", "a/b", "", "x" * 33, "client1", "server"):
        with pytest.raises(ShareError):
            checked_peer_name(bad)


def test_the_perimeter_grows_only_when_it_does_not_admit_the_source() -> None:
    own = [IPv4Network("198.51.100.0/24")]

    assert perimeter_with(None, IPv4Network("203.0.113.7/32")) is None
    assert perimeter_with(own, IPv4Network("198.51.100.4/32")) is None
    assert perimeter_with([ANYWHERE], IPv4Network("203.0.113.7/32")) is None
    assert perimeter_with(own, IPv4Network("203.0.113.7/32")) == [*own, IPv4Network("203.0.113.7/32")]
    assert perimeter_with(own, ANYWHERE) == [*own, ANYWHERE]


def test_unshare_closes_only_a_source_that_the_share_opened_and_no_one_else_uses() -> None:
    sources = [IPv4Network("198.51.100.4/32"), IPv4Network("203.0.113.7/32")]
    bob = _peer("bob", "203.0.113.7/32")

    assert perimeter_without(sources, bob, []) == [IPv4Network("198.51.100.4/32")]
    assert perimeter_without(sources, _peer("bob", "203.0.113.7/32", added=False), []) is None
    assert perimeter_without(sources, bob, [_peer("carol", "203.0.113.7/32")]) is None
    assert perimeter_without([IPv4Network("203.0.113.7/32")], bob, []) is None
    assert perimeter_without(None, bob, []) is None


def test_peers_get_addresses_after_the_gateway_and_the_operator() -> None:
    assert next_peer_address(SPACE, []) == "10.255.255.3/32"
    assert next_peer_address(SPACE, ["10.255.255.3/32"]) == "10.255.255.4/32"
    assert next_peer_address(SPACE, ["10.255.255.4/32"]) == "10.255.255.3/32"


def test_role_variables_list_every_peer_and_the_revoked_ones() -> None:
    server, _ = load_gateway("aws")
    values = role_variables(
        server, SPACE, "203.0.113.10", "aws", peers=[("alice", "10.255.255.3/32")], revoked=["bob"]
    )

    assert values["vpn_clients"] == [
        {"name": "client1", "address": "10.255.255.2/32"},
        {"name": "alice", "address": "10.255.255.3/32"},
    ]
    assert values["vpn_revoked_clients"] == ["bob"]


class FakeGateway:
    """Stands in for ansible-playbook on the gateway. get_config writes one file per client."""

    def __init__(self) -> None:
        self.deploys: list[dict] = []

    def run(self, provisioner: AnsibleGuestProvisioner, directory: Path, action: str, *, retry: bool) -> None:
        values = yaml.safe_load((directory / "vars.yml").read_text())
        if action == "deploy":
            self.deploys.append(values)
            return
        target = Path(values["client_config_local_dir"])
        target.mkdir(parents=True, exist_ok=True)
        for client in values["vpn_clients"]:
            (target / f"{client['name']}.conf").write_text(
                f"[Interface]\nAddress = {client['address']}\nPrivateKey = key-of-{client['name']}\n"
                "\n[Peer]\nEndpoint = placeholder\n"
            )


@pytest.fixture
def gateway(monkeypatch: pytest.MonkeyPatch) -> FakeGateway:
    fake = FakeGateway()
    monkeypatch.setattr(
        AnsibleGuestProvisioner, "_ansible", lambda self, directory, action, retry: fake.run(self, directory, action, retry=retry)
    )
    monkeypatch.setattr(AnsibleGuestProvisioner, "provision_servers", lambda self, cyber_range, addresses: None)
    monkeypatch.setattr(AnsibleGuestProvisioner, "vpn_reaches", lambda self, address: True)
    return fake


@pytest.fixture
def client(home_root: Path, monkeypatch: pytest.MonkeyPatch, gateway: FakeGateway) -> FlaskClient:
    outputs = {
        "servers": {"value": {}},
        "wireguard": {"value": {"public_ip": "203.0.113.10", "private_ip": "10.0.1.4"}},
    }

    def run(self, args: list[str], directory: Path, stream: bool = True) -> subprocess.CompletedProcess[str]:
        stdout = json.dumps(outputs) if args[0] == "output" else ""
        return subprocess.CompletedProcess(args, 0, stdout, "")

    monkeypatch.setattr(TerraformProvisioner, "_run", run)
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


def _built_range(client: FlaskClient, perimeter: list[str]) -> str:
    range_id = client.post(
        "/ranges",
        json={
            "template": "aws/ar_aws_splunk_minimal",
            "local_state": True,
            "sets": [f'*.spec.perimeter={json.dumps({"sources": perimeter})}'],
        },
        headers=HEADERS,
    ).get_json()["range_id"]
    assert _wait(client, range_id)["state"] == "wait_for_vpn"
    assert client.post(f"/ranges/{range_id}/continue", headers=HEADERS).status_code == 202
    detail = _wait(client, range_id)
    assert detail["state"] == "built", detail
    return range_id


def test_share_opens_the_perimeter_and_hands_out_a_new_configuration(
    client: FlaskClient, home_root: Path, gateway: FakeGateway
) -> None:
    range_id = _built_range(client, ["198.51.100.4/32"])

    response = client.post(
        f"/ranges/{range_id}/share", json={"name": "alice", "source": "203.0.113.7"}, headers=HEADERS
    )
    assert response.status_code == 202, response.get_json()
    assert response.get_json()["action"] == "share"

    detail = _wait(client, range_id)
    assert detail["state"] == "built", detail
    assert detail["network"]["perimeter"] == ["198.51.100.4/32", "203.0.113.7/32"]
    assert detail["wireguard_config"] is not None, "the operator keeps their configuration"
    [alice] = detail["shares"]
    assert alice["name"] == "alice"
    assert alice["address"] == "10.255.255.3/32"
    assert alice["source"] == "203.0.113.7/32"
    assert alice["added_source"] is True
    assert "PrivateKey = key-of-alice" in alice["config"]
    assert "Endpoint = 203.0.113.10:51820" in alice["config"]
    assert [client["name"] for client in gateway.deploys[-1]["vpn_clients"]] == ["client1", "alice"]
    stored = home_root / "ranges" / range_id / "wireguard" / "peers"
    assert (stored / "alice.conf").stat().st_mode & 0o777 == 0o600


def test_a_covered_source_adds_only_the_peer_and_names_must_be_unique(
    client: FlaskClient, gateway: FakeGateway
) -> None:
    range_id = _built_range(client, ["198.51.100.0/24"])

    assert client.post(
        f"/ranges/{range_id}/share", json={"name": "bob", "source": "198.51.100.9"}, headers=HEADERS
    ).status_code == 202
    detail = _wait(client, range_id)
    assert detail["state"] == "built"
    assert detail["network"]["perimeter"] == ["198.51.100.0/24"]
    assert detail["shares"][0]["added_source"] is False

    again = client.post(
        f"/ranges/{range_id}/share", json={"name": "bob", "source": "198.51.100.9"}, headers=HEADERS
    )
    assert again.status_code == 400 and "already shared" in again.get_json()["error"]
    inside = client.post(
        f"/ranges/{range_id}/share", json={"name": "eve", "source": "10.0.1.5"}, headers=HEADERS
    )
    assert inside.status_code == 400 and "inside the range address space" in inside.get_json()["error"]


def test_share_from_anywhere_then_unshare_revokes_keys_and_closes_the_perimeter(
    client: FlaskClient, home_root: Path, gateway: FakeGateway
) -> None:
    range_id = _built_range(client, ["198.51.100.4/32"])
    assert client.post(
        f"/ranges/{range_id}/share", json={"name": "carol", "source": "0.0.0.0"}, headers=HEADERS
    ).status_code == 202
    assert _wait(client, range_id)["network"]["perimeter"] == ["198.51.100.4/32", "0.0.0.0/0"]

    response = client.post(f"/ranges/{range_id}/unshare", json={"name": "carol"}, headers=HEADERS)
    assert response.status_code == 202, response.get_json()
    detail = _wait(client, range_id)
    assert detail["state"] == "built", detail
    assert detail["network"]["perimeter"] == ["198.51.100.4/32"]
    assert detail["shares"] == []
    assert gateway.deploys[-1]["vpn_revoked_clients"] == ["carol"]
    assert [client["name"] for client in gateway.deploys[-1]["vpn_clients"]] == ["client1"]
    assert not (home_root / "ranges" / range_id / "wireguard" / "peers" / "carol.conf").exists()

    missing = client.post(f"/ranges/{range_id}/unshare", json={"name": "carol"}, headers=HEADERS)
    assert missing.status_code == 400 and "not shared" in missing.get_json()["error"]


def test_a_failed_gateway_run_fails_the_range_until_a_share_succeeds(
    client: FlaskClient, gateway: FakeGateway, monkeypatch: pytest.MonkeyPatch
) -> None:
    from attack_range.application.provisioner import ProvisionerError

    range_id = _built_range(client, ["198.51.100.0/24"])
    working = AnsibleGuestProvisioner._ansible

    def broken(self, directory: Path, action: str, retry: bool) -> None:
        raise ProvisionerError("gateway unreachable")

    monkeypatch.setattr(AnsibleGuestProvisioner, "_ansible", broken)
    client.post(f"/ranges/{range_id}/share", json={"name": "dave", "source": "198.51.100.7"}, headers=HEADERS)
    failed = _wait(client, range_id)
    assert failed["state"] == "build_failed"
    assert "gateway unreachable" in failed["error"]
    assert failed["shares"] == []

    monkeypatch.setattr(AnsibleGuestProvisioner, "_ansible", working)
    client.post(f"/ranges/{range_id}/share", json={"name": "dave", "source": "198.51.100.7"}, headers=HEADERS)
    recovered = _wait(client, range_id)
    assert recovered["state"] == "built", recovered
    assert [share["name"] for share in recovered["shares"]] == ["dave"]
