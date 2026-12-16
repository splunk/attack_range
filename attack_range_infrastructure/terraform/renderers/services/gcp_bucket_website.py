"""Cloud Storage bucket website for a `static-site` managed service.

Terraform creates a bucket whose objects anyone can read and sets its website pages. The
files are uploaded after the guests are provisioned (see
`attack_range_infrastructure/services/gcp_bucket_website.py`), so they can carry values such
as the address of a server in the range. Without a load balancer and a domain, the site is
served from `https://storage.googleapis.com/<bucket>/`, so `url` points at the index page.
"""

from typing import Any

from attack_range.application.cyber_range import CyberRange
from attack_range.domain.entities import ManagedService
from attack_range.domain.entities.managed_service_binding import GcpManagedServiceBindingSpec

from ..base import RenderError, TerraformDocument, ref, tf_name
from ..gcp_names import gcp_name

HOSTNAME = "storage.googleapis.com"


class BucketWebsiteRealizer:
    def render(self, doc: TerraformDocument, cyber_range: CyberRange, service: ManagedService) -> dict[str, Any]:
        binding = cyber_range.service_binding(service).spec
        if not isinstance(binding, GcpManagedServiceBindingSpec):
            raise RenderError(f"managed service '{service.metadata.name}' needs a gcp ManagedServiceBinding")
        name = service.metadata.name
        resource = tf_name("site", name)
        settings = binding.bucket

        website: dict[str, Any] = {"main_page_suffix": settings.index_document}
        if settings.error_404_document:
            website["not_found_page"] = settings.error_404_document
        doc.add_resource("google_storage_bucket", resource, {
            # Bucket names are global; the range id in the name keeps it unique.
            "name": gcp_name(cyber_range, name),
            "location": cyber_range.location.upper(),
            "uniform_bucket_level_access": True,
            "public_access_prevention": "inherited",
            "force_destroy": True,
            "website": [website],
        })
        doc.add_resource("google_storage_bucket_iam_member", resource, {
            "bucket": ref("google_storage_bucket", resource, "name"),
            "role": "roles/storage.objectViewer",
            "member": "allUsers",
        })
        bucket = ref("google_storage_bucket", resource, "name")
        return {
            "bucket": bucket,
            "hostname": HOSTNAME,
            "url": f"https://{HOSTNAME}/{bucket}/{settings.index_document}",
        }
