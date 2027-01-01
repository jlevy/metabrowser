"""Self-installing Agent Skill bundle management for `metab skill`.

Bundles the repository's `skills/metabrowser/` directory inside the Python wheel and
publishes it to user-global (`~/.agents/skills/metabrowser`), project-local
(`./.agents/skills/metabrowser`), or custom skill directories using atomic
sibling-directory replacement with rollback on failure.

Every managed installation writes a `.metab-skill-manifest.json` ownership receipt
recording the exact files and SHA-256 digests written by `metab skill install`. Later
`install` and `uninstall` operations verify every file on disk against that receipt and
refuse destructive replacement or removal when local edits, extra files, or an unowned
directory are present unless `--force` is passed.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import posixpath
import re
import shutil
import tempfile
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from importlib.resources import files
from importlib.resources.abc import Traversable
from pathlib import Path, PurePosixPath
from typing import Final, Literal
from urllib.parse import unquote, urlsplit

import yaml

from metabrowser import __version__
from metabrowser.errors import CLIError

SKILL_NAME: Final = "metabrowser"
SKILL_ENTRY_FILE: Final = "SKILL.md"
OPENAI_AGENT_FILE: Final = "agents/openai.yaml"
SKILL_MANIFEST_FILE: Final = ".metab-skill-manifest.json"
SKILL_MANIFEST_SCHEMA_VERSION: Final = 1
AGENTS_SKILLS_REL: Final = Path(".agents") / "skills" / SKILL_NAME
CLAUDE_SKILLS_REL: Final = Path(".claude") / "skills" / SKILL_NAME
CLAUDE_RELATIVE_LINK_TARGET: Final = Path("..") / ".." / ".agents" / "skills" / SKILL_NAME

type SkillScope = Literal["global", "project", "dir"]
type LocationScope = Literal["global", "project", "claude_global", "claude_project"]
type LocationStatus = Literal["not_installed", "current", "outdated", "modified", "unmanaged"]
type InstallAction = Literal["installed", "updated", "unchanged"]
type UninstallAction = Literal["uninstalled", "not_installed"]
type ClaudeLinkMode = Literal["symlink", "copy", "shared"]

_SCHEME_RE: Final = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
_MARKDOWN_LINK_RE: Final = re.compile(
    r"(?<!`)(?P<ticks>`+)(?!`).*?(?<!`)(?P=ticks)(?!`)"
    r"|(?P<prefix>(?<!\\)\]\([ \t\n]*|^ {0,3}\[[^\]\n]+\]:[ \t]*(?:\n[ \t]*)?)"
    r"(?P<destination><[^<>\n]*>|[^\s()<>]+)",
    re.MULTILINE | re.DOTALL,
)
_FENCE_RE: Final = re.compile(r"^[ ]{0,3}(`{3,}|~{3,})")
_MAX_DETAIL_ITEMS: Final = 6


@dataclass(frozen=True, slots=True)
class SkillBundle:
    """In-memory snapshot of the complete logical skill directory."""

    name: str
    version: str
    files: dict[str, bytes]
    digest: str

    @property
    def file_names(self) -> tuple[str, ...]:
        return tuple(sorted(self.files))


@dataclass(frozen=True, slots=True)
class _DirectoryAudit:
    """Classification of an existing regular skill directory against its ownership receipt."""

    kind: Literal["intact", "modified", "unmanaged", "future_manifest"]
    is_same_name_skill: bool
    files: dict[str, bytes] | None = None
    detail: str | None = None


@dataclass(frozen=True, slots=True)
class SkillLocationReport:
    """Status of one discovered or checked skill directory location."""

    scope: LocationScope
    path: Path
    status: LocationStatus
    installed_digest: str | None = None
    is_symlink: bool = False
    symlink_target: str | None = None
    detail: str | None = None

    def to_json(self) -> dict[str, object]:
        payload: dict[str, object] = {
            "scope": self.scope,
            "path": str(self.path),
            "status": self.status,
            "installed_digest": self.installed_digest,
            "is_symlink": self.is_symlink,
            "symlink_target": self.symlink_target,
        }
        if self.detail is not None:
            payload["detail"] = self.detail
        return payload


@dataclass(frozen=True, slots=True)
class SkillStatusReport:
    """Complete read-only status of bundled and installed skill copies."""

    skill: str
    version: str
    bundled_digest: str
    bundled_files: tuple[str, ...]
    locations: tuple[SkillLocationReport, ...]

    def to_json(self) -> dict[str, object]:
        return {
            "skill": self.skill,
            "version": self.version,
            "bundled_digest": self.bundled_digest,
            "bundled_files": list(self.bundled_files),
            "locations": [loc.to_json() for loc in self.locations],
        }


@dataclass(frozen=True, slots=True)
class ClaudeTargetResult:
    """Result of installing or uninstalling the companion `.claude/skills/metabrowser` entry."""

    path: Path
    action: InstallAction | UninstallAction
    mode: ClaudeLinkMode | None = None
    target: str | None = None

    def to_json(self) -> dict[str, object]:
        payload: dict[str, object] = {
            "path": str(self.path),
            "action": self.action,
        }
        if self.mode is not None:
            payload["mode"] = self.mode
        if self.target is not None:
            payload["target"] = self.target
        return payload


@dataclass(frozen=True, slots=True)
class InstallResult:
    """Structured result of `metab skill install`."""

    skill: str
    version: str
    scope: SkillScope
    path: Path
    action: InstallAction
    digest: str
    files: tuple[str, ...]
    claude: ClaudeTargetResult | None = None

    def to_json(self) -> dict[str, object]:
        payload: dict[str, object] = {
            "skill": self.skill,
            "version": self.version,
            "scope": self.scope,
            "path": str(self.path),
            "action": self.action,
            "digest": self.digest,
            "files": list(self.files),
        }
        if self.claude is not None:
            payload["claude"] = self.claude.to_json()
        return payload


@dataclass(frozen=True, slots=True)
class UninstallResult:
    """Structured result of `metab skill uninstall`."""

    skill: str
    scope: SkillScope
    path: Path
    action: UninstallAction
    claude: ClaudeTargetResult | None = None

    def to_json(self) -> dict[str, object]:
        payload: dict[str, object] = {
            "skill": self.skill,
            "scope": self.scope,
            "path": str(self.path),
            "action": self.action,
        }
        if self.claude is not None:
            payload["claude"] = self.claude.to_json()
        return payload


def _default_symlink(target: str | Path, link_path: Path) -> None:
    os.symlink(target, link_path, target_is_directory=True)


def bundled_skill_root() -> Traversable:
    """Locate the bundled `metabrowser` skill directory in the wheel or editable checkout."""
    package = files("metabrowser")
    bundled = package.joinpath("skills", SKILL_NAME)
    if bundled.is_dir():
        return bundled
    if isinstance(package, Path) and package.parent.name == "src":
        # Hatch's editable install points to src/ and does not copy force-include resources.
        repo_skill = package.parent.parent / "skills" / SKILL_NAME
        if repo_skill.is_dir():
            return repo_skill
    raise CLIError(
        f"bundled agent skill '{SKILL_NAME}' is missing from this installation; "
        "reinstall Metabrowser"
    )


def compute_bundle_digest(bundle_files: Mapping[str, bytes]) -> str:
    """Compute a deterministic SHA-256 hex digest over sorted relative paths and bytes."""
    hasher = hashlib.sha256()
    for rel_path in sorted(bundle_files):
        data = bundle_files[rel_path]
        file_digest = hashlib.sha256(data).hexdigest()
        hasher.update(f"{rel_path}\0{len(data)}\0{file_digest}\n".encode())
    return hasher.hexdigest()


def _build_manifest_bytes(bundle: SkillBundle) -> bytes:
    """Serialize the managed ownership receipt written inside an installed skill directory."""
    payload = {
        "schema_version": SKILL_MANIFEST_SCHEMA_VERSION,
        "skill": bundle.name,
        "metab_version": bundle.version,
        "bundle_digest": bundle.digest,
        "files": {
            rel_path: hashlib.sha256(bundle.files[rel_path]).hexdigest()
            for rel_path in sorted(bundle.files)
        },
    }
    return (json.dumps(payload, indent=2, sort_keys=False) + "\n").encode("utf-8")


def _validate_bundle_rel_path(rel_path: str) -> PurePosixPath:
    """Ensure a bundle file key is a safe relative POSIX path with no traversal segments."""
    if not rel_path or "\0" in rel_path or "\\" in rel_path or rel_path.startswith("/"):
        raise CLIError(f"invalid relative path in skill bundle: {rel_path!r}")
    parts = rel_path.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        raise CLIError(f"invalid relative path in skill bundle: {rel_path!r}")
    if ":" in parts[0]:
        raise CLIError(f"invalid relative path in skill bundle: {rel_path!r}")
    if rel_path == SKILL_MANIFEST_FILE:
        raise CLIError(f"skill bundle cannot directly contain reserved manifest {rel_path!r}")
    posix = PurePosixPath(rel_path)
    if posix.is_absolute():
        raise CLIError(f"invalid relative path in skill bundle: {rel_path!r}")
    return posix


def _collect_traversable_files(
    root: Traversable,
    prefix: str,
    out: dict[str, bytes],
) -> None:
    try:
        entries = sorted(root.iterdir(), key=lambda entry: entry.name)
    except OSError as exc:
        raise CLIError(f"could not list skill bundle directory {root}: {exc}") from exc
    for entry in entries:
        name = entry.name
        if name == ".DS_Store" or (not prefix and name == SKILL_MANIFEST_FILE):
            continue
        if name in {".", ".."} or "/" in name or "\\" in name:
            raise CLIError(f"invalid entry name in skill bundle: {name!r}")
        if isinstance(entry, Path) and entry.is_symlink():
            raise CLIError(f"skill bundle contains unsupported symbolic link: {entry}")
        rel = f"{prefix}/{name}" if prefix else name
        if entry.is_dir():
            _collect_traversable_files(entry, rel, out)
        elif entry.is_file():
            try:
                out[rel] = entry.read_bytes()
            except OSError as exc:
                raise CLIError(f"could not read skill bundle file {rel}: {exc}") from exc
        else:
            raise CLIError(f"skill bundle contains unsupported non-regular entry: {rel}")


def read_skill_bundle(root: Traversable | None = None) -> SkillBundle:
    """Read and return the complete bundled skill directory in memory."""
    source = bundled_skill_root() if root is None else root
    if not source.is_dir():
        raise CLIError(f"skill bundle directory not found: {source}")
    collected: dict[str, bytes] = {}
    _collect_traversable_files(source, "", collected)
    if SKILL_ENTRY_FILE not in collected:
        raise CLIError(f"skill bundle is missing required entry file {SKILL_ENTRY_FILE}")
    digest = compute_bundle_digest(collected)
    return SkillBundle(
        name=SKILL_NAME,
        version=__version__,
        files=collected,
        digest=digest,
    )


def _extract_frontmatter(text: str) -> tuple[dict[str, object], str]:
    """Parse leading YAML frontmatter from `SKILL.md` and return `(metadata, body)`."""
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        raise CLIError(f"{SKILL_ENTRY_FILE} is missing leading YAML frontmatter")
    end_idx: int | None = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() in {"---", "..."}:
            end_idx = idx
            break
    if end_idx is None:
        raise CLIError(f"{SKILL_ENTRY_FILE} has unterminated YAML frontmatter")
    raw_yaml = "".join(lines[1:end_idx])
    try:
        parsed = yaml.safe_load(raw_yaml)
    except yaml.YAMLError as exc:
        raise CLIError(f"{SKILL_ENTRY_FILE} has invalid YAML frontmatter: {exc}") from exc
    if not isinstance(parsed, dict):
        raise CLIError(f"{SKILL_ENTRY_FILE} frontmatter must be a YAML mapping")
    body = "".join(lines[end_idx + 1 :])
    return parsed, body


def _strip_fenced_code_blocks(markdown: str) -> str:
    """Remove fenced code blocks from *markdown* while preserving surrounding prose."""
    out: list[str] = []
    fence_char: str | None = None
    fence_len = 0
    for line in markdown.splitlines(keepends=True):
        if fence_char is None:
            match = _FENCE_RE.match(line)
            if match is not None:
                marker = match.group(1)
                fence_char = marker[0]
                fence_len = len(marker)
                continue
            out.append(line)
        else:
            stripped = line.lstrip(" ")
            if (
                stripped.startswith(fence_char * fence_len)
                and stripped.strip(fence_char + " \t\r\n") == ""
            ):
                fence_char = None
                fence_len = 0
    return "".join(out)


def _iter_relative_markdown_links(body: str) -> list[str]:
    """Return relative file link destinations referenced in *body* outside code blocks/spans."""
    prose = _strip_fenced_code_blocks(body)
    links: list[str] = []
    for match in _MARKDOWN_LINK_RE.finditer(prose):
        if match.group("ticks"):
            continue
        raw = match.group("destination")
        target = raw[1:-1] if raw.startswith("<") and raw.endswith(">") else raw
        if not target or target.startswith("#") or target.startswith("//"):
            continue
        if _SCHEME_RE.match(target):
            continue
        parts = urlsplit(target)
        path = unquote(parts.path)
        if not path:
            continue
        links.append(path)
    return links


def validate_skill_tree(directory: Path) -> dict[str, bytes]:
    """Validate a staged or installed skill directory as one logical bundle.

    Returns the mapping of logical skill content files (excluding `.metab-skill-manifest.json`).
    Verifies:
    - no symlinks anywhere under *directory*;
    - `SKILL.md` exists, decodes as UTF-8, and has valid frontmatter with `name == "metabrowser"`
      and a non-empty `description`;
    - every relative Markdown link in `SKILL.md` stays inside *directory* and exists;
    - `agents/openai.yaml` exists, parses as YAML, and declares `interface.display_name`
      and `interface.short_description`.
    """
    try:
        is_symlink = directory.is_symlink()
        is_dir = directory.is_dir()
    except OSError as exc:
        raise CLIError(f"could not inspect skill directory {directory}: {exc}") from exc
    if not is_dir or is_symlink:
        raise CLIError(f"skill path is not a regular directory: {directory}")

    def _on_walk_error(err: OSError) -> None:
        where = err.filename if err.filename else str(directory)
        raise CLIError(f"could not read skill directory {where}: {err}") from err

    collected: dict[str, bytes] = {}
    for root_str, dir_names, file_names in os.walk(
        directory, followlinks=False, onerror=_on_walk_error
    ):
        root_path = Path(root_str)
        dir_names.sort()
        file_names.sort()
        for name in dir_names:
            candidate = root_path / name
            if candidate.is_symlink():
                raise CLIError(f"skill bundle contains symbolic link: {candidate}")
        for name in file_names:
            if name == ".DS_Store":
                continue
            candidate = root_path / name
            if candidate.is_symlink():
                raise CLIError(f"skill bundle contains symbolic link: {candidate}")
            if not candidate.is_file():
                raise CLIError(f"skill bundle contains non-regular file: {candidate}")
            rel = candidate.relative_to(directory).as_posix()
            if rel == SKILL_MANIFEST_FILE:
                continue
            try:
                collected[rel] = candidate.read_bytes()
            except OSError as exc:
                raise CLIError(f"could not read skill file {candidate}: {exc}") from exc

    skill_md_path = directory / SKILL_ENTRY_FILE
    if SKILL_ENTRY_FILE not in collected or not skill_md_path.is_file():
        raise CLIError(f"skill bundle is missing {SKILL_ENTRY_FILE}: {directory}")
    try:
        skill_text = collected[SKILL_ENTRY_FILE].decode("utf-8")
    except UnicodeDecodeError as exc:
        raise CLIError(f"{SKILL_ENTRY_FILE} is not valid UTF-8: {exc}") from exc

    meta, body = _extract_frontmatter(skill_text)
    name_val = meta.get("name")
    desc_val = meta.get("description")
    if name_val != SKILL_NAME:
        raise CLIError(
            f"{SKILL_ENTRY_FILE} frontmatter name must be {SKILL_NAME!r}, found {name_val!r}"
        )
    if not isinstance(desc_val, str) or not desc_val.strip():
        raise CLIError(f"{SKILL_ENTRY_FILE} frontmatter must include a non-empty description")

    try:
        resolved_root = directory.resolve()
    except OSError as exc:
        raise CLIError(f"could not resolve skill directory {directory}: {exc}") from exc
    for rel_link in _iter_relative_markdown_links(body):
        if rel_link.startswith("/"):
            raise CLIError(f"{SKILL_ENTRY_FILE} contains absolute link outside bundle: {rel_link}")
        normalized = posixpath.normpath(rel_link)
        if normalized == ".." or normalized.startswith("../"):
            raise CLIError(f"{SKILL_ENTRY_FILE} contains link escaping skill bundle: {rel_link}")
        try:
            linked_path = (directory / normalized).resolve()
        except OSError as exc:
            raise CLIError(
                f"could not resolve link {rel_link!r} in {SKILL_ENTRY_FILE}: {exc}"
            ) from exc
        try:
            linked_path.relative_to(resolved_root)
        except ValueError as exc:
            raise CLIError(
                f"{SKILL_ENTRY_FILE} link escapes skill bundle directory: {rel_link}"
            ) from exc
        if not linked_path.exists():
            raise CLIError(f"{SKILL_ENTRY_FILE} references missing bundled file: {rel_link}")

    openai_path = directory / OPENAI_AGENT_FILE
    if OPENAI_AGENT_FILE not in collected or not openai_path.is_file():
        raise CLIError(f"skill bundle is missing {OPENAI_AGENT_FILE}: {directory}")
    try:
        openai_data = yaml.safe_load(collected[OPENAI_AGENT_FILE].decode("utf-8"))
    except (UnicodeDecodeError, yaml.YAMLError) as exc:
        raise CLIError(f"{OPENAI_AGENT_FILE} is not valid YAML: {exc}") from exc
    if not isinstance(openai_data, dict):
        raise CLIError(f"{OPENAI_AGENT_FILE} must be a YAML mapping")
    interface = openai_data.get("interface")
    if (
        not isinstance(interface, dict)
        or not isinstance(interface.get("display_name"), str)
        or not str(interface.get("display_name")).strip()
        or not isinstance(interface.get("short_description"), str)
        or not str(interface.get("short_description")).strip()
    ):
        raise CLIError(
            f"{OPENAI_AGENT_FILE} must define interface.display_name and "
            "interface.short_description"
        )

    return collected


def _has_same_name_skill_entry(target: Path) -> tuple[bool, str | None]:
    """Return `(True, None)` when *target* is a regular directory whose `SKILL.md` declares `metabrowser`."""
    try:
        if target.is_symlink():
            return False, "target is a symbolic link, not a managed skill directory"
        if not target.is_dir():
            return False, "target exists and is not a directory"
        skill_md = target / SKILL_ENTRY_FILE
        if skill_md.is_symlink() or not skill_md.is_file():
            return False, f"directory does not contain a regular {SKILL_ENTRY_FILE} file"
        text = skill_md.read_text(encoding="utf-8")
        meta, _ = _extract_frontmatter(text)
    except (OSError, UnicodeDecodeError, CLIError) as exc:
        return False, f"{SKILL_ENTRY_FILE} could not be verified as a {SKILL_NAME} skill ({exc})"
    if meta.get("name") != SKILL_NAME:
        return (
            False,
            f"{SKILL_ENTRY_FILE} declares skill name {meta.get('name')!r}, not {SKILL_NAME!r}",
        )
    return True, None


def _summarize_changes(
    *,
    edited: list[str],
    extra: list[str],
    missing: list[str],
    symlinks: list[str],
    extra_dirs: list[str],
) -> str:
    def _fmt(label: str, items: list[str]) -> str:
        shown = ", ".join(items[:_MAX_DETAIL_ITEMS])
        if len(items) > _MAX_DETAIL_ITEMS:
            shown += f", and {len(items) - _MAX_DETAIL_ITEMS} more"
        return f"{label} {shown}"

    parts: list[str] = []
    if edited:
        parts.append(_fmt("modified", edited))
    if extra:
        parts.append(_fmt("extra", extra))
    if missing:
        parts.append(_fmt("missing", missing))
    if symlinks:
        parts.append(_fmt("symlink", symlinks))
    if extra_dirs:
        parts.append(_fmt("extra directory", extra_dirs))
    return "local changes detected: " + "; ".join(parts)


def _audit_skill_directory(directory: Path) -> _DirectoryAudit:
    """Inspect an existing regular directory against `.metab-skill-manifest.json`."""
    same_name, same_name_reason = _has_same_name_skill_entry(directory)
    manifest_path = directory / SKILL_MANIFEST_FILE

    try:
        manifest_is_symlink = manifest_path.is_symlink()
        manifest_exists = manifest_path.exists()
    except OSError as exc:
        return _DirectoryAudit(
            kind="unmanaged",
            is_same_name_skill=same_name,
            detail=f"could not inspect {SKILL_MANIFEST_FILE}: {exc}",
        )

    if manifest_is_symlink:
        return _DirectoryAudit(
            kind="unmanaged",
            is_same_name_skill=same_name,
            detail=f"{SKILL_MANIFEST_FILE} is a symbolic link, not a managed receipt",
        )

    if not manifest_exists:
        if same_name:
            detail = f"missing {SKILL_MANIFEST_FILE}; directory was not installed by metab skill"
        else:
            detail = same_name_reason or "directory is not a managed metabrowser skill"
        return _DirectoryAudit(
            kind="unmanaged",
            is_same_name_skill=same_name,
            detail=detail,
        )

    if not manifest_path.is_file():
        return _DirectoryAudit(
            kind="unmanaged",
            is_same_name_skill=same_name,
            detail=f"{SKILL_MANIFEST_FILE} is not a regular file",
        )

    try:
        raw_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return _DirectoryAudit(
            kind="unmanaged",
            is_same_name_skill=same_name,
            detail=f"{SKILL_MANIFEST_FILE} could not be parsed: {exc}",
        )

    if not isinstance(raw_manifest, dict):
        return _DirectoryAudit(
            kind="unmanaged",
            is_same_name_skill=same_name,
            detail=f"{SKILL_MANIFEST_FILE} must be a JSON object",
        )

    schema_version = raw_manifest.get("schema_version")
    if isinstance(schema_version, int) and not isinstance(schema_version, bool):
        if schema_version > SKILL_MANIFEST_SCHEMA_VERSION:
            return _DirectoryAudit(
                kind="future_manifest",
                is_same_name_skill=same_name,
                detail=(
                    f"{SKILL_MANIFEST_FILE} uses newer schema_version {schema_version} "
                    f"(supported: {SKILL_MANIFEST_SCHEMA_VERSION}); upgrade metab"
                ),
            )
        if schema_version != SKILL_MANIFEST_SCHEMA_VERSION:
            return _DirectoryAudit(
                kind="unmanaged",
                is_same_name_skill=same_name,
                detail=f"{SKILL_MANIFEST_FILE} has unsupported schema_version {schema_version!r}",
            )
    else:
        return _DirectoryAudit(
            kind="unmanaged",
            is_same_name_skill=same_name,
            detail=f"{SKILL_MANIFEST_FILE} has invalid schema_version {schema_version!r}",
        )

    if raw_manifest.get("skill") != SKILL_NAME:
        return _DirectoryAudit(
            kind="unmanaged",
            is_same_name_skill=same_name,
            detail=(
                f"{SKILL_MANIFEST_FILE} declares skill {raw_manifest.get('skill')!r}, "
                f"not {SKILL_NAME!r}"
            ),
        )

    raw_files = raw_manifest.get("files")
    if not isinstance(raw_files, dict) or not raw_files:
        return _DirectoryAudit(
            kind="unmanaged",
            is_same_name_skill=same_name,
            detail=f"{SKILL_MANIFEST_FILE} has missing or invalid files map",
        )

    manifest_files: dict[str, str] = {}
    for key, val in raw_files.items():
        if (
            not isinstance(key, str)
            or not isinstance(val, str)
            or len(val) != 64
            or any(ch not in "0123456789abcdef" for ch in val)
        ):
            return _DirectoryAudit(
                kind="unmanaged",
                is_same_name_skill=same_name,
                detail=f"{SKILL_MANIFEST_FILE} has invalid entry for {key!r}",
            )
        try:
            _validate_bundle_rel_path(key)
        except CLIError:
            return _DirectoryAudit(
                kind="unmanaged",
                is_same_name_skill=same_name,
                detail=f"{SKILL_MANIFEST_FILE} has unsafe path {key!r}",
            )
        manifest_files[key] = val

    # Walk the entire directory to detect edited files, extra files, symlinks, or extra dirs.
    walk_error: list[OSError] = []

    def _on_walk_error(err: OSError) -> None:
        walk_error.append(err)

    disk_files: dict[str, bytes] = {}
    symlinks: list[str] = []
    disk_dirs: set[str] = set()
    read_error: str | None = None

    for root_str, dir_names, file_names in os.walk(
        directory, followlinks=False, onerror=_on_walk_error
    ):
        root_path = Path(root_str)
        dir_names.sort()
        file_names.sort()
        for name in list(dir_names):
            candidate = root_path / name
            rel = candidate.relative_to(directory).as_posix()
            if candidate.is_symlink():
                symlinks.append(rel)
                dir_names.remove(name)
            else:
                disk_dirs.add(rel)
        for name in file_names:
            if name == ".DS_Store":
                continue
            candidate = root_path / name
            rel = candidate.relative_to(directory).as_posix()
            if rel == SKILL_MANIFEST_FILE:
                continue
            if candidate.is_symlink():
                symlinks.append(rel)
                continue
            if not candidate.is_file():
                symlinks.append(rel)
                continue
            try:
                disk_files[rel] = candidate.read_bytes()
            except OSError as exc:
                read_error = f"could not read skill file {candidate}: {exc}"

    if walk_error:
        err = walk_error[0]
        where = err.filename if err.filename else str(directory)
        return _DirectoryAudit(
            kind="modified",
            is_same_name_skill=same_name,
            detail=f"could not read skill directory {where}: {err}",
        )
    if read_error is not None:
        return _DirectoryAudit(
            kind="modified",
            is_same_name_skill=same_name,
            detail=read_error,
        )

    expected_dirs: set[str] = set()
    for rel in manifest_files:
        for parent in PurePosixPath(rel).parents:
            parent_str = parent.as_posix()
            if parent_str != ".":
                expected_dirs.add(parent_str)

    extra = sorted(set(disk_files) - set(manifest_files))
    missing = sorted(set(manifest_files) - set(disk_files))
    edited = sorted(
        rel
        for rel in set(disk_files) & set(manifest_files)
        if hashlib.sha256(disk_files[rel]).hexdigest() != manifest_files[rel]
    )
    extra_dirs = sorted(disk_dirs - expected_dirs)

    if extra or missing or edited or symlinks or extra_dirs:
        return _DirectoryAudit(
            kind="modified",
            is_same_name_skill=same_name,
            files=disk_files,
            detail=_summarize_changes(
                edited=edited,
                extra=extra,
                missing=missing,
                symlinks=sorted(symlinks),
                extra_dirs=extra_dirs,
            ),
        )

    # Also confirm the intact manifest-matched files pass bundle structural validation.
    try:
        validated = validate_skill_tree(directory)
    except CLIError as exc:
        return _DirectoryAudit(
            kind="modified",
            is_same_name_skill=same_name,
            files=disk_files,
            detail=str(exc),
        )

    return _DirectoryAudit(
        kind="intact",
        is_same_name_skill=True,
        files=validated,
    )


def is_managed_skill_directory(target: Path) -> tuple[bool, str | None]:
    """Return `(True, None)` when *target* is an intact directory managed by `metab skill`."""
    try:
        if target.is_symlink():
            return False, "target is a symbolic link, not a managed skill directory"
        if not target.is_dir():
            return False, "target exists and is not a directory"
    except OSError as exc:
        return False, f"could not inspect {target}: {exc}"
    audit = _audit_skill_directory(target)
    if audit.kind == "intact":
        return True, None
    return False, audit.detail or "directory is not an intact managed metabrowser skill"


def _ensure_replaceable_target(target: Path, *, operation: str, force: bool) -> _DirectoryAudit:
    """Verify *target* may be replaced or uninstalled, enforcing manifest ownership and `--force`."""
    try:
        if target.is_symlink():
            raise CLIError(
                f"refusing to {operation} {target}: target is a symbolic link, not a managed "
                "skill directory; move or remove it manually if intended"
            )
        if not target.is_dir():
            raise CLIError(
                f"refusing to {operation} {target}: target exists and is not a directory; "
                "move or remove it manually if intended"
            )
    except OSError as exc:
        raise CLIError(f"could not inspect skill target {target}: {exc}") from exc

    audit = _audit_skill_directory(target)
    if audit.kind == "intact":
        return audit
    if audit.kind == "future_manifest":
        raise CLIError(f"refusing to {operation} {target}: {audit.detail}")
    if audit.kind == "modified":
        if force:
            return audit
        action_hint = "overwrite" if operation == "replace" else "remove"
        raise CLIError(
            f"refusing to {operation} {target}: {audit.detail}; move or back up local changes, "
            f"or pass --force to {action_hint}"
        )
    # audit.kind == "unmanaged"
    if audit.is_same_name_skill and force:
        return audit
    if audit.is_same_name_skill:
        action_hint = "replace" if operation == "replace" else "remove"
        raise CLIError(
            f"refusing to {operation} {target}: {audit.detail}; back up any local edits, "
            f"or pass --force to {action_hint} this {SKILL_NAME} skill directory"
        )
    raise CLIError(
        f"refusing to {operation} {target}: {audit.detail}; move or remove it manually if intended"
    )


def resolve_install_target(
    *,
    is_global: bool = False,
    is_project: bool = False,
    directory: Path | None = None,
    home: Path | None = None,
    cwd: Path | None = None,
) -> tuple[SkillScope, Path]:
    """Resolve `(scope, target_skill_dir)` from `--global`, `--project`, or `--dir`."""
    chosen = int(is_global) + int(is_project) + int(directory is not None)
    if chosen > 1:
        raise CLIError("choose at most one of --global, --project, or --dir")
    resolved_home = Path.home() if home is None else home
    resolved_cwd = Path.cwd() if cwd is None else cwd
    if directory is not None:
        base = directory.expanduser()
        if not base.is_absolute():
            base = resolved_cwd / base
        return "dir", base / SKILL_NAME
    if is_project:
        return "project", resolved_cwd / AGENTS_SKILLS_REL
    return "global", resolved_home / AGENTS_SKILLS_REL


def resolve_claude_target(
    scope: SkillScope,
    *,
    home: Path | None = None,
    cwd: Path | None = None,
) -> Path:
    """Resolve the companion `.claude/skills/metabrowser` path for `--global` or `--project`."""
    resolved_home = Path.home() if home is None else home
    resolved_cwd = Path.cwd() if cwd is None else cwd
    if scope == "global":
        return resolved_home / CLAUDE_SKILLS_REL
    if scope == "project":
        return resolved_cwd / CLAUDE_SKILLS_REL
    raise CLIError("--claude cannot be combined with --dir; use --global or --project")


def _shares_physical_entry(primary_target: Path, claude_path: Path) -> bool:
    """Return True when *claude_path* and *primary_target* resolve to the same parent dir and name.

    This detects setups where `~/.claude/skills` (or `~/.claude`) is symlinked to
    `~/.agents/skills` (or `~/.agents`), while staying False when only the companion leaf
    `~/.claude/skills/metabrowser` is a symlink pointing to `~/.agents/skills/metabrowser`.
    """
    if claude_path.name != primary_target.name:
        return False
    try:
        return claude_path.parent.resolve() == primary_target.parent.resolve()
    except OSError:
        return False


def _stage_bundle(parent: Path, bundle: SkillBundle, target_name: str) -> Path:
    """Write *bundle* and its ownership receipt into a sibling staging directory and validate it."""
    for rel_path in sorted(bundle.files):
        _validate_bundle_rel_path(rel_path)

    try:
        staging = Path(tempfile.mkdtemp(prefix=f".{target_name}.stage-", dir=parent))
    except OSError as exc:
        raise CLIError(f"could not create staging directory in {parent}: {exc}") from exc

    try:
        os.chmod(staging, 0o755)
        staging_root = staging.resolve()
        for rel_path in sorted(bundle.files):
            dest = staging / rel_path
            try:
                dest.resolve().relative_to(staging_root)
            except ValueError as exc:
                raise CLIError(
                    f"skill bundle path escapes staging directory: {rel_path!r}"
                ) from exc
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(bundle.files[rel_path])
            os.chmod(dest, 0o644)
        manifest_dest = staging / SKILL_MANIFEST_FILE
        manifest_dest.write_bytes(_build_manifest_bytes(bundle))
        os.chmod(manifest_dest, 0o644)
        validate_skill_tree(staging)
    except OSError as exc:
        shutil.rmtree(staging, ignore_errors=True)
        raise CLIError(f"could not stage skill bundle in {parent}: {exc}") from exc
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    return staging


def _publish_directory_atomically(
    bundle: SkillBundle,
    target: Path,
    *,
    force: bool = False,
    rename_fn: Callable[[Path, Path], None] = os.rename,
) -> InstallAction:
    """Install or update *bundle* at *target* using atomic sibling-directory replacement.

    1. Verify ownership and local-modification safety if *target* exists; return
       `"unchanged"` if intact and byte-identical to *bundle*.
    2. Stage and validate the complete new bundle and its ownership manifest in a sibling dir.
    3. Rename existing *target* to a sibling rollback path, rename staged dir into *target*,
       validate *target*, and only then delete the rollback directory.
    4. On any error after moving *target*, restore the rollback path and remove temp paths.
    """
    try:
        existed = target.exists() or target.is_symlink()
    except OSError as exc:
        raise CLIError(f"could not inspect skill target {target}: {exc}") from exc
    if existed:
        audit = _ensure_replaceable_target(target, operation="replace", force=force)
        if (
            audit.kind == "intact"
            and audit.files is not None
            and compute_bundle_digest(audit.files) == bundle.digest
        ):
            return "unchanged"

    parent = target.parent
    try:
        parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise CLIError(f"could not create skill parent directory {parent}: {exc}") from exc

    staging = _stage_bundle(parent, bundle, target.name)
    rollback: Path | None = None
    moved_existing = False
    published = False
    try:
        if existed:
            rollback = parent / f".{target.name}.rollback-{uuid.uuid4().hex}"
            rename_fn(target, rollback)
            moved_existing = True

        rename_fn(staging, target)
        published = True

        validate_skill_tree(target)
    except Exception as exc:
        if published and target.exists():
            broken = parent / f".{target.name}.broken-{uuid.uuid4().hex}"
            try:
                os.rename(target, broken)
            except OSError:
                shutil.rmtree(target, ignore_errors=True)
            else:
                shutil.rmtree(broken, ignore_errors=True)
        if moved_existing and rollback is not None and rollback.exists() and not target.exists():
            try:
                os.rename(rollback, target)
            except OSError as restore_exc:
                raise CLIError(
                    f"failed to publish skill to {target} ({exc}) and failed to restore "
                    f"rollback from {rollback}: {restore_exc}"
                ) from exc
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
        if isinstance(exc, CLIError):
            raise
        raise CLIError(f"failed to publish skill to {target}: {exc}") from exc

    if rollback is not None and rollback.exists():
        shutil.rmtree(rollback, ignore_errors=True)
    return "updated" if existed else "installed"


def _compute_claude_link_target(primary_target: Path, claude_path: Path) -> str:
    """Compute a relative link target from *claude_path*'s real parent to *primary_target*."""
    resolved_primary = primary_target.resolve()
    resolved_parent = claude_path.parent.resolve()
    try:
        rel = os.path.relpath(resolved_primary, start=resolved_parent)
    except ValueError:
        return str(resolved_primary)
    if (resolved_parent / rel).resolve() == resolved_primary:
        return rel
    return str(resolved_primary)


def _is_managed_claude_symlink(claude_path: Path, primary_target: Path) -> bool:
    try:
        if not claude_path.is_symlink():
            return False
        raw = os.readlink(claude_path)
        resolved_primary = primary_target.resolve()
        resolved_parent = claude_path.parent.resolve()
        resolved_link = (resolved_parent / raw).resolve()
    except OSError:
        return False
    return resolved_link == resolved_primary


def _preflight_claude_target(
    primary_target: Path, claude_path: Path, *, force: bool = False
) -> None:
    """Verify *claude_path* ownership before modifying *primary_target*."""
    if _shares_physical_entry(primary_target, claude_path):
        return
    try:
        is_symlink = claude_path.is_symlink()
        exists = claude_path.exists()
    except OSError as exc:
        raise CLIError(f"could not inspect Claude skill target {claude_path}: {exc}") from exc
    if is_symlink:
        if not _is_managed_claude_symlink(claude_path, primary_target):
            try:
                raw = os.readlink(claude_path)
            except OSError:
                raw = "<unreadable>"
            raise CLIError(
                f"refusing to replace symbolic link {claude_path}: "
                f"points to {raw!r}, not {primary_target}"
            )
    elif exists:
        _ensure_replaceable_target(claude_path, operation="replace", force=force)


def _install_claude_target(
    bundle: SkillBundle,
    primary_target: Path,
    claude_path: Path,
    *,
    force: bool = False,
    symlink_fn: Callable[[str | Path, Path], None] = _default_symlink,
) -> ClaudeTargetResult:
    """Create or update `.claude/skills/metabrowser` as a symlink (falling back to atomic copy)."""
    _preflight_claude_target(primary_target, claude_path, force=force)

    try:
        is_symlink = claude_path.is_symlink()
        exists = claude_path.exists()
    except OSError as exc:
        raise CLIError(f"could not inspect Claude skill target {claude_path}: {exc}") from exc

    if is_symlink:
        try:
            raw_existing = os.readlink(claude_path)
            if exists and claude_path.resolve() == primary_target.resolve():
                return ClaudeTargetResult(
                    path=claude_path,
                    action="unchanged",
                    mode="symlink",
                    target=raw_existing,
                )
        except OSError as exc:
            raise CLIError(f"could not read symbolic link {claude_path}: {exc}") from exc

        # Broken or differently formatted link pointing at our target: replace atomically.
        try:
            claude_path.parent.mkdir(parents=True, exist_ok=True)
            link_target = _compute_claude_link_target(primary_target, claude_path)
        except OSError as exc:
            raise CLIError(
                f"could not prepare Claude skill directory {claude_path.parent}: {exc}"
            ) from exc
        tmp_link = claude_path.parent / f".{claude_path.name}.link-{uuid.uuid4().hex}"
        try:
            symlink_fn(link_target, tmp_link)
        except (OSError, NotImplementedError):
            if tmp_link.is_symlink() or tmp_link.exists():
                tmp_link.unlink(missing_ok=True)
            try:
                claude_path.unlink(missing_ok=True)
            except OSError as exc:
                raise CLIError(f"failed to replace symbolic link {claude_path}: {exc}") from exc
            _publish_directory_atomically(bundle, claude_path, force=force)
            return ClaudeTargetResult(path=claude_path, action="updated", mode="copy")
        try:
            os.replace(tmp_link, claude_path)
        except OSError as exc:
            tmp_link.unlink(missing_ok=True)
            raise CLIError(f"failed to link {claude_path}: {exc}") from exc
        return ClaudeTargetResult(
            path=claude_path,
            action="updated",
            mode="symlink",
            target=link_target,
        )

    if exists:
        try:
            claude_path.parent.mkdir(parents=True, exist_ok=True)
            link_target = _compute_claude_link_target(primary_target, claude_path)
        except OSError as exc:
            raise CLIError(
                f"could not prepare Claude skill directory {claude_path.parent}: {exc}"
            ) from exc
        tmp_link = claude_path.parent / f".{claude_path.name}.link-{uuid.uuid4().hex}"
        try:
            symlink_fn(link_target, tmp_link)
        except (OSError, NotImplementedError):
            if tmp_link.is_symlink() or tmp_link.exists():
                tmp_link.unlink(missing_ok=True)
            action = _publish_directory_atomically(bundle, claude_path, force=force)
            return ClaudeTargetResult(path=claude_path, action=action, mode="copy")
        rollback = claude_path.parent / f".{claude_path.name}.rollback-{uuid.uuid4().hex}"
        try:
            os.rename(claude_path, rollback)
            os.rename(tmp_link, claude_path)
        except OSError as exc:
            if rollback.exists() and not claude_path.exists():
                with contextlib.suppress(OSError):
                    os.rename(rollback, claude_path)
            tmp_link.unlink(missing_ok=True)
            raise CLIError(f"failed to link {claude_path}: {exc}") from exc
        shutil.rmtree(rollback, ignore_errors=True)
        return ClaudeTargetResult(
            path=claude_path,
            action="updated",
            mode="symlink",
            target=link_target,
        )

    try:
        claude_path.parent.mkdir(parents=True, exist_ok=True)
        link_target = _compute_claude_link_target(primary_target, claude_path)
    except OSError as exc:
        raise CLIError(
            f"could not create Claude skill parent directory {claude_path.parent}: {exc}"
        ) from exc
    tmp_link = claude_path.parent / f".{claude_path.name}.link-{uuid.uuid4().hex}"
    try:
        symlink_fn(link_target, tmp_link)
    except (OSError, NotImplementedError):
        if tmp_link.is_symlink() or tmp_link.exists():
            tmp_link.unlink(missing_ok=True)
        action = _publish_directory_atomically(bundle, claude_path, force=force)
        return ClaudeTargetResult(path=claude_path, action=action, mode="copy")
    try:
        os.rename(tmp_link, claude_path)
    except OSError as exc:
        tmp_link.unlink(missing_ok=True)
        raise CLIError(f"failed to link {claude_path}: {exc}") from exc
    return ClaudeTargetResult(
        path=claude_path,
        action="installed",
        mode="symlink",
        target=link_target,
    )


def install_skill(
    *,
    is_global: bool = False,
    is_project: bool = False,
    directory: Path | None = None,
    claude: bool = False,
    force: bool = False,
    home: Path | None = None,
    cwd: Path | None = None,
    bundle: SkillBundle | None = None,
    rename_fn: Callable[[Path, Path], None] = os.rename,
    symlink_fn: Callable[[str | Path, Path], None] = _default_symlink,
) -> InstallResult:
    """Install or update the bundled `metabrowser` agent skill atomically."""
    scope, target = resolve_install_target(
        is_global=is_global,
        is_project=is_project,
        directory=directory,
        home=home,
        cwd=cwd,
    )
    claude_path = resolve_claude_target(scope, home=home, cwd=cwd) if claude else None
    active_bundle = read_skill_bundle() if bundle is None else bundle

    shared_claude = claude_path is not None and _shares_physical_entry(target, claude_path)

    # Preflight the companion Claude target before mutating the primary skill directory.
    if claude_path is not None and not shared_claude:
        _preflight_claude_target(target, claude_path, force=force)

    action = _publish_directory_atomically(active_bundle, target, force=force, rename_fn=rename_fn)
    claude_result: ClaudeTargetResult | None = None
    if claude_path is not None:
        if shared_claude:
            claude_result = ClaudeTargetResult(
                path=claude_path,
                action=action,
                mode="shared",
                target=str(target),
            )
        else:
            claude_result = _install_claude_target(
                active_bundle,
                target,
                claude_path,
                force=force,
                symlink_fn=symlink_fn,
            )

    return InstallResult(
        skill=active_bundle.name,
        version=active_bundle.version,
        scope=scope,
        path=target,
        action=action,
        digest=active_bundle.digest,
        files=active_bundle.file_names,
        claude=claude_result,
    )


def _same_resolved_path(first: Path, second: Path) -> bool:
    try:
        return first.resolve() == second.resolve()
    except OSError:
        return first == second


def _path_present(path: Path) -> bool:
    try:
        return path.exists() or path.is_symlink()
    except OSError:
        return True


def _inspect_directory_report(
    scope: LocationScope,
    path: Path,
    directory: Path,
    *,
    bundled_digest: str,
    is_symlink: bool = False,
    symlink_target: str | None = None,
) -> SkillLocationReport:
    audit = _audit_skill_directory(directory)
    if audit.kind == "intact" and audit.files is not None:
        digest = compute_bundle_digest(audit.files)
        status: LocationStatus = "current" if digest == bundled_digest else "outdated"
        return SkillLocationReport(
            scope=scope,
            path=path,
            status=status,
            installed_digest=digest,
            is_symlink=is_symlink,
            symlink_target=symlink_target,
        )
    if audit.kind == "modified":
        installed_digest = compute_bundle_digest(audit.files) if audit.files is not None else None
        return SkillLocationReport(
            scope=scope,
            path=path,
            status="modified",
            installed_digest=installed_digest,
            is_symlink=is_symlink,
            symlink_target=symlink_target,
            detail=audit.detail,
        )
    return SkillLocationReport(
        scope=scope,
        path=path,
        status="unmanaged",
        is_symlink=is_symlink,
        symlink_target=symlink_target,
        detail=audit.detail,
    )


def _inspect_location(
    scope: LocationScope,
    path: Path,
    *,
    bundled_digest: str,
    expected_symlink_target: Path | None = None,
) -> SkillLocationReport:
    try:
        is_symlink = path.is_symlink()
        exists = path.exists()
    except OSError as exc:
        return SkillLocationReport(
            scope=scope,
            path=path,
            status="unmanaged",
            detail=f"could not inspect skill location: {exc}",
        )

    raw_link: str | None = None
    if is_symlink:
        try:
            raw_link = os.readlink(path)
        except OSError:
            raw_link = None

    if not exists and not is_symlink:
        return SkillLocationReport(
            scope=scope,
            path=path,
            status="not_installed",
        )

    if is_symlink:
        if expected_symlink_target is None:
            return SkillLocationReport(
                scope=scope,
                path=path,
                status="unmanaged",
                is_symlink=True,
                symlink_target=raw_link,
                detail="target is a symbolic link, not a managed skill directory",
            )
        if not _is_managed_claude_symlink(path, expected_symlink_target):
            return SkillLocationReport(
                scope=scope,
                path=path,
                status="unmanaged",
                is_symlink=True,
                symlink_target=raw_link,
                detail="symbolic link points outside the managed .agents/skills/metabrowser path",
            )
        if not exists:
            return SkillLocationReport(
                scope=scope,
                path=path,
                status="outdated",
                is_symlink=True,
                symlink_target=raw_link,
                detail="symbolic link target does not exist",
            )
        try:
            target_dir = path.resolve()
        except OSError as exc:
            return SkillLocationReport(
                scope=scope,
                path=path,
                status="unmanaged",
                is_symlink=True,
                symlink_target=raw_link,
                detail=f"could not resolve symbolic link: {exc}",
            )
        if not target_dir.is_dir():
            return SkillLocationReport(
                scope=scope,
                path=path,
                status="unmanaged",
                is_symlink=True,
                symlink_target=raw_link,
                detail="symbolic link target is not a directory",
            )
        return _inspect_directory_report(
            scope,
            path,
            target_dir,
            bundled_digest=bundled_digest,
            is_symlink=True,
            symlink_target=raw_link,
        )

    if not path.is_dir():
        return SkillLocationReport(
            scope=scope,
            path=path,
            status="unmanaged",
            detail="target exists and is not a directory",
        )
    return _inspect_directory_report(scope, path, path, bundled_digest=bundled_digest)


def skill_status(
    *,
    home: Path | None = None,
    cwd: Path | None = None,
    bundle: SkillBundle | None = None,
) -> SkillStatusReport:
    """Inspect bundled skill metadata and global/project (and present `.claude`) installations."""
    active_bundle = read_skill_bundle() if bundle is None else bundle
    resolved_home = Path.home() if home is None else home
    resolved_cwd = Path.cwd() if cwd is None else cwd

    global_path = resolved_home / AGENTS_SKILLS_REL
    project_path = resolved_cwd / AGENTS_SKILLS_REL
    claude_global_path = resolved_home / CLAUDE_SKILLS_REL
    claude_project_path = resolved_cwd / CLAUDE_SKILLS_REL

    same_primary = _same_resolved_path(global_path, project_path)

    locations: list[SkillLocationReport] = [
        _inspect_location("global", global_path, bundled_digest=active_bundle.digest),
    ]
    if not same_primary:
        locations.append(
            _inspect_location("project", project_path, bundled_digest=active_bundle.digest)
        )
    if not _shares_physical_entry(global_path, claude_global_path) and _path_present(
        claude_global_path
    ):
        locations.append(
            _inspect_location(
                "claude_global",
                claude_global_path,
                bundled_digest=active_bundle.digest,
                expected_symlink_target=global_path,
            )
        )
    if (
        not same_primary
        and not _shares_physical_entry(project_path, claude_project_path)
        and not _same_resolved_path(claude_global_path, claude_project_path)
        and _path_present(claude_project_path)
    ):
        locations.append(
            _inspect_location(
                "claude_project",
                claude_project_path,
                bundled_digest=active_bundle.digest,
                expected_symlink_target=project_path,
            )
        )

    return SkillStatusReport(
        skill=active_bundle.name,
        version=active_bundle.version,
        bundled_digest=active_bundle.digest,
        bundled_files=active_bundle.file_names,
        locations=tuple(locations),
    )


def uninstall_skill(
    *,
    is_global: bool = False,
    is_project: bool = False,
    directory: Path | None = None,
    claude: bool = False,
    force: bool = False,
    home: Path | None = None,
    cwd: Path | None = None,
) -> UninstallResult:
    """Safely remove only the managed `metabrowser` skill directory (and optional `.claude` link)."""
    scope, target = resolve_install_target(
        is_global=is_global,
        is_project=is_project,
        directory=directory,
        home=home,
        cwd=cwd,
    )
    claude_path = resolve_claude_target(scope, home=home, cwd=cwd) if claude else None
    shared_claude = claude_path is not None and _shares_physical_entry(target, claude_path)

    # Validate ownership and modification safety of all targets before removing anything.
    try:
        target_present = target.exists() or target.is_symlink()
    except OSError as exc:
        raise CLIError(f"could not inspect skill target {target}: {exc}") from exc
    if target_present:
        _ensure_replaceable_target(target, operation="uninstall", force=force)

    claude_present = False
    claude_is_link = False
    if claude_path is not None and not shared_claude:
        try:
            claude_present = claude_path.exists() or claude_path.is_symlink()
            is_link = claude_path.is_symlink()
        except OSError as exc:
            raise CLIError(f"could not inspect Claude skill target {claude_path}: {exc}") from exc
        if claude_present:
            if is_link:
                if not _is_managed_claude_symlink(claude_path, target):
                    try:
                        raw = os.readlink(claude_path)
                    except OSError:
                        raw = "<unreadable>"
                    raise CLIError(
                        f"refusing to uninstall symbolic link {claude_path}: "
                        f"points to {raw!r}, not {target}"
                    )
                claude_is_link = True
            else:
                _ensure_replaceable_target(claude_path, operation="uninstall", force=force)

    claude_result: ClaudeTargetResult | None = None
    if claude_path is not None and not shared_claude:
        if claude_present:
            try:
                if claude_is_link:
                    claude_path.unlink()
                else:
                    shutil.rmtree(claude_path)
            except OSError as exc:
                raise CLIError(f"failed to remove Claude skill at {claude_path}: {exc}") from exc
            claude_result = ClaudeTargetResult(path=claude_path, action="uninstalled")
        else:
            claude_result = ClaudeTargetResult(path=claude_path, action="not_installed")

    if target_present:
        try:
            shutil.rmtree(target)
        except OSError as exc:
            raise CLIError(f"failed to remove skill at {target}: {exc}") from exc
        action: UninstallAction = "uninstalled"
    else:
        action = "not_installed"

    if claude_path is not None and shared_claude:
        claude_result = ClaudeTargetResult(path=claude_path, action=action, mode="shared")

    return UninstallResult(
        skill=SKILL_NAME,
        scope=scope,
        path=target,
        action=action,
        claude=claude_result,
    )


def show_skill_markdown(bundle: SkillBundle | None = None) -> tuple[SkillBundle, str]:
    """Return `(bundle, skill_md_text)` for `metab skill show`."""
    active_bundle = read_skill_bundle() if bundle is None else bundle
    try:
        text = active_bundle.files[SKILL_ENTRY_FILE].decode("utf-8")
    except (KeyError, UnicodeDecodeError) as exc:
        raise CLIError(f"bundled {SKILL_ENTRY_FILE} could not be read: {exc}") from exc
    return active_bundle, text


__all__ = [
    "AGENTS_SKILLS_REL",
    "CLAUDE_RELATIVE_LINK_TARGET",
    "CLAUDE_SKILLS_REL",
    "OPENAI_AGENT_FILE",
    "SKILL_ENTRY_FILE",
    "SKILL_MANIFEST_FILE",
    "SKILL_MANIFEST_SCHEMA_VERSION",
    "SKILL_NAME",
    "ClaudeLinkMode",
    "ClaudeTargetResult",
    "InstallAction",
    "InstallResult",
    "LocationScope",
    "LocationStatus",
    "SkillBundle",
    "SkillLocationReport",
    "SkillScope",
    "SkillStatusReport",
    "UninstallAction",
    "UninstallResult",
    "bundled_skill_root",
    "compute_bundle_digest",
    "install_skill",
    "is_managed_skill_directory",
    "read_skill_bundle",
    "resolve_claude_target",
    "resolve_install_target",
    "show_skill_markdown",
    "skill_status",
    "uninstall_skill",
    "validate_skill_tree",
]
