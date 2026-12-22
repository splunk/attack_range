"""Run the attack-range commands and return their results as JSON."""

import dataclasses
import hashlib
import hmac
import os
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Iterator, Optional, Sequence
from uuid import UUID

import yaml
from dependency_injector import providers

from attack_range.application.cyber_range import CyberRange, CyberRangeError
from attack_range.application.provisioner import ProvisionerError
from attack_range.application.references import reference_lookup, resolve_server_references
from attack_range.domain.value_objects.references import UnresolvedReference, resolve
from attack_range.application.images import ImageCatalogError, PublishedImage
from attack_range.application.overrides import OverrideError, parse_field_override
from attack_range.domain.entities.common import RangeNameError, checked_range_name
from attack_range.domain.entities.range_record import RangeRecord
from attack_range.domain.entities.server import DEFAULT_PORTS, AnsibleStep, Service
from attack_range.application.range_store import RangeNotFound
from attack_range.domain.value_objects.range_state import RangeState
from attack_range.use_cases.build import BuildInputDto
from attack_range.use_cases.delete_image import DeleteUploadedImageInputDto
from attack_range.use_cases.destroy import DestroyInputDto
from attack_range.use_cases.get_range import GetRangeInputDto, GetRangeOutputDto
from attack_range.use_cases.list_images import ListUploadedImagesOutputDto
from attack_range.use_cases.list_ranges import ListRangesInputDto, ListRangesOutputDto
from attack_range.use_cases.provision import ProvisionOutputDto
from attack_range.use_cases.prune_ranges import PruneRangesInputDto
from attack_range.use_cases.reprovision import ReprovisionInputDto
from attack_range.use_cases.stop import StopInputDto
from attack_range.use_cases.share import ShareError, ShareInputDto, ShareRequest, UnshareInputDto, parse_source
from attack_range.use_cases.update import UpdateInputDto
from attack_range.use_cases.upload_image import (
    HyperVGeneration,
    OsType,
    UploadImageInputDto,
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
from attack_range_infrastructure.storage.file_cyber_range_repository import TEMPLATE_INFO_FILE
from attack_range_infrastructure.storage.user_config import replace_user_config
from attack_range_infrastructure.atomic_catalog import AtomicCatalog
from attack_range_infrastructure.simulations import SimulationError, atomics_source, parse_request, target_refusal
from attack_range_infrastructure import splunk_export
from api import staging
from api.operator import ApiOperator
from api.presenters import Captured, CapturingLog
from attack_range_infrastructure.logs import LogFolder, LogInfo, LogNotFound
from cli.command_logs import image_logs, new_log, range_logs, run_logged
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
            "console_log": self.log,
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
        _end_finished_simulations(self.container)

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


def create_template(
    name: str,
    documents: list[dict[str, Any]],
    files: dict[str, str],
    document_files: Optional[dict[str, str]] = None,
    title: Optional[str] = None,
    description: Optional[str] = None,
    references: Optional[list[str]] = None,
) -> dict[str, Any]:
    """Store a range template. The documents are the range config, parsed or as file text.

    A `template.yaml` among the files gives the display name, description, and references when the request has none.
    The stored template always gets a new id and today's date.
    """
    document_files = dict(document_files or {})
    info_text = document_files.pop(TEMPLATE_INFO_FILE, None)
    if info_text is not None:
        given = _template_info_from_file(info_text)
        title = title or given.get("name")
        description = description if description is not None else given.get("description")
        references = references if references is not None else given.get("references")
    documents = [*documents, *_documents_from_files(document_files)]
    catalog = FileTemplateCatalog(AttackRangeHome().ensure())
    try:
        stored = catalog.create(name, documents, files, title, description, references)
    except TemplateExists as error:
        raise ApiError(str(error), 409) from error
    except TemplateError as error:
        raise ApiError(str(error), 400) from error
    return _template_summary(stored)


def _template_info_from_file(text: str) -> dict[str, Any]:
    """The name, description, and references of an uploaded template.yaml. Its id and date are replaced on save."""
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as error:
        raise ApiError(f"{TEMPLATE_INFO_FILE}: {_yaml_problem(error)}", 400) from error
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ApiError(f"{TEMPLATE_INFO_FILE}: expected name, description, id, and date", 400)
    found: dict[str, Any] = {key: str(data[key]) for key in ("name", "description") if data.get(key) is not None}
    links = data.get("references")
    if links is not None:
        if not isinstance(links, list):
            raise ApiError(f"{TEMPLATE_INFO_FILE}: references must be a list of links", 400)
        found["references"] = [str(link) for link in links]
    return found


def _documents_from_files(document_files: dict[str, str]) -> list[dict[str, Any]]:
    """Read every YAML document in the given config files. JSON is YAML, so .json files read the same way."""
    documents: list[dict[str, Any]] = []
    for name, text in document_files.items():
        if not name.lower().endswith(_DOCUMENT_SUFFIXES):
            raise ApiError(f"{name}: expected a .yaml, .yml, or .json file", 400)
        try:
            loaded = [item for item in yaml.safe_load_all(text) if item is not None]
        except yaml.YAMLError as error:
            raise ApiError(f"{name}: {_yaml_problem(error)}", 400) from error
        if not loaded:
            raise ApiError(f"{name}: the file has no documents", 400)
        for item in [entry for value in loaded for entry in (value if isinstance(value, list) else [value])]:
            if not isinstance(item, dict):
                raise ApiError(f"{name}: each document must be a mapping with apiVersion, kind, metadata, and spec", 400)
            documents.append(item)
    return documents


def _yaml_problem(error: yaml.YAMLError) -> str:
    mark = getattr(error, "problem_mark", None)
    problem = getattr(error, "problem", None) or str(error)
    return f"line {mark.line + 1}, column {mark.column + 1}: {problem}" if mark is not None else problem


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
    return {
        **_template_summary(stored),
        "documents": list(stored.documents),
        "document_files": stored.document_files,
        "files": stored.files,
    }


def build(
    template: str,
    local_state: bool,
    sets: list[str],
    name: str | None = None,
) -> tuple[dict[str, Any], int]:
    """Register a range from a stored template, then create its infrastructure without holding the request."""
    try:
        chosen_name = checked_range_name(name)
    except RangeNameError as error:
        raise ApiError(str(error), 400) from error
    parsed = _sets(sets)
    session = CommandSession()
    try:
        session.container.templates().directory(template)
    except TemplateNotFound as error:
        raise ApiError(str(error), 404) from error
    except TemplateError as error:
        raise ApiError(str(error), 400) from error
    use_case = session.container.build_factory()
    requested = BuildInputDto(
        template=template,
        local_state=local_state,
        user_name=session.user_name(),
        sets=parsed,
        name=chosen_name,
    )
    prepared = use_case.prepare(requested)
    if prepared is None:
        return _provision(session)
    record = prepared.record
    log_path = _start_range_command(
        session, record, "build", lambda: use_case.deploy(prepared)
    )
    return _accepted(record, log_path)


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
    log_path = _start_range_command(
        session, record, "continue", lambda: use_case.continue_after_vpn(record)
    )
    return _accepted(record, log_path)


def _start_range_command(
    session: CommandSession, record: RangeRecord, action: str, work: Callable[[], None]
) -> Path:
    """Run `work` in a background thread with its output in a new range log. Returns the log path."""
    container = session.container
    path = new_log(range_logs(container, record.id), action)
    subject = f"{record.name} ({record.id})"

    def run() -> None:
        try:
            run_logged(container, path, action, subject, work, container.output_boundary())
        except BaseException:
            return

    threading.Thread(target=run, name=f"{action}-{record.id}", daemon=True).start()
    return path


def _accepted(record: RangeRecord, log_path: Path, action: str = "build") -> tuple[dict[str, Any], int]:
    return {
        "action": action,
        "range_id": str(record.id),
        "name": record.name,
        "provider": str(record.provider),
        "state": str(record.state),
        "log_id": log_path.stem,
    }, 202


def _vpn_is_up(session: CommandSession, record: RangeRecord) -> bool:
    wireguard = record.outputs.get("wireguard")
    private_ip = wireguard.get("private_ip") if isinstance(wireguard, dict) else None
    if not isinstance(private_ip, str) or not private_ip:
        raise ApiError("wireguard gateway has no private address", 400)
    return bool(session.container.guests().vpn_reaches(private_ip))


def update_add(
    range_id: UUID,
    location: Optional[Path],
    terraform: str,
    sets: list[str],
    documents: Optional[dict[str, str]] = None,
) -> tuple[dict[str, Any], int]:
    parsed = _sets(sets)
    session = CommandSession(terraform)
    with _documents_location(location, documents) as source:
        return _start_update(session, UpdateInputDto(range_id=range_id, location=source, sets=parsed))


def update_change(
    range_id: UUID,
    location: Optional[Path],
    terraform: str,
    sets: Sequence[str] = (),
    documents: Optional[dict[str, str]] = None,
) -> tuple[dict[str, Any], int]:
    parsed = _sets(list(sets))
    session = CommandSession(terraform)
    with _documents_location(location, documents) as source:
        return _start_update(
            session, UpdateInputDto(range_id=range_id, location=source, mode="change", sets=parsed)
        )


_DOCUMENT_SUFFIXES = (".yaml", ".yml", ".json")


@contextmanager
def _documents_location(
    location: Optional[Path], documents: Optional[dict[str, str]]
) -> Iterator[Optional[Path]]:
    """The path to read, or a temporary folder holding documents sent in the request.

    The update reads the folder before `_start_update` returns, so it is removed afterwards.
    A `.json` file is stored as `.yaml`: the documents are read as YAML, and JSON is YAML.
    """
    if documents is None:
        yield location
        return
    if not documents:
        raise ApiError("expected at least one document", 400)
    with tempfile.TemporaryDirectory(prefix="attack-range-update-") as folder:
        for name, text in documents.items():
            base = Path(name.strip())
            if not name.strip() or base.name != name.strip() or base.name.startswith("."):
                raise ApiError(f"invalid document file name: {name!r}", 400)
            if base.suffix.lower() not in _DOCUMENT_SUFFIXES:
                raise ApiError(f"{name}: expected a .yaml, .yml, or .json file", 400)
            target = Path(folder) / (base.stem + ".yaml" if base.suffix.lower() == ".json" else base.name)
            if target.exists():
                raise ApiError(f"two documents would be written to {target.name}", 400)
            target.write_text(text)
        yield Path(folder)


def update_remove(range_id: UUID, files: list[str], terraform: str) -> tuple[dict[str, Any], int]:
    names = tuple(name.strip() for name in files)
    if any(not name for name in names):
        raise ApiError("expected config file names", 400)
    session = CommandSession(terraform)
    return _start_update(session, UpdateInputDto(range_id=range_id, files=names))


def _start_update(session: CommandSession, requested: UpdateInputDto) -> tuple[dict[str, Any], int]:
    """Store the document change, then apply it without holding the request."""
    use_case = session.container.update_factory()
    prepared = use_case.begin(requested)
    if prepared is None:
        return _provision(session)
    log_path = _start_range_command(session, prepared.record, "update", lambda: use_case.finish(prepared))
    return _accepted(prepared.record, log_path, "update")


def share(range_id: UUID, name: str, source: str, terraform: str) -> tuple[dict[str, Any], int]:
    """Start giving `name` a WireGuard peer, opening the perimeter to `source` when it needs it."""
    try:
        network = parse_source(source)
    except ShareError as error:
        raise ApiError(str(error), 400) from error
    session = CommandSession(terraform)
    return _start_share(session, ShareInputDto(range_id=range_id, name=name.strip(), source=network))


def unshare(range_id: UUID, name: str, keep_source: bool, terraform: str) -> tuple[dict[str, Any], int]:
    """Start revoking the share `name`."""
    session = CommandSession(terraform)
    return _start_share(session, UnshareInputDto(range_id=range_id, name=name.strip(), keep_source=keep_source))


def _start_share(session: CommandSession, requested: ShareRequest) -> tuple[dict[str, Any], int]:
    action = "share" if isinstance(requested, ShareInputDto) else "unshare"
    use_case = session.container.share_factory()
    prepared = use_case.begin(requested)
    if prepared is None:
        return _provision(session)
    log_path = _start_range_command(session, prepared.record, action, lambda: use_case.finish(prepared))
    return _accepted(prepared.record, log_path, action)


def reprovision(range_id: UUID, servers: list[str]) -> tuple[dict[str, Any], int]:
    """Start running the Ansible roles of `servers` again.

    A range behind a WireGuard gateway is refused with 409 while the tunnel is down, as
    `continue` is, instead of failing the range once the run starts.
    """
    names = tuple(dict.fromkeys(name.strip() for name in servers))
    if not names or any(not name for name in names):
        raise ApiError("expected server names", 400)
    session = CommandSession()
    try:
        record = session.container.range_store().get(range_id)
    except RangeNotFound as error:
        raise ApiError(str(error), 404) from error
    wireguard = record.outputs.get("wireguard")
    if isinstance(wireguard, dict) and wireguard.get("public_ip") and not _vpn_is_up(session, record):
        raise ApiError("WireGuard is not connected. Enable the tunnel, then provision again.", 409)
    use_case = session.container.reprovision_factory()
    prepared = use_case.begin(ReprovisionInputDto(range_id=range_id, servers=names))
    if prepared is None:
        return _provision(session)
    log_path = _start_range_command(session, prepared.record, "provision", lambda: use_case.finish(prepared))
    return _accepted(prepared.record, log_path, "provision")


_SIMULATABLE = frozenset({RangeState.BUILT, RangeState.BUILD_FAILED, RangeState.SIMULATION})

_SIMULATION_STATE = threading.Lock()
"""Guards a range's move into and out of `simulation`. Runs on several servers share the state."""


def _start_simulation(container: Container, range_id: UUID, requested: Any, log_id: str) -> dict[str, Any]:
    """Store the run as running and the range as `simulation`, unless it already is."""
    store = container.range_store()
    with _SIMULATION_STATE:
        record = store.get(range_id)
        if record.state not in _SIMULATABLE:
            raise ApiError(f"range {record.id} is {record.state}. Simulations run on a built range", 409)
        created = container.simulations().create(range_id, requested, log_id)
        if record.state is not RangeState.SIMULATION:
            store.update(record.transition(RangeState.SIMULATION))
        return created


def _end_simulation(container: Container, range_id: UUID) -> None:
    """Return the range to its state before `simulation` once none of its runs is running.

    A range that another command moved on meanwhile, such as a destroy, keeps its state.
    """
    store = container.range_store()
    with _SIMULATION_STATE:
        try:
            record = store.get(range_id)
        except RangeNotFound:
            return
        if record.state is not RangeState.SIMULATION:
            return
        if any(entry["status"] == "running" for entry in container.simulations().list(range_id)):
            return
        store.update(record.end_simulation())


def _end_finished_simulations(container: Container) -> None:
    """End `simulation` for ranges whose runs all stopped, for example when the API restarted."""
    for record in container.range_store().list():
        if record.state is RangeState.SIMULATION:
            _end_simulation(container, record.id)


def simulate(
    range_id: UUID,
    server: str,
    technique: str,
    guids: Optional[list[str]],
    repository: Optional[str],
    branch: Optional[str],
    input_args: Optional[dict[str, Any]],
) -> tuple[dict[str, Any], int]:
    """Start an Atomic Red Team run on one server of a built range.

    The range is `simulation` while any of its runs is running, then returns to the state it had
    before. The run writes a range log, and its record holds the results once the role has finished.
    """
    try:
        requested = parse_request(server, technique, guids, repository, branch, input_args)
    except SimulationError as error:
        raise ApiError(str(error), error.status) from error
    session = CommandSession()
    container = session.container
    try:
        record = container.range_store().get(range_id)
    except RangeNotFound as error:
        raise ApiError(str(error), 404) from error
    if record.state not in _SIMULATABLE:
        raise ApiError(f"range {record.id} is {record.state}. Simulations run on a built range", 409)
    try:
        cyber_range = container.range_documents().load(record.id, record.provider)
    except (CyberRangeError, OSError, ValueError) as error:
        raise ApiError(str(error), 400) from error
    cyber_range = dataclasses.replace(cyber_range, local_state=record.local_state, user_name=record.user_name)
    refusal = target_refusal(cyber_range, record.outputs, requested.server)
    if refusal is not None:
        raise ApiError(refusal, 400)
    wireguard = record.outputs.get("wireguard")
    if isinstance(wireguard, dict) and wireguard.get("public_ip") and not _vpn_is_up(session, record):
        raise ApiError("WireGuard is not connected. Enable the tunnel, then run the simulation again.", 409)
    try:
        cyber_range = resolve_server_references(cyber_range, record.outputs)
    except ProvisionerError as error:
        raise ApiError(str(error), 400) from error
    simulations = container.simulations()
    log_path = new_log(range_logs(container, record.id), "simulate")
    try:
        created = _start_simulation(container, record.id, requested, log_path.stem)
    except SimulationError as error:
        log_path.unlink(missing_ok=True)
        raise ApiError(str(error), error.status) from error
    except (ApiError, RangeNotFound):
        log_path.unlink(missing_ok=True)
        raise
    boundary = Captured()
    outputs = dict(record.outputs)

    def work() -> None:
        finished = simulations.run(cyber_range, outputs, created["id"])
        boundary.present(_SimulationOutcome(finished["status"] == "succeeded", finished["error"]))

    def run() -> None:
        try:
            run_logged(container, log_path, "simulate", f"{requested.label} on {requested.server}", work, boundary)
        except BaseException:
            return
        finally:
            _end_simulation(container, record.id)

    threading.Thread(target=run, name=f"simulate-{created['id']}", daemon=True).start()
    return created, 202


@dataclasses.dataclass(frozen=True)
class _SimulationOutcome:
    """What the simulation log closes with."""

    success: bool
    error: Optional[str]


def export_splunk_events(
    range_id: UUID,
    search: str,
    earliest_time: str,
    latest_time: str,
    max_results: int,
    server: Optional[str] = None,
) -> dict[str, Any]:
    """Run a search on the Splunk server of a built range and return the `_raw` value of each event."""
    session = CommandSession()
    container = session.container
    try:
        record = container.range_store().get(range_id)
    except RangeNotFound as error:
        raise ApiError(str(error), 404) from error
    if record.state not in _SIMULATABLE:
        raise ApiError(f"range {record.id} is {record.state}. Events are exported from a built range", 409)
    try:
        cyber_range = container.range_documents().load(record.id, record.provider)
    except (CyberRangeError, OSError, ValueError) as error:
        raise ApiError(str(error), 400) from error
    try:
        target = splunk_export.splunk_target(cyber_range, record.outputs, server)
    except splunk_export.SplunkExportError as error:
        raise ApiError(str(error), error.status) from error
    wireguard = record.outputs.get("wireguard")
    if isinstance(wireguard, dict) and wireguard.get("public_ip") and not _vpn_is_up(session, record):
        raise ApiError("WireGuard is not connected. Enable the tunnel, then export again.", 409)
    try:
        exported = splunk_export.export_raw_events(target, search, earliest_time, latest_time, max_results)
    except splunk_export.SplunkExportError as error:
        raise ApiError(str(error), error.status) from error
    return {
        "server": target.server,
        "splunk_host": target.host,
        "search": exported.search,
        "earliest_time": exported.earliest_time,
        "latest_time": exported.latest_time,
        "max_results": max_results,
        "event_count": len(exported.events),
        "truncated": len(exported.events) >= max_results,
        "events": exported.events,
    }


def atomic_index(repository: Optional[str], branch: Optional[str]) -> dict[str, Any]:
    """Every technique that has atomic tests in the chosen atomic-red-team repository."""
    try:
        owner, branch_name = atomics_source(repository, branch)
        return AtomicCatalog().index(owner, branch_name)
    except SimulationError as error:
        raise ApiError(str(error), error.status) from error


def atomic_technique(technique: str, repository: Optional[str], branch: Optional[str]) -> dict[str, Any]:
    """The technique's ATT&CK description and atomic tests, from the chosen atomic-red-team repository."""
    try:
        owner, branch_name = atomics_source(repository, branch)
        return AtomicCatalog().technique(technique, owner, branch_name)
    except SimulationError as error:
        raise ApiError(str(error), error.status) from error


def list_simulations(range_id: UUID) -> dict[str, Any]:
    session = CommandSession()
    try:
        session.container.range_store().get(range_id)
    except RangeNotFound as error:
        raise ApiError(str(error), 404) from error
    return {"simulations": session.container.simulations().list(range_id)}


def get_simulation(range_id: UUID, simulation_id: str) -> dict[str, Any]:
    session = CommandSession()
    try:
        session.container.range_store().get(range_id)
        return session.container.simulations().get(range_id, simulation_id)
    except RangeNotFound as error:
        raise ApiError(str(error), 404) from error
    except SimulationError as error:
        raise ApiError(str(error), error.status) from error


def destroy(range_id: UUID, terraform: str, force: bool = False) -> tuple[dict[str, Any], int]:
    """Store the range as destroying and remove its infrastructure in the background.

    `force` also destroys a range that is still building or destroying, and stops its running commands first.
    """
    session = CommandSession(terraform)
    use_case = session.container.destroy_factory()
    record = use_case.begin(DestroyInputDto(range_id=range_id, force=force))
    if record is None:
        return _provision(session)
    log_path = _start_range_command(session, record, "destroy", lambda: use_case.finish(record))
    return _accepted(record, log_path, "destroy")


def stop(range_id: UUID) -> tuple[dict[str, Any], int]:
    """Stop the command running for the range. It becomes build_failed or destroy_failed with the error `stopped`."""
    session = CommandSession()
    session.container.stop_factory().execute(StopInputDto(range_id=range_id))
    return _provision(session)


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
    """Start uploading a VHD in the background. Follow the returned log for progress."""
    if not path.is_file():
        raise ApiError(f"{path} is not a file on this machine.", 400)
    session = CommandSession()
    requested = UploadImageInputDto(
        path=path,
        region=region,
        user_name=session.user_name(),
        os_type=os_type,
        hyper_v_generation=generation,
    )
    container = session.container

    def work() -> None:
        container.upload_factory().execute(requested)
        _discard_staged_after_success(path, session.uploaded)

    log_path = _start_image_command(session, "upload", path.name, str(path), work, session.uploaded)
    return {"action": "upload", "path": str(path), "region": region, "log_id": log_path.stem}, 202


def _discard_staged_after_success(path: Path, boundary: Captured) -> None:
    """Remove a file received through `/images/uploads` once its image exists. A failure keeps it for a retry."""
    getter = getattr(boundary, "get_presented_value", None)
    presented = getter() if callable(getter) else getattr(boundary, "presented", None)
    if presented is None or not getattr(presented, "success", False):
        return
    home = AttackRangeHome()
    upload_id = staging.staged_upload_of(home, path)
    if upload_id is None:
        return
    try:
        staging.discard(home, upload_id)
    except (staging.StagingError, OSError):
        return


def start_staged(name: str, size: int, head_sha256: str, tail_sha256: str) -> dict[str, Any]:
    with _staging_errors():
        return staging.start_upload(AttackRangeHome(), staging.Fingerprint(name, size, head_sha256, tail_sha256))


def staged_status(upload_id: str) -> dict[str, Any]:
    with _staging_errors():
        return staging.upload_status(AttackRangeHome(), upload_id)


def staged_chunk(upload_id: str, offset: int) -> dict[str, Any]:
    from flask import request

    with _staging_errors():
        return staging.write_chunk(AttackRangeHome(), upload_id, offset, request.stream, request.content_length)


def discard_staged(upload_id: str) -> tuple[str, int]:
    with _staging_errors():
        staging.discard(AttackRangeHome(), upload_id)
    return "", 204


@contextmanager
def _staging_errors() -> Iterator[None]:
    try:
        yield
    except staging.StagingError as error:
        raise ApiError(str(error), error.status) from error


def delete_image(name: str) -> tuple[dict[str, Any], int]:
    """Start deleting an uploaded image in the background. The request is the confirmation."""
    session = CommandSession()
    container = session.container
    try:
        images = container.image_catalog().list()
    except ImageCatalogError as error:
        raise ApiError(str(error), 400) from error
    matches = [image for image in images if name in (image.name, image.image_id)]
    if not matches:
        raise ApiError(f"No uploaded image named {name}.", 404)
    log_path = _start_image_command(
        session, "delete", name, name,
        lambda: container.delete_image_factory().execute(DeleteUploadedImageInputDto(name=name)),
        session.deleted,
    )
    return {"action": "delete", "name": name, "log_id": log_path.stem}, 202


def _start_image_command(
    session: CommandSession,
    action: str,
    file_subject: str,
    subject: str,
    work: Callable[[], None],
    boundary: Captured,
) -> Path:
    container = session.container
    path = new_log(image_logs(container), action, file_subject)

    def run() -> None:
        try:
            run_logged(container, path, action, subject, work, boundary)
        except BaseException:
            return

    threading.Thread(target=run, name=f"image-{action}-{path.stem}", daemon=True).start()
    return path


def list_range_logs(range_id: UUID) -> dict[str, Any]:
    session = CommandSession()
    try:
        session.container.range_store().get(range_id)
    except RangeNotFound as error:
        raise ApiError(str(error), 404) from error
    return {"logs": [_log_info(info) for info in range_logs(session.container, range_id).list()]}


def read_range_log(range_id: UUID, log_id: str, offset: int) -> dict[str, Any]:
    return _read_log(range_logs(CommandSession().container, range_id), log_id, offset)


def list_image_logs() -> dict[str, Any]:
    return {"logs": [_log_info(info) for info in image_logs(CommandSession().container).list()]}


def read_image_log(log_id: str, offset: int) -> dict[str, Any]:
    return _read_log(image_logs(CommandSession().container), log_id, offset)


def _read_log(folder: LogFolder, log_id: str, offset: int) -> dict[str, Any]:
    try:
        chunk = folder.read(log_id, offset)
    except LogNotFound as error:
        raise ApiError(str(error), 404) from error
    return {
        "id": chunk.id,
        "text": chunk.text,
        "offset": chunk.offset,
        "size": chunk.size,
        "finished": chunk.finished,
        "status": chunk.status,
        "error": chunk.error,
    }


def _log_info(info: LogInfo) -> dict[str, Any]:
    return {
        "id": info.id,
        "action": info.action,
        "subject": info.subject,
        "started_at": info.started_at or None,
        "finished": info.finished,
        "status": info.status,
        "error": info.error,
        "size": info.size,
    }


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


def _template_summary(stored: StoredTemplate) -> dict[str, Any]:
    return {
        "name": stored.name,
        "provider": stored.provider,
        "network": stored.network,
        "info": stored.info.model_dump(mode="json") if stored.info else None,
    }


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
    detail["file_contents"] = _file_contents(got.files)
    detail["documents"] = _readable_documents(detail["file_contents"])
    detail["documents_error"] = got.documents_error
    detail["wireguard_config"] = _wireguard_config(got.record)
    detail["shares"] = [
        {
            "name": peer.name,
            "address": peer.address,
            "source": peer.source,
            "added_source": peer.added_source,
            "created_at": peer.created_at,
            "config": peer.config(),
        }
        for peer in got.shares
    ]
    detail["network"] = None
    detail["servers"] = []
    detail["managed_services"] = []
    detail["provisioning"] = _provisioning(got)
    detail["provisioning_error"] = got.provisioning_error
    if got.cyber_range is not None:
        detail["network"] = _network(got.cyber_range)
        detail["servers"] = _servers(got.cyber_range, got.record.outputs)
        detail["managed_services"] = _managed_services(got.cyber_range, got.record.outputs)
    return detail


def _provisioning(got: GetRangeOutputDto) -> list[dict[str, Any]]:
    """Each server that declares Ansible roles, with its last provisioning run.

    A server never provisioned since results are recorded is `never`. A server left `pending`
    or `running` by a run that is no longer building is `interrupted`.
    """
    assert got.record is not None
    building = got.record.state is RangeState.BUILDING
    published = got.record.outputs.get("servers")
    published = published if isinstance(published, dict) else {}
    declared: dict[str, list[str]] = {}
    if got.cyber_range is not None:
        for server in got.cyber_range.servers:
            roles = [step.role for step in server.spec.provisioning if isinstance(step, AnsibleStep)]
            if roles:
                declared[server.metadata.name] = roles
    names = list(declared) + [name for name in got.provisioning if name not in declared]
    views = []
    for name in names:
        entry = got.provisioning.get(name)
        address = published.get(name)
        can_provision = (
            name in declared
            and isinstance(address, dict)
            and isinstance(address.get("private_ip"), str)
            and bool(address.get("private_ip"))
        )
        if entry is None:
            views.append({
                "server": name,
                "status": "never",
                "started_at": None,
                "finished_at": None,
                "attempts": 0,
                "error": None,
                "roles": [{"role": role, "status": "not_run"} for role in declared.get(name, [])],
                "can_provision": can_provision,
            })
            continue
        status: str = entry.status
        error = entry.error
        if not building and status in ("pending", "running"):
            status = "interrupted"
            error = error or "the run ended before this server finished"
        views.append({
            "server": name,
            "status": status,
            "started_at": entry.started_at,
            "finished_at": entry.finished_at,
            "attempts": entry.attempts,
            "error": error,
            "roles": [
                {key: value for key, value in dataclasses.asdict(role).items() if value is not None}
                for role in entry.roles
            ],
            "can_provision": can_provision,
        })
    return views


def _network(cyber_range: CyberRange) -> dict[str, Any]:
    network = cyber_range.network
    cidrs = network.spec.segment_cidrs()
    return {
        "name": network.metadata.name,
        "cidr": str(network.spec.address_space.cidr),
        "perimeter": None
        if network.spec.perimeter is None
        else [str(source) for source in network.spec.perimeter.sources],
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
            "platform": "windows" if server.spec.access.winrm is not None else "linux",
            "interfaces": [
                f"{interface.name} {interface.segment} {interface.address}"
                for interface in server.spec.interfaces
            ],
            "services": [_service(service, entry, outputs) for service in server.spec.services],
        })
    return servers


def _managed_services(cyber_range: CyberRange, outputs: dict[str, Any]) -> list[dict[str, Any]]:
    """Cloud or SaaS services of the range, with the URL Terraform published for each."""
    published = outputs.get("services")
    services = []
    for service in cyber_range.services:
        entry = published.get(service.metadata.name) if isinstance(published, dict) else None
        entry = entry if isinstance(entry, dict) else {}
        binding = cyber_range.service_binding(service).spec
        url = entry.get("url")
        services.append({
            "name": service.metadata.name,
            "type": service.spec.type,
            "provider": binding.provider,
            "realize": binding.realize,
            "location": binding.location,
            "url": url if isinstance(url, str) and url else None,
        })
    return services


def _service(service: Service, entry: dict[str, Any], outputs: dict[str, Any]) -> dict[str, Any]:
    """A declared service with its URL once the build has recorded the server's addresses."""
    public, private = entry.get("public_ip"), entry.get("private_ip")
    if service.host is not None:
        try:
            host = str(resolve(service.host, reference_lookup(outputs)))
        except UnresolvedReference:
            host = None
    elif service.address == "public":
        host = public
    elif service.address == "private":
        host = private
    else:
        host = public or private
    host = host if isinstance(host, str) and host else None
    port = service.port or DEFAULT_PORTS[service.scheme]
    url = None
    if host is not None:
        suffix = "" if port == DEFAULT_PORTS[service.scheme] else f":{port}"
        url = f"{service.scheme}://{host}{suffix}{service.path}"
    return {
        "name": service.name,
        "scheme": service.scheme,
        "port": port,
        "host": host,
        "url": url,
        "username": service.username,
        "password": service.password,
    }


def _files(paths: tuple[Path, ...]) -> list[str]:
    if not paths:
        return []
    root = Path(os.path.commonpath([path.parent for path in paths]))
    return [str(path.relative_to(root)) for path in paths]


_MAX_FILE_BYTES = 512 * 1024


def _file_contents(paths: tuple[Path, ...]) -> dict[str, str]:
    """Text of each config file, keyed by the same relative name `_files` gives it.

    A file that cannot be read as text, or is larger than 512 KiB, is left out.
    """
    contents: dict[str, str] = {}
    for name, path in zip(_files(paths), paths):
        try:
            if path.stat().st_size > _MAX_FILE_BYTES:
                continue
            contents[name] = path.read_text()
        except (OSError, UnicodeDecodeError):
            continue
    return contents


def _readable_documents(contents: dict[str, str]) -> list[dict[str, Any]]:
    """The YAML documents among the range's config files, for the diagram.

    Unlike `_documents_from_files`, this never fails: a file that does not parse is
    left out, so a range whose documents are broken still shows what can be read.
    """
    documents: list[dict[str, Any]] = []
    for name, text in contents.items():
        if not name.lower().endswith(_DOCUMENT_SUFFIXES):
            continue
        try:
            loaded = [item for item in yaml.safe_load_all(text) if item is not None]
        except yaml.YAMLError:
            continue
        for value in loaded:
            for item in value if isinstance(value, list) else [value]:
                if isinstance(item, dict):
                    documents.append(item)
    return documents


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
