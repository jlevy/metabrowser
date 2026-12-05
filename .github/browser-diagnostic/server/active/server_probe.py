"""Extend the retained shell probe to root-tree reads during an active walk."""

from __future__ import annotations

import ast
import dataclasses
import functools
import hashlib
import itertools
import time
from pathlib import Path
from typing import Any

BASE = Path(__file__).resolve().parent.parent / "installed/server_probe.py"
EXPECTED_BASE = "057cb3ab9da3b0f79b42e94607267386ba325ab576b0a4803e854c6747599330"
source = BASE.read_bytes()
if hashlib.sha256(source).hexdigest() != EXPECTED_BASE:
    raise RuntimeError("The validated base probe changed")
tree = ast.parse(source)
if not isinstance(tree.body[-1], ast.Raise):
    raise RuntimeError("The base probe entry point changed")
tree.body.pop()
base: dict[str, Any] = {"__file__": str(BASE), "__name__": "shell_probe_base"}
exec(compile(tree, str(BASE), "exec"), base)
server = base["server"]
current = base["CURRENT"]
rows = base["ROWS"]
clock = time.perf_counter_ns
base["IDENTITY"]["active_probe"] = {"request_cap": 32, "thread_cap_per_request": 64, "coordinator_cap_per_request": 64}

if base["IDENTITY"]["instrumented"]:
    from metabrowser.inventory_engine.coordinator import InventoryCoordinator, InventoryReadSession

    original_to_thread = base["original_to_thread"]

    async def traced_to_thread(func: Any, /, *args: Any, **kwargs: Any) -> Any:
        row = current.get()
        if row is None or row.get("closed"):
            return await original_to_thread(func, *args, **kwargs)
        if len(row["threads"]) == 64:
            row["thread_overflow"] += 1
            return await original_to_thread(func, *args, **kwargs)
        span: dict[str, Any] = {"function": getattr(func, "__qualname__", type(func).__name__), "submit_ns": clock()}
        row["threads"].append(span)

        def worker() -> Any:
            span["worker_start_ns"] = clock()
            cpu_start = time.thread_time_ns()
            try:
                result = func(*args, **kwargs)
            finally:
                span["thread_cpu_ns"] = time.thread_time_ns() - cpu_start
                span["worker_end_ns"] = clock()
            # Retain constant-size measurements the provider already computed. Never
            # copy projections or traverse the index for diagnostic purposes.
            if getattr(func, "__name__", "") == "_read_sync":
                span["provider"] = {
                    "metrics": dataclasses.asdict(result.metrics),
                    "work": dataclasses.asdict(result.work),
                    "phase": str(result.state.phase),
                    "coverage_complete": result.state.coverage.complete,
                    "progress": dataclasses.asdict(result.state.progress),
                    "queries": [{"kind": type(q).__name__, "id": q.query_id} for q in args[0].queries],
                }
            return result

        try:
            return await original_to_thread(worker)
        finally:
            span["resume_ns"] = clock()

    base["asyncio"].to_thread = traced_to_thread

    def wrap_read(original: Any) -> Any:
        @functools.wraps(original)
        async def read(*args: Any, **kwargs: Any) -> Any:
            row = current.get()
            if row is None or row.get("closed"):
                return await original(*args, **kwargs)
            if len(row["coordinator"]) == 64:
                row["coordinator_overflow"] += 1
                return await original(*args, **kwargs)
            span = {"function": original.__qualname__, "start_ns": clock()}
            row["coordinator"].append(span)
            try:
                return await original(*args, **kwargs)
            finally:
                span["end_ns"] = clock()
        return read

    InventoryCoordinator.read = wrap_read(InventoryCoordinator.read)
    InventoryReadSession.read = wrap_read(InventoryReadSession.read)

    async def traced_index(*args: Any, **kwargs: Any) -> Any:
        base["mark"]("index_start")
        try:
            return await base["instrumented_index"](*args, **kwargs)
        finally:
            base["mark"]("index_end")

    server.index = traced_index
    sequence = itertools.count()

    class RequestProbe:
        def __init__(self, app: Any) -> None:
            self.app = app

        async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
            if scope["type"] != "http" or scope["path"] not in {"/view/", "/api/tree"}:
                await self.app(scope, receive, send)
                return
            number = next(sequence)
            if number >= 32:
                base["IDENTITY"]["request_overflow"] = number - 31
                await self.app(scope, receive, send)
                return
            row: dict[str, Any] = {
                "request": number, "path": scope["path"],
                "query": scope["query_string"].decode("ascii"),
                "asgi_enter_ns": clock(), "marks_ns": {}, "threads": [],
                "coordinator": [], "thread_overflow": 0, "coordinator_overflow": 0,
            }
            token = current.set(row)

            async def measured_send(message: Any) -> None:
                if message["type"] == "http.response.start":
                    row["response_start_ns"] = clock()
                    row["status"] = message["status"]
                await send(message)

            try:
                await self.app(scope, receive, measured_send)
            finally:
                row["asgi_end_ns"] = clock()
                row["closed"] = True
                rows.append(row)
                current.reset(token)

    server.app.add_middleware(RequestProbe)

raise SystemExit(base["main"]())
