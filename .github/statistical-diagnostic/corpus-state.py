"""Read the unchanged stock corpus state outside every measured interval."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path


def main() -> None:
    if len(sys.argv) != 3:
        raise SystemExit("Usage: corpus-state.py STOCK_RUN_PY CORPUS")
    source, corpus = map(Path, sys.argv[1:])
    spec = importlib.util.spec_from_file_location("stock_harness", source)
    if spec is None or spec.loader is None:
        raise RuntimeError("Stock harness cannot be imported")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    print(json.dumps(module._corpus_state_after_run(corpus)))


if __name__ == "__main__":
    main()
