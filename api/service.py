"""Run the attack-range commands and return their results as JSON."""

import hashlib
import hmac
import os
import threading
from pathlib import Path
from typing import Any
from uuid import UUID

from dependency_injector import providers

from attack_range.application.cyber_range import CyberRange
from attack_range.application.images import PublishedImage
from attack_range.application.overrides import OverrideError, parse_field_override
from attack_range.domain.entities.common import Provider
from attack_range.domain.entities.range_record import RangeRecord
from attack_range.application.range_store import RangeNotFound
from attack_range.domain.value_objects.range_state import RangeState
from attack_range.use_cases.build import BuildInputDto
from attack_range.use_cases.delete_image import DeleteUploadedImageInputDto, DeleteUploadedImageOutputDto
from attack_range.use_cases.destroy import DestroyInputDto
from attack_range.use_cases.get_range import GetRangeInputDto, GetRangeOutputDto
from attack_range.use_cases.list_images import ListUploadedImagesOutputDto
from attack_range.use_cases.list_ranges import ListRangesInputDto, ListRangesOutputDto
from attack_range.use_cases.plan import PlanInputDto
from attack_range.use_cases.provision import ProvisionOutputDto
from attack_range.use_cases.prune_ranges import PruneRangesInputDto
from attack_range.use_cases.update import UpdateInputDto
from attack_range.use_cases.upload_image import (
    HyperVGeneration,
    OsType,
    UploadImageInputDto,
    UploadImageOutputDto,
)
from attack_range_infrastructure.storage import (
    AttackRangeHome,
    FileTemplateCatalog,
    StoredTemplate,
    TemplateError,
    TemplateExists,
    TemplateNotFound,
    UserConfig,
    UserConfigError,
)
from attack_range_infrastructure.storage.user_config import replace_user_config
from api.operator import ApiOperator
from api.presenters import Captured, CapturingLog
from cli.actions.init import init_blocked_message
from cli.container import Container


class ApiError(Exception):
    """A request the API can answer with a status and a message."""

    def __init__(self, message: str, status: int) -> None:
        super().__init__(message)
        self.status = status


class CommandSession:
    """One command, wired like the CLI, with results kept instead of printed."""

    def __init__(self, terraform_bin: str = "terraform") -> None:
        self.container = Container()
        self.container.config.from_dict({"home": None, "terraform_bin": terraform_bin})
        self.log = CapturingLog()
        self.provision = Captured()
        self.listed = Captured()
        self.got = Captured()
        self.uploaded = Captured()
        self.images = Captured()
        self.deleted = Captured()
        self.pruned = Captured()
        for name, value in {
            "log": self.log,
            "operator": ApiOperator(),
            "output_boundary": self.provision,
            "list_output_boundary": self.listed,
            "get_output_boundary": self.got,
            "upload_output_boundary": self.uploaded,
            "list_images_output_boundary": self.images,
            "delete_image_output_boundary": self.deleted,
            "prune_output_boundary": self.pruned,
        }.items():
            getattr(self.container, name).override(providers.Object(value))
        self.container.prune_factory().execute(PruneRangesInputDto())
        self.container.fail_stale_builds_factory().execute()

    def user_name(self) -> str:
        config = UserConfig.load(self.container.home())
        if config is None:
            raise ApiError(f"No user name in {self.container.home().config_file}.", 400)
        return config.user_name


def login(user: str, password: str) -> dict[str, str]:
    """Return the stored API key when the user name and password match."""
    config = UserConfig.load(AttackRangeHome())
    stored_name = config.user_name if config is not None else ""
    stored_password = config.password if config is not None else ""
    name_matches = _same(user.strip().lower(), stored_name)
    password_matches = _same(password, stored_password)
    if config is None or config.api_key is None or not name_matches or not password_matches:
        raise ApiError("Invalid user or password.", 401)
    return {"api_key": config.api_key}


def _same(provided: str, stored: str) -> bool:
    return hmac.compare_digest(
        hashlib.sha256(provided.encode()).digest(),
        hashlib.sha256(stored.encode()).digest(),
    )


def initialize(user_name: str, password: str) -> dict[str, str]:
    """Replace the stored user name, password, and API key."""
    home = AttackRangeHome().ensure()
    blocked = init_blocked_message(home)
    if blocked is not None:
        raise ApiError(blocked, 409)
    try:
        config = replace_user_config(home, user_name, password)
    except UserConfigError as error:
        raise ApiError(str(error), 400) from error
    return {"user_name": config.user_name, "api_key": config.api_key or ""}


def create_template(name: str, documents: list[dict[str, Any]], files: dict[str, str]) -> dict[str, Any]:
    """Store a range template. The documents are the range config."""
    catalog = FileTemplateCatalog(AttackRangeHome().ensure())
    try:
        stored = catalog.create(name, documents, files)
    except TemplateExists as error:
        raise ApiError(str(error), 409) from error
    except TemplateError as error:
        raise ApiError(str(error), 400) from error
    return _template_summary(stored)


def list_templates() -> dict[str, Any]:
    catalog = FileTemplateCatalog(AttackRangeHome().ensure())
    try:
        stored = catalog.list()
    except TemplateError as error:
        raise ApiError(str(error), 400) from error
    return {"templates": [_template_summary(template) for template in stored]}


def get_template(name: str) -> dict[str, Any]:
    catalog = FileTemplateCatalog(AttackRangeHome().ensure())
    try:
        stored = catalog.get(name)
    except TemplateNotFound as error:
        raise ApiError(str(error), 404) from error
    except TemplateError as error:
        raise ApiError(str(error), 400) from error
    return {**_template_summary(stored), "documents": list(stored.documents), "files": stored.files}


def source_directory(location: str | None, template: str | None) -> Path:
    """The template directory for a plan or build, from a path or a stored name."""
    if template is not None:
        catalog = FileTemplateCatalog(AttackRangeHome().ensure())
        try:
            return catalog.directory(template)
        except TemplateNotFound as error:
            raise ApiError(str(error), 404) from error
        except TemplateError as error:
            raise ApiError(str(error), 400) from error
    if location is None:
        raise ApiError("Send either location or template.", 400)
    return Path(location)


def plan(location: Path, provider: Provider | None, terraform: str, sets: list[str]) -> tuple[dict[str, Any], int]:
    parsed = _sets(sets)
    session = CommandSession(terraform)
    session.container.plan_factory().execute(PlanInputDto(
        location=location,
        provider=provider,
        user_name=session.user_name(),
        sets=parsed,
    ))
    return _provision(session)


def build(
    location: Path,
    provider: Provider | None,
    local_state: bool,
    terraform: str,
    sets: list[str],
) -> tuple[dict[str, Any], int]:
    """Register the range, then create its infrastructure without holding the request."""
    parsed = _sets(sets)
    session = CommandSession(terraform)
    use_case = session.container.build_factory()
    requested = BuildInputDto(
        location=location,
        provider=provider,
        local_state=local_state,
        user_name=session.user_name(),
        sets=parsed,
    )
    prepared = use_case.prepare(requested)
    if prepared is None:
        return _provision(session)
    record = prepared.record

    def deploy() -> None:
        try:
            use_case.deploy(requested, prepared)
        except BaseException:
            return

    threading.Thread(target=deploy, name=f"build-{record.id}", daemon=True).start()
    return _accepted(record)


def continue_range(range_id: UUID, terraform: str) -> tuple[dict[str, Any], int]:
    """Provision the servers after the operator has enabled the WireGuard tunnel."""
    session = CommandSession(terraform)
    store = session.container.range_store()
    try:
        record = store.get(range_id)
    except RangeNotFound as error:
        raise ApiError(str(error), 404) from error
    if record.state is not RangeState.WAIT_FOR_VPN:
        raise ApiError(f"range is {record.state} and is not waiting for a VPN", 409)
    if not _vpn_is_up(session, record):
        raise ApiError("WireGuard is not connected. Enable the tunnel, then continue.", 409)
    record = record.transition(RangeState.BUILDING)
    store.update(record)
    use_case = session.container.build_factory()

    def resume() -> None:
        try:
            use_case.continue_after_vpn(record)
        except BaseException:
            return

    threading.Thread(target=resume, name=f"continue-{record.id}", daemon=True).start()
    return _accepted(record)


def _accepted(record: RangeRecord) -> tuple[dict[str, Any], int]:
    return {
        "action": "build",
        "range_id": str(record.id),
        "name": record.name,
        "provider": str(record.provider),
        "state": str(record.state),
    }, 202


def _vpn_is_up(session: CommandSession, record: RangeRecord) -> bool:
    wireguard = record.outputs.get("wireguard")
    private_ip = wireguard.get("private_ip") if isinstance(wireguard, dict) else None
    if not isinstance(private_ip, str) or not private_ip:
        raise ApiError("wireguard gateway has no private address", 400)
    return bool(session.container.guests().vpn_reaches(private_ip))


def update_add(range_id: UUID, location: Path, terraform: str, sets: list[str]) -> tuple[dict[str, Any], int]:
    parsed = _sets(sets)
    session = CommandSession(terraform)
    session.container.update_factory().execute(UpdateInputDto(
        range_id=range_id,
        location=location,
        sets=parsed,
    ))
    return _provision(session)


def update_change(range_id: UUID, location: Path, terraform: str) -> tuple[dict[str, Any], int]:
    session = CommandSession(terraform)
    session.container.update_factory().execute(UpdateInputDto(range_id=range_id, location=location, mode="change"))
    return _provision(session)


def update_remove(range_id: UUID, files: list[str], terraform: str) -> tuple[dict[str, Any], int]:
    names = tuple(name.strip() for name in files)
    if any(not name for name in names):
        raise ApiError("expected config file names", 400)
    session = CommandSession(terraform)
    session.container.update_factory().execute(UpdateInputDto(range_id=range_id, files=names))
    return _provision(session)


def destroy(range_id: UUID, terraform: str, force: bool = False) -> tuple[dict[str, Any], int]:
    """Store the range as destroying and remove its infrastructure in the background.

    `force` also destroys a range that is still building and stops that build's commands.
    """
    session = CommandSession(terraform)
    use_case = session.container.destroy_factory()
    record = use_case.begin(DestroyInputDto(range_id=range_id, force=force))
    if record is None:
        return _provision(session)

    def remove() -> None:
        try:
            use_case.finish(record)
        except BaseException:
            return

    threading.Thread(target=remove, name=f"destroy-{record.id}", daemon=True).start()
    return {
        "action": "destroy",
        "range_id": str(record.id),
        "name": record.name,
        "provider": str(record.provider),
        "state": str(record.state),
    }, 202


def list_ranges(include_destroyed: bool) -> dict[str, Any]:
    session = CommandSession()
    session.container.list_factory().execute(ListRangesInputDto(include_destroyed=include_destroyed))
    listed = _value(session.listed, "list")
    assert isinstance(listed, ListRangesOutputDto)
    return {"ranges": [_summary(record) for record in listed.ranges], "hidden": listed.hidden}


def get_range(range_id: UUID) -> tuple[dict[str, Any], int]:
    session = CommandSession()
    session.container.get_factory().execute(GetRangeInputDto(range_id=range_id))
    got = _value(session.got, "get")
    assert isinstance(got, GetRangeOutputDto)
    if not got.success or got.record is None:
        raise ApiError(got.error or "not found", _missing_status(got.error))
    return _detail(got), 200


def list_images() -> tuple[dict[str, Any], int]:
    session = CommandSession()
    session.container.list_images_factory().execute()
    listed = _value(session.images, "upload list")
    assert isinstance(listed, ListUploadedImagesOutputDto)
    body = {"images": [_image(image) for image in listed.images], "error": listed.error}
    return body, 200 if listed.error is None else 400


def upload_image(
    path: Path, region: str, os_type: OsType, generation: HyperVGeneration,
) -> tuple[dict[str, Any], int]:
    session = CommandSession()
    session.container.upload_factory().execute(UploadImageInputDto(
        path=path,
        region=region,
        user_name=session.user_name(),
        os_type=os_type,
        hyper_v_generation=generation,
    ))
    uploaded = _value(session.uploaded, "upload")
    assert isinstance(uploaded, UploadImageOutputDto)
    body = {
        "success": uploaded.success,
        "path": str(uploaded.path),
        "region": uploaded.region,
        "image_id": uploaded.image_id,
        "resource_group": uploaded.resource_group,
        "image_name": uploaded.image_name,
        "error": uploaded.error,
        "log": session.log.lines,
    }
    return body, 200 if uploaded.success else 400


def delete_image(name: str) -> tuple[dict[str, Any], int]:
    """Delete an uploaded image. The request is the confirmation."""
    session = CommandSession()
    session.container.delete_image_factory().execute(DeleteUploadedImageInputDto(name=name))
    deleted = _value(session.deleted, "upload delete")
    assert isinstance(deleted, DeleteUploadedImageOutputDto)
    body = {
        "success": deleted.success,
        "name": deleted.name,
        "resource_group": deleted.resource_group,
        "image_id": deleted.image_id,
        "error": deleted.error,
        "log": session.log.lines,
    }
    return body, 200 if deleted.success else _missing_status(deleted.error)


def _sets(values: list[str]):
    try:
        return tuple(parse_field_override(value) for value in values)
    except OverrideError as error:
        raise ApiError(str(error), 400) from error


def _provision(session: CommandSession) -> tuple[dict[str, Any], int]:
    presented = _value(session.provision, "provision")
    assert isinstance(presented, ProvisionOutputDto)
    body = {
        "action": presented.action,
        "success": presented.success,
        "location": None if presented.location is None else str(presented.location),
        "range_id": None if presented.range_id is None else str(presented.range_id),
        "name": presented.cyber_range,
        "provider": presented.provider,
        "state": None if presented.state is None else str(presented.state),
        "output": presented.output,
        "outputs": presented.outputs,
        "error": presented.error,
        "changes": [
            {"kind": change.kind, "name": change.name, "action": change.action, "parameters": list(change.parameters)}
            for change in presented.changes
        ],
        "log": session.log.lines,
    }
    if presented.success:
        return body, 200
    return body, _missing_status(presented.error)


def _wireguard_config(record: RangeRecord) -> str | None:
    """The client configuration written for this range, when the gateway has produced one."""
    wireguard = record.outputs.get("wireguard")
    location = wireguard.get("client_config") if isinstance(wireguard, dict) else None
    if not isinstance(location, str) or not location:
        return None
    path = Path(location)
    if not path.is_file():
        return None
    return path.read_text()


def _template_summary(stored: StoredTemplate) -> dict[str, str]:
    return {"name": stored.name, "provider": stored.provider, "network": stored.network}


def _summary(record: RangeRecord) -> dict[str, Any]:
    data = record.model_dump(mode="json")
    return {
        "id": data["id"],
        "name": data["name"],
        "user_name": data["user_name"],
        "provider": data["provider"],
        "location": data["location"],
        "source": data["source"],
        "local_state": data["local_state"],
        "state": data["state"],
        "error": data["error"],
        "created_at": data["created_at"],
        "updated_at": data["updated_at"],
    }


def _detail(got: GetRangeOutputDto) -> dict[str, Any]:
    assert got.record is not None
    data = got.record.model_dump(mode="json")
    detail = _summary(got.record)
    detail["outputs"] = data["outputs"]
    detail["history"] = data["history"]
    detail["files"] = _files(got.files)
    detail["documents_error"] = got.documents_error
    detail["wireguard_config"] = _wireguard_config(got.record)
    detail["network"] = None
    detail["servers"] = []
    if got.cyber_range is not None:
        detail["network"] = _network(got.cyber_range)
        detail["servers"] = _servers(got.cyber_range, got.record.outputs)
    return detail


def _network(cyber_range: CyberRange) -> dict[str, Any]:
    network = cyber_range.network
    cidrs = network.spec.segment_cidrs()
    return {
        "name": network.metadata.name,
        "cidr": str(network.spec.address_space.cidr),
        "segments": [
            {
                "name": segment.name,
                "zone": segment.zone,
                "cidr": str(segment.cidr if segment.cidr is not None else cidrs[segment.name]),
            }
            for segment in network.spec.segments
        ],
    }


def _servers(cyber_range: CyberRange, outputs: dict[str, Any]) -> list[dict[str, Any]]:
    listed = outputs.get("servers")
    servers = []
    for server in cyber_range.servers:
        entry = listed.get(server.metadata.name) if isinstance(listed, dict) else None
        entry = entry if isinstance(entry, dict) else {}
        servers.append({
            "name": server.metadata.name,
            "username": server.spec.access.username,
            "private_ip": entry.get("private_ip"),
            "public_ip": entry.get("public_ip"),
            "interfaces": [
                f"{interface.name} {interface.segment} {interface.address}"
                for interface in server.spec.interfaces
            ],
        })
    return servers


def _files(paths: tuple[Path, ...]) -> list[str]:
    if not paths:
        return []
    root = Path(os.path.commonpath([path.parent for path in paths]))
    return [str(path.relative_to(root)) for path in paths]


def _image(image: PublishedImage) -> dict[str, str]:
    return {
        "provider": image.provider,
        "name": image.name,
        "image_id": image.image_id,
        "resource_group": image.resource_group,
        "region": image.region,
        "os_type": image.os_type,
        "generation": image.generation,
        "source": image.source,
        "uploaded_at": image.uploaded_at,
    }


def _value(captured: Captured, command: str) -> Any:
    if captured.value is None:
        raise ApiError(f"The {command} command produced no result.", 500)
    return captured.value


def _missing_status(error: str | None) -> int:
    text = error or ""
    if "no cyber range with id" in text or text.startswith("No uploaded image"):
        return 404
    return 400
