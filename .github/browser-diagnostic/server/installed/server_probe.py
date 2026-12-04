"""In-memory shell phase attribution; never writes installed product source."""

from __future__ import annotations

import ast
import asyncio
import contextvars
import hashlib
import importlib.metadata
import inspect
import json
import os
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from metabrowser import server
from metabrowser.cli.entrypoint import main
from starlette.requests import Request
from starlette.responses import JSONResponse

ROWS: list[dict[str, Any]] = []
CURRENT: contextvars.ContextVar[dict[str, Any] | None] = contextvars.ContextVar(
    "shell_diagnostic", default=None
)
ORIGINAL_INDEX = server.index
SOURCE = inspect.getsource(ORIGINAL_INDEX)
IDENTITY = {
    "version": importlib.metadata.version("metabrowser"),
    "python": sys.version,
    "executable": sys.executable,
    "server_file": server.__file__,
    "server_sha256": hashlib.sha256(Path(server.__file__).read_bytes()).hexdigest(),
    "index_sha256": hashlib.sha256(SOURCE.encode()).hexdigest(),
    "editable_install": server.editable_install("metabrowser"),
    "static_tree_live": server._STATIC_TREE.live,
    "instrumented": os.environ["SHELL_DIAGNOSTIC_MODE"] == "phases",
    "distributions": sorted(
        (d.metadata["Name"], d.version) for d in importlib.metadata.distributions()
    ),
}


def mark(name: str) -> None:
    row = CURRENT.get()
    if row is not None:
        row["marks_ns"][name] = time.perf_counter_ns()


class Boundaries(ast.NodeTransformer):
    """Add only two clock reads around each selected original statement."""

    def __init__(self) -> None:
        self.counts: dict[str, int] = {}

    def visit_Assign(self, node: ast.Assign) -> ast.AST | list[ast.stmt]:
        names = {n.id for target in node.targets for n in ast.walk(target) if isinstance(n, ast.Name)}
        phase = None
        if "kpress_prefix" in names:
            phase = "assets"
        elif "plugin_asset_config" in names:
            phase = "asset_config_late"
        elif "initial_read" in names:
            phase = "inventory"
        elif "html" in names and isinstance(node.value, ast.JoinedStr):
            phase = "html"
        if phase is None:
            return node
        self.counts[phase] = self.counts.get(phase, 0) + 1
        before = ast.parse(f'_shell_diagnostic_mark("{phase}_start")').body[0]
        after = ast.parse(f'_shell_diagnostic_mark("{phase}_end")').body[0]
        return [ast.copy_location(before, node), node, ast.copy_location(after, node)]


if IDENTITY["instrumented"]:
    tree = ast.parse(SOURCE)
    boundaries = Boundaries()
    tree = ast.fix_missing_locations(boundaries.visit(tree))
    expected = {"assets": 1, "inventory": 1, "html": 1}
    if IDENTITY["version"] == "0.16.0":
        expected["asset_config_late"] = 1
    if boundaries.counts != expected:
        raise RuntimeError(f"Unexpected index boundary shape: {boundaries.counts}")
    server.__dict__["_shell_diagnostic_mark"] = mark
    namespace: dict[str, Any] = {}
    exec(compile(tree, server.__file__ + ":diagnostic-index", "exec"), server.__dict__, namespace)
    instrumented_index = namespace["index"]
    original_to_thread = asyncio.to_thread

    async def traced_to_thread(func: Callable[..., Any], /, *args: Any, **kwargs: Any) -> Any:
        row = CURRENT.get()
        if row is None or func is not server._working_tree_shell_metadata:
            return await original_to_thread(func, *args, **kwargs)
        mark("metadata_submit")

        def worker() -> Any:
            mark("metadata_worker_start")
            cpu_start = time.thread_time_ns()
            try:
                return func(*args, **kwargs)
            finally:
                row["metadata_thread_cpu_ns"] = time.thread_time_ns() - cpu_start
                mark("metadata_worker_end")

        try:
            return await original_to_thread(worker)
        finally:
            mark("metadata_resume")

    asyncio.to_thread = traced_to_thread

    async def traced_index(*args: Any, **kwargs: Any) -> Any:
        row: dict[str, Any] = {"request": len(ROWS), "marks_ns": {}}
        token = CURRENT.set(row)
        mark("index_start")
        try:
            response = await instrumented_index(*args, **kwargs)
            row["response_bytes"] = len(response.body)
            return response
        except BaseException as exc:
            row["error"] = repr(exc)
            raise
        finally:
            mark("index_end")
            ROWS.append(row)
            CURRENT.reset(token)

    server.index = traced_index


async def export(request: Request) -> JSONResponse:
    return JSONResponse({"identity": IDENTITY, "rows": ROWS})


server.app.add_route("/_shell-diagnostic", export)
raise SystemExit(main())
