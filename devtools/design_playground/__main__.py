"""CLI entry point for the Metabrowser Design System Playground.

Usage:
    uv --config-file uv.toml run --frozen python -m devtools.design_playground
"""

from __future__ import annotations

import argparse
import socket
import threading
import time
import webbrowser
from pathlib import Path

import uvicorn

from devtools.design_playground.server import REPO_ROOT, create_playground_app


def _pick_free_port(host: str) -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((host, 0))
        return int(sock.getsockname()[1])


def _open_when_ready(url: str, host: str, port: int) -> None:
    deadline = time.monotonic() + 10.0
    while time.monotonic() < deadline:
        try:
            with socket.create_connection((host, port), timeout=0.25):
                webbrowser.open(url)
                return
        except OSError:
            time.sleep(0.1)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m devtools.design_playground",
        description="Launch the interactive Metabrowser Design System Playground.",
    )
    parser.add_argument("--host", default="127.0.0.1", help="Loopback bind address.")
    parser.add_argument(
        "--port",
        type=int,
        default=0,
        help="TCP port to bind (0 picks an ephemeral free port).",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=REPO_ROOT,
        help="Repository checkout served behind the playground.",
    )
    parser.add_argument(
        "--cache-dir",
        type=Path,
        default=None,
        help="Optional isolated cache directory for fontset saves and pulls.",
    )
    parser.add_argument(
        "--no-open",
        action="store_true",
        help="Do not open the URL in the default browser.",
    )
    args = parser.parse_args(argv)

    port = args.port if args.port > 0 else _pick_free_port(args.host)
    url = f"http://{args.host}:{port}/"
    app = create_playground_app(args.root, cache_root=args.cache_dir)

    print(f"PLAYGROUND_URL={url}", flush=True)
    if not args.no_open:
        threading.Thread(
            target=_open_when_ready,
            args=(url, args.host, port),
            daemon=True,
        ).start()

    uvicorn.run(app, host=args.host, port=port, log_level="warning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
