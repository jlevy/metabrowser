"""Diagnostic-only wrappers installed when the product constructs its Uvicorn configuration."""
import asyncio
import functools
import json
import os
import sys
import time

import uvicorn

original_config = uvicorn.Config.__init__
sink = os.open(os.environ["ATTR_SPANS"], os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
clock = time.monotonic_ns


def elapsed(label, start):
    data = (label, start / 1e6, (clock() - start) / 1e6)
    os.write(sink, (json.dumps(data) + "\n").encode())


def wrap_async(owner, name, *, skip=False):
    original = getattr(owner, name, None)
    if original is None:
        return

    @functools.wraps(original)
    async def wrapped(*args, **kwargs):
        start = clock()
        try:
            if skip:
                return None
            return await original(*args, **kwargs)
        finally:
            elapsed(name, start)

    setattr(owner, name, wrapped)


@functools.wraps(original_config)
def configure(self, *args, **kwargs):
    # Already imported by the regular CLI at this point. Do not preload application modules.
    server = sys.modules["metabrowser.server"]
    wrap_async(server, "prepare_initial_history", skip=os.environ["ATTR_CASE"] == "nohistory")
    wrap_async(server, "_read_tree_from_provider")
    wrap_async(server, "index")
    if store := sys.modules.get("metabrowser.checkout_store"):
        wrap_async(store.CheckoutStore, "open")
    old_thread = asyncio.to_thread

    @functools.wraps(old_thread)
    async def in_thread(fn, *args, **kwargs):
        label = getattr(fn, "__name__", "")
        if label not in {"checked_out_head", "discover_repository_context", "_read_origin", "prefixes"}:
            return await old_thread(fn, *args, **kwargs)
        start = clock()
        try:
            if label == "checked_out_head" and os.environ["ATTR_CASE"] == "nohead":
                # This diagnostic corpus has a symbolic HEAD naming an absent ref.
                return None
            return await old_thread(fn, *args, **kwargs)
        finally:
            elapsed("await:" + label, start)

    asyncio.to_thread = in_thread
    return original_config(self, *args, **kwargs)


uvicorn.Config.__init__ = configure
