"""ManagedService documents, references between resources, and the Amplify + Matomo template."""

import dataclasses
import io
import json
import shutil
import zipfile
from pathlib import Path
from typing import Any, Optional
from uuid import UUID

import pytest
import yaml

from attack_range.application.cyber_range import CyberRange, CyberRangeError
from attack_range.application.guest_provisioner import GatewayConfig, GuestProvisioner
from attack_range.application.provisioner import Provisioner, ProvisionerError, ProvisionResult
from attack_range.application.references import resolve_server_references
from attack_range.application.service_deployer import ServiceDeployer
from attack_range.domain.entities import ManagedService, parse_document
from attack_range.domain.entities.server import AnsibleStep, Server
from attack_range.domain.value_objects.range_state import RangeState
from attack_range.domain.value_objects.references import Reference, find_references, resolve
from attack_range.use_cases.build import Build, BuildInputDto
from attack_range.use_cases.provision import ProvisionOutputBoundary, ProvisionOutputDto
from attack_range_infrastructure.guests import AnsibleGuestProvisioner, _write_server_play
from attack_range_infrastructure.services import AmplifyDeployer, ContentServiceDeployer
from attack_range_infrastructure.services.content import render_text
from attack_range_infrastructure.storage import (
    AttackRangeHome,
    FileCyberRangeRepository,
    FileRangeDocuments,
    FileTemplateCatalog,
)
from attack_range_infrastructure.terraform.renderers.aws import AwsRenderer
from conftest import REPO, RESOURCE_ID, RESOURCE_USER, VALID_KEY
from mocks.in_memory_range_store import InMemoryRangeStore

TEMPLATE = REPO / "templates" / "aws" / "ar_aws_amplify_matomo"

TF_OUTPUTS: dict[str, Any] = {
    "servers": {"matomo": {"private_ip": "10.0.1.20", "public_ip": "3.8.1.2"}},
    "services": {
        "website": {
            "app_id": "d1abc",
            "branch": "main",
            "default_domain": "d1abc.amplifyapp.com",
            "url": "https://main.d1abc.amplifyapp.com",
        }
    },
    "wireguard": {"public_ip": "3.8.9.9", "private_ip": "10.0.1.5"},
}


@pytest.fixture
def lab(tmp_path: Path) -> Path:
    copy = tmp_path / "amplify_matomo"
    shutil.copytree(TEMPLATE, copy)
    return copy


def _documents(lab: Path) -> dict[str, dict[str, Any]]:
    return {path.name: yaml.safe_load(path.read_text()) for path in lab.glob("*.yaml")}


def _write(lab: Path, name: str, data: dict[str, Any]) -> None:
    (lab / name).write_text(yaml.safe_dump(data, sort_keys=False))


def _load(lab: Path) -> CyberRange:
    return FileCyberRangeRepository().load(lab)


def _matomo(cyber_range: CyberRange) -> Server:
    return next(server for server in cyber_range.servers if server.metadata.name == "matomo")


# --- documents and references -------------------------------------------------


def test_template_loads_with_its_service() -> None:
    cyber_range = _load(TEMPLATE)
    assert [service.metadata.name for service in cyber_range.services] == ["website"]
    assert cyber_range.service_binding(cyber_range.services[0]).spec.realize == "amplify-app"
    assert sorted(server.metadata.name for server in cyber_range.servers) == ["kali", "matomo", "splunk", "win"]
    assert len(cyber_range.documents) == 12


def test_service_type_must_match_realizer() -> None:
    with pytest.raises(ValueError):
        parse_document({
            "apiVersion": "v0.1", "kind": "ManagedService", "metadata": {"name": "x"},
            "spec": {"type": "identity-provider", "source": {"path": "x"}},
        })


def test_source_path_stays_inside_content() -> None:
    with pytest.raises(ValueError, match="relative path"):
        parse_document({
            "apiVersion": "v0.1", "kind": "ManagedService", "metadata": {"name": "x"},
            "spec": {"type": "static-site", "source": {"path": "../etc"}},
        })


def test_service_without_binding_is_rejected(lab: Path) -> None:
    (lab / "website.managed-service-binding.aws.yaml").unlink()
    with pytest.raises(CyberRangeError, match="has no aws ManagedServiceBinding"):
        _load(lab)


def test_missing_content_folder_is_rejected(lab: Path) -> None:
    shutil.rmtree(lab / "content")
    with pytest.raises(CyberRangeError, match="content/website is missing"):
        _load(lab)


def test_unknown_reference_target_is_rejected(lab: Path) -> None:
    data = _documents(lab)["matomo.server.yaml"]
    data["spec"]["provisioning"][0]["vars"]["matomo_site_url"] = "${service.nope.url}"
    _write(lab, "matomo.server.yaml", data)
    with pytest.raises(CyberRangeError, match="unknown managed service"):
        _load(lab)


def test_unknown_service_attribute_is_rejected(lab: Path) -> None:
    data = _documents(lab)["matomo.server.yaml"]
    data["spec"]["provisioning"][0]["vars"]["matomo_site_url"] = "${service.website.ip}"
    _write(lab, "matomo.server.yaml", data)
    with pytest.raises(CyberRangeError, match="amplify-app has url"):
        _load(lab)


def test_servers_cannot_read_provisioning_outputs(lab: Path) -> None:
    data = _documents(lab)["matomo.server.yaml"]
    data["spec"]["provisioning"][0]["vars"]["x"] = "${output.matomo.site_id}"
    _write(lab, "matomo.server.yaml", data)
    with pytest.raises(CyberRangeError, match="only managed services read provisioning outputs"):
        _load(lab)


def test_output_must_be_declared(lab: Path) -> None:
    data = _documents(lab)["matomo.server.yaml"]
    data["spec"]["provisioning"][0]["outputs"] = ["url"]
    _write(lab, "matomo.server.yaml", data)
    with pytest.raises(CyberRangeError, match="lists 'site_id' in outputs"):
        _load(lab)


def test_public_ip_needs_a_public_interface(lab: Path) -> None:
    data = _documents(lab)["matomo.server.yaml"]
    data["spec"]["interfaces"][0]["public"] = False
    _write(lab, "matomo.server.yaml", data)
    with pytest.raises(CyberRangeError, match="no public interface"):
        _load(lab)


def test_references_outside_vars_are_rejected(lab: Path) -> None:
    data = _documents(lab)["matomo.server.yaml"]
    data["spec"]["services"][0]["username"] = "${server.matomo.privateIp}"
    _write(lab, "matomo.server.yaml", data)
    with pytest.raises(CyberRangeError, match="outside provisioning vars"):
        _load(lab)


def test_resolve_keeps_the_type_of_a_whole_reference() -> None:
    values = {"a": "${output.m.site_id}", "b": ["https://${server.m.publicIp}.sslip.io"], "c": "${other}"}
    lookup = {"output": 1, "server": "1.2.3.4"}
    resolved = resolve(values, lambda reference: lookup[reference.kind])
    assert resolved == {"a": 1, "b": ["https://1.2.3.4.sslip.io"], "c": "${other}"}
    assert find_references(values) == [Reference("output", "m", "site_id"), Reference("server", "m", "publicIp")]


def test_server_references_resolve_from_terraform_outputs() -> None:
    cyber_range = resolve_server_references(_load(TEMPLATE), TF_OUTPUTS)
    step = _matomo(cyber_range).spec.provisioning[0]
    assert isinstance(step, AnsibleStep)
    assert step.vars["matomo_domain"] == "3.8.1.2.sslip.io"
    assert step.vars["matomo_site_url"] == "https://main.d1abc.amplifyapp.com"


def test_missing_public_address_fails_provisioning() -> None:
    outputs = {**TF_OUTPUTS, "servers": {"matomo": {"private_ip": "10.0.1.20", "public_ip": None}}}
    with pytest.raises(ProvisionerError, match=r"server 'matomo': \$\{server.matomo.publicIp\} has no value"):
        resolve_server_references(_load(TEMPLATE), outputs)


# --- terraform ---------------------------------------------------------------


def test_aws_renders_an_amplify_app_and_branch() -> None:
    cyber_range = dataclasses.replace(
        _load(TEMPLATE), id=RESOURCE_ID, user_name=RESOURCE_USER, ssh_public_key=VALID_KEY
    )
    doc = AwsRenderer().render(cyber_range)
    app = doc["resource"]["aws_amplify_app"]["site_website"]
    branch = doc["resource"]["aws_amplify_branch"]["site_website"]
    assert app["platform"] == "WEB" and "repository" not in app
    assert branch["branch_name"] == "main" and branch["enable_auto_build"] is False
    assert doc["output"]["services"]["value"]["website"]["url"] == (
        "https://main.${aws_amplify_app.site_website.default_domain}"
    )


# --- guests ------------------------------------------------------------------


def test_server_play_stores_outputs(tmp_path: Path) -> None:
    cyber_range = _load(TEMPLATE)
    _write_server_play(tmp_path, [_matomo(cyber_range)], {"matomo": "10.0.1.20"}, tmp_path / "key")
    play = yaml.safe_load((tmp_path / "provision.yml").read_text())[0]
    task = play["post_tasks"][0]
    assert task["delegate_to"] == "localhost"
    assert task["ansible.builtin.copy"]["dest"] == str(tmp_path / "outputs" / "matomo.json")


def test_guest_provisioner_reads_published_outputs(home: AttackRangeHome) -> None:
    cyber_range = dataclasses.replace(_load(TEMPLATE), id=RESOURCE_ID)
    directory = home.range_dir(RESOURCE_ID) / "ansible" / "outputs"
    directory.mkdir(parents=True)
    (directory / "matomo.json").write_text('{"site_id": 1, "url": "https://x/"}')
    assert AnsibleGuestProvisioner(home).server_outputs(cyber_range) == {"matomo": {"site_id": 1, "url": "https://x/"}}


# --- content and amplify -----------------------------------------------------


def test_render_text_rejects_an_unknown_placeholder() -> None:
    assert render_text("id={{ a }}", {"a": 3}, "f") == "id=3"
    with pytest.raises(ProvisionerError, match="not in render vars"):
        render_text("{{ b }}", {}, "f")


class FakeAmplify:
    def __init__(self, statuses: list[str]) -> None:
        self.statuses = statuses
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def create_deployment(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("create_deployment", kwargs))
        return {"jobId": "7", "zipUploadUrl": "https://upload"}

    def start_deployment(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("start_deployment", kwargs))
        return {}

    def get_job(self, **kwargs: Any) -> dict[str, Any]:
        return {"job": {"summary": {"status": self.statuses.pop(0)}}}


def test_amplify_deployment_uploads_the_rendered_site(home: AttackRangeHome) -> None:
    documents = FileRangeDocuments(home, FileCyberRangeRepository(home))
    documents.import_documents(RESOURCE_ID, TEMPLATE)
    cyber_range = dataclasses.replace(_load(TEMPLATE), id=RESOURCE_ID)
    client = FakeAmplify(["PENDING", "RUNNING", "SUCCEED"])
    uploads: list[bytes] = []
    deployer = ContentServiceDeployer(home, deployers={
        ("aws", "amplify-app"): AmplifyDeployer(
            client_factory=lambda region: client, upload=lambda url, data: uploads.append(data), sleep=lambda s: None
        )
    })
    deployer.deploy(
        cyber_range, cyber_range.services[0], TF_OUTPUTS["services"]["website"],
        {"matomo_url": "https://3.8.1.2.sslip.io/", "matomo_site_id": 1},
    )
    assert [name for name, _ in client.calls] == ["create_deployment", "start_deployment"]
    archive = zipfile.ZipFile(io.BytesIO(uploads[0]))
    assert sorted(archive.namelist()) == ["about.html", "download.txt", "index.html", "style.css"]
    index = archive.read("index.html").decode()
    assert "var u = \"https://3.8.1.2.sslip.io/\";" in index and "'setSiteId', '1'" in index


def test_failed_amplify_job_fails_the_deployment() -> None:
    cyber_range = dataclasses.replace(_load(TEMPLATE), id=RESOURCE_ID)
    deployer = AmplifyDeployer(
        client_factory=lambda region: FakeAmplify(["FAILED"]), upload=lambda url, data: None, sleep=lambda s: None
    )
    with pytest.raises(ProvisionerError, match="ended FAILED"):
        deployer.deploy(cyber_range, cyber_range.services[0], TF_OUTPUTS["services"]["website"], b"zip")


# --- build pipeline ----------------------------------------------------------


class FakeProvisioner(Provisioner):
    def render(self, cyber_range: CyberRange) -> Path:
        return Path("unused")

    def plan(self, cyber_range: CyberRange) -> ProvisionResult:
        raise NotImplementedError

    def apply(self, cyber_range: CyberRange) -> ProvisionResult:
        return ProvisionResult(success=True, output="ok", outputs=json.loads(json.dumps(TF_OUTPUTS)))

    def destroy(self, cyber_range: CyberRange) -> ProvisionResult:
        raise NotImplementedError

    def clean(self, cyber_range: CyberRange) -> None:
        return None


class FakeGuests(GuestProvisioner):
    def __init__(self) -> None:
        self.provisioned: Optional[CyberRange] = None

    def provision_gateway(self, cyber_range: CyberRange, public_ip: str) -> GatewayConfig:
        return GatewayConfig(text="[Interface]", path=Path("client.conf"))

    def existing_gateway(self, cyber_range: CyberRange) -> GatewayConfig | None:
        return None

    def vpn_reaches(self, address: str) -> bool:
        return True

    def provision_servers(self, cyber_range: CyberRange, addresses: dict[str, str]) -> None:
        self.provisioned = cyber_range

    def server_outputs(self, cyber_range: CyberRange) -> dict[str, dict[str, Any]]:
        return {"matomo": {"site_id": 1, "url": "https://3.8.1.2.sslip.io/"}} if self.provisioned else {}


class RecordingDeployer(ServiceDeployer):
    def __init__(self) -> None:
        self.deployed: list[tuple[str, dict[str, Any], dict[str, Any]]] = []

    def deploy(
        self, cyber_range: CyberRange, service: ManagedService, attributes: dict[str, Any], variables: dict[str, Any]
    ) -> None:
        self.deployed.append((service.metadata.name, attributes, variables))


class Boundary(ProvisionOutputBoundary):
    def __init__(self) -> None:
        self.presented: Optional[ProvisionOutputDto] = None

    def present(self, dto: ProvisionOutputDto) -> None:
        self.presented = dto

    def get_presented_value(self) -> Optional[ProvisionOutputDto]:
        return self.presented


class OpenOperator:
    def connect_vpn(self, config: str) -> bool:
        return True

    def confirm_vpn(self, path: Path) -> None:
        return None


def test_build_provisions_matomo_then_deploys_the_site(home: AttackRangeHome) -> None:
    repository = FileCyberRangeRepository(home)
    store = InMemoryRangeStore()
    guests = FakeGuests()
    deployer = RecordingDeployer()
    boundary = Boundary()
    Build(
        output_boundary=boundary,
        repository=repository,
        documents=FileRangeDocuments(home, repository),
        store=store,
        provisioner=FakeProvisioner(),
        templates=FileTemplateCatalog(home),
        guests=guests,
        operator=OpenOperator(),  # type: ignore[arg-type]
        services=deployer,
    ).execute(BuildInputDto(template="aws/ar_aws_amplify_matomo", user_name=RESOURCE_USER))

    presented = boundary.presented
    assert presented is not None and presented.success, presented
    assert guests.provisioned is not None
    step = _matomo(guests.provisioned).spec.provisioning[0]
    assert isinstance(step, AnsibleStep) and step.vars["matomo_domain"] == "3.8.1.2.sslip.io"
    assert deployer.deployed == [(
        "website",
        TF_OUTPUTS["services"]["website"],
        {"matomo_url": "https://3.8.1.2.sslip.io/", "matomo_site_id": 1},
    )]
    record = store.get(UUID(str(presented.range_id)))
    assert record.state is RangeState.BUILT
    assert record.outputs["provisioning"] == {"matomo": {"site_id": 1, "url": "https://3.8.1.2.sslip.io/"}}
    content = home.documents_dir(record.id) / "content" / "website" / "index.html"
    assert content.is_file()


# --- api ---------------------------------------------------------------------


def test_api_lists_managed_services_with_their_url() -> None:
    from api.service import _managed_services

    cyber_range = _load(TEMPLATE)
    assert _managed_services(cyber_range, TF_OUTPUTS) == [
        {
            "name": "website",
            "type": "static-site",
            "provider": "aws",
            "realize": "amplify-app",
            "location": cyber_range.location,
            "url": "https://main.d1abc.amplifyapp.com",
        }
    ]
    assert _managed_services(cyber_range, {})[0]["url"] is None


def test_service_link_uses_its_host_reference() -> None:
    from api.service import _servers

    cyber_range = _load(TEMPLATE)
    matomo = next(server for server in _servers(cyber_range, TF_OUTPUTS) if server["name"] == "matomo")
    assert matomo["services"][0]["url"] == "https://3.8.1.2.sslip.io/"
    unbuilt = next(server for server in _servers(cyber_range, {}) if server["name"] == "matomo")
    assert unbuilt["services"][0]["url"] is None


def test_service_host_reference_must_name_a_server(lab: Path) -> None:
    data = _documents(lab)["matomo.server.yaml"]
    data["spec"]["services"][0]["host"] = "${server.nope.publicIp}.sslip.io"
    _write(lab, "matomo.server.yaml", data)
    with pytest.raises(CyberRangeError, match="unknown server"):
        _load(lab)
