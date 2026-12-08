"""How the last provisioning of each server ended, role by role."""

from dataclasses import dataclass
from typing import Literal, Optional

ServerStatus = Literal["pending", "running", "succeeded", "failed", "not_started"]
"""`pending`: selected and waiting for its turn. `not_started`: a server it follows failed, or the run stopped first."""

RoleStatus = Literal["succeeded", "failed", "not_run"]


@dataclass(frozen=True)
class RoleResult:
    """One Ansible role of a server, with the task counts Ansible reported for it."""

    role: str
    status: RoleStatus
    ok: int = 0
    changed: int = 0
    failed: int = 0
    skipped: int = 0
    error: Optional[str] = None
    failed_task: Optional[str] = None


@dataclass(frozen=True)
class ServerProvisioning:
    """The latest provisioning run of one server.

    `attempts` counts the times its play ran; a failed play is tried again. `roles` lists the
    roles in the order the server declares them.
    """

    server: str
    status: ServerStatus
    started_at: str
    finished_at: Optional[str] = None
    attempts: int = 0
    roles: tuple[RoleResult, ...] = ()
    error: Optional[str] = None

    @property
    def finished(self) -> bool:
        return self.status in ("succeeded", "failed", "not_started")
