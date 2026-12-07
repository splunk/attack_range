"""Receive a file the browser picked, in chunks, into `~/.attack_range/uploads/{upload_id}/`.

The browser sends a fingerprint first: name, size, and SHA-256 of the first and last MiB.
It lets an unfinished upload of the same file resume, and the finished file is checked against it.
"""

import hashlib
import json
import re
import shutil
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Optional

from attack_range_infrastructure.storage import AttackRangeHome

SAMPLE_BYTES = 1024 * 1024
MAX_CHUNK_BYTES = 64 * 1024 * 1024
IMAGE_SUFFIXES = (".vhd", ".vhd.bz2", ".bz2")

_UPLOAD_ID = re.compile(r"^[0-9a-f]{32}$")


class StagingError(Exception):
    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class Fingerprint:
    name: str
    size: int
    head_sha256: str
    tail_sha256: str


def fingerprint_of(path: Path) -> Fingerprint:
    size = path.stat().st_size
    with path.open("rb") as handle:
        head = _sample(handle, 0, size)
        tail = _sample(handle, max(0, size - SAMPLE_BYTES), size)
    return Fingerprint(path.name, size, head, tail)


def _sample(handle: BinaryIO, start: int, size: int) -> str:
    handle.seek(start)
    return hashlib.sha256(handle.read(min(SAMPLE_BYTES, size - start))).hexdigest()


def uploads_dir(home: AttackRangeHome) -> Path:
    return home.root / "uploads"


def _checked_name(name: str) -> str:
    clean = name.strip()
    if not clean or Path(clean).name != clean or clean.startswith("."):
        raise StagingError(f"invalid file name: {name!r}")
    if not clean.lower().endswith(IMAGE_SUFFIXES):
        raise StagingError("expected a .vhd or .vhd.bz2 file")
    return clean


def _folder(home: AttackRangeHome, upload_id: str) -> Path:
    if not _UPLOAD_ID.match(upload_id):
        raise StagingError("unknown upload", 404)
    folder = uploads_dir(home) / upload_id
    if not (folder / "upload.json").is_file():
        raise StagingError("unknown upload", 404)
    return folder


def _meta(folder: Path) -> dict:
    return json.loads((folder / "upload.json").read_text())


def _status(folder: Path) -> dict:
    meta = _meta(folder)
    target = folder / meta["name"]
    received = target.stat().st_size if target.exists() else 0
    return {
        "upload_id": folder.name,
        "name": meta["name"],
        "size": meta["size"],
        "received": received,
        "complete": received == meta["size"],
        "path": str(target),
    }


def start_upload(home: AttackRangeHome, expected: Fingerprint) -> dict:
    """Reserve a folder for the file. An unfinished upload of the same file is resumed instead."""
    clean = _checked_name(expected.name)
    size = expected.size
    if size <= 0:
        raise StagingError("expected a file size above zero")
    root = uploads_dir(home)
    root.mkdir(parents=True, exist_ok=True)
    for folder in sorted(root.iterdir()):
        if (folder / "upload.json").is_file():
            meta = _meta(folder)
            if meta.get("fingerprint") == _as_dict(expected):
                return _status(folder)
    free = shutil.disk_usage(root).free
    if size > free:
        raise StagingError(f"not enough disk space in {root}: {size} bytes needed, {free} free", 507)
    folder = root / uuid.uuid4().hex
    folder.mkdir()
    (folder / "upload.json").write_text(
        json.dumps({"name": clean, "size": size, "fingerprint": _as_dict(expected), "started_at": time.time()})
    )
    (folder / clean).touch()
    return _status(folder)


def upload_status(home: AttackRangeHome, upload_id: str) -> dict:
    return _status(_folder(home, upload_id))


def write_chunk(home: AttackRangeHome, upload_id: str, offset: int, stream: BinaryIO, length: Optional[int]) -> dict:
    """Append one chunk. `offset` must equal the bytes received so far, so a retried chunk is refused cleanly."""
    folder = _folder(home, upload_id)
    meta = _meta(folder)
    target = folder / meta["name"]
    received = target.stat().st_size
    if offset != received:
        raise StagingError(f"expected offset {received}, got {offset}", 409)
    if length is not None and length > MAX_CHUNK_BYTES:
        raise StagingError(f"a chunk is at most {MAX_CHUNK_BYTES} bytes", 413)
    written = 0
    with target.open("ab") as handle:
        while True:
            block = stream.read(1024 * 1024)
            if not block:
                break
            written += len(block)
            if received + written > meta["size"] or written > MAX_CHUNK_BYTES:
                handle.truncate(received)
                raise StagingError("the chunk goes past the declared file size", 400)
            handle.write(block)
    status = _status(folder)
    if status["complete"]:
        stored = meta.get("fingerprint")
        if stored and _as_dict(fingerprint_of(target)) != stored:
            target.unlink()
            target.touch()
            raise StagingError("the received file does not match what the browser read; upload it again", 422)
    return status


def _as_dict(fingerprint: Fingerprint) -> dict:
    return {
        "name": fingerprint.name,
        "size": fingerprint.size,
        "head_sha256": fingerprint.head_sha256,
        "tail_sha256": fingerprint.tail_sha256,
    }


def discard(home: AttackRangeHome, upload_id: str) -> None:
    shutil.rmtree(_folder(home, upload_id))


def staged_upload_of(home: AttackRangeHome, path: Path) -> Optional[str]:
    """The upload id when `path` is a file this module received, so it can be removed after use."""
    try:
        relative = path.resolve().relative_to(uploads_dir(home).resolve())
    except (OSError, ValueError):
        return None
    parts = relative.parts
    if len(parts) == 2 and _UPLOAD_ID.match(parts[0]):
        return parts[0]
    return None
