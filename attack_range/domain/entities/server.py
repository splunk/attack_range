"""Server document: one guest attached to segments of a Network."""

from ipaddress import IPv4Address
from pathlib import PurePosixPath
from typing import Annotated, Any, Literal, Optional, Union

from pydantic import AnyUrl, Field, StringConstraints, UrlConstraints, model_validator

from .common import ApiVersion, FileName, Metadata, Name, SpecModel, require_unique

PublicKey = Annotated[str, StringConstraints(pattern=r"^(ssh-|ecdsa-|sk-)\S+ \S+")]
RoleName = Annotated[str, StringConstraints(pattern=r"^[\w-]+(\.[\w-]+)?$")]
HttpsUrl = Annotated[AnyUrl, UrlConstraints(allowed_schemes=["https"])]
Revision = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][\w.-]*$")]
GroupName = Annotated[str, StringConstraints(pattern=r"^[A-Za-z][\w.-]*$")]
OutputKey = Annotated[str, StringConstraints(pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")]


class Winrm(SpecModel):
    """WinRM settings Ansible uses to provision a Windows guest."""

    port: int = Field(default=5985, ge=1, le=65535)
    scheme: Literal["http", "https"] = "http"
    transport: Literal["basic", "ntlm", "credssp", "kerberos"] = "basic"
    cert_validation: Literal["ignore", "validate"] = "ignore"
    timeout_seconds: int = Field(default=600, ge=1)


class Access(SpecModel):
    """How the provisioner logs in to the guest."""

    username: str = Field(min_length=1)
    password: Optional[str] = Field(default=None, min_length=1)
    """Login password. `$PASSWORD$` is replaced from the home config."""
    ssh_key: Optional[str] = Field(default=None, min_length=1)
    """Private key used for SSH. `range` is the key generated for the range."""
    winrm: Optional[Winrm] = None
    """Set when this guest is provisioned over WinRM. The connection then uses `password`."""
    authorized_keys: list[PublicKey] = Field(default_factory=list)
    """Extra public keys installed for this user. The range key is separate and is always installed."""

    @model_validator(mode="after")
    def _one_credential(self) -> "Access":
        if self.password is not None and self.ssh_key is not None:
            raise ValueError("access sets either password or sshKey")
        if self.password is None and self.ssh_key is None:
            self.ssh_key = "range"
        if self.winrm is not None and self.password is None:
            raise ValueError("winrm access uses a password")
        return self


class Interface(SpecModel):
    """Attachment of the server to one segment."""

    name: str = Field(min_length=1)
    segment: Name
    address: Union[Literal["auto"], IPv4Address]
    public: bool = False
    filters: list[Name] = Field(default_factory=list)


class Bootstrap(SpecModel):
    """Guest bootstrap file.

    When this block is omitted, `config/user_data/<server>.<provider>.*` is used when
    that file exists. A set name such as `win.ps1` uses `config/user_data/win.<provider>.ps1`
    when that file exists. Any other name is read from `user-data/` next to the template.
    """

    user_data: FileName


class AnsibleStep(SpecModel):
    """Runs one Ansible role against the guest.

    Without `repository`, `role` is installed from Ansible Galaxy. With `repository`,
    the provisioner clones that git repository and uses the role at `rolePath`
    (the repository root when `rolePath` is omitted).
    """

    type: Literal["ansible"]
    role: RoleName
    connection: Optional[Literal["ssh", "local"]] = None
    """`local` runs the role on the controller. Use it for an appliance that has no Ansible login."""
    repository: Optional[HttpsUrl] = None
    """Git repository cloned instead of installing `role` from Ansible Galaxy."""
    revision: Optional[Revision] = None
    """Branch or tag to clone. Requires `repository`."""
    role_path: Optional[str] = None
    """Directory of the role inside `repository`."""
    groups: list[GroupName] = Field(default_factory=list)
    """Inventory groups this guest joins before the role runs."""
    collections: list[RoleName] = Field(default_factory=list)
    """Ansible collections installed before the role."""
    environment: dict[str, str] = Field(default_factory=dict)
    """Environment variables for this role, including tasks delegated to localhost."""
    after: list[Name] = Field(default_factory=list)
    """Servers whose provisioning must finish before this server starts."""
    vars: dict[str, Any] = Field(default_factory=dict)
    """Role variables. Values may reference `${server.<name>.publicIp|privateIp}` and
    `${service.<name>.<attribute>}`."""
    outputs: list[OutputKey] = Field(default_factory=list)
    """Keys of the `ar_outputs` fact the role sets. Managed services read them as
    `${output.<server>.<key>}`."""

    @model_validator(mode="after")
    def _repository_fields(self) -> "AnsibleStep":
        if self.repository is None and (self.revision is not None or self.role_path is not None):
            raise ValueError("revision and rolePath require repository")
        if self.role_path is not None:
            path = PurePosixPath(self.role_path)
            if path.is_absolute() or ".." in path.parts:
                raise ValueError("rolePath is a relative path inside the repository")
        if any(group in {"all", "ungrouped"} for group in self.groups):
            raise ValueError("groups cannot be all or ungrouped")
        if any(not key.isidentifier() or not value for key, value in self.environment.items()):
            raise ValueError("environment keys are identifiers and values are non-empty")
        require_unique("group", list(self.groups))
        require_unique("collection", list(self.collections))
        require_unique("followed server", list(self.after))
        require_unique("output", list(self.outputs))
        return self


class LocalPythonStep(SpecModel):
    """Copies a script from tmp/python to the guest and runs it with python3."""

    type: Literal["python"]
    source: Literal["local"]
    file: FileName


class RemotePythonStep(SpecModel):
    """Downloads a script on the guest and runs it with python3."""

    type: Literal["python"]
    source: Literal["remote"]
    url: HttpsUrl


PythonStep = Annotated[Union[LocalPythonStep, RemotePythonStep], Field(discriminator="source")]
ProvisioningStep = Annotated[Union[AnsibleStep, PythonStep], Field(discriminator="type")]


ServiceScheme = Literal["http", "https", "ssh", "rdp"]

DEFAULT_PORTS: dict[str, int] = {"http": 80, "https": 443, "ssh": 22, "rdp": 3389}
"""Port each service scheme uses when `port` is omitted."""


class Service(SpecModel):
    """A service on the guest that the web console links to. Display only: nothing is provisioned.

    The host comes from the server's addresses after the build, or from `host`. `$USER$` and
    `$PASSWORD$` in `username` and `password` are replaced from the home config.
    """

    name: str = Field(min_length=1)
    scheme: ServiceScheme = "https"
    port: Optional[int] = Field(default=None, ge=1, le=65535)
    """Defaults to the scheme's standard port."""
    path: str = "/"
    address: Literal["auto", "public", "private"] = "auto"
    """Which server address the link uses. `auto` uses the public address when there is one."""
    host: Optional[str] = Field(default=None, min_length=1)
    """Host name the link uses instead of a server address, such as `${server.web.publicIp}.sslip.io`.
    May hold `${server...}`, `${service...}`, and `${output...}` references."""
    username: Optional[str] = Field(default=None, min_length=1)
    password: Optional[str] = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def _absolute_path(self) -> "Service":
        if not self.path.startswith("/"):
            raise ValueError("service path starts with /")
        return self


class ServerSpec(SpecModel):
    """Body of a Server document."""

    network: Name
    access: Access
    interfaces: list[Interface] = Field(min_length=1)
    bootstrap: Optional[Bootstrap] = None
    provisioning: list[ProvisioningStep] = Field(default_factory=list)
    services: list[Service] = Field(default_factory=list)
    """Services the web console lists with a link and credentials."""

    @property
    def primary_interface(self) -> Interface:
        """The first interface, which carries the default route."""
        return self.interfaces[0]

    @model_validator(mode="after")
    def _unique_names(self) -> "ServerSpec":
        require_unique("interface", [interface.name for interface in self.interfaces])
        require_unique("service", [service.name for service in self.services])
        return self


class Server(SpecModel):
    """One guest that a ServerBinding realizes on a provider."""

    api_version: ApiVersion
    kind: Literal["Server"]
    metadata: Metadata
    spec: ServerSpec
