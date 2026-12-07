"""Named range templates stored as YAML so build can load them."""

import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from attack_range.application.cyber_range import CyberRangeError, Document
from attack_range.domain.entities import parse_document

from .file_cyber_range_repository import USER_DATA_DIR, FileCyberRangeRepository
from .home import AttackRangeHome

_NAME = re.compile(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$")
_SEGMENT = re.compile(r"^[a-z0-9][a-z0-9_-]{0,62}$")
_FILE_NAME = re.compile(r"^[^/\\]+\.[^/\\.]+$")
_NAME_RULE = (
    "Use 1 to 63 characters: a lowercase letter or digit, then lowercase letters, digits, or hyphens."
)
_KIND = {
    "Network": "network",
    "NetworkBinding": "network-binding",
    "Server": "server",
    "ServerBinding": "server-binding",
    "ManagedService": "managed-service",
    "ManagedServiceBinding": "managed-service-binding",
}


class TemplateExists(Exception):
    """Raised when a template name is already stored."""


class TemplateNotFound(LookupError):
    """Raised when no template is stored under a name."""


class TemplateError(ValueError):
    """Raised when a template name, file, or document set cannot be stored."""


@dataclass(frozen=True)
class StoredTemplate:
    """A template the catalog can build from."""

    name: str
    provider: str
    network: str
    documents: tuple[dict, ...]
    files: dict[str, str]
    document_files: dict[str, str] = field(default_factory=dict)
    """The config files as written in the template folder, keyed by file name."""


class FileTemplateCatalog:
    """Templates saved in the home folder, plus the templates shipped with attack range.

    A saved template is `templates/<name>/` in the home folder. A shipped template is
    `templates/<provider>/<name>/` in the repository and is named `provider/name`.
    Each document is one YAML file. Bootstrap files live under `user-data/`.
    `$USER$` and `$PASSWORD$` stay in those files and are replaced when a range is loaded.
    """

    def __init__(self, home: AttackRangeHome) -> None:
        self._home = home

    def create(self, name: str, documents: list[object], files: dict[str, str]) -> StoredTemplate:
        """Validate a template and store it. An existing name is left unchanged."""
        checked = _template_name(name)
        _file_names(files)
        destination = self._home.templates_dir / checked
        if destination.exists():
            raise TemplateExists(f"template {checked} already exists")
        parsed = _parse(documents)
        self._home.templates_dir.mkdir(parents=True, exist_ok=True)
        staging = self._home.templates_dir / f".{checked}.writing"
        if staging.exists():
            shutil.rmtree(staging)
        try:
            _write(staging, parsed, files)
            cyber_range = FileCyberRangeRepository(self._home).load(staging)
        except (CyberRangeError, OSError, ValueError) as error:
            shutil.rmtree(staging, ignore_errors=True)
            raise TemplateError(_without_location(error, staging)) from error
        try:
            staging.rename(destination)
        except OSError as error:
            shutil.rmtree(staging, ignore_errors=True)
            if destination.exists():
                raise TemplateExists(f"template {checked} already exists") from error
            raise TemplateError(str(error)) from error
        return self._stored(checked, cyber_range.provider, cyber_range.name, destination)

    def list(self) -> list[StoredTemplate]:
        """Return the shipped templates and the templates saved in the home folder, by name."""
        found = dict(_bundled_templates())
        root = self._home.templates_dir
        if root.is_dir():
            for path in sorted(root.iterdir()):
                if path.is_dir() and not path.name.startswith("."):
                    found[path.name] = path
        return [self._read(name, path) for name, path in sorted(found.items())]

    def get(self, name: str) -> StoredTemplate:
        """Return one template, including its documents and bootstrap files."""
        directory = self.directory(name)
        return self._read(_public_name(directory), directory)

    def directory(self, name: str) -> Path:
        """The folder build loads for `name`."""
        if "/" in name:
            found = _find_bundled(name)
            if found is None:
                raise TemplateNotFound(f"no template named {name}")
            return found
        if _NAME.fullmatch(name):
            saved = self._home.templates_dir / name
            if saved.is_dir():
                return saved
        found = _find_bundled(name)
        if found is not None:
            return found
        if _SEGMENT.fullmatch(name):
            raise TemplateNotFound(f"no template named {name}")
        raise TemplateError(_NAME_RULE)

    def _read(self, name: str, directory: Path) -> StoredTemplate:
        try:
            cyber_range = FileCyberRangeRepository(self._home).load(directory)
        except CyberRangeError as error:
            raise TemplateError(_without_location(error, directory)) from error
        repository = FileCyberRangeRepository()
        documents = tuple(
            document.model_dump(mode="json", by_alias=True, exclude_none=True)
            for document in repository.documents(directory)
        )
        return StoredTemplate(
            name, cyber_range.provider, cyber_range.name, documents, _files(directory), _document_files(directory)
        )

    def _stored(self, name: str, provider: str, network: str, directory: Path) -> StoredTemplate:
        repository = FileCyberRangeRepository()
        documents = tuple(
            document.model_dump(mode="json", by_alias=True, exclude_none=True)
            for document in repository.documents(directory)
        )
        return StoredTemplate(name, provider, network, documents, _files(directory), _document_files(directory))


def _bundled_root() -> Path:
    """The `templates/` directory shipped next to this project."""
    return Path(__file__).resolve().parents[2] / "templates"


def _bundled_templates() -> list[tuple[str, Path]]:
    root = _bundled_root()
    if not root.is_dir():
        return []
    found: list[tuple[str, Path]] = []
    for provider in sorted(path for path in root.iterdir() if path.is_dir() and not path.name.startswith(".")):
        for template in sorted(path for path in provider.iterdir() if path.is_dir() and not path.name.startswith(".")):
            if any(path.suffix in {".yaml", ".yml"} and path.is_file() for path in template.iterdir()):
                found.append((f"{provider.name}/{template.name}", template))
    return found


def _find_bundled(name: str) -> Path | None:
    """The shipped template for `provider/name`, or the only template with that folder name."""
    parts = Path(name).parts
    if not parts or any(part in {".", ".."} or not _SEGMENT.fullmatch(part) for part in parts):
        raise TemplateError(_NAME_RULE)
    root = _bundled_root()
    if len(parts) == 2:
        candidate = root.joinpath(*parts)
        if candidate.is_dir() and candidate.resolve().is_relative_to(root.resolve()):
            return candidate
        return None
    if len(parts) != 1:
        raise TemplateError("Use a template name, or provider/name for a shipped template.")
    matches = [path for label, path in _bundled_templates() if path.name == parts[0]]
    if len(matches) > 1:
        choices = " or ".join(
            f"{path.parent.name}/{path.name}" for path in sorted(matches, key=lambda item: item.parent.name)
        )
        raise TemplateError(f"template {parts[0]} matches {choices}.")
    if len(matches) == 1:
        return matches[0]
    return None


def _public_name(directory: Path) -> str:
    root = _bundled_root()
    resolved = directory.resolve()
    if root.is_dir() and resolved.is_relative_to(root.resolve()):
        return f"{resolved.parent.name}/{resolved.name}"
    return directory.name


def _template_name(name: str) -> str:
    if _NAME.fullmatch(name):
        return name
    raise TemplateError(_NAME_RULE)


def _file_names(files: dict[str, str]) -> None:
    for name in files:
        if not _FILE_NAME.fullmatch(name):
            raise TemplateError(f"{name} is not a user-data file name. Use one file name with an extension.")


def _parse(documents: list[object]) -> list[Document]:
    parsed: list[Document] = []
    names: list[str] = []
    for data in documents:
        try:
            document = parse_document(data)
        except ValueError as error:
            raise TemplateError(str(error)) from error
        filename = _filename(document)
        if filename in names:
            raise TemplateError(f"two documents would be stored as {filename}")
        names.append(filename)
        parsed.append(document)
    if not parsed:
        raise TemplateError("a template needs at least one document")
    return parsed


def _write(directory: Path, documents: list[Document], files: dict[str, str]) -> None:
    directory.mkdir()
    for document in documents:
        content = yaml.safe_dump(
            document.model_dump(mode="json", by_alias=True, exclude_none=True),
            sort_keys=False,
        )
        (directory / _filename(document)).write_text(content)
    if not files:
        return
    user_data = directory / USER_DATA_DIR
    user_data.mkdir()
    for name, text in files.items():
        (user_data / name).write_text(text)


def _document_files(directory: Path) -> dict[str, str]:
    return {
        path.name: path.read_text()
        for path in sorted(directory.iterdir())
        if path.is_file() and path.suffix.lower() in (".yaml", ".yml", ".json")
    }


def _files(directory: Path) -> dict[str, str]:
    user_data = directory / USER_DATA_DIR
    if not user_data.is_dir():
        return {}
    return {path.name: path.read_text() for path in sorted(user_data.iterdir()) if path.is_file()}


def _filename(document: Document) -> str:
    return f"{document.metadata.name}.{_KIND[document.kind]}.yaml"


def _without_location(error: BaseException, directory: Path) -> str:
    message = str(error)
    prefix = f"{directory}: "
    if message.startswith(prefix):
        return message[len(prefix):]
    return message
