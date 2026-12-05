"""Extract a hash-manifested GitHub Actions artifact into a fresh directory."""

import hashlib
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import sys
from zipfile import ZipFile


def main() -> None:
    archive, destination = map(Path, sys.argv[1:])
    destination.mkdir()
    with ZipFile(archive) as payload:
        files = {}
        for entry in payload.infolist():
            name = PurePosixPath(entry.filename)
            kind = stat.S_IFMT(entry.external_attr >> 16)
            if name.is_absolute() or ".." in name.parts or "\\" in entry.filename:
                raise ValueError(f"Unsafe archive path {entry.filename!r}")
            if kind not in (0, stat.S_IFREG, stat.S_IFDIR):
                raise ValueError(f"Unsupported archive entry {entry.filename!r}")
            if not entry.is_dir():
                if name in files:
                    raise ValueError(f"Duplicate archive entry {entry.filename!r}")
                files[name] = entry

        manifest = PurePosixPath("SHA256SUMS")
        expected = {}
        for line in payload.read(files[manifest]).decode().splitlines():
            checksum, filename = line.split("  ", 1)
            name = PurePosixPath(filename)
            if name in expected or not re.fullmatch(r"[a-f0-9]{64}", checksum):
                raise ValueError(f"Invalid archive checksum entry {line!r}")
            expected[name] = checksum
        if set(expected) | {manifest} != set(files):
            raise ValueError("Artifact has missing or unlisted files")
        if sum(item.file_size for item in files.values()) > shutil.disk_usage(destination).free:
            raise ValueError("Insufficient artifact extraction space")
        for name, entry in files.items():
            target = destination / name
            target.parent.mkdir(parents=True, exist_ok=True)
            with payload.open(entry) as incoming, target.open("xb") as output:
                shutil.copyfileobj(incoming, output)
            if name != manifest:
                with target.open("rb") as written:
                    if hashlib.file_digest(written, "sha256").hexdigest() != expected[name]:
                        raise ValueError(f"Member checksum changed: {name}")
        print(f"Verified {len(expected)} members in {archive.name}")


if __name__ == "__main__":
    main()
