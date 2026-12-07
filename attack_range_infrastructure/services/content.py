"""Builds the deployable files of a managed service from the range's `content/` folder."""

import io
import re
import zipfile
from pathlib import Path
from typing import Any

from attack_range.application.provisioner import ProvisionerError
from attack_range.domain.entities import ManagedService
from attack_range_infrastructure.storage.file_cyber_range_repository import content_dir

_PLACEHOLDER = re.compile(r"\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\}")


def render_text(text: str, variables: dict[str, Any], where: str) -> str:
    """Replace `{{ name }}` with `variables[name]`. A name without a value is an error."""

    def replace(match: re.Match[str]) -> str:
        name = match[1]
        if name not in variables:
            raise ProvisionerError(f"{where} uses {{{{ {name} }}}}, which is not in render vars")
        return str(variables[name])

    return _PLACEHOLDER.sub(replace, text)


def service_files(documents: Path, service: ManagedService, variables: dict[str, Any]) -> dict[str, bytes]:
    """Files of the service, keyed by POSIX path, with the render files templated."""
    root = content_dir(documents) / service.spec.source.path
    if not root.is_dir():
        raise ProvisionerError(f"managed service '{service.metadata.name}' content folder {root} is missing")
    rendered = set(service.spec.render.files) if service.spec.render is not None else set()
    files: dict[str, bytes] = {}
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        name = path.relative_to(root).as_posix()
        data = path.read_bytes()
        if name in rendered:
            data = render_text(data.decode("utf-8"), variables, f"{service.metadata.name}/{name}").encode("utf-8")
        files[name] = data
    missing = sorted(rendered - files.keys())
    if missing:
        raise ProvisionerError(f"managed service '{service.metadata.name}' has no render file '{missing[0]}'")
    if not files:
        raise ProvisionerError(f"managed service '{service.metadata.name}' content folder is empty")
    return files


def zip_files(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return buffer.getvalue()
