"""Diagnostic-only timings attached at the CLI's normal Uvicorn configuration."""
import asyncio
import functools
import json
import os
import sys
import time
from pathlib import Path

import uvicorn

original_config = uvicorn.Config.__init__
sink = os.open(os.environ["ATTR_SPANS"], os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
clock = time.monotonic_ns


def output(data):
    os.write(sink, (json.dumps(data) + "\n").encode())


@functools.wraps(original_config)
def configure(self, *args, **kwargs):
    server = sys.modules["metabrowser.server"]
    original = server.index
    lines = []

    def line_event(code, line):
        lines.append((line, clock(), time.thread_time_ns()))

    # Per-code events instrument only the shell's Python source lines and leave the
    # concurrently walking index alone. Durations across await include its wait.
    mon = sys.monitoring
    mon.use_tool_id(3, "startup-attribution")
    mon.register_callback(3, mon.events.LINE, line_event)
    mon.set_local_events(3, original.__code__, mon.events.LINE)

    @functools.wraps(original)
    async def measure_shell(*args, **kwargs):
        lines.clear()
        start = clock()
        try:
            return await original(*args, **kwargs)
        finally:
            points = lines + [(0, clock(), time.thread_time_ns())]
            output({"shell": (clock()-start)/1e6,
                    "start": start/1e6,
                    "steps": sorted([
                      (line, (end-begin)/1e6, (endcpu-cpu)/1e6)
                      for (line,begin,cpu),(_,end,endcpu) in zip(points,points[1:])
                    ], key=lambda v:-v[1])[:24]})

    server.index = measure_shell
    old_thread = asyncio.to_thread

    @functools.wraps(old_thread)
    async def traced(fn, *args, **kwargs):
        name = getattr(fn, "__qualname__", "")
        if not any(x in name for x in ("checked_out_head","discover_repository_context","index.<locals>", "file_loader.<locals>")):
            return await old_thread(fn, *args, **kwargs)
        if "file_loader" in name:
            paths = [c.cell_contents for c in (fn.__closure__ or ()) if isinstance(c.cell_contents, Path)]
            if not paths or paths[0].name != "styles.css":
                return await old_thread(fn, *args, **kwargs)
            name += ":" + str(paths[0].name)
        queued = clock()
        def work():
            begin = clock()
            cpu = time.thread_time_ns()
            try:
                return fn(*args, **kwargs)
            finally:
                times.extend((begin, clock(), time.thread_time_ns()-cpu))
        times = []
        try:
            return await old_thread(work)
        finally:
            if times:
                begin,end,cpu = times
                output({"thread":name,"start":queued/1e6,"queue_ms":(begin-queued)/1e6,
                        "work_ms":(end-begin)/1e6,"cpu_ms":cpu/1e6,"resume_ms":(clock()-end)/1e6})
    asyncio.to_thread = traced
    return original_config(self, *args, **kwargs)

uvicorn.Config.__init__ = configure
