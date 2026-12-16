"""Azure templates ported from AWS: marketplace plans, the Storage static website, and every template rendering."""

import dataclasses
import io
import shutil
import subprocess
import zipfile
from pathlib import Path
from typing import Any

import pytest

from attack_range.application.cyber_range import CyberRangeError
from attack_range.application.provisioner import ProvisionerError
from attack_range_infrastructure.services import AzureStaticWebsiteDeployer, ContentServiceDeployer
from attack_range_infrastructure.storage import AttackRangeHome, FileCyberRangeRepository, FileRangeDocuments
from attack_range_infrastructure.terraform.renderers import AzureRenderer
from conftest import REPO, RESOURCE_ID, RESOURCE_PREFIX, edit, identified, load_cyber_range

AZURE = REPO / "templates" / "azure"
AWS = REPO / "templates" / "aws"
BENGAL = AZURE / "ar_azure_dfir_lab_bengal_seo"
ACTIVEMQ = AZURE / "ar_azure_dfir_lab_apache_active_mq"


def render(path: Path) -> dict[str, Any]:
    return AzureRenderer().render(identified(load_cyber_range(path, "azure")))


@pytest.mark.parametrize("template", sorted(path.name for path in AWS.iterdir() if path.is_dir()))
def test_every_aws_template_has_an_azure_version(template: str) -> None:
    assert (AZURE / template.replace("ar_aws_", "ar_azure_", 1)).is_dir()


@pytest.mark.parametrize("template", sorted(path.name for path in AZURE.iterdir() if path.is_dir()))
def test_azure_template_renders(template: str) -> None:
    doc = render(AZURE / template)
    assert doc["resource"]["azurerm_resource_group"]["network"]
    for vm in doc["resource"].get("azurerm_windows_virtual_machine", {}).values():
        # Azure rejects Administrator as an admin name.
        assert vm["admin_username"] == "AzureAdmin"


def test_windows_servers_run_the_azure_bootstrap() -> None:
    extensions = render(ACTIVEMQ)["resource"]["azurerm_virtual_machine_extension"]
    assert sorted(extensions) == ["activemq_bootstrap", "backup_bootstrap", "dc_bootstrap"]


def test_kali_uses_its_marketplace_plan() -> None:
    vm = render(ACTIVEMQ)["resource"]["azurerm_linux_virtual_machine"]["kali"]
    assert vm["plan"] == {"name": "kali-2026-2", "product": "kali", "publisher": "kali-linux"}
    assert vm["source_image_reference"]["sku"] == "kali-2026-2"
    assert vm["admin_username"] == "kali"


def test_servers_without_a_plan_have_no_plan_block() -> None:
    assert "plan" not in render(ACTIVEMQ)["resource"]["azurerm_linux_virtual_machine"]["splunk"]


def test_plan_needs_name_product_and_publisher(tmp_path: Path) -> None:
    lab = tmp_path / "lab"
    shutil.copytree(ACTIVEMQ, lab)
    edit(lab / "kali.server-binding.azure.yaml", "      product: kali\n", "")
    with pytest.raises(CyberRangeError, match="product"):
        load_cyber_range(lab, "azure")


def test_static_site_renders_a_storage_account_with_a_static_website() -> None:
    doc = render(BENGAL)
    account = doc["resource"]["azurerm_storage_account"]["site_website"]
    assert account["name"] == f"website{RESOURCE_PREFIX}"
    assert account["resource_group_name"] == "${azurerm_resource_group.network.name}"
    assert account["allow_nested_items_to_be_public"] is False
    website = doc["resource"]["azurerm_storage_account_static_website"]["site_website"]
    assert website == {
        "storage_account_id": "${azurerm_storage_account.site_website.id}",
        "index_document": "index.html",
    }
    assert doc["output"]["services"]["value"]["website"] == {
        "account_name": "${azurerm_storage_account.site_website.name}",
        "hostname": "${azurerm_storage_account.site_website.primary_web_host}",
        "url": "${azurerm_storage_account.site_website.primary_web_endpoint}",
    }


def test_storage_account_name_is_short_lowercase_and_alphanumeric(tmp_path: Path) -> None:
    lab = tmp_path / "lab"
    shutil.copytree(BENGAL, lab)
    long_name = "my-very-long-marketing-website"
    edit(lab / "website.managed-service.yaml", "  name: website\n", f"  name: {long_name}\n")
    edit(lab / "website.managed-service-binding.azure.yaml", "service: website", f"service: {long_name}")
    edit(lab / "matomo.server.yaml", "${service.website.url}", f"${{service.{long_name}.url}}")
    doc = render(lab)
    name = next(iter(doc["resource"]["azurerm_storage_account"].values()))["name"]
    assert name == f"myverylongmarket{RESOURCE_PREFIX}"
    assert len(name) == 24 and name.isalnum() and name.islower()


def test_aws_realizer_is_rejected_on_azure(tmp_path: Path) -> None:
    lab = tmp_path / "lab"
    shutil.copytree(BENGAL, lab)
    edit(lab / "website.managed-service-binding.azure.yaml", "realize: storage-static-website", "realize: amplify-app")
    with pytest.raises(CyberRangeError):
        load_cyber_range(lab, "azure")


class FakeAz:
    def __init__(self, returncode: int = 0, stderr: str = "") -> None:
        self.returncode = returncode
        self.stderr = stderr
        self.calls: list[list[str]] = []
        self.uploaded: dict[str, str] = {}

    def __call__(self, arguments: list[str]) -> subprocess.CompletedProcess[str]:
        self.calls.append(arguments)
        source = Path(arguments[arguments.index("--source") + 1])
        self.uploaded = {
            path.relative_to(source).as_posix(): path.read_text() for path in source.rglob("*") if path.is_file()
        }
        return subprocess.CompletedProcess(arguments, self.returncode, "", self.stderr)


def test_static_website_upload_renders_the_site(home: AttackRangeHome, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ARM_SUBSCRIPTION_ID", "sub-1")
    FileRangeDocuments(home, FileCyberRangeRepository(home)).import_documents(RESOURCE_ID, BENGAL)
    cyber_range = dataclasses.replace(load_cyber_range(BENGAL, "azure"), id=RESOURCE_ID)
    az = FakeAz()
    deployer = ContentServiceDeployer(home, deployers={
        ("azure", "storage-static-website"): AzureStaticWebsiteDeployer(run=az),
    })
    deployer.deploy(
        cyber_range,
        cyber_range.services[0],
        {"account_name": "websitee6fffcb8", "url": "https://websitee6fffcb8.z6.web.core.windows.net/"},
        {"matomo_url": "https://20.1.2.3.sslip.io/", "matomo_site_id": 1},
    )
    arguments = az.calls[0]
    assert arguments[:3] == ["storage", "blob", "upload-batch"]
    assert arguments[arguments.index("--destination") + 1] == "$web"
    assert arguments[arguments.index("--account-name") + 1] == "websitee6fffcb8"
    assert arguments[arguments.index("--subscription") + 1] == "sub-1"
    assert sorted(az.uploaded) == ["about.html", "download.txt", "index.html", "style.css"]
    assert 'var u = "https://20.1.2.3.sslip.io/";' in az.uploaded["index.html"]


def test_failed_upload_fails_the_deployment() -> None:
    cyber_range = load_cyber_range(BENGAL, "azure")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("index.html", "hi")
    deployer = AzureStaticWebsiteDeployer(run=FakeAz(returncode=1, stderr="AuthorizationFailure"))
    with pytest.raises(ProvisionerError, match="AuthorizationFailure"):
        deployer.deploy(cyber_range, cyber_range.services[0], {"account_name": "x"}, buffer.getvalue())


def test_upload_needs_the_account_name() -> None:
    cyber_range = load_cyber_range(BENGAL, "azure")
    with pytest.raises(ProvisionerError, match="storage account name"):
        AzureStaticWebsiteDeployer(run=FakeAz()).deploy(cyber_range, cyber_range.services[0], {}, b"")


def test_archive_paths_cannot_leave_the_upload_folder() -> None:
    cyber_range = load_cyber_range(BENGAL, "azure")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("../escape.html", "x")
    with pytest.raises(ProvisionerError, match="unsafe path"):
        AzureStaticWebsiteDeployer(run=FakeAz()).deploy(
            cyber_range, cyber_range.services[0], {"account_name": "x"}, buffer.getvalue()
        )
