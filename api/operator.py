"""Operator used by the API. It never reads the terminal."""

from pathlib import Path

from attack_range.application.operator import Operator
from attack_range.application.provisioner import ProvisionerError


class ApiOperator(Operator):
    """Leaves the range waiting for a VPN instead of asking for Enter."""

    def connect_vpn(self, config: str) -> bool:
        return False

    def confirm_vpn(self, path: Path) -> None:
        raise ProvisionerError(f"WireGuard is not connected. Enable {path}, then continue.")
