from dataclasses import dataclass
from uuid import UUID

from attr import define, field

from attack_range.application.range_commands import NullRangeCommands, RangeCommands
from attack_range.application.range_store import RangeNotFound, RangeStore
from attack_range.domain.entities.range_record import RangeRecord
from attack_range.domain.value_objects.range_state import RangeState

from .provision import ProvisionOutputBoundary, ProvisionOutputDto

STOPPED_MESSAGE = "stopped"

# The state a running command leaves behind when it is stopped.
STOPPABLE: dict[RangeState, RangeState] = {
    RangeState.BUILDING: RangeState.BUILD_FAILED,
    RangeState.WAIT_FOR_VPN: RangeState.BUILD_FAILED,
    RangeState.DESTROYING: RangeState.DESTROY_FAILED,
}


@dataclass(frozen=True)
class StopInputDto:
    range_id: UUID


@define
class Stop:
    """Stop the build, update, share, or destroy that is running for a range.

    The range is stored as failed first, so the stopped command does not overwrite it. Then its
    terraform, ansible, and ssh processes are stopped and its running logs are marked, so the
    command starts no retry or next step. The infrastructure stays as it is. A stopped build can
    be applied again with `update change`, and any stopped range can be destroyed.
    """

    _output_boundary: ProvisionOutputBoundary
    _store: RangeStore
    _commands: RangeCommands = field(factory=NullRangeCommands)

    def execute(self, input_dto: StopInputDto) -> None:
        try:
            record = self._store.get(input_dto.range_id)
        except RangeNotFound as error:
            self._output_boundary.present(ProvisionOutputDto(
                action="stop", success=False, range_id=input_dto.range_id, error=str(error),
            ))
            return

        failed = STOPPABLE.get(record.state)
        if failed is None:
            running = ", ".join(str(state) for state in STOPPABLE)
            self._present(record, error=f"range {record.id} is {record.state}; only a range that is {running} can be stopped")
            return

        record = record.transition(failed, STOPPED_MESSAGE)
        self._store.update(record)
        self._commands.stop(record.id)
        self._present(record)

    def _present(self, record: RangeRecord, error: str | None = None) -> None:
        self._output_boundary.present(ProvisionOutputDto(
            action="stop",
            success=error is None,
            range_id=record.id,
            cyber_range=record.name,
            provider=record.provider,
            state=record.state,
            error=error,
        ))
