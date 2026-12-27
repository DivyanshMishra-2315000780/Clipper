"""Immutable local staging for a trusted offline backup. No legacy path is opened verbatim."""
from hashlib import file_digest, sha256
from io import BytesIO
import json
import os
import re
from pathlib import Path
import tempfile
from typing import BinaryIO
from uuid import UUID


def frozen_path(directory: Path, legacy_name: str) -> Path:
    name = legacy_name.replace("\\", "/").split("/")[-1]
    if not name or ":" in name or name.startswith(".") or name.endswith((" ", ".")):
        raise ValueError("Invalid snapshot filename")
    path = directory / name
    if path.resolve() != path or path.is_symlink() or (os.name == "nt" and os.path.isreserved(name)):
        raise ValueError("Invalid snapshot file reference")
    return path


class Archive:
    def __init__(self, frozen_root: Path, destination: Path, workspace: UUID):
        self.root = frozen_root.resolve(strict=True)
        dest = destination.resolve()
        if self.root.is_relative_to(dest) or dest.is_relative_to(self.root):
            raise ValueError("Use separate frozen and staging trees")
        self.folder = dest / str(workspace)
        if self.folder.resolve() != self.folder:
            raise ValueError("Invalid workspace staging directory")
        self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)

    def store(self, stream: BinaryIO) -> dict:
        # Publish by hard link after fsync. Existing objects are never overwritten.
        with tempfile.NamedTemporaryFile(dir=self.folder, delete_on_close=False) as tmp:
            digest = sha256()
            while block := stream.read(1024 * 1024):
                tmp.write(block)
                digest.update(block)
            size = tmp.tell()
            if not size:
                raise ValueError("Empty media in frozen archive")
            tmp.flush()
            os.fsync(tmp.fileno())
            tmp.close()
            checksum = digest.hexdigest()
            target = self.folder / checksum
            try:
                os.link(tmp.name, target)
            except FileExistsError:
                pass
            _verify_object(target, size)
        return dict(object_key=f"{self.folder.name}/{checksum}", sha256=checksum, size_bytes=size)

    def metadata(self, data: dict) -> dict:
        encoded = json.dumps(data, allow_nan=False, sort_keys=True, separators=(",", ":")).encode()
        return self.store(BytesIO(encoded))

    def media(self, folder: str, filename: str | None) -> dict:
        if filename:
            path = frozen_path(self.root / folder, filename)
            if path.is_file():
                before = path.stat()
                with path.open("rb") as stream:
                    result = self.store(stream)
                if path.stat().st_mtime_ns != before.st_mtime_ns or before.st_size != result["size_bytes"]:
                    raise ValueError("Frozen media changed during staging")
                return result
        return dict(object_key=None, sha256=None, size_bytes=None)


def _verify_object(target: Path, size: int):
    if target.is_symlink() or not target.is_file() or target.stat().st_size != size:
        raise ValueError("Archived object length mismatch")
    with target.open("rb") as staged:
        if file_digest(staged, "sha256").hexdigest() != target.name:
            raise ValueError("Archived object checksum mismatch")


def check_archive(staging: Path, workspace: UUID, manifest_sha256: str) -> dict:
    """Check a restored private object tree against a separately retained receipt."""
    folder = staging.resolve(strict=True) / str(workspace)
    if folder.resolve() != folder or not re.fullmatch("[0-9a-f]{64}", manifest_sha256):
        raise ValueError("Invalid manifest reference")
    manifest = folder / manifest_sha256
    if manifest.is_symlink() or not manifest.is_file():
        raise ValueError("Missing archive manifest")
    data = manifest.read_bytes()
    if sha256(data).hexdigest() != manifest_sha256:
        raise ValueError("Archive manifest checksum mismatch")
    report = json.loads(data)
    if report["version"] != 1 or report["workspace"] != str(workspace):
        raise ValueError("Wrong archive version or workspace")
    if report["counts"] != {key: len(rows) for key, rows in report["mapping"].items()}:
        raise ValueError("Archive row count mismatch")
    assets = report["mapping"]["legacy_assets"]
    objects = report["asset_objects"]
    if set(assets.values()) != set(objects) or set(objects.values()) - {None} != set(report["objects"]):
        raise ValueError("Incomplete archive object index")
    if sorted(key for key, value in assets.items() if objects[value] is None) != sorted(report["missing_assets"]):
        raise ValueError("Inconsistent missing asset list")
    for key, size in report["objects"].items():
        if not re.fullmatch(f"{workspace}/[0-9a-f]{{64}}", key):
            raise ValueError("Invalid archive object reference")
        _verify_object(folder / key.split("/")[1], size)
    return report
