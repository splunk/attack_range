"""Every template folder has a template.yaml with a display name, description, id, and date."""

from pathlib import Path

import pytest
import yaml

from attack_range_infrastructure.storage import FileCyberRangeRepository, TemplateInfo
from attack_range_infrastructure.storage.file_cyber_range_repository import TEMPLATE_INFO_FILE, document_files
from attack_range_infrastructure.storage.templates import TemplateError, read_info

TEMPLATES = Path(__file__).resolve().parents[1] / "templates"
BUNDLED = sorted(path for path in TEMPLATES.glob("*/*") if path.is_dir())


def _info(directory: Path) -> TemplateInfo:
    info = read_info(directory)
    assert info is not None, f"{directory} has no {TEMPLATE_INFO_FILE}"
    return info


@pytest.mark.parametrize("directory", BUNDLED, ids=lambda path: f"{path.parent.name}/{path.name}")
def test_bundled_template_has_info(directory: Path) -> None:
    info = _info(directory)
    assert info.name.strip()
    assert info.description.strip()
    keys = set(yaml.safe_load((directory / TEMPLATE_INFO_FILE).read_text()))
    assert {"name", "description", "id", "date"} <= keys <= {"name", "description", "references", "id", "date"}


@pytest.mark.parametrize(
    "directory",
    [path for path in BUNDLED if "dfir_lab" in path.name],
    ids=lambda path: f"{path.parent.name}/{path.name}",
)
def test_dfir_labs_reference_their_report(directory: Path) -> None:
    assert any(link.startswith("https://thedfirreport.com/") for link in _info(directory).references)


def test_references_must_be_links(tmp_path: Path) -> None:
    (tmp_path / TEMPLATE_INFO_FILE).write_text(
        "name: x\nreferences: [not a link]\nid: 5f5e6566-7c22-47ee-8412-b269fb99ab6f\ndate: 2026-01-01\n"
    )
    with pytest.raises(TemplateError, match="template.yaml: references"):
        read_info(tmp_path)


def test_bundled_template_ids_are_unique() -> None:
    ids = [_info(directory).id for directory in BUNDLED]
    assert len(ids) == len(set(ids))


def test_info_file_is_not_a_document(tmp_path: Path) -> None:
    source = TEMPLATES / "aws" / "ar_aws_splunk_minimal"
    assert (source / TEMPLATE_INFO_FILE) not in document_files(source)
    assert all(document.kind != "TemplateInfo" for document in FileCyberRangeRepository().documents(source))


def test_invalid_info_is_reported(tmp_path: Path) -> None:
    (tmp_path / TEMPLATE_INFO_FILE).write_text("name: x\nid: not-a-uuid\ndate: 2026-01-01\nextra: 1\n")
    with pytest.raises(TemplateError, match="template.yaml: id"):
        read_info(tmp_path)


def test_missing_info_is_none(tmp_path: Path) -> None:
    assert read_info(tmp_path) is None
