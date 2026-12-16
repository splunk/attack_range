"""Upload of a static site to the Cloud Storage bucket Terraform created."""

import io
import mimetypes
import zipfile
from pathlib import PurePosixPath
from typing import Any, Callable, Optional

from attack_range.application.cyber_range import CyberRange
from attack_range.application.provisioner import NullProvisionLog, ProvisionerError, ProvisionLog
from attack_range.domain.entities import ManagedService

ClientFactory = Callable[[Optional[str]], Any]


def _storage_client(project: Optional[str]) -> Any:
    from google.cloud import storage

    return storage.Client(project=project)


def _files(archive: bytes) -> dict[str, bytes]:
    files: dict[str, bytes] = {}
    with zipfile.ZipFile(io.BytesIO(archive)) as contents:
        for info in contents.infolist():
            if info.is_dir():
                continue
            relative = PurePosixPath(info.filename)
            if relative.is_absolute() or ".." in relative.parts:
                raise ProvisionerError(f"site archive has an unsafe path '{info.filename}'")
            files[relative.as_posix()] = contents.read(info)
    return files


class GcpBucketWebsiteDeployer:
    """Uploads the files with Application Default Credentials and deletes objects the site no longer has."""

    def __init__(self, log: ProvisionLog | None = None, client: ClientFactory = _storage_client) -> None:
        self._log = log or NullProvisionLog()
        self._client = client

    def deploy(self, cyber_range: CyberRange, service: ManagedService, attributes: dict[str, Any], archive: bytes) -> None:
        from attack_range_infrastructure.terraform.renderers.gcp import gcp_project

        name = service.metadata.name
        bucket_name = attributes.get("bucket")
        if not bucket_name:
            raise ProvisionerError(f"managed service '{name}' has no bucket name in the outputs")
        files = _files(archive)
        configured = getattr(getattr(cyber_range.network_binding.spec, "gcp", None), "project", None)
        self._log.line(f"bucket website {name}: uploading {len(files)} files to gs://{bucket_name}")
        try:
            bucket = self._client(gcp_project(configured)).bucket(str(bucket_name))
            for path, data in files.items():
                content_type = mimetypes.guess_type(path)[0] or "application/octet-stream"
                blob = bucket.blob(path)
                blob.cache_control = "no-cache"
                blob.upload_from_string(data, content_type=content_type)
            for blob in bucket.list_blobs():
                if blob.name not in files:
                    blob.delete()
        except ProvisionerError:
            raise
        except Exception as error:
            if type(error).__name__ in ("RefreshError", "DefaultCredentialsError"):
                from attack_range_infrastructure.terraform.backends import gcp_credentials_hint

                raise ProvisionerError(
                    f"bucket website upload of '{name}' failed: {gcp_credentials_hint(str(error))}"
                ) from error
            raise ProvisionerError(f"bucket website upload of '{name}' failed: {error}") from error
        self._log.line(f"bucket website {name}: deployed {attributes.get('url', '')}")
