"""Port for configuring guests after their infrastructure exists."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional
from uuid import UUID

from .cyber_range import CyberRange
from .provisioner import ProvisionerError
from .provisioning_results import ServerProvisioning


@dataclass(frozen=True)
class GatewayConfig:
    """WireGuard client configuration fetched from the gateway."""

    text: str
    path: Path


@dataclass(frozen=True)
class PeerRequest:
    """Someone the range is shared with, before the gateway has given them an address.

    `source` is the perimeter prefix they connect from. `added_source` says the share put
    that prefix into the perimeter, so revoking the share may take it out again.
    """

    name: str
    source: str
    added_source: bool


@dataclass(frozen=True)
class SharedPeer:
    """A WireGuard peer on the gateway for someone the range is shared with."""

    name: str
    address: str
    source: str
    added_source: bool
    created_at: str
    config_path: Optional[Path] = None

    def config(self) -> Optional[str]:
        """The client configuration to hand to this person, when it is still on disk."""
        if self.config_path is None or not self.config_path.is_file():
            return None
        return self.config_path.read_text()


class GuestProvisioner(ABC):
    """Configures the WireGuard gateway, then the servers declared in the range."""

    @abstractmethod
    def provision_gateway(self, cyber_range: CyberRange, public_ip: str) -> GatewayConfig:
        """Install WireGuard on the gateway and return the client configuration."""

    @abstractmethod
    def existing_gateway(self, cyber_range: CyberRange) -> GatewayConfig | None:
        """Return the client configuration already stored for this range."""

    @abstractmethod
    def vpn_reaches(self, address: str) -> bool:
        """Return whether `address` accepts a connection through the current tunnel."""

    @abstractmethod
    def provision_servers(self, cyber_range: CyberRange, addresses: dict[str, str]) -> None:
        """Run each server's provisioning steps. `addresses` maps a server name to its private IP."""

    def server_outputs(self, cyber_range: CyberRange) -> dict[str, dict[str, Any]]:
        """Values each server's provisioning published in its `ar_outputs` fact, keyed by server name."""
        return {}

    def provisioning(self, range_id: UUID) -> dict[str, ServerProvisioning]:
        """The last provisioning run of each server, keyed by server name. Servers never provisioned are absent."""
        return {}

    def peers(self, range_id: UUID) -> list[SharedPeer]:
        """The people this range is shared with, oldest first."""
        return []

    def add_peer(self, cyber_range: CyberRange, public_ip: str, request: PeerRequest) -> SharedPeer:
        """Add a WireGuard peer on the gateway and write its client configuration."""
        raise ProvisionerError("this guest provisioner cannot share a range")

    def remove_peer(self, cyber_range: CyberRange, public_ip: str, name: str) -> None:
        """Remove the peer from the gateway and delete its keys and client configuration."""
        raise ProvisionerError("this guest provisioner cannot share a range")


class NullGuestProvisioner(GuestProvisioner):
    """Leaves guests unconfigured. Tests use this when they only exercise infrastructure."""

    def provision_gateway(self, cyber_range: CyberRange, public_ip: str) -> GatewayConfig:
        return GatewayConfig(text="", path=Path())

    def existing_gateway(self, cyber_range: CyberRange) -> GatewayConfig | None:
        return None

    def vpn_reaches(self, address: str) -> bool:
        return True

    def provision_servers(self, cyber_range: CyberRange, addresses: dict[str, str]) -> None:
        return

    def peers(self, range_id: UUID) -> list[SharedPeer]:
        return []

    def add_peer(self, cyber_range: CyberRange, public_ip: str, request: PeerRequest) -> SharedPeer:
        return SharedPeer(
            name=request.name, address="", source=request.source,
            added_source=request.added_source, created_at="",
        )

    def remove_peer(self, cyber_range: CyberRange, public_ip: str, name: str) -> None:
        return
