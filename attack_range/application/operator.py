"""Port for the person running a build. The CLI implements the prompt."""

from abc import ABC, abstractmethod
from pathlib import Path


class Operator(ABC):
    """Asks the operator to do something the build cannot do itself."""

    @abstractmethod
    def connect_vpn(self, config: str) -> bool:
        """Show the WireGuard client configuration and wait until the tunnel is enabled.

        Return False when the build should stop in `wait_for_vpn` instead of blocking.
        The CLI returns True after the operator presses Enter.
        """

    @abstractmethod
    def confirm_vpn(self, path: Path) -> None:
        """The existing tunnel is down. Wait until the operator enables it."""


class NullOperator(Operator):
    """Does not prompt."""

    def connect_vpn(self, config: str) -> bool:
        return True

    def confirm_vpn(self, path: Path) -> None:
        return
