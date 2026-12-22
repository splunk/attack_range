"""Ansible implementation of the guest provisioner.

The gateway role runs first. Server roles run later, once the operator has enabled the VPN,
and they connect to each server's private address. Independent servers are provisioned
together. A server that follows another starts after that play succeeds.
"""

import dataclasses
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

import yaml

from attack_range.application.cyber_range import CyberRange
from attack_range.application.guest_provisioner import GatewayConfig, GuestProvisioner, PeerRequest, SharedPeer
from attack_range.application.operator import NullOperator, Operator
from attack_range.application.provisioner import NullProvisionLog, ProvisionLog, ProvisionerError
from attack_range.application.provisioning_results import RoleResult, ServerProvisioning
from attack_range.domain.entities.server import AnsibleStep, Server
from attack_range_infrastructure.ansible_config import ansible_cfg
from attack_range_infrastructure.command import stop_requested, stream_command
from attack_range_infrastructure.keys import PRIVATE_KEY
from attack_range_infrastructure.provisioning_record import (
    ProvisioningRecord,
    now,
    roles_from_results,
    short_error,
)
from attack_range_infrastructure.storage.home import AttackRangeHome
from attack_range_infrastructure.terraform.wireguard import (
    CLIENT_NAME,
    WireGuardError,
    client_config_with_endpoint,
    listen_port,
    load_gateway,
    next_peer_address,
    prepare_ansible,
)

# The gateway may still be booting. Unreachable attempts wait this long, then count as a failure.
SSH_WAIT = 300
# How long a server play waits for a new guest to accept SSH. Windows guests wait for
# their WinRM timeout instead: they enable WinRM only at the end of their first boot.
GUEST_WAIT = 600
RETRY_PAUSE = 10
SSH_OPTIONS = "-o StrictHostKeyChecking=accept-new -o UserKnownHostsFile=/dev/null -o ConnectTimeout=15"
OUTPUTS_DIR = "outputs"
"""Folder under `ansible/` where each server's published `ar_outputs` are stored."""
RESULTS_DIR = "results"
"""Folder under `ansible/` where the results callback writes each server's role results."""
RESULTS_ENV = "ATTACK_RANGE_RESULTS_DIR"
APPS_ENV = "ATTACK_RANGE_APPS_DIR"
APPS_DIR = Path(__file__).resolve().parent.parent / "apps"
"""`apps/` of the attack_range checkout: licensed Splunk apps, such as Enterprise Security, that roles copy from the controller."""
BUNDLED_ROLES = Path(__file__).resolve().parent / "config" / "roles"
# Homebrew installs GNU tar as gtar. Ansible unarchive rejects macOS BSD tar.
_GNU_TAR_DIRS = ("/opt/homebrew/bin", "/usr/local/bin")
_UNREACHABLE = re.compile(r"unreachable=(\d+)")


class AnsibleGuestProvisioner(GuestProvisioner):
    """Runs the platform WireGuard role, then the roles declared on each server."""

    def __init__(
        self,
        home: AttackRangeHome,
        log: ProvisionLog | None = None,
        operator: Operator | None = None,
    ) -> None:
        self.home = home
        self.log = log or NullProvisionLog()
        self.operator = operator or NullOperator()
        self._gnu_tar_dir: str | None = None

    def provision_gateway(self, cyber_range: CyberRange, public_ip: str) -> GatewayConfig:
        """Deploy the gateway with every stored peer, so a new gateway keeps its shares."""
        range_id = self._range_id(cyber_range)
        config = self._deploy_gateway(cyber_range, public_ip, self._load_peers(range_id))
        path = self.home.wireguard_config(range_id)
        _write_private(path, config)
        return GatewayConfig(text=config, path=path)

    def peers(self, range_id: UUID) -> list[SharedPeer]:
        return [
            dataclasses.replace(peer, config_path=self.home.wireguard_peer_config(range_id, peer.name))
            for peer in self._load_peers(range_id)
        ]

    def add_peer(self, cyber_range: CyberRange, public_ip: str, request: PeerRequest) -> SharedPeer:
        """Give the gateway one more client, then keep its configuration for the person it is for.

        The peer list is written only after the gateway accepted it, so a failed run leaves no share behind.
        """
        range_id = self._range_id(cyber_range)
        current = self._load_peers(range_id)
        if any(peer.name == request.name for peer in current):
            raise ProvisionerError(f"range is already shared with '{request.name}'")
        try:
            address = next_peer_address(
                cyber_range.network.spec.address_space.cidr, [peer.address for peer in current]
            )
        except WireGuardError as error:
            raise ProvisionerError(str(error)) from error
        peer = SharedPeer(
            name=request.name,
            address=address,
            source=request.source,
            added_source=request.added_source,
            created_at=datetime.now(UTC).isoformat(timespec="seconds"),
        )
        peers = [*current, peer]
        self._deploy_gateway(cyber_range, public_ip, peers)
        fetched = self.home.wireguard_config(range_id).parent / "client_configs" / f"{peer.name}.conf"
        config = self._client_config(fetched, public_ip, cyber_range)
        path = self.home.wireguard_peer_config(range_id, peer.name)
        _write_private(path, config)
        self._save_peers(range_id, peers)
        return dataclasses.replace(peer, config_path=path)

    def remove_peer(self, cyber_range: CyberRange, public_ip: str, name: str) -> None:
        """Take the peer off the gateway and delete its keys there and its configuration here."""
        range_id = self._range_id(cyber_range)
        current = self._load_peers(range_id)
        if not any(peer.name == name for peer in current):
            raise ProvisionerError(f"range is not shared with '{name}'")
        remaining = [peer for peer in current if peer.name != name]
        self._deploy_gateway(cyber_range, public_ip, remaining, revoked=(name,))
        self._save_peers(range_id, remaining)
        directory = self.home.wireguard_config(range_id).parent
        for stale in (self.home.wireguard_peer_config(range_id, name), directory / "client_configs" / f"{name}.conf"):
            stale.unlink(missing_ok=True)

    def _deploy_gateway(
        self,
        cyber_range: CyberRange,
        public_ip: str,
        peers: list[SharedPeer],
        revoked: tuple[str, ...] = (),
    ) -> str:
        """Run the gateway role for the operator and `peers`. Returns the operator's client configuration."""
        range_id = self._range_id(cyber_range)
        key = self._key(cyber_range)
        try:
            server = load_gateway(cyber_range.provider)[0]
        except WireGuardError as error:
            raise ProvisionerError(str(error)) from error
        directory = self.home.wireguard_config(range_id).parent
        try:
            prepare_ansible(
                directory,
                host=public_ip,
                username=server.spec.access.username,
                key_path=key,
                server=server,
                address_space=cyber_range.network.spec.address_space.cidr,
                endpoint=public_ip,
                provider=cyber_range.provider,
                peers=[(peer.name, peer.address) for peer in peers],
                revoked=revoked,
            )
        except WireGuardError as error:
            raise ProvisionerError(str(error)) from error
        self._ansible(directory, "deploy", retry=True)
        self._ansible(directory, "get_config", retry=False)
        return self._client_config(directory / "client_configs" / f"{CLIENT_NAME}.conf", public_ip, cyber_range)

    def _client_config(self, fetched: Path, public_ip: str, cyber_range: CyberRange) -> str:
        if not fetched.is_file():
            raise ProvisionerError(f"wireguard client config was not fetched to {fetched}")
        try:
            server = load_gateway(cyber_range.provider)[0]
            return client_config_with_endpoint(fetched.read_text(), public_ip, listen_port(server))
        except WireGuardError as error:
            raise ProvisionerError(str(error)) from error

    def _load_peers(self, range_id: UUID) -> list[SharedPeer]:
        path = self.home.wireguard_peers_file(range_id)
        if not path.is_file():
            return []
        try:
            entries = yaml.safe_load(path.read_text()) or []
            return [
                SharedPeer(
                    name=str(entry["name"]),
                    address=str(entry["address"]),
                    source=str(entry["source"]),
                    added_source=bool(entry.get("added_source", False)),
                    created_at=str(entry.get("created_at", "")),
                )
                for entry in entries
            ]
        except (yaml.YAMLError, KeyError, TypeError) as error:
            raise ProvisionerError(f"cannot read the shared peers in {path}: {error}") from error

    def _save_peers(self, range_id: UUID, peers: list[SharedPeer]) -> None:
        path = self.home.wireguard_peers_file(range_id)
        entries = [
            {
                "name": peer.name,
                "address": peer.address,
                "source": peer.source,
                "added_source": peer.added_source,
                "created_at": peer.created_at,
            }
            for peer in peers
        ]
        _write_private(path, yaml.safe_dump(entries, sort_keys=False))

    @staticmethod
    def _range_id(cyber_range: CyberRange) -> UUID:
        if cyber_range.id is None:
            raise ProvisionerError(f"cyber range '{cyber_range.name}' has no id")
        return cyber_range.id

    def existing_gateway(self, cyber_range: CyberRange) -> GatewayConfig | None:
        """The client configuration written by an earlier build, when it is still on disk."""
        if cyber_range.id is None:
            return None
        path = self.home.wireguard_config(cyber_range.id)
        if not path.is_file():
            return None
        text = path.read_text()
        if not text.strip():
            return None
        return GatewayConfig(text=text, path=path)

    def vpn_reaches(self, address: str) -> bool:
        """The gateway's private address answers only when the tunnel is up."""
        try:
            with socket.create_connection((address, 22), timeout=3):
                return True
        except OSError:
            return False

    def provision_servers(self, cyber_range: CyberRange, addresses: dict[str, str]) -> None:
        """Run the plays of the servers in `addresses` and record each one in `provisioning.yaml`."""
        servers = [server for server in cyber_range.servers if server.metadata.name in addresses]
        if not servers:
            return
        if cyber_range.id is None:
            raise ProvisionerError(f"cyber range '{cyber_range.name}' has no id")
        record = ProvisioningRecord(self.home.provisioning_file(cyber_range.id))
        started = now()
        record.put(*(
            ServerProvisioning(
                server=server.metadata.name,
                status="pending",
                started_at=started,
                roles=tuple(RoleResult(role=role, status="not_run") for role in _declared_roles(server)),
            )
            for server in servers
        ))
        try:
            self._provision_servers(cyber_range, servers, addresses, record)
        except BaseException as error:
            _settle(record, [server.metadata.name for server in servers], error)
            raise

    def provisioning(self, range_id: UUID) -> dict[str, ServerProvisioning]:
        return ProvisioningRecord(self.home.provisioning_file(range_id)).load()

    def _provision_servers(
        self,
        cyber_range: CyberRange,
        servers: list[Server],
        addresses: dict[str, str],
        record: ProvisioningRecord,
    ) -> None:
        assert cyber_range.id is not None
        key = self._key(cyber_range)
        directory = self.home.range_dir(cyber_range.id) / "ansible"
        directory.mkdir(parents=True, exist_ok=True)
        if _stages_archives_on_controller(servers):
            self._require_gnu_tar()
        steps = _role_steps(servers)
        outputs = directory / OUTPUTS_DIR
        outputs.mkdir(exist_ok=True)
        (directory / RESULTS_DIR).mkdir(exist_ok=True)
        for server in servers:
            (outputs / f"{server.metadata.name}.json").unlink(missing_ok=True)
        _write_server_play(directory, servers, addresses, key)
        collections = _collections(servers)
        if collections:
            self._play(
                directory,
                ["ansible-galaxy", "collection", "install", *collections, "-p", "collections"],
                f"ansible-galaxy collection install {' '.join(collections)}",
            )
        for step in steps:
            self._install_role(directory, step)
        names = [server.metadata.name for server in servers]
        after = {server.metadata.name: _follows(server) for server in servers}
        _check_follows(after, {server.metadata.name for server in cyber_range.servers})
        if len(servers) == 1:
            self._play_server(
                directory,
                servers[0],
                ["ansible-playbook", "-i", "inventory.yml", "provision.yml"],
                "ansible-playbook servers",
                record,
            )
            return
        self._provision_together(directory, {server.metadata.name: server for server in servers}, names, after, record)

    def _play_server(
        self,
        directory: Path,
        server: Server,
        command: list[str],
        title: str,
        record: ProvisioningRecord,
        log: ProvisionLog | None = None,
    ) -> None:
        """Run one server's play and record its outcome and the result of each of its roles."""
        name = server.metadata.name
        results = directory / RESULTS_DIR / f"{name}.json"
        results.unlink(missing_ok=True)
        declared = _declared_roles(server)
        record.change(name, status="running", started_at=now())
        attempts = _Attempts()
        try:
            self._play(directory, command, title, log, attempts)
        except BaseException as error:
            roles, play_error = roles_from_results(declared, results)
            record.change(
                name,
                status="failed",
                finished_at=now(),
                attempts=attempts.count,
                roles=roles,
                error=_failure(roles, play_error, error),
            )
            raise
        roles, _ = roles_from_results(declared, results)
        record.change(name, status="succeeded", finished_at=now(), attempts=attempts.count, roles=roles, error=None)

    def server_outputs(self, cyber_range: CyberRange) -> dict[str, dict[str, Any]]:
        """Read `ansible/outputs/<server>.json`, written by the play of each server that lists outputs."""
        if cyber_range.id is None:
            return {}
        directory = self.home.range_dir(cyber_range.id) / "ansible" / OUTPUTS_DIR
        found: dict[str, dict[str, Any]] = {}
        for server in cyber_range.servers:
            path = directory / f"{server.metadata.name}.json"
            if not path.is_file():
                continue
            try:
                data = json.loads(path.read_text())
            except json.JSONDecodeError as error:
                raise ProvisionerError(f"server '{server.metadata.name}' outputs are not JSON: {error}") from error
            if not isinstance(data, dict):
                raise ProvisionerError(f"server '{server.metadata.name}' ar_outputs is not a mapping")
            found[server.metadata.name] = data
        return found

    def _require_gnu_tar(self) -> None:
        """Ansible unpacks Splunk app archives on the controller, which needs GNU tar.

        On macOS the system tar is BSD tar. Stop and tell the operator how to install
        GNU tar rather than installing it for them.
        """
        path = os.environ.get("PATH", "")
        binary = _gnu_tar(os.environ.copy())
        if binary is None:
            install = "brew install gnu-tar" if sys.platform == "darwin" else "install GNU tar from your distribution"
            raise ProvisionerError(f"GNU tar is required to unpack Splunk apps on the controller. Install it with: {install}")
        directory = str(binary.parent)
        if directory not in path.split(os.pathsep):
            self._gnu_tar_dir = directory

    def _install_role(self, directory: Path, step: AnsibleStep) -> None:
        """Install one role from the repo, Ansible Galaxy, or the git repository on the step."""
        bundled = BUNDLED_ROLES / step.role / "tasks" / "main.yml"
        if step.repository is None and bundled.is_file():
            _link_role(directory, step.role, bundled.parent.parent)
            return
        if step.repository is None:
            self._play(
                directory,
                ["ansible-galaxy", "install", step.role, "-p", "roles"],
                f"ansible-galaxy install {step.role}",
            )
            return
        checkout = directory / "src" / step.role
        if checkout.exists():
            shutil.rmtree(checkout)
        command = ["git", "clone", "--depth", "1"]
        if step.revision is not None:
            command.extend(["--branch", step.revision])
        command.extend([str(step.repository), str(checkout)])
        label = f"git clone {step.role}" if step.revision is None else f"git clone {step.role} {step.revision}"
        self._play(directory, command, label)
        source = checkout / step.role_path if step.role_path else checkout
        if not (source / "tasks").is_dir():
            raise ProvisionerError(f"role '{step.role}' has no tasks directory at {source}")
        _link_role(directory, step.role, source)

    def _key(self, cyber_range: CyberRange) -> Path:
        if cyber_range.id is None:
            raise ProvisionerError(f"cyber range '{cyber_range.name}' has no id")
        key = self.home.keys_dir(cyber_range.id) / PRIVATE_KEY
        if not key.is_file():
            raise ProvisionerError(f"range has no SSH key at {key}")
        return key

    def _ansible(self, directory: Path, action: str, *, retry: bool) -> None:
        """Run one gateway play.

        A failed play is not run again. While `retry` is set, a gateway that does not
        accept SSH yet is tried again until `SSH_WAIT` seconds have passed.
        """
        command = [
            "ansible-playbook", "-i", "inventory.yml", "provision.yml",
            "-e", "@vars.yml", "-e", f"wireguard_action={action}",
        ]
        deadline = time.monotonic() + SSH_WAIT
        title = f"ansible-playbook wireguard {action}"
        while True:
            completed = self._run(directory, command, title)
            if completed.returncode == 0:
                return
            if retry and _host_unreachable(completed) and time.monotonic() < deadline:
                self.log.line("wireguard gateway is not reachable yet, retrying")
                time.sleep(RETRY_PAUSE)
                continue
            raise ProvisionerError(f"could not provision the wireguard gateway: {completed.stdout.strip()}")

    def _provision_together(
        self,
        directory: Path,
        servers: dict[str, Server],
        names: list[str],
        after: dict[str, list[str]],
        record: ProvisioningRecord,
    ) -> None:
        """Run one playbook per server. Independent servers run together.

        A server listed in `after` starts once the servers it follows have succeeded.
        A failed server keeps the servers that follow it from starting.
        """
        pending = list(names)
        done: set[str] = set()
        failed: set[str] = set()
        errors: list[BaseException] = []
        selected = set(names)
        while pending:
            ready: list[str] = []
            waiting: list[str] = []
            for name in pending:
                deps = [dep for dep in after.get(name, []) if dep in selected]
                if any(dep in failed for dep in deps):
                    failed.add(name)
                    blocker = next(dep for dep in deps if dep in failed)
                    message = f"ansible-playbook {name} did not start because {blocker} failed"
                    record.change(name, status="not_started", finished_at=now(), error=message)
                    errors.append(ProvisionerError(message))
                    continue
                if all(dep in done for dep in deps):
                    ready.append(name)
                else:
                    waiting.append(name)
            if not ready:
                if waiting:
                    message = f"provisioning order has a cycle among {', '.join(waiting)}"
                    for name in waiting:
                        record.change(name, status="not_started", finished_at=now(), error=message)
                    errors.append(ProvisionerError(message))
                break
            for name, error in self._provision_wave(directory, [servers[name] for name in ready], record).items():
                failed.add(name)
                errors.append(error)
            done.update(name for name in ready if name not in failed)
            pending = waiting
        if errors:
            raise ProvisionerError("\n".join(str(error) for error in errors))

    def _provision_wave(
        self, directory: Path, servers: list[Server], record: ProvisioningRecord
    ) -> dict[str, BaseException]:
        """Run these plays at the same time. Return the failures, keyed by server name."""
        errors: dict[str, BaseException] = {}
        errors_lock = threading.Lock()

        def run(server: Server) -> None:
            name = server.metadata.name
            try:
                self._play_server(
                    directory,
                    server,
                    ["ansible-playbook", "-i", "inventory.yml", "provision.yml", "--limit", name],
                    f"ansible-playbook {name}",
                    record,
                    log=_PrefixedLog(self.log, name),
                )
            except Exception as error:
                with errors_lock:
                    errors[name] = error

        with ThreadPoolExecutor(max_workers=len(servers)) as pool:
            futures = [pool.submit(run, server) for server in servers]
            for future in futures:
                future.result()
        return errors

    def _play(
        self,
        directory: Path,
        command: list[str],
        title: str,
        log: ProvisionLog | None = None,
        attempts: "_Attempts | None" = None,
    ) -> None:
        """Run one command once. Raise when it fails."""
        if attempts is not None:
            attempts.count += 1
        completed = self._run(directory, command, title, log)
        if completed.returncode != 0:
            raise ProvisionerError(f"{title} failed: {completed.stdout.strip()}")

    def _run(
        self, directory: Path, command: list[str], title: str, log: ProvisionLog | None = None
    ) -> subprocess.CompletedProcess[str]:
        """Run one Ansible command. It keeps running until it exits, even when it prints nothing."""
        environment = os.environ.copy()
        environment["ANSIBLE_NOCOLOR"] = "1"
        environment["ANSIBLE_FORCE_COLOR"] = "0"
        # Ansible writes each line and leaves the flush to the terminal. A pipe
        # keeps those lines until the buffer fills.
        environment["PYTHONUNBUFFERED"] = "1"
        environment[RESULTS_ENV] = str(directory / RESULTS_DIR)
        environment.setdefault(APPS_ENV, str(APPS_DIR))
        if self._gnu_tar_dir:
            path = environment.get("PATH", "")
            if self._gnu_tar_dir not in path.split(os.pathsep):
                environment["PATH"] = self._gnu_tar_dir + (os.pathsep + path if path else "")
        sink = log or self.log
        self.log.line(title)
        try:
            return stream_command(command, directory, sink, environment)
        except FileNotFoundError as error:
            raise ProvisionerError(f"{command[0]} is required to provision guests") from error


@dataclasses.dataclass
class _Attempts:
    """How many times a play ran."""

    count: int = 0


def _declared_roles(server: Server) -> list[str]:
    return [step.role for step in server.spec.provisioning if isinstance(step, AnsibleStep)]


def _failure(roles: tuple[RoleResult, ...], play_error: str | None, error: BaseException) -> str:
    """Why a server failed: the failed role and task when the callback saw them, else the play output."""
    for role in roles:
        if role.status == "failed":
            task = f" / {role.failed_task}" if role.failed_task else ""
            return short_error(f"{role.role}{task}: {role.error or 'failed'}")
    if play_error:
        return short_error(play_error)
    if isinstance(error, KeyboardInterrupt):
        return "interrupted"
    return short_error(str(error) or type(error).__name__)


def _settle(record: ProvisioningRecord, names: list[str], error: BaseException) -> None:
    """After a run stopped, leave no selected server pending or running."""
    try:
        current = record.load()
    except ProvisionerError:
        return
    reason = "interrupted" if isinstance(error, KeyboardInterrupt) else short_error(str(error) or type(error).__name__)
    for name in names:
        entry = current.get(name)
        if entry is None or entry.finished:
            continue
        if entry.status == "pending":
            record.change(name, status="not_started", finished_at=now(), error=f"provisioning stopped before this server started: {reason}")
        else:
            record.change(name, status="failed", finished_at=now(), error=reason)


def _write_private(path: Path, text: str) -> None:
    """Write a file that holds WireGuard keys: only the owner may read it or its folder."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.parent.chmod(0o700)
    path.write_text(text)
    path.chmod(0o600)


class _PrefixedLog(ProvisionLog):
    """Marks each line with the server it came from when several plays run together."""

    def __init__(self, inner: ProvisionLog, name: str) -> None:
        self._inner = inner
        self._name = name

    def line(self, text: str) -> None:
        self._inner.line(f"[{self._name}] {text}")

    def stop_requested(self) -> bool:
        return stop_requested(self._inner)


def _gnu_tar(environment: dict[str, str]) -> Path | None:
    """Return a GNU tar binary from PATH or the usual Homebrew locations."""
    directories = [directory for directory in environment.get("PATH", "").split(os.pathsep) if directory]
    for directory in (*directories, *_GNU_TAR_DIRS):
        for name in ("gtar", "tar"):
            binary = Path(directory) / name
            if not binary.is_file():
                continue
            if name == "gtar" or _tar_is_gnu(binary):
                return binary
    return None


def _tar_is_gnu(binary: Path) -> bool:
    try:
        completed = subprocess.run(
            [str(binary), "--version"], capture_output=True, text=True, timeout=5, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return "gnu tar" in f"{completed.stdout}{completed.stderr}".lower()


def _stages_archives_on_controller(servers: list[Server]) -> bool:
    """The Splunk app tasks unpack archives on the controller."""
    for server in servers:
        for step in server.spec.provisioning:
            if not isinstance(step, AnsibleStep):
                continue
            if step.vars.get("deployment_task") == "configure_apps.yml":
                return True
    return False


def _link_role(directory: Path, name: str, source: Path) -> None:
    """Expose one role directory under the playbook's roles path."""
    roles = directory / "roles"
    roles.mkdir(parents=True, exist_ok=True)
    installed = roles / name
    if installed.is_symlink() or installed.is_file():
        installed.unlink()
    elif installed.exists():
        shutil.rmtree(installed)
    installed.symlink_to(source.resolve(), target_is_directory=True)


def _connection(server: Server, address: str, key: Path) -> dict[str, object]:
    """Ansible connection variables from `access`.

    Linux guests escalate with `ansible_become` on the host. A play-level `become`
    would also apply to tasks a role delegates to localhost, and the controller
    has no sudo password.
    """
    access = server.spec.access
    host: dict[str, object] = {"ansible_host": address, "ansible_user": access.username}
    if access.winrm is None:
        host["ansible_become"] = True
    if access.ssh_key is not None:
        host["ansible_ssh_private_key_file"] = str(key if access.ssh_key == "range" else Path(access.ssh_key))
        host["ansible_ssh_common_args"] = SSH_OPTIONS
        return host
    host["ansible_password"] = access.password
    winrm = access.winrm
    if winrm is None:
        return host
    host.update({
        "ansible_connection": "winrm",
        "ansible_port": winrm.port,
        "ansible_winrm_scheme": winrm.scheme,
        "ansible_winrm_transport": winrm.transport,
        "ansible_winrm_server_cert_validation": winrm.cert_validation,
        "ansible_winrm_operation_timeout_sec": winrm.timeout_seconds,
        "ansible_winrm_read_timeout_sec": winrm.timeout_seconds * 2,
        "ansible_winrm_connection_timeout": winrm.timeout_seconds,
    })
    if winrm.scheme == "http":
        host["ansible_winrm_message_encryption"] = "never"
    return host


def _host_unreachable(completed: subprocess.CompletedProcess[str]) -> bool:
    """Return whether Ansible failed because the host did not accept SSH."""
    if completed.returncode == 3 or "Failed to connect to the host via ssh" in completed.stdout:
        return True
    match = _UNREACHABLE.search(completed.stdout)
    return match is not None and match.group(1) != "0"


def _role_source(step: AnsibleStep) -> tuple[str | None, str | None, str | None]:
    """The checkout a step names. The role is installed once from this source."""
    repository = None if step.repository is None else str(step.repository)
    return repository, step.revision, step.role_path


def _follows(server: Server) -> list[str]:
    """Servers this guest waits for, in first-use order."""
    names: list[str] = []
    for step in server.spec.provisioning:
        if isinstance(step, AnsibleStep):
            for name in step.after:
                if name not in names:
                    names.append(name)
    return names


def _check_follows(after: dict[str, list[str]], known: set[str]) -> None:
    """Reject a dependency that names the server itself, an unknown server, or a cycle."""
    for name, deps in after.items():
        if name in deps:
            raise ProvisionerError(f"server '{name}' cannot follow itself")
        for dep in deps:
            if dep not in known:
                raise ProvisionerError(f"server '{name}' follows unknown server '{dep}'")
    visiting: set[str] = set()
    visited: set[str] = set()

    def walk(name: str) -> None:
        if name in visited:
            return
        if name in visiting:
            raise ProvisionerError(f"servers follow each other in a cycle at '{name}'")
        visiting.add(name)
        for dep in after.get(name, []):
            if dep in after:
                walk(dep)
        visiting.remove(name)
        visited.add(name)

    for name in after:
        walk(name)


def _role_steps(servers: list[Server]) -> list[AnsibleStep]:
    """Ansible steps, in first-use order, with the same role name kept once.

    A later step may repeat the role. Its repository, revision, and rolePath must match
    the first declaration, which is the one that is installed.
    """
    steps: list[AnsibleStep] = []
    chosen: dict[str, AnsibleStep] = {}
    for server in servers:
        for step in server.spec.provisioning:
            if not isinstance(step, AnsibleStep):
                raise ProvisionerError(
                    f"server '{server.metadata.name}' provisioning step '{step.type}' is not supported"
                )
            earlier = chosen.get(step.role)
            if earlier is None:
                chosen[step.role] = step
                steps.append(step)
                continue
            if _role_source(earlier) != _role_source(step):
                raise ProvisionerError(
                    f"role '{step.role}' is used twice with different repository, revision, or rolePath"
                )
    return steps


def _collections(servers: list[Server]) -> list[str]:
    """Collection names, in first-use order, with duplicates removed.

    A role can run twice with different variables, so this reads every step.
    """
    names: list[str] = []
    for server in servers:
        for step in server.spec.provisioning:
            if not isinstance(step, AnsibleStep):
                continue
            for name in step.collections:
                if name not in names:
                    names.append(name)
    return names


def _store_outputs_task(directory: Path, name: str) -> dict[str, object]:
    """Copy the `ar_outputs` fact the roles set to `outputs/<server>.json` on the controller."""
    return {
        "name": "Store attack range outputs",
        "ansible.builtin.copy": {
            "content": "{{ ar_outputs | default({}) | to_json }}",
            "dest": str(directory / OUTPUTS_DIR / f"{name}.json"),
            "mode": "0600",
        },
        "delegate_to": "localhost",
        "become": False,
        # A delegated task keeps the guest's interpreter unless it is set again.
        "vars": {"ansible_python_interpreter": "{{ ansible_playbook_python }}"},
    }


def _wait_tasks(server: Server) -> list[dict[str, object]]:
    """Wait until the guest accepts connections, then gather facts.

    A guest added by `update` is provisioned as soon as Terraform creates it, while it
    may still be booting. Without the wait, the first connection is refused.
    """
    winrm = server.spec.access.winrm
    timeout = GUEST_WAIT if winrm is None else max(GUEST_WAIT, winrm.timeout_seconds)
    return [
        {
            "name": "Wait for the server to accept connections",
            "ansible.builtin.wait_for_connection": {"delay": 0, "sleep": RETRY_PAUSE, "timeout": timeout},
        },
        {"name": "Gather facts", "ansible.builtin.setup": {}},
    ]


def _write_server_play(directory: Path, servers: list[Server], addresses: dict[str, str], key: Path) -> None:
    hosts: dict[str, dict[str, object]] = {}
    children: dict[str, dict[str, dict[str, object]]] = {}
    plays = []
    for server in servers:
        host = _connection(server, addresses[server.metadata.name], key)
        roles = []
        modes = {
            step.connection or "ssh"
            for step in server.spec.provisioning
            if isinstance(step, AnsibleStep)
        }
        if len(modes) > 1:
            raise ProvisionerError(f"server '{server.metadata.name}' mixes ssh and local provisioning")
        local = modes == {"local"}
        if local:
            host["ansible_connection"] = "local"
            host["ansible_python_interpreter"] = sys.executable
            host.pop("ansible_become", None)
            host.pop("ansible_ssh_private_key_file", None)
            host.pop("ansible_ssh_common_args", None)
        for step in server.spec.provisioning:
            assert isinstance(step, AnsibleStep)
            if "ansible_python_interpreter" in step.vars and not local:
                host["ansible_python_interpreter"] = step.vars["ansible_python_interpreter"]
            for group in step.groups:
                group_hosts = children.setdefault(group, {"hosts": {}})["hosts"]
                group_hosts[server.metadata.name] = {}
            role: dict[str, object] = {"role": step.role, **step.vars}
            if step.environment:
                role["environment"] = step.environment
            roles.append(role)
        hosts[server.metadata.name] = host
        play: dict[str, object] = {"hosts": server.metadata.name, "roles": roles}
        if any(step.outputs for step in server.spec.provisioning if isinstance(step, AnsibleStep)):
            play["post_tasks"] = [_store_outputs_task(directory, server.metadata.name)]
        if local:
            play["connection"] = "local"
            play["gather_facts"] = False
            play["become"] = False
        else:
            play["gather_facts"] = False
            play["pre_tasks"] = _wait_tasks(server)
        plays.append(play)
    all_group: dict[str, object] = {"hosts": hosts}
    if children:
        all_group["children"] = children
    inventory = {"all": all_group}
    (directory / "ansible.cfg").write_text(
        ansible_cfg(directory / "roles", directory / "collections", record_results=True)
    )
    (directory / "inventory.yml").write_text(yaml.safe_dump(inventory, sort_keys=False))
    play = directory / "provision.yml"
    play.write_text(yaml.safe_dump(plays, sort_keys=False))
    play.chmod(0o600)
