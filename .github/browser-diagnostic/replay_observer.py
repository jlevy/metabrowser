"""Replay exp-144 observer timings, including an empty observer population."""
from __future__ import annotations
import ast
import hashlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
source = (HERE / "inputs/observer-replay.py").read_bytes()
assert hashlib.sha256(source).hexdigest() == json.loads((HERE / "inputs.json").read_text())["observer-replay.py"]["sha256"]
text = source.decode()
for old, new in (
    ("max(rounded)==raw", "max(rounded,default=0)==raw"),
    ("ordered[min(len(ordered)-1,math.floor(len(ordered)*p/100))]", "(ordered[min(len(ordered)-1,math.floor(len(ordered)*p/100))] if ordered else None)"),
):
    assert text.count(old) == 1
    text = text.replace(old, new)
tree = ast.parse(text)
tree.body = [node for node in tree.body if isinstance(node, (ast.Import, ast.ImportFrom, ast.FunctionDef))]
stem = Path(sys.argv[1]).resolve()
namespace = {"args": SimpleNamespace(out=stem.parent)}
exec(compile(tree, "pinned-observer-replay", "exec"), namespace)


class CaptureFiles:
    def read(self, name: str) -> bytes:
        return (stem.parent / name).read_bytes()

    def open(self, name: str):
        return (stem.parent / name).open("rb")


namespace["analyze"](CaptureFiles(), stem.name)
