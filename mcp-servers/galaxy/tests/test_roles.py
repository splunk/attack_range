"""Offline unit tests for standalone (legacy v1) role support."""

import io
import tarfile

import pytest

from galaxy_mcp import analysis
from galaxy_mcp.client import (
    GalaxyError,
    latest_version,
    parse_role_name,
    resolve_role_archive,
    role_files_from_archive,
    role_summary,
)

ITEM = {
    "id": 7,
    "name": "docker",
    "description": "Docker for Linux.",
    "download_count": 1000,
    "github_user": "geerlingguy",
    "github_repo": "ansible-role-docker",
    "github_branch": "master",
    "commit": "5daab4951234567890abcdef1234567890abcdef",
    "modified": "2026-01-01T00:00:00Z",
    "summary_fields": {
        "namespace": {"name": "geerlingguy"},
        "tags": ["docker"],
        "dependencies": [],
        "versions": [
            {"name": "7.4.1", "release_date": "2024-01-01T00:00:00Z"},
            {"name": "8.0.1", "release_date": "2026-01-01T00:00:00Z"},
        ],
    },
}

VERSIONS = [
    {"name": "10.0.0", "commit_date": "2026-05-01T00:00:00Z",
     "download_url": "https://github.com/geerlingguy/ansible-role-docker/archive/10.0.0.tar.gz"},
    {"name": "9.0.0", "commit_date": "2025-05-01T00:00:00Z", "download_url": "https://evil.example/x.tar.gz"},
]


def _archive(files: dict[str, bytes], top: str = "ansible-role-docker-1.0.0") -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for path, data in files.items():
            info = tarfile.TarInfo(f"{top}/{path}")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def test_parse_role_name():
    assert parse_role_name("geerlingguy.docker") == ("geerlingguy", "docker")
    assert parse_role_name("infOpen.mysql-server") == ("infOpen", "mysql-server")
    for bad in ("docker", "community.docker.docker_container", "a/b.c", "a.b c"):
        with pytest.raises(GalaxyError):
            parse_role_name(bad)


def test_role_summary():
    summary = role_summary(ITEM)
    assert summary["role"] == "geerlingguy.docker"
    assert summary["latest_version"] == "8.0.1"  # newest by date, not list order
    assert summary["repository"] == "https://github.com/geerlingguy/ansible-role-docker"


def test_latest_version_uses_date_not_string_order():
    assert latest_version(VERSIONS)["name"] == "10.0.0"
    assert latest_version([]) is None


def test_resolve_role_archive():
    assert resolve_role_archive(ITEM, VERSIONS, None) == (
        "10.0.0", "10.0.0", "https://github.com/geerlingguy/ansible-role-docker/archive/10.0.0.tar.gz"
    )
    # a non-GitHub download_url is never used; the archive URL is rebuilt from the repository
    assert resolve_role_archive(ITEM, VERSIONS, "9.0.0")[2] == (
        "https://github.com/geerlingguy/ansible-role-docker/archive/9.0.0.tar.gz"
    )
    with pytest.raises(GalaxyError, match="not found"):
        resolve_role_archive(ITEM, VERSIONS, "1.2.3")


def test_resolve_role_archive_without_releases_uses_commit():
    label, ref, url = resolve_role_archive(ITEM, [], None)
    assert label == "master@5daab4951234"
    assert ref is None
    assert url.endswith(f"/archive/{ITEM['commit']}.tar.gz")


def test_resolve_role_archive_rejects_odd_repository():
    with pytest.raises(GalaxyError):
        resolve_role_archive(dict(ITEM, github_repo="../../x"), VERSIONS, None)


def test_role_files_from_archive_feeds_role_spec():
    content = _archive({
        "README.md": b"# docker\n",
        "meta/main.yml": b"galaxy_info:\n  description: Docker\n  platforms:\n    - name: Ubuntu\n",
        "meta/argument_specs.yml": (
            b"argument_specs:\n  main:\n    options:\n"
            b"      docker_edition: {type: str, description: Edition}\n"
        ),
        "defaults/main.yml": b"docker_edition: ce\ndocker_extra: 1\n",
        "tasks/main.yml": b"- ansible.builtin.set_fact:\n    docker_ready: true\n",
        "molecule/default/converge.yml": b"- hosts: all\n",
    })
    files = role_files_from_archive(content, "docker")
    assert "roles/docker/tasks/main.yml" in files
    assert not any("molecule" in p for p in files)

    spec = analysis.role_spec("", "1.0.0", "docker", files, None)
    assert spec["platforms"] == [{"name": "Ubuntu"}]
    assert spec["entry_points"]["main"]["inputs"]["docker_edition"]["type"] == "str"
    assert spec["undocumented_defaults"] == ["docker_extra"]
    assert spec["outputs"]["facts_set"] == ["docker_ready"]
    assert analysis.role_quality("docker", files)["grade"] in "ABCDF"


def test_role_files_from_archive_rejects_non_roles():
    with pytest.raises(GalaxyError):
        role_files_from_archive(_archive({"README.md": b"x"}), "docker")
    with pytest.raises(GalaxyError):
        role_files_from_archive(b"not a tarball", "docker")
