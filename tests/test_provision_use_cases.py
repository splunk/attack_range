import dataclasses
from datetime import timedelta
from pathlib import Path
from typing import Optional, Sequence, cast
from uuid import UUID, uuid4

import pytest

from attack_range.application.cyber_range import CyberRange, CyberRangeError, Document
from attack_range.application.guest_provisioner import GatewayConfig, GuestProvisioner
from attack_range.application.operator import Operator
from attack_range.application.provisioner import ProvisionResult, Provisioner, ProvisionerError
from attack_range.application.range_documents import RangeDocuments
from attack_range.application.range_store import RangeNotFound
from attack_range.application.repository import CyberRangeRepository
from attack_range.application.templates import TemplateCatalog, TemplateNotFound
from attack_range_infrastructure.storage.file_cyber_range_repository import FileCyberRangeRepository
from attack_range.domain.entities.common import Provider
from attack_range.domain.entities.range_record import RangeRecord
from attack_range.domain.value_objects.range_state import RangeState
from attack_range.use_cases.build import Build, BuildInputDto
from attack_range.use_cases.destroy import Destroy, DestroyInputDto
from attack_range.use_cases.list_ranges import (
    ListRanges,
    ListRangesInputDto,
    ListRangesOutputBoundary,
    ListRangesOutputDto,
)
from attack_range.use_cases.provision import ProvisionOutputBoundary, ProvisionOutputDto
from attack_range.use_cases.provision_guests import provision_guests
from conftest import load_cyber_range
from mocks.in_memory_range_store import InMemoryRangeStore


class InMemoryRepository(CyberRangeRepository):
    def __init__(self, cyber_range: Optional[CyberRange] = None, error: str = "") -> None:
        self._cyber_range = cyber_range
        self._error = error
        self.requests: list[tuple[Path, Optional[Provider]]] = []

    def load(self, location: Path, provider: Optional[Provider] = None) -> CyberRange:
        self.requests.append((location, provider))
        if self._error:
            raise CyberRangeError(self._error)
        assert self._cyber_range is not None
        return self._cyber_range

    def read(self, location: Path) -> tuple[list[Document], dict[str, str]]:
        raise NotImplementedError


class InMemoryTemplates(TemplateCatalog):
    """Every template name is the folder `range`, except `missing`."""

    def directory(self, name: str) -> Path:
        if name == "missing":
            raise TemplateNotFound(f"no template named {name}")
        return Path("range")


class InMemoryDocuments(RangeDocuments):
    def __init__(self, cyber_range: CyberRange, error: str = "") -> None:
        self._cyber_range = cyber_range
        self._error = error
        self.imported: dict[UUID, Path] = {}

    def import_documents(self, range_id: UUID, source: Path) -> None:
        if self._error:
            raise ValueError(self._error)
        self.imported[range_id] = source

    def paths(self, range_id: UUID) -> list[Path]:
        return []

    def load(self, range_id: UUID, provider: Provider) -> CyberRange:
        return dataclasses.replace(self._cyber_range, id=range_id)

    def read(self, range_id: UUID) -> tuple[list[Document], dict[str, str]]:
        raise NotImplementedError

    def replace(
        self, range_id: UUID, documents: Sequence[Document], bootstrap_files: dict[str, str]
    ) -> None:
        raise NotImplementedError

    def delete(self, range_id: UUID) -> None:
        self.imported.pop(range_id, None)


class RecordingProvisioner(Provisioner):
    def __init__(
        self, result: Optional[ProvisionResult] = None, error: str = "", raises: Optional[BaseException] = None
    ) -> None:
        super().__init__()
        self._result = result or ProvisionResult(success=True, output="ok", outputs={"servers": {}})
        self._error = error
        self._raises = raises
        self.calls: list[tuple[str, CyberRange]] = []

    def render(self, cyber_range: CyberRange) -> Path:
        return Path("unused")

    def _record(self, action: str, cyber_range: CyberRange) -> ProvisionResult:
        self.calls.append((action, cyber_range))
        if self._raises is not None:
            raise self._raises
        if self._error:
            raise ProvisionerError(self._error)
        return self._result

    def plan(self, cyber_range: CyberRange) -> ProvisionResult:
        return self._record("plan", cyber_range)

    def apply(self, cyber_range: CyberRange) -> ProvisionResult:
        return self._record("apply", cyber_range)

    def destroy(self, cyber_range: CyberRange) -> ProvisionResult:
        return self._record("destroy", cyber_range)

    def clean(self, cyber_range: CyberRange) -> None:
        self.calls.append(("clean", cyber_range))

    @property
    def actions(self) -> list[str]:
        return [action for action, _ in self.calls]


class RecordingBoundary(ProvisionOutputBoundary):
    def __init__(self) -> None:
        self.presented: Optional[ProvisionOutputDto] = None

    def present(self, dto: ProvisionOutputDto) -> None:
        self.presented = dto

    def get_presented_value(self) -> Optional[ProvisionOutputDto]:
        return self.presented


class RecordingListBoundary(ListRangesOutputBoundary):
    def __init__(self) -> None:
        self.presented: Optional[ListRangesOutputDto] = None

    def present(self, dto: ListRangesOutputDto) -> None:
        self.presented = dto

    def get_presented_value(self) -> Optional[ListRangesOutputDto]:
        return self.presented


@pytest.fixture
def cyber_range(ar_template_dir: Path) -> CyberRange:
    return load_cyber_range(ar_template_dir)


@pytest.fixture
def store() -> InMemoryRangeStore:
    return InMemoryRangeStore()


def build(
    cyber_range: CyberRange,
    store: InMemoryRangeStore,
    provisioner: RecordingProvisioner,
    documents: Optional[InMemoryDocuments] = None,
    local_state: bool = False,
    user_name: str = "",
    name: Optional[str] = None,
) -> ProvisionOutputDto:
    boundary = RecordingBoundary()
    Build(
        output_boundary=boundary,
        repository=InMemoryRepository(cyber_range),
        documents=documents or InMemoryDocuments(cyber_range),
        store=store,
        provisioner=provisioner,
        templates=InMemoryTemplates(),
    ).execute(BuildInputDto(
        template="ar", local_state=local_state, user_name=user_name, name=name,
    ))
    return boundary.presented


def destroy(
    cyber_range: CyberRange,
    store: InMemoryRangeStore,
    provisioner: RecordingProvisioner,
    range_id: UUID,
    force: bool = False,
    commands: Optional[object] = None,
) -> ProvisionOutputDto:
    boundary = RecordingBoundary()
    kwargs = {}
    if commands is not None:
        kwargs["commands"] = commands
    Destroy(
        output_boundary=boundary,
        documents=InMemoryDocuments(cyber_range),
        store=store,
        provisioner=provisioner,
        **kwargs,
    ).execute(DestroyInputDto(range_id=range_id, force=force))
    return boundary.presented


def test_build_rejects_a_bad_name() -> None:
    boundary = RecordingBoundary()

    store = InMemoryRangeStore()
    Build(
        output_boundary=boundary,
        repository=InMemoryRepository(),
        documents=InMemoryDocuments(cast(CyberRange, None)),
        store=store,
        provisioner=RecordingProvisioner(),
        templates=InMemoryTemplates(),
    ).execute(BuildInputDto(template="ar", name="Bad Name"))

    assert boundary.presented is not None
    assert boundary.presented.success is False
    assert boundary.presented.error is not None
    assert "lowercase letter or digit" in boundary.presented.error
    assert store.list() == []


def test_build_without_a_name_keeps_the_network_name(store: InMemoryRangeStore) -> None:
    cyber_range = load_cyber_range(
        Path(__file__).resolve().parents[1] / "templates" / "aws" / "ar_aws_splunk_minimal"
    )
    provisioner = RecordingProvisioner(ProvisionResult(success=True, output="ok", outputs={"servers": {}}))

    presented = build(cyber_range, store, provisioner, name="  ")

    assert presented.success
    assert store.get(presented.range_id).name == cyber_range.name


def test_build_stores_a_chosen_name(store: InMemoryRangeStore) -> None:
    cyber_range = load_cyber_range(
        Path(__file__).resolve().parents[1] / "templates" / "aws" / "ar_aws_splunk_minimal"
    )
    provisioner = RecordingProvisioner(ProvisionResult(
        success=True, output="ok", outputs={"servers": {"splunk": {"private_ip": "10.0.2.10"}}},
    ))

    presented = build(cyber_range, store, provisioner, name="Windows-Lab")

    assert presented.success
    record = store.get(presented.range_id)
    assert record.name == "windows-lab"
    assert provisioner.calls[0][1].name == cyber_range.name


def test_build_registers_and_builds(cyber_range: CyberRange, store: InMemoryRangeStore) -> None:
    provisioner = RecordingProvisioner(ProvisionResult(success=True, output="ok", outputs={"servers": {"win": {}}}))
    documents = InMemoryDocuments(cyber_range)

    presented = build(cyber_range, store, provisioner, documents, local_state=True)

    assert presented.success
    record = store.get(presented.range_id)
    assert record.state is RangeState.BUILT
    assert record.outputs == {"servers": {"win": {}}}
    assert record.local_state
    assert store.stored_states == ["created", "building", "built"]
    assert documents.imported == {record.id: Path("range")}
    applied = provisioner.calls[0][1]
    assert applied.id == record.id and applied.local_state
    assert presented.state is RangeState.BUILT
    assert presented.outputs == {"servers": {"win": {}}}


def test_build_connects_the_vpn_before_provisioning_servers(
    cyber_range: CyberRange, store: InMemoryRangeStore
) -> None:
    events: list[object] = []

    class Guests(GuestProvisioner):
        def provision_gateway(self, cyber_range: CyberRange, public_ip: str) -> GatewayConfig:
            events.append(("gateway", public_ip))
            return GatewayConfig(text="client-config", path=Path("client.conf"))

        def existing_gateway(self, cyber_range: CyberRange) -> GatewayConfig | None:
            return None

        def vpn_reaches(self, address: str) -> bool:
            return True

        def provision_servers(self, cyber_range: CyberRange, addresses: dict[str, str]) -> None:
            events.append(("servers", addresses))

    class Prompt(Operator):
        def connect_vpn(self, config: str) -> None:
            events.append(("vpn", config))

        def confirm_vpn(self, path: Path) -> None:
            events.append(("confirm", path))

    outputs = {
        "wireguard": {"public_ip": "203.0.113.10", "private_ip": "10.0.1.99"},
        "servers": {"splunk": {"private_ip": "10.0.2.10", "public_ip": None}},
    }
    boundary = RecordingBoundary()
    Build(
        output_boundary=boundary,
        repository=InMemoryRepository(cyber_range),
        documents=InMemoryDocuments(cyber_range),
        store=store,
        provisioner=RecordingProvisioner(ProvisionResult(success=True, output="ok", outputs=outputs)),
        templates=InMemoryTemplates(),
        guests=Guests(),
        operator=Prompt(),
    ).execute(BuildInputDto(template="ar"))

    assert events == [
        ("gateway", "203.0.113.10"),
        ("vpn", "client-config"),
        ("servers", {"splunk": "10.0.2.10"}),
    ]
    assert boundary.presented.outputs["wireguard"]["client_config"] == "client.conf"
    assert boundary.presented.success


def test_update_reuses_the_existing_vpn_when_it_is_already_up(cyber_range: CyberRange) -> None:
    events: list[object] = []
    config = GatewayConfig(text="existing", path=Path("client.conf"))

    class Guests(GuestProvisioner):
        def provision_gateway(self, cyber_range: CyberRange, public_ip: str) -> GatewayConfig:
            events.append("provision")
            return config

        def existing_gateway(self, cyber_range: CyberRange) -> GatewayConfig | None:
            return config

        def vpn_reaches(self, address: str) -> bool:
            events.append(("reaches", address))
            return True

        def provision_servers(self, cyber_range: CyberRange, addresses: dict[str, str]) -> None:
            events.append(("servers", addresses))

    class Prompt(Operator):
        def connect_vpn(self, config: str) -> None:
            events.append("connect")

        def confirm_vpn(self, path: Path) -> None:
            events.append("confirm")

    outputs = provision_guests(
        dataclasses.replace(cyber_range, provider="aws"),
        {
            "wireguard": {"public_ip": "203.0.113.10", "private_ip": "10.0.1.99"},
            "servers": {"splunk": {"private_ip": "10.0.2.10"}},
        },
        Guests(),
        Prompt(),
        reuse_vpn=True,
    )

    assert events == [("reaches", "10.0.1.99"), ("servers", {"splunk": "10.0.2.10"})]
    assert outputs["wireguard"]["client_config"] == "client.conf"


def test_update_waits_for_the_existing_vpn_before_provisioning(cyber_range: CyberRange) -> None:
    events: list[object] = []
    ready = {"up": False}

    class Guests(GuestProvisioner):
        def provision_gateway(self, cyber_range: CyberRange, public_ip: str) -> GatewayConfig:
            events.append("provision")
            return GatewayConfig(text="", path=Path("new.conf"))

        def existing_gateway(self, cyber_range: CyberRange) -> GatewayConfig | None:
            return GatewayConfig(text="existing", path=Path("client.conf"))

        def vpn_reaches(self, address: str) -> bool:
            events.append("check")
            return ready["up"]

        def provision_servers(self, cyber_range: CyberRange, addresses: dict[str, str]) -> None:
            events.append(("servers", addresses))

    class Prompt(Operator):
        def connect_vpn(self, config: str) -> None:
            events.append("connect")

        def confirm_vpn(self, path: Path) -> None:
            events.append(("confirm", path))
            ready["up"] = True

    provision_guests(
        dataclasses.replace(cyber_range, provider="aws"),
        {
            "wireguard": {"public_ip": "203.0.113.10", "private_ip": "10.0.1.99"},
            "servers": {"splunk": {"private_ip": "10.0.2.10"}},
        },
        Guests(),
        Prompt(),
        reuse_vpn=True,
    )

    assert events == [
        "check",
        ("confirm", Path("client.conf")),
        "check",
        ("servers", {"splunk": "10.0.2.10"}),
    ]


def test_update_skips_servers_whose_config_did_not_change(cyber_range: CyberRange) -> None:
    events: list[object] = []

    class Guests(GuestProvisioner):
        def provision_gateway(self, cyber_range: CyberRange, public_ip: str) -> GatewayConfig:
            events.append("provision")
            return GatewayConfig(text="", path=Path("new.conf"))

        def existing_gateway(self, cyber_range: CyberRange) -> GatewayConfig | None:
            return GatewayConfig(text="existing", path=Path("client.conf"))

        def vpn_reaches(self, address: str) -> bool:
            events.append("vpn")
            return True

        def provision_servers(self, cyber_range: CyberRange, addresses: dict[str, str]) -> None:
            events.append(addresses)

    class Prompt(Operator):
        def connect_vpn(self, config: str) -> None:
            events.append("connect")

        def confirm_vpn(self, path: Path) -> None:
            events.append("confirm")

    provision_guests(
        dataclasses.replace(cyber_range, provider="aws"),
        {
            "wireguard": {"public_ip": "203.0.113.10", "private_ip": "10.0.1.99"},
            "servers": {"splunk": {"private_ip": "10.0.2.10"}, "win": {"private_ip": "10.0.2.11"}},
        },
        Guests(),
        Prompt(),
        reuse_vpn=True,
        servers=set(),
    )

    assert events == []


def test_build_records_the_user_name(cyber_range: CyberRange, store: InMemoryRangeStore) -> None:
    provisioner = RecordingProvisioner()

    presented = build(cyber_range, store, provisioner, user_name="ada")

    assert store.get(presented.range_id).user_name == "ada"
    assert provisioner.calls[0][1].user_name == "ada"


def test_destroy_uses_the_recorded_user_name(cyber_range: CyberRange, store: InMemoryRangeStore) -> None:
    range_id = build(cyber_range, store, RecordingProvisioner(), user_name="ada").range_id
    provisioner = RecordingProvisioner()

    destroy(cyber_range, store, provisioner, range_id)

    assert provisioner.calls[0][1].user_name == "ada"


def test_each_build_gets_a_new_id(cyber_range: CyberRange, store: InMemoryRangeStore) -> None:
    first = build(cyber_range, store, RecordingProvisioner())
    second = build(cyber_range, store, RecordingProvisioner())

    assert first.range_id != second.range_id
    assert len(store.list()) == 2


def test_build_with_invalid_template_registers_nothing(store: InMemoryRangeStore) -> None:
    boundary, provisioner = RecordingBoundary(), RecordingProvisioner()

    Build(
        output_boundary=boundary,
        repository=InMemoryRepository(error="bad network"),
        documents=None,
        store=store,
        provisioner=provisioner,
        templates=InMemoryTemplates(),
    ).execute(BuildInputDto(template="ar"))

    assert provisioner.calls == []
    assert store.list() == []
    assert not boundary.presented.success
    assert boundary.presented.error == "bad network"


def test_build_needs_a_template_from_the_catalog(store: InMemoryRangeStore) -> None:
    boundary, provisioner = RecordingBoundary(), RecordingProvisioner()
    repository = InMemoryRepository()

    Build(
        output_boundary=boundary,
        repository=repository,
        documents=None,
        store=store,
        provisioner=provisioner,
        templates=InMemoryTemplates(),
    ).execute(BuildInputDto(template="missing"))

    assert repository.requests == []
    assert provisioner.calls == []
    assert store.list() == []
    assert not boundary.presented.success
    assert boundary.presented.error == "no template named missing"


def test_build_fails_when_documents_cannot_be_copied(cyber_range: CyberRange, store: InMemoryRangeStore) -> None:
    provisioner = RecordingProvisioner()

    presented = build(cyber_range, store, provisioner, InMemoryDocuments(cyber_range, error="disk full"))

    assert provisioner.calls == []
    assert store.get(presented.range_id).state is RangeState.BUILD_FAILED
    assert presented.error == "disk full"


@pytest.mark.parametrize(
    ("provisioner", "error"),
    [
        (RecordingProvisioner(error="no credentials"), "no credentials"),
        (RecordingProvisioner(ProvisionResult(success=False, output="Error: boom")), "build failed"),
    ],
)
def test_failed_build_is_recorded(
    cyber_range: CyberRange, store: InMemoryRangeStore, provisioner: RecordingProvisioner, error: str
) -> None:
    presented = build(cyber_range, store, provisioner)

    assert not presented.success
    assert presented.error == error
    record = store.get(presented.range_id)
    assert record.state is RangeState.BUILD_FAILED
    assert record.error == error


def test_interrupted_build_is_recorded(cyber_range: CyberRange, store: InMemoryRangeStore) -> None:
    with pytest.raises(KeyboardInterrupt):
        build(cyber_range, store, RecordingProvisioner(raises=KeyboardInterrupt()))

    [record] = store.list()
    assert record.state is RangeState.BUILD_FAILED
    assert record.error == "interrupted"


def test_destroy_removes_the_range(cyber_range: CyberRange, store: InMemoryRangeStore) -> None:
    range_id = build(cyber_range, store, RecordingProvisioner(), local_state=True).range_id
    provisioner = RecordingProvisioner()

    presented = destroy(cyber_range, store, provisioner, range_id)

    assert presented.success
    assert presented.state is RangeState.DESTROYED
    assert provisioner.actions == ["destroy", "clean"]
    destroyed = provisioner.calls[0][1]
    assert destroyed.id == range_id and destroyed.local_state
    with pytest.raises(RangeNotFound):
        store.get(range_id)


def test_force_destroys_a_range_that_is_still_building(store: InMemoryRangeStore, home_root: Path) -> None:
    cyber_range = FileCyberRangeRepository().load(
        Path(__file__).resolve().parents[1] / "templates" / "aws" / "ar_aws_splunk_minimal"
    )
    range_id = build(cyber_range, store, RecordingProvisioner()).range_id
    store.update(store.get(range_id).transition(RangeState.BUILDING))
    stopped: list[UUID] = []

    class Stopper:
        def stop(self, range_id: UUID) -> None:
            stopped.append(range_id)

    refused = destroy(cyber_range, store, RecordingProvisioner(), range_id)
    assert not refused.success
    assert "cannot become destroying" in refused.error
    assert stopped == []

    provisioner = RecordingProvisioner()
    presented = destroy(cyber_range, store, provisioner, range_id, force=True, commands=Stopper())

    assert presented.success
    assert presented.state is RangeState.DESTROYED
    assert stopped == [range_id]
    assert provisioner.actions == ["destroy", "clean"]
    with pytest.raises(RangeNotFound):
        store.get(range_id)


def test_force_destroys_a_range_that_is_still_destroying(store: InMemoryRangeStore, home_root: Path) -> None:
    cyber_range = FileCyberRangeRepository().load(
        Path(__file__).resolve().parents[1] / "templates" / "aws" / "ar_aws_splunk_minimal"
    )
    range_id = build(cyber_range, store, RecordingProvisioner()).range_id
    store.update(store.get(range_id).transition(RangeState.DESTROYING))
    stopped: list[UUID] = []

    class Stopper:
        def stop(self, range_id: UUID) -> None:
            stopped.append(range_id)

    refused = destroy(cyber_range, store, RecordingProvisioner(), range_id, commands=Stopper())
    assert not refused.success
    assert "cannot become destroying" in refused.error
    assert stopped == []
    assert store.get(range_id).state is RangeState.DESTROYING

    provisioner = RecordingProvisioner()
    presented = destroy(cyber_range, store, provisioner, range_id, force=True, commands=Stopper())

    assert presented.success
    assert presented.state is RangeState.DESTROYED
    assert stopped == [range_id]
    assert provisioner.actions == ["destroy", "clean"]
    with pytest.raises(RangeNotFound):
        store.get(range_id)


def test_destroy_unknown_range(cyber_range: CyberRange, store: InMemoryRangeStore) -> None:
    provisioner = RecordingProvisioner()

    presented = destroy(cyber_range, store, provisioner, uuid4())

    assert not presented.success
    assert "no cyber range with id" in presented.error
    assert provisioner.calls == []


def test_destroy_twice_is_refused(cyber_range: CyberRange, store: InMemoryRangeStore) -> None:
    range_id = build(cyber_range, store, RecordingProvisioner()).range_id
    destroy(cyber_range, store, RecordingProvisioner(), range_id)
    provisioner = RecordingProvisioner()

    presented = destroy(cyber_range, store, provisioner, range_id)

    assert not presented.success
    assert "no cyber range with id" in presented.error
    assert provisioner.calls == []
    assert provisioner.calls == []


def test_failed_destroy_can_be_retried(cyber_range: CyberRange, store: InMemoryRangeStore) -> None:
    range_id = build(cyber_range, store, RecordingProvisioner()).range_id

    failed = destroy(cyber_range, store, RecordingProvisioner(ProvisionResult(success=False, output="boom")), range_id)

    assert not failed.success
    assert failed.error == "destroy failed"
    assert failed.output == "boom"
    assert store.get(range_id).state is RangeState.DESTROY_FAILED

    provisioner = RecordingProvisioner()
    assert destroy(cyber_range, store, provisioner, range_id).success
    assert provisioner.actions == ["destroy", "clean"]


def test_failed_build_can_be_destroyed(cyber_range: CyberRange, store: InMemoryRangeStore) -> None:
    range_id = build(cyber_range, store, RecordingProvisioner(error="quota")).range_id

    assert destroy(cyber_range, store, RecordingProvisioner(), range_id).success


def test_list_hides_destroyed_ranges_and_sorts_by_creation(store: InMemoryRangeStore) -> None:
    def record(name: str, age: int, state: Optional[RangeState] = None) -> RangeRecord:
        created = RangeRecord.new(name=name, provider="aws", location="eu-central-1", source="/ranges")
        created = created.model_copy(update={"created_at": created.created_at - timedelta(minutes=age)})
        if state is RangeState.DESTROYED:
            for step in (RangeState.BUILDING, RangeState.BUILT, RangeState.DESTROYING, RangeState.DESTROYED):
                created = created.transition(step)
        store.create(created)
        return created

    record("new", 1)
    record("old", 10)
    record("gone", 5, RangeState.DESTROYED)

    def listed(include_destroyed: bool) -> ListRangesOutputDto:
        boundary = RecordingListBoundary()
        ListRanges(output_boundary=boundary, store=store).execute(ListRangesInputDto(include_destroyed))
        return boundary.presented

    active = listed(False)
    assert [r.name for r in active.ranges] == ["old", "new"]
    assert active.hidden == 1
    every = listed(True)
    assert [r.name for r in every.ranges] == ["old", "gone", "new"]
    assert every.hidden == 0
