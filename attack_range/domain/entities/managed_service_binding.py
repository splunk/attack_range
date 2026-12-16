"""ManagedServiceBinding document: realizes one ManagedService with a provider offering."""

from typing import Annotated, Literal, Optional, Union

from pydantic import Field

from .common import ApiVersion, Metadata, Name, SpecModel

REALIZERS: dict[str, frozenset[str]] = {
    "static-site": frozenset({"amplify-app", "storage-static-website", "storage-bucket-website"}),
}
"""Which `realize` values can implement each ManagedService `type`."""

SERVICE_ATTRIBUTES: dict[str, tuple[str, ...]] = {
    "amplify-app": ("url", "appId", "branch", "defaultDomain"),
    "storage-static-website": ("url", "accountName", "hostname"),
    "storage-bucket-website": ("url", "bucket", "hostname"),
}
"""Attributes `${service.<name>.<attribute>}` can read, by `realize` value."""


class AmplifyRewrite(SpecModel):
    """Amplify redirect or rewrite rule."""

    source: str = Field(min_length=1)
    target: str = Field(min_length=1)
    status: str = "200"


class AmplifySettings(SpecModel):
    """AWS Amplify Hosting app with one branch that receives manual (zip) deployments."""

    branch: Name = "main"
    stage: Literal["PRODUCTION", "BETA", "DEVELOPMENT", "EXPERIMENTAL"] = "PRODUCTION"
    rewrites: list[AmplifyRewrite] = Field(default_factory=list)


class AwsManagedServiceBindingSpec(SpecModel):
    """ManagedServiceBinding body for AWS."""

    service: Name
    provider: Literal["aws"]
    location: str = Field(min_length=1)
    realize: Literal["amplify-app"]
    amplify: AmplifySettings = Field(default_factory=AmplifySettings)


class AzureStaticWebsiteSettings(SpecModel):
    """Static website of an Azure Storage account, served from its `$web` container."""

    index_document: str = Field("index.html", min_length=1)
    error_404_document: Optional[str] = Field(None, min_length=1, alias="error404Document")


class AzureManagedServiceBindingSpec(SpecModel):
    """ManagedServiceBinding body for Azure."""

    service: Name
    provider: Literal["azure"]
    location: str = Field(min_length=1)
    realize: Literal["storage-static-website"]
    storage: AzureStaticWebsiteSettings = Field(default_factory=AzureStaticWebsiteSettings)


class GcpBucketWebsiteSettings(SpecModel):
    """Public Cloud Storage bucket whose objects are served from `storage.googleapis.com`."""

    index_document: str = Field("index.html", min_length=1)
    error_404_document: Optional[str] = Field(None, min_length=1, alias="error404Document")


class GcpManagedServiceBindingSpec(SpecModel):
    """ManagedServiceBinding body for GCP."""

    service: Name
    provider: Literal["gcp"]
    location: str = Field(min_length=1)
    realize: Literal["storage-bucket-website"]
    bucket: GcpBucketWebsiteSettings = Field(default_factory=GcpBucketWebsiteSettings)


ManagedServiceBindingSpec = Annotated[
    Union[AwsManagedServiceBindingSpec, AzureManagedServiceBindingSpec, GcpManagedServiceBindingSpec],
    Field(discriminator="provider"),
]


class ManagedServiceBinding(SpecModel):
    """Realizes one ManagedService on one provider."""

    api_version: ApiVersion
    kind: Literal["ManagedServiceBinding"]
    metadata: Metadata
    spec: ManagedServiceBindingSpec
