"""Unit tests for ``metab updates`` (``src/metabrowser/cli/updates.py``)."""

from __future__ import annotations

import http.client
import io
import json
import os
import plistlib
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import Any

import pytest

from metabrowser.cli.app import run_cli
from metabrowser.cli.doctor import DOCTOR_APP_ENV
from metabrowser.cli.present import APP_VERSION_KEY, MINIMUM_METAB_KEY
from metabrowser.cli.updates import (
    CACHE_TTL_S,
    CLI_UPDATE_COMMAND,
    DOCS_URL,
    PYPI_URL,
    RELEASES_URL,
    WEBSITE_URL,
    check_updates,
)


def _pypi_payload(*versions: str, yanked: set[str] | None = None) -> dict[str, Any]:
    yanked = yanked or set()
    releases: dict[str, list[dict[str, Any]]] = {}
    for ver in versions:
        releases[ver] = [{"filename": f"metabrowser-{ver}.whl", "yanked": ver in yanked}]
    return {
        "info": {"version": versions[-1] if versions else "0.0.0"},
        "releases": releases,
    }


def _releases_payload(latest: str = "0.3.2", minimum_cli: str = "0.21.0") -> dict[str, Any]:
    return {
        "schema_version": 1,
        "macos": {
            "latest": latest,
            "minimum_cli": minimum_cli,
            "download_url": (
                f"https://github.com/jlevy/metabrowser/releases/download/"
                f"macos-v{latest}/Metabrowser-{latest}-arm64.dmg"
            ),
            "release_url": f"https://github.com/jlevy/metabrowser/releases/tag/macos-v{latest}",
        },
        "website_url": WEBSITE_URL,
        "docs_url": DOCS_URL,
    }


def test_offline_evaluates_local_cli_behind_app_minimum_without_network(tmp_path: Path) -> None:
    calls: list[str] = []

    def forbid_network(url: str, _timeout: float) -> dict[str, Any]:
        calls.append(url)
        raise AssertionError(f"unexpected network call: {url}")

    report = check_updates(
        installed_cli="0.21.0",
        app_version="0.3.3",
        app_min_cli="0.22.0",
        offline=True,
        cache_path=tmp_path / "update-check.json",
        fetcher=forbid_network,
        install_method="uv_tool",
        install_path=tmp_path,
        yaml_parser="pure-python",
    )

    assert calls == []
    assert report.remote_status == "offline"
    assert report.status == "action_required"
    assert report.cli_behind_app_minimum is True
    assert report.cli_update_available is False
    assert report.app_behind_cli_minimum is False
    assert len(report.recommendations) == 1
    rec = report.recommendations[0]
    assert rec.id == "cli_minimum"
    assert rec.priority == 2
    assert rec.severity == "required"
    assert rec.command == CLI_UPDATE_COMMAND
    assert "0.22.0" in rec.title


def test_offline_evaluates_app_behind_cli_minimum_as_priority_one(tmp_path: Path) -> None:
    report = check_updates(
        installed_cli="0.22.0",
        app_version="0.1.0",
        app_min_cli="0.22.0",
        offline=True,
        cache_path=tmp_path / "update-check.json",
    )

    assert report.remote_status == "offline"
    assert report.status == "action_required"
    assert report.app_behind_cli_minimum is True
    assert report.app_update_available is True
    assert len(report.recommendations) == 1
    rec = report.recommendations[0]
    assert rec.id == "app_update"
    assert rec.priority == 1
    assert rec.severity == "required"
    assert rec.url == WEBSITE_URL


def test_priority_ordering_puts_native_app_above_cli_minimum_and_optional_cli(
    tmp_path: Path,
) -> None:
    def fake_fetch(url: str, _timeout: float) -> dict[str, Any]:
        if url == PYPI_URL:
            return _pypi_payload("0.21.0", "0.22.0", "0.23.0rc1", "0.24.0", yanked={"0.24.0"})
        if url == RELEASES_URL:
            return _releases_payload(latest="0.3.3", minimum_cli="0.22.0")
        raise AssertionError(url)

    # Both app outdated AND CLI behind installed app's minimum.
    both_required = check_updates(
        installed_cli="0.20.0",
        app_version="0.3.2",
        app_min_cli="0.21.0",
        offline=False,
        cache_path=tmp_path / "cache-1.json",
        fetcher=fake_fetch,
    )
    assert both_required.latest_cli == "0.22.0"
    assert both_required.latest_app == "0.3.3"
    assert both_required.status == "action_required"
    assert [r.id for r in both_required.recommendations] == ["app_update", "cli_minimum"]
    assert [r.priority for r in both_required.recommendations] == [1, 2]

    # App outdated AND CLI meets installed app's minimum, with newer CLI on PyPI.
    app_and_optional_cli = check_updates(
        installed_cli="0.21.0",
        app_version="0.3.2",
        app_min_cli="0.21.0",
        offline=False,
        cache_path=tmp_path / "cache-2.json",
        fetcher=fake_fetch,
    )
    assert app_and_optional_cli.status == "update_available"
    assert [r.id for r in app_and_optional_cli.recommendations] == ["app_update", "cli_update"]
    assert [r.priority for r in app_and_optional_cli.recommendations] == [1, 3]
    assert app_and_optional_cli.recommendations[0].severity == "recommended"
    assert app_and_optional_cli.recommendations[1].severity == "optional"

    # Both up to date.
    current = check_updates(
        installed_cli="0.22.0",
        app_version="0.3.3",
        app_min_cli="0.22.0",
        offline=False,
        cache_path=tmp_path / "cache-3.json",
        fetcher=fake_fetch,
    )
    assert current.status == "up_to_date"
    assert current.recommendations == ()


def test_pep440_dev_build_comparisons(tmp_path: Path) -> None:
    def fake_fetch(url: str, _timeout: float) -> dict[str, Any]:
        if url == PYPI_URL:
            return _pypi_payload("0.21.0")
        return _releases_payload(latest="0.3.2", minimum_cli="0.21.0")

    # Checkout 0.22.0.dev3+abc meets 0.22.0 minimum and is ahead of PyPI 0.21.0.
    dev_ahead = check_updates(
        installed_cli="0.22.0.dev3+abc1234",
        app_version="0.3.2",
        app_min_cli="0.22.0",
        offline=False,
        cache_path=tmp_path / "dev-1.json",
        fetcher=fake_fetch,
    )
    assert dev_ahead.cli_behind_app_minimum is False
    assert dev_ahead.cli_update_available is False
    assert dev_ahead.status == "up_to_date"

    # Once 0.22.0 final ships on PyPI, 0.22.0.dev3 is older than final 0.22.0.
    def fake_fetch_released(url: str, _timeout: float) -> dict[str, Any]:
        if url == PYPI_URL:
            return _pypi_payload("0.21.0", "0.22.0")
        return _releases_payload(latest="0.3.2", minimum_cli="0.21.0")

    dev_behind_final = check_updates(
        installed_cli="0.22.0.dev3+abc1234",
        app_version="0.3.2",
        app_min_cli="0.22.0",
        offline=False,
        cache_path=tmp_path / "dev-2.json",
        fetcher=fake_fetch_released,
    )
    assert dev_behind_final.cli_behind_app_minimum is False
    assert dev_behind_final.cli_update_available is True
    assert [r.id for r in dev_behind_final.recommendations] == ["cli_update"]


def test_cache_reused_within_ttl_and_bypassed_by_refresh_or_expiry(tmp_path: Path) -> None:
    cache_path = tmp_path / "update-check.json"
    calls: list[str] = []
    clock = [1_700_000_000.0]

    def fake_fetch(url: str, _timeout: float) -> dict[str, Any]:
        calls.append(url)
        if url == PYPI_URL:
            return _pypi_payload("0.22.0")
        return _releases_payload(latest="0.3.3", minimum_cli="0.22.0")

    first = check_updates(
        installed_cli="0.22.0",
        app_version="0.3.3",
        app_min_cli="0.22.0",
        offline=False,
        cache_path=cache_path,
        fetcher=fake_fetch,
        now=lambda: clock[0],
    )
    assert first.remote_status == "ok"
    assert len(calls) == 2
    assert cache_path.is_file()

    # Within TTL: zero network calls, remote_status == "cached".
    clock[0] += 600.0
    second = check_updates(
        installed_cli="0.22.0",
        app_version="0.3.3",
        app_min_cli="0.22.0",
        offline=False,
        cache_path=cache_path,
        fetcher=fake_fetch,
        now=lambda: clock[0],
    )
    assert second.remote_status == "cached"
    assert second.checked_at == first.checked_at
    assert len(calls) == 2

    # --refresh bypasses cache.
    third = check_updates(
        refresh=True,
        installed_cli="0.22.0",
        app_version="0.3.3",
        app_min_cli="0.22.0",
        offline=False,
        cache_path=cache_path,
        fetcher=fake_fetch,
        now=lambda: clock[0],
    )
    assert third.remote_status == "ok"
    assert len(calls) == 4

    # Past TTL expires cache automatically.
    clock[0] += CACHE_TTL_S + 5.0
    fourth = check_updates(
        installed_cli="0.22.0",
        app_version="0.3.3",
        app_min_cli="0.22.0",
        offline=False,
        cache_path=cache_path,
        fetcher=fake_fetch,
        now=lambda: clock[0],
    )
    assert fourth.remote_status == "ok"
    assert len(calls) == 6


def test_network_failures_degrade_gracefully(tmp_path: Path) -> None:
    def partial_fetch(url: str, _timeout: float) -> dict[str, Any]:
        if url == PYPI_URL:
            return _pypi_payload("0.22.0")
        raise OSError("connection refused")

    partial = check_updates(
        installed_cli="0.21.0",
        app_version="0.3.2",
        app_min_cli="0.21.0",
        offline=False,
        cache_path=tmp_path / "partial.json",
        fetcher=partial_fetch,
    )
    assert partial.remote_status == "partial"
    assert partial.latest_cli == "0.22.0"
    assert partial.latest_app is None
    assert len(partial.remote_errors) == 1
    assert [r.id for r in partial.recommendations] == ["cli_update"]

    def failing_fetch(_url: str, _timeout: float) -> dict[str, Any]:
        raise OSError("network unreachable")

    unavailable = check_updates(
        installed_cli="0.21.0",
        app_version="0.3.2",
        app_min_cli="0.21.0",
        offline=False,
        cache_path=tmp_path / "unavailable.json",
        fetcher=failing_fetch,
    )
    assert unavailable.remote_status == "unavailable"
    assert unavailable.status == "partial"
    assert len(unavailable.remote_errors) == 2


def test_discovers_app_version_and_minimum_from_doctor_app_bundle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bundle = tmp_path / "Metabrowser.app"
    (bundle / "Contents").mkdir(parents=True)
    (bundle / "Contents" / "Info.plist").write_bytes(
        plistlib.dumps(
            {
                "CFBundleIdentifier": "io.github.jlevy.metabrowser",
                APP_VERSION_KEY: "0.3.3",
                MINIMUM_METAB_KEY: "0.22.0",
            }
        )
    )
    monkeypatch.setenv(DOCTOR_APP_ENV, str(bundle))

    report = check_updates(
        installed_cli="0.21.0",
        offline=True,
        cache_path=tmp_path / "cache.json",
    )
    assert report.installed_app == "0.3.3"
    assert report.app_minimum_cli == "0.22.0"
    assert report.cli_behind_app_minimum is True


def test_cli_invocation_emits_json_and_text_offline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("METABROWSER_OFFLINE", "1")
    stdout = io.StringIO()
    stderr = io.StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
        try:
            run_cli(
                [
                    "updates",
                    "--app-version",
                    "0.3.2",
                    "--app-min-cli",
                    "99.0.0",
                    "--json",
                ],
                prog_name="metab",
            )
        except SystemExit as exc:
            assert exc.code in (None, 0)
    payload = json.loads(stdout.getvalue())
    assert payload["schema_version"] == 1
    assert payload["status"] == "action_required"
    assert payload["remote_status"] == "offline"
    assert payload["cli"]["behind_app_minimum"] is True
    assert payload["recommendations"][0]["id"] == "cli_minimum"
    assert os.environ.get("METABROWSER_OFFLINE") == "1"

    text_out = io.StringIO()
    with redirect_stdout(text_out), redirect_stderr(io.StringIO()):
        try:
            run_cli(
                ["updates", "--offline", "--app-version", "0.3.2", "--app-min-cli", "0.1.0"],
                prog_name="metab",
            )
        except SystemExit as exc:
            assert exc.code in (None, 0)
    assert "Offline mode active." in text_out.getvalue()


def test_release_label_strips_local_metadata_unconditionally(tmp_path: Path) -> None:
    report = check_updates(
        installed_cli="0.21.0+g8b0603f",
        app_version="0.3.3",
        app_min_cli="0.22.0",
        offline=True,
        cache_path=tmp_path / "cache.json",
    )
    assert len(report.recommendations) == 1
    assert "0.21.0" in report.recommendations[0].summary
    assert "+g8b0603f" not in report.recommendations[0].summary


def test_pypi_skips_empty_release_files_and_prerelease_info_fallback(tmp_path: Path) -> None:
    def empty_and_pre_fetch(url: str, _timeout: float) -> dict[str, Any]:
        if url == PYPI_URL:
            return {
                "info": {"version": "0.25.0rc1"},
                "releases": {
                    "0.22.0": [],
                    "0.23.0": [{"filename": "metabrowser-0.23.0.whl", "yanked": True}],
                    "0.24.0a1": [{"filename": "metabrowser-0.24.0a1.whl", "yanked": False}],
                },
            }
        if url == RELEASES_URL:
            return _releases_payload(latest="0.3.3", minimum_cli="0.21.0")
        raise AssertionError(url)

    report = check_updates(
        installed_cli="0.21.0",
        app_version="0.3.3",
        app_min_cli="0.21.0",
        offline=False,
        cache_path=tmp_path / "cache.json",
        fetcher=empty_and_pre_fetch,
    )
    assert report.latest_cli is None
    assert report.remote_status == "partial"


def test_cache_validation_rejects_bad_versions_and_non_https_urls(tmp_path: Path) -> None:
    cache_file = tmp_path / "update-check.json"
    cache_file.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "checked_epoch": 1_700_000_000.0,
                "checked_at": "2027-01-01T00:00:00Z",
                "latest_cli": "not-a-version",
                "latest_app": "0.3.3",
                "latest_app_minimum_cli": "bad!!",
                "app_download_url": "http://insecure.example/Metabrowser.dmg",
                "app_release_url": "javascript:alert(1)",
                "website_url": "http://insecure.example",
                "docs_url": "https://metabrowser.dev/docs/",
            }
        ),
        encoding="utf-8",
    )

    def forbid_network(url: str, _timeout: float) -> dict[str, Any]:
        raise AssertionError(f"expected valid cached latest_app to be used without calling {url}")

    report = check_updates(
        installed_cli="0.21.0",
        app_version="0.3.2",
        app_min_cli="0.21.0",
        offline=False,
        cache_path=cache_file,
        fetcher=forbid_network,
        now=lambda: 1_700_000_010.0,
    )
    assert report.remote_status == "cached"
    assert report.latest_cli is None
    assert report.latest_app == "0.3.3"
    assert report.latest_app_minimum_cli is None
    assert report.app_download_url is None
    assert report.app_release_url is None
    assert report.website_url == WEBSITE_URL


def test_app_behind_cli_minimum_ignores_stale_remote_latest_in_title(tmp_path: Path) -> None:
    def stale_manifest_fetch(url: str, _timeout: float) -> dict[str, Any]:
        if url == PYPI_URL:
            return _pypi_payload("0.22.0")
        if url == RELEASES_URL:
            return _releases_payload(latest="0.1.5", minimum_cli="0.21.0")
        raise AssertionError(url)

    report = check_updates(
        installed_cli="0.22.0",
        app_version="0.1.0",
        app_min_cli="0.21.0",
        offline=False,
        cache_path=tmp_path / "cache.json",
        fetcher=stale_manifest_fetch,
    )
    assert report.app_behind_cli_minimum is True
    assert report.recommendations[0].id == "app_update"
    assert report.recommendations[0].title == "Update Metabrowser to 0.2.0 or later"


def test_write_cache_is_atomic_and_leaves_no_temp_files(tmp_path: Path) -> None:
    cache_file = tmp_path / "update-check.json"

    def ok_fetch(url: str, _timeout: float) -> dict[str, Any]:
        if url == PYPI_URL:
            return _pypi_payload("0.22.0")
        if url == RELEASES_URL:
            return _releases_payload(latest="0.3.3", minimum_cli="0.21.0")
        raise AssertionError(url)

    report = check_updates(
        installed_cli="0.21.0",
        app_version="0.3.3",
        app_min_cli="0.21.0",
        offline=False,
        cache_path=cache_file,
        fetcher=ok_fetch,
        now=lambda: 1_700_000_000.0,
    )
    assert report.remote_status == "ok"
    assert cache_file.is_file()
    leftovers = [p.name for p in tmp_path.iterdir() if p.suffix == ".tmp"]
    assert leftovers == []


def test_install_method_detection_selects_pipx_and_accelerated_uv_commands(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pipx_prefix = tmp_path / "pipx-venv"
    pipx_prefix.mkdir()
    (pipx_prefix / "pipx_metadata.json").write_text("{}\n", encoding="utf-8")
    monkeypatch.setattr("metabrowser.cli.doctor.sys.prefix", str(pipx_prefix))

    pipx_report = check_updates(
        installed_cli="0.20.0",
        app_version="0.3.2",
        app_min_cli="0.21.0",
        offline=True,
        cache_path=tmp_path / "pipx-cache.json",
        yaml_parser="pure-python",
    )
    assert pipx_report.cli_update_command == "pipx upgrade metabrowser"
    assert pipx_report.recommendations[0].command == "pipx upgrade metabrowser"

    uv_prefix = tmp_path / "uv-venv"
    uv_prefix.mkdir()
    (uv_prefix / "uv-receipt.toml").write_text("[tool]\n", encoding="utf-8")
    monkeypatch.setattr("metabrowser.cli.doctor.sys.prefix", str(uv_prefix))

    accel_report = check_updates(
        installed_cli="0.20.0",
        app_version="0.3.2",
        app_min_cli="0.21.0",
        offline=True,
        cache_path=tmp_path / "uv-cache.json",
        yaml_parser="c-first",
    )
    expected_accel = "uv tool install --python 3.14+gil 'metabrowser[yaml-accelerator]@latest'"
    assert accel_report.cli_update_command == expected_accel
    assert accel_report.recommendations[0].command == expected_accel


def test_pending_unreleased_minimum_does_not_recommend_pypi_upgrade(tmp_path: Path) -> None:
    def fetch_older_pypi(url: str, _timeout: float) -> dict[str, Any]:
        if url == PYPI_URL:
            return _pypi_payload("0.21.0")
        if url == RELEASES_URL:
            return _releases_payload(latest="0.3.2", minimum_cli="0.21.0")
        raise AssertionError(url)

    report = check_updates(
        installed_cli="0.21.0",
        app_version="0.3.3",
        app_min_cli="0.22.0",
        offline=False,
        cache_path=tmp_path / "pending.json",
        fetcher=fetch_older_pypi,
        install_method="uv_tool",
        install_path=tmp_path,
        yaml_parser="pure-python",
    )
    assert report.status == "action_required"
    assert len(report.recommendations) == 1
    rec = report.recommendations[0]
    assert rec.id == "cli_minimum"
    assert rec.command is None
    assert "not published on PyPI yet" in rec.summary
    assert "Choose metab" in rec.action


def test_pypi_info_version_fallback_only_when_releases_is_absent(tmp_path: Path) -> None:
    def all_yanked_fetch(url: str, _timeout: float) -> dict[str, Any]:
        if url == PYPI_URL:
            return {
                "info": {"version": "0.22.0"},
                "releases": {
                    "0.22.0": [{"filename": "metabrowser-0.22.0.whl", "yanked": True}],
                },
            }
        if url == RELEASES_URL:
            return _releases_payload(latest="0.3.2", minimum_cli="0.21.0")
        raise AssertionError(url)

    yanked_report = check_updates(
        installed_cli="0.21.0",
        app_version="0.3.2",
        app_min_cli="0.21.0",
        offline=False,
        cache_path=tmp_path / "yanked.json",
        fetcher=all_yanked_fetch,
    )
    assert yanked_report.latest_cli is None
    assert yanked_report.remote_status == "partial"

    def missing_releases_fetch(url: str, _timeout: float) -> dict[str, Any]:
        if url == PYPI_URL:
            return {"info": {"version": "0.22.0"}}
        if url == RELEASES_URL:
            return _releases_payload(latest="0.3.2", minimum_cli="0.21.0")
        raise AssertionError(url)

    fallback_report = check_updates(
        installed_cli="0.21.0",
        app_version="0.3.2",
        app_min_cli="0.21.0",
        offline=False,
        cache_path=tmp_path / "missing-releases.json",
        fetcher=missing_releases_fetch,
    )
    assert fallback_report.latest_cli == "0.22.0"
    assert fallback_report.remote_status == "ok"


@pytest.mark.parametrize(
    "bad_manifest",
    [
        {"schema_version": 2, "macos": {"latest": "0.3.3", "minimum_cli": "0.21.0"}},
        {"schema_version": 1, "macos": {"latest": "   ", "minimum_cli": "0.21.0"}},
        "incomplete_read",
    ],
)
def test_bad_remote_manifest_or_incomplete_read_preserves_local_and_pypi_results(
    tmp_path: Path, bad_manifest: dict[str, Any] | str
) -> None:
    def mixed_fetch(url: str, _timeout: float) -> dict[str, Any]:
        if url == PYPI_URL:
            return _pypi_payload("0.22.0")
        if url == RELEASES_URL:
            if bad_manifest == "incomplete_read":
                raise http.client.IncompleteRead(b'{"schema_version": 1')
            assert isinstance(bad_manifest, dict)
            return bad_manifest
        raise AssertionError(url)

    report = check_updates(
        installed_cli="0.20.0",
        app_version="0.3.2",
        app_min_cli="0.21.0",
        offline=False,
        cache_path=tmp_path / "mixed.json",
        fetcher=mixed_fetch,
        install_method="uv_tool",
        install_path=tmp_path,
        yaml_parser="pure-python",
    )
    assert report.remote_status == "partial"
    assert report.latest_cli == "0.22.0"
    assert report.latest_app is None
    assert report.cli_behind_app_minimum is True
    assert report.status == "action_required"
    assert [r.id for r in report.recommendations] == ["cli_minimum"]
    assert report.recommendations[0].command == CLI_UPDATE_COMMAND
