"""Attack Range management dashboard.

Aggregates, per active range, the details scattered across templates, role vars and running
nodes -- node/service inventory, credentials, vulnerability profiles, live service health and
versions, and on-demand setup tokens -- behind a small set of read-only endpoints plus a served
page.

Design notes
------------
* Static data (nodes, roles, credentials, vuln profiles) comes from the range's config file and is
  always available, even when the range is unreachable.
* Runtime data (service health, live versions) is gathered best-effort with short timeouts and
  degrades gracefully: a node we cannot reach still shows its static details, with services marked
  unknown rather than failing the whole page.
* Connectivity: runtime probes target each node's private IP as seen from the API host. Ranges
  currently reuse 10.0.2.0/24, so only one range is simultaneously reachable over a per-range VPN.
  Reaching every active range at once is a dedicated-management-network concern (see
  MANAGEMENT_NETWORK note below); the collector is written so that switching the probe target to a
  per-range management address later is a one-function change (`_probe_host`).
* Secrets (credentials, setup tokens) are returned by the data endpoints but the page masks them
  behind a reveal toggle, and the expensive setup-token fetch is on demand only. The whole surface
  is meant to be bound to localhost / the management side, never exposed.
"""

import os
import re
import socket
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

# MANAGEMENT_NETWORK: today a node is reached at its range-private IP from the API host. When a
# dedicated management network lands, map (range_id, node) -> management IP here instead.
PROBE_TIMEOUT = 0.8          # seconds per TCP connect
HTTP_TIMEOUT = 2.0           # seconds for a version banner probe
TOKEN_FETCH_TIMEOUT = 35     # seconds for the on-demand ansible setup-token fetch


# --- Vulnerability profile catalogue --------------------------------------------------------
# role name -> how to describe the vulnerable surface it stands up. `version_var` (optional) names
# a role var whose value pins the vulnerable version; `version_default` is used when it is unset.
VULN_PROFILES: Dict[str, Dict[str, Any]] = {
    "vuln_php": {
        "label": "PHP / Apache target",
        "cve": "CVE-2026-109618/109619 (PHP2Shell)",
        "detail": "PHP core RCE; pinned below the 8.4.27 fix, mod_php on Apache",
        "version_var": "vuln_php_image_tag",
        "version_default": "8.4.26-apache",
    },
    "vuln_iis_aspnet": {
        "label": "IIS / classic ASP.NET target",
        "cve": "CVE-2026-142748 (NemesIIS)",
        "detail": "Pre-auth RCE in classic ASP.NET under IIS (.NET Framework)",
        "version_var": None,
        "version_default": "windows-2022 as-shipped",
    },
    "ad_certificate_services": {
        "label": "AD CS -- ESC1 template",
        "cve": "ESC1 (misconfiguration, not a patch-level CVE)",
        "detail": "Enterprise CA with an enrollee-supplies-subject client-auth template",
        "version_var": "ad_cs_template_name",
        "version_default": "RangeESC1",
    },
}

# Roles that are hardening / posture notes rather than services or vulns.
POSTURE_NOTES: Dict[str, str] = {
    "windows_freeze_updates": "patch-frozen (Windows Update disabled)",
}

# role name -> extra service ports it exposes (beyond the OS defaults SSH/RDP).
ROLE_SERVICE_PORTS: Dict[str, List[Dict[str, Any]]] = {
    "P4T12ICK.ludus_ar_splunk": [
        {"name": "Splunk web", "port": 8000, "scheme": "http"},
        {"name": "Splunk mgmt", "port": 8089, "scheme": "https"},
    ],
    "P4T12ICK.ar_guacamole": [{"name": "Guacamole", "port": 8080, "scheme": "http", "path": "/guacamole/"}],
    "P4T12ICK.ar_domain_controller": [
        {"name": "LDAP", "port": 389}, {"name": "Kerberos", "port": 88},
    ],
    "vuln_iis_aspnet": [{"name": "HTTP", "port": 80, "scheme": "http"}],
    "vuln_php": [{"name": "HTTP", "port": 80, "scheme": "http"}],
    "artex_server": [{"name": "ARTEX console", "port": 8787, "scheme": "http"}],
    "ace_server": [{"name": "ACE frontend", "port": 5173, "scheme": "http"}],
    "vectr_server": [{"name": "VECTR", "port": 8081, "scheme": "https"}],
}


def _role_entries(server: Dict[str, Any]) -> List[Dict[str, Any]]:
    out = []
    for role in server.get("roles") or []:
        if isinstance(role, dict):
            out.append(role)
        elif isinstance(role, str):
            out.append({"role": role})
    return out


def _role_names(server: Dict[str, Any]) -> List[str]:
    return [r.get("role") for r in _role_entries(server) if r.get("role")]


def _role_vars(server: Dict[str, Any], role_name: str) -> Dict[str, Any]:
    for r in _role_entries(server):
        if r.get("role") == role_name:
            return r.get("vars") or {}
    return {}


def vuln_profiles_for_server(server: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Describe the vulnerable surfaces a server stands up, pulling pinned versions from role vars."""
    profiles = []
    for role_name in _role_names(server):
        spec = VULN_PROFILES.get(role_name)
        if not spec:
            continue
        version = spec.get("version_default")
        vvar = spec.get("version_var")
        if vvar:
            version = _role_vars(server, role_name).get(vvar, version)
        profiles.append({
            "role": role_name,
            "label": spec["label"],
            "cve": spec["cve"],
            "detail": spec["detail"],
            "version": version,
        })
    return profiles


def posture_notes_for_server(server: Dict[str, Any]) -> List[str]:
    notes = [POSTURE_NOTES[r] for r in _role_names(server) if r in POSTURE_NOTES]
    if server.get("zeek"):
        notes.append("Zeek sensor")
    elif server.get("zeek_monitor"):
        notes.append("Zeek-monitored")
    return notes


def expected_services(server: Dict[str, Any]) -> List[Dict[str, Any]]:
    """OS-default access ports plus any role-contributed service ports."""
    services: List[Dict[str, Any]] = []
    seen = set()

    def add(name, port, **extra):
        if port in seen:
            return
        seen.add(port)
        services.append({"name": name, "port": port, **extra})

    if server.get("windows"):
        add("RDP", 3389)
    if server.get("linux") or not server.get("windows"):
        add("SSH", 22)
    for role_name in _role_names(server):
        for svc in ROLE_SERVICE_PORTS.get(role_name, []):
            add(svc["name"], svc["port"], **{k: v for k, v in svc.items() if k not in ("name", "port")})
    return services


# --- Runtime probes -------------------------------------------------------------------------
def _probe_host(server: Dict[str, Any]) -> Optional[str]:
    """The address to reach a node at. Today: its range-private IP. Swap here for a management IP."""
    octet = server.get("ip_last_octet")
    return f"10.0.2.{octet}" if octet is not None else None


def _tcp_open(ip: str, port: int, timeout: float = PROBE_TIMEOUT) -> bool:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        s.connect((ip, port))
        return True
    except OSError:
        return False
    finally:
        s.close()


def _http_version(ip: str, port: int, scheme: str) -> Optional[str]:
    """Best-effort Server / X-Powered-By banner for an HTTP service (confirms the live surface)."""
    try:
        import urllib.request
        import ssl
        url = f"{scheme}://{ip}:{port}/"
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT, context=ctx) as resp:
            server = resp.headers.get("Server")
            powered = resp.headers.get("X-Powered-By")
        return " / ".join([p for p in (server, powered) if p]) or None
    except Exception:
        return None


def _probe_service(ip: str, svc: Dict[str, Any]) -> Dict[str, Any]:
    result = {"name": svc["name"], "port": svc["port"], "up": False, "detail": None}
    result["up"] = _tcp_open(ip, svc["port"])
    if result["up"] and svc.get("scheme") in ("http", "https"):
        result["detail"] = _http_version(ip, svc["port"], svc["scheme"])
    return result


def collect_runtime(nodes: List[Dict[str, Any]]) -> None:
    """Fill each node's services with live reachability/version, concurrently. Mutates `nodes`."""
    jobs = []
    with ThreadPoolExecutor(max_workers=24) as pool:
        for node in nodes:
            ip = node.get("probe_ip")
            if not ip:
                for svc in node.get("services", []):
                    svc["up"] = None  # unknown -- no address to probe
                continue
            for svc in node["services"]:
                jobs.append((pool.submit(_probe_service, ip, svc), svc))
        for fut, svc in jobs:
            try:
                svc.update(fut.result())
            except Exception:
                svc["up"] = None


# --- Endpoint derivation --------------------------------------------------------------------
def derive_endpoints(nodes: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Clickable service URLs for the range (what an operator actually opens)."""
    endpoints = []
    for node in nodes:
        ip = node.get("private_ip")
        if not ip:
            continue
        for svc in node.get("services", []):
            scheme = svc.get("scheme")
            if scheme in ("http", "https"):
                path = svc.get("path", "")
                endpoints.append({
                    "label": f"{svc['name']} ({node['name']})",
                    "url": f"{scheme}://{ip}:{svc['port']}{path}",
                })
    return endpoints


# --- Secret affordances (on demand) ---------------------------------------------------------
def nodes_with_setup_tokens(nodes: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out = []
    for node in nodes:
        if "artex_server" in (node.get("roles") or []):
            out.append({"node": node["name"], "kind": "ARTEX setup token"})
    return out


def fetch_artex_setup_token(node_name: str) -> Dict[str, Any]:
    """On-demand: read the ARTEX setup token from the node's container logs via ansible.

    Runs against the current generated inventory (single active range). Returns {token} or {error}.
    """
    ansible_dir = "/app/terraform/ansible"
    inv = os.path.join(ansible_dir, "inventory.yaml")
    if not os.path.exists(inv):
        return {"error": "no generated inventory available"}
    # node_name is validated by the caller against the range config (no shell injection surface).
    # Grep only the token-bearing line (ARTEX also logs a token-less explanatory line); `|| true`
    # keeps a no-match from being reported as an unreachable node.
    remote = ('docker compose -f /opt/artex/docker-compose.yml logs artex 2>/dev/null '
              '| grep -ioaE "setup token for the /setup page: [0-9a-f]{16,}" | tail -1 || true')
    cmd = ["ansible", "-i", inv, node_name, "-m", "ansible.builtin.shell", "--become", "-a", remote]
    try:
        proc = subprocess.run(cmd, cwd=ansible_dir, capture_output=True, text=True, timeout=TOKEN_FETCH_TIMEOUT)
    except subprocess.TimeoutExpired:
        return {"error": "timed out fetching token"}
    m = re.search(r"setup token[^:]*:\s*([0-9a-fA-F]{16,})", proc.stdout or "", re.IGNORECASE)
    if m:
        return {"token": m.group(1)}
    if proc.returncode != 0:
        return {"error": "node unreachable or ARTEX not running"}
    return {"error": "token not found (admin may already be set up)"}


# --- Assembly -------------------------------------------------------------------------------
def assemble_range(operation: Dict[str, Any], config_content: Dict[str, Any],
                   credentials: Optional[List[Dict[str, Any]]],
                   guacamole: Optional[Dict[str, Any]],
                   probe: bool = True) -> Dict[str, Any]:
    """Build one range's dashboard record from its operation dict + raw config."""
    general = config_content.get("general", {})
    servers = config_content.get("attack_range") or []

    nodes = []
    for server in servers:
        if not isinstance(server, dict):
            continue
        octet = server.get("ip_last_octet")
        private_ip = f"10.0.2.{octet}" if octet is not None else None
        os_type = "windows" if server.get("windows") else ("linux" if server.get("linux") or not server.get("windows") else None)
        nodes.append({
            "name": server.get("name", ""),
            "private_ip": private_ip,
            "probe_ip": _probe_host(server),
            "os": os_type,
            "instance_type": server.get("instance_type"),
            "roles": _role_names(server),
            "zeek": bool(server.get("zeek")),
            "zeek_monitor": bool(server.get("zeek_monitor")),
            "services": expected_services(server),
            "vuln_profiles": vuln_profiles_for_server(server),
            "notes": posture_notes_for_server(server),
        })

    status = operation.get("status")
    if probe and status == "running":
        collect_runtime(nodes)
    else:
        for node in nodes:
            for svc in node["services"]:
                svc["up"] = None

    return {
        "attack_range_id": operation.get("attack_range_id"),
        "name": general.get("attack_range_name") or operation.get("attack_range_name"),
        "template": general.get("name") or operation.get("template_name"),
        "status": status,
        "router_public_ip": general.get("router_public_ip") or operation.get("router_public_ip"),
        "error": operation.get("error"),
        "nodes": nodes,
        "credentials": credentials or [],
        "guacamole": guacamole,
        "endpoints": derive_endpoints(nodes),
        "setup_tokens": nodes_with_setup_tokens(nodes),
        "vuln_count": sum(len(n["vuln_profiles"]) for n in nodes),
    }


def dashboard_page_html() -> str:
    """The served page, read at request time so the UI can be iterated without a restart."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dashboard_page.html")
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


def collected_at() -> str:
    return datetime.now(timezone.utc).isoformat()
