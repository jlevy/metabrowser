"""Language-neutral ``mb-backend/v1`` protocol conformance runner.

Validates any Python or non-Python backend against the required endpoints,
mandatory bearer authentication (both missing and wrong credentials), declarative
remote manifest validation, asset digest/length integrity, path-traversal
refusal, and declared hook behavior. Used by both ``metab backends check`` and
automated polyglot tests.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from metabrowser.backends.client import BackendClient, send_loopback_http
from metabrowser.backends.protocol import (
    BACKEND_PROTOCOL_VERSION,
    DEFAULT_HEALTH_TIMEOUT_S,
    MAX_HEALTH_BYTES,
    BackendEndpoint,
    BackendError,
    is_forbidden_response_header,
)
from metabrowser.backends.remote_manifest import (
    RemoteLoadedPlugin,
    RemoteManifestError,
    parse_remote_plugin_declaration,
)


@dataclass(frozen=True, slots=True)
class ConformanceCheckItem:
    """Result of one named protocol conformance probe."""

    name: str
    passed: bool
    detail: str


@dataclass(slots=True)
class ConformanceReport:
    """Structured conformance report returned by :func:`run_conformance_check`."""

    endpoint: str
    backend_id: str
    protocol: str = BACKEND_PROTOCOL_VERSION
    instance_id: str | None = None
    capabilities: tuple[str, ...] = ()
    plugins: tuple[str, ...] = ()
    checks: list[ConformanceCheckItem] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return bool(self.checks) and all(item.passed for item in self.checks)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "endpoint": self.endpoint,
            "backend_id": self.backend_id,
            "protocol": self.protocol,
            "instance_id": self.instance_id,
            "capabilities": list(self.capabilities),
            "plugins": list(self.plugins),
            "checks": [
                {"name": item.name, "passed": item.passed, "detail": item.detail}
                for item in self.checks
            ],
        }


async def run_conformance_check(
    endpoint: BackendEndpoint,
    *,
    token: str,
    served_root: Path,
) -> ConformanceReport:
    """Execute the full ``mb-backend/v1`` conformance checklist against *endpoint*."""
    report = ConformanceReport(endpoint=endpoint.base_url, backend_id=endpoint.backend_id)
    client = BackendClient(endpoint, token=token, served_root=served_root)

    # 1. Missing bearer token must be rejected with 401 on /_mb/health.
    try:
        await client.verify_auth_required()
        report.checks.append(
            ConformanceCheckItem(
                name="auth_missing_rejected_401",
                passed=True,
                detail="unauthenticated GET /_mb/health returned 401",
            )
        )
    except BackendError as exc:
        report.checks.append(
            ConformanceCheckItem(
                name="auth_missing_rejected_401",
                passed=False,
                detail=str(exc),
            )
        )
        return report

    # 2. Wrong bearer token must also be rejected with 401.
    wrong_token = f"{token}-invalid-probe"
    try:
        bad_resp = await send_loopback_http(
            endpoint,
            method="GET",
            target="/_mb/health",
            headers={
                "Authorization": f"Bearer {wrong_token}",
                "X-Metabrowser-Protocol": BACKEND_PROTOCOL_VERSION,
            },
            timeout_s=DEFAULT_HEALTH_TIMEOUT_S,
            max_response_bytes=MAX_HEALTH_BYTES,
        )
        wrong_ok = bad_resp.status == 401
        report.checks.append(
            ConformanceCheckItem(
                name="auth_wrong_token_rejected_401",
                passed=wrong_ok,
                detail=(
                    "wrong bearer token returned 401"
                    if wrong_ok
                    else f"expected 401 for wrong bearer token, got {bad_resp.status}"
                ),
            )
        )
    except BackendError as exc:
        report.checks.append(
            ConformanceCheckItem(
                name="auth_wrong_token_rejected_401",
                passed=False,
                detail=str(exc),
            )
        )
        return report

    # 3. Authenticated /_mb/health handshake and peer identity.
    try:
        health = await client.health(check_peer=True)
        report.instance_id = health.instance_id
        report.capabilities = tuple(health.capabilities)
        report.checks.append(
            ConformanceCheckItem(
                name="health_handshake",
                passed=True,
                detail=f"status={health.status} instance_id={health.instance_id}",
            )
        )
    except BackendError as exc:
        report.checks.append(
            ConformanceCheckItem(name="health_handshake", passed=False, detail=str(exc))
        )
        return report

    # 4. Authenticated /_mb/manifest and strict declarative remote manifest validation.
    try:
        manifest_resp = await client.fetch_manifest()
        report.checks.append(
            ConformanceCheckItem(
                name="manifest_envelope",
                passed=True,
                detail=(
                    f"generation={manifest_resp.generation} plugins={len(manifest_resp.plugins)}"
                ),
            )
        )
    except BackendError as exc:
        report.checks.append(
            ConformanceCheckItem(name="manifest_envelope", passed=False, detail=str(exc))
        )
        return report

    parsed_plugins: list[RemoteLoadedPlugin] = []
    manifest_errors: list[str] = []
    for decl in manifest_resp.plugins:
        try:
            parsed_plugins.append(parse_remote_plugin_declaration(endpoint.backend_id, decl))
        except RemoteManifestError as exc:
            manifest_errors.append(str(exc))
    report.plugins = tuple(plugin.name for plugin in parsed_plugins)
    report.checks.append(
        ConformanceCheckItem(
            name="remote_manifests_declarative",
            passed=not manifest_errors and bool(parsed_plugins),
            detail=(
                f"validated {len(parsed_plugins)} declarative plugin manifest(s)"
                if not manifest_errors and parsed_plugins
                else "; ".join(manifest_errors) or "backend declared zero plugins"
            ),
        )
    )
    if manifest_errors or not parsed_plugins:
        return report

    # 5. Unauthenticated /_mb/manifest must also reject with 401.
    unauth_manifest = await send_loopback_http(
        endpoint,
        method="GET",
        target="/_mb/manifest",
        headers={"X-Metabrowser-Protocol": BACKEND_PROTOCOL_VERSION},
        timeout_s=DEFAULT_HEALTH_TIMEOUT_S,
        max_response_bytes=MAX_HEALTH_BYTES,
    )
    report.checks.append(
        ConformanceCheckItem(
            name="manifest_auth_required_401",
            passed=unauth_manifest.status == 401,
            detail=(
                "unauthenticated GET /_mb/manifest returned 401"
                if unauth_manifest.status == 401
                else f"expected 401, got {unauth_manifest.status}"
            ),
        )
    )

    # 6. Every declared static asset matches byte length + SHA-256 and rejects traversal.
    asset_errors: list[str] = []
    verified_assets = 0
    for plugin in parsed_plugins:
        for entry in plugin.assets.values():
            try:
                await client.fetch_static_asset(plugin.name, entry)
                verified_assets += 1
            except BackendError as exc:
                asset_errors.append(str(exc))
        # Path traversal probe on static endpoint.
        trav = await send_loopback_http(
            endpoint,
            method="GET",
            target=f"/_mb/static/{plugin.name}/..%2Fmanifest.toml",
            headers={
                "Authorization": f"Bearer {token}",
                "X-Metabrowser-Protocol": BACKEND_PROTOCOL_VERSION,
                "X-Metabrowser-Root": str(served_root.resolve()),
            },
            timeout_s=DEFAULT_HEALTH_TIMEOUT_S,
            max_response_bytes=MAX_HEALTH_BYTES,
        )
        if trav.status not in (400, 403, 404):
            asset_errors.append(
                f"static traversal probe on {plugin.name} returned unexpected HTTP {trav.status}"
            )
        for h_name, _h_val in trav.headers:
            if is_forbidden_response_header(h_name):
                asset_errors.append(f"static response emitted forbidden header {h_name!r}")

    report.checks.append(
        ConformanceCheckItem(
            name="static_assets_verified",
            passed=not asset_errors,
            detail=(
                f"verified {verified_assets} asset(s) by exact byte length and SHA-256"
                if not asset_errors
                else "; ".join(asset_errors)
            ),
        )
    )

    # 7. Probe declared GET hooks (best-effort liveness + header policy + auth check).
    hook_errors: list[str] = []
    probed_hooks = 0
    for plugin in parsed_plugins:
        for hook in plugin.manifest.data_hook:
            unauth_hook = await send_loopback_http(
                endpoint,
                method=hook.methods[0],
                target=f"/_mb/hook/{plugin.name}/{hook.route}",
                headers={"X-Metabrowser-Protocol": BACKEND_PROTOCOL_VERSION},
                timeout_s=DEFAULT_HEALTH_TIMEOUT_S,
                max_response_bytes=MAX_HEALTH_BYTES,
            )
            if unauth_hook.status != 401:
                hook_errors.append(
                    f"unauthenticated hook {plugin.name}/{hook.route} returned "
                    f"HTTP {unauth_hook.status}, expected 401"
                )
            if "GET" in hook.methods:
                try:
                    res = await client.call_hook(
                        plugin.name,
                        hook.route,
                        method="GET",
                        allowed_methods=tuple(hook.methods),
                    )
                    if res.status >= 500:
                        hook_errors.append(
                            f"hook {plugin.name}/{hook.route} returned HTTP {res.status}"
                        )
                    probed_hooks += 1
                except BackendError as exc:
                    hook_errors.append(str(exc))

    report.checks.append(
        ConformanceCheckItem(
            name="hooks_auth_and_policy",
            passed=not hook_errors,
            detail=(
                f"verified auth and policy across {probed_hooks} GET hook(s)"
                if not hook_errors
                else "; ".join(hook_errors)
            ),
        )
    )
    return report
