"""Passive, import-free discovery and canonical ``launch_digest`` binding for plugin backends.

Discovery never imports repository code, executes Python, or runs ``uv`` or
``git``. It reads bounded configuration files and ``.venv`` package metadata to
produce canonical launch specifications whose ``launch_digest`` separates the
execution root (``exec_cwd``) from the served worktree (``--root``).
"""

from __future__ import annotations

import configparser
import hashlib
import json
import os
import re
import tomllib
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Literal

from metabrowser.backends.protocol import validate_backend_id

MAX_DISCOVERY_FILE_BYTES: Final[int] = 256 * 1024
MAX_DIST_INFO_DIRS: Final[int] = 512
BACKEND_MANIFEST_REL: Final[str] = ".metabrowser/backends.toml"
ENTRY_POINT_GROUP: Final[str] = "metabrowser.backends"

# Strict grammar for Python entry-point references (`module.path:attr`).
# Rejects arbitrary code expressions before any interpreter is ever invoked.
_ENTRY_POINT_RE: Final[re.Pattern[str]] = re.compile(
    r"^[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*:[A-Za-z_][A-Za-z0-9_]*$"
)
_ENV_NAME_RE: Final[re.Pattern[str]] = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,127}$")
_FORBIDDEN_PASSTHROUGH_ENV: Final[frozenset[str]] = frozenset(
    {
        "METABROWSER_BACKEND_TOKEN",
        "PYTHONSTARTUP",
        "PYTHONPATH",
        "LD_PRELOAD",
        "DYLD_INSERT_LIBRARIES",
    }
)

# Fixed, non-interpolated bootstrap passed to `<venv-python> -P -c <bootstrap> <module> <attr> ...`.
# Module and attribute names travel exclusively via sys.argv[1] and sys.argv[2],
# never string-interpolated into Python source.
ENTRY_POINT_BOOTSTRAP: Final[str] = (
    "import importlib, sys\n"
    "mod_name, attr_name = sys.argv[1], sys.argv[2]\n"
    "rest = sys.argv[3:]\n"
    "target = getattr(importlib.import_module(mod_name), attr_name)\n"
    "if hasattr(target, 'make_http_server'):\n"
    "    from metabrowser_backend import run_backend_cli\n"
    "    run_backend_cli(target, rest)\n"
    "else:\n"
    "    obj = target()\n"
    "    if hasattr(obj, 'make_http_server'):\n"
    "        from metabrowser_backend import run_backend_cli\n"
    "        run_backend_cli(obj, rest)\n"
    "    elif callable(obj):\n"
    "        obj(rest)\n"
)

BackendSourceKind = Literal["manifest", "entry_point", "pyproject", "manual"]
DiscoveryStatus = Literal["ready", "environment_missing", "invalid"]


@dataclass(frozen=True, slots=True)
class CheckoutIdentity:
    """Resolved Git primary checkout vs linked worktree relationship for a served root."""

    served_root: Path
    primary_checkout: Path
    git_common_dir: Path | None
    is_linked_worktree: bool
    worktree_has_local_provider: bool

    @property
    def default_exec_cwd(self) -> Path:
        """Primary checkout unless a linked worktree defines its own local provider/venv."""
        if self.is_linked_worktree and not self.worktree_has_local_provider:
            return self.primary_checkout
        return self.served_root


def _read_text_bounded(path: Path, max_bytes: int = MAX_DISCOVERY_FILE_BYTES) -> str:
    with path.open("rb") as fh:
        raw = fh.read(max_bytes + 1)
    if len(raw) > max_bytes:
        raise ValueError(f"{path.name} exceeds discovery size bound ({max_bytes} bytes)")
    return raw.decode("utf-8")


def _has_local_backend_files(directory: Path) -> bool:
    return (directory / ".metabrowser" / "backends.toml").is_file() or (
        directory / ".venv"
    ).is_dir()


def resolve_checkout_identity(root: Path) -> CheckoutIdentity:
    """Resolve whether *root* is a plain folder, primary Git checkout, or linked worktree.

    Verifies linked-worktree back-pointers (``<gitdir>/gitdir`` -> ``<root>/.git``)
    so a crafted ``.git`` file pointing to another repository cannot spoof approval
    inheritance.
    """
    served = root.expanduser().resolve()
    dot_git = served / ".git"
    if dot_git.is_dir():
        return CheckoutIdentity(
            served_root=served,
            primary_checkout=served,
            git_common_dir=dot_git.resolve(),
            is_linked_worktree=False,
            worktree_has_local_provider=_has_local_backend_files(served),
        )
    if dot_git.is_file():
        try:
            text = _read_text_bounded(dot_git, max_bytes=4096).strip()
        except (OSError, UnicodeDecodeError, ValueError):
            text = ""
        if text.startswith("gitdir:"):
            raw_gitdir = text.removeprefix("gitdir:").strip()
            gitdir = (
                Path(raw_gitdir) if os.path.isabs(raw_gitdir) else (served / raw_gitdir)
            ).resolve()
            # Verify back-pointer: <gitdir>/gitdir must name <served>/.git
            back_pointer = gitdir / "gitdir"
            commondir_file = gitdir / "commondir"
            if back_pointer.is_file() and commondir_file.is_file():
                try:
                    back_raw = _read_text_bounded(back_pointer, max_bytes=4096).strip()
                    back_path = (
                        Path(back_raw) if os.path.isabs(back_raw) else (gitdir / back_raw)
                    ).resolve()
                    common_raw = _read_text_bounded(commondir_file, max_bytes=4096).strip()
                    common_dir = (
                        Path(common_raw) if os.path.isabs(common_raw) else (gitdir / common_raw)
                    ).resolve()
                    primary = common_dir.parent.resolve()
                    if (
                        back_path == dot_git.resolve()
                        and common_dir.is_dir()
                        and primary.is_dir()
                        and (common_dir / "worktrees").is_dir()
                        and gitdir.parent == (common_dir / "worktrees").resolve()
                    ):
                        return CheckoutIdentity(
                            served_root=served,
                            primary_checkout=primary,
                            git_common_dir=common_dir,
                            is_linked_worktree=True,
                            worktree_has_local_provider=_has_local_backend_files(served),
                        )
                except (OSError, UnicodeDecodeError, ValueError):
                    pass

    return CheckoutIdentity(
        served_root=served,
        primary_checkout=served,
        git_common_dir=None,
        is_linked_worktree=False,
        worktree_has_local_provider=_has_local_backend_files(served),
    )


def compute_launch_digest(
    *,
    backend_id: str,
    source: BackendSourceKind,
    exec_cwd: Path,
    argv: Sequence[str],
    env_passthrough: Sequence[str],
    entry_point: str | None = None,
) -> str:
    """Compute the canonical SHA-256 ``launch_digest`` binding exact launch semantics.

    Separates ``exec_cwd`` from the served worktree ``--root`` so an unmodified
    linked worktree inheriting the primary checkout's environment produces the
    exact same ``launch_digest``, while any change to ``argv``, ``exec_cwd``,
    ``entry_point``, or ``env_passthrough`` produces a different digest.
    """
    canonical = {
        "schema_version": 1,
        "backend_id": backend_id,
        "source": source,
        "exec_cwd": str(exec_cwd.resolve()),
        "argv": list(argv),
        "env_passthrough": sorted(set(env_passthrough)),
        "entry_point": entry_point,
    }
    encoded = json.dumps(canonical, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


@dataclass(frozen=True, slots=True)
class DiscoveredBackend:
    """One passively discovered plugin backend candidate."""

    backend_id: str
    name: str
    description: str
    source: BackendSourceKind
    exec_cwd: Path
    served_root: Path
    argv: tuple[str, ...]
    env_passthrough: tuple[str, ...]
    entry_point: str | None
    launch_digest: str
    status: DiscoveryStatus = "ready"
    error: str | None = None
    inherited_from_primary: bool = False

    def to_wire_dict(self) -> dict[str, object]:
        return {
            "id": self.backend_id,
            "name": self.name,
            "description": self.description,
            "source": self.source,
            "exec_cwd": str(self.exec_cwd),
            "served_root": str(self.served_root),
            "argv": list(self.argv),
            "env_passthrough": list(self.env_passthrough),
            "entry_point": self.entry_point,
            "launch_digest": self.launch_digest,
            "status": self.status,
            "error": self.error,
            "inherited_from_primary": self.inherited_from_primary,
        }


def _find_venv_python(exec_cwd: Path) -> Path | None:
    venv = exec_cwd / ".venv"
    if not venv.is_dir():
        return None
    candidates = (
        (venv / "Scripts" / "python.exe", venv / "bin" / "python3", venv / "bin" / "python")
        if os.name == "nt"
        else (venv / "bin" / "python3", venv / "bin" / "python")
    )
    for candidate in candidates:
        if candidate.is_file():
            # Preserve the venv symlink path so Python resolves pyvenv.cfg inside .venv.
            return candidate
    return None


def _find_site_packages_dirs(exec_cwd: Path) -> list[Path]:
    venv = exec_cwd / ".venv"
    if not venv.is_dir():
        return []
    found: list[Path] = []
    lib_dir = venv / "lib"
    if lib_dir.is_dir():
        for child in sorted(lib_dir.iterdir()):
            if child.is_dir() and child.name.startswith("python"):
                sp = child / "site-packages"
                if sp.is_dir():
                    found.append(sp)
    win_sp = venv / "Lib" / "site-packages"
    if win_sp.is_dir():
        found.append(win_sp)
    return found


def _validate_env_passthrough(raw: object) -> tuple[str, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list) or not all(isinstance(x, str) for x in raw):
        raise ValueError("env_passthrough must be a list of environment variable names")
    out: list[str] = []
    for name in raw:
        if not _ENV_NAME_RE.fullmatch(name):
            raise ValueError(f"invalid env_passthrough variable name: {name!r}")
        if name in _FORBIDDEN_PASSTHROUGH_ENV:
            raise ValueError(f"env_passthrough forbids sensitive variable {name!r}")
        out.append(name)
    return tuple(sorted(set(out)))


def _validate_entry_point_ref(ref: str) -> tuple[str, str]:
    cleaned = ref.strip()
    if not _ENTRY_POINT_RE.fullmatch(cleaned):
        raise ValueError(f"invalid entry-point reference {ref!r}; expected 'module.path:attribute'")
    mod, _, attr = cleaned.partition(":")
    return mod, attr


def _discover_from_manifest(
    exec_cwd: Path,
    served_root: Path,
    *,
    inherited: bool,
) -> list[DiscoveredBackend]:
    manifest_path = exec_cwd / ".metabrowser" / "backends.toml"
    if not manifest_path.is_file():
        return []
    found: list[DiscoveredBackend] = []
    try:
        data = tomllib.loads(_read_text_bounded(manifest_path))
    except (OSError, UnicodeDecodeError, ValueError, tomllib.TOMLDecodeError):
        return [
            DiscoveredBackend(
                backend_id="manifest-error",
                name="manifest-error",
                description="",
                source="manifest",
                exec_cwd=exec_cwd,
                served_root=served_root,
                argv=(),
                env_passthrough=(),
                entry_point=None,
                launch_digest="",
                status="invalid",
                error=f"Could not parse {BACKEND_MANIFEST_REL}; check that it is valid TOML.",
                inherited_from_primary=inherited,
            )
        ]

    schema_version = data.get("schema_version", 1)
    if schema_version != 1:
        return [
            DiscoveredBackend(
                backend_id="manifest-error",
                name="manifest-error",
                description="",
                source="manifest",
                exec_cwd=exec_cwd,
                served_root=served_root,
                argv=(),
                env_passthrough=(),
                entry_point=None,
                launch_digest="",
                status="invalid",
                error=f"unsupported {BACKEND_MANIFEST_REL} schema_version {schema_version!r}",
                inherited_from_primary=inherited,
            )
        ]

    entries = data.get("backend", [])
    if not isinstance(entries, list):
        return []

    venv_python = _find_venv_python(exec_cwd)
    for raw_entry in entries:
        if not isinstance(raw_entry, dict):
            continue
        raw_id = str(raw_entry.get("id", "")).strip()
        try:
            backend_id = validate_backend_id(raw_id)
        except ValueError:
            found.append(
                DiscoveredBackend(
                    backend_id=raw_id or "invalid",
                    name=raw_id or "invalid",
                    description="",
                    source="manifest",
                    exec_cwd=exec_cwd,
                    served_root=served_root,
                    argv=(),
                    env_passthrough=(),
                    entry_point=None,
                    launch_digest="",
                    status="invalid",
                    error=(
                        "Backend identifier is invalid; use letters, digits, hyphens, or "
                        "underscores."
                    ),
                    inherited_from_primary=inherited,
                )
            )
            continue

        name = str(raw_entry.get("name") or backend_id)
        description = str(raw_entry.get("description") or "")
        try:
            env_passthrough = _validate_env_passthrough(raw_entry.get("env_passthrough"))
        except ValueError:
            found.append(
                DiscoveredBackend(
                    backend_id=backend_id,
                    name=name,
                    description=description,
                    source="manifest",
                    exec_cwd=exec_cwd,
                    served_root=served_root,
                    argv=(),
                    env_passthrough=(),
                    entry_point=None,
                    launch_digest="",
                    status="invalid",
                    error=(
                        "env_passthrough forbids sensitive or invalid environment variable names."
                    ),
                    inherited_from_primary=inherited,
                )
            )
            continue

        sub_cwd_raw = raw_entry.get("cwd")
        effective_cwd = exec_cwd
        if isinstance(sub_cwd_raw, str) and sub_cwd_raw.strip():
            candidate_cwd = (exec_cwd / sub_cwd_raw).resolve()
            try:
                candidate_cwd.relative_to(exec_cwd.resolve())
            except ValueError:
                found.append(
                    DiscoveredBackend(
                        backend_id=backend_id,
                        name=name,
                        description=description,
                        source="manifest",
                        exec_cwd=exec_cwd,
                        served_root=served_root,
                        argv=(),
                        env_passthrough=env_passthrough,
                        entry_point=None,
                        launch_digest="",
                        status="invalid",
                        error=f"cwd {sub_cwd_raw!r} escapes checkout root",
                        inherited_from_primary=inherited,
                    )
                )
                continue
            effective_cwd = candidate_cwd

        raw_ep = raw_entry.get("python_entry_point")
        raw_cmd = raw_entry.get("command")
        if isinstance(raw_ep, str) and raw_ep.strip():
            try:
                mod_name, attr_name = _validate_entry_point_ref(raw_ep)
            except ValueError:
                found.append(
                    DiscoveredBackend(
                        backend_id=backend_id,
                        name=name,
                        description=description,
                        source="manifest",
                        exec_cwd=effective_cwd,
                        served_root=served_root,
                        argv=(),
                        env_passthrough=env_passthrough,
                        entry_point=raw_ep,
                        launch_digest="",
                        status="invalid",
                        error="python_entry_point must use the 'module:attribute' format.",
                        inherited_from_primary=inherited,
                    )
                )
                continue
            if venv_python is None:
                found.append(
                    DiscoveredBackend(
                        backend_id=backend_id,
                        name=name,
                        description=description,
                        source="manifest",
                        exec_cwd=effective_cwd,
                        served_root=served_root,
                        argv=(),
                        env_passthrough=env_passthrough,
                        entry_point=f"{mod_name}:{attr_name}",
                        launch_digest="",
                        status="environment_missing",
                        error=f"no .venv Python interpreter found in {exec_cwd}",
                        inherited_from_primary=inherited,
                    )
                )
                continue
            argv = (
                str(venv_python),
                "-P",
                "-c",
                ENTRY_POINT_BOOTSTRAP,
                mod_name,
                attr_name,
            )
            ep_str: str | None = f"{mod_name}:{attr_name}"
        elif (
            isinstance(raw_cmd, list) and raw_cmd and all(isinstance(x, str) and x for x in raw_cmd)
        ):
            argv = tuple(raw_cmd)
            ep_str = None
        else:
            found.append(
                DiscoveredBackend(
                    backend_id=backend_id,
                    name=name,
                    description=description,
                    source="manifest",
                    exec_cwd=effective_cwd,
                    served_root=served_root,
                    argv=(),
                    env_passthrough=env_passthrough,
                    entry_point=None,
                    launch_digest="",
                    status="invalid",
                    error="backend entry must declare non-empty `command` list or `python_entry_point`",
                    inherited_from_primary=inherited,
                )
            )
            continue

        digest = compute_launch_digest(
            backend_id=backend_id,
            source="manifest",
            exec_cwd=effective_cwd,
            argv=argv,
            env_passthrough=env_passthrough,
            entry_point=ep_str,
        )
        found.append(
            DiscoveredBackend(
                backend_id=backend_id,
                name=name,
                description=description,
                source="manifest",
                exec_cwd=effective_cwd,
                served_root=served_root,
                argv=argv,
                env_passthrough=env_passthrough,
                entry_point=ep_str,
                launch_digest=digest,
                status="ready",
                error=None,
                inherited_from_primary=inherited,
            )
        )
    return found


def _discover_from_venv_entry_points(
    exec_cwd: Path,
    served_root: Path,
    *,
    inherited: bool,
) -> list[DiscoveredBackend]:
    venv_python = _find_venv_python(exec_cwd)
    if venv_python is None:
        return []
    found: list[DiscoveredBackend] = []
    scanned = 0
    for sp in _find_site_packages_dirs(exec_cwd):
        for dist_info in sorted(sp.glob("*.dist-info")):
            if not dist_info.is_dir():
                continue
            scanned += 1
            if scanned > MAX_DIST_INFO_DIRS:
                break
            ep_file = dist_info / "entry_points.txt"
            if not ep_file.is_file():
                continue
            try:
                text = _read_text_bounded(ep_file)
                parser = configparser.ConfigParser(interpolation=None)
                parser.optionxform = str  # type: ignore[assignment]
                parser.read_string(text)
            except (OSError, UnicodeDecodeError, ValueError, configparser.Error):
                continue
            if not parser.has_section(ENTRY_POINT_GROUP):
                continue
            for raw_name, raw_ref in sorted(parser.items(ENTRY_POINT_GROUP)):
                try:
                    backend_id = validate_backend_id(raw_name.strip())
                    mod_name, attr_name = _validate_entry_point_ref(raw_ref)
                except ValueError:
                    found.append(
                        DiscoveredBackend(
                            backend_id=raw_name.strip() or "invalid",
                            name=raw_name.strip() or "invalid",
                            description=f"from {dist_info.name}",
                            source="entry_point",
                            exec_cwd=exec_cwd,
                            served_root=served_root,
                            argv=(),
                            env_passthrough=(),
                            entry_point=raw_ref.strip(),
                            launch_digest="",
                            status="invalid",
                            error="Backend entry point identifier or target is invalid.",
                            inherited_from_primary=inherited,
                        )
                    )
                    continue
                ep_str = f"{mod_name}:{attr_name}"
                argv = (
                    str(venv_python),
                    "-P",
                    "-c",
                    ENTRY_POINT_BOOTSTRAP,
                    mod_name,
                    attr_name,
                )
                digest = compute_launch_digest(
                    backend_id=backend_id,
                    source="entry_point",
                    exec_cwd=exec_cwd,
                    argv=argv,
                    env_passthrough=(),
                    entry_point=ep_str,
                )
                found.append(
                    DiscoveredBackend(
                        backend_id=backend_id,
                        name=backend_id,
                        description=f"entry point {ep_str} ({dist_info.name})",
                        source="entry_point",
                        exec_cwd=exec_cwd,
                        served_root=served_root,
                        argv=argv,
                        env_passthrough=(),
                        entry_point=ep_str,
                        launch_digest=digest,
                        status="ready",
                        error=None,
                        inherited_from_primary=inherited,
                    )
                )
    return found


def _discover_from_pyproject_fallback(
    exec_cwd: Path,
    served_root: Path,
    *,
    inherited: bool,
) -> list[DiscoveredBackend]:
    """Report ``environment_missing`` when pyproject declares entry points but ``.venv`` is absent."""
    if _find_venv_python(exec_cwd) is not None:
        return []
    pyproject = exec_cwd / "pyproject.toml"
    if not pyproject.is_file():
        return []
    try:
        data = tomllib.loads(_read_text_bounded(pyproject))
    except (OSError, UnicodeDecodeError, ValueError, tomllib.TOMLDecodeError):
        return []
    project = data.get("project")
    if not isinstance(project, dict):
        return []
    ep_groups = project.get("entry-points")
    if not isinstance(ep_groups, dict):
        return []
    group = ep_groups.get(ENTRY_POINT_GROUP)
    if not isinstance(group, dict):
        return []
    found: list[DiscoveredBackend] = []
    for raw_name, raw_ref in sorted(group.items()):
        if not isinstance(raw_name, str) or not isinstance(raw_ref, str):
            continue
        try:
            backend_id = validate_backend_id(raw_name.strip())
            mod_name, attr_name = _validate_entry_point_ref(raw_ref)
        except ValueError:
            continue
        ep_str = f"{mod_name}:{attr_name}"
        found.append(
            DiscoveredBackend(
                backend_id=backend_id,
                name=backend_id,
                description=f"declared in pyproject.toml ({ep_str})",
                source="pyproject",
                exec_cwd=exec_cwd,
                served_root=served_root,
                argv=(),
                env_passthrough=(),
                entry_point=ep_str,
                launch_digest="",
                status="environment_missing",
                error=f"project declares {ep_str} but no .venv exists in {exec_cwd}",
                inherited_from_primary=inherited,
            )
        )
    return found


def discover_backends(root: Path) -> tuple[CheckoutIdentity, list[DiscoveredBackend]]:
    """Passively discover plugin backends for *root* without importing or running repo code.

    Precedence by ``backend_id`` within ``exec_cwd``:
    1. ``.metabrowser/backends.toml``
    2. ``.venv/**/dist-info/entry_points.txt`` (``[metabrowser.backends]``)
    3. ``pyproject.toml`` fallback (``environment_missing`` when ``.venv`` is absent)

    When *root* is a linked Git worktree with NO local ``.metabrowser/backends.toml``
    or ``.venv``, discovery runs against the verified primary checkout and marks
    candidates ``inherited_from_primary=True`` with ``exec_cwd = primary_checkout``.
    When a linked worktree defines its own local manifest or ``.venv``, discovery
    uses ``served_root`` as ``exec_cwd`` so separate explicit approval is required.
    """
    checkout = resolve_checkout_identity(root)
    exec_cwd = checkout.default_exec_cwd
    inherited = checkout.is_linked_worktree and not checkout.worktree_has_local_provider

    by_id: dict[str, DiscoveredBackend] = {}
    errors: list[DiscoveredBackend] = []

    for item in (
        *_discover_from_manifest(exec_cwd, checkout.served_root, inherited=inherited),
        *_discover_from_venv_entry_points(exec_cwd, checkout.served_root, inherited=inherited),
        *_discover_from_pyproject_fallback(exec_cwd, checkout.served_root, inherited=inherited),
    ):
        if item.backend_id == "manifest-error":
            errors.append(item)
            continue
        if item.backend_id not in by_id:
            by_id[item.backend_id] = item

    ordered = [by_id[k] for k in sorted(by_id)]
    ordered.extend(errors)
    return checkout, ordered


__all__ = [
    "BACKEND_MANIFEST_REL",
    "ENTRY_POINT_BOOTSTRAP",
    "ENTRY_POINT_GROUP",
    "MAX_DISCOVERY_FILE_BYTES",
    "MAX_DIST_INFO_DIRS",
    "BackendSourceKind",
    "CheckoutIdentity",
    "DiscoveredBackend",
    "DiscoveryStatus",
    "compute_launch_digest",
    "discover_backends",
    "resolve_checkout_identity",
]
