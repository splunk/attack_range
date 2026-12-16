"""Upload of a static site to the `$web` container of the storage account Terraform created."""

import io
import os
import subprocess
import tempfile
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any, Callable

from attack_range.application.cyber_range import CyberRange
from attack_range.application.provisioner import NullProvisionLog, ProvisionerError, ProvisionLog
from attack_range.domain.entities import ManagedService

CONTAINER = "$web"
TIMEOUT_SECONDS = 900

AzRunner = Callable[[list[str]], subprocess.CompletedProcess[str]]


def _run_az(arguments: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["az", *arguments], check=False, capture_output=True, text=True, timeout=TIMEOUT_SECONDS
    )


def _extract(archive: bytes, directory: Path) -> int:
    """Write the archive's files under `directory`. Returns the number of files."""
    count = 0
    with zipfile.ZipFile(io.BytesIO(archive)) as files:
        for info in files.infolist():
            if info.is_dir():
                continue
            relative = PurePosixPath(info.filename)
            if relative.is_absolute() or ".." in relative.parts:
                raise ProvisionerError(f"site archive has an unsafe path '{info.filename}'")
            target = directory.joinpath(*relative.parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(files.read(info))
            count += 1
    return count


class AzureStaticWebsiteDeployer:
    """Uploads the files with `az storage blob upload-batch`, replacing what the container holds.

    The CLI looks up the account key with the signed-in identity, so no data-plane role
    assignment is needed. The subscription is ARM_SUBSCRIPTION_ID or AZURE_SUBSCRIPTION_ID,
    as for Terraform, or else the CLI's default.
    """

    def __init__(self, log: ProvisionLog | None = None, run: AzRunner = _run_az) -> None:
        self._log = log or NullProvisionLog()
        self._run = run

    def deploy(self, cyber_range: CyberRange, service: ManagedService, attributes: dict[str, Any], archive: bytes) -> None:
        name = service.metadata.name
        account = attributes.get("account_name")
        if not account:
            raise ProvisionerError(f"managed service '{name}' has no storage account name in the outputs")
        with tempfile.TemporaryDirectory(prefix="attack-range-site-") as temporary:
            source = Path(temporary)
            count = _extract(archive, source)
            self._log.line(f"static website {name}: uploading {count} files to {account}/{CONTAINER}")
            arguments = [
                "storage", "blob", "upload-batch",
                "--account-name", str(account),
                "--destination", CONTAINER,
                "--source", str(source),
                "--overwrite",
                "--auth-mode", "key",
                "--only-show-errors",
                "--output", "none",
            ]
            subscription = os.environ.get("ARM_SUBSCRIPTION_ID") or os.environ.get("AZURE_SUBSCRIPTION_ID")
            if subscription:
                arguments += ["--subscription", subscription]
            try:
                completed = self._run(arguments)
            except (OSError, subprocess.TimeoutExpired) as error:
                raise ProvisionerError(f"static website upload of '{name}' failed: {error}") from error
        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout or "").strip()
            raise ProvisionerError(f"static website upload of '{name}' failed: {detail}")
        self._log.line(f"static website {name}: deployed {attributes.get('url', '')}")
