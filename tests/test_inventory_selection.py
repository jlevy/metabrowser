"""Which inventory provider a process serves (``inventory_engine/selection.py``).

``tests/golden/cli-api-provider-python.tryscript.md`` runs each place a choice is read,
their precedence, and the refusals end to end. These cover what a transcript cannot set
up or see: a provider that is known but not installed, the light reader of
``config.yml`` beside the record's own, the ``.env`` boundary, and that a mode's
selection ends with its command.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Final

import pytest

from metabrowser.cache.layout import (
    CONFIG_FORMAT,
    ConfigurationError,
    read_config,
    serialize_config,
)
from metabrowser.cache.records import ApplicationConfig
from metabrowser.cli import doctor
from metabrowser.cli.main import _run_cli  # pyright: ignore[reportPrivateUsage]
from metabrowser.config_file import CONFIG_MAX_BYTES, CONFIG_RECORD
from metabrowser.dotenv import ALLOWED_KEYS, load_dotenv_chain
from metabrowser.home import (
    configuration_directory,
    ensure_private_directory,
    write_private_file_atomic,
)
from metabrowser.inventory_engine import selection
from metabrowser.inventory_engine.factory import create_inventory_backend
from metabrowser.inventory_engine.selection import (
    DEFAULT_INVENTORY_PROVIDER,
    INVENTORY_PROVIDER_ENV,
    InventoryProvider,
    InventoryProviderUnavailableError,
    ProviderAvailability,
    ProviderSelection,
    UnknownInventoryProviderError,
    UnreadableInventoryConfigError,
    apply_provider_selection,
    configured_inventory_provider,
    provider_selection,
    resolve_provider_selection,
    set_provider_selection,
)

REPO_ROOT: Final = Path(__file__).resolve().parents[1]
posix_only = pytest.mark.skipif(os.name != "posix", reason="owner-only storage is POSIX-only")

_HEADER: Final = (
    "softschema:\n"
    "  contract: metabrowser.config:ApplicationConfig/v1\n"
    "  envelope: config\n"
    "  status: permissive\n"
)
_SETTINGS: Final = "config:\n  format: f01\n  written_by: 0.13.0\n  upgrades: []\n"
_NAMES: Final = [provider.value for provider in InventoryProvider]
_MISSING: Final = ProviderAvailability(
    installed=False, optional=True, remedy="uv tool install 'metabrowser[example]'"
)


def _write(text: str) -> Path:
    home = configuration_directory()
    ensure_private_directory(home)
    write_private_file_atomic(home, CONFIG_RECORD, text.encode())
    return home


def _configured(name: str | None) -> Path:
    return _write(_HEADER + _SETTINGS + (f"  inventory_provider: {name}\n" if name else ""))


# ── Where a choice is read ───────────────────────────────────────────


@posix_only
@pytest.mark.parametrize(
    ("flag", "variable", "configured", "source"),
    [
        (" PYTHON ", "python", "python", "flag"),
        (None, "Python", "python", "environment"),
        (None, "", "python", "config"),
        (None, None, "python", "config"),
        (None, "", None, "default"),
    ],
)
def test_the_first_place_that_names_a_provider_chooses_it(
    flag: str | None, variable: str | None, configured: str | None, source: str
) -> None:
    home = _configured(configured)
    environ = {} if variable is None else {INVENTORY_PROVIDER_ENV: variable}
    chosen = resolve_provider_selection(flag, environ=environ, directory=home)
    # The request is folded to the provider names' case, so it compares with `provider`.
    assert (chosen.requested, chosen.source, chosen.provider) == (
        DEFAULT_INVENTORY_PROVIDER.value,
        source,
        DEFAULT_INVENTORY_PROVIDER,
    )


@posix_only
@pytest.mark.parametrize(
    ("flag", "variable", "complaint"),
    [
        ("fdu", "python", "--inventory-provider 'fdu' is not an inventory provider"),
        (None, "fdu", f"{INVENTORY_PROVIDER_ENV} is not an inventory provider"),
        (None, " ", f"{INVENTORY_PROVIDER_ENV} is not an inventory provider"),
    ],
)
def test_a_name_no_provider_has_is_refused_and_never_replaced(
    flag: str | None, variable: str, complaint: str
) -> None:
    """A valid choice further down never stands in for a refused one."""

    home = _configured("python")
    with pytest.raises(UnknownInventoryProviderError) as raised:
        resolve_provider_selection(flag, environ={INVENTORY_PROVIDER_ENV: variable}, directory=home)
    assert str(raised.value).startswith(complaint)
    assert str(raised.value).endswith(tuple(f"python{tail}" for tail in ("", ", or unset it")))


@posix_only
@pytest.mark.parametrize("broken", ["not yaml", "shared directory", "too large"])
def test_a_config_yml_that_cannot_be_read_leaves_the_default_and_says_why(
    broken: str, tmp_path: Path
) -> None:
    """Browsing read no config.yml before the setting existed, so an imperfect file or
    directory leaves the default serving rather than stopping the command; the flag and
    the variable, read first, still choose, and then nothing reports the file."""

    if broken == "shared directory":
        home = tmp_path / "shared"
        home.mkdir(mode=0o755)
        home.chmod(0o755)
        expected = "The Metabrowser storage directory is accessible to other users"
    elif broken == "too large":
        home = _configured("python" + " " * CONFIG_MAX_BYTES)
        expected = f"{home / CONFIG_RECORD} is larger than {CONFIG_MAX_BYTES} bytes"
    else:
        home = _write("not: [yaml\n")
        expected = f"{home / CONFIG_RECORD} is not YAML"
    with pytest.raises(UnreadableInventoryConfigError):
        configured_inventory_provider(home)
    chosen = resolve_provider_selection(None, environ={}, directory=home)
    assert (chosen.source, chosen.provider) == ("default", DEFAULT_INVENTORY_PROVIDER)
    assert chosen.unread is not None and chosen.unread.startswith(expected)
    assert "metab --doctor" in chosen.unread
    by_flag = resolve_provider_selection("python", environ={}, directory=home)
    environ = {INVENTORY_PROVIDER_ENV: "python"}
    by_variable = resolve_provider_selection(None, environ=environ, directory=home)
    assert [(one.source, one.unread) for one in (by_flag, by_variable)] == [
        ("flag", None),
        ("environment", None),
    ]


@posix_only
def test_a_mode_warns_once_of_a_config_yml_it_cannot_read_and_browses(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    home = _write("not: [yaml\n")
    monkeypatch.delenv(INVENTORY_PROVIDER_ENV, raising=False)
    with pytest.raises(SystemExit) as exited:
        _run_cli([str(tmp_path), "--api", "/api/index/progress", "--format", "json"])
    assert exited.value.code in (0, None)
    captured = capsys.readouterr()
    assert captured.err.splitlines() == [
        f"Warning: {resolve_provider_selection(None, environ={}, directory=home).unread}"
    ]
    assert '"status": "done"' in captured.out


# ── The light reader answers as the record's reader does ─────────────


@posix_only
@pytest.mark.parametrize("name", [*_NAMES, None])
def test_the_light_reader_reads_what_the_contract_writes(name: str | None) -> None:
    config = ApplicationConfig.model_validate(
        {
            "format": CONFIG_FORMAT,
            "written_by": "0.13.0",
            "upgrades": [],
            "inventory_provider": name,
        }
    )
    home = configuration_directory()
    ensure_private_directory(home)
    write_private_file_atomic(home, CONFIG_RECORD, serialize_config(config))
    read = read_config(home, shared="keep")
    assert read is not None
    assert read.inventory_provider == name == configured_inventory_provider(home)
    if name is None:
        # A config this release writes, which sets nothing, gains no null key.
        assert b"inventory_provider" not in serialize_config(config)


@posix_only
@pytest.mark.parametrize("value", ["nope", "Python", "' python'", "[python]", "1", "''"])
def test_both_readers_refuse_a_value_that_is_not_exactly_a_name(value: str) -> None:
    """The record is validated, so the light reader takes its names exactly, though the
    flag and the variable fold case."""

    home = _configured(value)
    with pytest.raises(ConfigurationError):
        read_config(home, shared="keep")
    with pytest.raises(UnknownInventoryProviderError, match=r"inventory_provider in .* is not"):
        configured_inventory_provider(home)


# ── A browsed repository cannot choose ───────────────────────────────


def test_a_dotenv_file_cannot_choose_the_provider(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert INVENTORY_PROVIDER_ENV not in ALLOWED_KEYS
    (tmp_path / ".env").write_text(f"{INVENTORY_PROVIDER_ENV}=python\n", encoding="utf-8")
    monkeypatch.delenv(INVENTORY_PROVIDER_ENV, raising=False)
    monkeypatch.chdir(tmp_path)
    load_dotenv_chain()
    assert INVENTORY_PROVIDER_ENV not in os.environ


# ── A known provider that is not installed ───────────────────────────


@posix_only
@pytest.mark.parametrize(
    ("flag", "variable", "configured"),
    [("python", None, None), (None, "python", None), (None, None, "python"), (None, None, None)],
)
def test_a_provider_that_is_not_installed_is_refused_wherever_it_is_chosen(
    monkeypatch: pytest.MonkeyPatch, flag: str | None, variable: str | None, configured: str | None
) -> None:
    """The typed refusal a provider an install adds will need, with the step that adds it,
    from every source, the default included, and from the factory."""

    monkeypatch.setattr(selection, "provider_availability", lambda _provider: _MISSING)
    home = _configured(configured)
    environ = {} if variable is None else {INVENTORY_PROVIDER_ENV: variable}
    with pytest.raises(InventoryProviderUnavailableError) as raised:
        resolve_provider_selection(flag, environ=environ, directory=home)
    assert raised.value.provider is DEFAULT_INVENTORY_PROVIDER
    assert raised.value.availability is _MISSING
    assert f"install it with `{_MISSING.remedy}`" in str(raised.value)
    with pytest.raises(InventoryProviderUnavailableError):
        create_inventory_backend(DEFAULT_INVENTORY_PROVIDER)


def test_the_doctor_names_the_step_that_installs_a_missing_provider(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(selection, "provider_availability", lambda _provider: _MISSING)
    monkeypatch.delenv(INVENTORY_PROVIDER_ENV, raising=False)
    check = doctor.inventory_check(config_unreadable=False)
    assert check.state == "problem"
    assert check.problem is not None
    assert check.remedy is not None and check.remedy.command == _MISSING.remedy
    assert all(value == "not installed" for _name, value in check.details)


@posix_only
def test_the_command_line_refuses_a_missing_provider_in_one_error_line(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.setattr(selection, "provider_availability", lambda _provider: _MISSING)
    with pytest.raises(SystemExit) as exited:
        _run_cli([str(tmp_path), "--api", "/api/index/progress", "--inventory-provider", "python"])
    assert exited.value.code == 1
    message = str(InventoryProviderUnavailableError(DEFAULT_INVENTORY_PROVIDER, _MISSING))
    assert capsys.readouterr().err.splitlines() == [f"Error: {message}"]


# ── The process's selection ──────────────────────────────────────────


def test_a_modes_selection_holds_until_its_command_closes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(INVENTORY_PROVIDER_ENV, "python")
    assert provider_selection().source == "environment"
    assert apply_provider_selection("python") == provider_selection()
    assert provider_selection().source == "flag"
    set_provider_selection(None)
    assert provider_selection().source == "environment"
    with pytest.raises(SystemExit) as exited:
        _run_cli([str(tmp_path), "--api", "/api/index/progress", "--inventory-provider", "python"])
    assert exited.value.code in (0, None)
    assert provider_selection() == ProviderSelection(
        "python", "environment", InventoryProvider.PYTHON
    )


def test_the_default_provider_is_named_in_one_place() -> None:
    """Making another provider the default changes `DEFAULT_INVENTORY_PROVIDER` alone:
    outside the module that defines the names and the factory that constructs them, no
    code names the provider the default happens to be."""

    allowed = {
        REPO_ROOT / "src/metabrowser/inventory_engine/selection.py",
        REPO_ROOT / "src/metabrowser/inventory_engine/factory.py",
    }
    sources = [
        *(REPO_ROOT / "src/metabrowser").rglob("*.py"),
        *(REPO_ROOT / "devtools").rglob("*.py"),
        REPO_ROOT / "explorations/performance-loop/run.py",
    ]
    named = [
        path.relative_to(REPO_ROOT).as_posix()
        for path in sources
        if path not in allowed and "InventoryProvider.PYTHON" in path.read_text(encoding="utf-8")
    ]
    assert named == []
