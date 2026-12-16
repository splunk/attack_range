import os
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Optional

from rich.console import Console
from rich.markup import escape
from rich.measure import Measurement
from rich.table import Table
from rich.theme import Theme

from attack_range.application.cyber_range import CyberRange
from attack_range.application.guest_provisioner import SharedPeer
from attack_range.application.provisioner import ProvisionLog
from attack_range.domain.entities.range_record import RangeRecord
from attack_range.domain.entities.server import Server
from attack_range.domain.entities.server_binding import (
    AwsServerBindingSpec,
    AzureServerBindingSpec,
    GcpServerBindingSpec,
    ServerBinding,
    VmwareServerBindingSpec,
)
from attack_range.domain.value_objects.range_state import RangeState
from attack_range.use_cases.delete_image import DeleteUploadedImageOutputBoundary, DeleteUploadedImageOutputDto
from attack_range.use_cases.get_range import GetRangeOutputBoundary, GetRangeOutputDto
from attack_range.use_cases.list_images import ListUploadedImagesOutputBoundary, ListUploadedImagesOutputDto
from attack_range.use_cases.list_ranges import ListRangesOutputBoundary, ListRangesOutputDto
from attack_range.use_cases.provision import ProvisionOutputBoundary, ProvisionOutputDto
from attack_range.use_cases.fail_stale_builds import FailStaleBuildsOutputBoundary, FailStaleBuildsOutputDto
from attack_range.use_cases.prune_ranges import PruneRangesOutputBoundary, PruneRangesOutputDto
from attack_range.use_cases.upload_image import UploadImageOutputBoundary, UploadImageOutputDto

_THEME = Theme(
    {
        "error": "bold red",
        "ok": "bold green",
        "path": "bold cyan",
        "field": "bold",
        "summary": "dim",
    }
)

_DONE = {"build": "built", "destroy": "destroyed", "update": "updated", "share": "shared", "unshare": "unshared", "stop": "stopped", "provision": "provisioned"}


def _console(stderr: bool = False, width: Optional[int] = None) -> Console:
    return Console(stderr=stderr, width=width, theme=_THEME, soft_wrap=True, highlight=False, emoji=False)


class CliUploadPresenter(UploadImageOutputBoundary):
    """Print the managed image id, or the reason the upload failed."""

    def __init__(self) -> None:
        self._out = _console()
        self._err = _console(stderr=True)
        self.presented: Optional[UploadImageOutputDto] = None

    def present(self, output_dto: UploadImageOutputDto) -> None:
        self.presented = output_dto
        name = escape(output_dto.path.name)
        if not output_dto.success:
            self._err.print()
            self._err.print(f"[error]✗[/] [path]{name}[/]  [error]{escape(output_dto.error or 'failed')}[/]")
            return
        self._out.print()
        self._out.print(f"[ok]✓[/] [path]{name}[/] [summary]on azure[/]  [ok]uploaded[/]")
        self._out.print(f"  [field]image[/]  {output_dto.image_name}")
        self._out.print(f"  [field]group[/]  {output_dto.resource_group}")
        self._out.print(f"  [field]id[/]     {output_dto.image_id}")
        if output_dto.error:
            self._err.print(f"[error]{escape(output_dto.error)}[/]")


class CliDeleteImagePresenter(DeleteUploadedImageOutputBoundary):
    """Print the deleted image, or the reason it was not deleted."""

    def __init__(self) -> None:
        self._out = _console()
        self._err = _console(stderr=True)
        self.presented: Optional[DeleteUploadedImageOutputDto] = None

    def present(self, output_dto: DeleteUploadedImageOutputDto) -> None:
        self.presented = output_dto
        if not output_dto.success:
            self._err.print()
            self._err.print(f"[error]✗[/]  [error]{escape(output_dto.error or 'failed')}[/]")
            return
        self._out.print()
        self._out.print(f"[ok]✓[/] [path]{escape(output_dto.name)}[/]  [ok]deleted[/]")
        self._out.print(f"  [field]group[/]  {escape(output_dto.resource_group)}")
        self._out.print(f"  [field]id[/]     {escape(output_dto.image_id)}")


class CliImageListPresenter(ListUploadedImagesOutputBoundary):
    """Print the images uploaded from this machine."""

    def __init__(self) -> None:
        self._out = _console()
        self._err = _console(stderr=True)
        self.presented: Optional[ListUploadedImagesOutputDto] = None

    def present(self, output_dto: ListUploadedImagesOutputDto) -> None:
        self.presented = output_dto
        if output_dto.error:
            self._err.print(f"[error]{escape(output_dto.error)}[/]")
            return
        if not output_dto.images:
            self._out.print(
                "[summary]No uploaded images. Create one with "
                "`attack-range upload azure VHD --region REGION`.[/]"
            )
            return
        for image in output_dto.images:
            self._out.print()
            self._out.print(f"[path]{escape(image.name)}[/] [summary]on {escape(image.provider)}[/]")
            self._out.print(f"  [field]region[/]     {escape(image.region)}")
            self._out.print(f"  [field]os[/]         {escape(image.os_type)}")
            self._out.print(f"  [field]generation[/] {escape(image.generation)}")
            self._out.print(f"  [field]group[/]      {escape(image.resource_group)}")
            self._out.print(f"  [field]source[/]     {escape(image.source)}")
            self._out.print(f"  [field]uploaded[/]   {escape(image.uploaded_at)}")
            self._out.print(f"  [field]id[/]         {escape(image.image_id)}")


class CliProvisionLog(ProvisionLog):
    """Print the provisioner's live output dimmed, so the result stands out after it."""

    def __init__(self, console: Optional[Console] = None) -> None:
        self._console = console if console is not None else _console()

    def line(self, text: str) -> None:
        self._console.print(f"[summary]{escape(text)}[/]")


class CliProvisionPresenter(ProvisionOutputBoundary):
    """Print the result of build, update, or destroy and keep the presented value."""

    def __init__(self) -> None:
        self._out = _console()
        self._err = _console(stderr=True)
        self._presented: Optional[ProvisionOutputDto] = None

    def present(self, dto: ProvisionOutputDto) -> None:
        self._presented = dto
        subject = escape(dto.cyber_range or str(dto.location or dto.range_id))
        provider = f" [summary]on {dto.provider}[/]" if dto.provider else ""
        range_id = f"\n  [field]id[/]     {dto.range_id}" if dto.range_id and dto.cyber_range else ""
        state = f"\n  [field]state[/]  {_state(dto.state)}" if dto.state else ""

        if not dto.success:
            self._err.print()
            self._err.print(
                f"[error]✗[/] [path]{subject}[/]{provider}  [error]{escape(dto.error or 'failed')}[/]{range_id}{state}"
            )
            _print_changes(self._err, dto.changes)
            return

        done = "unchanged" if dto.action == "update" and not dto.changes else _DONE[dto.action]
        self._out.print()
        self._out.print(f"[ok]✓[/] [path]{subject}[/]{provider}  [ok]{done}[/]{range_id}")
        _print_changes(self._out, dto.changes)
        servers = dto.outputs.get("servers")
        if dto.action == "build" and isinstance(servers, dict) and servers:
            self._out.print(_servers_table(servers))
        services = dto.outputs.get("services")
        if dto.action in ("build", "update") and isinstance(services, dict) and services:
            for name, entry in services.items():
                url = entry.get("url") if isinstance(entry, dict) else None
                if url:
                    self._out.print(f"  [field]{escape(name)}[/]  {escape(str(url))}")
        if dto.peer is not None:
            _print_share(self._out, dto.action, dto.peer)

    def get_presented_value(self) -> Optional[ProvisionOutputDto]:
        return self._presented


class CliListPresenter(ListRangesOutputBoundary):
    """Print the registered ranges as a table."""

    def __init__(self) -> None:
        self._out = _console()
        self._presented: Optional[ListRangesOutputDto] = None

    def present(self, dto: ListRangesOutputDto) -> None:
        self._presented = dto
        if not dto.ranges:
            self._out.print("[summary]No cyber ranges. Create one with `attack-range build PATH`.[/]")
        else:
            table = Table(box=None, pad_edge=False, header_style="field")
            table.add_column("id", no_wrap=True, min_width=36)
            table.add_column("name")
            table.add_column("provider", no_wrap=True)
            table.add_column("location")
            table.add_column("state", no_wrap=True)
            table.add_column("updated", no_wrap=True)
            for record in dto.ranges:
                table.add_row(
                    str(record.id),
                    escape(record.name),
                    record.provider,
                    escape(record.location),
                    _state(record.state),
                    record.updated_at.astimezone().strftime("%Y-%m-%d %H:%M"),
                )
            # Piped output keeps every column whole, so it can be grepped and parsed.
            out = self._out
            if not out.is_terminal:
                natural = Measurement.get(out, out.options.update_width(10_000), table).maximum
                out = _console(width=max(out.width, natural))
            out.print(table)
        if dto.hidden:
            noun = "range" if dto.hidden == 1 else "ranges"
            self._out.print(f"[summary]{dto.hidden} destroyed {noun} hidden; show them with --all.[/]")

    def get_presented_value(self) -> Optional[ListRangesOutputDto]:
        return self._presented


class CliGetPresenter(GetRangeOutputBoundary):
    """Print one range: its record, network, servers, and history."""

    def __init__(self) -> None:
        self._out = _console()
        self._err = _console(stderr=True)
        self._presented: Optional[GetRangeOutputDto] = None

    def present(self, dto: GetRangeOutputDto) -> None:
        self._presented = dto
        if not dto.success or dto.record is None:
            self._err.print(f"[error]✗[/] {dto.range_id}  [error]{escape(dto.error or 'not found')}[/]")
            return

        record = dto.record
        self._out.print(f"[path]{escape(record.name)}[/] [summary]on {record.provider}[/]  {_state(record.state)}")
        _field(self._out, "id", str(record.id))
        _field(self._out, "user", record.user_name or "-")
        _field(self._out, "location", record.location)
        _field(self._out, "source", record.source)
        _field(self._out, "local state", "yes" if record.local_state else "no")
        _field(self._out, "created", _when(record.created_at))
        _field(self._out, "updated", _when(record.updated_at))
        if record.error:
            _field(self._out, "error", record.error)
        _print_wireguard(self._out, record, dto.shares)
        if dto.documents_error:
            self._out.print(f"  [error]documents[/]  {escape(dto.documents_error)}")
        elif dto.cyber_range is not None:
            _print_network(self._out, dto.cyber_range)
            _print_range_servers(self._out, dto.cyber_range, record)
            _print_range_services(self._out, dto.cyber_range, record)
        _print_provisioning(self._out, dto)
        _print_files(self._out, dto.files)
        _print_history(self._out, record)

    def get_presented_value(self) -> Optional[GetRangeOutputDto]:
        return self._presented


class CliFailStaleBuildsPresenter(FailStaleBuildsOutputBoundary):
    """Mention ranges that were building for longer than 90 minutes."""

    def __init__(self) -> None:
        self._err = _console(stderr=True)
        self._presented: Optional[FailStaleBuildsOutputDto] = None

    def present(self, dto: FailStaleBuildsOutputDto) -> None:
        self._presented = dto
        for record in dto.failed:
            self._err.print(
                f"[summary]Marked {escape(record.name)} {record.id} as build_failed "
                "after building for longer than 90 minutes.[/]"
            )

    def get_presented_value(self) -> Optional[FailStaleBuildsOutputDto]:
        return self._presented


class CliPrunePresenter(PruneRangesOutputBoundary):
    """Mention deleted ranges on stderr, so the output of the command itself stays clean."""

    def __init__(self) -> None:
        self._err = _console(stderr=True)
        self._presented: Optional[PruneRangesOutputDto] = None

    def present(self, dto: PruneRangesOutputDto) -> None:
        self._presented = dto
        if dto.deleted:
            noun = "range" if len(dto.deleted) == 1 else "ranges"
            if dto.older_than == timedelta(0):
                detail = f"Deleted {len(dto.deleted)} destroyed {noun}."
            else:
                detail = (
                    f"Deleted {len(dto.deleted)} {noun} destroyed more than {dto.older_than.days} days ago."
                )
            self._err.print(f"[summary]{detail}[/]")
        for range_id, reason in dto.failed.items():
            self._err.print(f"[error]Could not delete destroyed range {range_id}:[/] {escape(reason)}")

    def get_presented_value(self) -> Optional[PruneRangesOutputDto]:
        return self._presented


_STATE_STYLE = {
    RangeState.WAIT_FOR_VPN: "summary",
    RangeState.BUILT: "ok",
    RangeState.BUILD_FAILED: "error",
    RangeState.DESTROY_FAILED: "error",
    RangeState.DESTROYED: "summary",
}


def _field(console: Console, label: str, value: str) -> None:
    console.print(f"  [field]{label:<11}[/] {escape(value)}")


def _when(moment: Any) -> str:
    return moment.astimezone().strftime("%Y-%m-%d %H:%M")


def _print_wireguard(console: Console, record: RangeRecord, shares: tuple[SharedPeer, ...] = ()) -> None:
    wireguard = record.outputs.get("wireguard")
    if not isinstance(wireguard, dict) or not wireguard.get("public_ip"):
        return
    console.print()
    console.print("[field]wireguard[/]")
    _field(console, "endpoint", f"{wireguard['public_ip']}:51820")
    if wireguard.get("client_config"):
        _field(console, "config", str(wireguard["client_config"]))
    if not shares:
        return
    table = Table(box=None, pad_edge=False, header_style="field")
    for column in ("shared with", "address", "source", "config"):
        table.add_column(column)
    for peer in shares:
        table.add_row(
            escape(peer.name),
            peer.address,
            peer.source,
            escape(str(peer.config_path)) if peer.config() is not None else "-",
        )
    _fit(console, table).print(table)


def _print_share(console: Console, action: str, peer: SharedPeer) -> None:
    if action == "unshare":
        _field(console, "revoked", f"{escape(peer.name)}  {peer.address}")
        return
    opened = "  [summary](added to the perimeter)[/]" if peer.added_source else ""
    _field(console, "shared with", escape(peer.name))
    _field(console, "address", peer.address)
    _field(console, "source", f"{peer.source}{opened}")
    if peer.config_path is not None:
        _field(console, "config", escape(str(peer.config_path)))
        console.print(
            f"[summary]Send this file to {escape(peer.name)} over a private channel. "
            "It holds their private key. Revoke it with `attack-range unshare`.[/]"
        )


def _print_network(console: Console, cyber_range: CyberRange) -> None:
    network = cyber_range.network
    console.print()
    console.print(
        f"[field]network[/]  {escape(network.metadata.name)}  [summary]{network.spec.address_space.cidr}[/]"
    )
    table = Table(box=None, pad_edge=False, header_style="field")
    for column in ("segment", "zone", "cidr"):
        table.add_column(column)
    for segment in network.spec.segments:
        cidr = segment.cidr if segment.cidr is not None else network.spec.segment_cidrs()[segment.name]
        table.add_row(escape(segment.name), escape(segment.zone), str(cidr))
    _fit(console, table).print(table)
    if network.spec.gateways:
        described = ", ".join(_gateway(gateway) for gateway in network.spec.gateways)
        console.print(f"  [field]gateways[/]  {escape(described)}")
    if cyber_range.tags:
        tags = " ".join(f"{key}={value}" for key, value in sorted(cyber_range.tags.items()))
        console.print(f"  [field]tags[/]  {escape(tags)}")


def _gateway(gateway: Any) -> str:
    if gateway.type == "nat":
        served = ", ".join(gateway.serves)
        return f"{gateway.name} (nat) on {gateway.attach}, serves {served}"
    return f"{gateway.name} on {gateway.attach}"


def _print_range_servers(console: Console, cyber_range: CyberRange, record: RangeRecord) -> None:
    console.print()
    console.print("[field]servers[/]")
    table = Table(box=None, pad_edge=False, header_style="field")
    for column in ("server", "user", "machine", "private ip", "public ip", "interfaces"):
        table.add_column(column)
    for server in cyber_range.servers:
        private_ip, public_ip = _output_addresses(record.outputs, server.metadata.name)
        table.add_row(
            escape(server.metadata.name),
            escape(server.spec.access.username),
            escape(_machine(cyber_range.binding(server))),
            escape(private_ip),
            escape(public_ip),
            escape(_interfaces(server)),
        )
    _fit(console, table).print(table)


def _print_range_services(console: Console, cyber_range: CyberRange, record: RangeRecord) -> None:
    if not cyber_range.services:
        return
    console.print()
    console.print("[field]managed services[/]")
    table = Table(box=None, pad_edge=False, header_style="field")
    for column in ("service", "type", "realized by", "url"):
        table.add_column(column)
    published = record.outputs.get("services")
    for service in cyber_range.services:
        entry = published.get(service.metadata.name) if isinstance(published, dict) else None
        url = entry.get("url") if isinstance(entry, dict) else None
        binding = cyber_range.service_binding(service).spec
        table.add_row(
            escape(service.metadata.name),
            escape(service.spec.type),
            escape(f"{binding.provider} {binding.realize}"),
            escape(str(url or "-")),
        )
    _fit(console, table).print(table)


def _output_addresses(outputs: dict[str, Any], name: str) -> tuple[str, str]:
    servers = outputs.get("servers")
    entry = servers.get(name) if isinstance(servers, dict) else None
    if not isinstance(entry, dict):
        return "-", "-"
    return str(entry.get("private_ip") or "-"), str(entry.get("public_ip") or "-")


def _interfaces(server: Server) -> str:
    return ", ".join(
        f"{interface.name} {interface.segment} {interface.address}" for interface in server.spec.interfaces
    )


def _machine(binding: ServerBinding) -> str:
    spec = binding.spec
    if isinstance(spec, AwsServerBindingSpec):
        image = spec.aws.ami or spec.aws.ami_name_filter or ""
        return f"{spec.aws.instance_type}  {image}".strip()
    if isinstance(spec, AzureServerBindingSpec):
        if spec.azure.image is not None:
            image = spec.azure.image
            described = f"{image.publisher}:{image.offer}:{image.sku}:{image.version}"
        elif spec.azure.image_publisher is not None:
            described = f"{spec.azure.image_publisher}:{spec.azure.image_offer}:{spec.azure.image_sku}"
        else:
            described = spec.azure.image_id or ""
        return f"{spec.azure.size}  {described}".strip()
    if isinstance(spec, GcpServerBindingSpec):
        image = spec.gcp.image or f"{spec.gcp.image_project}/{spec.gcp.image_family}"
        return f"{spec.gcp.machine_type}  {image}".strip()
    if isinstance(spec, VmwareServerBindingSpec):
        parts = [spec.vmware.template]
        if spec.vmware.cpu is not None:
            parts.append(f"{spec.vmware.cpu} cpu")
        if spec.vmware.memory_mib is not None:
            parts.append(f"{spec.vmware.memory_mib} MiB")
        return "  ".join(parts)
    return ""


def _print_files(console: Console, files: tuple[Path, ...]) -> None:
    if not files:
        return
    root = Path(os.path.commonpath(path.parent for path in files))
    console.print()
    console.print(f"[field]files[/]  {escape(str(root))}")
    for path in files:
        console.print(f"  {escape(str(path.relative_to(root)))}")


_PROVISIONING_STYLE = {"succeeded": "ok", "failed": "error", "not_started": "error"}


def _iso_when(moment: str) -> str:
    try:
        return _when(datetime.fromisoformat(moment))
    except ValueError:
        return moment


def _print_provisioning(console: Console, dto: GetRangeOutputDto) -> None:
    """The last provisioning run of each server and how each of its roles ended."""
    if dto.provisioning_error:
        console.print()
        console.print(f"[field]provisioning[/]  [error]{escape(dto.provisioning_error)}[/]")
        return
    if not dto.provisioning:
        return
    console.print()
    console.print("[field]provisioning[/]")
    for name, entry in dto.provisioning.items():
        style = _PROVISIONING_STYLE.get(entry.status)
        status = f"[{style}]{entry.status}[/]" if style else entry.status
        when = _iso_when(entry.finished_at or entry.started_at)
        attempts = f"  [summary]{entry.attempts} attempts[/]" if entry.attempts > 1 else ""
        console.print(f"  [path]{escape(name)}[/]  {status}  {when}{attempts}")
        for role in entry.roles:
            role_style = _PROVISIONING_STYLE.get(role.status)
            role_status = f"[{role_style}]{role.status}[/]" if role_style else f"[summary]{role.status}[/]"
            counts = f"  [summary]ok={role.ok} changed={role.changed}[/]" if role.status != "not_run" else ""
            console.print(f"    {escape(role.role)}  {role_status}{counts}")
        if entry.error:
            console.print(f"    [error]{escape(entry.error.splitlines()[-1] if entry.error else '')}[/]")


def _print_history(console: Console, record: RangeRecord) -> None:
    console.print()
    console.print("[field]history[/]")
    for change in record.history:
        message = f"  [summary]{escape(change.message)}[/]" if change.message else ""
        console.print(f"  {_state(change.state)}  {_when(change.at)}{message}")


def _fit(console: Console, table: Table) -> Console:
    """Widen piped output so a table keeps every column on one line."""
    if console.is_terminal:
        return console
    natural = Measurement.get(console, console.options.update_width(10_000), table).maximum
    return _console(stderr=console.stderr, width=max(console.width, natural))


def _state(state: Optional[RangeState]) -> str:
    if state is None:
        return "-"
    style = _STATE_STYLE.get(state)
    return f"[{style}]{state}[/]" if style else str(state)


def _print_changes(console: Console, changes: tuple[Any, ...]) -> None:
    for change in changes:
        console.print(f"  [field]{change.action}[/]  {escape(change.kind)} {escape(change.name)}")
        for parameter in change.parameters:
            console.print(f"    [summary]{escape(parameter)}[/]")


def _servers_table(servers: dict[str, Any]) -> Table:
    table = Table(box=None, pad_edge=False, header_style="field")
    for column in ("server", "private ip", "public ip"):
        table.add_column(column)
    for name, addresses in sorted(servers.items()):
        addresses = addresses if isinstance(addresses, dict) else {}
        table.add_row(
            escape(name),
            escape(str(addresses.get("private_ip") or "-")),
            escape(str(addresses.get("public_ip") or "-")),
        )
    return table
