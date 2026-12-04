"""Execute only the two unchanged fingerprint functions from the pinned harness."""
from __future__ import annotations
import ast
import hashlib
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
source = (HERE / "inputs/harness-run.py").read_bytes()
assert hashlib.sha256(source).hexdigest() == json.loads((HERE / "inputs.json").read_text())["harness-run.py"]["sha256"]
tree = ast.parse(source)
selected = [node for node in tree.body if
            isinstance(node, ast.FunctionDef) and node.name in {"_corpus_fingerprint", "_corpus_launch_marker"}
            or isinstance(node, ast.Assign) and any(isinstance(target, ast.Name) and target.id == "_CORPUS_CONTROL_NAMES" for target in node.targets)]
assert len(selected) == 3
namespace = {"hashlib": hashlib, "os": os, "Path": Path}
exec(compile(ast.Module(body=selected, type_ignores=[]), "pinned-fingerprint", "exec"), namespace)
root = Path(sys.argv[1]).resolve()
print(json.dumps({"fingerprint": namespace["_corpus_fingerprint"](root), "launch_marker": namespace["_corpus_launch_marker"](root)}))
