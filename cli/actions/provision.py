from ipaddress import IPv4Network
from pathlib import Path
from typing import Callable, Optional
from uuid import UUID

from attack_range.application.range_store import RangeNotFound
from attack_range.domain.entities.common import Provider
from attack_range.application.overrides import DeployOverrides
from attack_range.use_cases.build import BuildInputDto
from attack_range.use_cases.destroy import DestroyInputDto
from attack_range.use_cases.reprovision import ReprovisionInputDto
from attack_range.use_cases.stop import StopInputDto
from attack_range.use_cases.share import ShareInputDto, ShareRequest, UnshareInputDto
from attack_range.use_cases.update import UpdateInputDto
from attack_range_infrastructure.storage import UserConfig, UserConfigError
from cli.actions.common import open_container
from cli.command_logs import run_range_command
from cli.container import Container


def build_action(
    location: Path,
    provider: Optional[Provider],
    local_state: bool,
    overrides: DeployOverrides = DeployOverrides(),
    name: Optional[str] = None,
) -> int:
    """Register the template at `location` as a new range, build it, and return the exit code."""
    container = _container("terraform")
    use_case = container.build_factory()
    requested = BuildInputDto(
        location=location,
        provider=provider,
        local_state=local_state,
        user_name=_user_name(container),
        sets=overrides.sets,
        name=name,
    )
    prepared = use_case.prepare(requested)
    if prepared is not None:
        run_range_command(container, prepared.record, "build", lambda: use_case.deploy(requested, prepared))
    return _exit_code(container)


def update_action(
    range_id: UUID,
    location: Path,
    terraform_bin: str,
    overrides: DeployOverrides = DeployOverrides(),
) -> int:
    """Merge the documents at `location` into the range and apply the result."""
    container = _container(terraform_bin)
    return _update(container, UpdateInputDto(range_id=range_id, location=location, sets=overrides.sets))


def update_change_action(
    range_id: UUID,
    location: Optional[Path],
    terraform_bin: str,
    overrides: DeployOverrides = DeployOverrides(),
) -> int:
    """Apply the modified documents at `location`, then `overrides`. Each document must already be in the range."""
    container = _container(terraform_bin)
    return _update(
        container,
        UpdateInputDto(range_id=range_id, location=location, mode="change", sets=overrides.sets),
    )


def update_remove_action(range_id: UUID, files: tuple[str, ...], terraform_bin: str) -> int:
    """Remove the named config files from the range and apply the result."""
    container = _container(terraform_bin)
    return _update(container, UpdateInputDto(range_id=range_id, files=files))


def share_action(range_id: UUID, name: str, source: IPv4Network, terraform_bin: str) -> int:
    """Give `name` a WireGuard configuration and open the perimeter to `source` when it needs it."""
    container = _container(terraform_bin)
    return _share(container, ShareInputDto(range_id=range_id, name=name, source=source))


def unshare_action(range_id: UUID, name: str, keep_source: bool, terraform_bin: str) -> int:
    """Revoke the share `name`, and close the perimeter it opened unless `keep_source`."""
    container = _container(terraform_bin)
    return _share(container, UnshareInputDto(range_id=range_id, name=name, keep_source=keep_source))


def _share(container: Container, requested: ShareRequest) -> int:
    use_case = container.share_factory()
    prepared = use_case.begin(requested)
    if prepared is not None:
        action = "share" if isinstance(requested, ShareInputDto) else "unshare"
        run_range_command(container, prepared.record, action, lambda: use_case.finish(prepared))
    return _exit_code(container)


def provision_action(range_id: UUID, servers: tuple[str, ...]) -> int:
    """Run the Ansible roles of `servers` again, with the range's infrastructure as it is."""
    container = _container("terraform")
    use_case = container.reprovision_factory()
    prepared = use_case.begin(ReprovisionInputDto(range_id=range_id, servers=servers))
    if prepared is not None:
        run_range_command(container, prepared.record, "provision", lambda: use_case.finish(prepared))
    return _exit_code(container)


def destroy_action(
    range_id: UUID,
    terraform_bin: str,
    confirm: Optional[Callable[[str], bool]] = None,
    force: bool = False,
) -> int:
    """Destroy the registered range `range_id` and return the exit code.

    `confirm` gets a description of the range and returns whether to go on. Without it, the
    range is destroyed right away. `force` also destroys a range that is still building and
    stops the terraform, ansible, and ssh processes of that build.
    """
    container = _container(terraform_bin)
    if confirm is not None and not confirm(_describe(container, range_id)):
        return 1
    use_case = container.destroy_factory()
    record = use_case.begin(DestroyInputDto(range_id=range_id, force=force))
    if record is not None:
        run_range_command(container, record, "destroy", lambda: use_case.finish(record))
    return _exit_code(container)


def stop_action(range_id: UUID) -> int:
    """Stop the command running for `range_id` and return the exit code.

    The range becomes build_failed or destroy_failed with the error `stopped`. Its
    infrastructure is left as it is.
    """
    container = _container("terraform")
    container.stop_factory().execute(StopInputDto(range_id=range_id))
    return _exit_code(container)


def _update(container: Container, requested: UpdateInputDto) -> int:
    """Store the document change, then apply it with its output in the range log."""
    use_case = container.update_factory()
    prepared = use_case.begin(requested)
    if prepared is not None:
        run_range_command(container, prepared.record, "update", lambda: use_case.finish(prepared))
    return _exit_code(container)


def _container(terraform_bin: str) -> Container:
    return open_container(terraform_bin=terraform_bin)


def _user_name(container: Container) -> str:
    config = UserConfig.load(container.home())
    if config is None:
        raise UserConfigError(f"No user name in {container.home().config_file}.")
    return config.user_name


def _describe(container: Container, range_id: UUID) -> str:
    try:
        record = container.range_store().get(range_id)
    except (RangeNotFound, ValueError):
        return str(range_id)
    return f"{record.name} on {record.provider} ({range_id})"


def _exit_code(container: Container) -> int:
    presented = container.output_boundary().get_presented_value()
    return 0 if presented is not None and presented.success else 1
