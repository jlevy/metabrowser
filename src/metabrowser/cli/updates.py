"""Check installed ``metab`` CLI and macOS app versions against local floors and remote releases.

Evaluates local compatibility offline first (installed ``metab`` against the macOS app's
declared minimum CLI and the installed macOS app against this CLI's minimum app floor),
then optionally queries PyPI and ``https://metabrowser.dev/releases.json`` with a short
bounded timeout and a 1-hour cache at ``<cache_dir>/update-check.json``.

Remote failures never crash the command or hide local compatibility results.
"""

from __future__ import annotations

import contextlib
import http.client
import json
import os
import re
import ssl
import tempfile
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final, Literal

from metabrowser import __version__
from metabrowser.cli.core.output import OutputManager
from metabrowser.cli.doctor import (
    DOCTOR_APP_ENV,
    MetabInstallMethod,
    metab_install,
    metab_upgrade_command,
)
from metabrowser.cli.present import (
    APP_VERSION_KEY,
    DEFAULT_BUNDLE_IDS,
    MACOS_RELEASES_URL,
    MINIMUM_MACOS_APP_VERSION,
    MINIMUM_METAB_KEY,
    look_up_app,
    meets_release,
    read_info_plist,
)
from metabrowser.connectivity import is_offline_env

SCHEMA_VERSION: Final = 1
CACHE_FILENAME: Final = "update-check.json"
CACHE_TTL_S: Final = 3600.0
REMOTE_TIMEOUT_S: Final = 4.0
REMOTE_MAX_BYTES: Final = 2 * 1024 * 1024

PYPI_URL: Final = "https://pypi.org/pypi/metabrowser/json"
RELEASES_URL: Final = "https://metabrowser.dev/releases.json"
WEBSITE_URL: Final = "https://metabrowser.dev"
DOCS_URL: Final = "https://metabrowser.dev/docs/"
INSTALLATION_GUIDE_URL: Final = "https://metabrowser.dev/docs/installation.html"
CLI_UPDATE_COMMAND: Final = "uv tool install metabrowser@latest"

type RemoteStatus = Literal["ok", "cached", "offline", "partial", "unavailable"]
type OverallStatus = Literal[
    "up_to_date", "update_available", "action_required", "offline", "partial"
]
type RecommendationSeverity = Literal["required", "recommended", "optional"]
type FetchJSON = Callable[[str, float], dict[str, Any]]


@dataclass(frozen=True, slots=True)
class Recommendation:
    """One prioritized update action emitted by ``metab updates``."""

    id: str
    priority: int
    severity: RecommendationSeverity
    title: str
    summary: str
    action: str
    command: str | None = None
    url: str | None = None

    def to_json(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "priority": self.priority,
            "severity": self.severity,
            "title": self.title,
            "summary": self.summary,
            "action": self.action,
            "command": self.command,
            "url": self.url,
        }


@dataclass(frozen=True, slots=True)
class RemoteReleaseInfo:
    """Latest published versions retrieved from PyPI and ``metabrowser.dev/releases.json``."""

    latest_cli: str | None = None
    latest_app: str | None = None
    latest_app_minimum_cli: str | None = None
    app_download_url: str | None = None
    app_release_url: str | None = None
    website_url: str = WEBSITE_URL
    docs_url: str = DOCS_URL
    checked_at: str | None = None
    remote_status: RemoteStatus = "offline"
    remote_errors: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class UpdateReport:
    """Complete result of ``metab updates`` (local compatibility plus optional remote check)."""

    status: OverallStatus
    remote_status: RemoteStatus
    checked_at: str | None
    installed_cli: str
    app_minimum_cli: str | None
    latest_cli: str | None
    cli_behind_app_minimum: bool
    cli_update_available: bool
    installed_app: str | None
    cli_minimum_app: str
    latest_app: str | None
    latest_app_minimum_cli: str | None
    app_behind_cli_minimum: bool
    app_update_available: bool
    app_download_url: str | None
    app_release_url: str | None
    website_url: str
    docs_url: str
    recommendations: tuple[Recommendation, ...]
    remote_errors: tuple[str, ...]
    cli_update_command: str = CLI_UPDATE_COMMAND

    def to_json(self) -> dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION,
            "status": self.status,
            "remote_status": self.remote_status,
            "checked_at": self.checked_at,
            "cli": {
                "installed": self.installed_cli,
                "app_minimum": self.app_minimum_cli,
                "latest": self.latest_cli,
                "behind_app_minimum": self.cli_behind_app_minimum,
                "update_available": self.cli_update_available,
                "update_command": self.cli_update_command,
            },
            "app": {
                "installed": self.installed_app,
                "cli_minimum": self.cli_minimum_app,
                "latest": self.latest_app,
                "latest_minimum_cli": self.latest_app_minimum_cli,
                "behind_cli_minimum": self.app_behind_cli_minimum,
                "update_available": self.app_update_available,
                "download_url": self.app_download_url,
                "release_url": self.app_release_url,
                "website_url": self.website_url,
            },
            "recommendations": [item.to_json() for item in self.recommendations],
            "remote_errors": list(self.remote_errors),
        }


def _now_iso(epoch_s: float) -> str:
    return datetime.fromtimestamp(epoch_s, tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


_PEP440_RE: Final = re.compile(
    r"^(?:(?P<epoch>\d+)!)?"
    r"(?P<release>\d+(?:\.\d+)*)"
    r"(?:(?P<pre_l>a|b|rc)(?P<pre_n>\d+))?"
    r"(?:\.post(?P<post>\d+))?"
    r"(?:[.-]dev(?P<dev>\d*))?"
    r"(?:\+[A-Za-z0-9]+(?:\.[A-Za-z0-9]+)*)?$",
    re.IGNORECASE,
)
_PRE_ORDER: Final[dict[str, int]] = {"a": 0, "b": 1, "rc": 2}


@dataclass(frozen=True, slots=True)
class _ParsedVersion:
    raw: str
    base_version: str
    is_prerelease: bool
    is_devrelease: bool
    sort_key: tuple[int, tuple[int, ...], tuple[int, int], tuple[int, int], tuple[int, int]]

    def __lt__(self, other: _ParsedVersion) -> bool:
        return self.sort_key < other.sort_key


def _parse_version(raw: str | None) -> _ParsedVersion | None:
    if not raw:
        return None
    token = raw.strip().split()[0]
    match = _PEP440_RE.fullmatch(token)
    if match is None:
        return None
    epoch = int(match.group("epoch")) if match.group("epoch") else 0
    release_parts = tuple(int(part) for part in match.group("release").split("."))
    trimmed = list(release_parts)
    while len(trimmed) > 1 and trimmed[-1] == 0:
        trimmed.pop()
    pre_l = match.group("pre_l")
    pre_n = int(match.group("pre_n")) if match.group("pre_n") else 0
    post = match.group("post")
    dev = match.group("dev")
    if pre_l is None and post is None and dev is not None:
        pre_rank = (-1, 0)
    elif pre_l is not None:
        pre_rank = (_PRE_ORDER[pre_l.lower()], pre_n)
    else:
        pre_rank = (3, 0)
    post_rank = (1, int(post)) if post is not None else (0, 0)
    dev_rank = (0, int(dev) if dev else 0) if dev is not None else (1, 0)
    return _ParsedVersion(
        raw=token,
        base_version=match.group("release"),
        is_prerelease=pre_l is not None,
        is_devrelease=dev is not None,
        sort_key=(epoch, tuple(trimmed), pre_rank, post_rank, dev_rank),
    )


def _release_label(raw: str) -> str:
    """Return a clean release string without local build metadata or dev suffixes."""
    cleaned = raw.strip().split("+", 1)[0]
    parsed = _parse_version(cleaned)
    if parsed is None:
        return cleaned
    return parsed.base_version if parsed.is_devrelease else parsed.raw


def _is_older(installed: str | None, target: str | None) -> bool:
    """Whether *installed* is strictly older than *target* under PEP 440 ordering."""
    left = _parse_version(installed)
    right = _parse_version(target)
    if left is None or right is None:
        return False
    return left < right


def _latest_pypi_version(payload: dict[str, Any]) -> str | None:
    """Extract the newest non-yanked stable release from a PyPI JSON payload.

    Uses ``info.version`` only when ``releases`` is absent (or ``None``); when ``releases``
    is present and every release was rejected (yanked, empty, or prerelease), returns
    ``None`` instead of reviving a rejected version from ``info.version``.
    """
    if "releases" in payload and payload["releases"] is not None:
        releases = payload["releases"]
        if not isinstance(releases, dict):
            return None
        stable: list[_ParsedVersion] = []
        for ver_str, files in releases.items():
            parsed = _parse_version(str(ver_str))
            if parsed is None or parsed.is_prerelease or parsed.is_devrelease:
                continue
            if not isinstance(files, list) or not files:
                continue
            if all(isinstance(item, dict) and item.get("yanked") is True for item in files):
                continue
            stable.append(parsed)
        return max(stable).raw if stable else None
    info = payload.get("info")
    if isinstance(info, dict):
        raw = info.get("version")
        if isinstance(raw, str):
            parsed = _parse_version(raw)
            if parsed is not None and not parsed.is_prerelease and not parsed.is_devrelease:
                return parsed.raw
    return None


def _strict_version_token(value: object) -> str | None:
    """Accept only a whole-string PEP 440 version with no surrounding whitespace."""
    if not isinstance(value, str) or not value or value != value.strip():
        return None
    return value if _parse_version(value) is not None else None


def _parse_releases_manifest(
    payload: dict[str, Any],
) -> tuple[str | None, str | None, str | None, str | None, str, str]:
    """Extract validated macOS release fields and site URLs from ``releases.json``."""
    if payload.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("Unsupported releases.json schema version")
    macos = payload.get("macos")
    latest_app: str | None = None
    min_cli: str | None = None
    download_url: str | None = None
    release_url: str | None = None
    if isinstance(macos, dict):
        latest_app = _strict_version_token(macos.get("latest"))
        min_cli = _strict_version_token(macos.get("minimum_cli"))
        raw_download = macos.get("download_url")
        if isinstance(raw_download, str) and raw_download.startswith("https://"):
            download_url = raw_download
        raw_release = macos.get("release_url")
        if isinstance(raw_release, str) and raw_release.startswith("https://"):
            release_url = raw_release
    raw_web = payload.get("website_url")
    website_url = (
        raw_web if isinstance(raw_web, str) and raw_web.startswith("https://") else WEBSITE_URL
    )
    raw_docs = payload.get("docs_url")
    docs_url = (
        raw_docs if isinstance(raw_docs, str) and raw_docs.startswith("https://") else DOCS_URL
    )
    return latest_app, min_cli, download_url, release_url, website_url, docs_url


def _ssl_context() -> ssl.SSLContext:
    return ssl.create_default_context()


def fetch_json(url: str, timeout_s: float = REMOTE_TIMEOUT_S) -> dict[str, Any]:
    """Fetch a bounded HTTPS JSON document with a short timeout."""
    if not url.startswith("https://"):
        raise ValueError(f"Refusing non-HTTPS update URL: {url}")
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": f"metabrowser/{__version__}",
        },
    )
    with urllib.request.urlopen(request, timeout=timeout_s, context=_ssl_context()) as response:
        raw = response.read(REMOTE_MAX_BYTES + 1)
    if len(raw) > REMOTE_MAX_BYTES:
        raise ValueError("Update response exceeded size limit")
    parsed = json.loads(raw.decode("utf-8"))
    if not isinstance(parsed, dict):
        raise ValueError("Update response was not a JSON object")
    return parsed


def _default_cache_path() -> Path | None:
    try:
        from metabrowser.cache.mount_locality import resolve_cache_location

        return resolve_cache_location(emit_warning=False).active.path / CACHE_FILENAME
    except Exception:
        try:
            return Path.home() / ".cache" / "metabrowser" / CACHE_FILENAME
        except Exception:
            return None


def _read_cache(path: Path | None, *, now_epoch: float, ttl_s: float) -> RemoteReleaseInfo | None:
    if path is None or not path.is_file():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(raw, dict) or raw.get("schema_version") != SCHEMA_VERSION:
        return None
    checked_epoch = raw.get("checked_epoch")
    if not isinstance(checked_epoch, (int, float)):
        return None
    age = now_epoch - float(checked_epoch)
    if age < 0 or age > ttl_s:
        return None
    raw_cli = raw.get("latest_cli")
    latest_cli = (
        raw_cli.strip()
        if isinstance(raw_cli, str) and _parse_version(raw_cli) is not None
        else None
    )
    raw_app = raw.get("latest_app")
    latest_app = (
        raw_app.strip()
        if isinstance(raw_app, str) and _parse_version(raw_app) is not None
        else None
    )
    if latest_cli is None and latest_app is None:
        return None
    raw_min_cli = raw.get("latest_app_minimum_cli")
    latest_app_min_cli = (
        raw_min_cli.strip()
        if isinstance(raw_min_cli, str) and _parse_version(raw_min_cli) is not None
        else None
    )
    raw_download = raw.get("app_download_url")
    download_url = (
        raw_download
        if isinstance(raw_download, str) and raw_download.startswith("https://")
        else None
    )
    raw_release = raw.get("app_release_url")
    release_url = (
        raw_release if isinstance(raw_release, str) and raw_release.startswith("https://") else None
    )
    return RemoteReleaseInfo(
        latest_cli=latest_cli,
        latest_app=latest_app,
        latest_app_minimum_cli=latest_app_min_cli,
        app_download_url=download_url,
        app_release_url=release_url,
        website_url=(
            raw["website_url"]
            if isinstance(raw.get("website_url"), str) and raw["website_url"].startswith("https://")
            else WEBSITE_URL
        ),
        docs_url=(
            raw["docs_url"]
            if isinstance(raw.get("docs_url"), str) and raw["docs_url"].startswith("https://")
            else DOCS_URL
        ),
        checked_at=raw["checked_at"] if isinstance(raw.get("checked_at"), str) else None,
        remote_status="cached",
        remote_errors=(),
    )


def _write_cache(path: Path | None, info: RemoteReleaseInfo, *, now_epoch: float) -> None:
    if path is None:
        return
    payload = {
        "schema_version": SCHEMA_VERSION,
        "checked_epoch": now_epoch,
        "checked_at": info.checked_at,
        "latest_cli": info.latest_cli,
        "latest_app": info.latest_app,
        "latest_app_minimum_cli": info.latest_app_minimum_cli,
        "app_download_url": info.app_download_url,
        "app_release_url": info.app_release_url,
        "website_url": info.website_url,
        "docs_url": info.docs_url,
    }
    tmp_path: Path | None = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=".update-check-",
            suffix=".tmp",
            delete=False,
        ) as fh:
            tmp_path = Path(fh.name)
            fh.write(json.dumps(payload, indent=2) + "\n")
        with contextlib.suppress(OSError):
            tmp_path.chmod(0o600)
        os.replace(tmp_path, path)
        tmp_path = None
    except OSError:
        if tmp_path is not None:
            with contextlib.suppress(OSError):
                tmp_path.unlink()


def discover_installed_app() -> tuple[str | None, str | None]:
    """Read ``(app_version, app_minimum_cli)`` from the running or installed macOS app bundle."""
    bundle_path: Path | None = None
    doctor_app = os.environ.get(DOCTOR_APP_ENV, "")
    if doctor_app and os.path.isabs(doctor_app):
        candidate = Path(doctor_app)
        if read_info_plist(candidate) is not None:
            bundle_path = candidate
    if bundle_path is None:
        finding = look_up_app(DEFAULT_BUNDLE_IDS)
        if finding.bundle_path:
            bundle_path = Path(finding.bundle_path)
    if bundle_path is None:
        return None, None
    info = read_info_plist(bundle_path)
    if info is None:
        return None, None
    raw_version = info.get(APP_VERSION_KEY)
    raw_min = info.get(MINIMUM_METAB_KEY)
    app_version = (
        raw_version.strip() if isinstance(raw_version, str) and raw_version.strip() else None
    )
    app_min_cli = raw_min.strip() if isinstance(raw_min, str) and raw_min.strip() else None
    return app_version, app_min_cli


def _fetch_remote(
    *,
    offline: bool,
    refresh: bool,
    cache_path: Path | None,
    ttl_s: float,
    timeout_s: float,
    fetcher: FetchJSON,
    now_epoch: float,
) -> RemoteReleaseInfo:
    if offline:
        return RemoteReleaseInfo(remote_status="offline")
    if not refresh:
        cached = _read_cache(cache_path, now_epoch=now_epoch, ttl_s=ttl_s)
        if cached is not None:
            return cached

    checked_at = _now_iso(now_epoch)
    errors: list[str] = []
    latest_cli: str | None = None
    latest_app: str | None = None
    latest_app_min_cli: str | None = None
    download_url: str | None = None
    release_url: str | None = None
    website_url = WEBSITE_URL
    docs_url = DOCS_URL

    pypi_ok = False
    try:
        pypi_payload = fetcher(PYPI_URL, timeout_s)
        latest_cli = _latest_pypi_version(pypi_payload)
        if latest_cli is not None:
            pypi_ok = True
        else:
            errors.append("PyPI response did not include a readable metabrowser version.")
    except (
        OSError,
        TimeoutError,
        urllib.error.URLError,
        http.client.HTTPException,
        ValueError,
        json.JSONDecodeError,
    ) as exc:
        errors.append(f"Could not check PyPI: {exc}")

    releases_ok = False
    try:
        releases_payload = fetcher(RELEASES_URL, timeout_s)
        (
            latest_app,
            latest_app_min_cli,
            download_url,
            release_url,
            website_url,
            docs_url,
        ) = _parse_releases_manifest(releases_payload)
        if latest_app is not None:
            releases_ok = True
        else:
            errors.append("releases.json did not include a readable macOS app version.")
    except (
        OSError,
        TimeoutError,
        urllib.error.URLError,
        http.client.HTTPException,
        ValueError,
        json.JSONDecodeError,
    ) as exc:
        errors.append(f"Could not check metabrowser.dev/releases.json: {exc}")

    if pypi_ok and releases_ok:
        remote_status: RemoteStatus = "ok"
    elif pypi_ok or releases_ok:
        remote_status = "partial"
    else:
        remote_status = "unavailable"

    info = RemoteReleaseInfo(
        latest_cli=latest_cli,
        latest_app=latest_app,
        latest_app_minimum_cli=latest_app_min_cli,
        app_download_url=download_url,
        app_release_url=release_url,
        website_url=website_url,
        docs_url=docs_url,
        checked_at=checked_at if (pypi_ok or releases_ok) else None,
        remote_status=remote_status,
        remote_errors=tuple(errors),
    )
    if remote_status == "ok":
        _write_cache(cache_path, info, now_epoch=now_epoch)
    return info


def _cli_upgrade_action(method: MetabInstallMethod, *, accelerated: bool) -> str:
    """Reader-facing action guidance matching the selected CLI's install method."""
    if method == "uv_tool" and accelerated:
        return "Update this uv tool install while keeping its YAML accelerator, or open Settings > CLI Setup."
    if method == "uv_tool":
        return "Update this uv tool install in your terminal or open Settings > CLI Setup."
    if method == "pipx":
        return "Update this pipx install in your terminal or open Settings > CLI Setup."
    if method == "checkout":
        return "Update this source checkout in your terminal or open Settings > CLI Setup."
    return "Install metab with uv in your terminal or open Settings > CLI Setup."


def check_updates(
    *,
    refresh: bool = False,
    app_version: str | None = None,
    app_min_cli: str | None = None,
    installed_cli: str | None = None,
    offline: bool | None = None,
    cache_path: Path | None = None,
    ttl_s: float = CACHE_TTL_S,
    timeout_s: float = REMOTE_TIMEOUT_S,
    fetcher: FetchJSON = fetch_json,
    now: Callable[[], float] = time.time,
    install_method: MetabInstallMethod | None = None,
    install_path: Path | None = None,
    yaml_parser: str | None = None,
) -> UpdateReport:
    """Evaluate local CLI/app compatibility and optionally fetch latest published releases."""
    cli_version = __version__ if installed_cli is None else installed_cli.strip()

    if install_method is None or install_path is None:
        detected_method, detected_path = metab_install()
        resolved_method = detected_method if install_method is None else install_method
        resolved_install_path = detected_path if install_path is None else install_path
    else:
        resolved_method = install_method
        resolved_install_path = install_path

    if yaml_parser is None:
        from softschema import yaml_parser_mode

        resolved_parser = yaml_parser_mode()
    else:
        resolved_parser = yaml_parser

    if app_version is None and app_min_cli is None:
        discovered_app, discovered_min = discover_installed_app()
        resolved_app = discovered_app
        resolved_app_min = discovered_min
    else:
        resolved_app = app_version.strip() if app_version and app_version.strip() else None
        resolved_app_min = app_min_cli.strip() if app_min_cli and app_min_cli.strip() else None
        if resolved_app is None or resolved_app_min is None:
            discovered_app, discovered_min = discover_installed_app()
            if resolved_app is None:
                resolved_app = discovered_app
            if resolved_app_min is None:
                resolved_app_min = discovered_min

    # Local offline comparisons first (zero network required).
    cli_behind_app_minimum = bool(
        resolved_app_min is not None and meets_release(cli_version, resolved_app_min) is False
    )
    app_behind_cli_minimum = bool(
        resolved_app is not None and meets_release(resolved_app, MINIMUM_MACOS_APP_VERSION) is False
    )

    is_offline = is_offline_env() if offline is None else offline
    resolved_cache = _default_cache_path() if cache_path is None else cache_path
    remote = _fetch_remote(
        offline=is_offline,
        refresh=refresh,
        cache_path=resolved_cache,
        ttl_s=ttl_s,
        timeout_s=timeout_s,
        fetcher=fetcher,
        now_epoch=now(),
    )

    app_update_available = bool(
        app_behind_cli_minimum
        or (resolved_app is not None and _is_older(resolved_app, remote.latest_app))
    )
    cli_update_available = bool(_is_older(cli_version, remote.latest_cli))

    recommendations: list[Recommendation] = []
    cli_label = _release_label(cli_version)
    remedy_target = resolved_app_min or cli_label
    upgrade_remedy = metab_upgrade_command(
        resolved_method,
        resolved_install_path,
        remedy_target,
        parser=resolved_parser,
    )
    cli_update_command = upgrade_remedy.command or CLI_UPDATE_COMMAND
    cli_action = _cli_upgrade_action(
        resolved_method,
        accelerated=(resolved_method == "uv_tool" and resolved_parser == "c-first"),
    )

    # Priority 1 (Highest): Native macOS app update.
    if app_update_available:
        target_app = remote.latest_app
        if app_behind_cli_minimum:
            usable_target = (
                target_app
                if target_app is not None
                and meets_release(target_app, MINIMUM_MACOS_APP_VERSION) is True
                else None
            )
            title = (
                f"Update Metabrowser to {usable_target}"
                if usable_target
                else f"Update Metabrowser to {MINIMUM_MACOS_APP_VERSION} or later"
            )
            summary = (
                f"Metabrowser {resolved_app} is older than {MINIMUM_MACOS_APP_VERSION}, "
                f"required by metab {cli_label}."
            )
            severity: RecommendationSeverity = "required"
        else:
            title = f"Update Metabrowser to {target_app}"
            summary = f"Metabrowser {resolved_app} is installed; {target_app} is available."
            severity = "recommended"
        recommendations.append(
            Recommendation(
                id="app_update",
                priority=1,
                severity=severity,
                title=title,
                summary=summary,
                action=(
                    f"Visit {remote.website_url}, download the latest disk image, quit Metabrowser, "
                    "drag it to Applications to replace your current copy, and reopen."
                ),
                command=None,
                url=remote.website_url or MACOS_RELEASES_URL,
            )
        )

    # Priority 2: CLI behind app's recommended minimum.
    if cli_behind_app_minimum and resolved_app_min is not None:
        minimum_unreleased = bool(
            remote.latest_cli is not None and _is_older(remote.latest_cli, resolved_app_min)
        )
        if minimum_unreleased and resolved_method != "checkout":
            recommendations.append(
                Recommendation(
                    id="cli_minimum",
                    priority=2,
                    severity="required",
                    title=f"Update metab to {resolved_app_min} or later",
                    summary=(
                        f"metab {cli_label} is older than {resolved_app_min}, required by this "
                        f"Metabrowser app, and {resolved_app_min} is not published on PyPI yet "
                        f"(latest on PyPI is {remote.latest_cli})."
                    ),
                    action=(
                        "Wait for the release on PyPI, or choose a local development build in "
                        "Settings > CLI Setup > Choose metab…."
                    ),
                    command=None,
                    url=INSTALLATION_GUIDE_URL,
                )
            )
        else:
            recommendations.append(
                Recommendation(
                    id="cli_minimum",
                    priority=2,
                    severity="required",
                    title=f"Update metab to {resolved_app_min} or later",
                    summary=(
                        f"metab {cli_label} is older than {resolved_app_min}, "
                        "recommended by this Metabrowser app."
                    ),
                    action=cli_action,
                    command=cli_update_command,
                    url=INSTALLATION_GUIDE_URL,
                )
            )
    # Priority 3: Newer CLI published on PyPI (optional when local minimum is satisfied).
    elif cli_update_available and remote.latest_cli is not None:
        recommendations.append(
            Recommendation(
                id="cli_update",
                priority=3,
                severity="optional",
                title=f"Update metab to {remote.latest_cli}",
                summary=f"metab {cli_label} is installed; {remote.latest_cli} is available on PyPI.",
                action=cli_action,
                command=cli_update_command,
                url=INSTALLATION_GUIDE_URL,
            )
        )

    if any(item.severity == "required" for item in recommendations):
        status: OverallStatus = "action_required"
    elif recommendations:
        status = "update_available"
    elif remote.remote_status in {"ok", "cached"}:
        status = "up_to_date"
    elif remote.remote_status == "offline":
        status = "offline"
    else:
        status = "partial"

    return UpdateReport(
        status=status,
        remote_status=remote.remote_status,
        checked_at=remote.checked_at,
        installed_cli=cli_version,
        app_minimum_cli=resolved_app_min,
        latest_cli=remote.latest_cli,
        cli_behind_app_minimum=cli_behind_app_minimum,
        cli_update_available=cli_update_available,
        installed_app=resolved_app,
        cli_minimum_app=MINIMUM_MACOS_APP_VERSION,
        latest_app=remote.latest_app,
        latest_app_minimum_cli=remote.latest_app_minimum_cli,
        app_behind_cli_minimum=app_behind_cli_minimum,
        app_update_available=app_update_available,
        app_download_url=remote.app_download_url,
        app_release_url=remote.app_release_url,
        website_url=remote.website_url,
        docs_url=remote.docs_url,
        recommendations=tuple(recommendations),
        remote_errors=remote.remote_errors,
        cli_update_command=cli_update_command,
    )


def emit_updates_report(report: UpdateReport, *, output: OutputManager) -> None:
    """Emit *report* in structured JSON/YAML or plain terminal text."""

    def _print_text() -> None:
        cli_line = f"metab CLI: {report.installed_cli}"
        if report.app_minimum_cli:
            cli_line += f" (app recommends {report.app_minimum_cli}+)"
        if report.latest_cli:
            cli_line += f" (latest: {report.latest_cli})"
        output.text(cli_line)

        if report.installed_app:
            app_line = f"Metabrowser.app: {report.installed_app}"
            if report.latest_app:
                app_line += f" (latest: {report.latest_app})"
            output.text(app_line)
        elif report.latest_app:
            output.text(f"Metabrowser.app: not installed (latest: {report.latest_app})")
        else:
            output.text("Metabrowser.app: not detected")

        if report.recommendations:
            output.text("")
            for item in report.recommendations:
                output.text(f"{item.priority}. {item.title}")
                output.text(f"   {item.summary}")
                output.text(f"   {item.action}")
                if item.command:
                    output.text(f"   Command: {item.command}")
                elif item.url:
                    output.text(f"   URL: {item.url}")
        elif report.status == "up_to_date":
            output.text("")
            if report.installed_app:
                output.text("Metabrowser and metab are up to date.")
            else:
                output.text("metab is up to date.")
        elif report.status == "offline":
            output.text("")
            output.text("Offline mode active. Local compatibility checks passed.")
        else:
            output.text("")
            output.text("Could not reach remote update sources. Local compatibility checks passed.")

        if report.remote_errors:
            for err in report.remote_errors:
                output.warn(err)

    output.data(report.to_json(), _print_text)


__all__ = [
    "CACHE_FILENAME",
    "CACHE_TTL_S",
    "CLI_UPDATE_COMMAND",
    "DOCS_URL",
    "INSTALLATION_GUIDE_URL",
    "PYPI_URL",
    "RELEASES_URL",
    "REMOTE_TIMEOUT_S",
    "SCHEMA_VERSION",
    "WEBSITE_URL",
    "Recommendation",
    "RemoteReleaseInfo",
    "UpdateReport",
    "check_updates",
    "discover_installed_app",
    "emit_updates_report",
    "fetch_json",
]
