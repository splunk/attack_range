"""Export raw events from the Splunk server of a built range.

The search runs on Splunk's management API (`/services/search/jobs/export`, port 8089) of the
server that has the `splunk` Ansible role. The credentials are the ones of that server's Splunk
service, as the range documents declare them. Each event's `_raw` value is returned.
"""

import base64
import json
import ssl
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable, Iterable, Optional

from attack_range.application.cyber_range import CyberRange
from attack_range.domain.entities.server import AnsibleStep, Server

SPLUNK_ROLE = "splunk"
MANAGEMENT_PORT = 8089
DEFAULT_USERNAME = "admin"
DEFAULT_MAX_RESULTS = 1000
MAX_RESULTS = 50000
TIMEOUT_SECONDS = 300


class SplunkExportError(Exception):
    """A Splunk export that cannot run or that Splunk refused."""

    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class SplunkTarget:
    """The management API of one Splunk server."""

    server: str
    host: str
    port: int
    username: str
    password: str


@dataclass(frozen=True)
class SplunkExport:
    search: str
    earliest_time: str
    latest_time: str
    events: list[str]


Opener = Callable[[urllib.request.Request, float], Iterable[bytes]]


def splunk_servers(cyber_range: CyberRange) -> list[Server]:
    """Servers that run the `splunk` Ansible role, in document order."""
    return [
        server
        for server in cyber_range.servers
        if any(isinstance(step, AnsibleStep) and step.role == SPLUNK_ROLE for step in server.spec.provisioning)
    ]


def splunk_target(cyber_range: CyberRange, outputs: dict[str, Any], name: Optional[str] = None) -> SplunkTarget:
    """The Splunk server `name`, or the first one of the range, with its address and credentials."""
    servers = splunk_servers(cyber_range)
    if not servers:
        raise SplunkExportError("the range has no Splunk server")
    if name is not None:
        server = next((server for server in servers if server.metadata.name == name), None)
        if server is None:
            raise SplunkExportError(f"server '{name}' is not a Splunk server of the range")
    else:
        server = servers[0]
    published = outputs.get("servers")
    entry = published.get(server.metadata.name) if isinstance(published, dict) else None
    host = entry.get("private_ip") if isinstance(entry, dict) else None
    if not isinstance(host, str) or not host:
        raise SplunkExportError(f"server '{server.metadata.name}' has no address yet")
    services = sorted(server.spec.services, key=lambda service: "splunk" not in service.name.lower())
    service = next((service for service in services if service.password), None)
    if service is None:
        raise SplunkExportError(f"server '{server.metadata.name}' declares no Splunk service with a password")
    return SplunkTarget(
        server=server.metadata.name,
        host=host,
        port=MANAGEMENT_PORT,
        username=service.username or DEFAULT_USERNAME,
        password=service.password or "",
    )


def normalize_search(search: str) -> str:
    """The SPL with a leading `search` command unless it starts with a generating command (`|`)."""
    query = search.strip()
    if not query:
        raise SplunkExportError("the search is empty")
    if query.startswith("|") or query.lower().split(maxsplit=1)[0] == "search":
        return query
    return f"search {query}"


def export_raw_events(
    target: SplunkTarget,
    search: str,
    earliest_time: str,
    latest_time: str,
    max_results: int = DEFAULT_MAX_RESULTS,
    opener: Optional[Opener] = None,
) -> SplunkExport:
    """Run the search and return the `_raw` value of each event, at most `max_results` of them."""
    if not 1 <= max_results <= MAX_RESULTS:
        raise SplunkExportError(f"max_results is between 1 and {MAX_RESULTS}")
    query = normalize_search(search)
    earliest = earliest_time.strip() or "-24h"
    latest = latest_time.strip() or "now"
    form = urllib.parse.urlencode({
        "search": query,
        "earliest_time": earliest,
        "latest_time": latest,
        "output_mode": "json",
        "count": max_results,
    }).encode()
    url = f"https://{target.host}:{target.port}/services/search/jobs/export"
    request = urllib.request.Request(url, data=form, method="POST")
    token = base64.b64encode(f"{target.username}:{target.password}".encode()).decode()
    request.add_header("Authorization", f"Basic {token}")
    request.add_header("Content-Type", "application/x-www-form-urlencoded")

    events: list[str] = []
    try:
        for line in (opener or _open)(request, TIMEOUT_SECONDS):
            if len(events) >= max_results:
                break
            raw = _raw_event(line)
            if raw is not None:
                events.append(raw)
    except urllib.error.HTTPError as error:
        raise SplunkExportError(_http_error(error), 502) from error
    except (urllib.error.URLError, OSError) as error:
        reason = getattr(error, "reason", error)
        raise SplunkExportError(
            f"could not reach Splunk at {target.host}:{target.port}: {reason}. Is the range VPN connected?", 502
        ) from error
    return SplunkExport(search=query, earliest_time=earliest, latest_time=latest, events=events)


def _open(request: urllib.request.Request, timeout: float) -> Iterable[bytes]:
    # Range Splunk servers use self-signed certificates.
    context = ssl.create_default_context()
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    with urllib.request.urlopen(request, timeout=timeout, context=context) as response:
        yield from response


def _raw_event(line: bytes) -> Optional[str]:
    """`_raw` of one line of the JSON export stream. Raises on a fatal Splunk message."""
    text = line.decode("utf-8", errors="replace").strip()
    if not text:
        return None
    try:
        item = json.loads(text)
    except json.JSONDecodeError:
        return None
    if not isinstance(item, dict):
        return None
    for message in item.get("messages") or []:
        if isinstance(message, dict) and str(message.get("type", "")).upper() in ("FATAL", "ERROR"):
            raise SplunkExportError(f"Splunk: {message.get('text') or 'the search failed'}")
    result = item.get("result")
    if not isinstance(result, dict):
        return None
    raw = result.get("_raw")
    if isinstance(raw, list):
        raw = "\n".join(str(part) for part in raw)
    if raw is None or not str(raw).strip():
        return None
    return str(raw)


def _http_error(error: urllib.error.HTTPError) -> str:
    if error.code == 401:
        return "Splunk refused the credentials of the range's Splunk service"
    try:
        body = error.read().decode("utf-8", errors="replace")
    except OSError:
        body = ""
    detail = body
    try:
        parsed = json.loads(body)
        texts = [m.get("text") for m in parsed.get("messages", []) if isinstance(m, dict) and m.get("text")]
        if texts:
            detail = "; ".join(texts)
    except (json.JSONDecodeError, AttributeError):
        pass
    detail = detail.strip()[:500]
    return f"Splunk answered {error.code}" + (f": {detail}" if detail else "")
