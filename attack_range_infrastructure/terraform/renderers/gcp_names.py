"""Names, network tags, and labels that GCP accepts."""

import re

from attack_range.application.cyber_range import CyberRange

from .base import cloud_name

NAME_LIMIT = 63
_LABEL = re.compile(r"[^a-z0-9_-]")
_NAME = re.compile(r"[^a-z0-9-]")


def gcp_name(cyber_range: CyberRange, name: str, *, limit: int = NAME_LIMIT) -> str:
    """Resource name that GCP accepts: lowercase letters, digits, and hyphens, starting with a letter."""
    text = _NAME.sub("-", cloud_name(cyber_range, name, limit=limit).lower()).strip("-")
    if not text or not text[0].isalpha():
        text = f"r{text}"[:limit].rstrip("-")
    return text


def network_tag(kind: str, name: str) -> str:
    """Network tag of a segment or server, e.g. `segment-mgmt`. Tags are scoped to the range's VPC."""
    return _NAME.sub("-", f"{kind}-{name}".lower())[:NAME_LIMIT].rstrip("-")


def labels(cyber_range: CyberRange) -> dict[str, str]:
    """Range tags as GCP labels: lowercase keys and values of letters, digits, `_`, and `-`."""
    values = {**cyber_range.tags, "attack-range": cyber_range.name}
    result: dict[str, str] = {}
    for key, value in values.items():
        label = _LABEL.sub("_", key.lower())[:63]
        if not label or not label[0].isalpha():
            label = f"k{label}"[:63]
        result[label] = _LABEL.sub("_", value.lower())[:63]
    return result
