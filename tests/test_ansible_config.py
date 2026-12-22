from pathlib import Path

from attack_range_infrastructure.ansible_config import ansible_cfg


def test_range_collections_come_first_and_defaults_stay_searched() -> None:
    cfg = ansible_cfg(Path("/r/roles"), Path("/r/collections"))

    assert (
        "collections_path = /r/collections:~/.ansible/collections:/usr/share/ansible/collections"
        in cfg.splitlines()
    )


def test_no_collections_path_keeps_ansible_default() -> None:
    assert "collections_path" not in ansible_cfg(Path("/r/roles"))
