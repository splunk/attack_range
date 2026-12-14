"""The atomic tests of one technique, read from an atomic-red-team repository on GitHub.

`atomics/<T>/<T>.yaml` lists the tests: guid, name, platforms, executor, and input arguments.
`atomics/<T>/<T>.md` starts with the technique's description from MITRE ATT&CK, which the
web console shows as a summary. Answers are kept for a few minutes.
"""

import csv
import io
import re
import threading
import time
import urllib.error
import urllib.request
from typing import Any, Callable, Optional

import yaml

from attack_range_infrastructure.simulations import REPOSITORY_NAME, SimulationError, technique_id

RAW = "https://raw.githubusercontent.com/{owner}/" + REPOSITORY_NAME + "/{branch}/atomics/{technique}/{technique}.{suffix}"
INDEX = "https://raw.githubusercontent.com/{owner}/" + REPOSITORY_NAME + "/{branch}/atomics/Indexes/Indexes-CSV/{name}.csv"
PLATFORM_INDEXES = ("windows", "linux", "macos")
"""Platforms with their own index. A test listed in none of them runs elsewhere, for example in a cloud."""
TACTIC_ORDER = (
    "reconnaissance", "resource-development", "initial-access", "execution", "persistence",
    "privilege-escalation", "defense-evasion", "stealth", "defense-impairment", "credential-access", "discovery",
    "lateral-movement", "collection", "command-and-control", "exfiltration", "impact",
)
"""MITRE ATT&CK tactics in kill-chain order. Tactics the index names that are not here follow them."""
TIMEOUT = 15
CACHE_SECONDS = 600
_MAX_BYTES = 4 * 1024 * 1024
_LINK = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_CITATION = re.compile(r"\s*\(Citation:[^)]*\)")

Fetch = Callable[[str], Optional[str]]


def fetch_text(url: str) -> Optional[str]:
    """The text at `url`, or None when GitHub has no such file."""
    request = urllib.request.Request(url, headers={"User-Agent": "attack-range"})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            return response.read(_MAX_BYTES).decode("utf-8", errors="replace")
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None
        raise SimulationError(f"GitHub answered {error.code} for {url}", 502) from error
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise SimulationError(f"cannot reach GitHub to read the atomics: {error}", 502) from error


class AtomicCatalog:
    """Reads techniques from GitHub and keeps each answer for `CACHE_SECONDS`."""

    _cache: dict[tuple[str, str, str], tuple[float, dict[str, Any]]] = {}
    _lock = threading.Lock()

    def __init__(self, fetch: Fetch = fetch_text) -> None:
        self._fetch = fetch

    def index(self, owner: str, branch: str) -> dict[str, Any]:
        """Every technique that has atomic tests, with its tactics and tests, from the repository's CSV index."""
        key = (owner.lower(), branch, "index")
        with self._lock:
            cached = self._cache.get(key)
            if cached is not None and time.monotonic() - cached[0] < CACHE_SECONDS:
                return cached[1]
        source = f"{owner}/{REPOSITORY_NAME}@{branch}"
        text = self._fetch(INDEX.format(owner=owner, branch=branch, name="index"))
        if text is None:
            raise SimulationError(f"{source} has no atomics index at atomics/Indexes/Indexes-CSV/index.csv", 404)
        platforms: dict[str, set[str]] = {}
        for platform in PLATFORM_INDEXES:
            try:
                listed = self._fetch(INDEX.format(owner=owner, branch=branch, name=f"{platform}-index"))
            except SimulationError:
                listed = None
            for row in _rows(listed or ""):
                if row["guid"]:
                    platforms.setdefault(row["guid"], set()).add(platform)
        techniques: dict[str, dict[str, Any]] = {}
        seen: dict[str, set[str]] = {}
        for row in _rows(text):
            technique = row["technique"]
            if not technique:
                continue
            entry = techniques.setdefault(technique, {"technique": technique, "name": row["technique_name"], "tactics": [], "tests": []})
            if row["tactic"] and row["tactic"] not in entry["tactics"]:
                entry["tactics"].append(row["tactic"])
            guids = seen.setdefault(technique, set())
            if row["guid"] in guids:
                continue
            guids.add(row["guid"])
            entry["tests"].append({
                "number": _int(row["number"]),
                "name": row["name"],
                "guid": row["guid"],
                "executor": row["executor"],
                "platforms": sorted(platforms.get(row["guid"], set()), key=PLATFORM_INDEXES.index),
            })
        for entry in techniques.values():
            entry["tactics"].sort(key=_tactic_rank)
            entry["tests"].sort(key=lambda test: test["number"])
        tactics = sorted({tactic for entry in techniques.values() for tactic in entry["tactics"]}, key=_tactic_rank)
        result = {
            "source": f"https://github.com/{owner}/{REPOSITORY_NAME}/tree/{branch}/atomics",
            "tactics": tactics,
            "techniques": sorted(techniques.values(), key=lambda entry: _technique_key(entry["technique"])),
        }
        with self._lock:
            self._cache[key] = (time.monotonic(), result)
        return result

    def technique(self, technique: str, owner: str, branch: str) -> dict[str, Any]:
        technique = technique_id(technique)
        key = (owner.lower(), branch, technique)
        with self._lock:
            cached = self._cache.get(key)
            if cached is not None and time.monotonic() - cached[0] < CACHE_SECONDS:
                return cached[1]
        source = f"{owner}/{REPOSITORY_NAME}@{branch}"
        text = self._fetch(RAW.format(owner=owner, branch=branch, technique=technique, suffix="yaml"))
        if text is None:
            raise SimulationError(f"{source} has no atomic tests for {technique}", 404)
        try:
            document = yaml.safe_load(text)
        except yaml.YAMLError as error:
            raise SimulationError(f"the atomics of {technique} in {source} are not valid YAML: {error}", 502) from error
        if not isinstance(document, dict):
            raise SimulationError(f"the atomics of {technique} in {source} are not a mapping", 502)
        try:
            markdown = self._fetch(RAW.format(owner=owner, branch=branch, technique=technique, suffix="md"))
        except SimulationError:
            markdown = None
        entry = {
            "technique": technique,
            "display_name": str(document.get("display_name") or technique),
            "description": description(markdown or ""),
            "url": f"https://attack.mitre.org/techniques/{technique.replace('.', '/')}/",
            "source": f"https://github.com/{owner}/{REPOSITORY_NAME}/tree/{branch}/atomics/{technique}",
            "tests": [_test(test, index) for index, test in enumerate(document.get("atomic_tests") or [], 1) if isinstance(test, dict)],
        }
        with self._lock:
            self._cache[key] = (time.monotonic(), entry)
        return entry


def description(markdown: str) -> Optional[str]:
    """The quoted ATT&CK description under `## Description from ATT&CK`, as plain paragraphs."""
    lines = markdown.splitlines()
    try:
        start = next(index for index, line in enumerate(lines) if line.strip().lower().startswith("## description from att&ck"))
    except StopIteration:
        return None
    quoted: list[str] = []
    for line in lines[start + 1:]:
        stripped = line.strip()
        if not stripped and not quoted:
            continue
        if not stripped.startswith(">"):
            break
        quoted.append(stripped[1:].strip())
    text = "\n".join(quoted)
    paragraphs = [" ".join(part.split()) for part in re.split(r"\n\s*\n", text)]
    cleaned = [_CITATION.sub("", _LINK.sub(r"\1", paragraph)).strip() for paragraph in paragraphs]
    result = "\n\n".join(paragraph for paragraph in cleaned if paragraph)
    return result or None


_COLUMNS = {
    "Tactic": "tactic",
    "Technique #": "technique",
    "Technique Name": "technique_name",
    "Test #": "number",
    "Test Name": "name",
    "Test GUID": "guid",
    "Executor Name": "executor",
}


def _rows(text: str) -> list[dict[str, str]]:
    """Index rows with the columns renamed. Rows whose technique id is malformed are left out."""
    rows = []
    for raw in csv.DictReader(io.StringIO(text)):
        row = {name: (raw.get(column) or "").strip() for column, name in _COLUMNS.items()}
        row["technique"] = row["technique"].upper()
        row["tactic"] = row["tactic"].lower()
        if not re.match(r"^T\d{4}(?:\.\d{3})?$", row["technique"]):
            continue
        rows.append(row)
    return rows


def _int(value: str) -> int:
    try:
        return int(value)
    except ValueError:
        return 0


def _tactic_rank(tactic: str) -> tuple[int, str]:
    return (TACTIC_ORDER.index(tactic) if tactic in TACTIC_ORDER else len(TACTIC_ORDER), tactic)


def _technique_key(technique: str) -> tuple[int, int]:
    base, _, sub = technique[1:].partition(".")
    return int(base), int(sub or 0)


def _test(test: dict[str, Any], number: int) -> dict[str, Any]:
    executor = test.get("executor") if isinstance(test.get("executor"), dict) else {}
    arguments = test.get("input_arguments") if isinstance(test.get("input_arguments"), dict) else {}
    return {
        "number": number,
        "guid": str(test.get("auto_generated_guid") or ""),
        "name": str(test.get("name") or f"Test {number}"),
        "description": str(test.get("description") or "").strip(),
        "platforms": [str(platform) for platform in test.get("supported_platforms") or []],
        "executor": str(executor.get("name") or ""),
        "elevation_required": bool(executor.get("elevation_required", False)),
        "input_arguments": [
            {
                "name": str(name),
                "description": str(spec.get("description") or "").strip() if isinstance(spec, dict) else "",
                "type": str(spec.get("type") or "") if isinstance(spec, dict) else "",
                "default": "" if not isinstance(spec, dict) or spec.get("default") is None else str(spec.get("default")),
            }
            for name, spec in arguments.items()
        ],
    }
