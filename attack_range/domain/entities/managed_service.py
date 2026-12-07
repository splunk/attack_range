"""ManagedService document: a cloud or SaaS resource that is not a guest, such as a hosted website.

The document says what the service is. A ManagedServiceBinding says which provider offering
realizes it, for example AWS Amplify for a `static-site`.
"""

from pathlib import PurePosixPath
from typing import Any, Literal, Optional

from pydantic import Field, model_validator

from .common import ApiVersion, Metadata, SpecModel, require_unique

CONTENT_DIR = "content"
"""Folder next to the template documents that holds the files of every managed service."""


def _relative(path: str, what: str) -> str:
    parts = PurePosixPath(path).parts
    if not parts or PurePosixPath(path).is_absolute() or ".." in parts or "\\" in path:
        raise ValueError(f"{what} is a relative path without '..'")
    return path


class ContentSource(SpecModel):
    """Files bundled with the template under `content/<path>/`."""

    path: str = Field(min_length=1)

    @model_validator(mode="after")
    def _relative_path(self) -> "ContentSource":
        _relative(self.path, "source.path")
        return self


class Render(SpecModel):
    """Files that are templated before they are deployed.

    `{{ name }}` in each listed file is replaced with `vars[name]`. Values may hold references
    such as `${server.matomo.publicIp}` or `${output.matomo.site_id}`, resolved after the
    guests are provisioned.
    """

    files: list[str] = Field(default_factory=list)
    """Paths relative to the source folder."""
    vars: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _files(self) -> "Render":
        for file in self.files:
            _relative(file, f"render file '{file}'")
        require_unique("render file", list(self.files))
        if any(not key.isidentifier() for key in self.vars):
            raise ValueError("render vars keys are identifiers")
        return self


class StaticSiteSpec(SpecModel):
    """A static website: HTML, CSS, JavaScript, and assets served over HTTPS."""

    type: Literal["static-site"]
    source: ContentSource
    render: Optional[Render] = None


# Add new service types to this union with `Field(discriminator="type")` once there is more than one.
ManagedServiceSpec = StaticSiteSpec


class ManagedService(SpecModel):
    """A non-guest resource of the range that a ManagedServiceBinding realizes on a provider."""

    api_version: ApiVersion
    kind: Literal["ManagedService"]
    metadata: Metadata
    spec: ManagedServiceSpec
