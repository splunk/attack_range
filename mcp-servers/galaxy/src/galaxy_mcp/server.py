"""MCP server exposing Ansible Galaxy collection discovery and documentation tools."""

from __future__ import annotations

import logging
from typing import Any

try:  # mcp >= 2.x
    from mcp.server.mcpserver import MCPServer as _Server
except ImportError:  # mcp 1.x
    from mcp.server.fastmcp import FastMCP as _Server

from . import analysis
from .client import GalaxyClient, GalaxyError, parse_fqcn, parse_role_name, resolve_role_archive, role_repository

logging.basicConfig(level=logging.WARNING)
log = logging.getLogger("galaxy_mcp")

mcp = _Server(
    "ansible-galaxy",
    instructions=(
        "Tools for exploring Ansible Galaxy (galaxy.ansible.com). Galaxy hosts two kinds of "
        "content: collections, addressed by FQCN 'namespace.name', whose roles are "
        "'namespace.collection.role' (search_collections, get_collection_roles, get_role_spec); and "
        "standalone roles, addressed as 'namespace.role' and installed with "
        "'ansible-galaxy install namespace.role' (search_roles, get_standalone_role_spec). Search both "
        "when looking for a role. Version arguments are optional and default to the latest release."
    ),
)

_client: GalaxyClient | None = None


def client() -> GalaxyClient:
    global _client
    if _client is None:
        _client = GalaxyClient()
    return _client


def _error(exc: Exception) -> dict[str, Any]:
    return {"error": str(exc)}


async def _resolve(collection: str, version: str | None) -> tuple[str, str, str, str]:
    ns, name = parse_fqcn(collection)
    ver = await client().resolve_version(ns, name, version)
    return ns, name, ver, f"{ns}.{name}"


@mcp.tool()
async def search_collections(
    keywords: str,
    namespace: str | None = None,
    limit: int = 20,
    offset: int = 0,
    include_deprecated: bool = False,
) -> dict[str, Any]:
    """Search Ansible Galaxy for collections by keyword.

    Args:
        keywords: Free-text search terms (matched against name, description and tags).
        namespace: Optionally restrict results to one namespace, e.g. "community".
        limit: Maximum results to return (1-100).
        offset: Result offset for paging.
        include_deprecated: Include deprecated collections.
    """
    try:
        return await client().search_collections(keywords, namespace, limit, offset, include_deprecated)
    except GalaxyError as exc:
        return _error(exc)


@mcp.tool()
async def get_collection_modules(collection: str, version: str | None = None) -> dict[str, Any]:
    """List all modules in a collection.

    Args:
        collection: Collection FQCN, e.g. "community.docker".
        version: Collection version; defaults to the latest.
    """
    try:
        ns, name, ver, fqcn = await _resolve(collection, version)
        meta = await client().get_version(ns, name, ver)
        modules = analysis.contents_of_type(meta, "module")
        for m in modules:
            m["fqcn"] = f"{fqcn}.{m['name']}"
        return {"collection": fqcn, "version": ver, "count": len(modules), "modules": modules}
    except GalaxyError as exc:
        return _error(exc)


@mcp.tool()
async def get_collection_roles(collection: str, version: str | None = None) -> dict[str, Any]:
    """List all roles in a collection.

    Args:
        collection: Collection FQCN, e.g. "devsec.hardening".
        version: Collection version; defaults to the latest.
    """
    try:
        ns, name, ver, fqcn = await _resolve(collection, version)
        meta = await client().get_version(ns, name, ver)
        roles = analysis.contents_of_type(meta, "role")
        for r in roles:
            r["fqcn"] = f"{fqcn}.{r['name']}"
        return {"collection": fqcn, "version": ver, "count": len(roles), "roles": roles}
    except GalaxyError as exc:
        return _error(exc)


def _split_content_ref(ref: str, collection: str | None) -> tuple[str, str]:
    """Accept either a full 'ns.coll.item' reference or a bare item name plus collection."""
    if collection:
        return collection, ref.split(".")[-1]
    parts = ref.split(".")
    if len(parts) != 3:
        raise GalaxyError(
            f"{ref!r} is not a fully-qualified name; pass 'namespace.collection.name' or set 'collection'."
        )
    return f"{parts[0]}.{parts[1]}", parts[2]


@mcp.tool()
async def get_module_spec(module: str, collection: str | None = None, version: str | None = None) -> dict[str, Any]:
    """Get the full input/output contract for a module: parameters (type, required, default,
    choices, suboptions), return values, attributes, requirements and examples.

    Args:
        module: Module FQCN like "community.docker.docker_container", or a bare name with `collection`.
        collection: Collection FQCN when `module` is a bare name.
        version: Collection version; defaults to the latest.
    """
    try:
        coll, mod = _split_content_ref(module, collection)
        ns, name, ver, fqcn = await _resolve(coll, version)
        blob = await client().get_docs_blob(ns, name, ver)
        item = analysis.find_content(blob, "module", mod)
        if item is None:
            available = sorted(c["content_name"] for c in blob.get("contents") or [] if c.get("content_type") == "module")
            return {"error": f"Module {mod!r} not found in {fqcn} {ver}.", "available_modules": available}
        return analysis.module_spec(fqcn, ver, item)
    except GalaxyError as exc:
        return _error(exc)


@mcp.tool()
async def get_role_spec(role: str, collection: str | None = None, version: str | None = None) -> dict[str, Any]:
    """Get the full input/output contract for a role: argument_specs entry points (inputs with
    type/required/default/choices), defaults, dependencies, platforms, facts the role sets,
    and its README.

    Args:
        role: Role FQCN like "devsec.hardening.ssh_hardening", or a bare name with `collection`.
        collection: Collection FQCN when `role` is a bare name.
        version: Collection version; defaults to the latest.
    """
    try:
        coll, role_name = _split_content_ref(role, collection)
        ns, name, ver, fqcn = await _resolve(coll, version)
        files = await client().get_artifact_files(ns, name, ver)
        roles = analysis.role_names(files)
        if role_name not in roles:
            return {"error": f"Role {role_name!r} not found in {fqcn} {ver}.", "available_roles": roles}
        blob = await client().get_docs_blob(ns, name, ver)
        return analysis.role_spec(fqcn, ver, role_name, files, analysis.find_content(blob, "role", role_name))
    except GalaxyError as exc:
        return _error(exc)


@mcp.tool()
async def search_roles(
    keywords: str,
    namespace: str | None = None,
    limit: int = 20,
    page: int = 1,
    order_by: str = "downloads",
) -> dict[str, Any]:
    """Search Ansible Galaxy for standalone roles ('namespace.role', such as geerlingguy.docker).

    These are the roles `ansible-galaxy install namespace.role` installs; they are not part of a
    collection, so search_collections does not find them. Every word of `keywords` must match
    the role's name, description or tags, so prefer one or two words ("mysql", "docker").

    Args:
        keywords: Search words, all of which must match.
        namespace: Optionally restrict results to one namespace, e.g. "geerlingguy".
        limit: Results per page (1-100).
        page: Page number, starting at 1.
        order_by: "downloads" (default, most used first), "name", or "updated".
    """
    try:
        return await client().search_roles(keywords, namespace, limit, page, order_by)
    except GalaxyError as exc:
        return _error(exc)


@mcp.tool()
async def get_standalone_role_spec(role: str, version: str | None = None) -> dict[str, Any]:
    """Get the contract of a standalone role ('namespace.role', such as geerlingguy.docker):
    argument_specs inputs, defaults, dependencies, platforms, facts it sets, README, a
    documentation grade, and how to install it. Files are read from the release's GitHub archive.

    Args:
        role: Standalone role name 'namespace.role'. For a role inside a collection, use get_role_spec.
        version: Release tag; defaults to the latest release.
    """
    try:
        namespace, name = parse_role_name(role)
        item = await client().get_role(namespace, name)
        versions = await client().get_role_versions(item["id"])
        label, ref, url = resolve_role_archive(item, versions, version)
        files = await client().get_role_archive_files(url, name)
        full = f"{namespace}.{name}"
        spec = analysis.role_spec("", label, name, files, None)
        spec.pop("collection_version", None)
        spec.pop("galaxy_readme_present", None)
        spec["role"] = full
        spec["kind"] = "standalone"
        spec["version"] = label
        spec["latest_version"] = (resolve_role_archive(item, versions, None)[0] if versions else label)
        spec["downloads"] = item.get("download_count")
        spec["repository"] = role_repository(item)
        if not spec.get("description"):
            spec["description"] = item.get("description")
        spec["documentation"] = analysis.role_quality(name, files)
        spec["install"] = {
            "ansible_galaxy": f"ansible-galaxy install {full}" + (f",{ref}" if ref else ""),
            "requirements_yml": {"name": full, **({"version": ref} if ref else {})},
        }
        return spec
    except GalaxyError as exc:
        return _error(exc)


@mcp.tool()
async def grade_collection(collection: str, version: str | None = None) -> dict[str, Any]:
    """Grade a collection's documentation quality from A to F.

    Scores collection metadata (README, description, repository/docs/issues URLs, license,
    tags, changelog) and every module (descriptions, option types, EXAMPLES, RETURN,
    attributes) and role (README, argument_specs coverage). Returns the overall grade,
    per-area scores, and the items that most need work.

    Args:
        collection: Collection FQCN, e.g. "community.docker".
        version: Collection version; defaults to the latest.
    """
    try:
        ns, name, ver, fqcn = await _resolve(collection, version)
        meta = await client().get_version(ns, name, ver)
        blob = await client().get_docs_blob(ns, name, ver)
        files: dict[str, bytes] | None
        try:
            files = await client().get_artifact_files(ns, name, ver)
        except GalaxyError as exc:
            log.warning("artifact inspection skipped: %s", exc)
            files = None
        return analysis.grade(fqcn, ver, meta, blob, files)
    except GalaxyError as exc:
        return _error(exc)


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
