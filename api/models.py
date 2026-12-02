"""Request and response models. flask-openapi3 turns these into the OpenAPI document."""

from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

ProviderName = Literal["aws", "azure", "vmware"]


class ErrorResponse(BaseModel):
    """A command that did not run, or a request the API refused."""

    error: str


class PlanBody(BaseModel):
    """What `attack-range plan` accepts."""

    location: str | None = Field(
        None, description="Path to a template .yaml file, or a directory of them, on this machine"
    )
    template: str | None = Field(None, description="Name of a template stored by POST /templates")
    provider: ProviderName | None = Field(
        None,
        description="Provider whose bindings to use. Required when the documents bind more than one",
    )
    terraform: str = Field("terraform", description="Terraform binary to run")
    sets: list[str] = Field(
        default_factory=list,
        description="Field replacements, each NAME.PATH=VALUE, the same as --set. VALUE is YAML",
    )

    @model_validator(mode="after")
    def _one_source(self) -> "PlanBody":
        if (self.location is None) == (self.template is None):
            raise ValueError("Send either location or template.")
        return self


class BuildBody(PlanBody):
    """What `attack-range build` accepts."""

    local_state: bool = Field(
        False,
        description="Keep Terraform state in the range folder instead of S3 or Azure Blob Storage",
    )


class UpdateAddBody(BaseModel):
    """What `attack-range update add` accepts."""

    location: str = Field(description="A .yaml file, or a directory of them, to merge into the range")
    terraform: str = Field("terraform", description="Terraform binary to run")
    sets: list[str] = Field(
        default_factory=list,
        description="Field replacements, each NAME.PATH=VALUE, the same as --set. VALUE is YAML",
    )


class UpdateChangeBody(BaseModel):
    """What `attack-range update change` accepts."""

    location: str = Field(description="A modified .yaml file, or a directory of them, already in the range")
    terraform: str = Field("terraform", description="Terraform binary to run")


class UpdateRemoveBody(BaseModel):
    """What `attack-range update remove` accepts."""

    files: list[str] = Field(min_length=1, description="Config file names, as shown by get")
    terraform: str = Field("terraform", description="Terraform binary to run")


class TerraformQuery(BaseModel):
    """Terraform binary for a command that otherwise takes only a range id."""

    terraform: str = Field("terraform", description="Terraform binary to run")


class DestroyQuery(TerraformQuery):
    """What `attack-range destroy` accepts besides the range id."""

    force: bool = Field(
        False,
        description="Destroy a range that is still building, and stop its terraform, ansible, and ssh processes",
    )


class ListRangesQuery(BaseModel):
    """What `attack-range list` accepts."""

    all: bool = Field(False, description="Include destroyed ranges")


class RangePath(BaseModel):
    """Id of a range, as shown by list."""

    range_id: UUID


class TemplateBody(BaseModel):
    """A named range template. Documents use the same fields as the YAML range config."""

    name: str = Field(description="Unique template name. Used later as template on plan and build")
    documents: list[dict[str, Any]] = Field(
        min_length=1,
        description="Network, NetworkBinding, Server, and ServerBinding documents, in camelCase",
    )
    files: dict[str, str] = Field(
        default_factory=dict,
        description="Bootstrap files keyed by file name, such as win.ps1",
    )


class TemplateSummary(BaseModel):
    """One stored template."""

    name: str
    provider: str
    network: str


class TemplateListResponse(BaseModel):
    templates: list[TemplateSummary]


class TemplateDetail(TemplateSummary):
    """The documents and bootstrap files stored for one template."""

    documents: list[dict[str, Any]]
    files: dict[str, str]


class TemplatePath(BaseModel):
    """Name of a stored template."""

    name: str


class InitBody(BaseModel):
    """What `attack-range init` asks for. The response carries the new API key."""

    user_name: str = Field(description="User name stored in config.yaml and used in cloud resource names")
    password: str = Field(description="Password stored in config.yaml. It is not returned")


class InitResponse(BaseModel):
    """The stored user name and the new API key."""

    user_name: str
    api_key: str


class LoginBody(BaseModel):
    """The user name and password stored by `attack-range init`."""

    user: str = Field(description="User name stored in config.yaml")
    password: str = Field(description="Password stored in config.yaml")


class LoginResponse(BaseModel):
    """The API key for the matching user."""

    api_key: str


class ConfigChangeModel(BaseModel):
    """One document added, modified, or removed by an update."""

    kind: str
    name: str
    action: str
    parameters: list[str]


class BuildAccepted(BaseModel):
    """A deploy that is registered and still running. Poll GET /ranges/{range_id} for the later state."""

    action: Literal["build"] = "build"
    range_id: str
    name: str
    provider: str
    state: str = Field(
        description="building while infrastructure is created. GET then shows wait_for_vpn, built, or build_failed"
    )


class DestroyAccepted(BaseModel):
    """A destroy that has started. Poll GET /ranges/{range_id} for the later state."""

    action: Literal["destroy"] = "destroy"
    range_id: str
    name: str
    provider: str
    state: str = Field(description="destroying while infrastructure is removed. GET then shows destroyed or destroy_failed")


class ProvisionResponse(BaseModel):
    """Result of plan, build, update, or destroy."""

    action: str
    success: bool
    location: str | None = None
    range_id: str | None = None
    name: str | None = None
    provider: str | None = None
    state: str | None = None
    output: str = ""
    outputs: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None
    changes: list[ConfigChangeModel] = Field(default_factory=list)
    log: list[str] = Field(default_factory=list, description="Lines the provisioner emitted while the command ran")


class RangeSummary(BaseModel):
    """One row of `attack-range list`."""

    id: str
    name: str
    user_name: str
    provider: str
    location: str
    source: str
    local_state: bool
    state: str
    error: str | None = None
    created_at: str
    updated_at: str


class ListRangesResponse(BaseModel):
    """The ranges `attack-range list` would print."""

    ranges: list[RangeSummary]
    hidden: int = Field(description="Destroyed ranges left out. Pass all=true to include them")


class SegmentView(BaseModel):
    name: str
    zone: str
    cidr: str


class NetworkView(BaseModel):
    name: str
    cidr: str
    segments: list[SegmentView]


class ServerView(BaseModel):
    name: str
    username: str
    private_ip: str | None = None
    public_ip: str | None = None
    interfaces: list[str]


class HistoryEntry(BaseModel):
    state: str
    at: str
    message: str | None = None


class RangeDetail(RangeSummary):
    """One range, as `attack-range get` prints it."""

    outputs: dict[str, Any] = Field(default_factory=dict)
    history: list[HistoryEntry] = Field(default_factory=list)
    network: NetworkView | None = None
    servers: list[ServerView] = Field(default_factory=list)
    files: list[str] = Field(default_factory=list)
    documents_error: str | None = None
    wireguard_config: str | None = Field(
        None, description="WireGuard client configuration. Present once the range is waiting for the VPN"
    )


class UploadBody(BaseModel):
    """What `attack-range upload azure` accepts."""

    vhd: str = Field(description="Path to a .vhd or .vhd.bz2 file on this machine")
    region: str = Field(description="Azure region for the image, for example westeurope")
    os_type: Literal["Linux", "Windows"] = "Linux"
    generation: Literal["V1", "V2"] = Field("V1", description="Hyper-V generation of the VHD")


class UploadResponse(BaseModel):
    """The managed image created from a VHD, or why it was not."""

    success: bool
    path: str
    region: str = ""
    image_id: str = ""
    resource_group: str = ""
    image_name: str = ""
    error: str | None = None
    log: list[str] = Field(default_factory=list)


class ImageView(BaseModel):
    """One image `attack-range upload list` would print."""

    provider: str
    name: str
    image_id: str
    resource_group: str
    region: str
    os_type: str
    generation: str
    source: str
    uploaded_at: str


class ImageListResponse(BaseModel):
    images: list[ImageView]
    error: str | None = None


class DeleteImageQuery(BaseModel):
    """What `attack-range upload delete` accepts. The request itself confirms the delete."""

    image: str = Field(description="Image name or id, as shown by the image list")


class DeleteImageResponse(BaseModel):
    """The image that was deleted, or why it was not."""

    success: bool
    name: str = ""
    resource_group: str = ""
    image_id: str = ""
    error: str | None = None
    log: list[str] = Field(default_factory=list)
