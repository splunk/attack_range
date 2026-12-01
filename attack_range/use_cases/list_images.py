"""Show the managed images uploaded from this machine."""

from dataclasses import dataclass

from attr import define

from attack_range.application.images import ImageCatalog, ImageCatalogError, PublishedImage


@dataclass(frozen=True)
class ListUploadedImagesOutputDto:
    """The stored images, or why they could not be read."""

    images: list[PublishedImage]
    error: str | None = None


class ListUploadedImagesOutputBoundary:
    """Driven port for the uploaded image list."""

    def present(self, output_dto: ListUploadedImagesOutputDto) -> None:
        """Show the uploaded images."""


@define
class ListUploadedImages:
    """Read the image catalog and hand it to the presenter."""

    _output_boundary: ListUploadedImagesOutputBoundary
    _catalog: ImageCatalog

    def execute(self) -> None:
        try:
            images = self._catalog.list()
        except ImageCatalogError as error:
            self._output_boundary.present(ListUploadedImagesOutputDto(images=[], error=str(error)))
            return
        self._output_boundary.present(ListUploadedImagesOutputDto(images=images))
