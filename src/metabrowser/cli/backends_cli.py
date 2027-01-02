"""CLI implementation for ``metab backends`` (ps, list, enable, disable, revoke, add, remove, attach, detach, check)."""

from __future__ import annotations

import asyncio
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import typer

from metabrowser.backends.cli_specs import parse_backend_binding, resolve_single_token
from metabrowser.backends.conformance import run_conformance_check
from metabrowser.backends.control import (
    list_running_servers,
    resolve_target_server,
    send_control_request,
)
from metabrowser.backends.discovery import (
    DiscoveredBackend,
    discover_backends,
    resolve_checkout_identity,
)
from metabrowser.backends.protocol import BackendEndpoint, BackendError, validate_backend_id
from metabrowser.backends.registry import (
    TrustRegistry,
    TrustRegistryError,
    broadcast_control_action,
    broadcast_revoke_sync,
)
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


def _discover_all_candidates(
    root: Path,
    registry: TrustRegistry,
) -> tuple[Any, list[DiscoveredBackend]]:
    checkout, discovered = discover_backends(root)
    by_id: dict[str, DiscoveredBackend] = {c.backend_id: c for c in discovered}
    for manual in registry.manual_candidates_for(checkout):
        if manual.backend_id not in by_id:
            by_id[manual.backend_id] = manual
    return checkout, [by_id[k] for k in sorted(by_id)]


def run_backends_list(*, root: Path, output: OutputManager) -> None:
    registry = TrustRegistry()
    try:
        checkout, candidates = _discover_all_candidates(root, registry)
        rows: list[dict[str, Any]] = []
        for cand in candidates:
            trust_status, record = registry.evaluate_trust(checkout, cand)
            rows.append(
                {
                    **cand.to_wire_dict(),
                    "trust_status": trust_status,
                    "approved_digest": record.launch_digest if record is not None else None,
                    "decision": record.decision if record is not None else None,
                }
            )
    except TrustRegistryError as exc:
        raise CLIError(str(exc)) from exc

    payload: dict[str, Any] = {
        "root": str(checkout.served_root),
        "primary_checkout": str(checkout.primary_checkout),
        "is_linked_worktree": checkout.is_linked_worktree,
        "backends": rows,
        "count": len(rows),
    }
    if output.is_structured:
        output.structured_data(payload)
        return
    if not rows:
        output.text(f"No plugin backends discovered for {checkout.served_root}.")
        return
    for row in rows:
        digest = str(row["launch_digest"] or "")[:12] or "-"
        output.text(
            f"{row['id']}  source={row['source']}  trust={row['trust_status']}  "
            f"digest={digest}  exec_cwd={row['exec_cwd']}"
        )


def run_backends_enable(
    *,
    backend_id: str,
    root: Path,
    yes: bool,
    output: OutputManager,
) -> None:
    try:
        validated = validate_backend_id(backend_id)
    except ValueError as exc:
        raise CLIError(str(exc)) from exc
    registry = TrustRegistry()
    try:
        checkout, candidates = _discover_all_candidates(root, registry)
    except TrustRegistryError as exc:
        raise CLIError(str(exc)) from exc
    candidate = next((c for c in candidates if c.backend_id == validated), None)
    if candidate is None:
        raise CLIError(
            f"backend '{validated}' was not discovered for {root.expanduser().resolve()}"
        )
    if candidate.status != "ready":
        raise CLIError(
            f"backend '{validated}' cannot be enabled (status={candidate.status}): "
            f"{candidate.error or 'unavailable'}"
        )

    if not yes:
        if not sys.stdin.isatty():
            raise CLIError(
                f"refusing non-interactive approval for '{validated}' without --yes; "
                f"inspect with `metab backends list -C {checkout.served_root}` and re-run with --yes"
            )
        typer.echo(f"Approve plugin backend '{validated}':", err=True)
        typer.echo(f"  source:          {candidate.source}", err=True)
        typer.echo(f"  exec_cwd:        {candidate.exec_cwd}", err=True)
        typer.echo(f"  argv:            {list(candidate.argv)}", err=True)
        typer.echo(f"  env_passthrough: {list(candidate.env_passthrough)}", err=True)
        typer.echo(f"  launch_digest:   {candidate.launch_digest}", err=True)
        if not typer.confirm("Approve and enable this backend?", default=False):
            raise CLIError("approval cancelled")

    try:
        record = registry.approve(checkout, candidate)
    except TrustRegistryError as exc:
        raise CLIError(str(exc)) from exc

    notified = asyncio.run(
        broadcast_control_action(
            checkout,
            path="/_control/enable",
            payload={"backend_id": validated, "launch_digest": record.launch_digest},
        )
    )
    if output.is_structured:
        output.structured_data({"record": record.to_wire_dict(), "notified_servers": notified})
        return
    output.text(f"Approved and enabled backend '{validated}' (digest={record.launch_digest[:12]}).")


def run_backends_disable(*, backend_id: str, root: Path, output: OutputManager) -> None:
    try:
        validated = validate_backend_id(backend_id)
    except ValueError as exc:
        raise CLIError(str(exc)) from exc
    checkout = resolve_checkout_identity(root)
    registry = TrustRegistry()
    try:
        record = registry.set_decision(checkout, validated, "disabled")
    except TrustRegistryError as exc:
        raise CLIError(str(exc)) from exc
    notified = broadcast_revoke_sync(checkout, validated)
    if output.is_structured:
        output.structured_data({"record": record.to_wire_dict(), "notified_servers": notified})
        return
    output.text(f"Disabled backend '{validated}' for {checkout.default_exec_cwd}.")


def run_backends_revoke(*, backend_id: str, root: Path, output: OutputManager) -> None:
    try:
        validated = validate_backend_id(backend_id)
    except ValueError as exc:
        raise CLIError(str(exc)) from exc
    checkout = resolve_checkout_identity(root)
    registry = TrustRegistry()
    try:
        record = registry.set_decision(checkout, validated, "revoked")
    except TrustRegistryError as exc:
        raise CLIError(str(exc)) from exc
    notified = broadcast_revoke_sync(checkout, validated)
    if output.is_structured:
        output.structured_data({"record": record.to_wire_dict(), "notified_servers": notified})
        return
    output.text(
        f"Revoked backend '{validated}' for {checkout.default_exec_cwd} "
        f"(notified {len(notified)} running server(s))."
    )


def run_backends_add(
    *,
    backend_id: str,
    root: Path,
    command: Sequence[str],
    env_passthrough: Sequence[str],
    output: OutputManager,
) -> None:
    try:
        validated = validate_backend_id(backend_id)
    except ValueError as exc:
        raise CLIError(str(exc)) from exc
    if not command:
        raise CLIError("provide a command after `--` (e.g. `metab backends add demo -- ./run.sh`)")
    checkout = resolve_checkout_identity(root)
    registry = TrustRegistry()
    try:
        record = registry.add_manual(
            checkout,
            validated,
            argv=command,
            env_passthrough=env_passthrough,
        )
    except TrustRegistryError as exc:
        raise CLIError(str(exc)) from exc
    if output.is_structured:
        output.structured_data({"record": record.to_wire_dict()})
        return
    output.text(
        f"Added and approved manual backend '{validated}' "
        f"(digest={record.launch_digest[:12]}, exec_cwd={record.exec_cwd})."
    )


def run_backends_remove(*, backend_id: str, root: Path, output: OutputManager) -> None:
    try:
        validated = validate_backend_id(backend_id)
    except ValueError as exc:
        raise CLIError(str(exc)) from exc
    checkout = resolve_checkout_identity(root)
    registry = TrustRegistry()
    try:
        removed = registry.remove(checkout, validated)
    except TrustRegistryError as exc:
        raise CLIError(str(exc)) from exc
    notified = broadcast_revoke_sync(checkout, validated)
    if output.is_structured:
        output.structured_data(
            {"removed": removed, "backend_id": validated, "notified_servers": notified}
        )
        return
    if removed:
        output.text(f"Removed backend '{validated}' from trust registry.")
    else:
        output.text(f"No trust registry entry found for '{validated}'.")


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
    "run_backends_add",
    "run_backends_attach",
    "run_backends_check",
    "run_backends_detach",
    "run_backends_disable",
    "run_backends_enable",
    "run_backends_list",
    "run_backends_ps",
    "run_backends_remove",
    "run_backends_revoke",
]
