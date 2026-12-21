"""Request and response models. flask-openapi3 turns these into the OpenAPI document."""

import datetime
from typing import Any, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field, model_validator


class ErrorResponse(BaseModel):
    """A command that did not run, or a request the API refused."""

    error: str


class BuildBody(BaseModel):
    """What `attack-range build` accepts. New ranges are only built from templates."""

    template: str = Field(
        description="Name of a template: a shipped one such as aws/ar_aws_splunk_minimal, "
        "or one stored by POST /templates"
    )
    sets: list[str] = Field(
        default_factory=list,
        description="Field replacements, each NAME.PATH=VALUE, the same as --set. VALUE is YAML",
    )
    local_state: bool = Field(
        False,
        description="Keep Terraform state in the range folder instead of S3, Azure Blob Storage, or Cloud Storage",
    )
    name: str | None = Field(
        None,
        description="Name stored for this range. Optional. The template network name is used when this is omitted. "
        "Cloud resources keep the network name",
    )

    @model_validator(mode="before")
    @classmethod
    def _template_only(cls, data: Any) -> Any:
        if isinstance(data, dict) and "location" in data:
            raise ValueError("A range is built from a template only. Send template instead of location.")
        return data


_DOCUMENTS_DESCRIPTION = (
    "Config files sent in the request instead of a path: file name to text. "
    "Names end in .yaml, .yml, or .json. JSON is read as YAML"
)


class UpdateAddBody(BaseModel):
    """What `attack-range update add` accepts."""

    location: str | None = Field(
        None, description="A .yaml file, or a directory of them, to merge into the range"
    )
    documents: dict[str, str] | None = Field(None, description=_DOCUMENTS_DESCRIPTION)
    terraform: str = Field("terraform", description="Terraform binary to run")
    sets: list[str] = Field(
        default_factory=list,
        description="Field replacements, each NAME.PATH=VALUE, the same as --set. VALUE is YAML",
    )

    @model_validator(mode="after")
    def _one_source(self) -> "UpdateAddBody":
        if (self.location is None) == (self.documents is None):
            raise ValueError("Send either location or documents.")
        return self


class UpdateChangeBody(BaseModel):
    """What `attack-range update change` accepts."""

    location: str | None = Field(
        None,
        description="A modified .yaml file, or a directory of them, already in the range. "
        "Optional with sets, which then edit the documents stored for the range",
    )
    documents: dict[str, str] | None = Field(None, description=_DOCUMENTS_DESCRIPTION)
    terraform: str = Field("terraform", description="Terraform binary to run")
    sets: list[str] = Field(
        default_factory=list,
        description="Field replacements, each NAME.PATH=VALUE, the same as --set. VALUE is YAML. "
        "For example ar.spec.perimeter={sources: [198.51.100.4/32]}",
    )

    @model_validator(mode="after")
    def _source_or_sets(self) -> "UpdateChangeBody":
        if self.location is not None and self.documents is not None:
            raise ValueError("Send location or documents, not both.")
        if self.location is None and self.documents is None and not self.sets:
            raise ValueError("Send location, documents, sets, or a source with sets.")
        return self


class ShareBody(BaseModel):
    """What `attack-range share` accepts."""

    name: str = Field(
        description="Who the range is shared with, such as alice. 1 to 32 lowercase letters, digits, or hyphens",
        examples=["alice"],
    )
    source: str = Field(
        description="Public IPv4 address or prefix they connect from, such as 198.51.100.4 or "
        "198.51.100.0/24. 0.0.0.0 or 0.0.0.0/0 opens the perimeter to every address",
        examples=["198.51.100.4"],
    )
    terraform: str = Field("terraform", description="Terraform binary to run")


class UnshareBody(BaseModel):
    """What `attack-range unshare` accepts."""

    name: str = Field(description="Share to revoke, as listed in the range's shares")
    keep_source: bool = Field(
        False, description="Leave the perimeter as it is, even when the share opened it for this address"
    )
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
        description="Destroy a range that is still building or destroying, and stop its terraform, ansible, and ssh processes",
    )


class ListRangesQuery(BaseModel):
    """What `attack-range list` accepts."""

    all: bool = Field(False, description="Include destroyed ranges")


class RangePath(BaseModel):
    """Id of a range, as shown by list."""

    range_id: UUID


class TemplateBody(BaseModel):
    """A named range template. Documents use the same fields as the YAML range config."""

    name: str = Field(description="Unique template name. Used later as template on build")
    title: Optional[str] = Field(
        default=None,
        description="Display name stored in template.yaml. Defaults to name",
    )
    description: Optional[str] = Field(default=None, description="Description stored in template.yaml")
    references: Optional[list[str]] = Field(
        default=None, description="Links stored in template.yaml, such as the report a lab is based on"
    )
    documents: list[dict[str, Any]] = Field(
        default_factory=list,
        description="Network, NetworkBinding, Server, and ServerBinding documents, in camelCase",
    )
    document_files: dict[str, str] = Field(
        default_factory=dict,
        description="Config files keyed by file name (.yaml, .yml, or .json), as written in a range folder. "
        "Each file can hold several YAML documents",
    )
    files: dict[str, str] = Field(
        default_factory=dict,
        description="Bootstrap files keyed by file name, such as win.ps1",
    )

    @model_validator(mode="after")
    def _some_documents(self) -> "TemplateBody":
        if not self.documents and not self.document_files:
            raise ValueError("Send documents or document_files.")
        return self


class TemplateInfo(BaseModel):
    """The template.yaml of a template: its display name, description, id, and date."""

    id: UUID
    name: str
    description: str
    references: list[str] = Field(default_factory=list, description="Links to reports or articles")
    date: datetime.date


class TemplateSummary(BaseModel):
    """One stored template."""

    name: str
    provider: str
    network: str
    info: Optional[TemplateInfo] = Field(default=None, description="From template.yaml. Null when the template has none")


class TemplateListResponse(BaseModel):
    templates: list[TemplateSummary]


class TemplateDetail(TemplateSummary):
    """The documents and bootstrap files stored for one template."""

    documents: list[dict[str, Any]]
    document_files: dict[str, str] = Field(
        default_factory=dict, description="The config files as written, keyed by file name"
    )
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

    action: Literal["build", "continue"] = "build"
    range_id: str
    name: str
    provider: str
    state: str = Field(
        description="building while infrastructure is created. GET then shows wait_for_vpn, built, or build_failed"
    )
    log_id: str = Field(description="Command log to follow with GET /ranges/{range_id}/logs/{log_id}")


class UpdateAccepted(BaseModel):
    """An update, share, unshare, or provision that has started. Poll GET /ranges/{range_id} for the later state."""

    action: Literal["update", "share", "unshare", "provision"] = "update"
    range_id: str
    name: str
    provider: str
    state: str = Field(
        description="building while the changed documents are applied. GET then shows built or build_failed"
    )
    log_id: str = Field(description="Command log to follow with GET /ranges/{range_id}/logs/{log_id}")


class DestroyAccepted(BaseModel):
    """A destroy that has started. Poll GET /ranges/{range_id} for the later state."""

    action: Literal["destroy"] = "destroy"
    range_id: str
    name: str
    provider: str
    state: str = Field(description="destroying while infrastructure is removed. The range is then deleted, or GET shows destroy_failed")
    log_id: str = Field(description="Command log to follow with GET /ranges/{range_id}/logs/{log_id}")


class ProvisionResponse(BaseModel):
    """Result of build, update, or destroy."""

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
    perimeter: list[str] | None = Field(
        None, description="Outside prefixes that may reach internet-exposed segments. null means not restricted"
    )
    segments: list[SegmentView]


class ServiceView(BaseModel):
    name: str
    scheme: str
    port: int
    host: str | None = None
    url: str | None = None
    username: str | None = None
    password: str | None = None


class ServerView(BaseModel):
    name: str
    username: str
    private_ip: str | None = None
    public_ip: str | None = None
    platform: Literal["windows", "linux"] = Field(
        "linux", description="windows when Ansible reaches the server over WinRM, otherwise linux"
    )
    interfaces: list[str]
    services: list[ServiceView] = Field(default_factory=list)


class ManagedServiceView(BaseModel):
    """A cloud or SaaS service of the range, such as an AWS Amplify website."""

    name: str
    type: str = Field(description="Service type, for example static-site")
    provider: str
    realize: str = Field(description="What realizes it at the provider, for example amplify-app")
    location: str
    url: str | None = Field(None, description="Public URL once the build has created the service")


class HistoryEntry(BaseModel):
    state: str
    at: str
    message: str | None = None


class ShareView(BaseModel):
    """Someone the range is shared with."""

    name: str
    address: str = Field(description="Their address inside the WireGuard tunnel")
    source: str = Field(description="Perimeter prefix they connect from")
    added_source: bool = Field(description="The share added `source` to the perimeter. Unshare removes it again")
    created_at: str
    config: str | None = Field(None, description="Their WireGuard client configuration, holding their private key")


class ProvisionBody(BaseModel):
    """Servers whose Ansible roles run again."""

    servers: list[str] = Field(min_length=1, description="Server names, as listed in the range's provisioning")


class SimulationBody(BaseModel):
    """An Atomic Red Team run on one server: a technique and the atomic tests of it to run."""

    server: str = Field(description="Server to run the atomic tests on, as listed in the range's servers")
    technique: str = Field(description="MITRE ATT&CK technique id, for example T1059.003")
    guids: list[str] | None = Field(
        None,
        description="auto_generated_guid of each atomic test to run, as GET /atomics/{technique} lists them. "
        "Leave it out to run every atomic test of the technique",
    )
    repository: str | None = Field(
        None,
        description="GitHub atomic-red-team repository the atomics come from. Defaults to "
        "https://github.com/redcanaryco/atomic-red-team. A fork must keep the name atomic-red-team",
    )
    branch: str | None = Field(None, description="Branch of the repository. Defaults to master. Cannot contain '/'")
    input_args: dict[str, str | int | float | bool] = Field(
        default_factory=dict, description="Input arguments passed to Invoke-AtomicTest -InputArgs"
    )

class SplunkExportBody(BaseModel):
    """A Splunk search whose events are exported raw."""

    search: str = Field(min_length=1, description="SPL search. A leading `search` is added unless it starts with `search` or `|`")
    earliest_time: str = Field("-24h", description="Splunk earliest_time, for example -1h, -24h, or -7d@d")
    latest_time: str = Field("now", description="Splunk latest_time, for example now")
    max_results: int = Field(1000, ge=1, le=50000, description="Most events to export")
    server: str | None = Field(None, description="Splunk server to search. Defaults to the range's first Splunk server")


class SplunkExportResponse(BaseModel):
    server: str = Field(description="Splunk server that ran the search")
    splunk_host: str = Field(description="Address of its management API")
    search: str = Field(description="The search that ran")
    earliest_time: str
    latest_time: str
    max_results: int
    event_count: int
    truncated: bool = Field(description="True when the export stopped at max_results")
    events: list[str] = Field(description="The _raw value of each event, in the order Splunk returned them")


class SimulationPath(BaseModel):
    range_id: UUID
    simulation_id: str


class SimulationPhaseView(BaseModel):
    """Output of the prerequisite or cleanup step of one atomic."""

    return_code: int = -1
    stdout: str = ""
    stderr: str = ""
    skipped: bool = False


SimulationOutcome = Literal["succeeded", "errors", "failed", "timed_out", "not_run"]
"""succeeded: exit code 0 and no error in the output. errors: exit code 0, but the test or its
prerequisites printed errors. failed: non-zero exit code. not_run: Invoke-AtomicTest ran no test."""


class SimulationTestView(BaseModel):
    """One atomic test as Invoke-AtomicTest logged it."""

    technique: str | None = None
    test_number: str | None = None
    test_name: str | None = None
    guid: str | None = None
    exit_code: str | None = None
    executed_at: str | None = None
    outcome: SimulationOutcome | None = None


class SimulationIssueView(BaseModel):
    """An error found in the output of an atomic test, its prerequisites, or its cleanup."""

    source: Literal["execution", "prerequisites", "cleanup"]
    test: str | None = Field(None, description="Test it belongs to, as TECHNIQUE-NUMBER, when the output says")
    message: str
    error_id: str | None = Field(None, description="PowerShell FullyQualifiedErrorId")
    category: str | None = Field(None, description="PowerShell CategoryInfo")
    count: int = Field(1, description="Times the same error was printed")


class SimulationResultView(BaseModel):
    """How one technique or atomic test ran."""

    technique: str
    guid: str = ""
    input_args: dict[str, Any] = Field(default_factory=dict)
    success: bool = Field(description="The outcome is succeeded")
    outcome: SimulationOutcome | None = None
    issues: list[SimulationIssueView] = Field(default_factory=list)
    failed: bool = False
    timed_out: bool = False
    return_code: int = -1
    started_at: str = ""
    finished_at: str = ""
    duration: str = ""
    stdout: str = ""
    stderr: str = ""
    error: str = ""
    tests: list[SimulationTestView] = Field(default_factory=list)
    prereqs: SimulationPhaseView | None = None
    cleanup: SimulationPhaseView | None = None


class SimulationSummaryView(BaseModel):
    """Outcomes per atomic test where Invoke-AtomicTest logged the tests, otherwise per run."""

    total: int
    tests: int
    succeeded: int
    errors: int = 0
    failed: int
    timed_out: int
    not_run: int = 0


class SimulationView(BaseModel):
    """An Atomic Red Team run and, once it ended, its results."""

    id: str
    range_id: str
    server: str
    technique: str
    guids: list[str] = Field(default_factory=list, description="Atomic tests chosen. Empty runs every test")
    repository: str
    repository_owner: str
    branch: str
    input_args: dict[str, str] = Field(default_factory=dict)
    timeout_seconds: int = Field(description="Seconds Invoke-AtomicTest lets the atomic test run")
    status: Literal["running", "succeeded", "failed", "interrupted"]
    error: str | None = None
    created_at: str
    finished_at: str | None = None
    log_id: str = Field(description="Command log to follow with GET /ranges/{range_id}/logs/{log_id}")
    summary: SimulationSummaryView | None = None
    results: list[SimulationResultView] = Field(default_factory=list)


class AtomicsQuery(BaseModel):
    repository: str | None = Field(None, description="GitHub atomic-red-team repository. Defaults to redcanaryco")
    branch: str | None = Field(None, description="Branch of the repository. Defaults to master")


class AtomicsPath(BaseModel):
    technique: str = Field(description="MITRE ATT&CK technique id, for example T1059.003")


class AtomicIndexTestView(BaseModel):
    number: int
    name: str
    guid: str
    executor: str = ""
    platforms: list[str] = Field(default_factory=list, description="windows, linux, macos. Empty: another platform")


class AtomicIndexTechniqueView(BaseModel):
    technique: str
    name: str
    tactics: list[str]
    tests: list[AtomicIndexTestView]


class AtomicIndexView(BaseModel):
    """Every technique with atomic tests in a repository."""

    source: str
    tactics: list[str] = Field(description="MITRE ATT&CK tactics, in kill-chain order")
    techniques: list[AtomicIndexTechniqueView]


class AtomicArgumentView(BaseModel):
    name: str
    description: str = ""
    type: str = ""
    default: str = ""


class AtomicTestView(BaseModel):
    """One atomic test of a technique, as its YAML declares it."""

    number: int
    guid: str
    name: str
    description: str = ""
    platforms: list[str] = Field(default_factory=list)
    executor: str = ""
    elevation_required: bool = False
    input_arguments: list[AtomicArgumentView] = Field(default_factory=list)


class AtomicTechniqueView(BaseModel):
    """A technique with its ATT&CK description and its atomic tests."""

    technique: str
    display_name: str
    description: str | None = Field(None, description="Description from MITRE ATT&CK, as plain paragraphs")
    url: str = Field(description="The technique on attack.mitre.org")
    source: str = Field(description="The technique's folder in the atomic-red-team repository")
    tests: list[AtomicTestView]


class SimulationListResponse(BaseModel):
    simulations: list[SimulationView]


class RoleResultView(BaseModel):
    """How one Ansible role of a server ended in its last provisioning run."""

    role: str
    status: Literal["succeeded", "failed", "not_run"]
    ok: int = Field(0, description="Tasks that ran without changing anything")
    changed: int = Field(0, description="Tasks that changed the server")
    failed: int = 0
    skipped: int = 0
    error: str | None = None
    failed_task: str | None = None


class ServerProvisioningView(BaseModel):
    """The last provisioning run of a server that declares Ansible roles."""

    server: str
    status: Literal["never", "pending", "running", "succeeded", "failed", "not_started", "interrupted"] = Field(
        description="never: not provisioned since results are recorded. interrupted: the run ended without a result"
    )
    started_at: str | None = None
    finished_at: str | None = None
    attempts: int = Field(0, description="Times the play ran")
    error: str | None = None
    roles: list[RoleResultView] = Field(default_factory=list)
    can_provision: bool = Field(description="The server has an address, so its roles can run again")


class RangeDetail(RangeSummary):
    """One range, as `attack-range get` prints it."""

    outputs: dict[str, Any] = Field(default_factory=dict)
    history: list[HistoryEntry] = Field(default_factory=list)
    network: NetworkView | None = None
    servers: list[ServerView] = Field(default_factory=list)
    managed_services: list[ManagedServiceView] = Field(default_factory=list)
    files: list[str] = Field(default_factory=list)
    file_contents: dict[str, str] = Field(
        default_factory=dict, description="Text of each config file in `files`, keyed by its name"
    )
    documents: list[dict[str, Any]] = Field(
        default_factory=list,
        description="The YAML documents in the range's config files, as written. Files that do not parse are left out",
    )
    documents_error: str | None = None
    wireguard_config: str | None = Field(
        None, description="WireGuard client configuration. Present once the range is waiting for the VPN"
    )
    shares: list[ShareView] = Field(
        default_factory=list, description="People the range is shared with, each with their own WireGuard configuration"
    )
    provisioning: list[ServerProvisioningView] = Field(
        default_factory=list, description="Servers with Ansible roles and how their last provisioning ended"
    )
    provisioning_error: str | None = Field(None, description="Set when the stored provisioning results cannot be read")


class UploadBody(BaseModel):
    """What `attack-range upload azure` accepts."""

    vhd: str = Field(description="Path to a .vhd or .vhd.bz2 file on this machine")
    region: str = Field(description="Azure region for the image, for example westeurope")
    os_type: Literal["Linux", "Windows"] = "Linux"
    generation: Literal["V1", "V2"] = Field("V1", description="Hyper-V generation of the VHD")


class FileFingerprintBody(BaseModel):
    """A file the browser picked: its name, size, and SHA-256 of its first and last MiB."""

    name: str = Field(description="File name, without folders")
    size: int = Field(ge=1, description="Size in bytes")
    head_sha256: str = Field(pattern=r"^[0-9a-f]{64}$", description="SHA-256 of the first MiB")
    tail_sha256: str = Field(pattern=r"^[0-9a-f]{64}$", description="SHA-256 of the last MiB")


class StagedUploadPath(BaseModel):
    upload_id: str


class ChunkQuery(BaseModel):
    offset: int = Field(ge=0, description="Bytes already received. Use `received` from the last response")


class StagedUploadResponse(BaseModel):
    """A file being received in chunks into `~/.attack_range/uploads/`."""

    upload_id: str
    name: str
    size: int
    received: int
    complete: bool
    path: str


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


class UploadAccepted(BaseModel):
    """An image upload that has started. Follow GET /images/logs/{log_id} until it is finished."""

    action: Literal["upload"] = "upload"
    path: str
    region: str
    log_id: str


class DeleteImageAccepted(BaseModel):
    """An image delete that has started. Follow GET /images/logs/{log_id} until it is finished."""

    action: Literal["delete"] = "delete"
    name: str
    log_id: str


class LogView(BaseModel):
    """One command log."""

    id: str
    action: str = Field(description="build, continue, update, destroy, upload, or delete")
    subject: str = ""
    started_at: str | None = None
    finished: bool = Field(description="False while the command runs, or when its process was killed")
    status: str | None = Field(None, description="How it ended: a range state, succeeded, failed, or interrupted")
    error: str | None = None
    size: int


class LogListResponse(BaseModel):
    logs: list[LogView] = Field(description="Newest first")


class LogChunkResponse(BaseModel):
    """Log text from `offset`. Request again with the returned `offset` to follow the log."""

    id: str
    text: str
    offset: int
    size: int
    finished: bool
    status: str | None = None
    error: str | None = None


class RangeLogPath(BaseModel):
    range_id: UUID
    log_id: str


class ImageLogPath(BaseModel):
    log_id: str


class LogQuery(BaseModel):
    offset: int = Field(0, ge=0, description="Byte offset to read from. Use the offset of the previous response")
