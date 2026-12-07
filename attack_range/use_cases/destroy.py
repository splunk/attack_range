import dataclasses
from dataclasses import dataclass
from typing import Optional
from uuid import UUID

from attr import define, field

from attack_range.application.cyber_range import CyberRangeError
from attack_range.application.provisioner import Provisioner, ProvisionerError
from attack_range.application.range_commands import NullRangeCommands, RangeCommands
from attack_range.application.range_documents import RangeDocuments
from attack_range.application.range_store import RangeNotFound, RangeStore
from attack_range.domain.entities.range_record import FORCEABLE_DESTROY, InvalidTransition, RangeRecord
from attack_range.domain.value_objects.range_state import RangeState

from .provision import ProvisionOutputBoundary, ProvisionOutputDto, interruption_message, record_failure


@dataclass(frozen=True)
class DestroyInputDto:
    range_id: UUID
    force: bool = False


@define
class Destroy:
    """Remove the infrastructure of a registered range, then delete the range folder."""

    _output_boundary: ProvisionOutputBoundary
    _documents: RangeDocuments
    _store: RangeStore
    _provisioner: Provisioner
    _commands: RangeCommands = field(factory=NullRangeCommands)

    def execute(self, input_dto: DestroyInputDto) -> None:
        """Destroy the range and wait until it is destroyed or destroy_failed."""
        record = self.begin(input_dto)
        if record is not None:
            self.finish(record)

    def begin(self, input_dto: DestroyInputDto) -> Optional[RangeRecord]:
        """Store the range as destroying. A refusal is presented and returns None."""
        try:
            record = self._store.get(input_dto.range_id)
        except RangeNotFound as error:
            self._output_boundary.present(ProvisionOutputDto(
                action="destroy", success=False, range_id=input_dto.range_id, error=str(error),
            ))
            return None

        forced = input_dto.force and record.state in FORCEABLE_DESTROY
        try:
            record = record.transition(
                RangeState.DESTROYING,
                message=f"forced while {record.state}" if forced else None,
                force=input_dto.force,
            )
        except InvalidTransition as error:
            self._present(record, error=str(error))
            return None
        self._store.update(record)
        if input_dto.force:
            self._commands.stop(record.id)
        return record

    def finish(self, record: RangeRecord) -> None:
        """Remove the infrastructure. The record is already destroying."""
        try:
            cyber_range = self._documents.load(record.id, record.provider)
            cyber_range = dataclasses.replace(
                cyber_range, local_state=record.local_state, user_name=record.user_name
            )
            result = self._provisioner.destroy(cyber_range)
        except (CyberRangeError, ProvisionerError) as error:
            self._present(record_failure(self._store, record, RangeState.DESTROY_FAILED, str(error)))
            return
        except BaseException as error:
            record_failure(self._store, record, RangeState.DESTROY_FAILED, interruption_message(error))
            raise

        if not result.success:
            self._present(record_failure(self._store, record, RangeState.DESTROY_FAILED, "destroy failed"), result.output)
            return
        record = record.transition(RangeState.DESTROYED, outputs={})
        self._store.update(record)
        self._provisioner.clean(cyber_range)
        try:
            self._documents.delete(record.id)
            self._store.delete(record.id)
        except RangeNotFound:
            pass
        except OSError:
            self._present(record, result.output)
            return
        self._present(record, result.output)

    def _present(self, record: RangeRecord, output: str = "", error: str | None = None) -> None:
        self._output_boundary.present(ProvisionOutputDto(
            action="destroy",
            success=error is None and record.state is RangeState.DESTROYED,
            range_id=record.id,
            cyber_range=record.name,
            provider=record.provider,
            state=record.state,
            output=output,
            error=error or record.error,
        ))
