"""Last build step: publish the content of each managed service.

It runs after the guests, so the content can carry values that provisioning published,
such as the site id a Matomo server created.
"""

from typing import Any

from attack_range.application.cyber_range import CyberRange
from attack_range.application.provisioner import ProvisionerError
from attack_range.application.references import render_variables
from attack_range.application.service_deployer import ServiceDeployer


def deploy_services(cyber_range: CyberRange, outputs: dict[str, Any], deployer: ServiceDeployer) -> None:
    """Deploy every managed service of the range. Raises ProvisionerError on the first failure."""
    published = outputs.get("services")
    for service in cyber_range.services:
        name = service.metadata.name
        attributes = published.get(name) if isinstance(published, dict) else None
        if not isinstance(attributes, dict):
            raise ProvisionerError(f"managed service '{name}' has no outputs from the infrastructure")
        deployer.deploy(cyber_range, service, attributes, render_variables(service, outputs))
