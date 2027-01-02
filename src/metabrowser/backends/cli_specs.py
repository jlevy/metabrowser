"""CLI argument parsing for ``--backend`` and secret token sources.

Tokens are never accepted on the command line or inside URLs; callers supply
them via ``--backend-token-env``, ``--backend-token-file``, or ``--token-stdin``.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

from metabrowser.backends.protocol import (
    BackendAuthError,
    BackendEndpoint,
    BackendError,
    read_token_from_env,
    read_token_from_file,
    validate_backend_id,
)
from metabrowser.errors import CLIError
from metabrowser.plugin_loader.runtime import StartupBackendSpec


def parse_backend_binding(raw: str) -> tuple[str, str]:
    """Parse ``<id>=<loopback-url>`` into ``(backend_id, url)``."""
    backend_id, sep, url = raw.partition("=")
    if not sep or not backend_id or not url:
        raise CLIError(f"invalid --backend value {raw!r}; expected <id>=http://127.0.0.1:<port>")
    try:
        validated = validate_backend_id(backend_id.strip())
    except ValueError as exc:
        raise CLIError(str(exc)) from exc
    return validated, url.strip()


def resolve_single_token(
    *,
    token_env: str | None = None,
    token_file: Path | None = None,
    token_stdin: bool = False,
    environ: Mapping[str, str] | None = None,
) -> str:
    """Read one bearer token from an env var, ``0600`` file, or stdin."""
    chosen = sum(bool(x) for x in (token_env, token_file, token_stdin))
    if chosen == 0:
        raise CLIError(
            "a bearer token source is required: pass --token-env <VAR>, "
            "--token-file <PATH>, or --token-stdin"
        )
    if chosen > 1:
        raise CLIError(
            "choose exactly one token source: --token-env, --token-file, or --token-stdin"
        )
    try:
        if token_env is not None:
            return read_token_from_env(token_env, environ=environ or os.environ)
        if token_file is not None:
            return read_token_from_file(token_file)
        raw = sys.stdin.read().strip()
        if not raw or any(ch in raw for ch in ("\r", "\n")):
            raise BackendAuthError("bearer token read from stdin is empty or contains newlines")
        return raw
    except (BackendAuthError, OSError) as exc:
        raise CLIError(str(exc)) from exc


def _parse_per_backend_map(
    items: Sequence[str] | None,
    *,
    flag_name: str,
    known_ids: Sequence[str],
) -> dict[str, str]:
    mapping: dict[str, str] = {}
    if not items:
        return mapping
    for raw in items:
        if "=" in raw:
            bid, _, val = raw.partition("=")
            bid = bid.strip()
            val = val.strip()
            if not bid or not val:
                raise CLIError(f"invalid {flag_name} value {raw!r}; expected <id>=<value>")
            if bid not in known_ids:
                raise CLIError(f"{flag_name} names unknown backend '{bid}'")
            mapping[bid] = val
        elif len(known_ids) == 1:
            mapping[known_ids[0]] = raw.strip()
        else:
            raise CLIError(
                f"when multiple --backend flags are passed, prefix {flag_name} with <id>="
            )
    return mapping


def resolve_startup_backends(
    backends: Sequence[str] | None,
    *,
    token_envs: Sequence[str] | None = None,
    token_files: Sequence[str] | None = None,
    environ: Mapping[str, str] | None = None,
) -> list[StartupBackendSpec]:
    """Parse repeatable ``--backend <id>=<url>`` flags and resolve their bearer tokens."""
    if not backends:
        if token_envs or token_files:
            raise CLIError("--backend-token-env/--backend-token-file require --backend")
        return []

    parsed: list[tuple[str, str]] = []
    seen_ids: list[str] = []
    for raw in backends:
        bid, url = parse_backend_binding(raw)
        if bid in seen_ids:
            raise CLIError(f"duplicate --backend id '{bid}'")
        seen_ids.append(bid)
        parsed.append((bid, url))

    env_map = _parse_per_backend_map(
        token_envs, flag_name="--backend-token-env", known_ids=seen_ids
    )
    file_map = _parse_per_backend_map(
        token_files, flag_name="--backend-token-file", known_ids=seen_ids
    )

    specs: list[StartupBackendSpec] = []
    for bid, url in parsed:
        try:
            endpoint = BackendEndpoint.from_url(bid, url)
        except (BackendError, ValueError) as exc:
            raise CLIError(str(exc)) from exc
        env_var = env_map.get(bid)
        file_str = file_map.get(bid)
        if env_var is not None and file_str is not None:
            raise CLIError(
                f"backend '{bid}' cannot specify both --backend-token-env and --backend-token-file"
            )
        token = resolve_single_token(
            token_env=env_var,
            token_file=Path(file_str) if file_str is not None else None,
            token_stdin=False,
            environ=environ,
        )
        specs.append(StartupBackendSpec(backend_id=bid, endpoint=endpoint, token=token))
    return specs


__all__ = [
    "parse_backend_binding",
    "resolve_single_token",
    "resolve_startup_backends",
]
