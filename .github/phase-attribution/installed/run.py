"""Fixed, small AB/BA loopback probe of two existing environments."""

from __future__ import annotations

import hashlib
import http.client
import json
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
RUNTIMES = {
    "control": Path("/private/tmp/mb-release-pair/shell-diag-control/bin/python"),
    "candidate": Path("/private/tmp/mb-release-pair/shell-diag-installed/bin/python"),
}
SCRATCH = Path(os.environ["TMPDIR"]) / "cli-0170-shell-diagnosis-installed"
SCHEDULE = [
    ("plain", "control"), ("plain", "candidate"),
    ("phases", "candidate"), ("phases", "control"),
    ("phases", "control"), ("phases", "candidate"),
    ("phases", "candidate"), ("phases", "control"),
]


def fetch(port: int, path: str) -> tuple[dict[str, Any], bytes]:
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        start = time.perf_counter_ns()
        connection.request("GET", path, headers={"Accept-Encoding": "gzip", "Connection": "close"})
        response = connection.getresponse()
        first = time.perf_counter_ns()
        body = response.read()
        end = time.perf_counter_ns()
        return {
            "path": path, "status": response.status,
            "ttfb_ms": (first - start) / 1e6, "complete_ms": (end - start) / 1e6,
            "server_timing": response.getheader("Server-Timing"),
            "encoding": response.getheader("Content-Encoding"),
            "body_bytes": len(body),
        }, body
    finally:
        connection.close()


def unused_port() -> int:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return int(listener.getsockname()[1])


def stop(child: subprocess.Popen[Any]) -> None:
    if child.poll() is None:
        os.killpg(child.pid, signal.SIGTERM)
    try:
        child.wait(timeout=5)
    except subprocess.TimeoutExpired:
        os.killpg(child.pid, signal.SIGKILL)
        child.wait(timeout=5)


def main() -> int:
    SCRATCH.mkdir(exist_ok=False)
    fixture = SCRATCH / "fixture"
    fixture.mkdir()
    for directory in range(8):
        folder = fixture / f"folder-{directory:02}"
        folder.mkdir()
        for number in range(8):
            (folder / f"file-{number:02}.txt").write_text("synthetic shell diagnostic\n")
    manifest = [(str(p.relative_to(fixture)), hashlib.sha256(p.read_bytes()).hexdigest()) for p in sorted(fixture.rglob("*.txt"))]
    (HERE / "fixture-manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    for sequence, (mode, side) in enumerate(SCHEDULE, 1):
        name = f"{sequence:02}-{mode}-{side}"
        state = SCRATCH / name
        state.mkdir()
        port = unused_port()
        environment = dict(os.environ)
        environment.pop("PYTHONPATH", None)
        environment.update({
            "SHELL_DIAGNOSTIC_MODE": mode,
            "PYTHONDONTWRITEBYTECODE": "1",
            "METABROWSER_INVENTORY_PROVIDER": "python",
            "METABROWSER_RECORD_RECENT": "0",
            "METABROWSER_REQUEST_LOG": "off",
            "METABROWSER_STATE_DIR": str(state / "state"),
            "XDG_CONFIG_HOME": str(state / "config"),
            "XDG_CACHE_HOME": str(state / "cache"),
        })
        command = ["uv", "run", "--no-project", "--offline", "--python", str(RUNTIMES[side]), "python", str(HERE / "server_probe.py"), str(fixture), "--no-open", "--host", "127.0.0.1", "--port", str(port)]
        row: dict[str, Any] = {"sequence": sequence, "mode": mode, "side": side, "port": port, "command": command, "load_before": os.getloadavg(), "started_epoch_ns": time.time_ns()}
        with (HERE / f"{name}.log").open("w") as log:
            child = subprocess.Popen(command, cwd=fixture, env=environment, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
            row["pid"] = child.pid
            try:
                deadline = time.monotonic() + 30
                while True:
                    try:
                        ready, _ = fetch(port, "/api/routes")
                        if ready["status"] == 200:
                            break
                    except (OSError, http.client.HTTPException):
                        pass
                    if child.poll() is not None or time.monotonic() > deadline:
                        raise RuntimeError(f"Readiness failed: {name}")
                    time.sleep(0.025)
                time.sleep(0.1)
                row["requests"] = []
                for request_index in range(10):
                    measured, _ = fetch(port, "/view/")
                    measured["request"] = request_index
                    row["requests"].append(measured)
                    if measured["status"] != 200:
                        raise RuntimeError(f"Shell returned {measured['status']}")
                    time.sleep(0.025)
                # Export only after all timed requests; the exporter has no gzip here.
                response, body = fetch(port, "/_shell-diagnostic")
                if response["encoding"] == "gzip":
                    import gzip
                    body = gzip.decompress(body)
                row["probe"] = json.loads(body)
                if mode == "phases" and len(row["probe"]["rows"]) != 10:
                    raise RuntimeError("Incomplete phase evidence")
                row["load_after"] = os.getloadavg()
                print(json.dumps({"sequence": sequence, "side": side, "mode": mode, "first_ttfb_ms": row["requests"][0]["ttfb_ms"]}), flush=True)
            except BaseException as exc:
                row["error"] = repr(exc)
                raise
            finally:
                stop(child)
                row["returncode"] = child.returncode
                (HERE / f"{name}.json").write_text(json.dumps(row, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
