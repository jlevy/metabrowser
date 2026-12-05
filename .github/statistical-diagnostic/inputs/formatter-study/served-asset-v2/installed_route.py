"""Offline smoke of the installed production URL builder and ASGI static route."""

import asyncio
import gzip
import hashlib
import json
import sys
from pathlib import Path
from urllib.parse import urlsplit

from metabrowser import server


async def main() -> None:
    installed = Path(sys.prefix).resolve()
    assert Path(server.__file__).resolve().is_relative_to(installed)
    path = server._static_asset_url("formatters.js")
    address = urlsplit(path)
    messages = []
    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}
    async def send(message):
        messages.append(message)
    await server.app({"type": "http", "asgi": {"version": "3.0", "spec_version": "2.4"},
                      "http_version": "1.1", "method": "GET", "scheme": "http",
                      "path": address.path, "raw_path": address.path.encode(),
                      "root_path": "", "query_string": address.query.encode(),
                      "headers": [(b"host", b"127.0.0.1:9031"), (b"accept-encoding", b"gzip"),
                                  (b"cache-control", b"no-cache")],
                      "client": ("127.0.0.1", 42000), "server": ("127.0.0.1", 9031)}, receive, send)
    start, *parts = messages
    assert start["type"] == "http.response.start" and start["status"] == 200
    headers = dict(start["headers"])
    assert b"immutable" in headers[b"cache-control"] and b"location" not in headers
    assert all(x["type"] == "http.response.body" for x in parts) and not parts[-1].get("more_body", False)
    wire = b"".join(x.get("body", b"") for x in parts)
    encoding = headers.get(b"content-encoding", b"identity")
    assert encoding in (b"gzip", b"identity")
    body = gzip.decompress(wire) if encoding == b"gzip" else wire
    assert body == (server.STATIC_DIR / "formatters.js").read_bytes()
    print(json.dumps({"path": path, "bytes": len(body), "sha256": hashlib.sha256(body).hexdigest(),
                      "status": start["status"], "encoding": encoding.decode(), "immutable": True}))


if __name__ == "__main__":
    asyncio.run(main())
