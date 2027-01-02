"""CLI implementation for ``metab backends`` (ps, attach, detach, check)."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from metabrowser.backends.cli_specs import parse_backend_binding, resolve_single_token
from metabrowser.backends.conformance import run_conformance_check
from metabrowser.backends.control import (
    list_running_servers,
    resolve_target_server,
    send_control_request,
)
from metabrowser.backends.protocol import BackendEndpoint, BackendError, validate_backend_id
from metabrowser.cli.core.output import OutputManager
from metabrowser.errors import CLIError


def _resolve_server_or_raise(*, root: Path | None, instance_id: str | None) -> Any:
    try:
        return resolve_target_server(root=root, instance_id=instance_id)
    except (LookupError, ValueError) as exc:
        raise CLIError(str(exc)) from exc


async def _gather_ps(root: Path | None) -> dict[str, Any]:
    servers = list_running_servers(root=root)
    rows: list[dict[str, Any]] = []
    for desc in servers:
        row: dict[str, Any] = desc.public_dict()
        try:
            status, payload = await send_control_request(desc, "GET", "/_control/info")
            if status == 200:
                row["reachable"] = True
                row["generation"] = payload.get("generation", 0)
                row["overlay_digest"] = payload.get("overlay_digest", "base")
                row["backends"] = payload.get("backends", [])
            else:
                row["reachable"] = False
                row["error"] = payload.get("error", f"HTTP {status}")
                row["backends"] = []
        except Exception as exc:
            row["reachable"] = False
            row["error"] = str(exc)
            row["backends"] = []
        rows.append(row)
    return {"servers": rows, "count": len(rows)}


def run_backends_ps(*, root: Path | None, output: OutputManager) -> None:
    payload = asyncio.run(_gather_ps(root))
    if output.is_structured:
        output.structured_data(payload)
        return
    servers = payload["servers"]
    if not servers:
        output.text("No running Metabrowser servers found.")
        return
    for srv in servers:
        backends = srv.get("backends") or []
        summary = (
            ", ".join(f"{b['id']} ({b['state']})" for b in backends)
            if backends
            else "no backends attached"
        )
        output.text(
            f"{srv['instance_id']}  pid={srv['pid']}  root={srv['root']}  "
            f"url={srv['url']}  [{summary}]"
        )


def run_backends_attach(
    *,
    binding: str,
    root: Path | None,
    instance_id: str | None,
    token_env: str | None,
    token_file: Path | None,
    token_stdin: bool,
    output: OutputManager,
) -> None:
    backend_id, url = parse_backend_binding(binding)
    try:
        BackendEndpoint.from_url(backend_id, url)
    except (BackendError, ValueError) as exc:
        raise CLIError(str(exc)) from exc
    token = resolve_single_token(
        token_env=token_env,
        token_file=token_file,
        token_stdin=token_stdin,
    )
    descriptor = _resolve_server_or_raise(root=root, instance_id=instance_id)
    try:
        status, payload = asyncio.run(
            send_control_request(
                descriptor,
                "POST",
                "/_control/attach",
                {"backend_id": backend_id, "url": url, "token": token},
            )
        )
    except Exception as exc:
        raise CLIError(
            f"failed to reach control listener for {descriptor.instance_id}: {exc}"
        ) from exc
    if status != 200:
        raise CLIError(str(payload.get("error") or f"attach failed with HTTP {status}"))
    if output.is_structured:
        output.structured_data({"instance_id": descriptor.instance_id, **payload})
        return
    backend = payload.get("backend") or {}
    plugins = ", ".join(backend.get("plugins") or ()) or "none"
    output.text(
        f"Attached backend '{backend_id}' to {descriptor.instance_id} "
        f"(state={backend.get('state', 'running')}, plugins={plugins}, "
        f"generation={payload.get('generation')})."
    )


def run_backends_detach(
    *,
    backend_id: str,
    root: Path | None,
    instance_id: str | None,
    output: OutputManager,
) -> None:
    try:
        validated = validate_backend_id(backend_id)
    except ValueError as exc:
        raise CLIError(str(exc)) from exc
    descriptor = _resolve_server_or_raise(root=root, instance_id=instance_id)
    try:
        status, payload = asyncio.run(
            send_control_request(
                descriptor,
                "POST",
                "/_control/detach",
                {"backend_id": validated},
            )
        )
    except Exception as exc:
        raise CLIError(
            f"failed to reach control listener for {descriptor.instance_id}: {exc}"
        ) from exc
    if status != 200:
        raise CLIError(str(payload.get("error") or f"detach failed with HTTP {status}"))
    if output.is_structured:
        output.structured_data({"instance_id": descriptor.instance_id, **payload})
        return
    output.text(
        f"Detached backend '{validated}' from {descriptor.instance_id} "
        f"(generation={payload.get('generation')})."
    )


def run_backends_check(
    *,
    url: str,
    backend_id: str,
    root: Path,
    token_env: str | None,
    token_file: Path | None,
    token_stdin: bool,
    output: OutputManager,
) -> None:
    try:
        endpoint = BackendEndpoint.from_url(backend_id, url)
    except (BackendError, ValueError) as exc:
        raise CLIError(str(exc)) from exc
    token = resolve_single_token(
        token_env=token_env,
        token_file=token_file,
        token_stdin=token_stdin,
    )
    report = asyncio.run(
        run_conformance_check(
            endpoint,
            token=token,
            served_root=root.expanduser().resolve(),
        )
    )
    payload = report.to_dict()
    if output.is_structured:
        output.structured_data(payload)
    else:
        for item in report.checks:
            mark = "PASS" if item.passed else "FAIL"
            output.text(f"[{mark}] {item.name}: {item.detail}")
        summary = "passed" if report.ok else "failed"
        output.text(
            f"Conformance check {summary} for {endpoint.base_url} "
            f"({sum(1 for c in report.checks if c.passed)}/{len(report.checks)} checks passed)."
        )
    if not report.ok:
        raise CLIError(f"backend conformance check failed for {endpoint.base_url}")


__all__ = [
    "run_backends_attach",
    "run_backends_check",
    "run_backends_detach",
    "run_backends_ps",
]
