"""Port for turning a local VHD into a provider image."""

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


class ImageCatalogError(RuntimeError):
    """Raised when the stored image list cannot be read or written."""


class ImageUploadError(RuntimeError):
    """Raised when a VHD cannot be published as an image."""


def is_compressed_vhd(path: Path) -> bool:
    """True when `path` is a bzip2-compressed VHD, such as `disk.vhd.bz2`."""
    return path.name.lower().endswith(".vhd.bz2")


@dataclass(frozen=True)
class ImageUpload:
    """One VHD and the Azure resources that will hold it."""

    vhd: Path
    region: str
    os_type: str
    hyper_v_generation: str
    resource_group: str
    storage_account: str
    container: str
    blob_name: str
    image_name: str


class ImageUploader(Protocol):
    """Publishes a VHD and returns the managed image resource id."""

    def upload(self, image: ImageUpload) -> str:
        """Create the Azure resources and return the image id."""


@dataclass(frozen=True)
class PublishedImage:
    """One managed image recorded after a successful upload."""

    provider: str
    name: str
    image_id: str
    resource_group: str
    region: str
    os_type: str
    generation: str
    source: str
    uploaded_at: str


class ImageCatalog(Protocol):
    """The images uploaded from this machine."""

    def add(self, image: PublishedImage) -> None:
        """Remember one uploaded image."""

    def remove(self, image: PublishedImage) -> None:
        """Forget one uploaded image. The image id is the key."""

    def list(self) -> list[PublishedImage]:
        """Return the uploaded images, oldest first."""
