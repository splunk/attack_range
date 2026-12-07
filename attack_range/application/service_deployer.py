"""Service deployer port: publishes the content of managed services after the guests are provisioned."""

from abc import ABC, abstractmethod
from typing import Any

from attack_range.domain.entities import ManagedService

from .cyber_range import CyberRange


class ServiceDeployer(ABC):
    @abstractmethod
    def deploy(
        self,
        cyber_range: CyberRange,
        service: ManagedService,
        attributes: dict[str, Any],
        variables: dict[str, Any],
    ) -> None:
        """Publish the service's content.

        `attributes` are the service's Terraform outputs, e.g. `app_id`. `variables` are its
        render vars with every reference resolved. Raises ProvisionerError on failure.
        """


class NullServiceDeployer(ServiceDeployer):
    """Deploys nothing. Tests use this when they only exercise infrastructure and guests."""

    def deploy(
        self,
        cyber_range: CyberRange,
        service: ManagedService,
        attributes: dict[str, Any],
        variables: dict[str, Any],
    ) -> None:
        return None
