"""Terraform for managed services: one realizer per (provider, realize) pair.

A realizer adds the resources of one ManagedService and returns the values of its
attributes (snake_case), which become `services.<name>` in the Terraform outputs.
"""

from typing import Any, Protocol

from attack_range.application.cyber_range import CyberRange
from attack_range.domain.entities import ManagedService

from ..base import RenderError, TerraformDocument
from .aws_amplify import AmplifyAppRealizer
from .azure_static_website import StorageStaticWebsiteRealizer
from .gcp_bucket_website import BucketWebsiteRealizer


class ServiceRealizer(Protocol):
    def render(self, doc: TerraformDocument, cyber_range: CyberRange, service: ManagedService) -> dict[str, Any]:
        """Add the service's resources and return its attributes."""
        ...


REALIZERS: dict[tuple[str, str], ServiceRealizer] = {
    ("aws", "amplify-app"): AmplifyAppRealizer(),
    ("azure", "storage-static-website"): StorageStaticWebsiteRealizer(),
    ("gcp", "storage-bucket-website"): BucketWebsiteRealizer(),
}


def render_services(doc: TerraformDocument, cyber_range: CyberRange) -> dict[str, Any]:
    """Render every managed service of the range. Returns the `services` output value."""
    outputs: dict[str, Any] = {}
    for service in cyber_range.services:
        binding = cyber_range.service_binding(service).spec
        realizer = REALIZERS.get((binding.provider, binding.realize))
        if realizer is None:
            raise RenderError(
                f"managed service '{service.metadata.name}': {binding.provider} cannot realize '{binding.realize}'"
            )
        outputs[service.metadata.name] = realizer.render(doc, cyber_range, service)
    return outputs


__all__ = ["REALIZERS", "ServiceRealizer", "render_services"]
