"""Show one registered cyber range."""

import abc
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional
from uuid import UUID

from attr import define, field as attr_field

from attack_range.application.cyber_range import CyberRange, CyberRangeError
from attack_range.application.guest_provisioner import GuestProvisioner, NullGuestProvisioner, SharedPeer
from attack_range.application.provisioner import ProvisionerError
from attack_range.application.provisioning_results import ServerProvisioning
from attack_range.application.range_documents import RangeDocuments
from attack_range.application.range_store import RangeNotFound, RangeStore
from attack_range.domain.entities.range_record import RangeRecord


@dataclass(frozen=True)
class GetRangeInputDto:
    range_id: UUID


@dataclass(frozen=True)
class GetRangeOutputDto:
    success: bool
    range_id: UUID
    record: Optional[RangeRecord] = None
    cyber_range: Optional[CyberRange] = None
    error: Optional[str] = None
    documents_error: Optional[str] = None
    """Set when the record exists but its documents cannot be read."""
    files: tuple[Path, ...] = field(default_factory=tuple)
    """YAML documents and user-data files stored for the range."""
    shares: tuple[SharedPeer, ...] = field(default_factory=tuple)
    """People the range is shared with, each with their own WireGuard peer."""
    provisioning: dict[str, ServerProvisioning] = field(default_factory=dict)
    """The last provisioning run of each server, keyed by server name."""
    provisioning_error: Optional[str] = None
    """Set when the stored provisioning results cannot be read."""


class GetRangeOutputBoundary(abc.ABC):
    @abc.abstractmethod
    def present(self, dto: GetRangeOutputDto) -> None:
        pass

    @abc.abstractmethod
    def get_presented_value(self) -> Any:
        pass


@define
class GetRange:
    """Load one range and the documents it was built from."""

    _output_boundary: GetRangeOutputBoundary
    _documents: RangeDocuments
    _store: RangeStore
    _guests: GuestProvisioner = attr_field(factory=NullGuestProvisioner)

    def execute(self, input_dto: GetRangeInputDto) -> None:
        try:
            record = self._store.get(input_dto.range_id)
        except (RangeNotFound, ValueError) as error:
            self._output_boundary.present(GetRangeOutputDto(
                success=False, range_id=input_dto.range_id, error=str(error),
            ))
            return
        files = self._files(record.id)
        try:
            shares = tuple(self._guests.peers(record.id))
        except ProvisionerError:
            shares = ()
        provisioning: dict[str, ServerProvisioning] = {}
        provisioning_error = None
        try:
            provisioning = self._guests.provisioning(record.id)
        except ProvisionerError as error:
            provisioning_error = str(error)
        try:
            cyber_range = self._documents.load(record.id, record.provider)
        except (CyberRangeError, OSError, ValueError) as error:
            self._output_boundary.present(GetRangeOutputDto(
                success=True, range_id=record.id, record=record, documents_error=str(error), files=files,
                shares=shares, provisioning=provisioning, provisioning_error=provisioning_error,
            ))
            return
        self._output_boundary.present(GetRangeOutputDto(
            success=True, range_id=record.id, record=record, cyber_range=cyber_range, files=files,
            shares=shares, provisioning=provisioning, provisioning_error=provisioning_error,
        ))

    def _files(self, range_id: UUID) -> tuple[Path, ...]:
        try:
            return tuple(self._documents.paths(range_id))
        except (CyberRangeError, OSError, ValueError):
            return ()
