"""``config.yml``, the user-owned configuration: its name and the bound on its size.

The full reader in ``cache/layout.py`` validates the record through its contract
(``ApplicationConfig`` in ``cache/records.py``). ``configured_value`` reads a bounded
leaf for :mod:`metabrowser.open_in` and :mod:`metabrowser.user_settings`, without
loading the cache package, which a folder's server and a client mode never import
beyond its route table
(``tests/test_plugin_public_api.py``). ``cache/paths.py`` names them with the rest of the
layout. The file lives in ``configuration_directory()`` (``metabrowser.home``).
"""

from __future__ import annotations

import math
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, cast

from metabrowser.errors import CLIError
from metabrowser.invisible_chars import display_segment

CONFIG_RECORD: Final = "config.yml"
CONFIG_FORMAT: Final = "f01"
CONFIG_CONTRACT_ID: Final = "metabrowser.config:ApplicationConfig/v1"
CONFIG_METADATA: Final = {
    "contract": CONFIG_CONTRACT_ID,
    "envelope": "config",
    "status": "permissive",
}
# Every /api/cache/layout request reads and validates the whole config on a shared
# thread, so this bound is a claim about that cost. Measured on macOS arm64 and Python
# 3.14 by filling config.yml to each candidate bound and timing the route, five rounds
# each, on a machine also running unrelated work; maxima ran about 20% above the medians
# below:
#
# - Unknown settings, the most expensive shape: 25 ms at 4 KiB, 87 ms at 16 KiB, 181 ms
#   at 32 KiB, 341 ms at 64 KiB, and 1.33 s at 256 KiB. Cost is linear in the file, about
#   5 ms per KiB, almost all of it portable YAML parsing.
# - Upgrade entries: 22 ms, 70 ms, 136 ms, 274 ms, and 1.06 s at those sizes.
# - Deeply nested flow sequences are refused by the parser at about 220 ms whatever the
#   bound is, so no bound governs that shape.
#
# 16 KiB puts the worst shape beside what an ordinary cache page costs, which the
# measurements above DEFAULT_PAGE_LIMIT in cache/projection.py record. It holds about 300
# upgrade entries beside the 179-byte config this release writes, far more than a home
# accumulates, and no released Metabrowser has written a larger one. `metab --present`
# reads its one setting, `open_in`, within the same bound (`metabrowser.open_in`).
CONFIG_MAX_BYTES: Final = 16 * 1024

CONTRIBUTOR_ALIASES_SETTING: Final = "contributor_aliases"
# Bound total configured alias mappings across ``global`` and all ``repos`` entries;
# comfortably fits inside ``CONFIG_MAX_BYTES`` (16 KiB) while bounding validation and
# per-request hashing cost.
CONTRIBUTOR_ALIASES_MAX_ENTRIES: Final = 256
# Portable patterns shared verbatim with ``cache/records.py`` and the compiled
# ``application-config-v1.schema.yaml`` contract so both config readers agree on every
# valid and invalid input.
CONTRIBUTOR_ALIAS_EMAIL_PATTERN: Final = r'^ *[^\x00-\x20\x7f@<>"]+@[^\x00-\x20\x7f@<>"]+ *$'
CONTRIBUTOR_ALIAS_LOGIN_PATTERN: Final = (
    r"^[A-Za-z0-9](?:[A-Za-z0-9_-]{0,93}\[bot\]|[A-Za-z0-9_-]{0,98})?$"
)
CONTRIBUTOR_ALIAS_REPO_PATTERN: Final = r"^[A-Za-z0-9][A-Za-z0-9_-]{0,38}/[A-Za-z0-9._-]{1,100}$"

_CONTRIBUTOR_ALIAS_EMAIL_RE: Final = re.compile(CONTRIBUTOR_ALIAS_EMAIL_PATTERN)
_CONTRIBUTOR_ALIAS_LOGIN_RE: Final = re.compile(CONTRIBUTOR_ALIAS_LOGIN_PATTERN)
_CONTRIBUTOR_ALIAS_REPO_RE: Final = re.compile(CONTRIBUTOR_ALIAS_REPO_PATTERN)
_CONTRIBUTOR_ALIASES_KEYS: Final = frozenset({"global", "repos"})
_SHA256_HEX_RE: Final = re.compile(r"\A[0-9a-f]{64}\Z")


# Bounds shared with softschema's portable YAML subset (softschema._portable). Any
# document outside this verified subset falls back to softschema.validate.parse_yaml_text,
# so the fast path can never accept what the full reader rejects or disagree on a value.
_PORTABLE_MAX_SAFE_INTEGER: Final = 9_007_199_254_740_991
_PORTABLE_MAX_DEPTH: Final = 64
# Half of YAML's 1,024-UTF-16-unit implicit-key limit: every code point is at most two
# UTF-16 code units, so <= 512 code points can never exceed the limit.
_PORTABLE_MAX_KEY_CODE_POINTS: Final = 512
# Any 53-bit decimal, octal, or hexadecimal integer fits well within 64 characters; longer
# integer spellings (including inputs near CPython's int_max_str_digits cap) fall back.
_PORTABLE_MAX_INT_CHARS: Final = 64
_FALLBACK: Final[object] = object()

# Rejects everything softschema._portable._NON_PORTABLE_CHARACTER rejects, plus raw tabs
# and embedded BOMs (where libyaml and pure ruamel diverge).
_FAST_REJECT_CHAR: Final = re.compile(
    "[^\n\r\x20-\x7e\xa0-\u2027\u202a-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]|\r(?!\n)|\ufeff"
)
_DIRECTIVE_LINE: Final = re.compile(r"(?:\A|[\r\n])%")
_DOCUMENT_END: Final = re.compile(r"\.\.\.(?=[ \r\n]|\Z)(?<![^\r\n]\.\.\.)")
_FLOW_VALUE_COLON: Final = re.compile(r":(?<=[ \r\n\"']:)(?![ \r\n])")
_SURROGATE_RE: Final = re.compile("[\ud800-\udfff]")
_NUMBER_START: Final = frozenset("-+.0123456789")
# Mirrors softschema._portable._RUAMEL_NUMBER and _CORE_NUMBER so any plain scalar one
# YAML engine reads as a number and the other as a string falls back to softschema.
_RUAMEL_NUMBER: Final = re.compile(
    r"""
     [-+]?[0-9][0-9_]*\.[0-9_]*(?:[eE][-+]?[0-9]+)?
    |[-+]?[0-9][0-9_]*[eE][-+]?[0-9]+
    |[-+]?\.[0-9_]+(?:[eE][-+][0-9]+)?
    |[-+]?\.(?:inf|Inf|INF)
    |\.(?:nan|NaN|NAN)
    |[-+]?0b[0-1_]+
    |[-+]?0o?[0-7_]+
    |[-+][0-9_]+
    |[0-9][0-9_]*
    |[-+]?0x[0-9a-fA-F_]+
    """,
    re.X,
)
_CORE_NUMBER: Final = re.compile(
    r"""
     [-+]?(?:\.[0-9]+|[0-9]+(?:\.[0-9]*)?)(?:[eE][-+]?[0-9]+)?
    |[-+]?\.(?:inf|Inf|INF)
    |\.(?:nan|NaN|NAN)
    |0o[0-7]+
    |0x[0-9a-fA-F]+
    """,
    re.X,
)
_DECIMAL_INT: Final = re.compile(r"[-+]?[0-9]+")
_NEGATIVE_ZERO_INT: Final = re.compile(r"-0+")
_OCTAL_INT: Final = re.compile(r"0o[0-7]+")
_HEX_INT: Final = re.compile(r"0x[0-9a-fA-F]+")
_NULL_LITERALS: Final = frozenset(("", "null", "Null", "NULL", "~"))
_TRUE_LITERALS: Final = frozenset(("true", "True", "TRUE"))
_FALSE_LITERALS: Final = frozenset(("false", "False", "FALSE"))


@dataclass(slots=True)
class _ParseFrame:
    container: dict[str, Any] | list[Any]
    is_map: bool
    flow: bool
    start_line: int
    start_col: int
    pending_key: str | None = None


def _resolve_portable_plain_scalar(raw: str) -> object:
    """Resolve a plain scalar under YAML 1.2 core + softschema portability rules.

    Returns :data:`_FALLBACK` when *raw* is outside the portable value domain or would be
    rejected by softschema, letting ``parse_yaml_text`` report the canonical error.
    """
    if raw == "<<":
        return _FALLBACK
    if raw in _NULL_LITERALS:
        return None
    if raw in _TRUE_LITERALS:
        return True
    if raw in _FALSE_LITERALS:
        return False
    if raw[0] in _NUMBER_START:
        is_core = _CORE_NUMBER.fullmatch(raw) is not None
        is_ruamel = _RUAMEL_NUMBER.fullmatch(raw) is not None
        if is_core != is_ruamel:
            return _FALLBACK
        if is_core:
            if _DECIMAL_INT.fullmatch(raw) is not None:
                if (
                    _NEGATIVE_ZERO_INT.fullmatch(raw) is not None
                    or len(raw) > _PORTABLE_MAX_INT_CHARS
                ):
                    return _FALLBACK
                number = int(raw, 10)
                return _FALLBACK if abs(number) > _PORTABLE_MAX_SAFE_INTEGER else number
            if _OCTAL_INT.fullmatch(raw) is not None:
                if len(raw) > _PORTABLE_MAX_INT_CHARS:
                    return _FALLBACK
                number = int(raw[2:], 8)
                return _FALLBACK if number > _PORTABLE_MAX_SAFE_INTEGER else number
            if _HEX_INT.fullmatch(raw) is not None:
                if len(raw) > _PORTABLE_MAX_INT_CHARS:
                    return _FALLBACK
                number = int(raw[2:], 16)
                return _FALLBACK if number > _PORTABLE_MAX_SAFE_INTEGER else number
            try:
                floating = float(raw)
            except ValueError:
                return _FALLBACK
            if not math.isfinite(floating) or floating.hex() == "-0x0.0p+0":
                return _FALLBACK
            return floating
    return raw


def _parse_portable_yaml_fast(text: str, loader: Any) -> object:
    """Decode a verified portable YAML mapping via PyYAML's event stream, else ``_FALLBACK``.

    Uses PyYAML's C event parser (already imported for key-presence detection) with
    YAML 1.2 core scalar resolution rather than PyYAML's YAML 1.1 constructor. Any feature
    outside the strictly verified subset (directives, anchors/aliases, explicit tags,
    tabs, block or multi-line scalars, multi-line flow collections, duplicate or
    non-string keys, merge keys, non-portable numbers, glued comments, or errors) returns
    :data:`_FALLBACK` so the caller delegates to ``softschema.validate.parse_yaml_text``.
    """
    import yaml

    if not text:
        return _FALLBACK
    if _FAST_REJECT_CHAR.search(text) is not None:
        return _FALLBACK
    if "%" in text and _DIRECTIVE_LINE.search(text) is not None:
        return _FALLBACK
    if "..." in text and _DOCUMENT_END.search(text) is not None:
        return _FALLBACK
    if _FLOW_VALUE_COLON.search(text) is not None:
        return _FALLBACK
    if not text.endswith("\n"):
        text += "\n"

    text_lines: list[str] | None = None
    has_hash = "#" in text

    def get_lines() -> list[str]:
        nonlocal text_lines
        if text_lines is None:
            text_lines = text.split("\n")
        return text_lines

    doc_count = 0
    root: object = _FALLBACK
    stack: list[_ParseFrame] = []
    flow_depth = 0

    def attach(value: object) -> None:
        nonlocal root
        if not stack:
            root = value
            return
        parent = stack[-1]
        if parent.is_map:
            assert parent.pending_key is not None
            cast(dict[str, Any], parent.container)[parent.pending_key] = value
            parent.pending_key = None
        else:
            cast(list[Any], parent.container).append(value)

    try:
        for event in yaml.parse(text, Loader=loader):
            if isinstance(event, (yaml.StreamStartEvent, yaml.StreamEndEvent)):
                continue
            if isinstance(event, yaml.DocumentStartEvent):
                doc_count += 1
                if (
                    doc_count > 1
                    or event.explicit
                    or event.version is not None
                    or event.tags is not None
                ):
                    return _FALLBACK
                continue
            if isinstance(event, yaml.DocumentEndEvent):
                if event.explicit:
                    return _FALLBACK
                continue
            if isinstance(event, yaml.AliasEvent):
                return _FALLBACK
            if (
                getattr(event, "anchor", None) is not None
                or getattr(event, "tag", None) is not None
            ):
                return _FALLBACK

            if isinstance(event, yaml.MappingStartEvent):
                if stack and stack[-1].is_map and stack[-1].pending_key is None:
                    return _FALLBACK
                if len(stack) + 1 > _PORTABLE_MAX_DEPTH:
                    return _FALLBACK
                is_flow = bool(event.flow_style)
                start = event.start_mark
                if is_flow:
                    if get_lines()[start.line][start.column : start.column + 1] != "{":
                        return _FALLBACK
                    flow_depth += 1
                mapping: dict[str, Any] = {}
                attach(mapping)
                stack.append(_ParseFrame(mapping, True, is_flow, start.line, start.column))
                continue

            if isinstance(event, yaml.SequenceStartEvent):
                if not stack:
                    return _FALLBACK
                if stack[-1].is_map and stack[-1].pending_key is None:
                    return _FALLBACK
                if len(stack) + 1 > _PORTABLE_MAX_DEPTH:
                    return _FALLBACK
                is_flow = bool(event.flow_style)
                start = event.start_mark
                if is_flow:
                    if get_lines()[start.line][start.column : start.column + 1] != "[":
                        return _FALLBACK
                    flow_depth += 1
                sequence: list[Any] = []
                attach(sequence)
                stack.append(_ParseFrame(sequence, False, is_flow, start.line, start.column))
                continue

            if isinstance(event, (yaml.MappingEndEvent, yaml.SequenceEndEvent)):
                if not stack:
                    return _FALLBACK
                frame = stack.pop()
                if frame.is_map and frame.pending_key is not None:
                    return _FALLBACK
                if frame.flow:
                    flow_depth -= 1
                    end = event.end_mark
                    if end.line != frame.start_line:
                        return _FALLBACK
                    if has_hash:
                        line = get_lines()[end.line]
                        if line[end.column : end.column + 1] == "#":
                            return _FALLBACK
                        if flow_depth == 0 and "#" in line[frame.start_col : end.column]:
                            return _FALLBACK
                continue

            if isinstance(event, yaml.ScalarEvent):
                if not stack:
                    return _FALLBACK
                style = event.style or ""
                if style in ("|", ">"):
                    return _FALLBACK
                start, end = event.start_mark, event.end_mark
                if start.line != end.line:
                    return _FALLBACK
                parent = stack[-1]
                expecting_key = parent.is_map and parent.pending_key is None
                if flow_depth > 0:
                    if not style and (
                        event.value == ""
                        or event.value == "-"
                        or event.value.endswith(":")
                        or (parent.is_map and event.value.startswith(":"))
                    ):
                        return _FALLBACK
                    line = get_lines()[start.line]
                    if start.column > 0 and line[start.column - 1] == "?":
                        return _FALLBACK
                if expecting_key:
                    if event.value == "<<":
                        return _FALLBACK
                    line = get_lines()[start.line]
                    rest = line[end.column :].lstrip(" ")
                    if not rest.startswith(":") or rest[1:2] not in ("", " ", "\r"):
                        return _FALLBACK
                    colon_col = len(line) - len(rest)
                    if colon_col - start.column > _PORTABLE_MAX_KEY_CODE_POINTS:
                        return _FALLBACK
                if style in ('"', "'"):
                    if _SURROGATE_RE.search(event.value) is not None:
                        return _FALLBACK
                    if has_hash and get_lines()[end.line][end.column : end.column + 1] == "#":
                        return _FALLBACK
                    decoded: object = event.value
                else:
                    decoded = _resolve_portable_plain_scalar(event.value)
                    if decoded is _FALLBACK:
                        return _FALLBACK
                if expecting_key:
                    if type(decoded) is not str:
                        return _FALLBACK
                    if decoded in cast(dict[str, Any], parent.container):
                        return _FALLBACK
                    parent.pending_key = decoded
                else:
                    attach(decoded)
                continue

            return _FALLBACK
    except (yaml.YAMLError, RecursionError):
        return _FALLBACK

    if doc_count != 1 or stack or not isinstance(root, dict):
        return _FALLBACK
    return root


class ConfigSettingError(CLIError):
    """A user-owned config setting cannot be read safely."""


class ConfigStorageError(ConfigSettingError):
    """Operator storage is unavailable or unsafe; no setting value was read."""


def configuration_values(document: object) -> dict[str, Any]:
    """Validate the shared config envelope, leaving field validation to each consumer."""
    if not isinstance(document, dict) or set(document) != {"softschema", "config"}:
        raise ValueError("config.yml must contain only its softschema header and a config mapping")
    typed = cast(dict[str, Any], document)
    if typed["softschema"] != CONFIG_METADATA:
        raise ValueError(
            f"config.yml must declare contract {CONFIG_CONTRACT_ID}, envelope config, and "
            "status permissive, and must not name a schema"
        )
    if not isinstance(typed["config"], dict):
        raise ValueError("config.yml config must be a mapping")
    return cast(dict[str, Any], typed["config"])


def configured_value(
    setting: str,
    fix: str,
    otherwise: str,
    directory: Path | None,
    *,
    portable: bool = False,
    redact_parse_error: bool = False,
) -> tuple[Path, object]:
    """``config.yml``'s path and the value of *setting* in its ``config`` mapping.

    *directory* is the configuration directory, ``configuration_directory()`` when
    ``None``. No directory, no file, and a file without the setting all give ``None`` for
    the value. Raises :class:`ConfigSettingError` when the file cannot be read or is not YAML
    with a ``config`` mapping: one about the file ends with *fix*, and one about where
    it is kept with the sentence *otherwise*. Storage failures raise the narrower
    :class:`ConfigStorageError`, so an optional runtime setting can use its default
    while explicit settings inspection still reports the remedy. With *portable*,
    shared entries are refused without reading or repairing them, only key presence is
    checked cheaply, and a present key is decoded under portable YAML 1.2 rules (via the
    already-imported PyYAML event parser for the verified portable subset, falling back
    to ``softschema.validate.parse_yaml_text`` for anything outside it) with its envelope
    validated before any value is returned.
    """

    # Imported here: only a setting that neither the flag nor the environment gives reads
    # the file, and the owner-only helpers are nothing else in `--present` needs.
    import yaml

    from metabrowser.home import (
        PrivateFileTooLargeError,
        PrivateStorageError,
        StorageDirectoryError,
        configuration_directory,
        read_private_file_bounded,
    )

    try:
        home = directory if directory is not None else configuration_directory()
    except StorageDirectoryError as exc:
        raise ConfigStorageError(f"{exc} {otherwise}") from exc
    path = home / CONFIG_RECORD
    try:
        payload = read_private_file_bounded(
            home, CONFIG_RECORD, max_bytes=CONFIG_MAX_BYTES, shared="refuse" if portable else "keep"
        )
    except FileNotFoundError:
        return path, None
    except PrivateFileTooLargeError as exc:
        raise ConfigSettingError(
            f"{display_segment(os.fsencode(path))} is larger than {CONFIG_MAX_BYTES} bytes, so it is not read; {fix}"
        ) from exc
    except PrivateStorageError as exc:
        raise ConfigStorageError(f"{exc} {otherwise}") from exc
    except OSError as exc:
        why = exc.strerror or "it cannot be read"
        raise ConfigStorageError(
            f"{display_segment(os.fsencode(path))} cannot be read ({why}); {fix}"
        ) from exc
    loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
    document: object = None
    try:
        if portable:
            # Compose nodes for presence alone: quoted/escaped string keys are decoded,
            # duplicate config mappings remain visible, and no numeric value is built.
            node = yaml.compose(payload, Loader=loader)
            if not isinstance(node, yaml.MappingNode):
                raise ValueError("the document is not a mapping")
            configs = [
                value
                for key, value in node.value
                if isinstance(key, yaml.ScalarNode) and key.value == "config"
            ]
            if not configs or any(not isinstance(value, yaml.MappingNode) for value in configs):
                raise ValueError("there is no config mapping")
            present = any(
                isinstance(key, yaml.ScalarNode) and key.value == setting
                for values in configs
                if isinstance(values, yaml.MappingNode)
                for key, _value in values.value
            )
            if not present:
                # No value from this pass can select a budget. An absent key follows
                # the code default and keeps unrelated preferences off the portable
                # parser import path. Scan all config mappings so a duplicate cannot
                # hide an override from the portable decoder's ambiguity check.
                return path, None
        else:
            document = yaml.load(payload, Loader=loader)
    except Exception as exc:
        # Preserve the delivery reader's behavior for parser failures, including deeply
        # nested documents. This pass only tests key presence for portable settings.
        raise ConfigSettingError(
            f"{display_segment(os.fsencode(path))} is not YAML; {fix}"
        ) from exc
    if not portable:
        values = (
            cast(dict[object, object], document).get("config")
            if isinstance(document, dict)
            else None
        )
        if not isinstance(values, dict):
            raise ConfigSettingError(
                f"{display_segment(os.fsencode(path))} has no config mapping; {fix}"
            )
        typed_values = cast(dict[object, object], values)
        if "format" in typed_values and typed_values["format"] != CONFIG_FORMAT:
            raise ConfigSettingError(
                f"{display_segment(os.fsencode(path))} has an unsupported configuration format; "
                "upgrade Metabrowser or repair its config format"
            )
        return path, typed_values.get(setting)

    # Decode a present override under portable YAML 1.2 rules without importing
    # softschema for standard configs. Measured on macOS arm64 / Python 3.14 (2026-12-06,
    # 5 fresh subprocesses each): default_inventory_config() inside server lifespan dropped
    # from 273.6 ms median (softschema loaded) to 30.8 ms median (softschema unloaded), and
    # cold inventory_max_files() dropped from 788.5 ms to 327.5 ms (~0.8 ms in-process).
    # Any construct outside the verified subset falls back to softschema.validate so
    # portable-YAML rejections and error messages stay exact.
    try:
        text = payload.decode("utf-8").removeprefix("\ufeff")
        document = _parse_portable_yaml_fast(text, loader)
        if document is _FALLBACK:
            from softschema.validate import parse_yaml_text

            document = parse_yaml_text(text)
    except (UnicodeDecodeError, ValueError, RecursionError) as exc:
        if redact_parse_error:
            raise ConfigSettingError(
                f"{display_segment(os.fsencode(path))} is not portable YAML; {fix}"
            ) from exc
        raise ConfigSettingError(f"{display_segment(os.fsencode(path))}: {exc}; {fix}") from exc
    try:
        typed_values = configuration_values(document)
    except ValueError as exc:
        raise ConfigSettingError(f"{display_segment(os.fsencode(path))}: {exc}; {fix}") from exc
    if typed_values.get("format") != CONFIG_FORMAT:
        raise ConfigSettingError(
            f"{display_segment(os.fsencode(path))} has an unsupported configuration format; "
            "upgrade Metabrowser or repair its config format"
        )
    return path, typed_values.get(setting)


@dataclass(frozen=True, slots=True)
class HashedContributorAliases:
    """Validated ``contributor_aliases`` stored exclusively as SHA-256 email hashes.

    Raw personal emails are normalized via ``.strip().lower()`` and hashed immediately on
    parse, so this object never retains plaintext email addresses in memory, reprs, logs,
    caches, or HTTP wire payloads.
    """

    global_by_hash: Mapping[str, str]
    repos_by_hash: Mapping[str, Mapping[str, str]]


@dataclass(frozen=True, slots=True)
class ResolvedContributorAliases:
    """Effective hashed aliases for one repository (``repo > global``) plus ETag digest."""

    by_email_hash: Mapping[str, str]
    by_git_id: Mapping[str, str]
    digest: str
    repo_email_hashes: frozenset[str] = frozenset()


EMPTY_CONTRIBUTOR_ALIASES: Final = ResolvedContributorAliases(
    by_email_hash={},
    by_git_id={},
    digest="",
)


def hash_contributor_email(email: object) -> str:
    """Return the SHA-256 hex digest of ``email.strip().lower()``, or ``""`` when empty."""
    if not isinstance(email, str):
        return ""
    cleaned = email.strip().lower()
    if not cleaned:
        return ""
    import hashlib

    return hashlib.sha256(cleaned.encode("utf-8")).hexdigest()


def git_id_for_email_hash(email_digest: str) -> str | None:
    """Derive ``git:<12-hex>`` from a 64-hex SHA-256 email digest."""
    if not _SHA256_HEX_RE.fullmatch(email_digest):
        return None
    return f"git:{email_digest[:12]}"


def _validate_alias_mapping(raw: object, *, label: str) -> tuple[dict[str, str], int]:
    """Validate one ``{email: github_login}`` mapping and hash every email immediately.

    Error messages intentionally never echo raw email addresses.
    """
    if not isinstance(raw, dict):
        raise ValueError(f"{label} must be a mapping of email addresses to GitHub logins")
    hashed: dict[str, str] = {}
    for raw_email, raw_login in cast(dict[object, object], raw).items():
        if (
            type(raw_email) is not str
            or not 3 <= len(raw_email) <= 254
            or _CONTRIBUTOR_ALIAS_EMAIL_RE.fullmatch(raw_email) is None
        ):
            raise ValueError(f"{label} contains an invalid email address key")
        if (
            type(raw_login) is not str
            or not 1 <= len(raw_login) <= 100
            or _CONTRIBUTOR_ALIAS_LOGIN_RE.fullmatch(raw_login) is None
        ):
            raise ValueError(f"{label} contains an invalid GitHub login value")
        email_hash = hash_contributor_email(raw_email)
        if not email_hash:
            raise ValueError(f"{label} contains an invalid email address key")
        if email_hash in hashed:
            raise ValueError(f"{label} contains duplicate case-insensitive email entries")
        hashed[email_hash] = raw_login
    return hashed, len(hashed)


def parse_contributor_aliases(raw: object) -> HashedContributorAliases:
    """Validate a raw ``contributor_aliases`` mapping and hash all emails immediately.

    Accepts ``None`` (empty aliases) or a mapping with optional ``global`` and ``repos``
    keys. Enforces strict format validation, case-insensitive uniqueness, and
    :data:`CONTRIBUTOR_ALIASES_MAX_ENTRIES` without retaining or echoing raw email text.
    """
    from types import MappingProxyType

    if raw is None:
        return HashedContributorAliases(
            global_by_hash=MappingProxyType({}),
            repos_by_hash=MappingProxyType({}),
        )
    if not isinstance(raw, dict):
        raise ValueError("contributor_aliases must be a mapping")
    typed_raw = cast(dict[object, object], raw)
    for key in typed_raw:
        if type(key) is not str or key not in _CONTRIBUTOR_ALIASES_KEYS:
            raise ValueError('contributor_aliases accepts only "global" and "repos"')

    total_entries = 0
    raw_global = typed_raw.get("global")
    if raw_global is None:
        global_hashed: dict[str, str] = {}
    else:
        global_hashed, count = _validate_alias_mapping(
            raw_global, label="contributor_aliases.global"
        )
        total_entries += count
        if total_entries > CONTRIBUTOR_ALIASES_MAX_ENTRIES:
            raise ValueError(
                f"contributor_aliases may define at most {CONTRIBUTOR_ALIASES_MAX_ENTRIES} entries"
            )

    raw_repos = typed_raw.get("repos")
    repos_hashed: dict[str, Mapping[str, str]] = {}
    if raw_repos is not None:
        if not isinstance(raw_repos, dict):
            raise ValueError("contributor_aliases.repos must be a mapping of owner/repo keys")
        for raw_repo, raw_entries in cast(dict[object, object], raw_repos).items():
            if (
                type(raw_repo) is not str
                or not 3 <= len(raw_repo) <= 140
                or _CONTRIBUTOR_ALIAS_REPO_RE.fullmatch(raw_repo) is None
            ):
                raise ValueError('contributor_aliases.repos keys must use "owner/repo" syntax')
            _owner, _sep, repo_name = raw_repo.partition("/")
            if repo_name in (".", ".."):
                raise ValueError('contributor_aliases.repos keys must use "owner/repo" syntax')
            normalized_repo = raw_repo.lower()
            if normalized_repo in repos_hashed:
                raise ValueError(
                    "contributor_aliases.repos contains duplicate case-insensitive repository keys"
                )
            repo_map, count = _validate_alias_mapping(
                raw_entries, label="contributor_aliases.repos.<repo>"
            )
            total_entries += count
            if total_entries > CONTRIBUTOR_ALIASES_MAX_ENTRIES:
                raise ValueError(
                    f"contributor_aliases may define at most {CONTRIBUTOR_ALIASES_MAX_ENTRIES} entries"
                )
            repos_hashed[normalized_repo] = MappingProxyType(dict(sorted(repo_map.items())))

    return HashedContributorAliases(
        global_by_hash=MappingProxyType(dict(sorted(global_hashed.items()))),
        repos_by_hash=MappingProxyType(dict(sorted(repos_hashed.items()))),
    )


def resolve_contributor_aliases(
    aliases: HashedContributorAliases | None,
    *,
    repo: str | None = None,
) -> ResolvedContributorAliases:
    """Resolve effective ``{email_hash -> login}`` and ``{git_id -> login}`` with ``repo > global`` precedence.

    Returns :data:`EMPTY_CONTRIBUTOR_ALIASES` (with empty ``digest``) when no aliases apply
    so callers without configured aliases keep identical revisions and ETags.
    """
    if aliases is None:
        return EMPTY_CONTRIBUTOR_ALIASES
    merged_hash: dict[str, str] = dict(aliases.global_by_hash)
    merged_git_id: dict[str, str] = {}
    for email_hash, login in sorted(aliases.global_by_hash.items()):
        git_id = git_id_for_email_hash(email_hash)
        if git_id is not None:
            merged_git_id[git_id] = login

    repo_overrides: Mapping[str, str] | None = None
    if isinstance(repo, str):
        normalized_repo = repo.strip().lower()
        if normalized_repo:
            repo_overrides = aliases.repos_by_hash.get(normalized_repo)
    if repo_overrides:
        for email_hash, login in sorted(repo_overrides.items()):
            merged_hash[email_hash] = login
            git_id = git_id_for_email_hash(email_hash)
            if git_id is not None:
                merged_git_id[git_id] = login

    if not merged_hash:
        return EMPTY_CONTRIBUTOR_ALIASES

    import hashlib
    import json
    from types import MappingProxyType

    sorted_hash = dict(sorted(merged_hash.items()))
    sorted_git_id = dict(sorted(merged_git_id.items()))
    canonical = json.dumps(
        [[h, login] for h, login in sorted_hash.items()],
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    digest = hashlib.sha256(canonical).hexdigest()
    repo_hashes = frozenset(repo_overrides.keys()) if repo_overrides else frozenset()
    return ResolvedContributorAliases(
        by_email_hash=MappingProxyType(sorted_hash),
        by_git_id=MappingProxyType(sorted_git_id),
        digest=digest,
        repo_email_hashes=repo_hashes,
    )


def configured_contributor_aliases(
    repo: str | None = None,
    *,
    directory: Path | None = None,
) -> ResolvedContributorAliases:
    """Read, validate, and hash ``contributor_aliases`` from ``config.yml`` for *repo*.

    Uses the bounded portable YAML reader without importing SoftSchema or the cache
    package, never creates or modifies files, and never retains raw email addresses.
    """
    path, raw = configured_value(
        CONTRIBUTOR_ALIASES_SETTING,
        f"fix {CONTRIBUTOR_ALIASES_SETTING} there",
        "Check your configuration directory.",
        directory,
        portable=True,
        redact_parse_error=True,
    )
    if raw is None:
        return EMPTY_CONTRIBUTOR_ALIASES
    try:
        hashed = parse_contributor_aliases(raw)
    except ValueError as exc:
        raise ConfigSettingError(
            f"{display_segment(os.fsencode(path))}: {exc}; fix {CONTRIBUTOR_ALIASES_SETTING} there"
        ) from exc
    return resolve_contributor_aliases(hashed, repo=repo)


__all__ = [
    "CONFIG_CONTRACT_ID",
    "CONFIG_FORMAT",
    "CONFIG_METADATA",
    "CONTRIBUTOR_ALIASES_MAX_ENTRIES",
    "CONTRIBUTOR_ALIASES_SETTING",
    "CONTRIBUTOR_ALIAS_EMAIL_PATTERN",
    "CONTRIBUTOR_ALIAS_LOGIN_PATTERN",
    "CONTRIBUTOR_ALIAS_REPO_PATTERN",
    "EMPTY_CONTRIBUTOR_ALIASES",
    "HashedContributorAliases",
    "ResolvedContributorAliases",
    "configuration_values",
    "CONFIG_MAX_BYTES",
    "CONFIG_RECORD",
    "ConfigSettingError",
    "ConfigStorageError",
    "configured_contributor_aliases",
    "configured_value",
    "git_id_for_email_hash",
    "hash_contributor_email",
    "parse_contributor_aliases",
    "resolve_contributor_aliases",
]
