"""Attest the archive and the launcher behind one preregistered formatter slot."""

from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.metadata
import importlib.util
import io
import json
import os
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile

FREEZE = "e02672a8b2fe445a912cf48baf0b2fd852c956417ff94e5d51235459e83c47f7"
ARTIFACT = "d20f510bfb1d415f61a2a4b1780b9c20b8b635bbba06c90dbc1bfceec31e6dfb"
ROOT = Path(__file__).resolve().parents[1]


def require(condition: bool, reason: str) -> None:
    if not condition:
        raise SystemExit(reason)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def rows(content: bytes) -> dict[str, list[str]]:
    parsed = list(csv.reader(io.StringIO(content.decode("utf-8"))))
    require(all(len(row) == 3 for row in parsed), "malformed RECORD")
    result = {name: [digest, size] for name, digest, size in parsed}
    require(len(result) == len(parsed), "duplicate RECORD row")
    return result


def installed(record_name: str, prefix: str) -> None:
    # Runs under the interpreter named by the verified launcher, in isolated mode.
    env = Path(sys.prefix).resolve()
    require(env == Path(prefix) and env != Path(sys.base_prefix).resolve(), "wrong private environment")
    dist = importlib.metadata.distribution("metabrowser")
    site = Path(dist.locate_file("")).resolve()
    spec = importlib.util.find_spec("metabrowser")
    require(site.is_relative_to(env) and spec is not None and spec.origin is not None and
            Path(spec.origin).resolve() == site / "metabrowser/__init__.py", "package shadowed")
    record = (site / record_name).read_bytes()
    print(json.dumps({"rows": rows(record), "record_sha256": sha(record),
                      "asset_sha256": sha((site / "metabrowser/static/formatters.js").read_bytes())}))


def attest(slot_id: str, artifact: Path, wheel: Path, launcher: Path, verifier: Path) -> dict:
    require(not any(os.environ.get(k) for k in ("PYTHONPATH", "PYTHONHOME")), "unisolated Python environment")
    frozen_bytes = (ROOT / "freeze.json").read_bytes()
    require(sha(frozen_bytes) == FREEZE, "study freeze changed")
    for name, expected in json.loads(frozen_bytes)["files"].items():
        require(sha((ROOT / name).read_bytes()) == expected, "frozen study file changed")
    protocol = json.loads((ROOT / "protocol.json").read_bytes())
    manifest = json.loads((ROOT / "variant-manifest.json").read_bytes())
    slots = [slot for host in protocol["schedule"] for slot in host["slots"] if slot["id"] == slot_id]
    require(len(slots) == 1, "unknown scheduled slot")
    slot = slots[0]
    role = manifest["roles"][slot["role"]]
    require(sha(artifact.read_bytes()) == ARTIFACT, "held artifact identity mismatch")
    with ZipFile(artifact) as archive:
        held_member = "candidate/" + role["wheel_name"]
        require(archive.namelist().count(held_member) == 1, "ambiguous held wheel")
        held = archive.read(held_member)
    require(sha(held) == manifest["source_wheel"] == protocol["source"]["wheel_sha256"], "held wheel mismatch")
    require(wheel.name == role["wheel_name"] and
            sha(wheel.read_bytes()) == role["wheel_sha256"] == slot["diagnostic_wheel_sha256"],
            "archive does not match scheduled role")
    with ZipFile(io.BytesIO(held)) as original, ZipFile(wheel) as derived:
        names = sorted(original.namelist())
        require(len(names) == len(set(names)) == manifest["members"] and names == sorted(derived.namelist()),
                "member inventory mismatch")
        records = [name for name in names if name.endswith(".dist-info/RECORD")]
        require(len(records) == 1, "ambiguous wheel RECORD")
        record = records[0]
        asset = manifest["asset_member"]
        require({name for name in names if original.read(name) != derived.read(name)} == {asset, record},
                "unexpected changed member")
        expected_rows = rows(derived.read(record))
        require(set(expected_rows) == set(names) and sha(derived.read(record)) == role["record_sha256"] and
                sha(derived.read(asset)) == role["asset_sha256"] == slot["formatter_asset_sha256"],
                "derived archive receipts disagree")
    verifier_pin = protocol["source"]["source_runtime"]["devtools/bench_serving.py"]
    require(sha(verifier.read_bytes()) == verifier_pin, "stock verifier identity mismatch")
    spec = importlib.util.spec_from_file_location("formatter_stock_serving", verifier)
    require(spec is not None and spec.loader is not None, "stock verifier unavailable")
    stock = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = stock
    spec.loader.exec_module(stock)
    require(launcher.is_absolute() and launcher.name == "metab" and launcher.parent.name == "bin" and
            launcher == launcher.resolve() and (launcher.parents[1] / "pyvenv.cfg").is_file(),
            "expected absolute private metab launcher")
    build = stock.resolve_metab_build(str(launcher))
    proof = stock.attest_installed_wheel(build, wheel)
    interpreter, _ = stock.split_console_launcher(launcher.read_bytes())
    require(interpreter.parent == launcher.parent, "launcher uses foreign interpreter")
    details = json.loads(subprocess.check_output(
        [str(interpreter), "-I", "-B", str(Path(__file__).resolve()), "--installed", record,
         str(launcher.parents[1])], timeout=30, text=True))
    require(all(details["rows"].get(name) == fields for name, fields in expected_rows.items()),
            "installed RECORD differs from shipped member rows")
    require(details["asset_sha256"] == role["asset_sha256"] and proof.wheel_sha256 == role["wheel_sha256"],
            "installed formatter or archive identity mismatch")
    return {"slot": slot_id, "role": slot["role"], "study_freeze_sha256": FREEZE,
            "source_commit": slot["source_commit"], "artifact_sha256": ARTIFACT,
            "original_wheel_sha256": manifest["source_wheel"], "derived_wheel_sha256": proof.wheel_sha256,
            "original_to_derived_members": len(names), "installed_payload_members": len(names) - 1,
            "installed_record_bound_rows": len(expected_rows), "derived_record_sha256": role["record_sha256"],
            "installed_record_sha256": details["record_sha256"], "installed_formatter_sha256": details["asset_sha256"],
            "metab_version": build.version, "launcher_sha256": proof.launcher_sha256,
            "environment_sha256": proof.environment_sha256, "stock_verifier_sha256": verifier_pin}


if __name__ == "__main__":
    if sys.argv[1:2] == ["--installed"]:
        installed(*sys.argv[2:])
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("slot")
        for field in ("artifact", "derived_wheel", "launcher", "stock_verifier"):
            parser.add_argument(field, type=Path)
        args = parser.parse_args()
        print(json.dumps(attest(*vars(args).values()), sort_keys=True, indent=2))
