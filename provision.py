"""Prepare pinned source and provenance; never install into the caller's Python."""

import hashlib
import json
from pathlib import Path
import sys
import tarfile


PIN = "d0b397f85b602e8f146be0d0373b28bba2ca2b74"


def main():
    source = Path(".provision/source")
    manifest_only = "--manifest-only" in sys.argv
    if not manifest_only:
        source.mkdir(exist_ok=False)
    files = {}
    with tarfile.open(".provision/source.tar") as archive:
        if archive.pax_headers.get("comment") != PIN:
            raise RuntimeError("Archive commit header differs from verified pin")
        # Only regular package data: never extract archive links or special files.
        for member in archive:
            if member.isfile():
                destination = source / member.name
                if not destination.resolve().is_relative_to(source.resolve()):
                    raise RuntimeError("Invalid archive path")
                data = archive.extractfile(member).read()
                if member.name.startswith("mlflow/") and member.name.endswith(".py"):
                    files[member.name[len("mlflow/"):]] = hashlib.sha256(data).hexdigest()
                if not manifest_only:
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    destination.write_bytes(data)
    if not manifest_only:
        skinny = source / "libs/skinny"
        (source / "pyproject.toml").write_bytes((skinny / "pyproject.toml").read_bytes())
        (source / "README_SKINNY.md").write_bytes((skinny / "README_SKINNY.md").read_bytes())
    archive_sha = hashlib.sha256(Path(".provision/source.tar").read_bytes()).hexdigest()
    Path("provenance.json").write_text(json.dumps(
        {"commit": PIN, "archive_sha256": archive_sha, "files": files}, sort_keys=True))


if __name__ == "__main__":
    main()
