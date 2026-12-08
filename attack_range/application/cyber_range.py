"""Cyber range: one Network, its Servers, its ManagedServices, and the bindings that realize them on one provider."""

from dataclasses import dataclass, field
from typing import Optional, Sequence
from uuid import UUID

from attack_range.domain.entities import (
    ManagedService,
    ManagedServiceBinding,
    Network,
    NetworkBinding,
    Server,
    ServerBinding,
)
from attack_range.domain.entities.common import Provider
from attack_range.domain.entities.managed_service_binding import REALIZERS, SERVICE_ATTRIBUTES
from attack_range.domain.entities.server import AnsibleStep
from attack_range.domain.value_objects.references import find_references

Document = Network | NetworkBinding | Server | ServerBinding | ManagedService | ManagedServiceBinding

SERVER_ATTRIBUTES = ("privateIp", "publicIp")
"""Attributes `${server.<name>.<attribute>}` can read."""


class CyberRangeError(ValueError):
    """Raised when a set of lab documents does not form a consistent cyber range."""


@dataclass(frozen=True)
class CyberRange:
    """Validated set of documents realized on a single provider."""

    network: Network
    network_binding: NetworkBinding
    servers: list[Server]
    server_bindings: dict[str, ServerBinding]
    provider: Provider
    bootstrap_files: dict[str, str] = field(default_factory=dict)
    """Contents of each `bootstrap.userData` file, keyed by file name."""
    id: Optional[UUID] = None
    """Id of the registered range. Templates that are only planned have none."""
    user_name: str = ""
    """User name copied from the attack range config. Resource names are built from it."""
    local_state: bool = False
    """Keep provisioner state next to the generated code instead of the provider's default store."""
    ssh_public_key: str = ""
    """OpenSSH public key of the range. AWS imports it as the key pair used by every server."""
    services: list[ManagedService] = field(default_factory=list)
    service_bindings: dict[str, ManagedServiceBinding] = field(default_factory=dict)
    """ManagedServiceBinding of each managed service, keyed by service name."""

    @property
    def name(self) -> str:
        return self.network.metadata.name

    @property
    def location(self) -> str:
        return self.network_binding.spec.location

    @property
    def tags(self) -> dict[str, str]:
        """Tags for every resource of the range, from the NetworkBinding."""
        return self.network_binding.spec.tags

    def binding(self, server: Server) -> ServerBinding:
        """Return the ServerBinding of this server."""
        return self.server_bindings[server.metadata.name]

    def service_binding(self, service: ManagedService) -> ManagedServiceBinding:
        """Return the ManagedServiceBinding of this managed service."""
        return self.service_bindings[service.metadata.name]

    @property
    def documents(self) -> list[Document]:
        """Every document of the range, bindings of this provider only."""
        return [
            self.network,
            self.network_binding,
            *self.servers,
            *self.server_bindings.values(),
            *self.services,
            *self.service_bindings.values(),
        ]

    def user_data(self, server: Server) -> Optional[str]:
        """Return the bootstrap file contents of this server."""
        if server.spec.bootstrap is None:
            return None
        return self.bootstrap_files[server.spec.bootstrap.user_data]


def assemble_cyber_range(
    documents: Sequence[Document],
    provider: Optional[Provider] = None,
    bootstrap_files: Optional[dict[str, str]] = None,
) -> CyberRange:
    """Check that the documents form one cyber range and keep the bindings of `provider`.

    Without a provider, the documents must bind the network to exactly one provider.
    """
    networks = [document for document in documents if isinstance(document, Network)]
    all_network_bindings = [document for document in documents if isinstance(document, NetworkBinding)]
    servers = [document for document in documents if isinstance(document, Server)]
    services = [document for document in documents if isinstance(document, ManagedService)]

    if provider is None:
        provider = _only_provider(all_network_bindings)
    network_bindings = [binding for binding in all_network_bindings if binding.spec.provider == provider]
    server_bindings = [
        document for document in documents
        if isinstance(document, ServerBinding) and document.spec.provider == provider
    ]

    if len(networks) != 1:
        raise CyberRangeError(f"needs exactly one Network document, found {len(networks)}")
    network = networks[0]
    network_name = network.metadata.name

    matching = [binding for binding in network_bindings if binding.spec.network == network_name]
    if len(matching) != 1 or len(network_bindings) != 1:
        raise CyberRangeError(
            f"needs exactly one {provider} NetworkBinding for network '{network_name}', "
            f"found {len(network_bindings)}"
        )
    network_binding = matching[0]

    service_bindings = [
        document for document in documents
        if isinstance(document, ManagedServiceBinding) and document.spec.provider == provider
    ]

    _check_servers(network, servers)
    bindings_by_server = _bind_servers(servers, server_bindings, provider)
    bindings_by_service = _bind_services(servers, services, service_bindings, provider)

    location = network_binding.spec.location
    for binding in bindings_by_server.values():
        if binding.spec.location != location:
            raise CyberRangeError(
                f"server binding '{binding.metadata.name}' location '{binding.spec.location}' "
                f"differs from network binding location '{location}'"
            )
    for service_binding in bindings_by_service.values():
        if service_binding.spec.location != location:
            raise CyberRangeError(
                f"managed service binding '{service_binding.metadata.name}' location "
                f"'{service_binding.spec.location}' differs from network binding location '{location}'"
            )
    _check_references(servers, services, bindings_by_service)

    files = bootstrap_files or {}
    for server in servers:
        if server.spec.bootstrap is not None and server.spec.bootstrap.user_data not in files:
            raise CyberRangeError(
                f"server '{server.metadata.name}' user data '{server.spec.bootstrap.user_data}' is missing"
            )

    return CyberRange(
        network=network,
        network_binding=network_binding,
        servers=servers,
        server_bindings=bindings_by_server,
        provider=provider,
        bootstrap_files=dict(files),
        services=services,
        service_bindings=bindings_by_service,
    )


def _only_provider(network_bindings: list[NetworkBinding]) -> Provider:
    providers = sorted({binding.spec.provider for binding in network_bindings})
    if len(providers) != 1:
        found = ", ".join(providers) or "none"
        raise CyberRangeError(f"choose a provider; the NetworkBindings name {found}")
    return providers[0]


def _check_servers(network: Network, servers: list[Server]) -> None:
    network_name = network.metadata.name
    segment_names = {segment.name for segment in network.spec.segments}
    filter_names = {filter_.name for filter_ in network.spec.filters}
    seen: set[str] = set()

    for server in servers:
        name = server.metadata.name
        if name in seen:
            raise CyberRangeError(f"duplicate server name '{name}'")
        seen.add(name)
        if server.spec.network != network_name:
            raise CyberRangeError(f"server '{name}' names unknown network '{server.spec.network}'")
        for interface in server.spec.interfaces:
            if interface.segment not in segment_names:
                raise CyberRangeError(
                    f"server '{name}' interface '{interface.name}' names unknown segment '{interface.segment}'"
                )
            for filter_name in interface.filters:
                if filter_name not in filter_names:
                    raise CyberRangeError(
                        f"server '{name}' interface '{interface.name}' names unknown filter '{filter_name}'"
                    )
            if interface.address != "auto":
                cidr = network.spec.segment_cidrs()[interface.segment]
                if interface.address not in cidr:
                    raise CyberRangeError(
                        f"server '{name}' interface '{interface.name}' address {interface.address} "
                        f"is outside segment '{interface.segment}' {cidr}"
                    )

    addresses = {
        interface.address
        for server in servers
        for interface in server.spec.interfaces
        if interface.address != "auto"
    }
    for route in network.spec.routes:
        if route.via not in addresses:
            raise CyberRangeError(f"route from '{route.from_}' via {route.via} is not a server interface")


def _bind_servers(
    servers: list[Server], server_bindings: list[ServerBinding], provider: Provider
) -> dict[str, ServerBinding]:
    server_names = {server.metadata.name for server in servers}
    bindings: dict[str, ServerBinding] = {}

    for binding in server_bindings:
        server_name = binding.spec.server
        if server_name not in server_names:
            raise CyberRangeError(f"server binding '{binding.metadata.name}' names unknown server '{server_name}'")
        if server_name in bindings:
            raise CyberRangeError(f"server '{server_name}' has more than one {provider} ServerBinding")
        bindings[server_name] = binding

    missing = sorted(server_names - bindings.keys())
    if missing:
        raise CyberRangeError(f"server '{missing[0]}' has no {provider} ServerBinding")
    return bindings


def _bind_services(
    servers: list[Server],
    services: list[ManagedService],
    service_bindings: list[ManagedServiceBinding],
    provider: Provider,
) -> dict[str, ManagedServiceBinding]:
    server_names = {server.metadata.name for server in servers}
    by_name: dict[str, ManagedService] = {}
    for service in services:
        name = service.metadata.name
        if name in by_name:
            raise CyberRangeError(f"duplicate managed service name '{name}'")
        if name in server_names:
            raise CyberRangeError(f"managed service '{name}' has the name of a server")
        by_name[name] = service

    bindings: dict[str, ManagedServiceBinding] = {}
    for binding in service_bindings:
        service_name = binding.spec.service
        service = by_name.get(service_name)
        if service is None:
            raise CyberRangeError(
                f"managed service binding '{binding.metadata.name}' names unknown managed service '{service_name}'"
            )
        if service_name in bindings:
            raise CyberRangeError(f"managed service '{service_name}' has more than one {provider} ManagedServiceBinding")
        allowed = REALIZERS.get(service.spec.type, frozenset())
        if binding.spec.realize not in allowed:
            choices = ", ".join(sorted(allowed)) or "none"
            raise CyberRangeError(
                f"managed service binding '{binding.metadata.name}' realizes '{binding.spec.realize}', "
                f"which cannot implement a {service.spec.type}; use one of: {choices}"
            )
        bindings[service_name] = binding

    missing = sorted(by_name.keys() - bindings.keys())
    if missing:
        raise CyberRangeError(f"managed service '{missing[0]}' has no {provider} ManagedServiceBinding")
    return bindings


def _check_references(
    servers: list[Server],
    services: list[ManagedService],
    service_bindings: dict[str, ManagedServiceBinding],
) -> None:
    """Every reference names an existing resource and an attribute it has.

    Servers are provisioned before managed services are deployed, so only managed services
    read `${output...}` values.
    """
    by_server = {server.metadata.name: server for server in servers}
    published = {
        server.metadata.name: {
            key
            for step in server.spec.provisioning
            if isinstance(step, AnsibleStep)
            for key in step.outputs
        }
        for server in servers
    }

    def check(owner: str, value: object, allow_outputs: bool) -> None:
        for reference in find_references(value):
            if reference.kind == "server":
                target = by_server.get(reference.name)
                if target is None:
                    raise CyberRangeError(f"{owner} references unknown server in {reference}")
                if reference.attribute not in SERVER_ATTRIBUTES:
                    raise CyberRangeError(
                        f"{owner} references {reference}; servers have {', '.join(SERVER_ATTRIBUTES)}"
                    )
                if reference.attribute == "publicIp" and not any(
                    interface.public for interface in target.spec.interfaces
                ):
                    raise CyberRangeError(f"{owner} references {reference}, but that server has no public interface")
            elif reference.kind == "service":
                binding = service_bindings.get(reference.name)
                if binding is None:
                    raise CyberRangeError(f"{owner} references unknown managed service in {reference}")
                attributes = SERVICE_ATTRIBUTES.get(binding.spec.realize, ())
                if reference.attribute not in attributes:
                    raise CyberRangeError(
                        f"{owner} references {reference}; {binding.spec.realize} has {', '.join(attributes)}"
                    )
            else:
                if not allow_outputs:
                    raise CyberRangeError(
                        f"{owner} references {reference}; only managed services read provisioning outputs"
                    )
                if reference.name not in by_server:
                    raise CyberRangeError(f"{owner} references unknown server in {reference}")
                if reference.attribute not in published[reference.name]:
                    raise CyberRangeError(
                        f"{owner} references {reference}, but no provisioning step of server "
                        f"'{reference.name}' lists '{reference.attribute}' in outputs"
                    )

    for server in servers:
        owner = f"server '{server.metadata.name}'"
        resolvable = [
            [step.vars, step.environment] for step in server.spec.provisioning if isinstance(step, AnsibleStep)
        ]
        check(owner, resolvable, allow_outputs=False)
        # Links are built when the range is shown, after provisioning, so they may read outputs too.
        hosts = [service.host for service in server.spec.services if service.host is not None]
        check(owner, hosts, allow_outputs=True)
        everywhere = find_references(server.model_dump(mode="json"))
        if len(everywhere) != len(find_references(resolvable)) + len(find_references(hosts)):
            raise CyberRangeError(f"{owner} has references outside provisioning vars, environment, and service hosts")
    for service in services:
        owner = f"managed service '{service.metadata.name}'"
        render_vars = service.spec.render.vars if service.spec.render is not None else {}
        check(owner, render_vars, allow_outputs=True)
        if len(find_references(service.model_dump(mode="json"))) != len(find_references(render_vars)):
            raise CyberRangeError(f"{owner} has references outside render vars")
