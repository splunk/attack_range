"""Layout of the attack range home folder, `~/.attack_range` unless ATTACK_RANGE_HOME is set."""

import os
from pathlib import Path
from typing import Optional
from uuid import UUID

HOME_VARIABLE = "ATTACK_RANGE_HOME"


class AttackRangeHome:
    """Paths of the home folder.

    config.yaml                  user name, password, and the API key created by `init`
    images.yaml                  managed images created by `upload`
    templates/<name>/            named range template, as YAML documents and user-data
    ranges/<id>/range.yaml       state record
    ranges/<id>/documents/       copy of the template
    ranges/<id>/keys/            SSH key pair used by AWS servers and the WireGuard gateway
    ranges/<id>/wireguard/       WireGuard client config of an AWS, Azure, or GCP range
    ranges/<id>/wireguard/peers/ people the range is shared with: peers.yaml and one config each
    ranges/<id>/terraform/       generated code and local state
    ranges/<id>/logs/            one live log per build, continue, update, or destroy
    logs/images/                 one live log per image upload or delete
    plans/<name>-<provider>/     scratch folder for a terraform plan of a range that has no id
    """

    def __init__(self, root: Optional[Path] = None) -> None:
        self.root = Path(root or os.environ.get(HOME_VARIABLE) or Path.home() / ".attack_range").expanduser()

    def ensure(self) -> "AttackRangeHome":
        """Create the folders on first use."""
        self.ranges_dir.mkdir(parents=True, exist_ok=True)
        self.plans_dir.mkdir(parents=True, exist_ok=True)
        self.templates_dir.mkdir(parents=True, exist_ok=True)
        return self

    @property
    def config_file(self) -> Path:
        return self.root / "config.yaml"

    @property
    def images_file(self) -> Path:
        return self.root / "images.yaml"

    @property
    def templates_dir(self) -> Path:
        return self.root / "templates"

    @property
    def ranges_dir(self) -> Path:
        return self.root / "ranges"

    @property
    def plans_dir(self) -> Path:
        return self.root / "plans"

    def range_dir(self, range_id: UUID) -> Path:
        return self.ranges_dir / str(range_id)

    def record_file(self, range_id: UUID) -> Path:
        return self.range_dir(range_id) / "range.yaml"

    def provisioning_file(self, range_id: UUID) -> Path:
        """The last provisioning run of each server: status, attempts, and the result of each role."""
        return self.range_dir(range_id) / "provisioning.yaml"

    def documents_dir(self, range_id: UUID) -> Path:
        return self.range_dir(range_id) / "documents"

    def keys_dir(self, range_id: UUID) -> Path:
        return self.range_dir(range_id) / "keys"

    def wireguard_config(self, range_id: UUID) -> Path:
        return self.range_dir(range_id) / "wireguard" / "client.conf"

    def wireguard_peers_file(self, range_id: UUID) -> Path:
        return self.range_dir(range_id) / "wireguard" / "peers" / "peers.yaml"

    def wireguard_peer_config(self, range_id: UUID, name: str) -> Path:
        return self.range_dir(range_id) / "wireguard" / "peers" / f"{name}.conf"

    def terraform_dir(self, range_id: UUID) -> Path:
        return self.range_dir(range_id) / "terraform"

    def range_logs_dir(self, range_id: UUID) -> Path:
        return self.range_dir(range_id) / "logs"

    @property
    def image_logs_dir(self) -> Path:
        return self.root / "logs" / "images"

    def plan_dir(self, name: str, provider: str) -> Path:
        return self.plans_dir / f"{name}-{provider}"
