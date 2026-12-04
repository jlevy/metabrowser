"""Extend the frozen request probe in memory; no installed source is edited."""
from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
root = HERE.parent
pins = json.loads((root / "inputs.json").read_text())
for name in ("active/server_probe.py", "installed/server_probe.py"):
    assert hashlib.sha256((HERE / name).read_bytes()).hexdigest() == pins["server/" + name]["sha256"]
source = (HERE / "active/server_probe.py").read_text()


def once(old: str, new: str) -> None:
    global source
    assert source.count(old) == 1, old
    source = source.replace(old, new)


once('"request_cap": 32', '"request_cap": 512')
once('number >= 32', 'number >= 512')
once('number - 31', 'number - 511')
once('{"/view/", "/api/tree"}', '{"/view/", "/api/tree", "/api/index/progress"}')
once('"asgi_enter_ns": clock(), "marks_ns": {}', '"asgi_enter_ns": clock(), "enter_epoch_ns": time.time_ns(), "marks_ns": {}')
once('                    row["status"] = message["status"]', '''                    row["status"] = message["status"]
                    message = dict(message)
                    message["headers"] = list(message.get("headers", ())) + [
                        (b"x-mb-diagnostic-request", str(number).encode("ascii"))
                    ]
                if message["type"] == "http.response.body":
                    row.setdefault("first_body_ns", clock())
                    row["body_bytes"] = row.get("body_bytes", 0) + len(message.get("body", b""))
                    if not message.get("more_body", False):
                        row["last_body_ns"] = clock()''')
once('row["asgi_end_ns"] = clock()', 'row["asgi_end_ns"] = clock()\n                row["end_epoch_ns"] = time.time_ns()')
tree = ast.parse(source)
assert isinstance(tree.body[-1], ast.Raise)
tree.body.pop()
namespace: dict[str, Any] = {"__name__": "browser_server_probe", "__file__": str(HERE / "active/server_probe.py")}
exec(compile(tree, str(HERE / "active/server_probe.py") + ":browser", "exec"), namespace)
namespace["base"]["IDENTITY"]["browser_probe"] = {
    "body": "ASGI message boundaries before transport; not wire arrival",
    "request_join": "x-mb-diagnostic-request response header",
    "clock": "per-request epoch/perf-counter anchors; compare durations without cross-clock subtraction",
    "request_cap": 512,
}
raise SystemExit(namespace["base"]["main"]())
