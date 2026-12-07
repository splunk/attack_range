from pathlib import Path
from typing import Callable, Optional

from attack_range.application.images import PublishedImage
from attack_range.use_cases.delete_image import DeleteUploadedImageInputDto
from attack_range.use_cases.upload_image import HyperVGeneration, OsType, UploadImageInputDto
from attack_range_infrastructure.storage import UserConfigError
from cli.actions.common import open_container
from cli.actions.provision import _user_name
from cli.command_logs import image_logs, new_log, run_logged


def upload_azure_action(path: Path, region: str, os_type: OsType, generation: HyperVGeneration) -> int:
    """Upload a VHD and create an Azure managed image. Return the exit code."""
    container = open_container()
    try:
        user_name = _user_name(container)
    except UserConfigError as error:
        print(error)
        return 2
    requested = UploadImageInputDto(
        path=path,
        region=region,
        user_name=user_name,
        os_type=os_type,
        hyper_v_generation=generation,
    )
    log_path = new_log(image_logs(container), "upload", path.name)
    run_logged(
        container, log_path, "upload", str(path),
        lambda: container.upload_factory().execute(requested),
        container.upload_output_boundary(),
    )
    presented = container.upload_output_boundary().presented
    return 0 if presented is not None and presented.success else 1


def upload_delete_action(name: str, confirm: Optional[Callable[[PublishedImage], bool]] = None) -> int:
    """Delete one uploaded image and its Azure resource group. Return the exit code.

    `confirm` gets the stored image and returns whether to go on. Without it, the image is
    deleted right away.
    """
    container = open_container()
    log_path = new_log(image_logs(container), "delete", name)
    run_logged(
        container, log_path, "delete", name,
        lambda: container.delete_image_factory().execute(DeleteUploadedImageInputDto(name=name), confirm=confirm),
        container.delete_image_output_boundary(),
    )
    presented = container.delete_image_output_boundary().presented
    return 0 if presented is not None and presented.success else 1


def upload_list_action() -> int:
    """Print the images uploaded from this machine. Return the exit code."""
    container = open_container()
    container.list_images_factory().execute()
    presented = container.list_images_output_boundary().presented
    return 0 if presented is not None and presented.error is None else 1
