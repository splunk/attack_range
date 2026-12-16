"""Azure Storage static website for a `static-site` managed service.

Terraform creates the storage account and turns on its static website. The files are
uploaded to the `$web` container after the guests are provisioned (see
`attack_range_infrastructure/services/azure_static_website.py`), so they can carry values
such as the address of a server in the range.
"""

import re
from typing import Any

from attack_range.application.cyber_range import CyberRange
from attack_range.domain.entities import ManagedService
from attack_range.domain.entities.managed_service_binding import AzureManagedServiceBindingSpec

from ..base import RenderError, TerraformDocument, ref, tf_name

# The resource group the Azure renderer creates for the range.
RESOURCE_GROUP_NAME = ref("azurerm_resource_group", "network", "name")
ACCOUNT_NAME_LIMIT = 24


def storage_account_name(cyber_range: CyberRange, service: str) -> str:
    """Globally unique account name: lowercase letters and digits, 3 to 24 characters.

    `<service><first uuid group>`, e.g. `websitee6fffcb8`. The uuid group keeps it unique
    across ranges, so the service part is shortened first.
    """
    if cyber_range.id is None:
        raise RenderError("storage account names need the range id")
    prefix = str(cyber_range.id).split("-", 1)[0].lower()
    stem = re.sub(r"[^a-z0-9]", "", service.lower()) or "site"
    return f"{stem[: ACCOUNT_NAME_LIMIT - len(prefix)]}{prefix}"


class StorageStaticWebsiteRealizer:
    def render(self, doc: TerraformDocument, cyber_range: CyberRange, service: ManagedService) -> dict[str, Any]:
        binding = cyber_range.service_binding(service).spec
        if not isinstance(binding, AzureManagedServiceBindingSpec):
            raise RenderError(f"managed service '{service.metadata.name}' needs an azure ManagedServiceBinding")
        name = service.metadata.name
        resource = tf_name("site", name)
        settings = binding.storage

        doc.add_resource("azurerm_storage_account", resource, {
            "name": storage_account_name(cyber_range, name),
            "resource_group_name": RESOURCE_GROUP_NAME,
            "location": cyber_range.location,
            "account_kind": "StorageV2",
            "account_tier": "Standard",
            "account_replication_type": "LRS",
            "https_traffic_only_enabled": True,
            "min_tls_version": "TLS1_2",
            "allow_nested_items_to_be_public": False,
            "tags": {**cyber_range.tags, "attack-range": cyber_range.name},
        })
        website: dict[str, Any] = {
            "storage_account_id": ref("azurerm_storage_account", resource, "id"),
            "index_document": settings.index_document,
        }
        if settings.error_404_document:
            website["error_404_document"] = settings.error_404_document
        doc.add_resource("azurerm_storage_account_static_website", resource, website)

        return {
            "account_name": ref("azurerm_storage_account", resource, "name"),
            "hostname": ref("azurerm_storage_account", resource, "primary_web_host"),
            "url": ref("azurerm_storage_account", resource, "primary_web_endpoint"),
        }
