"""Commands write a live log to the home folder that the API serves to the web console."""

import json
import subprocess
import threading
import time
from pathlib import Path

import pytest
from flask.testing import FlaskClient

from api.app import create_app
from attack_range.application.provisioner import ProvisionLog
from attack_range_infrastructure.guests import AnsibleGuestProvisioner
from attack_range_infrastructure.logs import FileLog, LogFolder, LogNotFound
from attack_range_infrastructure.terraform import TerraformProvisioner

API_KEY = "test-api-key"


class Lines(ProvisionLog):
    def __init__(self) -> None:
        self.lines: list[str] = []

    def line(self, text: str) -> None:
        self.lines.append(text)


@pytest.fixture
def client(home_root: Path) -> FlaskClient:
    config = home_root / "config.yaml"
    config.write_text(config.read_text() + f"api_key: {API_KEY}\n")
    app = create_app()
    app.config["TESTING"] = True
    return app.test_client()


def _key() -> dict[str, str]:
    return {"X-API-Key": API_KEY}


def test_lines_before_open_are_kept_and_the_closing_line_has_the_outcome(tmp_path: Path) -> None:
    inner = Lines()
    log = FileLog(inner)
    folder = LogFolder(tmp_path / "logs")
    log.line("loading documents")
    path = folder.new_path("build")

    with log.session(path, "build", "ar (1234)") as outcome:
        log.line("terraform apply")
        outcome.status, outcome.error = "build_failed", "apply failed\nsee above"
    log.line("after close")

    text = path.read_text().splitlines()
    assert text[0].endswith("=== attack-range build ar (1234) started ===")
    assert [line.split(" ", 1)[1] for line in text[1:3]] == ["loading documents", "terraform apply"]
    assert text[-1].endswith("=== attack-range build finished: build_failed: apply failed see above ===")
    assert "after close" not in path.read_text()
    assert inner.lines == ["loading documents", f"log: {path}", "terraform apply", "after close"]

    (info,) = folder.list()
    assert (info.id, info.action, info.subject, info.finished, info.status, info.error) == (
        path.stem, "build", "ar (1234)", True, "build_failed", "apply failed see above",
    )


def test_an_exception_closes_the_log_as_interrupted(tmp_path: Path) -> None:
    log = FileLog()
    path = LogFolder(tmp_path).new_path("destroy")

    with pytest.raises(KeyboardInterrupt):
        with log.session(path, "destroy", "ar"):
            raise KeyboardInterrupt()

    assert path.read_text().splitlines()[-1].endswith("finished: interrupted: KeyboardInterrupt ===")


def test_reading_follows_a_running_log_by_offset(tmp_path: Path) -> None:
    folder = LogFolder(tmp_path)
    log = FileLog()
    path = folder.new_path("upload", "disk image.vhd")
    assert path.stem.endswith("-upload-disk-image.vhd")
    log.open(path, "upload", "disk image.vhd")

    first = folder.read(path.stem)
    assert not first.finished and "started" in first.text
    log.line("uploading the VHD")
    second = folder.read(path.stem, first.offset)
    assert second.text.endswith("uploading the VHD\n")
    log.close("succeeded")
    third = folder.read(path.stem, second.offset)
    assert (third.finished, third.status, third.offset) == (True, "succeeded", third.size)
    assert folder.read(path.stem, 10_000_000).text == ""


def test_a_partial_read_ends_on_a_whole_line(tmp_path: Path) -> None:
    folder = LogFolder(tmp_path)
    log = FileLog()
    path = folder.new_path("build")
    with log.session(path, "build", "ar"):
        for index in range(50):
            log.line(f"line {index}")

    chunk = folder.read(path.stem, 0, limit=200)
    assert chunk.text.endswith("\n") and chunk.offset < chunk.size
    rest = folder.read(path.stem, chunk.offset)
    assert (chunk.text + rest.text) == path.read_text()


@pytest.mark.parametrize("log_id", ["../config", "20261203T100000Z-build/../../x", "nope"])
def test_unknown_or_unsafe_log_ids_are_refused(tmp_path: Path, log_id: str) -> None:
    with pytest.raises(LogNotFound):
        LogFolder(tmp_path).read(log_id)


def test_new_paths_do_not_collide(tmp_path: Path) -> None:
    folder = LogFolder(tmp_path)
    first = folder.new_path("build")
    first.touch()

    assert folder.new_path("build").stem == f"{first.stem}-2"


def test_api_build_writes_a_range_log_the_console_can_follow(
    client: FlaskClient, home_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def run(self, args: list[str], directory: Path, stream: bool = True) -> subprocess.CompletedProcess[str]:
        self.log.line(f"terraform {args[0]}")
        stdout = ""
        if args[0] == "output":
            stdout = json.dumps({"servers": {"value": {"splunk": {"private_ip": "10.0.2.10", "public_ip": None}}}})
        return subprocess.CompletedProcess(args, 0, stdout, "")

    def provision_servers(self, cyber_range, addresses: dict[str, str]) -> None:
        self.log.line("[splunk] ansible-playbook")

    monkeypatch.setattr(TerraformProvisioner, "_run", run)
    monkeypatch.setattr(AnsibleGuestProvisioner, "provision_servers", provision_servers)
    accepted = client.post(
        "/ranges", json={"template": "aws/ar_aws_splunk_minimal", "local_state": True}, headers=_key()
    ).get_json()
    range_id, log_id = accepted["range_id"], accepted["log_id"]

    deadline = time.monotonic() + 5
    chunk: dict = {"finished": False}
    text = ""
    offset = 0
    while time.monotonic() < deadline and not chunk["finished"]:
        response = client.get(f"/ranges/{range_id}/logs/{log_id}?offset={offset}", headers=_key())
        assert response.status_code == 200
        chunk = response.get_json()
        text += chunk["text"]
        offset = chunk["offset"]
        time.sleep(0.02)

    assert chunk["status"] == "built", text
    assert "terraform apply" in text and "[splunk] ansible-playbook" in text
    assert (home_root / "ranges" / range_id / "logs" / f"{log_id}.log").is_file()
    listed = client.get(f"/ranges/{range_id}/logs", headers=_key()).get_json()["logs"]
    assert [(log["id"], log["action"], log["finished"]) for log in listed] == [(log_id, "build", True)]
    assert client.get(f"/ranges/{range_id}/logs/..%2Fconfig", headers=_key()).status_code == 404


def test_api_image_upload_runs_in_the_background_with_a_log(
    client: FlaskClient, tmp_path: Path, home_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    release = threading.Event()

    def upload(self, image) -> str:
        self._log.line("uploading the VHD")
        release.wait(5)
        return "/subscriptions/x/images/disk"

    monkeypatch.setattr("attack_range_infrastructure.azure_images.AzureCliImageUploader.upload", upload)
    vhd = tmp_path / "disk.vhd"
    vhd.write_bytes(b"\0" * 1024)

    response = client.post("/images", json={"vhd": str(vhd), "region": "westeurope"}, headers=_key())
    assert response.status_code == 202
    log_id = response.get_json()["log_id"]
    assert (home_root / "logs" / "images" / f"{log_id}.log").is_file()

    running = client.get(f"/images/logs/{log_id}", headers=_key()).get_json()
    assert running["finished"] is False
    release.set()
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and not running["finished"]:
        running = client.get(f"/images/logs/{log_id}", headers=_key()).get_json()
        time.sleep(0.02)

    assert (running["finished"], running["status"]) == (True, "succeeded")
    assert "uploading the VHD" in running["text"]
    (listed,) = client.get("/images/logs", headers=_key()).get_json()["logs"]
    assert (listed["action"], listed["subject"]) == ("upload", str(vhd))


def test_cli_build_and_destroy_write_range_logs(
    home_root: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from cli.main import main

    def run(self, args: list[str], directory: Path, stream: bool = True) -> subprocess.CompletedProcess[str]:
        self.log.line(f"terraform {args[0]}")
        stdout = json.dumps({"servers": {"value": {}}}) if args[0] == "output" else ""
        return subprocess.CompletedProcess(args, 0, stdout, "")

    monkeypatch.setattr(TerraformProvisioner, "_run", run)
    monkeypatch.setattr(AnsibleGuestProvisioner, "provision_servers", lambda self, cyber_range, addresses: None)
    template = Path(__file__).resolve().parents[1] / "templates" / "aws" / "ar_aws_splunk_minimal"

    with pytest.raises(SystemExit) as built:
        main(["build", str(template), "--local-state"])
    assert built.value.code == 0
    (range_dir,) = (home_root / "ranges").iterdir()
    (log_file,) = (range_dir / "logs").glob("*-build.log")
    text = log_file.read_text()
    assert "terraform apply" in text
    assert text.splitlines()[-1].endswith("finished: built ===")
    assert f"log: {log_file}" in capsys.readouterr().out
