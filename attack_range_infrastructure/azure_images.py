"""Publish a VHD with the Azure CLI: resource group, storage account, page blob, and managed image.

A `.vhd.bz2` is extracted on a temporary Ubuntu VM with a 1 TB data disk. The VM uploads the
extracted page blob with the storage account key, image create runs locally, and the VM is deleted.
"""

import json
import re
import shlex
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Callable
from urllib.parse import quote

from attack_range.application.images import ImageUpload, ImageUploadError, PublishedImage, is_compressed_vhd
from attack_range.application.provisioner import NullProvisionLog, ProvisionLog
from attack_range_infrastructure.keys import RangeKeyPair

AzCommand = Callable[[list[str], bool], str]

_ADMIN = "azureuser"
_MOUNT = "/mnt/vhd"
_VM_IMAGE = "Ubuntu2404"
_VM_SIZE = "Standard_D2s_v5"
_DATA_DISK_GB = "1024"
_ROLE_ATTEMPTS = 12
_RETRY_SECONDS = 15
_VM_NAME_LIMIT = 64
_NETWORK_NAME_LIMIT = 80
_VNET_NAME_LIMIT = 64
_UPLOAD_GROUP = re.compile(r"images-[a-z0-9]+(?:-[a-z0-9]+)*")
_SSH_OPTIONS = [
    "-o", "StrictHostKeyChecking=accept-new",
    "-o", "UserKnownHostsFile=/dev/null",
    "-o", "BatchMode=yes",
    "-o", "ConnectTimeout=15",
]


class AzureCliImageUploader:
    """Runs the Azure CLI steps that turn a local VHD into a managed image.

    The blob upload uses the storage account key. Creating the account grants that access,
    so the command does not wait for a role assignment. A compressed VHD is extracted on a
    temporary VM and uploaded from there with the same account key.
    """

    def __init__(
        self,
        run: AzCommand | None = None,
        log: ProvisionLog | None = None,
        retry_seconds: float = _RETRY_SECONDS,
        role_attempts: int = _ROLE_ATTEMPTS,
    ) -> None:
        self._log = log if log is not None else NullProvisionLog()
        self._run = run if run is not None else self._run_az
        self._retry_seconds = retry_seconds
        self._role_attempts = role_attempts

    def upload(self, image: ImageUpload) -> str:
        if is_compressed_vhd(image.vhd):
            return self._upload_archive(image)
        return self._upload_local(image)

    def _upload_local(self, image: ImageUpload) -> str:
        self._run(["az", "group", "create", "--name", image.resource_group, "--location", image.region], False)
        self._run(_storage_account_args(image), False)
        self._run(_container_args(image), False)
        self._run(_blob_args(image, str(image.vhd), "key"), True)
        image_id = self._run(_image_args(image, _blob_url(image)), False).strip()
        return _require_image_id(image_id)

    def _upload_archive(self, image: ImageUpload) -> str:
        self._run(["az", "group", "create", "--name", image.resource_group, "--location", image.region], False)
        self._run(_storage_account_args(image), False)
        self._run(_container_args(image), False)
        account_key = self._account_key(image)
        names = _helper_names(image.resource_group)
        with tempfile.TemporaryDirectory() as directory:
            pair = RangeKeyPair(Path(directory))
            pair.ensure()
            created = False
            try:
                self._log.line("creating a temporary VM to extract the VHD")
                raw = self._create_vm(image, names, pair.public_key)
                created = True
                public_ip = _public_ip(raw)
                self._wait_for_ssh(public_ip, pair.private_key)
                self._log.line("preparing the data disk")
                self._ssh(public_ip, pair.private_key, _prepare_script(), True)
                self._log.line("copying the archive to the VM")
                self._copy_archive(image, public_ip, pair.private_key)
                self._log.line("extracting the VHD")
                self._ssh(public_ip, pair.private_key, _extract_script(image), True)
                self._log.line("uploading the VHD")
                extracted = f"{_MOUNT}/{image.blob_name}"
                self._ssh(public_ip, pair.private_key, _remote(_blob_args(image, extracted, "key", account_key)), True)
                image_id = self._run(_image_args(image, _blob_url(image)), False).strip()
                image_id = _require_image_id(image_id)
            except ImageUploadError:
                if created:
                    self._cleanup(image, names)
                raise
            errors = self._cleanup(image, names)
            if errors:
                raise ImageUploadError(f"temporary VM cleanup failed: {errors[0]}; image id: {image_id}")
            return image_id

    def _account_key(self, image: ImageUpload) -> str:
        key = self._run([
            "az", "storage", "account", "keys", "list",
            "--resource-group", image.resource_group,
            "--account-name", image.storage_account,
            "--query", "[0].value",
            "--output", "tsv",
        ], False).strip()
        if not key:
            raise ImageUploadError("az storage account keys list did not return a key")
        return key

    def _create_vm(self, image: ImageUpload, names: dict[str, str], public_key: Path) -> str:
        return self._run([
            "az", "vm", "create",
            "--resource-group", image.resource_group,
            "--name", names["vm"],
            "--location", image.region,
            "--image", _VM_IMAGE,
            "--size", _VM_SIZE,
            "--admin-username", _ADMIN,
            "--ssh-key-values", str(public_key),
            "--public-ip-address", names["pip"],
            "--nsg", names["nsg"],
            "--vnet-name", names["vnet"],
            "--subnet", names["subnet"],
            "--nsg-rule", "SSH",
            "--os-disk-name", names["os_disk"],
            "--data-disk-sizes-gb", _DATA_DISK_GB,
            "--output", "json",
        ], False)

    def _copy_archive(self, image: ImageUpload, public_ip: str, private_key: Path) -> None:
        self._run([
            "scp", "-i", str(private_key),
            *_SSH_OPTIONS,
            str(image.vhd),
            f"{_ADMIN}@{public_ip}:{_MOUNT}/{image.vhd.name}",
        ], True)

    def _wait_for_ssh(self, public_ip: str, private_key: Path) -> None:
        self._retry(public_ip, private_key, "true", "temporary VM did not accept SSH")

    def _retry(
        self,
        public_ip: str,
        private_key: Path,
        script: str,
        failure: str,
        ready: Callable[[str], bool] | None = None,
    ) -> None:
        last = failure
        for attempt in range(self._role_attempts):
            try:
                output = self._ssh(public_ip, private_key, script, False)
            except ImageUploadError as error:
                output = ""
                last = str(error)
            else:
                if ready is None or ready(output):
                    return
                last = output.strip() or failure
            if attempt + 1 < self._role_attempts:
                time.sleep(self._retry_seconds)
        raise ImageUploadError(last)

    def _ssh(self, public_ip: str, private_key: Path, script: str, stream: bool) -> str:
        return self._run([
            "ssh", "-i", str(private_key),
            *_SSH_OPTIONS,
            f"{_ADMIN}@{public_ip}",
            script,
        ], stream)

    def _cleanup(self, image: ImageUpload, names: dict[str, str]) -> list[str]:
        """Delete the helper VM and the network and disks it created. Keep the image resources."""
        data_disk = self._show(image, names, "storageProfile.dataDisks[0].name")
        nic_id = self._show(image, names, "networkProfile.networkInterfaces[0].id")
        errors: list[str] = []
        errors.extend(self._delete([
            "az", "vm", "delete", "--resource-group", image.resource_group, "--name", names["vm"], "--yes",
        ]))
        if data_disk:
            errors.extend(self._delete([
                "az", "disk", "delete", "--resource-group", image.resource_group, "--name", data_disk, "--yes",
            ]))
        errors.extend(self._delete([
            "az", "disk", "delete", "--resource-group", image.resource_group, "--name", names["os_disk"], "--yes",
        ]))
        if nic_id:
            errors.extend(self._delete(["az", "network", "nic", "delete", "--ids", nic_id]))
        errors.extend(self._delete([
            "az", "network", "nsg", "delete", "--resource-group", image.resource_group, "--name", names["nsg"],
        ]))
        errors.extend(self._delete([
            "az", "network", "public-ip", "delete",
            "--resource-group", image.resource_group, "--name", names["pip"],
        ]))
        errors.extend(self._delete([
            "az", "network", "vnet", "delete",
            "--resource-group", image.resource_group, "--name", names["vnet"],
        ]))
        for error in errors:
            self._log.line(error)
        return errors

    def _show(self, image: ImageUpload, names: dict[str, str], query: str) -> str:
        try:
            return self._run([
                "az", "vm", "show",
                "--resource-group", image.resource_group,
                "--name", names["vm"],
                "--query", query,
                "--output", "tsv",
            ], False).strip()
        except ImageUploadError as error:
            self._log.line(str(error))
            return ""

    def _delete(self, args: list[str]) -> list[str]:
        try:
            self._run(args, False)
        except ImageUploadError as error:
            return [str(error)]
        return []

    def _run_az(self, args: list[str], stream: bool) -> str:
        return run_az(args, stream, self._log)


class AzureCliImageDeleter:
    """Deletes the resource group created for one uploaded image.

    That group holds the managed image, the storage account, and the page blob. A group that
    is already gone counts as deleted, so the local record can be dropped.
    """

    def __init__(self, run: AzCommand | None = None, log: ProvisionLog | None = None) -> None:
        self._log = log if log is not None else NullProvisionLog()
        self._run = run if run is not None else self._run_az

    def delete(self, image: PublishedImage) -> None:
        if image.provider != "azure":
            raise ImageUploadError(f"cannot delete a {image.provider} image")
        if _UPLOAD_GROUP.fullmatch(image.resource_group) is None:
            raise ImageUploadError(f"{image.resource_group} is not an upload resource group")
        self._log.line(f"deleting resource group {image.resource_group}")
        try:
            self._run(["az", "group", "delete", "--name", image.resource_group, "--yes"], False)
        except ImageUploadError as error:
            if "ResourceGroupNotFound" in str(error) or "could not be found" in str(error):
                self._log.line(f"{image.resource_group} is already gone")
                return
            raise

    def _run_az(self, args: list[str], stream: bool) -> str:
        return run_az(args, stream, self._log)


def run_az(args: list[str], stream: bool, log: ProvisionLog | None = None) -> str:
    """Run one command. `stream` prints each line as it arrives and returns no stdout."""
    output = log if log is not None else NullProvisionLog()
    try:
        if stream:
            process = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        else:
            completed = subprocess.run(args, capture_output=True, text=True, check=False)
    except FileNotFoundError as error:
        program = "az, the Azure CLI" if args[0] == "az" else args[0]
        raise ImageUploadError(f"{program} was not found") from error
    if stream:
        assert process.stdout is not None
        last = ""
        for line in process.stdout:
            text = line.rstrip("\n")
            if text:
                last = text
            output.line(text)
        if process.wait() != 0:
            raise ImageUploadError(last or f"{' '.join(args[:3])} failed")
        return ""
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout).strip()
        raise ImageUploadError(detail or f"{' '.join(args[:3])} failed")
    return completed.stdout


def _storage_account_args(image: ImageUpload) -> list[str]:
    return [
        "az", "storage", "account", "create",
        "--resource-group", image.resource_group,
        "--name", image.storage_account,
        "--location", image.region,
        "--sku", "Standard_LRS",
        "--kind", "StorageV2",
        "--allow-blob-public-access", "false",
    ]


def _container_args(image: ImageUpload) -> list[str]:
    return [
        "az", "storage", "container", "create",
        "--account-name", image.storage_account,
        "--name", image.container,
        "--auth-mode", "key",
    ]


def _blob_args(image: ImageUpload, path: str, auth: str, account_key: str | None = None) -> list[str]:
    args = [
        "az", "storage", "blob", "upload",
        "--account-name", image.storage_account,
        "--container-name", image.container,
        "--name", image.blob_name,
        "--file", path,
        "--type", "page",
        "--auth-mode", auth,
    ]
    if account_key is not None:
        args.extend(["--account-key", account_key])
    return args


def _image_args(image: ImageUpload, source: str) -> list[str]:
    return [
        "az", "image", "create",
        "--resource-group", image.resource_group,
        "--name", image.image_name,
        "--location", image.region,
        "--source", source,
        "--os-type", image.os_type,
        "--hyper-v-generation", image.hyper_v_generation,
        "--query", "id",
        "--output", "tsv",
    ]


def _blob_url(image: ImageUpload) -> str:
    return (
        f"https://{image.storage_account}.blob.core.windows.net/"
        f"{quote(image.container)}/{quote(image.blob_name)}"
    )


def _public_ip(raw: str) -> str:
    """Read the public IP from `az vm create`.

    Azure CLI 2.81 returns `publicIps`. Older releases return `publicIpAddress`.
    """
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as error:
        raise ImageUploadError("az vm create did not return JSON") from error
    public_ip = str(payload.get("publicIpAddress") or payload.get("publicIps") or "")
    public_ip = public_ip.split(",")[0].strip()
    if not public_ip:
        raise ImageUploadError("az vm create did not return a public IP")
    return public_ip


def _require_image_id(image_id: str) -> str:
    if not image_id.startswith("/subscriptions/"):
        raise ImageUploadError("az image create did not return an image id")
    return image_id


def _remote(args: list[str]) -> str:
    return " ".join(shlex.quote(arg) for arg in args)


def _prepare_script() -> str:
    """Format the whole data disk. A partition node is not created for this LUN."""
    return f"""set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
sudo apt-get update
sudo apt-get install -y bzip2 e2fsprogs curl ca-certificates gnupg
curl -fsSL https://aka.ms/InstallAzureCLIDeb | sudo bash
disk=/dev/disk/azure/scsi1/lun0
found=0
for _ in $(seq 1 30); do
  if [ -b "$disk" ]; then
    found=1
    break
  fi
  sleep 2
done
if [ "$found" -ne 1 ]; then
  echo "data disk $disk did not appear" >&2
  exit 1
fi
sudo mkfs.ext4 -F "$disk"
sudo mkdir -p {_MOUNT}
sudo mount "$disk" {_MOUNT}
sudo chown {_ADMIN}:{_ADMIN} {_MOUNT}
"""


def _extract_script(image: ImageUpload) -> str:
    archive = shlex.quote(f"{_MOUNT}/{image.vhd.name}")
    extracted = shlex.quote(f"{_MOUNT}/{image.blob_name}")
    return f"bunzip2 --stdout {archive} > {extracted} && rm -f {archive}"


def _helper_names(resource_group: str) -> dict[str, str]:
    """Names of the temporary VM and its network, derived from the image resource group."""
    suffix = resource_group.removeprefix("images-")

    def cut(prefix: str, limit: int) -> str:
        name = f"{prefix}-{suffix}"
        if len(name) <= limit:
            return name
        return name[:limit].rstrip("-")

    return {
        "vm": cut("expand", _VM_NAME_LIMIT),
        "os_disk": cut("expand-os", _NETWORK_NAME_LIMIT),
        "pip": cut("expand-ip", _NETWORK_NAME_LIMIT),
        "nsg": cut("expand-nsg", _NETWORK_NAME_LIMIT),
        "vnet": cut("expand-vnet", _VNET_NAME_LIMIT),
        "subnet": "expand",
    }
