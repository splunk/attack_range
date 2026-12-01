"""Rewrite selected template fields in the git index before a commit.

The working copy keeps the local value, such as an Azure image id. The staged blob
stores the value named in `commit-replacements.yaml`. Add another field under `set`
when a new local value should stay out of the commit.
"""

import subprocess
from pathlib import Path

import yaml

CONFIG_NAME = "commit-replacements.yaml"


class CommitTemplateError(RuntimeError):
    """Raised when a listed field cannot be rewritten in a staged template."""


def stage_replacements(root: Path) -> list[str]:
    """Rewrite staged templates and return the paths that changed."""
    config = root / CONFIG_NAME
    if not config.is_file():
        return []
    loaded = yaml.safe_load(config.read_text())
    files = loaded.get("files") if isinstance(loaded, dict) else None
    if not isinstance(files, list):
        raise CommitTemplateError(f"{CONFIG_NAME} must contain a files list")
    changed: list[str] = []
    for item in files:
        if not isinstance(item, dict) or not isinstance(item.get("path"), str) or not isinstance(item.get("set"), dict):
            raise CommitTemplateError(f"{CONFIG_NAME} entries need a path and a set mapping")
        path = item["path"]
        staged = _staged(root, path)
        if staged is None:
            continue
        mode, content = staged
        updated = content
        for field, value in item["set"].items():
            if not isinstance(field, str) or not field or any(not part for part in field.split(".")):
                raise CommitTemplateError(f"{path} has an invalid field '{field}'")
            updated = replace_scalar(updated, tuple(field.split(".")), value, path)
        if updated == content:
            continue
        blob = _hash_object(root, updated)
        _update_index(root, mode, blob, path)
        changed.append(path)
    return changed


def replace_scalar(text: str, path: tuple[str, ...], value: object, source: str) -> str:
    """Replace one same-line YAML scalar. The rest of the file stays as written."""
    lines = text.splitlines(keepends=True)
    stack: list[tuple[int, str]] = []
    rendered = _scalar(value)
    for index, line in enumerate(lines):
        body, newline = _split_ending(line)
        stripped = body.split("#", 1)[0]
        key_indent, key, rest = _key_line(stripped)
        if key is None or key_indent is None:
            continue
        while stack and stack[-1][0] >= key_indent:
            stack.pop()
        current = tuple(item for _, item in stack) + (key,)
        if current == path:
            if rest is None or not rest.strip():
                raise CommitTemplateError(f"{source} field '{'.'.join(path)}' is not a same-line value")
            comment = ""
            if "#" in body:
                comment = "  #" + body.split("#", 1)[1]
            lines[index] = f"{' ' * key_indent}{key}: {rendered}{comment}{newline}"
            return "".join(lines)
        if rest is not None and not rest.strip():
            stack.append((key_indent, key))
    raise CommitTemplateError(f"{source} has no {'.'.join(path)}")


def _key_line(text: str) -> tuple[int | None, str | None, str | None]:
    indent = len(text) - len(text.lstrip(" "))
    content = text.lstrip(" ")
    if not content or content.startswith("- "):
        return None, None, None
    name, separator, rest = content.partition(":")
    if not separator or not name or any(character.isspace() for character in name):
        return None, None, None
    return indent, name, rest


def _scalar(value: object) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if not isinstance(value, str) or value == "" or any(character in value for character in ":#{}[]&*!|>%@`'\"\n"):
        return yaml.safe_dump(value).strip()
    return value


def _split_ending(line: str) -> tuple[str, str]:
    if line.endswith("\r\n"):
        return line[:-2], "\r\n"
    if line.endswith("\n"):
        return line[:-1], "\n"
    return line, ""


def _staged(root: Path, path: str) -> tuple[str, str] | None:
    listed = _git(root, ["git", "ls-files", "-s", "--", path])
    if not listed.strip():
        return None
    mode, blob, _stage, _name = listed.split(maxsplit=3)
    content = _git(root, ["git", "cat-file", "-p", blob])
    return mode, content


def _hash_object(root: Path, content: str) -> str:
    completed = subprocess.run(
        ["git", "hash-object", "-w", "--stdin"],
        cwd=root,
        input=content,
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode != 0:
        raise CommitTemplateError(completed.stderr.strip() or "git hash-object failed")
    return completed.stdout.strip()


def _update_index(root: Path, mode: str, blob: str, path: str) -> None:
    _git(root, ["git", "update-index", "--cacheinfo", f"{mode},{blob},{path}"])


def _git(root: Path, command: list[str]) -> str:
    completed = subprocess.run(command, cwd=root, capture_output=True, text=True, check=False)
    if completed.returncode != 0:
        raise CommitTemplateError(completed.stderr.strip() or f"{command[0]} {command[1]} failed")
    return completed.stdout
