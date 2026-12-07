from pathlib import Path

import pytest
from pydantic import ValidationError

from api.service import _servers, _service
from attack_range.domain.entities.server import Service, ServerSpec
from attack_range.use_cases.provision import ConfigChange
from attack_range.use_cases.update import servers_to_provision
from attack_range_infrastructure.storage import AttackRangeHome, FileCyberRangeRepository

def _spec(**extra) -> dict:
    return {
        "network": "lab",
        "access": {"username": "ubuntu"},
        "interfaces": [{"name": "eth0", "segment": "mgmt", "address": "auto"}],
        **extra,
    }


def test_service_defaults() -> None:
    service = Service.model_validate({"name": "Web"})

    assert (service.scheme, service.port, service.path, service.address) == ("https", None, "/", "auto")


@pytest.mark.parametrize(
    "service",
    [
        {"name": "Web", "port": 0},
        {"name": "Web", "port": 70000},
        {"name": "Web", "path": "guacamole"},
        {"name": "Web", "scheme": "ftp"},
        {"name": ""},
    ],
)
def test_invalid_service(service: dict) -> None:
    with pytest.raises(ValidationError):
        ServerSpec.model_validate(_spec(services=[service]))


def test_service_names_are_unique() -> None:
    with pytest.raises(ValidationError, match="duplicate service name 'Web'"):
        ServerSpec.model_validate(_spec(services=[{"name": "Web"}, {"name": "Web", "port": 8443}]))


def test_service_url_uses_the_public_address_first() -> None:
    service = Service.model_validate({"name": "Guacamole", "scheme": "http", "port": 8080, "path": "/guacamole"})

    view = _service(service, {"public_ip": "203.0.113.5", "private_ip": "10.0.2.10"})

    assert view["url"] == "http://203.0.113.5:8080/guacamole"
    assert view["host"] == "203.0.113.5"
    assert _service(service, {"public_ip": None, "private_ip": "10.0.2.10"})["url"] == (
        "http://10.0.2.10:8080/guacamole"
    )


def test_service_url_omits_the_default_port_and_honours_address() -> None:
    https = Service.model_validate({"name": "FMC", "address": "private"})
    rdp = Service.model_validate({"name": "RDP", "scheme": "rdp", "port": 3389})
    addresses = {"public_ip": "203.0.113.5", "private_ip": "10.0.2.20"}

    assert _service(https, addresses)["url"] == "https://10.0.2.20/"
    assert _service(rdp, addresses) | {"url": _service(rdp, addresses)["url"]} == {
        "name": "RDP",
        "scheme": "rdp",
        "port": 3389,
        "host": "203.0.113.5",
        "url": "rdp://203.0.113.5/",
        "username": None,
        "password": None,
    }


def test_service_has_no_url_before_the_build() -> None:
    service = Service.model_validate({"name": "Web", "address": "public"})

    view = _service(service, {"private_ip": "10.0.2.10"})

    assert (view["url"], view["host"], view["port"]) == (None, None, 443)


TEMPLATE = Path(__file__).resolve().parents[1] / "templates" / "aws" / "ar_aws_splunk_minimal"


def test_template_services_list_with_resolved_password(home: AttackRangeHome) -> None:
    home.config_file.write_text("user_name: ada\npassword: Test123!\n")
    cyber_range = FileCyberRangeRepository(home).load(TEMPLATE, "aws")

    servers = _servers(cyber_range, {"servers": {"splunk": {"private_ip": "10.0.2.10", "public_ip": "203.0.113.5"}}})

    (web,) = servers[0]["services"]
    assert (web["url"], web["username"], web["password"]) == ("http://203.0.113.5:8000/", "admin", "Test123!")
    stored, _ = FileCyberRangeRepository().read(TEMPLATE)
    assert any(
        getattr(document.spec, "services", None) and document.spec.services[0].password == "$PASSWORD$"
        for document in stored
    )


def test_services_only_change_does_not_provision(home: AttackRangeHome) -> None:
    cyber_range = FileCyberRangeRepository(home).load(TEMPLATE, "aws")
    only_services = ConfigChange(
        kind="Server", name="splunk", action="modified", parameters=("spec.services[0].port", "spec.services")
    )
    mixed = ConfigChange(
        kind="Server", name="splunk", action="modified", parameters=("spec.services[0].port", "spec.access.username")
    )

    assert servers_to_provision([only_services], cyber_range) == set()
    assert servers_to_provision([mixed], cyber_range) == {"splunk"}
