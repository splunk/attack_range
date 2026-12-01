"""Uploaded images recorded in `images.yaml` of the attack range home folder."""

from dataclasses import asdict
from pathlib import Path

import yaml

from attack_range.application.images import ImageCatalogError, PublishedImage

from .home import AttackRangeHome

_FIELDS = (
    "provider",
    "name",
    "image_id",
    "resource_group",
    "region",
    "os_type",
    "generation",
    "source",
    "uploaded_at",
)


class FileImageCatalog:
    """Managed images created by `upload`."""

    def __init__(self, home: AttackRangeHome) -> None:
        self._home = home

    def add(self, image: PublishedImage) -> None:
        images = self.list()
        images.append(image)
        self._write(images)

    def remove(self, image: PublishedImage) -> None:
        images = [item for item in self.list() if item.image_id != image.image_id]
        self._write(images)

    def _write(self, images: list[PublishedImage]) -> None:
        self._home.root.mkdir(parents=True, exist_ok=True)
        self._home.images_file.write_text(
            yaml.safe_dump({"images": [asdict(item) for item in images]}, sort_keys=False)
        )

    def list(self) -> list[PublishedImage]:
        path = self._home.images_file
        if not path.is_file():
            return []
        try:
            loaded = yaml.safe_load(path.read_text())
        except yaml.YAMLError as error:
            raise ImageCatalogError(f"{path} is not valid YAML: {error}") from error
        if loaded is None:
            return []
        if not isinstance(loaded, dict) or not isinstance(loaded.get("images", []), list):
            raise ImageCatalogError(f"{path} must be a mapping with an images list")
        return [_image(item, path) for item in loaded.get("images", [])]


def _image(item: object, path: Path) -> PublishedImage:
    if not isinstance(item, dict) or any(not isinstance(item.get(field), str) or not item[field] for field in _FIELDS):
        raise ImageCatalogError(f"{path} has an image entry that is missing a field")
    return PublishedImage(**{field: item[field] for field in _FIELDS})
