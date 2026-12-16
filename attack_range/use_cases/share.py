"""Share a built range with someone else, or take the share back.

A share opens the perimeter to the address the person connects from and gives them their
own WireGuard peer on the gateway. When the perimeter already admits that address, only
the peer is added. Revoking deletes the peer's keys on the gateway and, when the share
opened the perimeter for that address and no other share needs it, closes it again.
"""

import dataclasses
import re
from dataclasses import dataclass
from ipaddress import IPv4Address, IPv4Network
from typing import Any, Optional, Sequence, Union
from uuid import UUID

from attr import define, field

from attack_range.application.cyber_range import CyberRange, CyberRangeError
from attack_range.application.guest_provisioner import (
    GuestProvisioner,
    NullGuestProvisioner,
    PeerRequest,
    SharedPeer,
)
from attack_range.application.operator import NullOperator, Operator
from attack_range.application.overrides import FieldOverride
from attack_range.application.provisioner import Provisioner, ProvisionerError
from attack_range.application.range_documents import RangeDocuments
from attack_range.application.range_store import RangeNotFound, RangeStore
from attack_range.application.repository import CyberRangeRepository
from attack_range.domain.entities.range_record import RangeRecord
from attack_range.domain.value_objects.range_state import RangeState

from .provision import (
    ConfigChange,
    ProvisionOutputBoundary,
    ProvisionOutputDto,
    interruption_message,
    moved_on,
    record_failure,
)
from .update import PreparedUpdate, Update, UpdateInputDto

ANYWHERE = IPv4Network("0.0.0.0/0")
_SHAREABLE = frozenset({RangeState.BUILT, RangeState.BUILD_FAILED})
_PEER_NAME = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,30}[a-z0-9])?$")
# The gateway names the operator's client client1 and its own keys server_*.key.
_RESERVED_NAMES = frozenset({"client1", "server", "wg0"})
# A range failed by a share returns to built once a later share or unshare succeeds.
_FAILURE_PREFIX = "sharing failed: "


class ShareError(ValueError):
    """Raised when a share cannot be requested as given."""


def parse_source(text: str) -> IPv4Network:
    """The perimeter prefix for an address or prefix. A bare address is a /32, and 0.0.0.0 is anywhere."""
    value = text.strip()
    if not value:
        raise ShareError("expected an IPv4 address or prefix, such as 198.51.100.4 or 198.51.100.0/24")
    if value == "0.0.0.0":
        return ANYWHERE
    try:
        if "/" not in value:
            return IPv4Network(f"{IPv4Address(value)}/32")
        return IPv4Network(value)
    except ValueError as error:
        raise ShareError(f"{value} is not an IPv4 address or prefix: {error}") from error


def checked_peer_name(name: str) -> str:
    """A name that can be a WireGuard client file on the gateway."""
    if not _PEER_NAME.fullmatch(name):
        raise ShareError(
            f"'{name}' is not a valid share name. Use 1 to 32 lowercase letters, digits, "
            "or hyphens, starting and ending with a letter or digit"
        )
    if name in _RESERVED_NAMES:
        raise ShareError(f"'{name}' is reserved by the WireGuard gateway")
    return name


def perimeter_with(
    sources: Optional[Sequence[IPv4Network]], source: IPv4Network
) -> Optional[list[IPv4Network]]:
    """The perimeter that also admits `source`, or None when it already does.

    A range without a perimeter is open to every address.
    """
    if sources is None or any(source.subnet_of(existing) for existing in sources):
        return None
    return [*sources, source]


def perimeter_without(
    sources: Optional[Sequence[IPv4Network]], peer: SharedPeer, others: Sequence[SharedPeer]
) -> Optional[list[IPv4Network]]:
    """The perimeter after `peer` is revoked, or None when it stays as it is.

    Only a source the share added is removed, and only when no other share uses it and
    the perimeter keeps at least one source.
    """
    if not peer.added_source or sources is None:
        return None
    source = IPv4Network(peer.source)
    if source not in sources or any(other.source == peer.source for other in others):
        return None
    remaining = [existing for existing in sources if existing != source]
    return remaining or None


@dataclass(frozen=True)
class ShareInputDto:
    """Share range `range_id` with `name`, who connects from `source`. 0.0.0.0/0 is anywhere."""

    range_id: UUID
    name: str
    source: IPv4Network


@dataclass(frozen=True)
class UnshareInputDto:
    """Revoke the share `name`. `keep_source` leaves the perimeter as it is."""

    range_id: UUID
    name: str
    keep_source: bool = False


ShareRequest = Union[ShareInputDto, UnshareInputDto]


@dataclass(frozen=True)
class PreparedShare:
    """A share whose range is already building, with the perimeter update it needs, if any."""

    input_dto: ShareRequest
    record: RangeRecord
    previous: RangeRecord
    cyber_range: CyberRange
    public_ip: str
    peer: Union[PeerRequest, SharedPeer]
    update: Optional[PreparedUpdate] = None


class _Kept(ProvisionOutputBoundary):
    """Holds the result of the perimeter update, which the share presents as its own."""

    def __init__(self) -> None:
        self.value: Optional[ProvisionOutputDto] = None

    def present(self, dto: ProvisionOutputDto) -> None:
        self.value = dto

    def get_presented_value(self) -> Optional[ProvisionOutputDto]:
        return self.value


@define
class Share:
    """Add or remove someone's WireGuard peer, changing the perimeter when their address needs it."""

    _output_boundary: ProvisionOutputBoundary
    _repository: CyberRangeRepository
    _documents: RangeDocuments
    _store: RangeStore
    _provisioner: Provisioner
    _guests: GuestProvisioner = field(factory=NullGuestProvisioner)
    _operator: Operator = field(factory=NullOperator)

    def execute(self, input_dto: ShareRequest) -> None:
        """Share or unshare and wait until the range is built or build_failed."""
        prepared = self.begin(input_dto)
        if prepared is not None:
            self.finish(prepared)

    def begin(self, input_dto: ShareRequest) -> Optional[PreparedShare]:
        """Check the request and mark the range building. A refusal is presented and returns None."""
        try:
            record = self._store.get(input_dto.range_id)
        except RangeNotFound as error:
            self._present(input_dto, success=False, error=str(error))
            return None
        if record.state not in _SHAREABLE:
            self._present(
                input_dto, record, success=False,
                error=f"range {record.id} is {record.state} and cannot be shared",
            )
            return None
        try:
            public_ip = _gateway_ip(record)
            cyber_range = self._documents.load(record.id, record.provider)
            cyber_range = dataclasses.replace(
                cyber_range, local_state=record.local_state, user_name=record.user_name
            )
            peers = self._guests.peers(record.id)
            if isinstance(input_dto, ShareInputDto):
                peer, sources = self._share(cyber_range, peers, input_dto)
            else:
                peer, sources = _unshare(cyber_range, peers, input_dto)
        except (ShareError, CyberRangeError, ProvisionerError, OSError, ValueError) as error:
            self._present(input_dto, record, success=False, error=str(error))
            return None

        update = None
        previous = record
        if sources is not None:
            update, record = self._begin_perimeter(input_dto, record, sources)
            if update is None:
                return None
        else:
            record = record.transition(RangeState.BUILDING)
            self._store.update(record)
        return PreparedShare(input_dto, record, previous, cyber_range, public_ip, peer, update)

    def finish(self, prepared: PreparedShare) -> None:
        """Change the gateway peers, after the perimeter update when there is one."""
        done: list[SharedPeer] = []

        def change_peers(cyber_range: CyberRange, outputs: dict[str, Any]) -> None:
            try:
                done.append(self._change_peer(prepared, cyber_range))
            except ProvisionerError as error:
                raise ProvisionerError(_FAILURE_PREFIX + str(error)) from error

        if prepared.update is not None:
            kept = _Kept()
            update = self._new_update(kept)
            update.finish(prepared.update, after=change_peers)
            result = kept.value
            assert result is not None
            self._present(
                prepared.input_dto,
                self._store.get(prepared.record.id),
                success=result.success,
                output=result.output,
                error=result.error,
                changes=result.changes,
                peer=done[0] if done else None,
            )
            return

        record = prepared.record
        try:
            change_peers(prepared.cyber_range, record.outputs)
        except ProvisionerError as error:
            failed = record_failure(self._store, record, RangeState.BUILD_FAILED, str(error))
            self._present(prepared.input_dto, failed, success=False, error=str(error))
            return
        except BaseException as error:
            record_failure(self._store, record, RangeState.BUILD_FAILED, interruption_message(error))
            raise
        current = moved_on(self._store, record)
        if current is not None:
            self._present(prepared.input_dto, current, success=False, error=current.error)
            return
        record = _restore(record, prepared.previous)
        self._store.update(record)
        self._present(prepared.input_dto, record, success=True, peer=done[0])

    def _share(
        self, cyber_range: CyberRange, peers: Sequence[SharedPeer], input_dto: ShareInputDto
    ) -> tuple[PeerRequest, Optional[list[IPv4Network]]]:
        name = checked_peer_name(input_dto.name)
        if any(peer.name == name for peer in peers):
            raise ShareError(f"range is already shared with '{name}'. Unshare it first to issue a new configuration")
        space = cyber_range.network.spec.address_space.cidr
        if input_dto.source.subnet_of(space):
            raise ShareError(f"source {input_dto.source} is inside the range address space {space}")
        perimeter = cyber_range.network.spec.perimeter
        sources = perimeter_with(None if perimeter is None else perimeter.sources, input_dto.source)
        return PeerRequest(name=name, source=str(input_dto.source), added_source=sources is not None), sources

    def _begin_perimeter(
        self, input_dto: ShareRequest, record: RangeRecord, sources: list[IPv4Network]
    ) -> tuple[Optional[PreparedUpdate], RangeRecord]:
        """Store the new perimeter through an update. Its refusal is presented as this share's."""
        kept = _Kept()
        perimeter = FieldOverride("*", ("spec", "perimeter"), {"sources": [str(source) for source in sources]})
        update = self._new_update(kept).begin(
            UpdateInputDto(range_id=record.id, mode="change", sets=(perimeter,))
        )
        if update is not None:
            return update, update.record
        result = kept.value
        error = result.error if result is not None and result.error else "the perimeter did not change"
        self._present(input_dto, record, success=False, error=error)
        return None, record

    def _change_peer(self, prepared: PreparedShare, cyber_range: CyberRange) -> SharedPeer:
        peer = prepared.peer
        if isinstance(peer, PeerRequest):
            return self._guests.add_peer(cyber_range, prepared.public_ip, peer)
        self._guests.remove_peer(cyber_range, prepared.public_ip, peer.name)
        return peer

    def _new_update(self, boundary: ProvisionOutputBoundary) -> Update:
        return Update(
            boundary, self._repository, self._documents, self._store,
            self._provisioner, self._guests, self._operator,
        )

    def _present(
        self,
        input_dto: ShareRequest,
        record: Optional[RangeRecord] = None,
        success: bool = False,
        output: str = "",
        error: Optional[str] = None,
        changes: tuple[ConfigChange, ...] = (),
        peer: Optional[SharedPeer] = None,
    ) -> None:
        self._output_boundary.present(ProvisionOutputDto(
            action="share" if isinstance(input_dto, ShareInputDto) else "unshare",
            success=success,
            range_id=input_dto.range_id,
            cyber_range=None if record is None else record.name,
            provider=None if record is None else record.provider,
            state=None if record is None else record.state,
            output=output,
            outputs={} if record is None else record.outputs,
            error=error,
            changes=changes,
            peer=peer,
        ))


def _unshare(
    cyber_range: CyberRange, peers: Sequence[SharedPeer], input_dto: UnshareInputDto
) -> tuple[SharedPeer, Optional[list[IPv4Network]]]:
    peer = next((peer for peer in peers if peer.name == input_dto.name), None)
    if peer is None:
        raise ShareError(f"range is not shared with '{input_dto.name}'")
    if input_dto.keep_source:
        return peer, None
    perimeter = cyber_range.network.spec.perimeter
    others = [other for other in peers if other.name != peer.name]
    return peer, perimeter_without(None if perimeter is None else perimeter.sources, peer, others)


def _gateway_ip(record: RangeRecord) -> str:
    wireguard = record.outputs.get("wireguard")
    public_ip = wireguard.get("public_ip") if isinstance(wireguard, dict) else None
    if not isinstance(public_ip, str) or not public_ip:
        raise ShareError(
            f"range {record.id} has no WireGuard gateway. Only built AWS, Azure, and GCP ranges can be shared"
        )
    return public_ip


def _restore(record: RangeRecord, previous: RangeRecord) -> RangeRecord:
    """Leave the range as healthy as it was. A failure from an earlier share is cleared."""
    if previous.state is RangeState.BUILD_FAILED and not (previous.error or "").startswith(_FAILURE_PREFIX):
        return record.transition(RangeState.BUILD_FAILED, previous.error)
    return record.transition(RangeState.BUILT)
