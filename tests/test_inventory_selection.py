"""Which inventory provider a process serves (``inventory_engine/selection.py``).

``tests/golden/cli-api-provider-python.tryscript.md`` runs each place a choice is read,
their precedence, and the refusals end to end. These cover what a transcript cannot set
up or see: a provider that is known but not installed, the light reader of
``config.yml`` beside the record's own, the ``.env`` boundary, and that a mode's
selection ends with its command.
"""

from __future__ import annotations

import importlib.metadata
import importlib.util
import os
import shlex
import subprocess
import sys
import sysconfig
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
    FDU_FREE_THREADED_CAUSE,
    FDU_PACKAGE,
    FDU_VERSION,
    INVENTORY_PROVIDER_ENV,
    InventoryProvider,
    InventoryProviderUnavailableError,
    ProviderAvailability,
    ProviderSelection,
    UnknownInventoryProviderError,
    UnreadableInventoryConfigError,
    apply_provider_selection,
    configured_inventory_provider,
    provider_availability,
    provider_choices,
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
    installed=False, optional=True, extra="example", python="3.14+gil"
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
        ("mystery", "python", "--inventory-provider 'mystery' is not an inventory provider"),
        (None, "mystery", f"{INVENTORY_PROVIDER_ENV} 'mystery' is not an inventory provider"),
        (None, " ", f"{INVENTORY_PROVIDER_ENV} ' ' is not an inventory provider"),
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
    choices = provider_choices()
    assert str(raised.value).endswith((choices, f"{choices}, or unset it"))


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
    # The doctor reports `unread` itself, so only the warning a mode prints points there.
    assert "metab --doctor" not in chosen.unread
    assert chosen.warning is not None and chosen.warning.startswith(chosen.unread)
    assert "metab --doctor" in chosen.warning
    by_flag = resolve_provider_selection("python", environ={}, directory=home)
    environ = {INVENTORY_PROVIDER_ENV: "python"}
    by_variable = resolve_provider_selection(None, environ=environ, directory=home)
    assert [(one.source, one.unread, one.warning) for one in (by_flag, by_variable)] == [
        ("flag", None, None),
        ("environment", None, None),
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
        f"Warning: {resolve_provider_selection(None, environ={}, directory=home).warning}"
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
@pytest.mark.parametrize(
    ("value", "repeated"),
    [
        ("nope", "'nope'"),
        ("Python", "'Python'"),
        ("' python'", "' python'"),
        ("[python]", None),
        ("1", "1"),
        ("''", "''"),
        ("false", "false"),
    ],
)
def test_both_readers_refuse_a_value_that_is_not_exactly_a_name(
    value: str, repeated: str | None
) -> None:
    """The record is validated, so the light reader takes its names exactly, though the
    flag and the variable fold case; the refusal repeats a value it can spell short."""

    home = _configured(value)
    with pytest.raises(ConfigurationError):
        read_config(home, shared="keep")
    with pytest.raises(UnknownInventoryProviderError) as raised:
        configured_inventory_provider(home)
    subject = "inventory_provider" if repeated is None else f"inventory_provider {repeated}"
    assert str(raised.value).startswith(f"{subject} in {home / CONFIG_RECORD} is not")


@posix_only
@pytest.mark.parametrize("name", _NAMES)
def test_a_config_yml_name_in_another_case_is_told_the_file_is_case_sensitive(
    name: str,
) -> None:
    """The flag and the variable fold case, so a capitalized name that works there is
    refused only in config.yml, and its refusal says why and how the name is spelled."""

    for spelled in {name.upper(), name.capitalize()} - {name}:
        home = _configured(spelled)
        with pytest.raises(UnknownInventoryProviderError) as raised:
            configured_inventory_provider(home)
        assert "case-sensitive" in str(raised.value)
        assert f"spell it {name} there" in str(raised.value)
    home = _configured(f"{name}x")
    with pytest.raises(UnknownInventoryProviderError) as raised:
        configured_inventory_provider(home)
    assert "case-sensitive" not in str(raised.value)


@pytest.mark.parametrize(
    ("value", "shown"),
    [
        ("\x1b[2Jnope", r"'\x1b[2Jnope'"),
        # A format character is escaped; a printable one a reader cannot see is replaced.
        ("no\N{RIGHT-TO-LEFT OVERRIDE}pe", "'no\x5cu202epe'"),
        ("no\N{HANGUL FILLER}pe", "'no\N{REPLACEMENT CHARACTER}pe'"),
        ("x" * 1000, f"{'x' * 40!r}\N{HORIZONTAL ELLIPSIS}"),
    ],
)
def test_a_refusal_repeats_the_variable_safely_and_briefly(value: str, shown: str) -> None:
    """A value is repeated on one terminal line: escapes and characters a reader could not
    see are not passed through, and a long one is cut."""

    with pytest.raises(UnknownInventoryProviderError) as raised:
        resolve_provider_selection(None, environ={INVENTORY_PROVIDER_ENV: value})
    assert str(raised.value).startswith(f"{INVENTORY_PROVIDER_ENV} {shown} is not")
    assert str(raised.value).isprintable()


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
    remedy = _MISSING.remedy
    assert remedy is not None and remedy.command is not None
    assert remedy.text in str(raised.value) and f"`{remedy.command}`" in str(raised.value)
    with pytest.raises(InventoryProviderUnavailableError):
        create_inventory_backend(DEFAULT_INVENTORY_PROVIDER)


@pytest.mark.parametrize("python", ["3.14+gil", None])
def test_the_step_that_installs_a_provider_adds_its_extra_however_metab_was_installed(
    python: str | None,
) -> None:
    """One step, from the extra and the interpreter alone: the uv tool command to copy
    installs Metabrowser with the extra, on the interpreter the provider needs, and the
    sentence before it covers an install made another way and a uv tool's other extras."""

    missing = ProviderAvailability(installed=False, optional=True, extra="example", python=python)
    remedy = missing.remedy
    assert remedy is not None and remedy.command is not None
    interpreter = [] if python is None else ["--python", python]
    assert shlex.split(remedy.command) == [
        "uv",
        "tool",
        "install",
        *interpreter,
        "metabrowser[example]",
    ]
    assert "Add the example extra to your install" in remedy.text
    assert "--extra example to uv sync" in remedy.text
    assert "any other extra" in remedy.text
    installed = ProviderAvailability(installed=True, optional=True, extra="example")
    assert installed.remedy is None
    assert ProviderAvailability(installed=False, optional=True).remedy is None


def test_the_doctor_names_the_step_that_installs_a_missing_provider(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The doctor gives the refusal's step as its fix, and states the problem without it,
    so a report says each once."""

    monkeypatch.setattr(selection, "provider_availability", lambda _provider: _MISSING)
    monkeypatch.delenv(INVENTORY_PROVIDER_ENV, raising=False)
    check = doctor.inventory_check(config_unreadable=False)
    assert check.state == "problem"
    assert check.problem is not None
    assert check.remedy is not None and check.remedy == _MISSING.remedy
    assert check.remedy.command is not None and check.remedy.command not in check.summary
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


# ── The experimental fdu provider, which an extra adds ───────────────


def _without_fdu(monkeypatch: pytest.MonkeyPatch, *, free_threaded: bool = False) -> None:
    """This environment as one without the `fdu` extra, on a free-threaded build or not."""

    find_spec = importlib.util.find_spec
    variables = {**sysconfig.get_config_vars(), "Py_GIL_DISABLED": int(free_threaded)}
    monkeypatch.setattr(
        importlib.util,
        "find_spec",
        lambda name, *rest: None if name == FDU_PACKAGE else find_spec(name, *rest),
    )
    monkeypatch.setattr(sysconfig, "get_config_var", variables.get)


@posix_only
@pytest.mark.parametrize("free_threaded", [False, True])
@pytest.mark.parametrize(
    ("flag", "variable", "configured"),
    [("fdu", None, None), (None, "fdu", None), (None, None, "fdu")],
)
def test_fdu_without_its_extra_is_refused_wherever_it_is_chosen_and_never_replaced(
    monkeypatch: pytest.MonkeyPatch,
    flag: str | None,
    variable: str | None,
    configured: str | None,
    free_threaded: bool,
) -> None:
    """An explicit fdu never falls back to Python: it stops with the step that installs
    the extra, and on a free-threaded interpreter, which fdu has no build for, says so."""

    _without_fdu(monkeypatch, free_threaded=free_threaded)
    home = _configured(configured)
    environ = {} if variable is None else {INVENTORY_PROVIDER_ENV: variable}
    with pytest.raises(InventoryProviderUnavailableError) as raised:
        resolve_provider_selection(flag, environ=environ, directory=home)
    assert raised.value.provider is InventoryProvider.FDU
    message = str(raised.value)
    assert "inventory provider is not installed with this metab" in message
    assert "; choose python, or install it. Add the fdu extra" in message
    assert message.endswith("`uv tool install --python 3.14+gil 'metabrowser[fdu]'`")
    assert (FDU_FREE_THREADED_CAUSE in message) is free_threaded
    with pytest.raises(InventoryProviderUnavailableError):
        create_inventory_backend(InventoryProvider.FDU)
    # Nothing that does not choose fdu needs it.
    assert resolve_provider_selection(None, environ={}, directory=_configured(None)).provider is (
        InventoryProvider.PYTHON
    )


def _with_fdu_release(monkeypatch: pytest.MonkeyPatch, release: str) -> None:
    """This environment as one with fdu *release* installed."""

    find_spec = importlib.util.find_spec
    version = importlib.metadata.version
    monkeypatch.setattr(
        importlib.util,
        "find_spec",
        lambda name, *rest: find_spec("json") if name == FDU_PACKAGE else find_spec(name, *rest),
    )
    monkeypatch.setattr(
        importlib.metadata,
        "version",
        lambda name: release if name == FDU_PACKAGE else version(name),
    )


def test_an_fdu_release_the_adapter_does_not_run_is_refused_before_anything_opens(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    """The adapter runs one fdu release (D19). Another one installed is the provider
    being unavailable, said before anything opens: one `Error:` line for a mode and a
    problem for the doctor, each naming both releases, never a traceback from the
    server's startup (review S5)."""

    _with_fdu_release(monkeypatch, "0.5.9")
    availability = provider_availability(InventoryProvider.FDU)
    assert (availability.installed, availability.release) == (False, "fdu 0.5.9")
    assert availability.cause == f"which has fdu 0.5.9 where it runs fdu {FDU_VERSION}"
    with pytest.raises(SystemExit) as exited:
        _run_cli([str(tmp_path), "--api", "/api/index/progress", "--inventory-provider", "fdu"])
    assert exited.value.code == 1
    (line,) = capsys.readouterr().err.splitlines()
    assert line.startswith("Error: the fdu inventory provider is not installed with this metab")
    assert f"which has fdu 0.5.9 where it runs fdu {FDU_VERSION}" in line
    monkeypatch.setenv(INVENTORY_PROVIDER_ENV, "fdu")
    check = doctor.inventory_check(config_unreadable=False)
    assert check.state == "problem"
    assert "which has fdu 0.5.9" in check.summary
    assert ("fdu", "fdu 0.5.9 installed, which this metab does not run") in check.details
    _with_fdu_release(monkeypatch, FDU_VERSION)
    assert provider_availability(InventoryProvider.FDU).installed


def test_asking_whether_fdu_is_installed_and_serving_python_import_none_of_it() -> None:
    """The factory imports the fdu provider in its own branch, and availability asks
    without importing, so a process serving Python never loads fdu (`Deferred Imports`
    in docs/development.md)."""

    probe = (
        "import sys\n"
        "from metabrowser.inventory_engine.factory import create_inventory_backend\n"
        "from metabrowser.inventory_engine.selection import InventoryProvider, "
        "provider_availability\n"
        "provider_availability(InventoryProvider.FDU)\n"
        "create_inventory_backend(InventoryProvider.PYTHON)\n"
        "print(sorted(name for name in sys.modules if name.split('.')[0] == 'fdu'"
        " or name.endswith('fdu_inventory')))\n"
    )
    completed = subprocess.run(
        [sys.executable, "-c", probe],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    assert completed.stdout.strip() == "[]"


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
        # Names the Python provider because `--walk`'s text and stream output are the
        # Python walker's whatever is chosen (mb-iyu7), not because it is the default.
        REPO_ROOT / "src/metabrowser/cli/walk_cli.py",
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
