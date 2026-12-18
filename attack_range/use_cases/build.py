import dataclasses
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from attr import define, field

from attack_range.application.cyber_range import CyberRange, CyberRangeError
from attack_range.application.guest_provisioner import GuestProvisioner, NullGuestProvisioner
from attack_range.application.overrides import DeployOverrides, override_documents, override_range
from attack_range.application.operator import NullOperator, Operator
from attack_range.application.provisioner import Provisioner, ProvisionerError
from attack_range.application.range_documents import RangeDocuments
from attack_range.application.service_deployer import NullServiceDeployer, ServiceDeployer
from attack_range.application.range_store import RangeStore
from attack_range.application.repository import CyberRangeRepository
from attack_range.application.templates import TemplateCatalog, TemplateError, TemplateNotFound
from attack_range.domain.entities.common import RangeNameError, checked_range_name
from attack_range.domain.entities.range_record import RangeRecord
from attack_range.domain.value_objects.range_state import RangeState

from .provision import ProvisionOutputBoundary, ProvisionOutputDto, interruption_message, record_failure
from .deploy_services import deploy_services
from .provision_guests import WaitingForVpn, provision_guests


@dataclass(frozen=True)
class BuildInputDto:
    """The name of a template in the catalog. A new range is only ever built from a template."""

    template: str
    local_state: bool = False
    user_name: str = ""
    sets: tuple = ()
    name: Optional[str] = None


@dataclass(frozen=True)
class PreparedBuild:
    """A range that is stored as building and still needs its infrastructure."""

    record: RangeRecord
    cyber_range: CyberRange
    location: Path
    """The template folder the range was imported from."""


@define
class Build:
    """Register a new range from a template under a fresh id and create its infrastructure."""

    _output_boundary: ProvisionOutputBoundary
    _repository: CyberRangeRepository
    _documents: RangeDocuments
    _store: RangeStore
    _provisioner: Provisioner
    _templates: TemplateCatalog
    _guests: GuestProvisioner = field(factory=NullGuestProvisioner)
    _operator: Operator = field(factory=NullOperator)
    _services: ServiceDeployer = field(factory=NullServiceDeployer)

    def execute(self, input_dto: BuildInputDto) -> None:
        prepared = self.prepare(input_dto)
        if prepared is not None:
            self.deploy(prepared)

    def prepare(self, input_dto: BuildInputDto) -> Optional[PreparedBuild]:
        """Register the range and store it as building. A failure is presented and returns None."""
        try:
            chosen_name = checked_range_name(input_dto.name)
        except RangeNameError as error:
            self._refuse(input_dto, str(error))
            return None

        try:
            location = self._templates.directory(input_dto.template)
        except (TemplateNotFound, TemplateError) as error:
            self._refuse(input_dto, str(error))
            return None

        overrides = DeployOverrides(sets=input_dto.sets)
        try:
            template = override_range(self._repository.load(location), overrides)
        except CyberRangeError as error:
            self._refuse(input_dto, str(error), location)
            return None

        record = RangeRecord.new(
            name=chosen_name or template.name,
            provider=template.provider,
            location=template.location,
            source=str(Path(location).resolve()),
            local_state=input_dto.local_state,
            user_name=input_dto.user_name,
        )
        self._store.create(record)

        try:
            self._documents.import_documents(record.id, location)
            if overrides.any:
                existing, files = self._documents.read(record.id)
                self._documents.replace(
                    record.id, override_documents(existing, record.provider, overrides), files
                )
            cyber_range = self._documents.load(record.id, record.provider)
        except (CyberRangeError, OSError, ValueError) as error:
            self._present(location, record_failure(self._store, record, RangeState.BUILD_FAILED, str(error)))
            return None
        cyber_range = dataclasses.replace(
            cyber_range, local_state=record.local_state, user_name=record.user_name
        )

        record = record.transition(RangeState.BUILDING)
        self._store.update(record)
        return PreparedBuild(record=record, cyber_range=cyber_range, location=location)

    def deploy(self, prepared: PreparedBuild) -> None:
        """Create the infrastructure and store built or build_failed."""
        record = prepared.record
        cyber_range = prepared.cyber_range
        try:
            result = self._provisioner.apply(cyber_range)
        except ProvisionerError as error:
            self._fail(prepared.location, record, str(error))
            return
        except BaseException as error:
            self._fail(prepared.location, record, interruption_message(error), present=False)
            raise

        if not result.success:
            self._fail(prepared.location, record, "build failed", output=result.output)
            return
        try:
            outputs = provision_guests(cyber_range, result.outputs, self._guests, self._operator)
            deploy_services(cyber_range, outputs, self._services)
        except WaitingForVpn as paused:
            if not self._still_building(record):
                return
            record = record.transition(RangeState.WAIT_FOR_VPN, outputs=paused.outputs)
            self._store.update(record)
            self._present(prepared.location, record, output=result.output)
            return
        except ProvisionerError as error:
            self._fail(prepared.location, record, str(error))
            return
        except BaseException as error:
            self._fail(prepared.location, record, interruption_message(error), present=False)
            raise
        self._finish(prepared.location, record, outputs, result.output)

    def continue_after_vpn(self, record: RangeRecord) -> None:
        """Provision the servers after the tunnel is up. The record is already building again."""
        try:
            cyber_range = self._documents.load(record.id, record.provider)
        except (CyberRangeError, OSError, ValueError) as error:
            failed = self._failure(record, str(error))
            if failed is not None:
                self._present_record(failed)
            return
        cyber_range = dataclasses.replace(
            cyber_range, local_state=record.local_state, user_name=record.user_name
        )
        try:
            outputs = provision_guests(
                cyber_range, record.outputs, self._guests, self._operator, reuse_vpn=True
            )
            deploy_services(cyber_range, outputs, self._services)
        except ProvisionerError as error:
            failed = self._failure(record, str(error))
            if failed is not None:
                self._present_record(failed)
            return
        except BaseException as error:
            self._failure(record, interruption_message(error))
            raise
        self._finish(None, record, outputs, "")

    def _still_building(self, record: RangeRecord) -> bool:
        """False once stop, destroy, or a later run moved the range on, so a running build does not overwrite it."""
        current = self._store.get(record.id)
        return current.state is RangeState.BUILDING and current.history[-1:] == record.history[-1:]

    def _failure(self, record: RangeRecord, message: str) -> RangeRecord | None:
        if not self._still_building(record):
            return None
        return record_failure(self._store, record, RangeState.BUILD_FAILED, message)

    def _fail(
        self, location: Path, record: RangeRecord, message: str, output: str = "", present: bool = True
    ) -> None:
        failed = self._failure(record, message)
        if failed is not None and present:
            self._present(location, failed, output=output)

    def _finish(
        self, location: Path | None, record: RangeRecord, outputs: dict, output: str
    ) -> None:
        if not self._still_building(record):
            return
        record = record.transition(RangeState.BUILT, outputs=outputs)
        self._store.update(record)
        if location is None:
            self._present_record(record, output)
            return
        self._present(location, record, output=output)

    def _present_record(self, record: RangeRecord, output: str = "") -> None:
        self._output_boundary.present(ProvisionOutputDto(
            action="build",
            success=record.state is RangeState.BUILT,
            range_id=record.id,
            cyber_range=record.name,
            provider=record.provider,
            state=record.state,
            output=output,
            outputs=record.outputs,
            error=record.error,
        ))

    def _refuse(self, input_dto: BuildInputDto, error: str, location: Optional[Path] = None) -> None:
        """Present a build that was refused before any range was stored."""
        self._output_boundary.present(ProvisionOutputDto(
            action="build", success=False, location=location, cyber_range=input_dto.template, error=error,
        ))

    def _present(self, location: Path, record: RangeRecord, output: str = "") -> None:
        self._output_boundary.present(ProvisionOutputDto(
            action="build",
            success=record.state is RangeState.BUILT,
            location=location,
            range_id=record.id,
            cyber_range=record.name,
            provider=record.provider,
            state=record.state,
            output=output,
            outputs=record.outputs,
            error=record.error,
        ))
