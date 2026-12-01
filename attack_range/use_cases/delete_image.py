"""Delete one managed image uploaded from this machine."""

from dataclasses import dataclass
from typing import Callable, Optional, Protocol

from attr import define

from attack_range.application.images import ImageCatalog, ImageCatalogError, ImageUploadError, PublishedImage


@dataclass(frozen=True)
class DeleteUploadedImageInputDto:
    """The image name or resource id shown by `upload list`."""

    name: str


@dataclass(frozen=True)
class DeleteUploadedImageOutputDto:
    """The image that was deleted, or why it was not."""

    success: bool
    name: str = ""
    resource_group: str = ""
    image_id: str = ""
    error: str | None = None


class DeleteUploadedImageOutputBoundary:
    """Driven port for the result of deleting an uploaded image."""

    def present(self, output_dto: DeleteUploadedImageOutputDto) -> None:
        """Show the outcome of one delete."""


class ImageDeleter(Protocol):
    """Removes the cloud resources of one uploaded image."""

    def delete(self, image: PublishedImage) -> None:
        """Delete the image and the resources created with it."""


@define
class DeleteUploadedImage:
    """Delete the cloud resources of one stored image, then forget it."""

    _output_boundary: DeleteUploadedImageOutputBoundary
    _catalog: ImageCatalog
    _deleter: ImageDeleter

    def execute(
        self,
        input_dto: DeleteUploadedImageInputDto,
        confirm: Optional[Callable[[PublishedImage], bool]] = None,
    ) -> None:
        try:
            image = _select(self._catalog.list(), input_dto.name)
        except (ImageCatalogError, ImageUploadError) as error:
            self._output_boundary.present(DeleteUploadedImageOutputDto(success=False, error=str(error)))
            return
        if confirm is not None and not confirm(image):
            self._output_boundary.present(DeleteUploadedImageOutputDto(
                success=False,
                name=image.name,
                resource_group=image.resource_group,
                image_id=image.image_id,
                error="Delete cancelled.",
            ))
            return
        try:
            self._deleter.delete(image)
            self._catalog.remove(image)
        except (ImageCatalogError, ImageUploadError) as error:
            self._output_boundary.present(DeleteUploadedImageOutputDto(
                success=False,
                name=image.name,
                resource_group=image.resource_group,
                image_id=image.image_id,
                error=str(error),
            ))
            return
        self._output_boundary.present(DeleteUploadedImageOutputDto(
            success=True,
            name=image.name,
            resource_group=image.resource_group,
            image_id=image.image_id,
        ))


def _select(images: list[PublishedImage], key: str) -> PublishedImage:
    by_id = [image for image in images if image.image_id == key]
    if len(by_id) == 1:
        return by_id[0]
    by_name = [image for image in images if image.name == key]
    if len(by_name) == 1:
        return by_name[0]
    if len(by_name) > 1:
        raise ImageUploadError(f"{key} matches {len(by_name)} images. Pass the image id from upload list.")
    raise ImageUploadError(f"No uploaded image named {key}.")
