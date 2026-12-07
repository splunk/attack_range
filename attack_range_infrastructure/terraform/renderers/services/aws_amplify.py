"""AWS Amplify Hosting app for a `static-site` managed service.

The app has no repository: the site is uploaded as a zip after the guests are provisioned
(see `attack_range_infrastructure/services/amplify.py`), so its files can carry values such
as the address of a server in the range.
"""

from typing import Any

from attack_range.application.cyber_range import CyberRange
from attack_range.domain.entities import ManagedService
from attack_range.domain.entities.managed_service_binding import AwsManagedServiceBindingSpec

from ..base import Renderer, RenderError, TerraformDocument, cloud_name, ref, tf_name


class AmplifyAppRealizer:
    def render(self, doc: TerraformDocument, cyber_range: CyberRange, service: ManagedService) -> dict[str, Any]:
        binding = cyber_range.service_binding(service).spec
        if not isinstance(binding, AwsManagedServiceBindingSpec):
            raise RenderError(f"managed service '{service.metadata.name}' needs an aws ManagedServiceBinding")
        name = service.metadata.name
        resource = tf_name("site", name)
        settings = binding.amplify

        app: dict[str, Any] = {
            "name": cloud_name(cyber_range, name, limit=255),
            "platform": "WEB",
            "tags": Renderer.tags(cyber_range, name),
        }
        if settings.rewrites:
            app["custom_rule"] = [
                {"source": rule.source, "target": rule.target, "status": rule.status} for rule in settings.rewrites
            ]
        doc.add_resource("aws_amplify_app", resource, app)
        doc.add_resource("aws_amplify_branch", resource, {
            "app_id": ref("aws_amplify_app", resource, "id"),
            "branch_name": settings.branch,
            "stage": settings.stage,
            "enable_auto_build": False,
            "tags": Renderer.tags(cyber_range, f"{name}-{settings.branch}"),
        })

        default_domain = ref("aws_amplify_app", resource, "default_domain")
        return {
            "app_id": ref("aws_amplify_app", resource, "id"),
            "branch": ref("aws_amplify_branch", resource, "branch_name"),
            "default_domain": default_domain,
            "url": f"https://{settings.branch}.{default_domain}",
        }
