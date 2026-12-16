"""ServiceDeployer that publishes managed service content, one deployer per (provider, realize)."""

from typing import Any, Optional, Protocol

from attack_range.application.cyber_range import CyberRange
from attack_range.application.provisioner import ProvisionerError, ProvisionLog
from attack_range.application.service_deployer import ServiceDeployer
from attack_range.domain.entities import ManagedService
from attack_range_infrastructure.storage.home import AttackRangeHome

from .amplify import AmplifyDeployer
from .azure_static_website import AzureStaticWebsiteDeployer
from .content import service_files, zip_files
from .gcp_bucket_website import GcpBucketWebsiteDeployer


class ArchiveDeployer(Protocol):
    def deploy(self, cyber_range: CyberRange, service: ManagedService, attributes: dict[str, Any], archive: bytes) -> None:
        ...


class ContentServiceDeployer(ServiceDeployer):
    """Renders the files under `ranges/<id>/documents/content/<path>/`, zips them, and hands them to the realizer."""

    def __init__(
        self,
        home: AttackRangeHome,
        log: Optional[ProvisionLog] = None,
        deployers: Optional[dict[tuple[str, str], ArchiveDeployer]] = None,
    ) -> None:
        self._home = home
        self._deployers = deployers if deployers is not None else {
            ("aws", "amplify-app"): AmplifyDeployer(log),
            ("azure", "storage-static-website"): AzureStaticWebsiteDeployer(log),
            ("gcp", "storage-bucket-website"): GcpBucketWebsiteDeployer(log),
        }

    def deploy(
        self,
        cyber_range: CyberRange,
        service: ManagedService,
        attributes: dict[str, Any],
        variables: dict[str, Any],
    ) -> None:
        if cyber_range.id is None:
            raise ProvisionerError(f"cyber range '{cyber_range.name}' has no id")
        binding = cyber_range.service_binding(service).spec
        deployer = self._deployers.get((binding.provider, binding.realize))
        if deployer is None:
            raise ProvisionerError(
                f"managed service '{service.metadata.name}': no deployer for {binding.provider} {binding.realize}"
            )
        files = service_files(self._home.documents_dir(cyber_range.id), service, variables)
        deployer.deploy(cyber_range, service, attributes, zip_files(files))


__all__ = ["AmplifyDeployer", "AzureStaticWebsiteDeployer", "ContentServiceDeployer", "GcpBucketWebsiteDeployer"]
