"""Which inventory provider serves a root: the names this build knows, the default, and
where a choice is read.

**Names.** :class:`InventoryProvider` lists every provider this build knows by name, and
:data:`InventoryProviderName` spells the same names as a type for the record field that
declares the ``config.yml`` setting (``ApplicationConfig`` in ``cache/records.py``); this
module refuses to import when the two differ. This module names providers and imports
none, so the command line and the cache record can read it; only the sealed factory
(``inventory_engine/factory.py``) imports a concrete one.

**Installed or not.** A known provider can be missing from an install, as one that a
package extra adds would be. :func:`provider_availability` says whether this environment
can construct a provider without importing it, and names the extra that adds it, from
which :attr:`ProviderAvailability.remedy` writes the one step every refusal and the
doctor give. The Python provider is part of every install; the experimental fdu provider
is the ``fdu`` extra's, at the one release :data:`FDU_VERSION` names, and only a choice
names it.

**The default.** :data:`DEFAULT_INVENTORY_PROVIDER` is what a process serves when nothing
chooses, and the one place the default is spelled: making another provider the default
is a change to this constant.

**Where a choice is read.** The first of these that is set wins, and
:class:`ProviderSelection` records which one it was:

- :data:`INVENTORY_PROVIDER_FLAG`, on the command line (``flag``);
- :data:`INVENTORY_PROVIDER_ENV` (``environment``), where an empty value counts as unset;
- :data:`INVENTORY_PROVIDER_SETTING` in ``config.yml`` (``config``), read without the
  record's contract by :func:`metabrowser.config_file.configured_setting`, as ``open_in``
  is;
- otherwise :data:`DEFAULT_INVENTORY_PROVIDER` (``default``).

The flag and the variable ignore case and surrounding space, as the variable always has;
``config.yml`` is a validated record, so its value is one of the names exactly, and
``tests/test_inventory_selection.py`` holds this reader and the record's to the same
answer. Nothing is read from a ``.env`` file: the variable is outside the allowlist of
:mod:`metabrowser.dotenv`, so a browsed repository cannot choose the engine that walks it.
The macOS app passes its servers neither the flag nor the variable, so ``config.yml`` is
how a person chooses for them.

**Failures.** A name that is no known provider raises
:class:`UnknownInventoryProviderError`, from ``config.yml`` as from the variable, and a
known one this environment cannot construct :class:`InventoryProviderUnavailableError`;
nothing falls back to another provider for an explicit choice. Each is a
:class:`~metabrowser.errors.CLIError` whose message names where the choice was read, the
value it read there, and what to do instead, which ``metab`` prints as one ``Error:``
line with status 1; a ``config.yml`` value that differs from a name only in case is told
that the file's value is case-sensitive, and the name's spelling. An unknown name given
to the flag is a usage error instead, which its option callback in ``cli/main.py``
reports with status 2 before anything is read.

**A config.yml that cannot be read** (not YAML, too large, or refused by the owner-only
check, as a directory other users can read is) does not stop a folder from being
browsed: before this setting, browsing never read the file, so a configuration directory
that was imperfect but harmless must not now lock a person out. The choice then falls to
the default, and :attr:`ProviderSelection.unread` says why, which the doctor reports as a
warning and a mode prints as one warning line that also points at ``metab --doctor``
(:attr:`ProviderSelection.warning`). The reader raises
:class:`UnreadableInventoryConfigError` for it, and only
:func:`resolve_provider_selection` turns that into the default.

**The process's selection.** A mode that opens an inventory resolves the choice once,
before its server starts, and installs it (:func:`apply_provider_selection`), so a bad
name stops the command with that line rather than a traceback from the server's startup.
The application lifespan and ``--walk`` serve :func:`provider_selection`, and the
inventory routes report its request and source beside the name the provider gives itself.
"""

from __future__ import annotations

import importlib.metadata
import importlib.util
import os
import sysconfig
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Final, Literal, assert_never, get_args, override

from metabrowser.errors import CLIError
from metabrowser.invisible_chars import display_segment
from metabrowser.tool_install import Remedy


class InventoryProvider(StrEnum):
    """Every inventory provider this build knows by name, whether or not it is installed."""

    PYTHON = "python"
    FDU = "fdu"
    """Experimental: fdu's native index, which the `fdu` extra installs, and never the
    default (`docs/project/architecture/arch-inventory-engine-fdu.md`)."""


type InventoryProviderName = Literal["python", "fdu"]
"""The names of :class:`InventoryProvider`, as a type a record field declares."""

# Checked at import rather than asserted, as `metabrowser.dotenv` checks its allowlist:
# `python -O` strips `assert`, and a record that admits a name the factory cannot
# construct, or refuses one it can, should not load in an optimized process either.
if frozenset(get_args(InventoryProviderName.__value__)) != frozenset(InventoryProvider):
    raise RuntimeError("InventoryProviderName must name exactly the InventoryProvider members")

DEFAULT_INVENTORY_PROVIDER: Final = InventoryProvider.PYTHON
"""The provider a process serves when no flag, variable, or setting chooses one."""

# Chooses as the flag does, which overrides it, and overrides config.yml.
INVENTORY_PROVIDER_ENV: Final = "METABROWSER_INVENTORY_PROVIDER"
# The key in config.yml's `config` mapping.
INVENTORY_PROVIDER_SETTING: Final = "inventory_provider"
INVENTORY_PROVIDER_FLAG: Final = "--inventory-provider"
# The experimental fdu provider's package, which pyproject.toml's `fdu` extra adds at the
# one fdu release the adapter runs, and the interpreter a uv tool install of it needs:
# fdu's wheels need the GIL, and a free-threaded build has none.
FDU_PACKAGE: Final = "fdu"
FDU_EXTRA: Final = "fdu"
FDU_PYTHON: Final = "3.14+gil"
# The one fdu release the adapter runs (decision D19). `tests/test_vendored_source.py`
# holds it equal to the extra's pin and to the release uv.lock records, and
# `tests/test_fdu_provider.py` to the fdu the fdu lane installs; an installed fdu of
# another release is not the provider this metab knows, so it is unavailable, with the
# cause, rather than a failure at open.
FDU_VERSION: Final = "0.6.0"
# The commit of fdu's `v{FDU_VERSION}` tag: that release's engine source, which the Git
# submodule at vendor/fdu pins for reading and for preparing upstream fixes, and which
# nothing builds or ships (docs/development.md, "Vendored Source").
# `tests/test_vendored_source.py` holds the submodule's recorded commit to it, so a
# release bump moves FDU_VERSION, the extra's pin, uv.lock, this, and the submodule
# together.
FDU_SOURCE_COMMIT: Final = "4450be7e58b1e87a3d2b0fc8ffc0e8646e5b7a09"
FDU_FREE_THREADED_CAUSE: Final = (
    "which runs on a free-threaded Python, and fdu publishes no build for one"
)

type ProviderSelectionSource = Literal["flag", "environment", "config", "default"]
"""Where the choice in effect was read, in the vocabulary of ``open_in``'s sources."""


@dataclass(frozen=True, slots=True)
class ProviderAvailability:
    """Whether this environment can construct a known provider.

    *optional* is false for a provider every install of Metabrowser carries, and true for
    one an install adds. *extra* is the package extra that adds an optional provider, as
    ``metabrowser[<extra>]`` spells it, and *python* the interpreter request a uv tool
    install of it needs, such as ``3.14+gil`` for a provider whose builds need the GIL,
    or ``None`` when any interpreter Metabrowser supports will do. *cause*, when given,
    is why this environment lacks a provider, as a clause to follow "not installed with
    this metab", and *release* the package and release an optional provider's package is
    installed at, as ``fdu 0.6.0``, for the doctor to report.
    """

    installed: bool
    optional: bool
    extra: str | None = None
    python: str | None = None
    cause: str | None = None
    release: str | None = None

    @property
    def remedy(self) -> Remedy | None:
        """The step that installs a provider that is not *installed*, or ``None`` when it
        is or no extra adds it: the one step its refusal, the doctor's fix, and the app's
        Check Setup give.

        An extra is added to an install however it was made, so the step says that first,
        with a source checkout's form, and gives the uv tool install that
        ``docs/installation.md`` describes as the command to copy. Reinstalling a uv tool
        replaces its extras, so the step says to name any others beside this one.
        """

        if self.installed or self.extra is None:
            return None
        extra = self.extra
        python = "" if self.python is None else f" --python {self.python}"
        return Remedy(
            f"Add the {extra} extra to your install (in a source checkout, pass --extra "
            f"{extra} to uv sync), or install metab with it as a uv tool, naming any other "
            "extra you use beside it:",
            command=f"uv tool install{python} 'metabrowser[{extra}]'",
        )


def provider_availability(provider: InventoryProvider) -> ProviderAvailability:
    """Whether this environment can construct *provider*, answered without importing it.

    This is where a provider that an install adds says whether it is present, from a
    check that loads nothing, such as ``importlib.util.find_spec`` of its package, so
    asking costs no provider's import. The Python provider is part of every install. The
    fdu provider is present where its package is; on a free-threaded interpreter it
    cannot be, since fdu's wheels need the GIL, and *cause* says so.
    """

    if provider is InventoryProvider.PYTHON:
        return ProviderAvailability(installed=True, optional=False)
    if provider is InventoryProvider.FDU:
        if importlib.util.find_spec(FDU_PACKAGE) is None:
            free_threaded = bool(sysconfig.get_config_var("Py_GIL_DISABLED"))
            return ProviderAvailability(
                installed=False,
                optional=True,
                extra=FDU_EXTRA,
                python=FDU_PYTHON,
                cause=FDU_FREE_THREADED_CAUSE if free_threaded else None,
            )
        try:
            version = importlib.metadata.version(FDU_PACKAGE)
        except importlib.metadata.PackageNotFoundError:
            version = None
        release = None if version is None else f"{FDU_PACKAGE} {version}"
        if version != FDU_VERSION:
            # The adapter runs one release, and another may answer differently or not at
            # all, so it is reported here, before anything opens, as the provider being
            # unavailable: one `Error:` line for a mode, and a problem for the doctor.
            found = "no release of fdu" if version is None else f"fdu {version}"
            return ProviderAvailability(
                installed=False,
                optional=True,
                extra=FDU_EXTRA,
                python=FDU_PYTHON,
                cause=f"which has {found} where it runs fdu {FDU_VERSION}",
                release=release,
            )
        return ProviderAvailability(
            installed=True, optional=True, extra=FDU_EXTRA, python=FDU_PYTHON, release=release
        )
    assert_never(provider)


@dataclass(frozen=True, slots=True)
class ProviderSelection:
    """The provider a process serves: the name requested, where it was read, and the
    provider it resolved to, which is installed.

    *requested* is the name as the source spelled it, folded to the provider names'
    case. The provider reports its own name in its diagnostics, which the routes serve
    as ``provider`` beside this request.
    """

    requested: str
    source: ProviderSelectionSource
    provider: InventoryProvider
    unread: str | None = None
    """Why ``config.yml`` could not be read, when it was read and that left the default
    serving, as the doctor reports it; ``None`` otherwise."""

    @property
    def warning(self) -> str | None:
        """The one warning line a mode prints for :attr:`unread`: it, and that
        ``metab --doctor`` reports it; ``None`` when ``config.yml`` was not left unread."""

        if self.unread is None:
            return None
        return f"{self.unread} Run metab --doctor to check the setup."

    @property
    def origin(self) -> str:
        """Where the choice came from, as a person reads it: ``the default``, or ``from``
        the flag, the variable, or the setting that made it."""

        if self.source == "flag":
            return f"from {INVENTORY_PROVIDER_FLAG}"
        if self.source == "environment":
            return f"from {INVENTORY_PROVIDER_ENV}"
        if self.source == "config":
            return f"from {INVENTORY_PROVIDER_SETTING} in config.yml"
        if self.source == "default":
            return "the default"
        assert_never(self.source)


class InventoryProviderError(CLIError):
    """No provider can be served as chosen. ``str()`` names where the choice was read and
    what to do instead."""


class UnknownInventoryProviderError(InventoryProviderError):
    """A name that is no provider this build knows."""


class UnreadableInventoryConfigError(InventoryProviderError):
    """A ``config.yml`` whose setting cannot be read: ``str()`` names the problem, and
    that the default serves until it is fixed."""


class InventoryProviderUnavailableError(InventoryProviderError):
    """A provider this build knows that this environment cannot construct."""

    @override
    def __init__(self, provider: InventoryProvider, availability: ProviderAvailability) -> None:
        others = [name.value for name in InventoryProvider if name is not provider]
        instead = f"choose {_listed(others)}, or install it" if others else "install it"
        cause = f", {availability.cause}" if availability.cause else ""
        summary = (
            f"the {provider.value} inventory provider is not installed with this metab"
            f"{cause}; {instead}"
        )
        remedy = availability.remedy
        super().__init__(
            summary if remedy is None else f"{summary}. {remedy.text} `{remedy.command}`"
        )
        self.provider: InventoryProvider = provider
        self.availability: ProviderAvailability = availability
        self.summary: str = summary
        """The refusal without the step that installs the provider, which the doctor
        gives as its fix (:attr:`ProviderAvailability.remedy`)."""


def _listed(names: list[str]) -> str:
    """*names* as a sentence lists them: `a`, `a or b`, or `a, b, or c`."""

    if len(names) <= 2:
        return " or ".join(names)
    return ", ".join(names[:-1]) + f", or {names[-1]}"


def provider_choices() -> str:
    """The known names as a sentence reads them: ``python``, or ``a, b, or c``."""

    return _listed([provider.value for provider in InventoryProvider])


def parse_inventory_provider(value: object) -> InventoryProvider | None:
    """*value*, as the flag or the variable spells it, as a known provider, ignoring case
    and surrounding space, or ``None`` when it names none."""

    if not isinstance(value, str):
        return None
    try:
        return InventoryProvider(value.strip().lower())
    except ValueError:
        return None


def resolve_inventory_provider(provider: InventoryProvider | str) -> InventoryProvider:
    """The known provider *provider* names, as :func:`parse_inventory_provider` reads it.

    For a harness that takes a name, as the benchmarks' ``--provider`` does. Raises
    :class:`UnknownInventoryProviderError` rather than falling back to another provider.
    """

    known = parse_inventory_provider(provider)
    if known is None:
        raise UnknownInventoryProviderError(
            f"{str(provider)!r} is not an inventory provider this build knows; "
            f"choose {provider_choices()}"
        )
    return known


def require_installed(provider: InventoryProvider) -> InventoryProvider:
    """*provider*, or :class:`InventoryProviderUnavailableError` when this environment
    cannot construct it (:func:`provider_availability`)."""

    availability = provider_availability(provider)
    if not availability.installed:
        raise InventoryProviderUnavailableError(provider, availability)
    return provider


def _shown(path: Path) -> str:
    return display_segment(os.fsencode(path))


# How much of a refused value a refusal repeats: every provider name is far shorter, and
# a variable or config.yml can hold kilobytes, all of which would land on one line.
_QUOTED_CHARS: Final = 40


def _quoted(value: object) -> str | None:
    """*value*, as a refusal repeats it, or ``None`` for one that has no short spelling.

    A string is quoted as the flag's refusal quotes it, cut at :data:`_QUOTED_CHARS`:
    ``repr`` escapes the controls and the surrogates ``os.environ`` keeps for undecodable
    bytes, and :func:`~metabrowser.invisible_chars.display_segment` replaces what a reader
    could not see. A ``config.yml`` boolean is spelled as YAML spells it, and a number by
    its digits; a list, a mapping, or a date is not repeated.
    """

    if isinstance(value, str):
        cut = len(value) > _QUOTED_CHARS
        text = repr(value[:_QUOTED_CHARS]) + ("…" if cut else "")
        return display_segment(text.encode())
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float):
        text = repr(value)
        return text if len(text) <= _QUOTED_CHARS else None
    return None


def _naming(subject: str, value: object) -> str:
    """*subject* followed by the value it holds, when :func:`_quoted` can repeat it."""

    quoted = _quoted(value)
    return subject if quoted is None else f"{subject} {quoted}"


def configured_inventory_provider(directory: Path | None = None) -> InventoryProvider | None:
    """The provider ``config.yml`` sets, or ``None`` when it sets none.

    *directory* is the configuration directory, ``configuration_directory()`` when
    ``None``. No directory, no file, and a file without the setting or with a null one
    are all ``None``. Raises :class:`UnreadableInventoryConfigError` when the file cannot
    be read or is not YAML with a ``config`` mapping, and
    :class:`UnknownInventoryProviderError` when it sets a value that is not exactly a
    known name.
    """

    # Imported here: only a choice that neither the flag nor the variable gives reads the
    # file.
    from metabrowser.config_file import configured_setting

    # Said where the doctor reports it too, so it does not point at the doctor; a mode's
    # warning adds that (`ProviderSelection.warning`).
    served = f"metab serves the default inventory provider, {DEFAULT_INVENTORY_PROVIDER.value}"
    path, setting = configured_setting(
        INVENTORY_PROVIDER_SETTING,
        error=UnreadableInventoryConfigError,
        fix=f"until it is fixed, {served}.",
        otherwise=f"Until then, {served}.",
        directory=directory,
    )
    if setting is None:
        return None
    names = frozenset(InventoryProvider)
    if isinstance(setting, str) and setting in names:
        return InventoryProvider(setting)
    refused = (
        f"{_naming(INVENTORY_PROVIDER_SETTING, setting)} in {_shown(path)} is not an inventory "
        "provider this build knows"
    )
    elsewhere = (
        f"or choose with {INVENTORY_PROVIDER_FLAG} or {INVENTORY_PROVIDER_ENV}, which are read "
        "first"
    )
    if isinstance(setting, str) and setting.lower() in names:
        # The flag and the variable fold case, so a name someone types there in capitals
        # is refused only here, where the record's contract holds the names exactly.
        raise UnknownInventoryProviderError(
            f"{refused}: config.yml's value is case-sensitive, so spell it "
            f"{setting.lower()} there, {elsewhere}"
        )
    raise UnknownInventoryProviderError(
        f"{refused} ({provider_choices()}); fix {INVENTORY_PROVIDER_SETTING} there, {elsewhere}"
    )


def resolve_provider_selection(
    flag: str | None = None,
    *,
    environ: Mapping[str, str] | None = None,
    directory: Path | None = None,
) -> ProviderSelection:
    """The choice in effect: *flag*, then :data:`INVENTORY_PROVIDER_ENV`, then
    ``config.yml``, then :data:`DEFAULT_INVENTORY_PROVIDER`.

    *flag* is :data:`INVENTORY_PROVIDER_FLAG` as given, or ``None`` when it was not.
    Raises :class:`UnknownInventoryProviderError` for a name no provider has, in
    ``config.yml`` as anywhere, and :class:`InventoryProviderUnavailableError` for a
    provider this environment cannot construct. A ``config.yml`` that cannot be read
    leaves the default, with :attr:`ProviderSelection.unread` saying why.
    """

    if flag is not None:
        chosen = parse_inventory_provider(flag)
        if chosen is None:
            raise UnknownInventoryProviderError(
                f"{INVENTORY_PROVIDER_FLAG} {flag!r} is not an inventory provider this build "
                f"knows; choose {provider_choices()}"
            )
        return ProviderSelection(chosen.value, "flag", require_installed(chosen))
    variables = os.environ if environ is None else environ
    named = variables.get(INVENTORY_PROVIDER_ENV, "")
    if named:
        chosen = parse_inventory_provider(named)
        if chosen is None:
            raise UnknownInventoryProviderError(
                f"{_naming(INVENTORY_PROVIDER_ENV, named)} is not an inventory provider this "
                f"build knows; set it to {provider_choices()}, or unset it"
            )
        return ProviderSelection(chosen.value, "environment", require_installed(chosen))
    try:
        configured = configured_inventory_provider(directory)
    except UnreadableInventoryConfigError as unreadable:
        return default_provider_selection(unread=str(unreadable))
    if configured is not None:
        return ProviderSelection(configured.value, "config", require_installed(configured))
    return default_provider_selection()


def default_provider_selection(*, unread: str | None = None) -> ProviderSelection:
    """The selection when nothing chooses: :data:`DEFAULT_INVENTORY_PROVIDER`, with
    *unread* saying why ``config.yml`` gave no choice when it could not be read."""

    provider = require_installed(DEFAULT_INVENTORY_PROVIDER)
    return ProviderSelection(provider.value, "default", provider, unread)


# The selection a mode installed for this process; `None` until one does, and again once
# the command that installed it closes.
_installed: ProviderSelection | None = None


def set_provider_selection(selection: ProviderSelection | None) -> None:
    """Install *selection* as this process's, or forget the installed one with ``None``.
    Tests reset this."""

    global _installed
    _installed = selection


def apply_provider_selection(flag: str | None) -> ProviderSelection:
    """Resolve the choice, as :func:`resolve_provider_selection` does, and install it."""

    selection = resolve_provider_selection(flag)
    set_provider_selection(selection)
    return selection


def provider_selection() -> ProviderSelection:
    """The selection this process serves: the one a mode installed, or else the one the
    environment and ``config.yml`` resolve to now, as an application started without the
    command line, such as a test's, has."""

    return _installed if _installed is not None else resolve_provider_selection()


__all__ = [
    "DEFAULT_INVENTORY_PROVIDER",
    "FDU_EXTRA",
    "FDU_FREE_THREADED_CAUSE",
    "FDU_PACKAGE",
    "FDU_PYTHON",
    "FDU_SOURCE_COMMIT",
    "FDU_VERSION",
    "INVENTORY_PROVIDER_ENV",
    "INVENTORY_PROVIDER_FLAG",
    "INVENTORY_PROVIDER_SETTING",
    "InventoryProvider",
    "InventoryProviderError",
    "InventoryProviderName",
    "InventoryProviderUnavailableError",
    "ProviderAvailability",
    "ProviderSelection",
    "ProviderSelectionSource",
    "UnknownInventoryProviderError",
    "UnreadableInventoryConfigError",
    "apply_provider_selection",
    "configured_inventory_provider",
    "default_provider_selection",
    "parse_inventory_provider",
    "provider_availability",
    "provider_choices",
    "provider_selection",
    "require_installed",
    "resolve_inventory_provider",
    "resolve_provider_selection",
    "set_provider_selection",
]
