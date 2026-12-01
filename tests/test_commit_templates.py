import subprocess
from pathlib import Path

import pytest

from attack_range.commit_templates import CommitTemplateError, replace_scalar, stage_replacements

TEMPLATE = """\
apiVersion: v0.1
kind: ServerBinding
spec:
  azure:
    size: Standard_D3_v2
    imageId: /subscriptions/real/images/ftd
    osDisk:
      sizeGiB: 127
"""


def test_replace_scalar_keeps_the_rest_of_the_template() -> None:
    updated = replace_scalar(TEMPLATE, ("spec", "azure", "imageId"), "placeholder", "ftd.yaml")

    assert "imageId: placeholder\n" in updated
    assert "size: Standard_D3_v2" in updated
    assert "sizeGiB: 127" in updated
    assert "/subscriptions/real" not in updated


def test_replace_scalar_reports_a_missing_field() -> None:
    with pytest.raises(CommitTemplateError, match="has no spec.azure.missing"):
        replace_scalar(TEMPLATE, ("spec", "azure", "missing"), "value", "ftd.yaml")


def test_stage_replacements_changes_the_index_and_keeps_the_working_copy(tmp_path: Path) -> None:
    template = tmp_path / "templates" / "ftd.yaml"
    template.parent.mkdir()
    template.write_text(TEMPLATE)
    (tmp_path / "commit-replacements.yaml").write_text(
        "files:\n"
        "  - path: templates/ftd.yaml\n"
        "    set:\n"
        "      spec.azure.imageId: placeholder\n"
    )
    _git(tmp_path, ["git", "init"])
    _git(tmp_path, ["git", "add", "templates/ftd.yaml"])

    assert stage_replacements(tmp_path) == ["templates/ftd.yaml"]

    assert template.read_text() == TEMPLATE
    staged = _git(tmp_path, ["git", "show", ":templates/ftd.yaml"])
    assert "imageId: placeholder" in staged
    assert "/subscriptions/real" not in staged


def _git(root: Path, command: list[str]) -> str:
    completed = subprocess.run(command, cwd=root, capture_output=True, text=True, check=False)
    assert completed.returncode == 0, completed.stderr
    return completed.stdout
