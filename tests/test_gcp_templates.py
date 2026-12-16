"""GCP templates ported from AWS: renderer, state backend, bucket website, and every template rendering."""

import dataclasses
import io
import shutil
import zipfile
from pathlib import Path
from typing import Any

import pytest

from attack_range.application.cyber_range import CyberRangeError
from attack_range.application.provisioner import ProvisionerError
from attack_range_infrastructure.services import ContentServiceDeployer, GcpBucketWebsiteDeployer
from attack_range_infrastructure.storage import AttackRangeHome, FileCyberRangeRepository, FileRangeDocuments
from attack_range_infrastructure.terraform import GcsBackend
from attack_range_infrastructure.terraform.renderers import GcpRenderer, RenderError
from attack_range_infrastructure.terraform.renderers.gcp_names import labels
from attack_range_infrastructure.terraform.renderers.gcp import intersect
from conftest import REPO, RESOURCE_ID, RESOURCE_PREFIX, VALID_KEY, edit, identified, load_cyber_range

GCP = REPO / "templates" / "gcp"
AWS = REPO / "templates" / "aws"
BENGAL = GCP / "ar_gcp_dfir_lab_bengal_seo"
ACTIVEMQ = GCP / "ar_gcp_dfir_lab_apache_active_mq"
WINDOWS = GCP / "ar_gcp_splunk_windows"


@pytest.fixture(autouse=True)
def project(monkeypatch: pytest.MonkeyPatch) -> None:
    for variable in ("GOOGLE_PROJECT", "GCLOUD_PROJECT", "CLOUDSDK_CORE_PROJECT"):
        monkeypatch.delenv(variable, raising=False)
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "demo-project-123")


def render(path: Path) -> dict[str, Any]:
    cyber_range = dataclasses.replace(identified(load_cyber_range(path, "gcp")), ssh_public_key=VALID_KEY)
    return GcpRenderer().render(cyber_range)


@pytest.mark.parametrize("template", sorted(path.name for path in AWS.iterdir() if path.is_dir()))
def test_every_aws_template_has_a_gcp_version(template: str) -> None:
    assert (GCP / template.replace("ar_aws_", "ar_gcp_", 1)).is_dir()


@pytest.mark.parametrize("template", sorted(path.name for path in GCP.iterdir() if path.is_dir()))
def test_gcp_template_renders(template: str) -> None:
    doc = render(GCP / template)
    network = doc["resource"]["google_compute_network"]["network"]
    assert network["delete_default_routes_on_create"] is True
    assert network["auto_create_subnetworks"] is False
    assert doc["provider"]["google"]["project"] == "demo-project-123"
    assert doc["output"]["wireguard"]["value"]["public_ip"] == "${google_compute_address.wireguard.address}"
    instances = set(doc["resource"]["google_compute_instance"]) - {"wireguard"}
    assert len(instances) == len(doc["output"]["servers"]["value"])


def test_names_are_lowercase_and_carry_the_range_id() -> None:
    doc = render(WINDOWS)
    for kind in ("google_compute_instance", "google_compute_firewall", "google_compute_subnetwork"):
        for body in doc["resource"][kind].values():
            assert body["name"] == body["name"].lower() and len(body["name"]) <= 63
            assert RESOURCE_PREFIX in body["name"]


def test_windows_servers_run_the_gcp_bootstrap_and_fit_netbios() -> None:
    instance = render(WINDOWS)["resource"]["google_compute_instance"]["win"]
    script = instance["metadata"]["windows-startup-script-ps1"]
    assert "<powershell>" not in script
    assert "Enable-LocalUser -Name Administrator" in script
    assert 'Invoke("SetPassword"' in script
    assert "ssh-keys" not in instance["metadata"]
    assert len(instance["name"]) <= 15
    assert instance["boot_disk"][0]["initialize_params"][0]["image"] == "windows-cloud/windows-2022"


def test_linux_servers_get_the_range_key_and_no_os_login() -> None:
    instance = render(WINDOWS)["resource"]["google_compute_instance"]["splunk"]
    assert instance["metadata"]["ssh-keys"] == f"ubuntu:{VALID_KEY}"
    assert instance["metadata"]["enable-oslogin"] == "FALSE"
    assert instance["zone"] == "${data.google_compute_zones.available.names[0]}"


def test_kali_boots_debian_and_converts_itself() -> None:
    instance = render(ACTIVEMQ)["resource"]["google_compute_instance"]["kali"]
    assert instance["boot_disk"][0]["initialize_params"][0]["image"] == "debian-cloud/debian-12"
    assert "kali-linux-headless" in instance["metadata"]["startup-script"]
    assert instance["metadata"]["ssh-keys"].startswith("kali:")


def test_internet_route_covers_public_and_nat_segments() -> None:
    doc = render(WINDOWS)
    route = doc["resource"]["google_compute_route"]["internet"]
    assert route["next_hop_gateway"] == "default-internet-gateway"
    assert route["tags"] == ["segment-public", "segment-mgmt"]
    nat = doc["resource"]["google_compute_router_nat"]["egress"]
    assert nat["subnetwork"][0]["name"] == "${google_compute_subnetwork.mgmt.self_link}"


def test_filtered_server_denies_other_egress() -> None:
    firewall = render(WINDOWS)["resource"]["google_compute_firewall"]
    assert firewall["win_open_0"]["source_ranges"] == ["0.0.0.0/0"]
    assert firewall["win_deny_egress"]["deny"] == [{"protocol": "all"}]
    assert firewall["win_deny_egress"]["target_tags"] == ["server-win"]


def test_public_ingress_is_cut_to_the_perimeter(tmp_path: Path) -> None:
    lab = tmp_path / "lab"
    shutil.copytree(BENGAL, lab)
    edit(lab / "ar.network.yaml", "  perimeter:\n    sources:\n      - 0.0.0.0/0\n", "  perimeter:\n    sources:\n      - 198.51.100.0/24\n")
    firewall = render(lab)["resource"]["google_compute_firewall"]
    assert firewall["matomo_web_0"]["source_ranges"] == ["198.51.100.0/24", "10.0.0.0/16"]
    # The mgmt segment is private, so its servers keep their own sources.
    assert firewall["splunk_internal_0"]["source_ranges"] == ["10.0.0.0/16"]


def test_intersect_keeps_the_narrower_prefix() -> None:
    assert intersect(["10.0.0.0/8"], ["10.1.0.0/16"]) == ["10.1.0.0/16"]
    assert intersect(["10.1.2.0/24"], ["10.0.0.0/8"]) == ["10.1.2.0/24"]
    assert intersect(["192.168.0.0/16"], ["10.0.0.0/8"]) == []


def test_server_with_two_interfaces_is_rejected(tmp_path: Path) -> None:
    lab = tmp_path / "lab"
    shutil.copytree(WINDOWS, lab)
    edit(
        lab / "win.server.yaml",
        "      address: 10.0.2.11\n",
        "      address: 10.0.2.11\n    - name: eth1\n      segment: public\n      address: 10.0.1.11\n",
    )
    with pytest.raises(RenderError, match="one interface per VPC network"):
        render(lab)


def test_image_needs_project_and_family_together(tmp_path: Path) -> None:
    lab = tmp_path / "lab"
    shutil.copytree(WINDOWS, lab)
    edit(lab / "win.server-binding.gcp.yaml", "    imageProject: windows-cloud\n", "")
    with pytest.raises(CyberRangeError, match="imageProject and imageFamily"):
        load_cyber_range(lab, "gcp")


def test_labels_are_lowercase(tmp_path: Path) -> None:
    lab = tmp_path / "lab"
    shutil.copytree(WINDOWS, lab)
    edit(lab / "ar.network-binding.gcp.yaml", "    splunkit_data_classification: private\n", "    Team: Red Team\n")
    cyber_range = load_cyber_range(lab, "gcp")
    assert labels(cyber_range) == {
        "splunkit_environment_type": "non-prd",
        "team": "red_team",
        "attack-range": cyber_range.name,
    }


def test_bucket_website_renders_a_public_bucket() -> None:
    doc = render(BENGAL)
    bucket = doc["resource"]["google_storage_bucket"]["site_website"]
    assert bucket["name"] == f"website-{RESOURCE_PREFIX}-tester"
    assert bucket["location"] == "EUROPE-WEST2"
    assert bucket["force_destroy"] is True
    assert bucket["website"] == [{"main_page_suffix": "index.html"}]
    member = doc["resource"]["google_storage_bucket_iam_member"]["site_website"]
    assert member["member"] == "allUsers" and member["role"] == "roles/storage.objectViewer"
    assert doc["output"]["services"]["value"]["website"] == {
        "bucket": "${google_storage_bucket.site_website.name}",
        "hostname": "storage.googleapis.com",
        "url": "https://storage.googleapis.com/${google_storage_bucket.site_website.name}/index.html",
    }


def test_azure_realizer_is_rejected_on_gcp(tmp_path: Path) -> None:
    lab = tmp_path / "lab"
    shutil.copytree(BENGAL, lab)
    edit(lab / "website.managed-service-binding.gcp.yaml", "realize: storage-bucket-website", "realize: storage-static-website")
    with pytest.raises(CyberRangeError):
        load_cyber_range(lab, "gcp")


def test_state_bucket_is_named_from_project_and_region() -> None:
    cyber_range = dataclasses.replace(load_cyber_range(WINDOWS, "gcp"), id=RESOURCE_ID)
    config = GcsBackend(key_prefix="attack-range").config(cyber_range)
    assert config["bucket"].startswith("attack-range-tfstate-") and len(config["bucket"]) <= 63
    assert config["prefix"] == f"attack-range/{RESOURCE_ID}"
    assert GcsBackend(bucket="mine").config(cyber_range)["bucket"] == "mine"


def test_state_backend_needs_a_project(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GOOGLE_CLOUD_PROJECT")
    monkeypatch.setattr("attack_range_infrastructure.terraform.renderers.gcp._gcloud_project", lambda: None)
    cyber_range = dataclasses.replace(load_cyber_range(WINDOWS, "gcp"), id=RESOURCE_ID)
    with pytest.raises(ValueError, match="gcp.project"):
        GcsBackend().config(cyber_range)


class FakeBlob:
    def __init__(self, bucket: "FakeBucket", name: str) -> None:
        self.bucket = bucket
        self.name = name
        self.cache_control: str | None = None

    def upload_from_string(self, data: bytes, content_type: str) -> None:
        self.bucket.objects[self.name] = (data, content_type)

    def delete(self) -> None:
        self.bucket.objects.pop(self.name)


class FakeBucket:
    def __init__(self, objects: dict[str, tuple[bytes, str]]) -> None:
        self.objects = objects

    def blob(self, name: str) -> FakeBlob:
        return FakeBlob(self, name)

    def list_blobs(self) -> list[FakeBlob]:
        return [FakeBlob(self, name) for name in list(self.objects)]


class FakeClient:
    def __init__(self, fail: bool = False) -> None:
        self.buckets: dict[str, FakeBucket] = {}
        self.projects: list[str | None] = []
        self.fail = fail

    def __call__(self, project: str | None) -> "FakeClient":
        self.projects.append(project)
        return self

    def bucket(self, name: str) -> FakeBucket:
        if self.fail:
            raise RuntimeError("403 Forbidden")
        return self.buckets.setdefault(name, FakeBucket({"stale.html": (b"old", "text/html")}))


def test_bucket_website_upload_renders_the_site(home: AttackRangeHome) -> None:
    FileRangeDocuments(home, FileCyberRangeRepository(home)).import_documents(RESOURCE_ID, BENGAL)
    cyber_range = dataclasses.replace(load_cyber_range(BENGAL, "gcp"), id=RESOURCE_ID)
    client = FakeClient()
    deployer = ContentServiceDeployer(home, deployers={
        ("gcp", "storage-bucket-website"): GcpBucketWebsiteDeployer(client=client),
    })
    deployer.deploy(
        cyber_range,
        cyber_range.services[0],
        {"bucket": "website-e6fffcb8-tester", "url": "https://storage.googleapis.com/website-e6fffcb8-tester/index.html"},
        {"matomo_url": "https://34.1.2.3.sslip.io/", "matomo_site_id": 1},
    )
    objects = client.buckets["website-e6fffcb8-tester"].objects
    assert sorted(objects) == ["about.html", "download.txt", "index.html", "style.css"]
    assert objects["index.html"][1] == "text/html"
    assert 'var u = "https://34.1.2.3.sslip.io/";' in objects["index.html"][0].decode()
    assert client.projects == ["demo-project-123"]


def _archive(name: str) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(name, "x")
    return buffer.getvalue()


def test_failed_upload_fails_the_deployment() -> None:
    cyber_range = load_cyber_range(BENGAL, "gcp")
    deployer = GcpBucketWebsiteDeployer(client=FakeClient(fail=True))
    with pytest.raises(ProvisionerError, match="403 Forbidden"):
        deployer.deploy(cyber_range, cyber_range.services[0], {"bucket": "x"}, _archive("index.html"))


def test_upload_needs_the_bucket_name() -> None:
    cyber_range = load_cyber_range(BENGAL, "gcp")
    with pytest.raises(ProvisionerError, match="bucket name"):
        GcpBucketWebsiteDeployer(client=FakeClient()).deploy(cyber_range, cyber_range.services[0], {}, b"")


def test_archive_paths_cannot_leave_the_bucket() -> None:
    cyber_range = load_cyber_range(BENGAL, "gcp")
    with pytest.raises(ProvisionerError, match="unsafe path"):
        GcpBucketWebsiteDeployer(client=FakeClient()).deploy(
            cyber_range, cyber_range.services[0], {"bucket": "x"}, _archive("../escape.html")
        )


def test_expired_credentials_say_how_to_sign_in_again(monkeypatch: pytest.MonkeyPatch) -> None:
    from google.auth.exceptions import RefreshError

    def refused(self: GcsBackend, cyber_range: Any) -> None:
        raise RefreshError("invalid_grant: Bad Request")

    monkeypatch.setattr(GcsBackend, "_ensure", refused)
    cyber_range = dataclasses.replace(load_cyber_range(WINDOWS, "gcp"), id=RESOURCE_ID)
    with pytest.raises(ValueError, match="gcloud auth application-default login"):
        GcsBackend().ensure(cyber_range)
