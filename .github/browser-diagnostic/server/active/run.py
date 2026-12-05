"""Consume existing exp-152 support; never build/install or construct its corpus."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import importlib.util
import json
import os
import platform
import subprocess
import time
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("small_probe_helpers", HERE.parent / "installed/run.py")
assert spec is not None and spec.loader is not None
helpers = importlib.util.module_from_spec(spec)
spec.loader.exec_module(helpers)
SCHEDULE = [("plain", "control"), ("plain", "candidate"), ("phases", "candidate"), ("phases", "control"), ("phases", "control"), ("phases", "candidate")]
WHEELS = {"control": "4187401ec5a87f78d3727206bfedc311e39b09a247420e79fa15facccff99795", "candidate": "a2e1b3950fb723445c38e95b30d4f0a5cd80c80be9780d7d2a0fc0ba3cb380ec"}
CHECK_INSTALL = """
import hashlib, importlib.metadata, json, pathlib, platform, re, sys, zipfile
from metabrowser.http_caching import editable_install
d=importlib.metadata.distribution('metabrowser')
assert not editable_install('metabrowser')
with zipfile.ZipFile(sys.argv[1]) as z:
    for name in z.namelist():
        if name.startswith('metabrowser/') and not name.endswith('/'):
            assert hashlib.sha256(z.read(name)).digest() == hashlib.sha256(pathlib.Path(d.locate_file(name)).read_bytes()).digest(), name
print(json.dumps({'version': d.version, 'python': platform.python_version(), 'distributions': sorted((re.sub(r'[-_.]+', '-', x.metadata['Name']).lower(),x.version) for x in importlib.metadata.distributions())}))
"""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--support", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    support = args.support.resolve()
    corpus = support / "project-10"
    marker = json.loads((corpus / ".bench-corpus.json").read_text())
    assert {k: marker[k] for k in ("projects", "shape", "files", "dirs")} == {"projects": 10, "shape": 2, "files": 393892, "dirs": 38271}
    # The stock project corpus supplies a synthetic checkout marker containing
    # only HEAD. Keep it and guard against accidentally tracing a real checkout.
    git_marker = corpus / ".git"
    assert git_marker.is_dir() and not git_marker.is_symlink()
    assert {entry.name for entry in git_marker.iterdir()} == {"HEAD"}
    head = git_marker / "HEAD"
    assert head.is_file() and not head.is_symlink()
    assert head.read_bytes() == b"ref: refs/heads/main\n"
    assert not any((parent / ".git").exists() for parent in corpus.parents)
    identities: dict[str, Any] = {}
    expected_dependencies = json.loads((HERE / "expected-dependencies.json").read_text())
    for side in ("control", "candidate"):
        wheel = Path((support / f"{side}.wheel-path").read_text().strip())
        with wheel.open("rb") as stream:
            assert hashlib.file_digest(stream, "sha256").hexdigest() == WHEELS[side]
        identity = subprocess.check_output(["uv", "run", "--no-project", "--offline", "--python", str(support / f"{side}-env/bin/python"), "python", "-c", CHECK_INSTALL, str(wheel)], cwd=support, text=True)
        identities[side] = json.loads(identity)
        assert identities[side]["python"] == "3.13.14"
        actual_dependencies = dict(identities[side]["distributions"])
        actual_dependencies.pop("metabrowser")
        assert actual_dependencies == expected_dependencies
    left, right = (dict(identities[s]["distributions"]) for s in ("control", "candidate"))
    assert {k for k in left.keys() | right.keys() if left.get(k) != right.get(k)} == {"metabrowser"}
    assert platform.system() == "Linux" and platform.machine() == "x86_64"
    args.output.mkdir(parents=True, exist_ok=False)
    scratch = Path(os.environ["TMPDIR"]) / "shell-active-diagnostic"
    scratch.mkdir(exist_ok=False)
    (args.output / "preflight.json").write_text(json.dumps({"identities": identities, "corpus_marker": marker, "host": platform.platform(), "cpu_count": os.cpu_count(), "protocol": json.loads((HERE / "protocol.json").read_text())}, indent=2) + "\n")
    for number, (mode, side) in enumerate(SCHEDULE, 1):
        name = f"{number:02}-{mode}-{side}"
        # Reuse the original bounded prelaunch quiet wait. Waiting for the prior
        # arm's load to decay is not a retry of a measured product observation.
        quiet_samples = []
        for attempt in range(24):
            load = os.getloadavg()
            quiet_samples.append({"attempt": attempt + 1, "epoch_ns": time.time_ns(), "load": load})
            if load[0] < 1.1:
                break
            time.sleep(5)
        if load[0] >= 1.1:
            (args.output / f"{name}-refusal.json").write_text(json.dumps({"quiet_samples": quiet_samples, "reason": "Original quiet-load predicate not met after 24 attempts; no server launched"}) + "\n")
            raise RuntimeError("Quiet-load preflight refused")
        state = scratch / name
        state.mkdir()
        environment = dict(os.environ)
        environment.pop("PYTHONPATH", None)
        environment.pop("METABROWSER_REQUEST_LOG", None)
        environment.update({"SHELL_DIAGNOSTIC_MODE": mode, "METABROWSER_INVENTORY_PROVIDER": "python", "METABROWSER_RECORD_RECENT": "0", "METABROWSER_STATE_DIR": str(state / "state"), "XDG_CONFIG_HOME": str(state / "config"), "XDG_CACHE_HOME": str(state / "cache")})
        port = helpers.unused_port()
        command = ["uv", "run", "--no-project", "--offline", "--python", str(support / f"{side}-env/bin/python"), "python", str(HERE / "server_probe.py"), str(corpus), "--no-open", "--host", "127.0.0.1", "--port", str(port)]
        row: dict[str, Any] = {"number": number, "mode": mode, "side": side, "command": command, "load_before": load, "quiet_samples": quiet_samples, "started_epoch_ns": time.time_ns(), "requests": []}
        with (args.output / f"{name}.log").open("w") as log:
            child = subprocess.Popen(command, cwd=corpus, env=environment, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
            try:
                deadline = time.monotonic() + 30
                while True:
                    try:
                        ready, _ = helpers.fetch(port, "/api/routes")
                        if ready["status"] == 200:
                            break
                    except OSError:
                        pass
                    if child.poll() is not None or time.monotonic() > deadline:
                        raise RuntimeError("Readiness failed")
                    time.sleep(0.05)
                ready_at = time.monotonic()
                row["ready_epoch_ns"] = time.time_ns()
                for offset in (0.825, 2.0, 4.0):
                    time.sleep(max(0, ready_at + offset - time.monotonic()))
                    for route in ("/view/", "/api/tree?depth=0", "/api/tree?depth=1"):
                        started_offset = time.monotonic() - ready_at
                        measured, _ = helpers.fetch(port, route)
                        row["requests"].append({**measured, "scheduled_group_offset_s": offset, "actual_start_offset_s": started_offset})
                        if measured["status"] != 200:
                            raise RuntimeError(f"HTTP {measured['status']}")
                response, body = helpers.fetch(port, "/_shell-diagnostic")
                row["probe"] = json.loads(gzip.decompress(body) if response["encoding"] == "gzip" else body)
                if mode == "phases":
                    assert len(row["probe"]["rows"]) == 9
                    assert not row["probe"]["identity"].get("request_overflow")
                    assert all(not r["thread_overflow"] and not r["coordinator_overflow"] for r in row["probe"]["rows"])
            except BaseException as exc:
                row["error"] = repr(exc)
                raise
            finally:
                helpers.stop(child)
                row["load_after"] = os.getloadavg()
                (args.output / f"{name}.json").write_text(json.dumps(row, indent=2) + "\n")
        print(json.dumps({"sequence": number, "side": side, "mode": mode, "requests": len(row["requests"])}), flush=True)


if __name__ == "__main__":
    main()
