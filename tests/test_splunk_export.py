"""Raw events exported from the Splunk server of a built range."""

import base64
import json
import urllib.error
import urllib.parse
import urllib.request
from io import BytesIO
from pathlib import Path
from typing import Any, Iterable

import pytest
from flask.testing import FlaskClient

from api.app import create_app
from attack_range.application.cyber_range import CyberRange
from attack_range.domain.entities.range_record import RangeRecord
from attack_range.domain.value_objects.range_state import RangeState
from attack_range_infrastructure import splunk_export
from attack_range_infrastructure.splunk_export import (
    SplunkExportError,
    SplunkTarget,
    export_raw_events,
    normalize_search,
    splunk_target,
)
from attack_range_infrastructure.storage import AttackRangeHome, FileRangeDocuments, YamlRangeStore
from attack_range_infrastructure.storage.file_cyber_range_repository import FileCyberRangeRepository
from conftest import REPO, registered

TEMPLATE = REPO / "templates" / "aws" / "ar_aws_splunk_windows_domain"
ADDRESSES = {"splunk": "10.0.2.10", "win-dc": "10.0.2.12", "win": "10.0.2.14"}
API_KEY = "test-api-key"
TARGET = SplunkTarget(server="splunk", host="10.0.2.10", port=8089, username="admin", password="pw")


def _outputs() -> dict[str, Any]:
    return {"servers": {name: {"private_ip": address} for name, address in ADDRESSES.items()}}


def _stream(*items: dict[str, Any]) -> list[bytes]:
    return [json.dumps(item).encode() + b"\n" for item in items]


def _result(raw: str) -> dict[str, Any]:
    return {"preview": False, "offset": 0, "result": {"_raw": raw, "host": "win"}}


class _Opener:
    def __init__(self, lines: Iterable[bytes]) -> None:
        self.lines = list(lines)
        self.requests: list[urllib.request.Request] = []

    def __call__(self, request: urllib.request.Request, timeout: float) -> Iterable[bytes]:
        self.requests.append(request)
        return iter(self.lines)


@pytest.fixture
def domain_range() -> CyberRange:
    return registered(FileCyberRangeRepository().load(TEMPLATE, "aws"))


@pytest.mark.parametrize(
    ("search", "expected"),
    [
        ("index=win", "search index=win"),
        ("  search index=win ", "search index=win"),
        ("| tstats count where index=*", "| tstats count where index=*"),
        ("Search index=win", "Search index=win"),
    ],
)
def test_a_search_command_is_added_when_missing(search: str, expected: str) -> None:
    assert normalize_search(search) == expected


def test_an_empty_search_is_refused() -> None:
    with pytest.raises(SplunkExportError, match="empty"):
        normalize_search("   ")


def test_the_target_is_the_splunk_role_server_with_its_service_credentials(domain_range: CyberRange) -> None:
    target = splunk_target(domain_range, _outputs())

    assert target.server == "splunk"
    assert target.host == "10.0.2.10"
    assert target.port == 8089
    assert target.username == "admin"
    splunk = next(server for server in domain_range.servers if server.metadata.name == "splunk")
    assert target.password == splunk.spec.services[0].password


def test_the_target_needs_an_address_and_a_splunk_server(domain_range: CyberRange) -> None:
    with pytest.raises(SplunkExportError, match="no address"):
        splunk_target(domain_range, {})
    with pytest.raises(SplunkExportError, match="not a Splunk server"):
        splunk_target(domain_range, _outputs(), "win")


def test_the_raw_text_of_each_event_is_returned() -> None:
    opener = _Opener(
        _stream(_result("first"), {"preview": False, "lastrow": True}, _result("second"))
        + [b"\n", b"not json\n"]
    )

    exported = export_raw_events(TARGET, "index=win", "-1h", "now", 10, opener=opener)

    assert exported.events == ["first", "second"]
    assert exported.search == "search index=win"
    request = opener.requests[0]
    assert request.full_url == "https://10.0.2.10:8089/services/search/jobs/export"
    form = urllib.parse.parse_qs(request.data.decode())  # type: ignore[union-attr]
    assert form["search"] == ["search index=win"]
    assert form["earliest_time"] == ["-1h"]
    assert form["output_mode"] == ["json"]
    assert form["count"] == ["10"]
    assert request.get_header("Authorization", "").startswith("Basic ")


def test_the_export_stops_at_max_results() -> None:
    opener = _Opener(_stream(*(_result(f"event {n}") for n in range(5))))

    exported = export_raw_events(TARGET, "index=win", "-1h", "now", 3, opener=opener)

    assert exported.events == ["event 0", "event 1", "event 2"]


def test_a_fatal_message_fails_the_export() -> None:
    opener = _Opener(_stream({"messages": [{"type": "FATAL", "text": "Unknown search command 'foo'."}]}))

    with pytest.raises(SplunkExportError, match="Unknown search command"):
        export_raw_events(TARGET, "| foo", "-1h", "now", 10, opener=opener)


def test_http_errors_are_reported() -> None:
    def refused(request: urllib.request.Request, timeout: float) -> Iterable[bytes]:
        raise urllib.error.HTTPError(request.full_url, 401, "Unauthorized", {}, BytesIO(b""))  # type: ignore[arg-type]

    def unreachable(request: urllib.request.Request, timeout: float) -> Iterable[bytes]:
        raise urllib.error.URLError("timed out")

    with pytest.raises(SplunkExportError, match="credentials") as denied:
        export_raw_events(TARGET, "index=win", "-1h", "now", 10, opener=refused)
    with pytest.raises(SplunkExportError, match="VPN") as down:
        export_raw_events(TARGET, "index=win", "-1h", "now", 10, opener=unreachable)
    assert denied.value.status == 502
    assert down.value.status == 502


# API


@pytest.fixture
def client(home_root: Path) -> FlaskClient:
    config = home_root / "config.yaml"
    config.write_text(config.read_text() + f"api_key: {API_KEY}\n")
    app = create_app()
    app.config["TESTING"] = True
    return app.test_client()


def _range(home_root: Path, state: RangeState = RangeState.BUILT) -> RangeRecord:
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


def test_the_api_exports_raw_events(client: FlaskClient, home_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    record = _range(home_root)
    opener = _Opener(_stream(_result("a"), _result("b")))
    monkeypatch.setattr(splunk_export, "_open", opener)

    response = client.post(
        f"/ranges/{record.id}/splunk/export",
        json={"search": "index=win", "earliest_time": "-1h", "max_results": 2},
        headers=_key(),
    )

    assert response.status_code == 200, response.get_json()
    body = response.get_json()
    assert body["events"] == ["a", "b"]
    assert body["event_count"] == 2
    assert body["truncated"] is True
    assert body["server"] == "splunk"
    assert body["splunk_host"] == "10.0.2.10"
    assert body["latest_time"] == "now"
    user, password = base64.b64decode(opener.requests[0].get_header("Authorization").split()[1]).decode().split(":", 1)
    assert user == "admin"
    assert password and "$PASSWORD$" not in password


def test_the_api_refuses_bad_exports(client: FlaskClient, home_root: Path) -> None:
    record = _range(home_root)
    building = _range(home_root, RangeState.BUILDING)

    missing = client.post(f"/ranges/{record.id}/splunk/export", json={}, headers=_key())
    too_many = client.post(f"/ranges/{record.id}/splunk/export", json={"search": "x", "max_results": 50001}, headers=_key())
    not_splunk = client.post(f"/ranges/{record.id}/splunk/export", json={"search": "x", "server": "win"}, headers=_key())
    busy = client.post(f"/ranges/{building.id}/splunk/export", json={"search": "x"}, headers=_key())

    assert missing.status_code == 422
    assert too_many.status_code == 422
    assert not_splunk.status_code == 400
    assert busy.status_code == 409
