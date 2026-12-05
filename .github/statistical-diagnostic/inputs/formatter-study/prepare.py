"""Produce uninstalled private diagnostic wheels from the frozen held-wheel bytes."""

import argparse
import base64
import csv
import hashlib
import io
import json
from pathlib import Path
from zipfile import ZIP_STORED, ZipFile, ZipInfo

SOURCE_WHEEL = "86f3b67efe4df83060a08729ae7146dc0fb1b36ffeb0c595198ee0709cef2504"
SOURCE_JS = "aa26e3f1353b7a98e291e788d17aa99171691e9bc76bc1f469bff0b8219e0cbf"
ASSET = "metabrowser/static/formatters.js"
HERE = Path(__file__).resolve().parent


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def record_hash(data: bytes) -> str:
    return "sha256=" + base64.urlsafe_b64encode(hashlib.sha256(data).digest()).decode().rstrip("=")


def substitute(source: str, anchor: str, replacement: str) -> str:
    if source.count(anchor) != 1:
        raise ValueError("formatter source anchor mismatch")
    return source.replace(anchor, replacement)


def variant(original: bytes, role: str) -> bytes:
    if digest(original) != SOURCE_JS or role not in ("A", "B"):
        raise ValueError("unexpected formatter input or role")
    source = original.decode()
    initializer = """  const marks = {module_enter_ms: performance.now(), script_url: document.currentScript.src,
    constructor_begin_ms: null, constructor_end_ms: null, first_use_begin_ms: null,
    first_use_end_ms: null, module_exit_ms: null, constructor_calls: 0, first_use_completed: false};
  let integerFormatter;
  function getIntegerFormatter() {
    if (integerFormatter !== undefined) return integerFormatter;
    marks.constructor_calls++;
    marks.constructor_begin_ms = performance.now();
    try {
      integerFormatter = new Intl.NumberFormat(undefined, { maximumFractionDigits: 0 });
      return integerFormatter;
    } finally {
      marks.constructor_end_ms = performance.now();
    }
  }
  const constructAtModuleEntry = EAGER;
  if (constructAtModuleEntry) getIntegerFormatter();"""
    source = substitute(source, "  const integerFormatter = new Intl.NumberFormat(undefined, { maximumFractionDigits: 0 });", initializer.replace("EAGER", "true" if role == "A" else "false"))
    source = substitute(source, "    return integerFormatter.format(Math.max(0, Math.trunc(Number(value) || 0)));", """    const first = marks.first_use_begin_ms === null;
    if (first) marks.first_use_begin_ms = performance.now();
    try {
      const result = getIntegerFormatter().format(Math.max(0, Math.trunc(Number(value) || 0)));
      if (first) marks.first_use_completed = true;
      return result;
    } finally {
      if (first) marks.first_use_end_ms = performance.now();
    }""")
    return substitute(source, "\n})();\n", """
  Object.defineProperty(window, "__metabrowserFormatterDiagnostic", {value: () => ({...marks})});
  marks.module_exit_ms = performance.now();
})();
""").encode()


def make(original: Path, output: Path) -> None:
    wheel = original.read_bytes()
    if digest(wheel) != SOURCE_WHEEL:
        raise ValueError("original held wheel digest mismatch")
    with ZipFile(io.BytesIO(wheel)) as source:
        names = source.namelist()
        if len(names) != len(set(names)) or not all(n and not n.startswith("/") and ".." not in n.split("/") for n in names):
            raise ValueError("ambiguous source-wheel member")
        records = [n for n in names if n.endswith(".dist-info/RECORD")]
        if len(records) != 1:
            raise ValueError("ambiguous wheel RECORD")
        record = records[0]
        input_members = {n: source.read(n) for n in names}
    record_rows = list(csv.reader(io.StringIO(input_members[record].decode())))
    if len(record_rows) != len(names) or {r[0] for r in record_rows} != set(names):
        raise ValueError("incomplete wheel member inventory")
    for n, h, size in record_rows:
        expected = ("", "") if n == record else (record_hash(input_members[n]), str(len(input_members[n])))
        if (h, size) != expected:
            raise ValueError("input RECORD mismatch")
    entry = {"source_wheel": SOURCE_WHEEL, "source_asset_sha256": SOURCE_JS, "members": len(names), "asset_member": ASSET, "roles": {}}
    for role in ["A", "B"]:
        content = variant(input_members[ASSET], role)
        rows = [[n, record_hash(content), str(len(content))] if n == ASSET else [n, h, size] for n, h, size in record_rows]
        rebuilt = io.StringIO(newline="")
        csv.writer(rebuilt, lineterminator="\n").writerows(rows)
        modified = {**input_members, ASSET: content, record: rebuilt.getvalue().encode()}
        arm_dir = output / role
        arm_dir.mkdir(parents=True, exist_ok=True)
        destination = arm_dir / original.name
        with ZipFile(destination, "w", compression=ZIP_STORED) as derived:
            for n in sorted(names):
                info = ZipInfo(n, (2020, 2, 2, 0, 0, 0))
                info.create_system = 3
                info.external_attr = 0o100644 << 16
                derived.writestr(info, modified[n])
        with ZipFile(destination) as verify:
            if sorted(verify.namelist()) != sorted(names) or {n for n in names if verify.read(n) != input_members[n]} != {ASSET, record}:
                raise ValueError("diagnostic wheel changed unexpected payloads")
            changed = list(csv.reader(io.StringIO(verify.read(record).decode())))
            if [r for r in changed if r[0] != ASSET] != [r for r in record_rows if r[0] != ASSET]:
                raise ValueError("unexpected RECORD change")
        (arm_dir / "formatters.js").write_bytes(content)
        entry["roles"][role] = {"role": role, "asset_sha256": digest(content), "wheel_sha256": digest(destination.read_bytes()), "record_sha256": digest(modified[record]), "wheel_name": original.name}
    if variant(input_members[ASSET], "A").replace(b"const constructAtModuleEntry = true;", b"const constructAtModuleEntry = false;") != variant(input_members[ASSET], "B"):
        raise ValueError("additional treatment differences")
    (output / "variant-manifest.json").write_text(json.dumps(entry, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("held_wheel", type=Path)
    parser.add_argument("scratch_output", type=Path)
    options = parser.parse_args()
    make(options.held_wheel, options.scratch_output)
