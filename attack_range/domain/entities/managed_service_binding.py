"""ManagedServiceBinding document: realizes one ManagedService with a provider offering."""

from typing import Literal

from pydantic import Field

from .common import ApiVersion, Metadata, Name, SpecModel

REALIZERS: dict[str, frozenset[str]] = {
    "static-site": frozenset({"amplify-app"}),
}
"""Which `realize` values can implement each ManagedService `type`."""

SERVICE_ATTRIBUTES: dict[str, tuple[str, ...]] = {
    "amplify-app": ("url", "appId", "branch", "defaultDomain"),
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


# Add other providers to this union with `Field(discriminator="provider")` once there is more than one.
ManagedServiceBindingSpec = AwsManagedServiceBindingSpec


class ManagedServiceBinding(SpecModel):
    """Realizes one ManagedService on one provider."""

    api_version: ApiVersion
    kind: Literal["ManagedServiceBinding"]
    metadata: Metadata
    spec: ManagedServiceBindingSpec
