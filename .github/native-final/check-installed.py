import hashlib
import json
from email import message_from_bytes
from importlib.metadata import distribution
from pathlib import Path
import sys
from zipfile import ZipFile

wheel, environment = map(Path, sys.argv[1:])
installed = distribution("metabrowser")
base = Path(installed.locate_file("")).resolve()
assert base.is_relative_to(environment.resolve()), base
with ZipFile(wheel) as archive:
    names = archive.namelist()
    [metadata] = [name for name in names if name.endswith(".dist-info/METADATA")]
    [wheelinfo] = [name for name in names if name.endswith(".dist-info/WHEEL")]
    headers = message_from_bytes(archive.read(wheelinfo))
    assert headers["Root-Is-Purelib"] == "true" and headers.get_all("Tag") == ["py3-none-any"]
    assert message_from_bytes(archive.read(metadata))["Version"] == installed.version
    checked = {}
    for name in names:
        if name.startswith("metabrowser/") and not name.endswith("/"):
            file = (base / name).resolve()
            assert file.is_relative_to(base) and file.read_bytes() == archive.read(name), name
            checked[name] = hashlib.sha256(file.read_bytes()).hexdigest()
    assert "metabrowser/__init__.py" in checked
print(json.dumps({"version": installed.version, "location": str(base), "files": checked}, indent=2))
