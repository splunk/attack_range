"""Run the provisioning of chosen servers again, without changing documents or infrastructure."""

import dataclasses
from dataclasses import dataclass
from typing import Optional
from uuid import UUID

from attr import define, field

from attack_range.application.cyber_range import CyberRange, CyberRangeError
from attack_range.application.guest_provisioner import GuestProvisioner, NullGuestProvisioner
from attack_range.application.operator import NullOperator, Operator
from attack_range.application.provisioner import ProvisionerError
from attack_range.application.range_documents import RangeDocuments
from attack_range.application.range_store import RangeNotFound, RangeStore
from attack_range.application.service_deployer import NullServiceDeployer, ServiceDeployer
from attack_range.domain.entities.range_record import RangeRecord
from attack_range.domain.value_objects.range_state import RangeState

from .deploy_services import deploy_services
from .provision import ProvisionOutputBoundary, ProvisionOutputDto, interruption_message, moved_on, record_failure
from .provision_guests import provision_guests

_PROVISIONABLE = frozenset({RangeState.BUILT, RangeState.BUILD_FAILED})


@dataclass(frozen=True)
class ReprovisionInputDto:
    """Servers of a built range whose Ansible roles run again."""

    range_id: UUID
    servers: tuple[str, ...]


@dataclass(frozen=True)
class PreparedReprovision:
    """A provisioning run whose range is already building."""

    input_dto: ReprovisionInputDto
    record: RangeRecord
    cyber_range: CyberRange
    servers: frozenset[str]


@define
class Reprovision:
    """Run the roles of the chosen servers again, with the infrastructure as it is.

    The range is `building` while the roles run. It becomes `built` when no server's last
    provisioning failed, otherwise `build_failed`, so a server that failed earlier keeps the
    range failed until it is provisioned successfully.
    """

    _output_boundary: ProvisionOutputBoundary
    _documents: RangeDocuments
    _store: RangeStore
    _guests: GuestProvisioner = field(factory=NullGuestProvisioner)
    _operator: Operator = field(factory=NullOperator)
    _services: ServiceDeployer = field(factory=NullServiceDeployer)

    def execute(self, input_dto: ReprovisionInputDto) -> None:
        prepared = self.begin(input_dto)
        if prepared is not None:
            self.finish(prepared)

    def begin(self, input_dto: ReprovisionInputDto) -> Optional[PreparedReprovision]:
        """Check the request and mark the range building. A refusal is presented and returns None."""
        try:
            record = self._store.get(input_dto.range_id)
        except (RangeNotFound, ValueError) as error:
            self._present(input_dto, success=False, error=str(error))
            return None
        if record.state not in _PROVISIONABLE:
            self._present(
                input_dto, record, success=False,
                error=f"range {record.id} is {record.state} and cannot be provisioned",
            )
            return None
        if not input_dto.servers:
            self._present(input_dto, record, success=False, error="choose at least one server to provision")
            return None
        try:
            cyber_range = self._documents.load(record.id, record.provider)
        except (CyberRangeError, OSError, ValueError) as error:
            self._present(input_dto, record, success=False, error=str(error))
            return None
        error = _refusal(cyber_range, record, input_dto.servers)
        if error is not None:
            self._present(input_dto, record, success=False, error=error)
            return None
        cyber_range = dataclasses.replace(cyber_range, local_state=record.local_state, user_name=record.user_name)
        record = record.transition(RangeState.BUILDING)
        self._store.update(record)
        return PreparedReprovision(input_dto, record, cyber_range, frozenset(input_dto.servers))

    def finish(self, prepared: PreparedReprovision) -> None:
        """Provision the servers. The record is already building."""
        input_dto = prepared.input_dto
        record = prepared.record
        cyber_range = prepared.cyber_range
        try:
            outputs = provision_guests(
                cyber_range,
                record.outputs,
                self._guests,
                self._operator,
                reuse_vpn=True,
                servers=set(prepared.servers),
            )
            deploy_services(cyber_range, outputs, self._services)
        except ProvisionerError as error:
            self._present(
                input_dto,
                record_failure(self._store, record, RangeState.BUILD_FAILED, str(error)),
                success=False,
                error=str(error),
            )
            return
        except BaseException as error:
            record_failure(self._store, record, RangeState.BUILD_FAILED, interruption_message(error))
            raise
        current = moved_on(self._store, record)
        if current is not None:
            self._present(input_dto, current, success=False, error=current.error)
            return
        failed = self._failed_elsewhere(cyber_range, record.id)
        if failed:
            message = f"provisioning of {', '.join(failed)} failed earlier. Provision {'it' if len(failed) == 1 else 'them'} again"
            record = record_failure(self._store, record.model_copy(update={"outputs": outputs}), RangeState.BUILD_FAILED, message)
            self._present(input_dto, record, success=True)
            return
        record = record.transition(RangeState.BUILT, outputs=outputs)
        self._store.update(record)
        self._present(input_dto, record, success=True)

    def _failed_elsewhere(self, cyber_range: CyberRange, range_id: UUID) -> list[str]:
        """Servers of the range whose last provisioning did not succeed."""
        try:
            results = self._guests.provisioning(range_id)
        except ProvisionerError:
            return []
        names = {server.metadata.name for server in cyber_range.servers if server.spec.provisioning}
        return sorted(
            name for name, entry in results.items()
            if name in names and entry.status in ("failed", "not_started")
        )

    def _present(
        self,
        input_dto: ReprovisionInputDto,
        record: Optional[RangeRecord] = None,
        success: bool = False,
        error: Optional[str] = None,
    ) -> None:
        self._output_boundary.present(ProvisionOutputDto(
            action="provision",
            success=success,
            range_id=input_dto.range_id,
            cyber_range=None if record is None else record.name,
            provider=None if record is None else record.provider,
            state=None if record is None else record.state,
            outputs={} if record is None else record.outputs,
            error=error if error is not None else (None if record is None else record.error),
        ))


def _refusal(cyber_range: CyberRange, record: RangeRecord, names: tuple[str, ...]) -> Optional[str]:
    """Why these servers cannot be provisioned, or None."""
    servers = {server.metadata.name: server for server in cyber_range.servers}
    published = record.outputs.get("servers")
    published = published if isinstance(published, dict) else {}
    for name in names:
        server = servers.get(name)
        if server is None:
            return f"server '{name}' is not in the range"
        if not server.spec.provisioning:
            return f"server '{name}' declares no provisioning steps"
        entry = published.get(name)
        private_ip = entry.get("private_ip") if isinstance(entry, dict) else None
        if not isinstance(private_ip, str) or not private_ip:
            return f"server '{name}' has no address yet. Update the range to create it first"
    return None
