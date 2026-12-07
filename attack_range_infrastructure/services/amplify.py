"""Manual (zip) deployment to an AWS Amplify Hosting branch that Terraform created."""

import time
import urllib.request
from typing import Any, Callable

from attack_range.application.cyber_range import CyberRange
from attack_range.application.provisioner import NullProvisionLog, ProvisionerError, ProvisionLog
from attack_range.domain.entities import ManagedService

_RUNNING = {"CREATED", "PENDING", "PROVISIONING", "RUNNING", "CANCELLING"}
POLL_SECONDS = 5
TIMEOUT_SECONDS = 900


def _default_client(region: str) -> Any:
    import boto3

    return boto3.client("amplify", region_name=region)


def _upload(url: str, data: bytes) -> None:
    request = urllib.request.Request(url, data=data, method="PUT", headers={"Content-Type": "application/zip"})
    with urllib.request.urlopen(request, timeout=300) as response:  # noqa: S310 - presigned https URL from AWS
        if response.status >= 300:
            raise ProvisionerError(f"amplify upload returned HTTP {response.status}")


class AmplifyDeployer:
    """Creates a deployment, uploads the zip to its presigned URL, starts it, and waits for the job."""

    def __init__(
        self,
        log: ProvisionLog | None = None,
        client_factory: Callable[[str], Any] = _default_client,
        upload: Callable[[str, bytes], None] = _upload,
        sleep: Callable[[float], None] = time.sleep,
        timeout: float = TIMEOUT_SECONDS,
    ) -> None:
        self._log = log or NullProvisionLog()
        self._client_factory = client_factory
        self._upload = upload
        self._sleep = sleep
        self._timeout = timeout

    def deploy(self, cyber_range: CyberRange, service: ManagedService, attributes: dict[str, Any], archive: bytes) -> None:
        name = service.metadata.name
        app_id = attributes.get("app_id")
        branch = attributes.get("branch")
        if not app_id or not branch:
            raise ProvisionerError(f"managed service '{name}' has no amplify app id or branch in the outputs")
        client = self._client_factory(cyber_range.location)
        try:
            created = client.create_deployment(appId=app_id, branchName=branch)
            job_id = created["jobId"]
            self._log.line(f"amplify {name}: uploading {len(archive)} bytes to {app_id}/{branch}")
            self._upload(created["zipUploadUrl"], archive)
            client.start_deployment(appId=app_id, branchName=branch, jobId=job_id)
            status = self._wait(client, app_id, branch, job_id, name)
        except ProvisionerError:
            raise
        except Exception as error:  # botocore errors, network errors
            raise ProvisionerError(f"amplify deployment of '{name}' failed: {error}") from error
        if status != "SUCCEED":
            raise ProvisionerError(f"amplify deployment of '{name}' ended {status}")
        self._log.line(f"amplify {name}: deployed {attributes.get('url', '')}")

    def _wait(self, client: Any, app_id: str, branch: str, job_id: str, name: str) -> str:
        waited = 0.0
        last = ""
        while True:
            status = client.get_job(appId=app_id, branchName=branch, jobId=job_id)["job"]["summary"]["status"]
            if status != last:
                self._log.line(f"amplify {name}: job {job_id} {status}")
                last = status
            if status not in _RUNNING:
                return status
            if waited >= self._timeout:
                raise ProvisionerError(f"amplify deployment of '{name}' did not finish in {int(self._timeout)} s")
            self._sleep(POLL_SECONDS)
            waited += POLL_SECONDS
