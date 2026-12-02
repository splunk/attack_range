"""CLI implementation of the operator port."""

import sys
from pathlib import Path

from rich.console import Console

from attack_range.application.operator import Operator
from attack_range.application.provisioner import ProvisionerError


class CliOperator(Operator):
    """Prints the WireGuard client configuration and waits until the operator continues."""

    def __init__(self) -> None:
        self._out = Console(soft_wrap=True, highlight=False, emoji=False)

    def connect_vpn(self, config: str) -> bool:
        self._out.print()
        self._out.print("[bold]WireGuard[/]")
        self._out.print(config, markup=False, highlight=False)
        self._out.print("Copy this configuration into the WireGuard app and enable the tunnel.")
        self._out.print("Press Enter when the VPN is connected.")
        if not sys.stdin.isatty():
            raise ProvisionerError("enabling the WireGuard VPN needs a terminal")
        input()
        return True

    def confirm_vpn(self, path: Path) -> None:
        self._out.print()
        self._out.print("[bold]WireGuard[/]")
        self._out.print(f"The existing tunnel is not connected. Enable {path}.")
        self._out.print("Press Enter when the VPN is connected.")
        if not sys.stdin.isatty():
            raise ProvisionerError("checking the WireGuard VPN needs a terminal")
        input()
