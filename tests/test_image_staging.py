"""Receiving a picked image from the browser in chunks."""

import hashlib
import os
from pathlib import Path

import pytest
from flask.testing import FlaskClient

from api import staging
from api.app import create_app
from attack_range_infrastructure.storage import AttackRangeHome

API_KEY = "test-api-key"


@pytest.fixture
def client(home_root: Path) -> FlaskClient:
    config = home_root / "config.yaml"
    config.write_text(config.read_text() + f"api_key: {API_KEY}\n")
    app = create_app()
    app.config["TESTING"] = True
    return app.test_client()


def _key() -> dict[str, str]:
    return {"X-API-Key": API_KEY}


def _fingerprint(data: bytes, name: str) -> dict:
    sample = staging.SAMPLE_BYTES
    return {
        "name": name,
        "size": len(data),
        "head_sha256": hashlib.sha256(data[:sample]).hexdigest(),
        "tail_sha256": hashlib.sha256(data[max(0, len(data) - sample):]).hexdigest(),
    }


@pytest.fixture
def image_bytes() -> bytes:
    return os.urandom(staging.SAMPLE_BYTES * 2 + 12345)


def test_a_file_from_another_machine_arrives_in_chunks_and_resumes(
    client: FlaskClient, home_root: Path, image_bytes: bytes
) -> None:
    body = _fingerprint(image_bytes, "disk.vhd")
    started = client.post("/images/uploads", json=body, headers=_key())
    assert started.status_code == 200
    upload = started.get_json()
    assert upload["received"] == 0 and not upload["complete"]

    half = len(image_bytes) // 2
    first = client.put(
        f"/images/uploads/{upload['upload_id']}?offset=0", data=image_bytes[:half], headers=_key()
    )
    assert first.status_code == 200
    assert first.get_json()["received"] == half

    again = client.put(f"/images/uploads/{upload['upload_id']}?offset=0", data=image_bytes[:half], headers=_key())
    assert again.status_code == 409

    resumed = client.post("/images/uploads", json=body, headers=_key())
    assert resumed.get_json()["upload_id"] == upload["upload_id"]
    assert resumed.get_json()["received"] == half

    rest = client.put(
        f"/images/uploads/{upload['upload_id']}?offset={half}", data=image_bytes[half:], headers=_key()
    )
    done = rest.get_json()
    assert rest.status_code == 200 and done["complete"]
    assert Path(done["path"]).read_bytes() == image_bytes
    assert staging.staged_upload_of(AttackRangeHome(home_root), Path(done["path"])) == upload["upload_id"]

    assert client.delete(f"/images/uploads/{upload['upload_id']}", headers=_key()).status_code == 204
    assert not Path(done["path"]).exists()
    assert client.get(f"/images/uploads/{upload['upload_id']}", headers=_key()).status_code == 404


def test_a_received_file_that_differs_from_its_fingerprint_is_refused(
    client: FlaskClient, image_bytes: bytes
) -> None:
    upload = client.post("/images/uploads", json=_fingerprint(image_bytes, "disk.vhd"), headers=_key()).get_json()
    other = os.urandom(len(image_bytes))
    response = client.put(f"/images/uploads/{upload['upload_id']}?offset=0", data=other, headers=_key())
    assert response.status_code == 422
    assert client.get(f"/images/uploads/{upload['upload_id']}", headers=_key()).get_json()["received"] == 0


@pytest.mark.parametrize("name", ["../disk.vhd", "notes.txt", ".hidden.vhd"])
def test_only_plain_vhd_names_are_accepted(client: FlaskClient, image_bytes: bytes, name: str) -> None:
    response = client.post("/images/uploads", json=_fingerprint(image_bytes, name), headers=_key())
    assert response.status_code == 400


def test_a_chunk_past_the_declared_size_is_refused(client: FlaskClient) -> None:
    data = os.urandom(1000)
    upload = client.post("/images/uploads", json=_fingerprint(data, "disk.vhd"), headers=_key()).get_json()
    response = client.put(f"/images/uploads/{upload['upload_id']}?offset=0", data=data + b"extra", headers=_key())
    assert response.status_code == 400
    assert client.get(f"/images/uploads/{upload['upload_id']}", headers=_key()).get_json()["received"] == 0


def test_unknown_upload_ids_are_not_found(client: FlaskClient) -> None:
    assert client.get("/images/uploads/not-an-id", headers=_key()).status_code == 404
    assert client.put("/images/uploads/" + "a" * 32 + "?offset=0", data=b"x", headers=_key()).status_code == 404
