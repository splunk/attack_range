"""GCP renderer: VPC network, subnetworks, routes, Cloud NAT, firewall rules, and Compute Engine instances.

GCP has no route table per subnet and no subnet firewall, so the renderer maps both onto
network tags. Every instance carries the tag of its segment and a tag of its own:

* The VPC is created without its default internet route. One tagged route sends 0.0.0.0/0 to
  the default internet gateway, for the segments that have an internet gateway or a NAT.
  Segments without either have no way out, like an AWS subnet without a route.
* Appliance routes (`spec.routes`) are tagged with the segment they start from.
* Firewall rules target the server tag. A filtered server gets the allow rules of its filters
  and a deny-all egress rule; ingress is denied by GCP's implied rule. An unfiltered server
  accepts traffic from inside the range. On an internet-exposed segment with a perimeter,
  ingress sources are cut down to the perimeter and the range address space, the way the AWS
  network ACL limits what the security groups can admit.

An instance has one interface per VPC network, so a server with more than one interface is
rejected.
"""

import os
import shutil
import subprocess
from functools import lru_cache
from ipaddress import IPv4Network
from typing import Any, Optional

from attack_range.application.cyber_range import CyberRange
from attack_range.domain.entities import Server
from attack_range.domain.entities.network import IngressRule
from attack_range.domain.entities.network_binding import GcpNetworkBindingSpec
from attack_range.domain.entities.server_binding import GcpServerBindingSpec, GcpServerSettings

from ..wireguard import WireGuardError, access_sources, listen_port, load_gateway, overlay_network

from .services import render_services
from .base import (
    RenderError,
    Renderer,
    TerraformDocument,
    data_ref,
    literal,
    port_ranges,
    ref,
    rule_prefixes,
    tf_name,
)
from .gcp_names import NAME_LIMIT, gcp_name, labels, network_tag

NETWORK = "network"
INTERNET_ROUTE = "internet"
ZONES = "available"
VPN = "wireguard"
WINDOWS_NAME_LIMIT = 15
RULE_PRIORITY = 1000
APPLIANCE_ROUTE_PRIORITY = 900
DENY_PRIORITY = 65000
PROTOCOLS = {"tcp": "tcp", "udp": "udp", "icmp": "icmp", "any": "all"}
PROJECT_VARIABLES = ("GOOGLE_PROJECT", "GOOGLE_CLOUD_PROJECT", "GCLOUD_PROJECT", "CLOUDSDK_CORE_PROJECT")


@lru_cache(maxsize=1)
def _gcloud_project() -> Optional[str]:
    if shutil.which("gcloud") is None:
        return None
    try:
        completed = subprocess.run(
            ["gcloud", "config", "get-value", "project"],
            check=False,
            capture_output=True,
            text=True,
            timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    project = completed.stdout.strip()
    return project if completed.returncode == 0 and project and project != "(unset)" else None


def gcp_project(configured: Optional[str] = None) -> Optional[str]:
    """The project from the binding, the environment variables the provider reads, or gcloud."""
    if configured:
        return configured
    for variable in PROJECT_VARIABLES:
        if os.environ.get(variable):
            return os.environ[variable]
    return _gcloud_project()


def intersect(prefixes: list[str], allowed: list[str]) -> list[str]:
    """The parts of `prefixes` that lie inside `allowed`, as CIDR blocks."""
    result: list[str] = []
    for text in prefixes:
        prefix = IPv4Network(text)
        for allowed_text in allowed:
            bound = IPv4Network(allowed_text)
            if prefix.subnet_of(bound):
                result.append(str(prefix))
            elif bound.subnet_of(prefix):
                result.append(str(bound))
    return list(dict.fromkeys(result))


def windows_script(script: str) -> str:
    """The PowerShell body of a bootstrap file, without the EC2 `<powershell>` wrapper."""
    text = script.strip()
    if text.startswith("<powershell>"):
        text = text[len("<powershell>"):].strip()
    if text.endswith("</powershell>"):
        text = text[: -len("</powershell>")].strip()
    return text + "\n"


class GcpRenderer(Renderer):
    """Renders a cyber range for the hashicorp/google provider."""

    def render(self, cyber_range: CyberRange) -> dict[str, Any]:
        binding = cyber_range.network_binding.spec
        if not isinstance(binding, GcpNetworkBindingSpec):
            raise RenderError("GcpRenderer needs a gcp NetworkBinding")

        doc = TerraformDocument()
        settings: dict[str, Any] = {"region": cyber_range.location, "default_labels": labels(cyber_range)}
        project = gcp_project(binding.gcp.project)
        if project:
            settings["project"] = project
        doc.require_provider("google", "hashicorp/google", "~> 6.0", settings)

        self._network(doc, cyber_range)
        self._routing(doc, cyber_range, binding)

        servers: dict[str, Any] = {}
        for server in cyber_range.servers:
            servers[server.metadata.name] = self._server(doc, cyber_range, binding, server)
        self._wireguard(doc, cyber_range)
        doc.add_output("network", ref("google_compute_network", NETWORK, "name"))
        doc.add_output("servers", servers)
        if cyber_range.services:
            doc.add_output("services", render_services(doc, cyber_range))
        return doc.to_dict()

    def _network(self, doc: TerraformDocument, cyber_range: CyberRange) -> None:
        spec = cyber_range.network.spec
        doc.add_resource("google_compute_network", NETWORK, {
            "name": gcp_name(cyber_range, cyber_range.name),
            "auto_create_subnetworks": False,
            "routing_mode": "REGIONAL",
            "delete_default_routes_on_create": True,
        })
        for segment, cidr in spec.segment_cidrs().items():
            doc.add_resource("google_compute_subnetwork", tf_name(segment), {
                "name": gcp_name(cyber_range, segment),
                "region": cyber_range.location,
                "network": ref("google_compute_network", NETWORK, "self_link"),
                "ip_cidr_range": str(cidr),
                "private_ip_google_access": True,
            })
        doc.add_data("google_compute_zones", ZONES, {"region": cyber_range.location, "status": "UP"})

    def _routing(self, doc: TerraformDocument, cyber_range: CyberRange, binding: GcpNetworkBindingSpec) -> None:
        spec = cyber_range.network.spec
        internet_segments = self.internet_gateway_segments(cyber_range)
        if internet_segments:
            self.require(binding.realize.internet, "network has an internet gateway but realize.internet is not set")

        served: dict[str, list[str]] = {}
        for segment, gateway in self.nat_routes(cyber_range):
            served.setdefault(gateway, []).append(segment)
        for gateway in spec.gateways:
            if gateway.type != "nat":
                continue
            self.require(binding.realize.nat, f"nat gateway '{gateway.name}' needs realize.nat")
            segments = served.get(gateway.name, [])
            if not segments:
                continue
            name = tf_name(gateway.name)
            doc.add_resource("google_compute_router", name, {
                "name": gcp_name(cyber_range, gateway.name),
                "region": cyber_range.location,
                "network": ref("google_compute_network", NETWORK, "self_link"),
            })
            doc.add_resource("google_compute_router_nat", name, {
                "name": gcp_name(cyber_range, gateway.name),
                "router": ref("google_compute_router", name, "name"),
                "region": cyber_range.location,
                "nat_ip_allocate_option": "AUTO_ONLY",
                "source_subnetwork_ip_ranges_to_nat": "LIST_OF_SUBNETWORKS",
                "subnetwork": [
                    {
                        "name": ref("google_compute_subnetwork", tf_name(segment), "self_link"),
                        "source_ip_ranges_to_nat": ["ALL_IP_RANGES"],
                    }
                    for segment in segments
                ],
            })

        # Cloud NAT also needs the route to the default internet gateway.
        routed = list(dict.fromkeys(internet_segments + [segment for segment, _ in self.nat_routes(cyber_range)]))
        if routed:
            doc.add_resource("google_compute_route", INTERNET_ROUTE, {
                "name": gcp_name(cyber_range, "internet"),
                "network": ref("google_compute_network", NETWORK, "self_link"),
                "dest_range": "0.0.0.0/0",
                "next_hop_gateway": "default-internet-gateway",
                "priority": RULE_PRIORITY,
                "tags": [network_tag("segment", segment) for segment in routed],
            })

        for route in spec.routes:
            destination = "default" if str(route.prefix) == "0.0.0.0/0" else str(route.prefix)
            server_name, _ = self.route_interface(cyber_range, route.via)
            doc.add_resource("google_compute_route", tf_name(route.from_, destination), {
                "name": gcp_name(cyber_range, f"{route.from_}-{destination.replace('/', '-').replace('.', '-')}"),
                "network": ref("google_compute_network", NETWORK, "self_link"),
                "dest_range": str(route.prefix),
                "next_hop_ip": str(route.via),
                "priority": APPLIANCE_ROUTE_PRIORITY,
                "tags": [network_tag("segment", route.from_)],
                "depends_on": [f"google_compute_instance.{tf_name(server_name)}"],
            })

    def _firewall(
        self,
        doc: TerraformDocument,
        cyber_range: CyberRange,
        binding: GcpNetworkBindingSpec,
        server_name: str,
        segment: str,
        filter_names: list[str],
    ) -> None:
        """Firewall rules that target one server."""
        spec = cyber_range.network.spec
        target = [network_tag("server", server_name)]
        address_space = str(spec.address_space.cidr)
        perimeter: Optional[list[str]] = None
        if spec.exposure(segment) == "internet" and spec.perimeter is not None:
            perimeter = [str(source) for source in spec.perimeter.sources] + [address_space]

        if not filter_names:
            sources = [address_space] + ([str(source) for source in spec.perimeter.sources] if perimeter else [])
            doc.add_resource("google_compute_firewall", tf_name(server_name, "internal"), {
                "name": gcp_name(cyber_range, f"{server_name}-internal"),
                "network": ref("google_compute_network", NETWORK, "self_link"),
                "direction": "INGRESS",
                "priority": RULE_PRIORITY,
                "source_ranges": list(dict.fromkeys(sources)),
                "target_tags": target,
                "allow": [{"protocol": "all"}],
            })
            return

        self.require(binding.realize.filter, "network has filters but realize.filter is not set")
        for filter_name in filter_names:
            for index, rule in enumerate(self.filter_by_name(cyber_range, filter_name).rules):
                ingress = isinstance(rule, IngressRule)
                prefixes = rule_prefixes(rule)
                if ingress and perimeter is not None:
                    prefixes = intersect(prefixes, perimeter)
                    if not prefixes:
                        continue
                allow: dict[str, Any] = {"protocol": PROTOCOLS[rule.protocol]}
                ports = port_ranges(rule)
                if ports:
                    allow["ports"] = [str(low) if low == high else f"{low}-{high}" for low, high in ports]
                body: dict[str, Any] = {
                    "name": gcp_name(cyber_range, f"{server_name}-{filter_name}-{index}"),
                    "network": ref("google_compute_network", NETWORK, "self_link"),
                    "direction": "INGRESS" if ingress else "EGRESS",
                    "priority": RULE_PRIORITY,
                    "target_tags": target,
                    "allow": [allow],
                }
                body["source_ranges" if ingress else "destination_ranges"] = prefixes
                doc.add_resource("google_compute_firewall", tf_name(server_name, filter_name, str(index)), body)
        doc.add_resource("google_compute_firewall", tf_name(server_name, "deny_egress"), {
            "name": gcp_name(cyber_range, f"{server_name}-deny-egress"),
            "network": ref("google_compute_network", NETWORK, "self_link"),
            "direction": "EGRESS",
            "priority": DENY_PRIORITY,
            "destination_ranges": ["0.0.0.0/0"],
            "target_tags": target,
            "deny": [{"protocol": "all"}],
        })

    def _server(
        self, doc: TerraformDocument, cyber_range: CyberRange, network: GcpNetworkBindingSpec, server: Server
    ) -> dict[str, Any]:
        binding = cyber_range.binding(server).spec
        if not isinstance(binding, GcpServerBindingSpec):
            raise RenderError(f"server '{server.metadata.name}' needs a gcp ServerBinding")
        name = server.metadata.name
        settings = binding.gcp
        spec = cyber_range.network.spec
        if len(server.spec.interfaces) != 1:
            raise RenderError(
                f"server '{name}' has {len(server.spec.interfaces)} interfaces; "
                "a GCP instance has one interface per VPC network, and a range is one network"
            )
        interface = server.spec.interfaces[0]
        self._firewall(
            doc, cyber_range, network, name, interface.segment,
            self.interface_filters(cyber_range, interface.segment, interface.filters),
        )

        nic: dict[str, Any] = {"subnetwork": ref("google_compute_subnetwork", tf_name(interface.segment), "self_link")}
        if interface.address != "auto":
            nic["network_ip"] = str(interface.address)
        public_ip: Optional[str] = None
        if interface.public:
            self.require(binding.realize.public, f"server '{name}' has a public interface but realize.public is not set")
            if spec.exposure(interface.segment) != "internet" or interface.segment not in self.internet_gateway_segments(cyber_range):
                raise RenderError(
                    f"server '{name}' interface '{interface.name}' is public but segment "
                    f"'{interface.segment}' has no internet gateway"
                )
            address = tf_name(name, interface.name)
            doc.add_resource("google_compute_address", address, {
                "name": gcp_name(cyber_range, f"{name}-{interface.name}"),
                "region": cyber_range.location,
                "address_type": "EXTERNAL",
            })
            nic["access_config"] = [{"nat_ip": ref("google_compute_address", address, "address")}]
            public_ip = ref("google_compute_address", address, "address")

        windows = server.spec.access.password is not None
        metadata: dict[str, str] = {}
        user_data = cyber_range.user_data(server)
        if windows:
            if user_data is not None:
                metadata["windows-startup-script-ps1"] = literal(windows_script(user_data))
        else:
            metadata["enable-oslogin"] = "FALSE"
            keys = list(server.spec.access.authorized_keys)
            if server.spec.access.ssh_key == "range" and cyber_range.ssh_public_key:
                if cyber_range.ssh_public_key not in keys:
                    keys.append(cyber_range.ssh_public_key)
            if keys:
                metadata["ssh-keys"] = "\n".join(f"{server.spec.access.username}:{key}" for key in keys)
            if user_data is not None:
                key = "user-data" if user_data.lstrip().startswith("#cloud-config") else "startup-script"
                metadata[key] = literal(user_data)

        instance = self._instance(
            cyber_range,
            gcp_name(cyber_range, name, limit=WINDOWS_NAME_LIMIT if windows else NAME_LIMIT),
            settings,
            nic,
            [network_tag("segment", interface.segment), network_tag("server", name)],
            metadata,
        )
        if interface.address in {route.via for route in spec.routes}:
            instance["can_ip_forward"] = True
        doc.add_resource("google_compute_instance", tf_name(name), instance)

        return {
            "private_ip": ref("google_compute_instance", tf_name(name), "network_interface[0].network_ip"),
            "public_ip": public_ip,
        }

    @staticmethod
    def _instance(
        cyber_range: CyberRange,
        name: str,
        settings: GcpServerSettings,
        nic: dict[str, Any],
        tags: list[str],
        metadata: dict[str, str],
    ) -> dict[str, Any]:
        image = settings.image or f"{settings.image_project}/{settings.image_family}"
        instance: dict[str, Any] = {
            "name": name,
            "machine_type": settings.machine_type,
            "zone": settings.zone or data_ref("google_compute_zones", ZONES, "names[0]"),
            "boot_disk": [{
                "auto_delete": True,
                "initialize_params": [{
                    "image": image,
                    "size": settings.boot_disk.size_gib,
                    "type": settings.boot_disk.type,
                }],
            }],
            "network_interface": [nic],
            "tags": tags,
            "metadata": metadata,
            "allow_stopping_for_update": True,
            "deletion_protection": False,
        }
        if settings.zone is None:
            # The first zone that is up can change later. Keep the instance where it was built.
            instance["lifecycle"] = {"ignore_changes": ["zone"]}
        if settings.service_account:
            instance["service_account"] = [{"email": settings.service_account, "scopes": ["cloud-platform"]}]
        return instance

    def _wireguard(self, doc: TerraformDocument, cyber_range: CyberRange) -> None:
        """Ubuntu gateway from config/wireguard, placed on the range's internet subnetwork."""
        segments = self.internet_gateway_segments(cyber_range)
        if not segments:
            raise RenderError("a wireguard gateway needs an internet gateway on an internet-exposed segment")
        segment = segments[0]
        try:
            server, binding = load_gateway("gcp")
            port = listen_port(server)
            overlay_network(cyber_range.network.spec.address_space.cidr)
        except WireGuardError as error:
            raise RenderError(str(error)) from error
        if not isinstance(binding.spec, GcpServerBindingSpec):
            raise RenderError("wireguard GCP binding is not a gcp ServerBinding")
        name = server.metadata.name
        sources = access_sources(
            None if cyber_range.network.spec.perimeter is None else list(cyber_range.network.spec.perimeter.sources)
        )
        doc.add_resource("google_compute_firewall", VPN, {
            "name": gcp_name(cyber_range, name),
            "network": ref("google_compute_network", NETWORK, "self_link"),
            "direction": "INGRESS",
            "priority": RULE_PRIORITY,
            "source_ranges": sources,
            "target_tags": [network_tag("server", VPN)],
            "allow": [{"protocol": "udp", "ports": [str(port)]}, {"protocol": "tcp", "ports": ["22"]}],
        })
        doc.add_resource("google_compute_address", VPN, {
            "name": gcp_name(cyber_range, name),
            "region": cyber_range.location,
            "address_type": "EXTERNAL",
        })
        metadata = {"enable-oslogin": "FALSE"}
        if cyber_range.ssh_public_key:
            metadata["ssh-keys"] = f"{server.spec.access.username}:{cyber_range.ssh_public_key}"
        instance = self._instance(
            cyber_range,
            gcp_name(cyber_range, name),
            binding.spec.gcp,
            {
                "subnetwork": ref("google_compute_subnetwork", tf_name(segment), "self_link"),
                "access_config": [{"nat_ip": ref("google_compute_address", VPN, "address")}],
            },
            [network_tag("segment", segment), network_tag("server", VPN)],
            metadata,
        )
        doc.add_resource("google_compute_instance", VPN, instance)
        doc.add_output("wireguard", {
            "public_ip": ref("google_compute_address", VPN, "address"),
            "private_ip": ref("google_compute_instance", VPN, "network_interface[0].network_ip"),
        })
