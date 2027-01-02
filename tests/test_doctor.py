"""The setup checks of ``metab --doctor`` (``cli/doctor.py``) and the upgrade steps they name.

``tests/golden/cli-doctor.tryscript.md`` runs them end to end with a stand-in Git; these
cover what a transcript cannot set up: how ``metab`` was installed, the app's minimum,
and the package manager each tool's path names.
"""

from __future__ import annotations

import plistlib
import sys
from pathlib import Path

import pytest

from metabrowser.builtin_plugins.github import gh_status
from metabrowser.builtin_plugins.github.gh_lists import cache_clear_command
from metabrowser.builtin_plugins.github.gh_status import (
    GH_MINIMUM_LABEL,
    INSTALL_PAGE,
    gh_below_minimum,
    gh_upgrade_fix,
)
from metabrowser.cache.free_space import FREE_SPACE_RESERVE_ENV, FREE_SPACE_RESERVE_MB
from metabrowser.cache.paths import (
    SOURCES,
    legacy_pulls_catalog,
    source_directory,
    source_pulls_catalog,
)
from metabrowser.cli import doctor
from metabrowser.cli.doctor import (
    CHECKOUT_PROJECT,
    CHECKOUT_VENV,
    DOCTOR_APP_ENV,
    METAB_UPGRADE_COMMANDS,
    PIPX_METADATA,
    UV_RECEIPT,
    Check,
    cache_check,
    config_check,
    declares_this_project,
    doctor_checks,
    meets_release,
    metab_check,
    metab_install,
    metab_upgrade_remedy,
    open_in_check,
    plugins_check,
    running_app,
)
from metabrowser.cli.present import (
    APP_BUNDLE_NAME,
    APP_VERSION_KEY,
    DEV_BUNDLE_ID,
    MACOS_RELEASES_URL,
    MINIMUM_MACOS_APP_VERSION,
    MINIMUM_METAB_KEY,
    OPENS_URLS_KEY,
    DoctorOpenIn,
)
from metabrowser.git.process import GIT_DOWNLOAD_PAGE, git_upgrade_remedy
from metabrowser.tool_install import Remedy, install_method
from tests.provider_store_support import ANOTHER_FORMAT, catalog_of_format, snapshot


@pytest.mark.parametrize(
    ("version", "minimum", "meets"),
    [
        ("0.13.0", "0.13.0", True),
        # A checkout's development build of the minimum meets it, as the app's
        # `MetabRequirement.accepts` holds.
        ("0.13.0.dev214+8b0603f7", "0.13.0", True),
        ("0.13.1", "0.13.0", True),
        ("1.0", "0.13.0", True),
        ("0.12.1.dev38+5f0c2a1", "0.13.0", False),
        ("0.12.0", "0.13.0", False),
        ("not a version", "0.13.0", None),
    ],
)
def test_a_release_meets_a_minimum_by_its_release_numbers(
    version: str, minimum: str, meets: bool | None
) -> None:
    assert meets_release(version, minimum) is meets


def _prefix(monkeypatch: pytest.MonkeyPatch, prefix: Path) -> None:
    prefix.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(sys, "prefix", str(prefix))


def _project(root: Path, name: str = "metabrowser") -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "pyproject.toml").write_text(f'[project]\nname = "{name}"\n', encoding="utf-8")
    return root


def test_a_uv_tool_install_is_known_by_its_receipt_before_a_checkout(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """``uv tool install --editable`` into a checkout's ``.venv`` makes a receipt there."""

    venv = _project(tmp_path / "metabrowser") / ".venv"
    _prefix(monkeypatch, venv)
    (venv / UV_RECEIPT).write_text("[tool]\n", encoding="utf-8")
    assert metab_install() == ("uv_tool", venv)


def test_a_pipx_install_is_known_by_its_metadata(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _prefix(monkeypatch, tmp_path)
    (tmp_path / PIPX_METADATA).write_text("{}", encoding="utf-8")
    assert metab_install() == ("pipx", tmp_path)


def test_a_checkout_is_a_venv_beside_this_projects_pyproject(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The rule ``MetabInstall.of`` reads in the app, so both name the same step."""

    checkout = _project(tmp_path / "metabrowser")
    _prefix(monkeypatch, checkout / CHECKOUT_VENV)
    assert metab_install() == ("checkout", checkout)
    # Another project's `.venv` with metabrowser installed in it is not a checkout.
    other = _project(tmp_path / "notes", name="notes")
    _prefix(monkeypatch, other / CHECKOUT_VENV)
    assert metab_install() == ("environment", other / CHECKOUT_VENV)
    # Nor is an environment named otherwise, beside this project or not.
    _prefix(monkeypatch, checkout / "venv")
    assert metab_install() == ("environment", checkout / "venv")


def test_the_project_line_is_the_one_this_repository_declares() -> None:
    pyproject = Path(__file__).resolve().parent.parent / "pyproject.toml"
    assert declares_this_project(pyproject)


@pytest.mark.parametrize(
    ("pyproject", "declares"),
    [
        ('name = "metabrowser"', True),
        ('name="metabrowser"  ', True),
        ('[project]\r\nname = "metabrowser"\r\n', True),
        ('name = "metabrowser-extras"', False),
        ('  name = "metabrowser"', False),
        ('names = "metabrowser"', False),
        ('# name = "metabrowser"', False),
        ('name\n= "metabrowser"', False),
    ],
)
def test_a_checkouts_project_is_named_on_its_own_line(pyproject: str, declares: bool) -> None:
    """The cases ``aCheckoutsProjectIsNamedOnItsOwnLine`` in ``MetabVersionTests`` reads."""

    assert (CHECKOUT_PROJECT.search(pyproject) is not None) is declares


@pytest.mark.parametrize(
    ("method", "command"),
    [
        ("uv_tool", "uv tool install metabrowser@latest"),
        ("pipx", "pipx upgrade metabrowser"),
        ("checkout", "git pull && make install"),
        ("environment", "uv tool install metabrowser@latest"),
    ],
)
def test_each_install_method_has_its_own_upgrade(method: str, command: str, tmp_path: Path) -> None:
    assert method in METAB_UPGRADE_COMMANDS
    remedy = metab_upgrade_remedy(method, tmp_path, "0.13.0")  # pyright: ignore[reportArgumentType]
    assert remedy.command == command
    if method == "checkout":
        assert remedy.text == f"At the root of the checkout {tmp_path}:"


def _metab(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, version: str) -> None:
    _prefix(monkeypatch, tmp_path)
    (tmp_path / UV_RECEIPT).write_text("[tool]\n", encoding="utf-8")
    monkeypatch.setattr(doctor, "__version__", version)
    monkeypatch.setattr(doctor, "display_version", lambda shown: shown)
    monkeypatch.delenv("METABROWSER_PURE_YAML", raising=False)
    monkeypatch.setattr("softschema.yaml_parser_mode", lambda: "pure")


def test_a_metab_older_than_the_apps_minimum_is_a_warning_with_its_upgrade(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _metab(monkeypatch, tmp_path, "0.12.0")
    app = "/Applications/Metabrowser.app"

    check = metab_check(app_path=app, app_minimum="0.13.0", looked_up=True)

    assert check.state == "warning"
    assert check.summary == (
        "metab 0.12.0 is older than 0.13.0, the oldest the app at "
        "/Applications/Metabrowser.app runs"
    )
    assert ("app", f"{app} runs metab 0.13.0 or later") in check.details
    assert check.remedy == Remedy(
        "Update the uv tool install:", command="uv tool install metabrowser@latest"
    )
    assert check.problem is None, "a warning never changes the doctor's exit status"


def test_a_metab_the_app_runs_and_one_with_no_app_to_compare(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _metab(monkeypatch, tmp_path, "0.13.0.dev5+abc1234")
    app = "/Applications/Metabrowser.app"

    runs = metab_check(app_path=app, app_minimum="0.13.0", looked_up=True)
    assert (runs.state, runs.summary, runs.remedy) == (
        "ok",
        "metab 0.13.0.dev5+abc1234, which the app runs",
        None,
    )
    unnamed = metab_check(app_path=app, app_minimum=None, looked_up=True)
    assert ("app", f"{app} names no minimum metab") in unnamed.details
    assert unnamed.state == "ok"
    none = metab_check(app_path=None, app_minimum=None, looked_up=True)
    assert ("app", "none that takes a target") in none.details
    skipped = metab_check(app_path=None, app_minimum=None, looked_up=False)
    assert ("app", "not looked for") in skipped.details


def test_a_check_prints_its_state_details_and_fix() -> None:
    check = Check(
        "git",
        "Git",
        "warning",
        "git version 2.39.5 is below the floor",
        (("executable", "/usr/bin/git"),),
        Remedy("Install Git with Homebrew.", command="brew install git"),
    )
    assert check.lines() == (
        "git: warning: git version 2.39.5 is below the floor",
        "  executable: /usr/bin/git",
        "  fix: Install Git with Homebrew. brew install git",
    )
    assert check.to_json() == {
        "id": "git",
        "title": "Git",
        "state": "warning",
        "summary": "git version 2.39.5 is below the floor",
        "details": [{"name": "executable", "value": "/usr/bin/git"}],
        "remedy": {
            "text": "Install Git with Homebrew.",
            "command": "brew install git",
            "url": None,
        },
    }
    problem = Check("cache", "Cache", "problem", "not writable")
    assert problem.problem == "cache: not writable"


def _link(tmp_path: Path, real: str, name: str) -> str:
    """A ``bin/<name>`` link to *real* under *tmp_path*, as a package manager makes one."""

    target = tmp_path / real.lstrip("/")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("", encoding="utf-8")
    link = tmp_path / "bin" / name
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(target)
    return str(link)


def test_homebrew_is_known_by_its_cellar_through_the_link(tmp_path: Path) -> None:
    gh = _link(tmp_path, "opt/homebrew/Cellar/gh/2.98.0/bin/gh", "gh")
    git = _link(tmp_path, "opt/homebrew/Cellar/git/2.50.1/bin/git", "git")
    assert install_method(gh) == install_method(git) == "homebrew"
    assert gh_upgrade_fix(gh) == "brew upgrade gh"
    assert git_upgrade_remedy(git) == Remedy("Upgrade Homebrew's Git.", command="brew upgrade git")


def test_macports_and_any_other_install(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("os.path.realpath", lambda path: path)
    assert install_method("/opt/local/bin/gh") == "macports"
    assert gh_upgrade_fix("/opt/local/bin/gh") == "sudo port upgrade gh"
    assert git_upgrade_remedy("/opt/local/bin/git").command == "sudo port upgrade git"
    assert install_method("/srv/tools/bin/gh") == "other"
    assert gh_upgrade_fix("/srv/tools/bin/gh") == INSTALL_PAGE
    other = git_upgrade_remedy("/srv/tools/bin/git")
    assert (other.command, other.url) == (None, GIT_DOWNLOAD_PAGE)
    assert git_upgrade_remedy(None).url == GIT_DOWNLOAD_PAGE


@pytest.mark.parametrize(
    "path",
    [
        "/usr/bin/git",
        "/Library/Developer/CommandLineTools/usr/bin/git",
        "/Applications/Xcode.app/Contents/Developer/usr/bin/git",
    ],
)
def test_apples_git_is_replaced_with_homebrews(monkeypatch: pytest.MonkeyPatch, path: str) -> None:
    monkeypatch.setattr("os.path.realpath", lambda found: found)
    monkeypatch.setattr(sys, "platform", "darwin")
    assert install_method(path) == "apple"
    assert git_upgrade_remedy(path).command == "brew install git"
    monkeypatch.setattr(sys, "platform", "linux")
    assert install_method(path) == "other"


@pytest.mark.parametrize(
    ("version", "below"),
    [
        ("2.80.0", True),
        ("2.20.2", True),
        (GH_MINIMUM_LABEL, False),
        ("2.98.0", False),
        ("3.0", False),
        # A version without release numbers is left to the probe.
        ("devel", False),
        (None, False),
    ],
)
def test_ghs_version_is_compared_with_the_one_minimum(version: str | None, below: bool) -> None:
    assert gh_below_minimum(version) is below


def test_ghs_minimum_is_the_release_that_added_auth_status_json() -> None:
    """2.81.0 added ``gh auth status --json`` (cli/cli#11544), which every check runs."""

    assert gh_status.GH_MINIMUM == (2, 81, 0)
    assert GH_MINIMUM_LABEL == "2.81.0"


def test_the_plugins_are_a_check_with_each_problem_a_detail() -> None:
    clean = plugins_check(11, ())
    assert (clean.state, clean.summary) == (
        "ok",
        "11 plugins and the packaged cache record contracts check out",
    )
    broken = plugins_check(1, ("plugin 'x': index.js missing in /p",))
    assert broken.state == "problem"
    assert ("problem", "plugin 'x': index.js missing in /p") in broken.details
    assert broken.problem is not None, "doctor_plugins lists the details instead"


def _open_in(problems: tuple[str, ...], unread: tuple[str, ...]) -> DoctorOpenIn:
    section: dict[str, object] = {
        "value": "auto",
        "source": "default",
        "present_browser": None,
        "app": None,
    }
    return DoctorOpenIn(section, "open_in auto (default)", problems, unread)


def test_a_configuration_directory_that_is_a_problem_is_reported_once() -> None:
    """``config`` reports the directory; ``open_in`` notes what it could not read there."""

    unread = "open_in: The Metabrowser storage directory is accessible to other users"
    settled = "open_in is app (environment), and no app takes a target: none"
    check = open_in_check(_open_in((unread, settled), (unread,)), config_unreadable=True)
    assert ("not read", unread) in check.details
    assert ("problem", unread) not in check.details
    assert ("problem", settled) in check.details
    assert check.state == "problem"
    only_unread = open_in_check(_open_in((unread,), (unread,)), config_unreadable=True)
    assert only_unread.state == "warning"
    readable = open_in_check(_open_in((unread,), (unread,)), config_unreadable=False)
    assert (readable.state, ("problem", unread) in readable.details) == ("problem", True)


def _storage(monkeypatch: pytest.MonkeyPatch, home: Path, **variables: str) -> None:
    for name in ("METABROWSER_CONFIG_DIR", "XDG_CONFIG_HOME", "METABROWSER_CACHE_DIR"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.delenv("XDG_CACHE_HOME", raising=False)
    monkeypatch.setenv("HOME", str(home))
    for name, value in variables.items():
        monkeypatch.setenv(name, value)


def test_an_override_the_apps_servers_do_not_get_is_a_warning(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The app gives its servers none of ``STORAGE_OVERRIDES`` (``ChildEnvironment``), so an
    ``XDG_CONFIG_HOME`` is a warning wherever the doctor runs."""

    mine = tmp_path / "xdg"
    mine.mkdir(mode=0o700)
    (mine / "metabrowser").mkdir(mode=0o700)
    _storage(monkeypatch, tmp_path / "home", XDG_CONFIG_HOME=str(mine))
    app = "/Applications/Metabrowser.app"

    check = config_check(app_path=app)
    servers = str(tmp_path / "home" / ".config" / "metabrowser")
    assert check.state == "warning"
    assert ("app's servers", servers) in check.details
    assert check.summary.startswith("XDG_CONFIG_HOME names this directory")
    assert check.remedy is not None
    assert config_check(app_path=app, from_app=True).state == "warning"
    assert config_check(app_path=None).state == "ok", "without an app there is nothing to differ"


def test_a_configuration_directory_the_app_was_launched_with_is_its_servers(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The app passes on the ``METABROWSER_CONFIG_DIR`` it was launched with
    (``ChildEnvironment``), as the hand checks launch a development build, which a
    terminal's ``export`` does not reach: set there, it is a warning, and seen by the
    doctor the app runs, it is the directory the app's servers use."""

    scratch = tmp_path / "scratch"
    scratch.mkdir(mode=0o700)
    _storage(monkeypatch, tmp_path / "home", METABROWSER_CONFIG_DIR=str(scratch))
    app = "/Applications/Metabrowser.app"

    terminal = config_check(app_path=app)
    assert terminal.state == "warning"
    assert ("app's servers", str(tmp_path / "home" / ".config" / "metabrowser")) in terminal.details
    assert terminal.summary.startswith("METABROWSER_CONFIG_DIR names this directory")
    from_app = config_check(app_path=app, from_app=True)
    assert from_app.state == "ok"
    assert ("directory", str(scratch)) in from_app.details
    assert not [name for name, _ in from_app.details if name == "app's servers"]


_RESERVE: int = FREE_SPACE_RESERVE_MB * 1_000_000


def test_doctor_explains_how_to_open_a_newer_cache(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from tests.cache_home_fixture import build_future_home

    cache = tmp_path / "cache"
    _storage(monkeypatch, tmp_path, METABROWSER_CACHE_DIR=str(cache))
    build_future_home(cache)
    layout = cache / "layout.yml"
    before = layout.read_bytes()

    check = cache_check()

    assert check.state == "problem"
    assert "uv tool upgrade metabrowser" in check.summary
    assert "development build" in check.summary
    assert "METABROWSER_CACHE_DIR" in check.summary
    assert check.remedy is not None
    assert "Upgrade Metabrowser" in check.remedy.text
    assert "Keep the newer cache intact" in check.remedy.text
    assert layout.read_bytes() == before


def test_doctor_flags_future_recent_targets_and_ignores_damaged(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    directory = tmp_path / "config"
    directory.mkdir(mode=0o700)
    _storage(monkeypatch, tmp_path / "home", METABROWSER_CONFIG_DIR=str(directory))
    recent = directory / "recent-targets.yml"
    contents = b"format: mf99\ntargets: []\n"
    recent.write_bytes(contents)
    recent.chmod(0o600)

    future = config_check()
    assert future.state == "problem"
    assert ("recent-targets.yml", "mf99") in future.details
    assert future.remedy is not None and "Upgrade Metabrowser" in future.remedy.text
    assert recent.read_bytes() == contents

    recent.write_bytes(b"not: [valid\n")
    damaged = config_check()
    assert damaged.state == "ok"
    assert "recent-targets.yml" not in dict(damaged.details)


def _plant_catalog(cache: Path, relative: str, variant: str) -> Path:
    """A private catalog at *relative* below *cache* that this release does not read.

    ``future`` declares a schema past this release's, and ``unknown`` a journal format
    SQLite does not have, so its versions cannot be read.
    """

    import sqlite3
    from contextlib import closing

    catalog = cache / relative
    catalog.parent.mkdir(parents=True, mode=0o700)
    for parent in (cache, *(p for p in catalog.parents if cache in p.parents)):
        parent.chmod(0o700)
    with closing(sqlite3.connect(catalog)) as db, db:
        if variant == "future":
            db.execute("PRAGMA user_version = 99")
        else:
            db.execute("CREATE TABLE t(x)")
    if variant == "unknown":
        raw = bytearray(catalog.read_bytes())
        raw[18:20] = b"\x03\x03"
        catalog.write_bytes(raw)
    catalog.chmod(0o600)
    return catalog


@pytest.mark.parametrize(
    ("variant", "expected_status", "expected_snippet"),
    [
        ("future", "newer", "catalog schema 99"),
        ("unknown", "unknown", "unsupported SQLite journal format"),
    ],
)
def test_doctor_flags_incompatible_pull_catalog_without_modifying_it(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    variant: str,
    expected_status: str,
    expected_snippet: str,
) -> None:
    """A catalog in this build's own store that it cannot read is a problem, with a remedy.

    The remedy clears this build's data for the repository. It never names
    ``metab cache clean --source``, which removes the source whole, and with it what every
    other version of Metabrowser saved there.
    """

    monkeypatch.setattr(doctor, "volume_free_bytes", lambda _directory: _RESERVE)
    cache = tmp_path / "cache"
    slug = "octo-demo-0123456789a"
    catalog = _plant_catalog(cache, source_pulls_catalog(slug), variant)
    before = snapshot(catalog.parent)
    _storage(monkeypatch, tmp_path / "home", METABROWSER_CACHE_DIR=str(cache))

    check = cache_check()
    assert check.state == "problem"
    # The finding names the file it is about, below the sources.
    (detail,) = (value for name, value in check.details if cache / SOURCES / name == catalog)
    assert detail.startswith(f"{expected_status}:")
    assert expected_snippet in detail
    assert check.remedy is not None
    assert "Reset saved data" in check.remedy.text
    assert cache_clear_command("", checkout=True) in check.remedy.text
    assert "cache clean" not in check.remedy.text
    assert slug in check.remedy.text
    assert snapshot(catalog.parent) == before


@pytest.mark.parametrize("variant", ["future", "unknown"])
@pytest.mark.parametrize("owner", ["an earlier release", "another format"])
def test_doctor_does_not_report_or_touch_a_store_this_build_does_not_own(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, variant: str, owner: str
) -> None:
    """What another version of Metabrowser keeps for a source is not this build's finding.

    It is in a store of its own, which this build never opens: the directory the releases
    before provider stores used, or the store of another provider format.
    """

    monkeypatch.setattr(doctor, "volume_free_bytes", lambda _directory: _RESERVE)
    cache = tmp_path / "cache"
    slug = "octo-demo-0123456789a"
    relative = (
        legacy_pulls_catalog(slug)
        if owner == "an earlier release"
        else catalog_of_format(slug, ANOTHER_FORMAT)
    )
    catalog = _plant_catalog(cache, relative, variant)
    before = snapshot(cache / source_directory(slug))
    _storage(monkeypatch, tmp_path / "home", METABROWSER_CACHE_DIR=str(cache))

    check = cache_check()
    assert check.state == "ok", check.lines()
    assert not any(slug in name or slug in value for name, value in check.details)
    assert catalog.is_file()
    assert snapshot(cache / source_directory(slug)) == before


def test_doctor_clean_config_and_cache_have_no_compatibility_detail_rows(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(doctor, "volume_free_bytes", lambda _directory: _RESERVE)
    config = tmp_path / "config"
    cache = tmp_path / "cache"
    config.mkdir(mode=0o700)
    cache.mkdir(mode=0o700)
    _storage(
        monkeypatch,
        tmp_path / "home",
        METABROWSER_CONFIG_DIR=str(config),
        METABROWSER_CACHE_DIR=str(cache),
    )
    assert config_check().state == "ok"
    assert [name for name, _ in config_check().details] == ["directory", "source", "config.yml"]
    assert cache_check().state == "ok"
    assert [name for name, _ in cache_check().details] == ["directory", "source", "free space"]


def test_free_space_below_the_first_clone_reserve_is_a_warning(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Below the reserve a first clone leaves free, every first clone is refused but one
    that borrows a checkout's objects, which is not checked."""

    cache = tmp_path / "cache"
    cache.mkdir(mode=0o700)
    _storage(monkeypatch, tmp_path, METABROWSER_CACHE_DIR=str(cache))
    monkeypatch.delenv(FREE_SPACE_RESERVE_ENV, raising=False)
    monkeypatch.setattr(doctor, "volume_free_bytes", lambda _directory: 400_000_000)
    low = cache_check()
    assert low.state == "warning"
    assert ("free space", "400 MB") in low.details
    monkeypatch.setattr(doctor, "volume_free_bytes", lambda _directory: _RESERVE - 1)
    assert cache_check().state == "warning"
    assert low.remedy is not None and FREE_SPACE_RESERVE_ENV in low.remedy.text
    monkeypatch.setattr(doctor, "volume_free_bytes", lambda _directory: _RESERVE)
    assert cache_check().state == "ok"
    monkeypatch.setenv(FREE_SPACE_RESERVE_ENV, "0")
    monkeypatch.setattr(doctor, "volume_free_bytes", lambda _directory: 0)
    assert cache_check().state == "ok", "no reserve, so no volume refuses every clone"


def test_a_missing_cache_directory_metab_cannot_create_is_a_problem(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # The host's free space is not what this test is about.
    monkeypatch.setattr(doctor, "volume_free_bytes", lambda _directory: _RESERVE)
    locked = tmp_path / "locked"
    locked.mkdir(mode=0o500)
    try:
        _storage(monkeypatch, tmp_path, METABROWSER_CACHE_DIR=str(locked / "cache"))
        check = cache_check()
        assert check.state == "problem"
        assert str(locked) in check.summary
        assert check.remedy is not None and "METABROWSER_CACHE_DIR" in check.remedy.text
        _storage(monkeypatch, tmp_path, METABROWSER_CACHE_DIR=str(tmp_path / "fresh" / "cache"))
        assert cache_check().state == "ok"
    finally:
        locked.chmod(0o700)


@pytest.mark.parametrize(
    ("platform_name", "state", "fix", "remedy"),
    [
        (
            "linux",
            "gh_missing",
            INSTALL_PAGE,
            Remedy("Install GitHub CLI.", url=INSTALL_PAGE),
        ),
        (
            "darwin",
            "gh_missing",
            gh_status.GH_INSTALL_COMMAND_MACOS,
            Remedy(
                "Install GitHub CLI.",
                command=gh_status.GH_INSTALL_COMMAND_MACOS,
                url=INSTALL_PAGE,
            ),
        ),
        (
            "darwin",
            "gh_missing",
            INSTALL_PAGE,
            Remedy(
                "Install GitHub CLI.",
                command=gh_status.GH_INSTALL_COMMAND_MACOS,
                url=INSTALL_PAGE,
            ),
        ),
        (
            "darwin",
            "gh_too_old",
            "brew upgrade gh",
            Remedy("Update GitHub CLI.", command="brew upgrade gh"),
        ),
        (
            "darwin",
            "not_logged_in",
            "gh auth login --hostname github.com",
            Remedy("Sign in to GitHub CLI.", command="gh auth login --hostname github.com"),
        ),
        # A sentence is never a command to copy.
        (
            "darwin",
            "not_logged_in",
            "replace the token in GH_TOKEN, or unset it and run gh auth login --hostname "
            "github.com",
            Remedy(
                "Replace the token in GH_TOKEN, or unset it and run gh auth login --hostname "
                "github.com."
            ),
        ),
        ("darwin", "network_error", None, None),
    ],
)
def test_githubs_remedy_names_a_command_only_for_one_it_runs(
    monkeypatch: pytest.MonkeyPatch,
    platform_name: str,
    state: str,
    fix: str | None,
    remedy: Remedy | None,
) -> None:
    monkeypatch.setattr(sys, "platform", platform_name)
    status = gh_status.GithubStatus(state, "message", fix)  # pyright: ignore[reportArgumentType]
    assert status.remedy == remedy
    assert status.to_json()["remedy"] == (remedy.to_json() if remedy is not None else None)


def _bundle(root: Path, minimum: str | None, *, version: str | None = None) -> Path:
    contents = root / "Metabrowser.app" / "Contents"
    contents.mkdir(parents=True)
    info: dict[str, object] = {"CFBundleIdentifier": "io.github.jlevy.metabrowser.dev"}
    if minimum is not None:
        info[MINIMUM_METAB_KEY] = minimum
    if version is not None:
        info[APP_VERSION_KEY] = version
    (contents / "Info.plist").write_bytes(plistlib.dumps(info))
    return root / "Metabrowser.app"


def test_the_metab_check_compares_with_the_app_running_the_check(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Check Setup… names its own build, which LaunchServices may not find first."""

    running = _bundle(tmp_path / "build", "99.0.0")
    monkeypatch.setenv(DOCTOR_APP_ENV, str(running))
    assert running_app() == (str(running), "99.0.0")
    _storage(monkeypatch, tmp_path / "home")
    checks = doctor_checks(plugin_count=1, plugin_problems=(), open_in=_open_in((), ()))
    metab = next(check for check in checks if check.id == "metab")
    assert metab.state == "warning"
    assert ("app", f"{running} runs metab 99.0.0 or later") in metab.details
    open_in = next(check for check in checks if check.id == "open_in")
    assert open_in.summary == "open_in auto (default)", "a terminal's lookup is unchanged"


@pytest.mark.parametrize(("run_by_the_app", "state"), [(False, "warning"), (True, "ok")])
def test_only_the_app_running_the_doctor_shares_its_configuration_directory(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, run_by_the_app: bool, state: str
) -> None:
    """A ``METABROWSER_CONFIG_DIR`` reaches the app's servers when the app was launched
    with it, which only an app that runs the doctor itself can say. Run in a terminal, with
    an app ``open_in`` found, the doctor cannot tell, so it warns."""

    scratch = tmp_path / "scratch"
    scratch.mkdir(mode=0o700)
    _storage(monkeypatch, tmp_path / "home", METABROWSER_CONFIG_DIR=str(scratch))
    found = _bundle(tmp_path / "found", None)
    if run_by_the_app:
        monkeypatch.setenv(DOCTOR_APP_ENV, str(_bundle(tmp_path / "build", None)))
    else:
        monkeypatch.delenv(DOCTOR_APP_ENV, raising=False)
    section: dict[str, object] = {
        "value": "auto",
        "source": "default",
        "present_browser": None,
        "app": str(found),
    }
    open_in = DoctorOpenIn(section, "open_in auto (default)", (), (), app_path=str(found))
    checks = doctor_checks(plugin_count=1, plugin_problems=(), open_in=open_in)
    config = next(check for check in checks if check.id == "config")
    assert config.state == state
    assert config.summary.startswith("METABROWSER_CONFIG_DIR names this directory") is (
        not run_by_the_app
    )


def test_a_running_app_the_doctor_cannot_read_is_none(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    for named in ("", "relative/Metabrowser.app", str(tmp_path / "missing.app")):
        monkeypatch.setenv(DOCTOR_APP_ENV, named)
        assert running_app() is None
    monkeypatch.setenv(DOCTOR_APP_ENV, str(_bundle(tmp_path, None)))
    assert running_app() == (str(tmp_path / "Metabrowser.app"), None)


@pytest.mark.parametrize(("variable", "unread"), [("sometimes", False), (None, True)])
def test_only_a_setting_config_yml_could_not_give_is_unread(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, variable: str | None, unread: bool
) -> None:
    """``METABROWSER_OPEN_IN`` is read before ``config.yml``, so its error is its own,
    which the ``config`` check never reports for it."""

    from metabrowser.cli import present

    shared = tmp_path / "shared"
    shared.mkdir(mode=0o755)
    shared.chmod(0o755)
    _storage(monkeypatch, tmp_path, METABROWSER_CONFIG_DIR=str(shared))
    if variable is None:
        monkeypatch.delenv("METABROWSER_OPEN_IN", raising=False)
    else:
        monkeypatch.setenv("METABROWSER_OPEN_IN", variable)
    monkeypatch.setattr(present, "look_up_app", lambda _ids: None)
    report = present.doctor_open_in()
    first = report.problems[0]
    assert first.startswith("open_in: ")
    assert (first in report.unread) is unread


def test_an_unreadable_metab_version_does_not_claim_the_app_can_run_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _metab(monkeypatch, tmp_path, "unversioned")
    check = metab_check(
        app_path="/Applications/Metabrowser.app", app_minimum="0.13.0", looked_up=True
    )
    assert check.state == "warning"
    assert "cannot compare" in check.summary
    assert check.remedy is not None
    assert "app cannot verify" in dict(check.details)["if unresolved"]


def test_doctor_can_be_replayed_with_its_executable_and_operator_plugin_directories(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import shlex

    _storage(monkeypatch, tmp_path / "home")
    executable = tmp_path / "tools with spaces" / "metab"
    plugin_dir = tmp_path / "plugins 'quoted'; literal"
    monkeypatch.setattr(sys, "argv", [str(executable), "doctor"])
    checks = doctor_checks(
        plugin_count=1,
        plugin_problems=(),
        open_in=_open_in((), ()),
        plugin_dirs=[plugin_dir],
    )
    metab = next(check for check in checks if check.id == "metab")
    details = dict(metab.details)
    assert shlex.split(details["rerun"]) == [
        str(executable),
        "doctor",
        "--json",
        "--plugins-dir",
        str(plugin_dir),
    ]
    assert details["documentation"].endswith("docs/guide-installation.md#diagnose-your-setup")


@pytest.mark.parametrize("module", ["metabrowser.server", "metabrowser.cli.app"])
def test_doctor_replays_a_module_entry_point(
    module: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import shlex
    from importlib.machinery import ModuleSpec
    from types import ModuleType

    main = ModuleType("__main__")
    main.__spec__ = ModuleSpec(module, loader=None)
    monkeypatch.setitem(sys.modules, "__main__", main)
    monkeypatch.setattr(sys, "argv", [str(tmp_path / "module.py"), "doctor"])
    details = dict(metab_check(app_path=None, app_minimum=None, looked_up=False).details)

    assert shlex.split(details["rerun"]) == [sys.executable, "-m", module, "doctor", "--json"]
    assert shlex.split(details["help"]) == [sys.executable, "-m", module, "--help"]


def test_git_reports_each_capability_and_preserves_local_browsing_when_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from metabrowser.git import process

    monkeypatch.setattr(process, "git_executable", lambda: None)
    missing = doctor.git_check()
    assert missing.state == "warning"
    details = dict(missing.details)
    assert "local folders" in details["unaffected"]
    for capability in ("cloning and fetching", "partial-clone revisions", "file ages"):
        assert "unavailable" in details[capability]


def test_git_capability_floors_do_not_turn_an_age_warning_into_a_clone_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from metabrowser.git import file_ages, process

    monkeypatch.setattr(process, "git_executable", lambda: "/srv/tools/git")
    monkeypatch.setattr(process, "detect_git_version", lambda: ((2, 50, 1), "git version 2.50.1"))
    monkeypatch.setattr(file_ages, "git_executable", lambda: "/srv/tools/git")
    monkeypatch.setattr(file_ages, "detect_git_version", process.detect_git_version)
    check = doctor.git_check()
    details = dict(check.details)
    assert check.state == "warning"
    assert details["cloning and fetching"].startswith("available")
    assert details["partial-clone revisions"].startswith("available")
    assert "no By age" in details["file ages"]
    assert "local folders" in details["unaffected"]


def test_configuration_context_omits_unknown_settings_and_invalid_input_values(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from metabrowser.cache.layout import CONFIG_FORMAT, serialize_config
    from metabrowser.cache.records import ApplicationConfig

    directory = tmp_path / "config"
    directory.mkdir(mode=0o700)
    _storage(monkeypatch, tmp_path / "home", METABROWSER_CONFIG_DIR=str(directory))
    secret = "private-note-never-include-in-a-handoff"
    monkeypatch.setenv("GH_TOKEN", secret)
    config = ApplicationConfig.model_validate(
        {"format": CONFIG_FORMAT, "written_by": "0.13.0", "upgrades": [], "notes": secret}
    )
    record = directory / "config.yml"
    record.write_bytes(serialize_config(config))
    record.chmod(0o600)
    check = config_check()
    assert dict(check.details)["format"] == CONFIG_FORMAT
    assert secret not in str(check.to_json())
    # A known setting with an invalid value must not put that value in the report either.
    record.write_text(
        record.read_text(encoding="utf-8") + f"  open_in: {secret}\n", encoding="utf-8"
    )
    broken = config_check()
    assert broken.state == "problem"
    assert secret not in str(broken.to_json())
    assert not list(directory.glob("*.tmp"))


def test_copyable_commands_do_not_put_path_control_characters_on_the_terminal(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(sys, "argv", [str(tmp_path / "metab\x1b[31m")])
    check = metab_check(app_path=None, app_minimum=None, looked_up=False)
    assert "\x1b" not in "\n".join(check.lines())
    assert "original launch environment" in dict(check.details)["rerun"]


def test_invalid_storage_overrides_offer_a_fix_in_the_launch_environment(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cases = (
        ("METABROWSER_CONFIG_DIR", config_check),
        ("XDG_CONFIG_HOME", config_check),
        ("METABROWSER_CACHE_DIR", cache_check),
        ("XDG_CACHE_HOME", cache_check),
        ("METABROWSER_STATE_DIR", doctor.event_log_check),
        ("XDG_STATE_HOME", doctor.event_log_check),
    )
    for variable, check_directory in cases:
        with monkeypatch.context() as case:
            _storage(case, tmp_path / "home")
            case.delenv("METABROWSER_STATE_DIR", raising=False)
            case.delenv("XDG_STATE_HOME", raising=False)
            case.setenv(variable, "relative")
            check = check_directory()
            assert check.state in {"problem", "warning"}
            assert check.remedy is not None
            assert variable in check.remedy.text
            assert "absolute" in check.remedy.text
            assert "launch" in check.remedy.text
            assert check.remedy.command is None


def test_a_newer_config_format_has_upgrade_guidance_without_resetting_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from metabrowser.cache.layout import serialize_config
    from metabrowser.cache.records import ApplicationConfig

    directory = tmp_path / "config"
    directory.mkdir(mode=0o700)
    _storage(monkeypatch, tmp_path / "home", METABROWSER_CONFIG_DIR=str(directory))
    record = directory / "config.yml"
    contents = serialize_config(ApplicationConfig(format="f99", written_by="99.0.0", upgrades=[]))
    record.write_bytes(contents)
    record.chmod(0o600)
    check = config_check()
    assert check.state == "problem"
    assert check.remedy is not None and "Upgrade Metabrowser" in check.remedy.text
    assert "Move" not in check.remedy.text
    assert record.read_bytes() == contents


def test_an_accelerated_uv_install_gets_one_upgrade_path_that_preserves_its_options(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import softschema

    _metab(monkeypatch, tmp_path, "0.12.0")
    monkeypatch.setattr(softschema, "yaml_parser_mode", lambda: "c-first")
    check = metab_check(
        app_path="/Applications/Metabrowser.app", app_minimum="0.13.0", looked_up=True
    )
    assert check.state == "warning"
    details = dict(check.details)
    assert details["Metabrowser YAML parser"] == "c-first"
    assert details["SoftSchema YAML parser"] == "c-first"
    assert check.remedy is not None
    assert (
        check.remedy.command
        == "uv tool install --python 3.14+gil 'metabrowser[yaml-accelerator]@latest'"
    )
    assert check.remedy.url is None


def test_doctor_reports_yaml_parser_modes_and_pure_softschema_guidance(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _metab(monkeypatch, tmp_path, "0.22.0")
    monkeypatch.delenv("METABROWSER_PURE_YAML", raising=False)
    check = metab_check(app_path=None, app_minimum=None, looked_up=False)
    details = dict(check.details)
    assert details["Metabrowser YAML parser"] == "c-first"
    assert details["SoftSchema YAML parser"].startswith("pure (")
    assert (
        "uv tool install --python 3.14+gil 'metabrowser[yaml-accelerator]@latest'"
        in details["SoftSchema YAML parser"]
    )

    monkeypatch.setenv("METABROWSER_PURE_YAML", "1")
    pure_check = metab_check(app_path=None, app_minimum=None, looked_up=False)
    assert dict(pure_check.details)["Metabrowser YAML parser"] == "pure"


@pytest.mark.parametrize(
    "minimum",
    [
        "0.13.0'; printf injected; '",
        "0.13.0.dev1",
        "0.13.0junk",
        "0.13.0\n",
        " 0.13.0",
        "0.13..0",
        "unversioned",
        "13",
    ],
)
def test_malformed_app_minimum_metadata_never_becomes_an_upgrade_command(
    minimum: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _metab(monkeypatch, tmp_path / "tool", "99.0.0")
    app = _bundle(tmp_path / "app", minimum)
    monkeypatch.setenv(DOCTOR_APP_ENV, str(app))
    found = running_app()
    assert found is not None and found[1] == minimum
    check = metab_check(app_path=found[0], app_minimum=found[1], looked_up=True)
    assert check.state == "warning"
    assert "invalid minimum" in check.summary
    assert check.remedy is not None
    assert check.remedy.command is None
    assert check.remedy.url == doctor.DOCTOR_DOCUMENTATION
    assert minimum not in check.summary
    assert "runs metab" not in dict(check.details)["app"]
    assert meets_release("99.0.0", minimum) is None
    for method in METAB_UPGRADE_COMMANDS:
        remedy = metab_upgrade_remedy(method, tmp_path, minimum)
        assert remedy.command is None
        assert remedy.url == doctor.DOCTOR_DOCUMENTATION


def test_a_valid_app_minimum_still_repairs_an_unparseable_running_version(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _metab(monkeypatch, tmp_path, "unversioned")
    check = metab_check(
        app_path="/Applications/Metabrowser.app", app_minimum="0.13.0", looked_up=True
    )
    assert check.state == "warning"
    assert check.remedy is not None
    assert check.remedy.command == "uv tool install metabrowser@latest"


def test_a_handoff_problem_does_not_claim_that_a_local_folder_cannot_be_served(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import json

    from metabrowser.cli import present
    from tests.golden_harness import run_metab

    _storage(monkeypatch, tmp_path / "home")
    monkeypatch.setenv("METABROWSER_OPEN_IN", "app")
    monkeypatch.setattr(
        present,
        "look_up_app",
        lambda _ids: present.AppFinding(None, None, ("app_not_found", "no app installed")),
    )
    report = run_metab(["doctor", "--json"])
    assert report.exit_code == 1
    payload = json.loads(report.stdout)
    assert any(problem.startswith("open_in") for problem in payload["problems"])
    folder = tmp_path / "folder"
    folder.mkdir()
    served = run_metab(["api", "/api/tree", "-C", str(folder)])
    assert served.exit_code == 0, served.stderr


def test_event_log_check_reports_policy_and_saved_storage_without_claiming_live_recording(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    state = tmp_path / "state"
    events = state / "events"
    events.mkdir(parents=True, mode=0o700)
    (events / "events-20260101T000000Z-p1-000.jsonl").write_text("", encoding="utf-8")
    _storage(monkeypatch, tmp_path / "home", METABROWSER_STATE_DIR=str(state))
    monkeypatch.setenv("METABROWSER_EVENT_LOG", "1")
    check = doctor.event_log_check()
    details = dict(check.details)
    assert check.state == "ok"
    assert "does not check whether a live server is recording" in check.summary
    assert details["policy"] == "enabled (default)"
    assert details["segments"] == "1"
    assert "does not observe a running server" in details["scope"]

    monkeypatch.setenv("METABROWSER_EVENT_LOG", "0")
    disabled = doctor.event_log_check()
    disabled_details = dict(disabled.details)
    assert disabled.state == "warning"
    assert disabled_details["policy"] == "disabled (environment)"
    assert disabled_details["segments"] == "1"
    assert "does not observe running servers" in disabled.summary
    assert disabled.remedy is not None and "restart" in disabled.remedy.text


def test_a_macos_app_older_than_minimum_is_a_warning_with_releases_remedy(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _metab(monkeypatch, tmp_path, "0.20.0")
    app = "/Applications/Metabrowser.app"

    check = metab_check(app_path=app, app_minimum="0.19.0", app_version="0.1.0", looked_up=True)

    assert check.state == "warning"
    assert check.summary == (
        f"Metabrowser.app 0.1.0 is older than {MINIMUM_MACOS_APP_VERSION}, "
        "the oldest macOS app compatible with metab 0.20.0"
    )
    assert ("app version", f"0.1.0 (needs {MINIMUM_MACOS_APP_VERSION} or later)") in check.details
    assert check.remedy == Remedy(
        f"Download Metabrowser.app {MINIMUM_MACOS_APP_VERSION} or later from GitHub Releases.",
        url=MACOS_RELEASES_URL,
    )
    assert check.problem is None


def test_a_c_first_uv_install_still_gets_the_releases_remedy_when_only_the_app_is_old(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import softschema

    _metab(monkeypatch, tmp_path, "0.20.0")
    monkeypatch.setattr(softschema, "yaml_parser_mode", lambda: "c-first")

    check = metab_check(
        app_path="/Applications/Metabrowser.app",
        app_minimum="0.19.0",
        app_version="0.1.0",
        looked_up=True,
    )

    assert check.state == "warning"
    assert check.remedy is not None and check.remedy.url == MACOS_RELEASES_URL


@pytest.mark.parametrize(
    "version", [MINIMUM_MACOS_APP_VERSION, f"{MINIMUM_MACOS_APP_VERSION}-dev", "0.3.0"]
)
def test_a_macos_app_meeting_minimum_is_ok(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, version: str
) -> None:
    _metab(monkeypatch, tmp_path, "0.20.0")
    app = "/Applications/Metabrowser.app"

    check = metab_check(app_path=app, app_minimum="0.19.0", app_version=version, looked_up=True)

    assert check.state == "ok"
    assert check.remedy is None
    assert (
        "app version",
        f"{version} (needs {MINIMUM_MACOS_APP_VERSION} or later)",
    ) in check.details


def test_unparseable_app_version_warns_with_releases_remedy(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _metab(monkeypatch, tmp_path, "0.20.0")

    check = metab_check(
        app_path="/Applications/Metabrowser.app",
        app_minimum="0.19.0",
        app_version="unversioned",
        looked_up=True,
    )

    assert check.state == "warning"
    assert "cannot compare Metabrowser.app version unversioned" in check.summary
    assert check.remedy is not None and check.remedy.url == MACOS_RELEASES_URL


def test_mutually_outdated_metab_and_app_preserves_metab_upgrade_and_notes_app_compatibility(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _metab(monkeypatch, tmp_path, "0.18.0")

    check = metab_check(
        app_path="/Applications/Metabrowser.app",
        app_minimum="0.19.0",
        app_version="0.1.0",
        looked_up=True,
    )

    assert check.state == "warning"
    assert check.summary.startswith("metab 0.18.0 is older than 0.19.0")
    assert check.remedy == Remedy(
        "Update the uv tool install:", command="uv tool install metabrowser@latest"
    )
    details = dict(check.details)
    assert (
        f"Metabrowser.app 0.1.0 is older than {MINIMUM_MACOS_APP_VERSION}"
        in details["app compatibility"]
    )
    assert MACOS_RELEASES_URL in details["app compatibility"]


def test_doctor_checks_warn_when_running_app_or_open_in_app_is_too_old(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from metabrowser.cli import present

    _storage(monkeypatch, tmp_path / "home")
    old_running = _bundle(tmp_path / "running-old", "0.1.0", version="0.1.0")
    monkeypatch.setenv(DOCTOR_APP_ENV, str(old_running))
    checks = doctor_checks(plugin_count=1, plugin_problems=(), open_in=_open_in((), ()))
    metab = next(check for check in checks if check.id == "metab")
    assert metab.state == "warning"
    assert f"Metabrowser.app 0.1.0 is older than {MINIMUM_MACOS_APP_VERSION}" in metab.summary
    assert metab.remedy is not None and metab.remedy.url == MACOS_RELEASES_URL

    current_running = _bundle(tmp_path / "running-ok", "0.1.0", version=MINIMUM_MACOS_APP_VERSION)
    monkeypatch.setenv(DOCTOR_APP_ENV, str(current_running))
    ok_checks = doctor_checks(plugin_count=1, plugin_problems=(), open_in=_open_in((), ()))
    ok_metab = next(check for check in ok_checks if check.id == "metab")
    assert ok_metab.state == "ok"
    assert ok_metab.remedy is None

    # From a terminal (no METABROWSER_DOCTOR_APP), doctor_open_in's app_too_old finding also
    # feeds metab_check with the outdated bundle's version.
    monkeypatch.delenv(DOCTOR_APP_ENV, raising=False)
    installed_root = tmp_path / "terminal-home" / "Applications" / f"{APP_BUNDLE_NAME}.app"
    (installed_root / "Contents").mkdir(parents=True)
    (installed_root / "Contents" / "Info.plist").write_bytes(
        plistlib.dumps(
            {
                "CFBundleIdentifier": DEV_BUNDLE_ID,
                "CFBundleName": APP_BUNDLE_NAME,
                OPENS_URLS_KEY: True,
                APP_VERSION_KEY: "0.1.0",
                MINIMUM_METAB_KEY: "0.1.0",
            }
        )
    )
    monkeypatch.setattr(present, "install_locations", lambda: (str(installed_root),))
    monkeypatch.setattr(
        present,
        "bundle_lookup",
        lambda bundle_id: installed_root if bundle_id == DEV_BUNDLE_ID else None,
    )
    monkeypatch.delenv("METABROWSER_OPEN_IN", raising=False)
    open_in = present.doctor_open_in()
    terminal_checks = doctor_checks(plugin_count=1, plugin_problems=(), open_in=open_in)
    terminal_metab = next(check for check in terminal_checks if check.id == "metab")
    assert terminal_metab.state == "warning"
    assert (
        f"Metabrowser.app 0.1.0 is older than {MINIMUM_MACOS_APP_VERSION}" in terminal_metab.summary
    )
    assert terminal_metab.remedy is not None and terminal_metab.remedy.url == MACOS_RELEASES_URL


def test_doctor_cli_end_to_end_across_gh_and_skill_states(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """End-to-end ``metab doctor`` (text and ``--json``) across all GitHub CLI and Agent
    Skill setup states: always exits 0 when only optional setup is incomplete."""

    import json
    import os

    from metabrowser.cli.skill import install_skill
    from tests.golden_harness import run_metab

    fixture_gh = Path(__file__).parent / "fixtures" / "github-status"
    home = tmp_path / "home"
    cwd = tmp_path / "repo"
    home.mkdir()
    cwd.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.chdir(cwd)
    monkeypatch.setenv("METABROWSER_OPEN_IN", "browser")
    monkeypatch.setenv("METABROWSER_CONFIG_DIR", str(tmp_path / "config"))
    monkeypatch.setenv("METABROWSER_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("METABROWSER_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("METABROWSER_CACHE_RESERVE_MB", "0")

    # 1. gh_missing + uninstalled skill -> calm info skill check & local-only note, exit 0.
    empty_path = tmp_path / "empty-bin"
    empty_path.mkdir()
    monkeypatch.setenv("PATH", str(empty_path))
    gh_status.forget_github_status()
    text_missing = run_metab(["doctor"])
    assert text_missing.exit_code == 0, text_missing.stderr
    assert "github: gh_missing:" in text_missing.stdout
    assert gh_status.LOCAL_ONLY_NOTE in text_missing.stdout
    assert "skill: info: No managed agent skill installed." in text_missing.stdout
    assert "metab skill install --global" in text_missing.stdout
    if sys.platform == "darwin":
        assert "brew install gh" in text_missing.stdout

    json_missing = run_metab(["doctor", "--json"])
    assert json_missing.exit_code == 0, json_missing.stderr
    payload = json.loads(json_missing.stdout)
    assert payload["ok"] is True
    assert payload["github"]["state"] == "gh_missing"
    assert payload["github"]["remedy"]["url"] == INSTALL_PAGE
    if sys.platform == "darwin":
        assert payload["github"]["remedy"]["command"] == "brew install gh"
    else:
        assert payload["github"]["remedy"]["command"] is None
    skill_row = next(c for c in payload["checks"] if c["id"] == "skill")
    assert skill_row["state"] == "info"
    assert skill_row["remedy"]["command"] == "metab skill install --global"

    # 2. All fixture gh states (gh_too_old, not_logged_in, env-token-refused, missing_scope).
    monkeypatch.setenv("PATH", f"{fixture_gh}{os.pathsep}{os.environ.get('PATH', '')}")
    for variant, expected_state, expect_local_note, expected_remedy_cmd in (
        ("too-old", "gh_too_old", True, None),
        ("old-version", "gh_too_old", True, None),
        ("signed-out", "not_logged_in", True, "gh auth login --hostname github.com"),
        ("env-token-refused", "not_logged_in", True, None),
        (
            "no-repo-scope",
            "missing_scope",
            False,
            "gh auth refresh --hostname github.com --scopes repo",
        ),
    ):
        monkeypatch.setenv("FAKE_GH_STATUS", variant)
        gh_status.forget_github_status()
        res_text = run_metab(["doctor"])
        assert res_text.exit_code == 0, (variant, res_text.stderr)
        assert f"github: {expected_state}:" in res_text.stdout
        assert (gh_status.LOCAL_ONLY_NOTE in res_text.stdout) is expect_local_note
        res_json = run_metab(["doctor", "--json"])
        assert res_json.exit_code == 0, (variant, res_json.stderr)
        doc = json.loads(res_json.stdout)
        assert doc["github"]["state"] == expected_state
        assert doc["github"]["remedy"]["command"] == expected_remedy_cmd
        if variant == "env-token-refused":
            assert "GH_TOKEN" in doc["github"]["remedy"]["text"]

    # 3. Installed skill transitions Doctor's `skill` check from `info` -> `ok`.
    install_skill(is_global=True, home=home, cwd=cwd)
    res_installed = run_metab(["doctor", "--json"])
    assert res_installed.exit_code == 0, res_installed.stderr
    installed_skill = next(
        c for c in json.loads(res_installed.stdout)["checks"] if c["id"] == "skill"
    )
    assert installed_skill["state"] == "ok"
    assert installed_skill["remedy"] is None
