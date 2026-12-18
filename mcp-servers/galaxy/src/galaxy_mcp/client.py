"""Thin async client for the Ansible Galaxy API.

Collections come from the v3 (galaxy_ng / pulp_ansible) API. Standalone roles, the
`namespace.role` kind that `ansible-galaxy install` installs, come from the legacy v1 API,
and their files from the GitHub archive of the release, as `ansible-galaxy` reads them.
"""

from __future__ import annotations

import io
import os
import re
import tarfile
from typing import Any

import httpx
import yaml

DEFAULT_BASE_URL = "https://galaxy.ansible.com"
API_ROOT = "/api/v3/plugin/ansible"
INDEX = f"{API_ROOT}/content/published/collections/index"
LEGACY_ROLES = "/api/v1/roles/"
GITHUB = "https://github.com"
ROLE_ORDER = {"downloads": "-download_count", "name": "name", "updated": "-modified"}

# Guard rails for tarball inspection (role specs live only in the artifact).
MAX_ARTIFACT_BYTES = int(os.environ.get("GALAXY_MCP_MAX_ARTIFACT_BYTES", 100 * 1024 * 1024))
MAX_MEMBER_BYTES = 2 * 1024 * 1024

_NAME_RE = re.compile(r"^[a-z0-9_]+$", re.IGNORECASE)
_VERSION_RE = re.compile(r"^[0-9A-Za-z.+\-]+$")
_ROLE_PART_RE = re.compile(r"^[A-Za-z0-9_-]+$")
_GITHUB_PART_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
_ARCHIVE_HOSTS = ("https://github.com/", "https://codeload.github.com/")


class GalaxyError(Exception):
    """Raised for user-facing Galaxy lookup failures."""


def parse_fqcn(collection: str) -> tuple[str, str]:
    """Split 'namespace.name' and validate both parts."""
    parts = collection.strip().split(".")
    if len(parts) != 2 or not all(_NAME_RE.match(p) for p in parts):
        raise GalaxyError(
            f"Invalid collection name {collection!r}; expected 'namespace.name' (e.g. community.docker)."
        )
    return parts[0], parts[1]


def parse_role_name(role: str) -> tuple[str, str]:
    """Split a standalone role name 'namespace.role' and validate both parts."""
    parts = role.strip().split(".")
    if len(parts) != 2 or not all(_ROLE_PART_RE.match(p) for p in parts):
        raise GalaxyError(
            f"Invalid role name {role!r}; expected 'namespace.role' (e.g. geerlingguy.docker). "
            "For a role inside a collection, use get_role_spec."
        )
    return parts[0], parts[1]


def _check_version(version: str) -> str:
    if not _VERSION_RE.match(version):
        raise GalaxyError(f"Invalid version {version!r}.")
    return version


class GalaxyClient:
    def __init__(self, base_url: str | None = None, timeout: float = 30.0) -> None:
        self.base_url = (base_url or os.environ.get("GALAXY_URL") or DEFAULT_BASE_URL).rstrip("/")
        self._http = httpx.AsyncClient(
            base_url=self.base_url,
            timeout=timeout,
            follow_redirects=True,
            headers={"Accept": "application/json", "User-Agent": "galaxy-mcp/0.1"},
        )
        self._cache: dict[str, Any] = {}

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _get_json(
        self, path: str, params: dict[str, Any] | list[tuple[str, Any]] | None = None
    ) -> Any:
        pairs = list(params.items()) if isinstance(params, dict) else list(params or [])
        key = path + "?" + "&".join(f"{k}={v}" for k, v in sorted(pairs, key=str))
        if key in self._cache:
            return self._cache[key]
        try:
            resp = await self._http.get(path, params=params)
        except httpx.HTTPError as exc:
            raise GalaxyError(f"Error contacting Galaxy: {exc}") from exc
        if resp.status_code == 404:
            raise GalaxyError(f"Not found on Galaxy: {path}")
        if resp.status_code >= 400:
            raise GalaxyError(f"Galaxy returned HTTP {resp.status_code} for {path}")
        data = resp.json()
        self._cache[key] = data
        return data

    # ------------------------------------------------------------------ search
    async def search_collections(
        self,
        keywords: str,
        namespace: str | None = None,
        limit: int = 20,
        offset: int = 0,
        include_deprecated: bool = False,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {
            "keywords": keywords,
            "is_highest": "true",
            "limit": max(1, min(limit, 100)),
            "offset": max(0, offset),
        }
        if namespace:
            params["namespace"] = namespace
        if not include_deprecated:
            params["is_deprecated"] = "false"
        data = await self._get_json(f"{API_ROOT}/search/collection-versions/", params)
        results = []
        for item in data.get("data", []):
            cv = item.get("collection_version", {})
            results.append(
                {
                    "fqcn": f"{cv.get('namespace')}.{cv.get('name')}",
                    "version": cv.get("version"),
                    "description": cv.get("description"),
                    "tags": [t.get("name") for t in cv.get("tags") or []],
                    "content_counts": cv.get("content_counts") or {},
                    "requires_ansible": cv.get("requires_ansible"),
                    "deprecated": item.get("is_deprecated", False),
                    "signed": item.get("is_signed", False),
                }
            )
        return {"total": data.get("meta", {}).get("count", len(results)), "offset": offset, "results": results}

    async def search_roles(
        self,
        keywords: str,
        namespace: str | None = None,
        limit: int = 20,
        page: int = 1,
        order_by: str = "downloads",
    ) -> dict[str, Any]:
        """Search standalone roles. Each word of `keywords` must match (name, description or tags)."""
        if order_by not in ROLE_ORDER:
            raise GalaxyError(f"order_by must be one of {', '.join(ROLE_ORDER)}.")
        if namespace is not None and not _ROLE_PART_RE.match(namespace):
            raise GalaxyError(f"Invalid namespace {namespace!r}.")
        limit = max(1, min(limit, 100))
        page = max(1, page)
        params: list[tuple[str, Any]] = [("keywords", word) for word in keywords.split()]
        if namespace:
            params.append(("namespace", namespace))
        params += [("order_by", ROLE_ORDER[order_by]), ("page_size", limit), ("page", page)]
        data = await self._get_json(LEGACY_ROLES, params)
        results = [role_summary(item) for item in data.get("results", [])]
        return {
            "total": data.get("count", len(results)),
            "page": page,
            "has_more": bool(data.get("next")),
            "results": results,
        }

    async def get_role(self, namespace: str, name: str) -> dict[str, Any]:
        data = await self._get_json(LEGACY_ROLES, {"namespace": namespace, "name": name})
        for item in data.get("results", []):
            ns = ((item.get("summary_fields") or {}).get("namespace") or {}).get("name")
            if (ns or "").lower() == namespace.lower() and (item.get("name") or "").lower() == name.lower():
                return item
        raise GalaxyError(f"Standalone role {namespace}.{name} not found on Galaxy.")

    async def get_role_versions(self, role_id: int) -> list[dict[str, Any]]:
        versions: list[dict[str, Any]] = []
        for page in range(1, 11):  # at most 1000 versions
            data = await self._get_json(f"{LEGACY_ROLES}{int(role_id)}/versions/", {"page_size": 100, "page": page})
            versions += data.get("results", [])
            if not data.get("next"):
                break
        return versions

    async def get_role_archive_files(self, url: str, role: str) -> dict[str, bytes]:
        """Return a standalone role's documentation files, keyed as roles/<role>/<path>.

        Only GitHub archives are fetched, and the archive is read in memory only.
        """
        if not url.startswith(_ARCHIVE_HOSTS):
            raise GalaxyError(f"Refusing to download role archive from {url!r}; only GitHub archives are read.")
        key = f"role-archive:{url}"
        if key in self._cache:
            return self._cache[key]
        try:
            async with self._http.stream("GET", url, headers={"Accept": "*/*"}) as resp:
                resp.raise_for_status()
                chunks, size = [], 0
                async for chunk in resp.aiter_bytes():
                    size += len(chunk)
                    if size > MAX_ARTIFACT_BYTES:
                        raise GalaxyError(f"Role archive is larger than the {MAX_ARTIFACT_BYTES}-byte limit.")
                    chunks.append(chunk)
        except httpx.HTTPError as exc:
            raise GalaxyError(f"Could not download role archive: {exc}") from exc
        files = role_files_from_archive(b"".join(chunks), role)
        self._cache[key] = files
        return files

    # -------------------------------------------------------------- collection
    async def resolve_version(self, namespace: str, name: str, version: str | None) -> str:
        if version:
            return _check_version(version)
        data = await self._get_json(f"{INDEX}/{namespace}/{name}/")
        hv = (data.get("highest_version") or {}).get("version")
        if not hv:
            raise GalaxyError(f"No published versions for {namespace}.{name}.")
        return hv

    async def get_collection(self, namespace: str, name: str) -> dict[str, Any]:
        return await self._get_json(f"{INDEX}/{namespace}/{name}/")

    async def get_version(self, namespace: str, name: str, version: str) -> dict[str, Any]:
        return await self._get_json(f"{INDEX}/{namespace}/{name}/versions/{version}/")

    async def get_docs_blob(self, namespace: str, name: str, version: str) -> dict[str, Any]:
        data = await self._get_json(f"{INDEX}/{namespace}/{name}/versions/{version}/docs-blob/")
        return data.get("docs_blob") or {}

    # ---------------------------------------------------------------- artifact
    async def get_artifact_files(self, namespace: str, name: str, version: str) -> dict[str, bytes]:
        """Return small text files under roles/ and the top level from the collection tarball.

        Files are read in memory only (never extracted to disk).
        """
        key = f"artifact:{namespace}.{name}:{version}"
        if key in self._cache:
            return self._cache[key]
        meta = await self.get_version(namespace, name, version)
        url = meta.get("download_url")
        size = (meta.get("artifact") or {}).get("size") or 0
        if not url:
            raise GalaxyError("Galaxy did not return a download URL for this collection.")
        if size > MAX_ARTIFACT_BYTES:
            raise GalaxyError(f"Collection artifact is {size} bytes, above the {MAX_ARTIFACT_BYTES}-byte limit.")
        try:
            resp = await self._http.get(url, headers={"Accept": "*/*"})
            resp.raise_for_status()
        except httpx.HTTPError as exc:
            raise GalaxyError(f"Could not download collection artifact: {exc}") from exc
        if len(resp.content) > MAX_ARTIFACT_BYTES:
            raise GalaxyError("Collection artifact exceeds size limit.")

        files: dict[str, bytes] = {}
        with tarfile.open(fileobj=io.BytesIO(resp.content), mode="r:gz") as tar:
            for member in tar:
                if not member.isfile() or member.size > MAX_MEMBER_BYTES:
                    continue
                path = member.name.lstrip("./")
                if ".." in path.split("/"):
                    continue
                wanted = (path.startswith("roles/") and _is_role_doc_file(path)) or path in (
                    "README.md",
                    "README.rst",
                    "meta/runtime.yml",
                    "CHANGELOG.rst",
                    "CHANGELOG.md",
                )
                if wanted:
                    fh = tar.extractfile(member)
                    if fh is not None:
                        files[path] = fh.read()
        self._cache[key] = files
        return files


def _is_role_doc_file(path: str) -> bool:
    parts = path.split("/")
    if len(parts) < 3:
        return False
    rel = "/".join(parts[2:])
    return rel in {
        "README.md",
        "README.rst",
        "meta/main.yml",
        "meta/main.yaml",
        "meta/argument_specs.yml",
        "meta/argument_specs.yaml",
        "defaults/main.yml",
        "defaults/main.yaml",
    } or (rel.startswith("tasks/") and rel.endswith((".yml", ".yaml")))


# ------------------------------------------------------------ standalone roles


def role_repository(item: dict[str, Any]) -> str | None:
    user, repo = item.get("github_user") or "", item.get("github_repo") or ""
    if _GITHUB_PART_RE.match(user) and _GITHUB_PART_RE.match(repo):
        return f"{GITHUB}/{user}/{repo}"
    return None


def _released(version: dict[str, Any]) -> str:
    return version.get("commit_date") or version.get("release_date") or version.get("created") or ""


def latest_version(versions: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The most recently released version. Tags are not always semver, so the date decides."""
    return max(versions, key=_released) if versions else None


def role_summary(item: dict[str, Any]) -> dict[str, Any]:
    """Shape one v1 search result."""
    summary = item.get("summary_fields") or {}
    namespace = (summary.get("namespace") or {}).get("name") or item.get("github_user")
    latest = latest_version(summary.get("versions") or [])
    return {
        "role": f"{namespace}.{item.get('name')}",
        "description": item.get("description"),
        "downloads": item.get("download_count"),
        "latest_version": (latest or {}).get("name"),
        "tags": summary.get("tags") or [],
        "dependencies": summary.get("dependencies") or [],
        "repository": role_repository(item),
        "branch": item.get("github_branch"),
        "updated": item.get("modified"),
    }


def resolve_role_archive(
    item: dict[str, Any], versions: list[dict[str, Any]], wanted: str | None
) -> tuple[str, str | None, str]:
    """Pick the release to read: (version label, git ref to pin or None, archive URL).

    Without `wanted`, the latest release; a role without releases is read at its commit.
    """
    repository = role_repository(item)
    if repository is None:
        raise GalaxyError("The role has no GitHub repository on Galaxy, so its files cannot be read.")
    if wanted:
        _check_version(wanted)
        match = next((v for v in versions if wanted in (v.get("name"), v.get("version"))), None)
        if match is None:
            newest = [v.get("name") or "" for v in sorted(versions, key=_released, reverse=True)[:30]]
            raise GalaxyError(f"Version {wanted!r} not found. Newest releases: {', '.join(newest) or 'none'}.")
    else:
        match = latest_version(versions)
    if match is not None:
        name = match.get("name") or match.get("version")
        url = match.get("download_url") or ""
        if not url.startswith(_ARCHIVE_HOSTS):
            url = f"{repository}/archive/{name}.tar.gz"
        return name, name, url
    commit = item.get("commit") or ""
    if not re.fullmatch(r"[0-9a-f]{7,40}", commit):
        raise GalaxyError("The role has no releases and no recorded commit.")
    return f"{item.get('github_branch') or 'HEAD'}@{commit[:12]}", None, f"{repository}/archive/{commit}.tar.gz"


def role_files_from_archive(content: bytes, role: str) -> dict[str, bytes]:
    """Read a role repository archive (one top-level folder) into roles/<role>/<path> keys."""
    files: dict[str, bytes] = {}
    try:
        with tarfile.open(fileobj=io.BytesIO(content), mode="r:gz") as tar:
            for member in tar:
                if not member.isfile() or member.size > MAX_MEMBER_BYTES:
                    continue
                parts = member.name.lstrip("./").split("/")
                if len(parts) < 2 or ".." in parts:
                    continue
                path = f"roles/{role}/" + "/".join(parts[1:])
                if _is_role_doc_file(path):
                    fh = tar.extractfile(member)
                    if fh is not None:
                        files[path] = fh.read()
    except tarfile.TarError as exc:
        raise GalaxyError(f"Role archive is not a readable tar.gz: {exc}") from exc
    if not any(p.startswith(f"roles/{role}/tasks/") or p.endswith("meta/main.yml") for p in files):
        raise GalaxyError("The archive does not look like an Ansible role (no tasks/ or meta/main.yml).")
    return files


def load_yaml(raw: bytes | None) -> Any:
    if raw is None:
        return None
    try:
        return yaml.safe_load(raw.decode("utf-8", errors="replace"))
    except yaml.YAMLError:
        return None
