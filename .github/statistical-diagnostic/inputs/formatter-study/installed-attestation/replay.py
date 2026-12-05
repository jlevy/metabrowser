"""Offline macOS smoke in a caller-provisioned disposable, dependency-populated uv venv."""

import argparse
import hashlib
import json
import os
import platform
import subprocess
import sys
from pathlib import Path

from attest import ROOT, attest

SCRATCH = Path("/Volumes/spud-ext3/agent-scratch/cli-0170-formatter-cold-init")
WHEEL = "metabrowser-0.17.0.dev340+64f7afb-py3-none-any.whl"


def smoke(artifact: Path, original: Path, disposable: Path, verifier: Path) -> dict:
    work = disposable.resolve()
    if not work.is_relative_to(SCRATCH) or not (work / "env/pyvenv.cfg").is_file():
        raise ValueError("use a disposable external task venv")
    launcher = work / "env/bin/metab"
    python = work / "env/bin/python"
    frozen = json.loads((ROOT / "freeze.json").read_text())
    prepare = ROOT / "prepare.py"
    if hashlib.sha256(prepare.read_bytes()).hexdigest() != frozen["files"]["prepare.py"]:
        raise ValueError("changed wheel preparer")
    generated = work / "generated"
    subprocess.run([sys.executable, "-B", str(prepare), str(original), str(generated)], check=True)
    if (generated / "variant-manifest.json").read_bytes() != (ROOT / "variant-manifest.json").read_bytes():
        raise ValueError("reproduced wheels differ from freeze")
    tests = []
    def rejected(label, expected, slot, wheel):
        try:
            attest(slot, artifact, wheel, launcher, verifier)
        except SystemExit as error:
            if expected not in str(error):
                raise
            tests.append(label)
        else:
            raise AssertionError(label)
    slots = {"A": "h01-p01-s1", "B": "h01-p01-s2"}
    proofs = []
    for role in ("A", "B", "A"):
        opposite = "A" if role == "B" else "B"
        wheel = generated / role / WHEEL
        subprocess.run(["uv", "pip", "install", "--offline", "--no-deps", "--reinstall",
                        "--link-mode", "copy", "--python", str(python), str(wheel)], check=True)
        proof = attest(slots[role], artifact, wheel, launcher, verifier)
        proofs.append(proof)
        rejected(role + " swapped archive label", "archive does not match scheduled role", slots[opposite], wheel)
        rejected(role + " stale same-version install", "installed Metabrowser bytes do not match release artifact",
                 slots[opposite], generated / opposite / WHEEL)
    rejected("invented slot", "unknown scheduled slot", "h01-p03-s1", wheel)
    site = next((work / "env/lib").glob("python*/site-packages"))
    targets = [(site / "metabrowser/static/formatters.js", "changed payload",
                "installed Metabrowser bytes do not match release artifact"),
               (next(site.glob("metabrowser-*.dist-info/RECORD")), "changed installed RECORD row",
                "installed RECORD differs from shipped member rows")]
    for path, label, error in targets:
        saved = path.read_bytes()
        try:
            if path.name == "RECORD":
                prefix = b"metabrowser/static/formatters.js,sha256="
                assert saved.count(prefix) == 1
                changed = saved.replace(prefix, prefix + b"x")
            else:
                changed = saved + b"\n"
            path.write_bytes(changed)
            rejected(label, error, slots["A"], wheel)
        finally:
            path.write_bytes(saved)
    assert attest(slots["A"], artifact, wheel, launcher, verifier) == proofs[-1]
    assert proofs[0] == proofs[-1] and proofs[0]["environment_sha256"] == proofs[1]["environment_sha256"]
    return {"scope": "offline private wheel-install identity smoke; study captures executed: 0",
            "platform": platform.system(), "architecture": platform.machine(), "python": platform.python_version(),
            "uv": subprocess.check_output(["uv", "--version"], text=True).strip(),
            "dependencies": "private copy of existing local third-party dependencies; hosted lock verification pending",
            "regenerated_wheel_fixtures": True, "install_order": ["A","B","A"],
            "identity_receipts": proofs[:2], "restored_A_receipt_identical": True, "rejections": tests}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("artifact", "original", "disposable", "verifier"):
        p.add_argument(name, type=Path)
    a = p.parse_args()
    print(json.dumps(smoke(a.artifact, a.original, a.disposable, a.verifier), indent=2, sort_keys=True))
