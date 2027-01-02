"""Streaming ``fdu.graph/1`` and ``fdu.graph/2`` JSONL ingestion, edge resolution, and analytics.

Ingests ``fdu --extract=graph --format=jsonl`` records line by line without retaining raw
JSONL in memory, resolves written ``imports``, ``inherits``, and ``implements`` targets
across Python, JavaScript/JSX, TypeScript/TSX, Rust, Lean 4, and C/C++ into file-level
internal dependency edges, runs iterative Tarjan strongly connected component analysis,
computes bounded upstream blast radius and downstream reachability, and builds bounded
per-file symbol arrays and fixed-bucket symbol-DNA barcodes for Code Analysis views.
"""

from __future__ import annotations

import json
import posixpath
import re
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Final, Literal

type GraphLanguage = Literal[
    "python",
    "javascript",
    "jsx",
    "typescript",
    "tsx",
    "rust",
    "lean",
    "c",
    "cpp",
]
type GraphRegion = Literal["entry", "nucleus", "cycle", "bedrock", "halo"]
type BowtieShell = Literal["nucleus", "west", "east", "tendril", "satellite"]
type FileRole = Literal[
    "authored-source",
    "test",
    "doc",
    "config-ci",
    "fixture",
    "generated-harness",
]
type AnnotationPosture = Literal[
    "boundary-friction",
    "possible-accidental",
    "essential-core",
    "clean-piercing",
    "transitional-overlap",
    "verification-gap",
    "structural-note",
]
type AnnotationScope = Literal["file", "cluster", "seam"]

SUPPORTED_GRAPH_SCHEMAS: Final[tuple[str, ...]] = ("fdu.graph/1", "fdu.graph/2")

GRAPH_LANGUAGES: Final[tuple[GraphLanguage, ...]] = (
    "python",
    "javascript",
    "jsx",
    "typescript",
    "tsx",
    "rust",
    "lean",
    "c",
    "cpp",
)

GRAPH_LANGUAGE_ALIASES: Final[dict[str, GraphLanguage]] = {
    "python": "python",
    "py": "python",
    "javascript": "javascript",
    "js": "javascript",
    "jsx": "jsx",
    "typescript": "typescript",
    "ts": "typescript",
    "tsx": "tsx",
    "rust": "rust",
    "rs": "rust",
    "lean": "lean",
    "lean4": "lean",
    "c": "c",
    "cpp": "cpp",
    "c++": "cpp",
    "cxx": "cpp",
    "cc": "cpp",
}

GRAPH_EXTENSIONS: Final[dict[str, GraphLanguage]] = {
    ".py": "python",
    ".pyi": "python",
    ".js": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".jsx": "jsx",
    ".ts": "typescript",
    ".mts": "typescript",
    ".cts": "typescript",
    ".tsx": "tsx",
    ".rs": "rust",
    ".lean": "lean",
    ".c": "c",
    ".h": "c",
    ".cc": "cpp",
    ".cpp": "cpp",
    ".cxx": "cpp",
    ".c++": "cpp",
    ".hh": "cpp",
    ".hpp": "cpp",
    ".hxx": "cpp",
    ".h++": "cpp",
    ".ipp": "cpp",
    ".tpp": "cpp",
    ".ixx": "cpp",
    ".cppm": "cpp",
}

# Measured 2026-12-30 on src/metabrowser (741 files, 33.8k entities, 13.7k relations,
# 23.0 MiB JSONL, 167 ms). Capping the HTTP projection at 500 files (max 2,000) and
# 80 symbols/file keeps payloads compact (~180–350 KiB) and Canvas2D layouts legible.
DEFAULT_MAX_GRAPH_FILES: Final[int] = 500
MAX_GRAPH_FILES: Final[int] = 2000
DEFAULT_MAX_SYMBOLS_PER_FILE: Final[int] = 80
MAX_SYMBOLS_PER_FILE: Final[int] = 250
MAX_EXTERNAL_DEPS: Final[int] = 40
MAX_CYCLES: Final[int] = 40
BARCODE_BUCKETS: Final[int] = 32
BLAST_RADIUS_MAX_HOPS: Final[int] = 12
MAX_DEPTH_BINS: Final[int] = 24
MAX_DEPTH_SERIES: Final[int] = 8
MAX_AUDIT_ITEMS: Final[int] = 12
MAX_ANNOTATIONS: Final[int] = 16
MONOLITH_MIN_PHYSICAL_LINES: Final[int] = 1000
TANGLE_HOTSPOT_MIN_LINES: Final[int] = 300
ISOLATED_HEAVYWEIGHT_MIN_LINES: Final[int] = 400

_LANGUAGE_TO_FAMILY: Final[dict[str, str]] = {
    "python": "python",
    "javascript": "javascript",
    "jsx": "javascript",
    "typescript": "typescript",
    "tsx": "typescript",
    "rust": "rust",
    "lean": "lean",
    "c": "c-cpp",
    "cpp": "c-cpp",
}

_POSTURE_RANK: Final[dict[str, int]] = {
    "boundary-friction": 0,
    "possible-accidental": 1,
    "essential-core": 2,
    "clean-piercing": 3,
    "transitional-overlap": 4,
    "verification-gap": 5,
    "structural-note": 6,
}

_CONTAINING_ROOT_DIRS: Final[frozenset[str]] = frozenset(
    {"src", "packages", "apps", "crates", "libs", "plugins", "services", "modules", "python"}
)
_TEST_DIR_SEGMENTS: Final[frozenset[str]] = frozenset(
    {"tests", "test", "__tests__", "spec", "specs", "e2e"}
)
_FIXTURE_DIR_SEGMENTS: Final[frozenset[str]] = frozenset(
    {"fixtures", "testdata", "test_data", "golden", "snapshots", "__snapshots__"}
)
_HARNESS_DIR_SEGMENTS: Final[frozenset[str]] = frozenset(
    {".agents", ".claude", ".codex", ".cursor", ".gemini", "dist", "build", "vendor"}
)
_CONFIG_DIR_SEGMENTS: Final[frozenset[str]] = frozenset({".github", ".gitlab", ".circleci"})
_CONFIG_FILENAMES: Final[frozenset[str]] = frozenset(
    {
        "makefile",
        "dockerfile",
        "justfile",
        "pyproject.toml",
        "package.json",
        "package-lock.json",
        "tsconfig.json",
        "biome.json",
        "cargo.toml",
        "cargo.lock",
        "uv.lock",
        "manifest.toml",
        "lefthook.yml",
        "license",
    }
)
_DOC_EXTENSIONS: Final[frozenset[str]] = frozenset({".md", ".mdx", ".rst", ".txt", ".adoc"})
_CONFIG_EXTENSIONS: Final[frozenset[str]] = frozenset({".toml", ".yaml", ".yml", ".ini", ".cfg"})
_WRAPPER_RE: Final[re.Pattern[str]] = re.compile(r"\.d\.(?:ts|mts|cts)$", re.IGNORECASE)

# Symbol-DNA barcode bucket codes (priority order when multiple symbols share a bucket):
#   0 = empty, 1 = class/struct/interface/trait/enum, 2 = function,
#   3 = method/constructor, 4 = constant/field/variable, 5 = type_alias/other
_BARCODE_KIND_CODE: Final[dict[str, int]] = {
    "class": 1,
    "interface": 1,
    "struct": 1,
    "trait": 1,
    "enum": 1,
    "union": 1,
    "namespace": 1,
    "module": 1,
    "function": 2,
    "macro": 2,
    "theorem": 2,
    "lemma": 2,
    "def": 2,
    "method": 3,
    "constructor": 3,
    "constant": 4,
    "variable": 4,
    "field": 4,
    "property": 4,
    "type_alias": 5,
    "type": 5,
}
_BARCODE_PRIORITY: Final[dict[int, int]] = {0: 0, 4: 1, 5: 2, 3: 3, 2: 4, 1: 5}
_TYPE_ENTITY_KINDS: Final[frozenset[str]] = frozenset(
    {"class", "interface", "struct", "trait", "enum", "union"}
)
_TEST_FILE_SUFFIXES: Final[tuple[str, ...]] = (
    "_test.py",
    "_test.rs",
    "_test.c",
    "_test.cc",
    "_test.cpp",
    "_test.cxx",
    "_test.h",
    "_test.hpp",
    "_test.hxx",
    "_test.hh",
    "_unittest.c",
    "_unittest.cc",
    "_unittest.cpp",
    "_unittest.cxx",
)
_C_CPP_INCLUDE_ROOTS: Final[tuple[str, ...]] = ("include", "src", "inc", "lib")
_C_CPP_HEADER_EXTENSIONS: Final[tuple[str, ...]] = (
    ".h",
    ".hh",
    ".hpp",
    ".hxx",
    ".h++",
    ".ipp",
    ".tpp",
    ".inl",
    ".c",
    ".cc",
    ".cpp",
    ".cxx",
    ".c++",
)
_CPP_MODULE_EXTENSIONS: Final[tuple[str, ...]] = (".ixx", ".cppm")

_JS_EXTENSIONS: Final[tuple[str, ...]] = (
    ".ts",
    ".tsx",
    ".js",
    ".jsx",
    ".mjs",
    ".cjs",
    ".mts",
    ".cts",
)
_JS_TS_SWAP: Final[dict[str, tuple[str, ...]]] = {
    ".js": (".ts", ".tsx", ".jsx", ".js"),
    ".mjs": (".mts", ".mjs"),
    ".cjs": (".cts", ".cjs"),
    ".jsx": (".tsx", ".jsx"),
}
_COMMON_SOURCE_PREFIXES: Final[tuple[str, ...]] = ("src/", "lib/", "python/")


class UnsupportedGraphSchemaError(ValueError):
    """Raised when an ``fdu --extract=graph`` stream names an unsupported schema."""


@dataclass(slots=True)
class FileMetricsHint:
    """Optional SLOC/size/age hints supplied from ``fdu.report/14`` for one file."""

    code_lines: int | None = None
    comment_lines: int | None = None
    blank_lines: int | None = None
    physical_lines: int | None = None
    bytes: int = 0
    allocated: int = 0
    file_type: str | None = None
    time_s: float | None = None
    age_s: float | None = None


@dataclass(slots=True)
class _RawSymbol:
    name: str
    kind: str
    start_line: int
    end_line: int
    modifiers: tuple[str, ...]


@dataclass(slots=True)
class _RawFile:
    path: str
    language: str | None = None
    language_from_fdu: bool = False
    bytes: int = 0
    allocated: int = 0
    embedded_metrics: FileMetricsHint | None = None
    symbol_count: int = 0
    max_line: int = 0
    symbols: list[_RawSymbol] = field(default_factory=list)
    type_symbol_names: set[str] = field(default_factory=set)
    barcode_spans: list[tuple[int, int, int]] = field(default_factory=list)


def language_for_path(path: str) -> GraphLanguage | None:
    """Return the ``fdu.graph/1`` language for *path* by extension, or ``None``."""
    dot = path.rfind(".")
    if dot < 0:
        return None
    slash = path.rfind("/")
    if dot < slash:
        return None
    return GRAPH_EXTENSIONS.get(path[dot:].lower())


def family_for_graph_language(language: str | None) -> str:
    """Return the canonical Metabrowser file-type family ID for a graph dialect."""
    if not language:
        return "other"
    return _LANGUAGE_TO_FAMILY.get(language.lower(), language.lower())


def classify_file_role(rel_path: str) -> FileRole:
    """Classify a repo-relative path into a coarse structural role."""
    clean = rel_path.replace("\\", "/").lstrip("/")
    parts = [p for p in clean.split("/") if p]
    if not parts:
        return "authored-source"
    low_parts = [p.lower() for p in parts]
    base = low_parts[-1]
    dir_parts = low_parts[:-1]

    if any(seg in _HARNESS_DIR_SEGMENTS for seg in dir_parts) or base.endswith(
        (".min.js", ".min.css")
    ):
        return "generated-harness"
    if any(seg in _FIXTURE_DIR_SEGMENTS for seg in dir_parts):
        return "fixture"
    if (
        any(seg in _TEST_DIR_SEGMENTS for seg in dir_parts)
        or base.startswith("test_")
        or ".test." in base
        or ".spec." in base
        or base.endswith(_TEST_FILE_SUFFIXES)
    ):
        return "test"
    if (
        any(seg in _CONFIG_DIR_SEGMENTS for seg in dir_parts)
        or base in _CONFIG_FILENAMES
        or base.startswith(".")
        or any(base.endswith(ext) for ext in _CONFIG_EXTENSIONS)
    ):
        return "config-ci"
    if any(base.endswith(ext) for ext in _DOC_EXTENSIONS) or (
        len(dir_parts) >= 1 and dir_parts[0] == "docs"
    ):
        return "doc"
    return "authored-source"


def classify_module_group(rel_path: str) -> str:
    """Assign a stable top-level module/folder group label for rivers and coloring."""
    clean = rel_path.replace("\\", "/").lstrip("/")
    parts = [p for p in clean.split("/") if p]
    if len(parts) <= 1:
        return "root"
    first = parts[0]
    if first in _CONTAINING_ROOT_DIRS and len(parts) >= 3:
        return f"{first}/{parts[1]}"
    return first


def is_wrapper_file(
    rel_path: str,
    physical_lines: int | None,
    *,
    role: FileRole = "authored-source",
    size_bytes: int = 0,
) -> bool:
    """Identify thin authored declaration/shim/barrel wrapper modules.

    Never classifies generated/vendored bundles (such as single-line minified ``.mjs``
    chunks) or large declaration suites as thin wrappers.
    """
    if role != "authored-source":
        return False
    base = posixpath.basename(rel_path).lower()
    lines = physical_lines or 0
    if _WRAPPER_RE.search(base):
        return lines <= 200
    if base == "__init__.py" and lines <= 5:
        return True
    if base.startswith("index.") and lines <= 35 and (size_bytes == 0 or size_bytes <= 4096):
        return True
    return (
        base.endswith((".mjs", ".cjs")) and lines <= 50 and (size_bytes == 0 or size_bytes <= 4096)
    )


def parse_graph_languages(raw: str | None) -> tuple[GraphLanguage, ...] | None:
    """Parse a comma-separated ``lang`` query parameter into canonical graph dialects."""
    if raw is None or not raw.strip():
        return None
    seen: list[GraphLanguage] = []
    for part in raw.split(","):
        token = part.strip().lower()
        if not token:
            continue
        mapped = GRAPH_LANGUAGE_ALIASES.get(token)
        if mapped is None:
            raise ValueError(f"unknown graph language {part.strip()!r}")
        if mapped not in seen:
            seen.append(mapped)
    if not seen:
        raise ValueError("lang must name at least one supported graph language")
    return tuple(seen)


def _normalize_rel_path(prefix: str, path: str) -> str:
    clean = path.replace("\\", "/").lstrip("/")
    if not prefix:
        return clean
    if not clean:
        return prefix
    return f"{prefix}/{clean}"


def _join_served_path(base: str, rel: str) -> str:
    if not base:
        return rel
    if not rel:
        return base
    return f"{base}/{rel}"


def _barcode_code(kind: str) -> int:
    return _BARCODE_KIND_CODE.get(kind, 5)


def _compute_barcode(
    spans: Sequence[tuple[int, int, int]],
    total_lines: int,
    *,
    buckets: int = BARCODE_BUCKETS,
) -> list[int]:
    result = [0] * buckets
    if not spans or total_lines <= 0:
        return result
    denom = max(total_lines, 1)
    for start_line, end_line, code in spans:
        s = max(1, start_line)
        e = max(s, end_line)
        b0 = min(buckets - 1, int(((s - 1) / denom) * buckets))
        b1 = min(buckets - 1, max(b0, int((e / denom) * buckets) - 1))
        prio = _BARCODE_PRIORITY.get(code, 1)
        for idx in range(b0, b1 + 1):
            if prio > _BARCODE_PRIORITY.get(result[idx], 0):
                result[idx] = code
    return result


def _normalize_fdu_language(raw: object) -> GraphLanguage | None:
    if not isinstance(raw, str):
        return None
    return GRAPH_LANGUAGE_ALIASES.get(raw.strip().lower())


def _int_metric(sources: Sequence[Mapping[str, Any]], *keys: str) -> int | None:
    for src in sources:
        for key in keys:
            val = src.get(key)
            if isinstance(val, int) and not isinstance(val, bool):
                return val
    return None


def _float_or_ns_seconds(
    sources: Sequence[Mapping[str, Any]],
    *,
    sec_keys: Sequence[str],
    ns_keys: Sequence[str],
) -> float | None:
    for src in sources:
        for key in sec_keys:
            val = src.get(key)
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                return float(val)
        for key in ns_keys:
            val = src.get(key)
            if isinstance(val, int) and not isinstance(val, bool):
                return round(val / 1_000_000_000, 6)
    return None


def _extract_embedded_metrics(
    attrs: Mapping[str, Any],
    *,
    size_bytes: int,
    allocated: int,
) -> FileMetricsHint | None:
    """Extract embedded ``fdu.graph/2`` per-file code metrics when present on a file node."""
    sources: list[Mapping[str, Any]] = [attrs]
    metrics_obj = attrs.get("metrics")
    if isinstance(metrics_obj, Mapping):
        sources.append(metrics_obj)
        all_obj = metrics_obj.get("all")
        if isinstance(all_obj, Mapping):
            sources.append(all_obj)
    code_obj = attrs.get("code")
    if isinstance(code_obj, Mapping):
        sources.append(code_obj)
    lines_obj = attrs.get("lines")
    if isinstance(lines_obj, Mapping):
        sources.append(lines_obj)

    code_lines = _int_metric(sources, "code_lines", "sloc")
    comment_lines = _int_metric(sources, "comment_lines")
    blank_lines = _int_metric(sources, "blank_lines", "code_blank_lines")
    physical_lines = _int_metric(sources, "physical_lines", "lines")
    if (
        code_lines is None
        and comment_lines is None
        and blank_lines is None
        and physical_lines is None
    ):
        return None

    file_type: str | None = None
    raw_ft = attrs.get("file_type")
    if isinstance(raw_ft, str):
        file_type = raw_ft
    else:
        cls = attrs.get("classification")
        if isinstance(cls, Mapping) and isinstance(cls.get("file_type"), str):
            file_type = cls["file_type"]

    time_s = _float_or_ns_seconds(
        sources,
        sec_keys=("time_s", "mtime_s"),
        ns_keys=("time_ns", "mtime_ns", "changed_ns"),
    )
    age_s = _float_or_ns_seconds(
        sources,
        sec_keys=("age_s",),
        ns_keys=("age_ns",),
    )
    return FileMetricsHint(
        code_lines=code_lines,
        comment_lines=comment_lines,
        blank_lines=blank_lines,
        physical_lines=physical_lines,
        bytes=size_bytes,
        allocated=allocated,
        file_type=file_type,
        time_s=time_s,
        age_s=age_s,
    )


class GraphAccumulator:
    """Streaming accumulator for one or more ``fdu.graph/1`` or ``fdu.graph/2`` JSONL runs."""

    def __init__(self, *, max_symbols_per_file: int = DEFAULT_MAX_SYMBOLS_PER_FILE) -> None:
        self._max_symbols_per_file = max_symbols_per_file
        self._fdu_schema: str = "fdu.graph/1"
        self._has_embedded_metrics: bool = False
        self._files: dict[str, _RawFile] = {}
        self._raw_edges: list[tuple[str, str, str, str]] = []
        self._complete = True
        self._summaries_seen = 0
        self._coverage: dict[str, int | bool] = {
            "admitted_files": 0,
            "inapplicable_files": 0,
            "unread_files": 0,
            "unsupported_files": 0,
            "truncated_files": 0,
            "capped_files": 0,
            "unreliable_files": 0,
            "entities": 0,
            "relations": 0,
            "inventory_complete": True,
            "controls_complete": True,
        }
        self._languages_advertised: set[str] = set()
        self._fallback_notes: list[str] = []

    @property
    def fdu_schema(self) -> str:
        return self._fdu_schema

    @property
    def has_embedded_metrics(self) -> bool:
        return self._has_embedded_metrics

    @property
    def file_count(self) -> int:
        return len(self._files)

    def _record_schema(self, schema: str) -> None:
        if schema == "fdu.graph/2" or self._fdu_schema == "fdu.graph/1":
            self._fdu_schema = schema

    def mark_incomplete(self, note: str) -> None:
        self._complete = False
        if note not in self._fallback_notes:
            self._fallback_notes.append(note)

    def make_stream_consumer(
        self,
        *,
        root_prefixes: Mapping[str, str],
        allowed_files: frozenset[str] | None = None,
    ) -> _StreamRunConsumer:
        """Create a per-subprocess JSONL consumer whose root/node keys stay isolated."""
        return _StreamRunConsumer(
            self,
            root_prefixes=root_prefixes,
            allowed_files=allowed_files,
        )

    def _register_file(
        self,
        rel_path: str,
        *,
        size_bytes: int,
        allocated: int,
        language: GraphLanguage | None = None,
        embedded_metrics: FileMetricsHint | None = None,
    ) -> _RawFile:
        if embedded_metrics is not None:
            self._has_embedded_metrics = True
        existing = self._files.get(rel_path)
        if existing is not None:
            if language is not None and not (
                existing.language_from_fdu and existing.language == "cpp" and language == "c"
            ):
                existing.language = language
                existing.language_from_fdu = True
            if embedded_metrics is not None and existing.embedded_metrics is None:
                existing.embedded_metrics = embedded_metrics
            return existing
        if language is not None:
            rec = _RawFile(
                path=rel_path,
                language=language,
                language_from_fdu=True,
                bytes=size_bytes,
                allocated=allocated,
                embedded_metrics=embedded_metrics,
            )
        else:
            rec = _RawFile(
                path=rel_path,
                language=language_for_path(rel_path),
                language_from_fdu=False,
                bytes=size_bytes,
                allocated=allocated,
                embedded_metrics=embedded_metrics,
            )
        self._files[rel_path] = rec
        return rec

    def _add_entity(
        self,
        rel_path: str,
        *,
        name: str,
        kind: str,
        language: str | None,
        start_line: int,
        end_line: int,
        modifiers: tuple[str, ...],
    ) -> None:
        rec = self._files.get(rel_path)
        if rec is None:
            return
        mapped_lang = _normalize_fdu_language(language)
        if mapped_lang is not None:
            if rec.language is None or not rec.language_from_fdu:
                rec.language = mapped_lang
                rec.language_from_fdu = True
            elif rel_path.lower().endswith(".h") and rec.language == "c" and mapped_lang == "cpp":
                rec.language = "cpp"
                rec.language_from_fdu = True
        elif language and rec.language is None:
            rec.language = language
        rec.symbol_count += 1
        if end_line > rec.max_line:
            rec.max_line = end_line
        code = _barcode_code(kind)
        rec.barcode_spans.append((start_line, end_line, code))
        if kind in _TYPE_ENTITY_KINDS:
            rec.type_symbol_names.add(name)
        if len(rec.symbols) < self._max_symbols_per_file:
            rec.symbols.append(
                _RawSymbol(
                    name=name,
                    kind=kind,
                    start_line=start_line,
                    end_line=end_line,
                    modifiers=modifiers,
                )
            )

    def _add_edge(self, source_path: str, kind: str, language: str, target: str) -> None:
        mapped_lang = _normalize_fdu_language(language)
        canonical = mapped_lang if mapped_lang is not None else language.strip().lower()
        rec = self._files.get(source_path)
        if rec is not None and mapped_lang is not None:
            if rec.language is None:
                rec.language = mapped_lang
                rec.language_from_fdu = True
            elif (
                source_path.lower().endswith(".h")
                and not rec.language_from_fdu
                and mapped_lang == "cpp"
            ):
                rec.language = "cpp"
                rec.language_from_fdu = True
        self._raw_edges.append((source_path, kind, canonical, target))

    def _merge_summary(self, summary: Mapping[str, Any]) -> None:
        self._summaries_seen += 1
        if not bool(summary.get("complete", False)):
            self._complete = False
        cov = summary.get("coverage")
        if not isinstance(cov, Mapping):
            return
        for int_key in (
            "admitted_files",
            "inapplicable_files",
            "unread_files",
            "unsupported_files",
            "truncated_files",
            "capped_files",
            "unreliable_files",
        ):
            val = cov.get(int_key)
            if isinstance(val, int):
                prev = self._coverage[int_key]
                assert isinstance(prev, int)
                self._coverage[int_key] = prev + val
        for bool_key in ("inventory_complete", "controls_complete"):
            if cov.get(bool_key) is False:
                self._coverage[bool_key] = False
        units = cov.get("units")
        if isinstance(units, list):
            for unit in units:
                if not isinstance(unit, Mapping):
                    continue
                if unit.get("complete") is False:
                    self._complete = False
                for uk in ("entities", "relations"):
                    uv = unit.get(uk)
                    if isinstance(uv, int):
                        prev = self._coverage[uk]
                        assert isinstance(prev, int)
                        self._coverage[uk] = prev + uv

    def finalize(
        self,
        *,
        served_base_path: str,
        ignored_mode: str,
        requested_languages: Sequence[GraphLanguage] | None,
        metrics_by_path: Mapping[str, FileMetricsHint] | None = None,
        max_files: int = DEFAULT_MAX_GRAPH_FILES,
        max_symbols_per_file: int = DEFAULT_MAX_SYMBOLS_PER_FILE,
        strategy: Literal["native", "subtree_fallback", "empty"] = "native",
        supported_languages: Sequence[str] | None = None,
    ) -> dict[str, object]:
        """Resolve internal edges, compute Tarjan SCCs + blast radius, and build JSON."""
        metrics = metrics_by_path or {}

        # Restrict to graph-supported source files (fdu.graph/1 emits file nodes for every
        # retained file in scope, including non-source files like .md/.toml/.pyc).
        allowed_langs = set(requested_languages) if requested_languages else None
        source_files: dict[str, _RawFile] = {}
        for rel_path, rec in self._files.items():
            lang = rec.language or language_for_path(rel_path)
            if lang is None:
                continue
            if allowed_langs is not None and lang not in allowed_langs:
                continue
            rec.language = lang
            source_files[rel_path] = rec

        resolver = _EdgeResolver(source_files)
        edge_weights: dict[tuple[str, str], int] = defaultdict(int)
        edge_kinds: dict[tuple[str, str], set[str]] = defaultdict(set)
        external_counts: Counter[tuple[str, str]] = Counter()
        seen_raw: set[tuple[str, str, str, str]] = set()

        for source_path, kind, language, target in self._raw_edges:
            if source_path not in source_files:
                continue
            dedup = (source_path, kind, language, target)
            if dedup in seen_raw:
                continue
            seen_raw.add(dedup)
            resolved = resolver.resolve(source_path, kind, language, target)
            if resolved is not None and resolved != source_path:
                pair = (source_path, resolved)
                edge_weights[pair] += 1
                edge_kinds[pair].add(kind)
            elif kind == "imports":
                pkg = _external_package_name(language, target)
                if pkg is not None:
                    external_counts[(language, pkg)] += 1

        all_paths = sorted(source_files)
        path_to_idx = {p: idx for idx, p in enumerate(all_paths)}
        out_adj: dict[str, list[str]] = {p: [] for p in all_paths}
        in_adj: dict[str, list[str]] = {p: [] for p in all_paths}
        for src, dst in sorted(edge_weights):
            out_adj[src].append(dst)
            in_adj[dst].append(src)

        sccs = _tarjan_scc(all_paths, out_adj)
        cycles = sorted(
            (sorted(comp) for comp in sccs if len(comp) > 1),
            key=lambda members: (-len(members), members[0]),
        )
        scc_by_file: dict[str, int] = {}
        for idx, members in enumerate(cycles):
            for member in members:
                scc_by_file[member] = idx

        # A symbol's end line is a position, never a measured source line count.
        # Files without a measurement contribute no lines to the ranking or roll-up.
        def hint_for(path: str) -> FileMetricsHint | None:
            return metrics.get(path) or source_files[path].embedded_metrics

        def measured_sloc(path: str) -> int:
            hint = hint_for(path)
            return hint.code_lines if hint and hint.code_lines is not None else 0

        # Full-population condensation DAG layers, exact transitive watersheds, and bow-tie shells.
        measured_locs = [measured_sloc(p) for p in all_paths]
        topo = _compute_topology(
            all_paths,
            path_to_idx,
            out_adj,
            in_adj,
            sccs,
            measured_locs,
        )

        ranked_paths = sorted(
            all_paths,
            key=lambda p: (
                -(len(in_adj[p]) + len(out_adj[p])),
                -measured_sloc(p),
                p,
            ),
        )
        total_files = len(ranked_paths)
        files_truncated = total_files > max_files

        # Build full-population metadata first so depth_profile, audit, annotations, and
        # kept_paths pinning all see the complete selected repository graph.
        full_file_summaries: list[dict[str, Any]] = []
        region_counts: Counter[str] = Counter()
        total_symbols = 0
        role_by_path: dict[str, FileRole] = {}
        summary_by_path: dict[str, dict[str, Any]] = {}

        for path in ranked_paths:
            rec = source_files[path]
            node_i = path_to_idx[path]
            in_deg = len(in_adj[path])
            out_deg = len(out_adj[path])
            tangle_index = in_deg * out_deg
            scc_id = scc_by_file.get(path)
            region = _classify_region(in_deg, out_deg, scc_id)
            region_counts[region] += 1
            total_symbols += rec.symbol_count

            hint = hint_for(path)
            code_lines = hint.code_lines if hint and hint.code_lines is not None else None
            comment_lines = hint.comment_lines if hint and hint.comment_lines is not None else None
            blank_lines = hint.blank_lines if hint and hint.blank_lines is not None else None
            physical_lines = (
                hint.physical_lines
                if hint and hint.physical_lines is not None
                else (rec.max_line if rec.max_line > 0 else None)
            )
            size_bytes = hint.bytes if hint and hint.bytes > 0 else rec.bytes
            family = family_for_graph_language(rec.language)
            dist_key = f"family:{family}" if family != "other" else "other"
            role = classify_file_role(path)
            role_by_path[path] = role
            group = classify_module_group(path)
            wrapper = is_wrapper_file(path, physical_lines, role=role, size_bytes=size_bytes)
            monolith = (
                role == "authored-source"
                and physical_lines is not None
                and physical_lines >= MONOLITH_MIN_PHYSICAL_LINES
            )
            layer = topo["layers"][node_i]
            shell = topo["shells"][node_i]
            blast_cnt = topo["blast_radius"][node_i]
            blast_loc = topo["blast_radius_loc"][node_i]
            downstream_cnt = topo["downstream_reach"][node_i]

            summary: dict[str, Any] = {
                "path": path,
                "served_path": _join_served_path(served_base_path, path),
                "family": family,
                "distribution_key": dist_key,
                "group": group,
                "role": role,
                "is_wrapper": wrapper,
                "is_monolith": monolith,
                "code_lines": code_lines,
                "comment_lines": comment_lines,
                "blank_lines": blank_lines,
                "physical_lines": physical_lines,
                "size_bytes": size_bytes,
                "symbol_count": rec.symbol_count,
                "in_degree": in_deg,
                "out_degree": out_deg,
                "tangle_index": tangle_index,
                "blast_radius": blast_cnt,
                "blast_radius_loc": blast_loc,
                "downstream_reach": downstream_cnt,
                "layer": layer,
                "shell": shell,
                "scc_id": scc_id,
                "region": region,
            }
            full_file_summaries.append(summary)
            summary_by_path[path] = summary

        depth_profile = _build_depth_profile(full_file_summaries)
        audit = _build_audit(full_file_summaries)
        annotations = _build_annotations(full_file_summaries, audit, cycles)

        # Pin Spatial Review annotation targets and cycle members ahead of general ranking,
        # and keep generated/vendored harness chunks from evicting real authored/test code.
        pinned_set: set[str] = set()
        for ann in annotations:
            targets = ann.get("targets")
            if isinstance(targets, list):
                for tp in targets:
                    if isinstance(tp, str) and tp in summary_by_path:
                        pinned_set.add(tp)
        for members in cycles[:MAX_CYCLES]:
            for member in members:
                if member in summary_by_path:
                    pinned_set.add(member)

        def _selection_tier(path: str) -> int:
            is_low_signal = role_by_path[path] in ("generated-harness", "fixture")
            if path in pinned_set and not is_low_signal:
                return 0
            if not is_low_signal:
                return 1
            if path in pinned_set:
                return 2
            return 3

        prioritized_paths = sorted(
            ranked_paths,
            key=lambda p: (
                _selection_tier(p),
                -(len(in_adj[p]) + len(out_adj[p])),
                -measured_sloc(p),
                p,
            ),
        )
        kept_set = set(prioritized_paths[:max_files])
        kept_paths = [p for p in ranked_paths if p in kept_set]

        # Build bounded file records and subdirectory stats for the kept subset.
        subdir_stats: dict[str, dict[str, int]] = defaultdict(
            lambda: {
                "file_count": 0,
                "total_sloc": 0,
                "total_symbols": 0,
                "internal_edges": 0,
                "cycle_files": 0,
            }
        )
        files_out: list[dict[str, object]] = []
        for path in kept_paths:
            rec = source_files[path]
            hint = hint_for(path)
            summary = summary_by_path[path]
            code_lines = summary["code_lines"]
            comment_lines = summary["comment_lines"]
            blank_lines = summary["blank_lines"]
            physical_lines = summary["physical_lines"]
            size_bytes = summary["size_bytes"]
            allocated = hint.allocated if hint and hint.allocated > 0 else rec.allocated
            denom_lines = physical_lines or rec.max_line or 1

            sorted_syms = sorted(
                rec.symbols,
                key=lambda s: (s.start_line, s.end_line, s.name),
            )[:max_symbols_per_file]
            symbols_json = [
                {
                    "name": sym.name,
                    "kind": sym.kind,
                    "start_line": sym.start_line,
                    "end_line": sym.end_line,
                    "modifiers": list(sym.modifiers),
                }
                for sym in sorted_syms
            ]
            barcode = _compute_barcode(rec.barcode_spans, denom_lines)

            parent_dir = posixpath.dirname(path)
            if parent_dir == ".":
                parent_dir = ""
            sd = subdir_stats[parent_dir]
            sd["file_count"] += 1
            sd["total_sloc"] += code_lines or 0
            sd["total_symbols"] += rec.symbol_count
            if summary["scc_id"] is not None:
                sd["cycle_files"] += 1

            in_deg = summary["in_degree"]
            out_deg = summary["out_degree"]
            files_out.append(
                {
                    "path": path,
                    "served_path": summary["served_path"],
                    "dir": parent_dir,
                    "group": summary["group"],
                    "language": rec.language,
                    "family": summary["family"],
                    "distribution_key": summary["distribution_key"],
                    "role": summary["role"],
                    "is_wrapper": summary["is_wrapper"],
                    "is_monolith": summary["is_monolith"],
                    "bytes": size_bytes,
                    "allocated": allocated,
                    "code_lines": code_lines,
                    "comment_lines": comment_lines,
                    "blank_lines": blank_lines,
                    "physical_lines": physical_lines,
                    "time_s": hint.time_s if hint else None,
                    "age_s": hint.age_s if hint else None,
                    "in_degree": in_deg,
                    "out_degree": out_deg,
                    "coupling": in_deg + out_deg,
                    "tangle_index": summary["tangle_index"],
                    "blast_radius": summary["blast_radius"],
                    "blast_radius_loc": summary["blast_radius_loc"],
                    "downstream_reach": summary["downstream_reach"],
                    "layer": summary["layer"],
                    "shell": summary["shell"],
                    "scc_id": summary["scc_id"],
                    "region": summary["region"],
                    "symbol_count": rec.symbol_count,
                    "symbols": symbols_json,
                    "barcode": barcode,
                }
            )

        edges_out: list[dict[str, object]] = []
        for (src, dst), weight in sorted(edge_weights.items()):
            if src not in kept_set or dst not in kept_set:
                continue
            src_dir = posixpath.dirname(src)
            if src_dir == ".":
                src_dir = ""
            subdir_stats[src_dir]["internal_edges"] += 1
            edges_out.append(
                {
                    "source": src,
                    "target": dst,
                    "weight": weight,
                    "kinds": sorted(edge_kinds[(src, dst)]),
                    "in_cycle": (
                        scc_by_file.get(src) is not None
                        and scc_by_file.get(src) == scc_by_file.get(dst)
                    ),
                }
            )

        subdirectories_out = [
            {"path": d, **stats}
            for d, stats in sorted(
                subdir_stats.items(),
                key=lambda item: (-item[1]["total_sloc"], item[0]),
            )
        ]

        cycles_out = [
            {
                "id": idx,
                "size": len(members),
                "files": members,
            }
            for idx, members in enumerate(cycles[:MAX_CYCLES])
        ]

        external_deps_out = [
            {
                "package": pkg,
                "language": lang,
                "references": count,
            }
            for (lang, pkg), count in sorted(
                external_counts.items(),
                key=lambda item: (-item[1], item[0][1], item[0][0]),
            )[:MAX_EXTERNAL_DEPS]
        ]

        languages_present = sorted({f.language for f in source_files.values() if f.language})

        advertised_supported = (
            list(supported_languages) if supported_languages is not None else list(GRAPH_LANGUAGES)
        )

        return {
            "schema": "metabrowser.code_analysis.graph/1",
            "fdu_schema": self._fdu_schema,
            "path": served_base_path,
            "request": {
                "ignored": ignored_mode,
                "languages": list(requested_languages) if requested_languages else None,
                "max_files": max_files,
                "max_symbols_per_file": max_symbols_per_file,
            },
            "strategy": strategy,
            "complete": self._complete,
            "totals": {
                "files": total_files,
                "shown_files": len(files_out),
                "files_truncated": files_truncated,
                "edges": len(edge_weights),
                "shown_edges": len(edges_out),
                "symbols": total_symbols,
                "cycles": len(cycles),
                "cycle_files": len(scc_by_file),
                "external_packages": len(external_counts),
                "regions": {
                    "entry": region_counts["entry"],
                    "nucleus": region_counts["nucleus"],
                    "cycle": region_counts["cycle"],
                    "bedrock": region_counts["bedrock"],
                    "halo": region_counts["halo"],
                },
            },
            "languages": languages_present,
            "supported_languages": advertised_supported,
            "files": files_out,
            "edges": edges_out,
            "cycles": cycles_out,
            "external_deps": external_deps_out,
            "subdirectories": subdirectories_out,
            "depth_profile": depth_profile,
            "audit": audit,
            "annotations": annotations,
            "coverage": {
                **self._coverage,
                "notes": list(self._fallback_notes),
            },
        }


class _StreamRunConsumer:
    """Line-by-line JSONL handler for a single ``fdu --extract=graph`` invocation."""

    def __init__(
        self,
        acc: GraphAccumulator,
        *,
        root_prefixes: Mapping[str, str],
        allowed_files: frozenset[str] | None,
    ) -> None:
        self._acc = acc
        self._root_prefixes = dict(root_prefixes)
        self._allowed_files = allowed_files
        self._saw_header = False
        self._file_key_to_path: dict[str, str] = {}
        self._entity_key_to_path: dict[str, str] = {}

    def on_line(self, raw_line: bytes) -> None:
        try:
            obj = json.loads(raw_line)
        except json.JSONDecodeError as exc:
            raise UnsupportedGraphSchemaError("fdu emitted malformed graph JSONL.") from exc
        if not isinstance(obj, dict):
            return
        record = obj.get("record")
        if record == "header":
            schema = obj.get("schema")
            if not isinstance(schema, str) or schema not in SUPPORTED_GRAPH_SCHEMAS:
                raise UnsupportedGraphSchemaError(f"unsupported fdu graph schema: {schema!r}")
            self._saw_header = True
            self._acc._record_schema(schema)
            inv = obj.get("inventory")
            if isinstance(inv, Mapping):
                scope = inv.get("scope")
                if isinstance(scope, Mapping):
                    langs = scope.get("languages")
                    if isinstance(langs, list):
                        for lang in langs:
                            if isinstance(lang, str):
                                self._acc._languages_advertised.add(lang)
            return

        if record == "node":
            node = obj.get("node")
            if not isinstance(node, Mapping):
                return
            kind = node.get("kind")
            key = node.get("key")
            if not isinstance(kind, str) or not isinstance(key, str):
                return
            if kind == "dir":
                return
            if kind == "file":
                root_key = node.get("root")
                path_val = node.get("path")
                if not isinstance(root_key, str) or not isinstance(path_val, str):
                    return
                prefix = self._root_prefixes.get(root_key, "")
                rel_path = _normalize_rel_path(prefix, path_val)
                if ".git" in rel_path.split("/"):
                    return
                if self._allowed_files is not None and rel_path not in self._allowed_files:
                    return
                attrs = node.get("attrs")
                size_bytes = 0
                allocated = 0
                embedded_metrics: FileMetricsHint | None = None
                raw_lang = node.get("language")
                if isinstance(attrs, Mapping):
                    raw_size = attrs.get("size")
                    raw_alloc = attrs.get("allocated")
                    if isinstance(raw_size, int) and not isinstance(raw_size, bool):
                        size_bytes = raw_size
                    if isinstance(raw_alloc, int) and not isinstance(raw_alloc, bool):
                        allocated = raw_alloc
                    if raw_lang is None:
                        raw_lang = attrs.get("language")
                    embedded_metrics = _extract_embedded_metrics(
                        attrs,
                        size_bytes=size_bytes,
                        allocated=allocated,
                    )
                self._file_key_to_path[key] = rel_path
                self._acc._register_file(
                    rel_path,
                    size_bytes=size_bytes,
                    allocated=allocated,
                    language=_normalize_fdu_language(raw_lang),
                    embedded_metrics=embedded_metrics,
                )
                return

            # Declaration entity node (`e:...`).
            file_key = node.get("file")
            if not isinstance(file_key, str):
                return
            rel_path = self._file_key_to_path.get(file_key)
            if rel_path is None:
                return
            self._entity_key_to_path[key] = rel_path
            name = node.get("name")
            if not isinstance(name, str) or not name:
                return
            line_span = node.get("line_span")
            start_line = 1
            end_line = 1
            if (
                isinstance(line_span, list)
                and len(line_span) >= 2
                and isinstance(line_span[0], int)
                and isinstance(line_span[1], int)
            ):
                start_line = max(1, line_span[0])
                end_line = max(start_line, line_span[1])
            raw_mods = node.get("modifiers")
            modifiers = (
                tuple(m for m in raw_mods if isinstance(m, str))
                if isinstance(raw_mods, list)
                else ()
            )
            lang_val = node.get("language")
            self._acc._add_entity(
                rel_path,
                name=name,
                kind=kind,
                language=lang_val if isinstance(lang_val, str) else None,
                start_line=start_line,
                end_line=end_line,
                modifiers=modifiers,
            )
            return

        if record == "edge":
            edge = obj.get("edge")
            if not isinstance(edge, Mapping):
                return
            source_key = edge.get("source")
            kind = edge.get("kind")
            target = edge.get("target")
            language = edge.get("language")
            if (
                not isinstance(source_key, str)
                or not isinstance(kind, str)
                or not isinstance(target, str)
                or not isinstance(language, str)
            ):
                return
            source_path = self._file_key_to_path.get(source_key) or self._entity_key_to_path.get(
                source_key
            )
            if source_path is None:
                return
            self._acc._add_edge(source_path, kind, language, target)
            return

        if record == "summary":
            summary = obj.get("summary")
            if isinstance(summary, Mapping):
                self._acc._merge_summary(summary)


class _EdgeResolver:
    """Resolve written targets in Python, JS/TS, Rust, Lean 4, and C/C++ against indexed files."""

    def __init__(self, files: Mapping[str, _RawFile]) -> None:
        self._files = set(files)
        self._py_modules: dict[str, str] = {}
        self._lean_modules: dict[str, str] = {}
        self._rust_crate_roots: list[str] = []
        self._unique_type_symbols: dict[str, str | None] = {}
        self._c_cpp_unique_suffixes: dict[str, str | None] = {}
        self._cpp_unique_module_stems: dict[str, str | None] = {}

        for path, rec in sorted(files.items()):
            lang = rec.language
            if lang == "python":
                self._index_python_path(path)
            elif lang == "lean":
                self._index_lean_path(path)
            elif lang == "rust":
                base = posixpath.basename(path)
                if base in {"lib.rs", "main.rs"}:
                    parent = posixpath.dirname(path)
                    self._rust_crate_roots.append("" if parent == "." else parent)
            elif lang in {"c", "cpp"}:
                self._index_c_cpp_path(path)

            for type_name in rec.type_symbol_names:
                if type_name not in self._unique_type_symbols:
                    self._unique_type_symbols[type_name] = path
                elif self._unique_type_symbols[type_name] != path:
                    self._unique_type_symbols[type_name] = None

        self._rust_crate_roots.sort(key=lambda p: -len(p))

    def _index_c_cpp_path(self, path: str) -> None:
        parts = path.split("/")
        if len(parts) >= 2:
            for start in range(len(parts) - 1):
                suffix = "/".join(parts[start:])
                if suffix not in self._c_cpp_unique_suffixes:
                    self._c_cpp_unique_suffixes[suffix] = path
                elif self._c_cpp_unique_suffixes[suffix] != path:
                    self._c_cpp_unique_suffixes[suffix] = None
        low = path.lower()
        for ext in _CPP_MODULE_EXTENSIONS:
            if low.endswith(ext):
                base = posixpath.basename(path)
                stem = base[: -len(ext)]
                if stem:
                    if stem not in self._cpp_unique_module_stems:
                        self._cpp_unique_module_stems[stem] = path
                    elif self._cpp_unique_module_stems[stem] != path:
                        self._cpp_unique_module_stems[stem] = None
                break

    def _index_python_path(self, path: str) -> None:
        candidates = [path]
        for prefix in _COMMON_SOURCE_PREFIXES:
            if path.startswith(prefix):
                candidates.append(path[len(prefix) :])
        for cand in candidates:
            if cand.endswith("/__init__.py"):
                mod = cand[: -len("/__init__.py")].replace("/", ".")
            elif cand == "__init__.py":
                continue
            elif cand.endswith(".py"):
                mod = cand[: -len(".py")].replace("/", ".")
            elif cand.endswith(".pyi"):
                mod = cand[: -len(".pyi")].replace("/", ".")
            else:
                continue
            if mod and mod not in self._py_modules:
                self._py_modules[mod] = path

    def _index_lean_path(self, path: str) -> None:
        if not path.endswith(".lean"):
            return
        candidates = [path]
        for prefix in _COMMON_SOURCE_PREFIXES:
            if path.startswith(prefix):
                candidates.append(path[len(prefix) :])
        for cand in candidates:
            mod = cand[: -len(".lean")].replace("/", ".")
            if mod and mod not in self._lean_modules:
                self._lean_modules[mod] = path

    def resolve(self, source_path: str, kind: str, language: str, target: str) -> str | None:
        if kind in {"inherits", "implements"}:
            return self._resolve_type_target(source_path, target)
        if language == "python":
            return self._resolve_python(source_path, target)
        if language in {"javascript", "jsx", "typescript", "tsx"}:
            return self._resolve_js_ts(source_path, target)
        if language == "rust":
            return self._resolve_rust(source_path, target)
        if language == "lean":
            return self._resolve_lean(target)
        if language in {"c", "cpp"}:
            return self._resolve_c_cpp(source_path, target)
        return None

    def _resolve_type_target(self, source_path: str, target: str) -> str | None:
        clean = target.split("[", 1)[0].split("<", 1)[0].strip()
        if not clean:
            return None
        leaf = clean.rsplit(".", 1)[-1].rsplit("::", 1)[-1]
        matched = self._unique_type_symbols.get(leaf)
        if matched is not None and matched != source_path:
            return matched
        return None

    def _resolve_python(self, source_path: str, target: str) -> str | None:
        if target.startswith("."):
            dots = 0
            while dots < len(target) and target[dots] == ".":
                dots += 1
            remainder = target[dots:]
            base_dir = posixpath.dirname(source_path)
            if base_dir == ".":
                base_dir = ""
            parts = base_dir.split("/") if base_dir else []
            up = dots - 1
            if up > len(parts):
                return None
            anchor = parts[: len(parts) - up] if up > 0 else parts
            segs = [s for s in remainder.split(".") if s]
            for cut in range(len(segs), -1, -1):
                joined = "/".join([*anchor, *segs[:cut]])
                if not joined:
                    continue
                for suffix in (".py", "/__init__.py", ".pyi"):
                    cand = f"{joined}{suffix}"
                    if cand in self._files:
                        return cand
            return None

        segs = [s for s in target.split(".") if s]
        for cut in range(len(segs), 0, -1):
            key = ".".join(segs[:cut])
            hit = self._py_modules.get(key)
            if hit is not None:
                return hit
        return None

    def _resolve_js_ts(self, source_path: str, target: str) -> str | None:
        spec = target.split("?", 1)[0].split("#", 1)[0].strip()
        if not spec:
            return None
        if spec.startswith(("./", "../")) or spec in {".", ".."}:
            base_dir = posixpath.dirname(source_path)
            joined = posixpath.normpath(posixpath.join(base_dir, spec))
            if joined.startswith("..") or joined == ".":
                return None
            return self._match_js_candidate(joined)
        if spec.startswith("/"):
            return self._match_js_candidate(spec.lstrip("/"))
        # Support repo-root or src-relative non-package specifiers when directly present.
        hit = self._match_js_candidate(spec)
        if hit is not None:
            return hit
        return self._match_js_candidate(f"src/{spec}")

    def _match_js_candidate(self, base: str) -> str | None:
        if base in self._files:
            return base
        for ext, swaps in _JS_TS_SWAP.items():
            if base.endswith(ext):
                stem = base[: -len(ext)]
                for alt in swaps:
                    cand = f"{stem}{alt}"
                    if cand in self._files:
                        return cand
        for ext in _JS_EXTENSIONS:
            cand = f"{base}{ext}"
            if cand in self._files:
                return cand
        for ext in _JS_EXTENSIONS:
            cand = f"{base}/index{ext}"
            if cand in self._files:
                return cand
        return None

    def _resolve_rust(self, source_path: str, target: str) -> str | None:
        clean = target.strip()
        if not clean:
            return None
        segs = [s for s in clean.split("::") if s]
        if not segs:
            return None
        src_dir = posixpath.dirname(source_path)
        if src_dir == ".":
            src_dir = ""
        src_base = posixpath.basename(source_path)

        if segs[0] == "crate":
            crate_root = self._find_rust_crate_root(src_dir)
            return self._match_rust_segments(crate_root, segs[1:])
        if segs[0] == "self":
            mod_dir = self._rust_module_dir(src_dir, src_base)
            return self._match_rust_segments(mod_dir, segs[1:])
        if segs[0] == "super":
            ups = 0
            while ups < len(segs) and segs[ups] == "super":
                ups += 1
            mod_dir = self._rust_module_dir(src_dir, src_base)
            parts = mod_dir.split("/") if mod_dir else []
            if ups > len(parts):
                return None
            anchor = "/".join(parts[: len(parts) - ups])
            return self._match_rust_segments(anchor, segs[ups:])
        if len(segs) == 1:
            # `mod foo;` declaration.
            mod_dir = self._rust_module_dir(src_dir, src_base)
            hit = self._match_rust_segments(mod_dir, segs)
            if hit is not None:
                return hit
            return self._match_rust_segments(src_dir, segs)
        return None

    def _find_rust_crate_root(self, src_dir: str) -> str:
        for root in self._rust_crate_roots:
            if not root or src_dir == root or src_dir.startswith(f"{root}/"):
                return root
        return ""

    @staticmethod
    def _rust_module_dir(src_dir: str, src_base: str) -> str:
        if src_base in {"mod.rs", "lib.rs", "main.rs"}:
            return src_dir
        stem = src_base[:-3] if src_base.endswith(".rs") else src_base
        return f"{src_dir}/{stem}" if src_dir else stem

    def _match_rust_segments(self, base_dir: str, segs: Sequence[str]) -> str | None:
        if not segs:
            for root_file in ("lib.rs", "mod.rs", "main.rs"):
                cand = f"{base_dir}/{root_file}" if base_dir else root_file
                if cand in self._files:
                    return cand
            return None
        for cut in range(len(segs), 0, -1):
            rel = "/".join(segs[:cut])
            joined = f"{base_dir}/{rel}" if base_dir else rel
            for cand in (f"{joined}.rs", f"{joined}/mod.rs"):
                if cand in self._files:
                    return cand
        return None

    def _resolve_lean(self, target: str) -> str | None:
        segs = [s for s in target.split(".") if s]
        for cut in range(len(segs), 0, -1):
            hit = self._lean_modules.get(".".join(segs[:cut]))
            if hit is not None:
                return hit
        return None

    @staticmethod
    def _ancestor_dirs(src_dir: str) -> list[str]:
        ancestors: list[str] = []
        cur = "" if src_dir == "." else src_dir
        while True:
            ancestors.append(cur)
            if not cur:
                break
            nxt = posixpath.dirname(cur)
            cur = "" if nxt == "." else nxt
        return ancestors

    def _resolve_c_cpp(self, source_path: str, target: str) -> str | None:
        raw = target.strip()
        if not raw:
            return None
        if len(raw) >= 2 and raw[0] == "<" and raw[-1] == ">":
            inner = raw[1:-1].strip().replace("\\", "/")
            return self._resolve_c_cpp_angled(source_path, inner)
        if len(raw) >= 2 and raw[0] == '"' and raw[-1] == '"':
            inner = raw[1:-1].strip().replace("\\", "/")
            return self._resolve_c_cpp_quoted(source_path, inner)
        norm = raw.replace("\\", "/")
        if "/" in norm or norm.lower().endswith(_C_CPP_HEADER_EXTENSIONS):
            return self._resolve_c_cpp_quoted(source_path, norm)
        return self._resolve_cpp_import(source_path, norm)

    def _resolve_c_cpp_quoted(self, source_path: str, inner: str) -> str | None:
        if not inner:
            return None
        src_dir = posixpath.dirname(source_path)
        if src_dir == ".":
            src_dir = ""
        # 1. Relative to source_path's directory (rejecting repo escapes).
        joined = posixpath.normpath(posixpath.join(src_dir, inner) if src_dir else inner)
        if not joined.startswith("..") and joined != "." and joined in self._files:
            return joined

        # 2. Repo root and common/ancestor C/C++ include roots.
        clean = posixpath.normpath(inner.lstrip("/"))
        if clean.startswith("..") or clean == ".":
            return None
        if clean in self._files:
            return clean
        for ancestor in self._ancestor_dirs(src_dir):
            cand = f"{ancestor}/include/{clean}" if ancestor else f"include/{clean}"
            if cand in self._files:
                return cand
        for root in _C_CPP_INCLUDE_ROOTS:
            cand = f"{root}/{clean}"
            if cand in self._files:
                return cand
        if "/" in clean and not inner.startswith((".", "/")):
            return self._c_cpp_unique_suffixes.get(clean)
        return None

    def _resolve_c_cpp_angled(self, source_path: str, inner: str) -> str | None:
        clean = posixpath.normpath(inner.lstrip("/"))
        if not clean or clean.startswith("..") or clean == ".":
            return None
        src_dir = posixpath.dirname(source_path)
        if src_dir == ".":
            src_dir = ""
        # 1. Nearest ancestor include/ directory up to repo root.
        for ancestor in self._ancestor_dirs(src_dir):
            cand = f"{ancestor}/include/{clean}" if ancestor else f"include/{clean}"
            if cand in self._files:
                return cand
        # 2. Common repo-local include roots and repo root.
        for root in _C_CPP_INCLUDE_ROOTS:
            cand = f"{root}/{clean}"
            if cand in self._files:
                return cand
        if clean in self._files:
            return clean
        # 3. Unique repo file suffix when angled include carries a directory prefix.
        if "/" in clean:
            return self._c_cpp_unique_suffixes.get(clean)
        return None

    def _resolve_cpp_import(self, source_path: str, module_name: str) -> str | None:
        mod = module_name.rstrip(";").strip()
        if not mod:
            return None
        src_dir = posixpath.dirname(source_path)
        if src_dir == ".":
            src_dir = ""
        if mod.startswith(":"):
            part = mod[1:].strip()
            if not part:
                return None
            src_base = posixpath.basename(source_path)
            src_stem = src_base.rsplit(".", 1)[0]
            prefixes = [src_stem]
            base_prefix = src_stem.split("-", 1)[0]
            if base_prefix and base_prefix != src_stem:
                prefixes.append(base_prefix)
            for prefix in prefixes:
                for ext in _CPP_MODULE_EXTENSIONS:
                    cand = f"{src_dir}/{prefix}-{part}{ext}" if src_dir else f"{prefix}-{part}{ext}"
                    if cand in self._files:
                        return cand
            for ext in _CPP_MODULE_EXTENSIONS:
                cand = f"{src_dir}/{part}{ext}" if src_dir else f"{part}{ext}"
                if cand in self._files:
                    return cand
            return None

        mod_base, sep, part = mod.partition(":")
        roots: list[str] = ["", "src/", "include/", "lib/"]
        if src_dir:
            roots.append(f"{src_dir}/")

        if sep and part:
            slash_part = f"{mod_base.replace('.', '/')}-{part}"
            under_part = f"{mod_base.replace('.', '_')}-{part}"
            for root in roots:
                for stem in (slash_part, under_part):
                    for ext in _CPP_MODULE_EXTENSIONS:
                        cand = f"{root}{stem}{ext}"
                        if cand in self._files:
                            return cand

        slash_path = mod_base.replace(".", "/")
        under_path = mod_base.replace(".", "_")
        for root in roots:
            for stem in (slash_path, under_path):
                for ext in _CPP_MODULE_EXTENSIONS:
                    cand = f"{root}{stem}{ext}"
                    if cand in self._files:
                        return cand

        leaf = mod_base.rsplit(".", 1)[-1]
        return self._cpp_unique_module_stems.get(leaf)


def _external_package_name(language: str, target: str) -> str | None:
    clean = target.strip()
    if not clean:
        return None
    if language == "python":
        if clean.startswith("."):
            return None
        root = clean.split(".", 1)[0]
        return root if root and root != "__future__" else None
    if language in {"javascript", "jsx", "typescript", "tsx"}:
        if clean.startswith((".", "/")):
            return None
        spec = clean.split("?", 1)[0].split("#", 1)[0]
        if spec.startswith("@"):
            parts = spec.split("/")
            return "/".join(parts[:2]) if len(parts) >= 2 else spec
        return spec.split("/", 1)[0]
    if language == "rust":
        root = clean.split("::", 1)[0]
        if root in {"crate", "self", "super"}:
            return None
        return root
    if language == "lean":
        return clean.split(".", 1)[0]
    if language in {"c", "cpp"}:
        stripped = clean
        if (len(stripped) >= 2 and stripped[0] == "<" and stripped[-1] == ">") or (
            len(stripped) >= 2 and stripped[0] == '"' and stripped[-1] == '"'
        ):
            stripped = stripped[1:-1].strip()
        stripped = stripped.replace("\\", "/")
        if not stripped or stripped.startswith(("./", "../", "/", ":")):
            return None
        if "/" in stripped:
            head = stripped.split("/", 1)[0].strip()
            return head or None
        return stripped.rstrip(";") or None
    return None


def _tarjan_scc(nodes: Sequence[str], adj: Mapping[str, Sequence[str]]) -> list[list[str]]:
    """Iterative Tarjan strongly connected components (safe for deep graphs)."""
    index_counter = 0
    indices: dict[str, int] = {}
    lowlink: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    components: list[list[str]] = []

    for start in nodes:
        if start in indices:
            continue
        call_stack: list[tuple[str, int]] = [(start, 0)]
        indices[start] = lowlink[start] = index_counter
        index_counter += 1
        stack.append(start)
        on_stack.add(start)

        while call_stack:
            v, next_i = call_stack[-1]
            neighbors = adj.get(v, ())
            if next_i < len(neighbors):
                call_stack[-1] = (v, next_i + 1)
                w = neighbors[next_i]
                if w not in indices:
                    indices[w] = lowlink[w] = index_counter
                    index_counter += 1
                    stack.append(w)
                    on_stack.add(w)
                    call_stack.append((w, 0))
                elif w in on_stack:
                    if indices[w] < lowlink[v]:
                        lowlink[v] = indices[w]
            else:
                call_stack.pop()
                if lowlink[v] == indices[v]:
                    comp: list[str] = []
                    while True:
                        w = stack.pop()
                        on_stack.remove(w)
                        comp.append(w)
                        if w == v:
                            break
                    components.append(comp)
                if call_stack:
                    parent = call_stack[-1][0]
                    if lowlink[v] < lowlink[parent]:
                        lowlink[parent] = lowlink[v]

    return components


def _compute_topology(
    all_paths: Sequence[str],
    path_to_idx: Mapping[str, int],
    out_adj: Mapping[str, Sequence[str]],
    in_adj: Mapping[str, Sequence[str]],
    sccs: Sequence[Sequence[str]],
    measured_locs: Sequence[int],
) -> dict[str, Any]:
    """Compute condensation DAG layers, exact transitive watersheds, and bow-tie shells."""
    n = len(all_paths)
    if n == 0:
        return {
            "layers": [],
            "shells": [],
            "blast_radius": [],
            "blast_radius_loc": [],
            "downstream_reach": [],
        }

    n_scc = len(sccs)
    scc_of = [0] * n
    scc_members: list[list[int]] = []
    for cid, comp in enumerate(sccs):
        idxs = [path_to_idx[p] for p in comp]
        scc_members.append(idxs)
        for u in idxs:
            scc_of[u] = cid

    comp_out: list[set[int]] = [set() for _ in range(n_scc)]
    comp_in: list[set[int]] = [set() for _ in range(n_scc)]
    for u, path in enumerate(all_paths):
        cu = scc_of[u]
        for dst in out_adj.get(path, ()):
            cv = scc_of[path_to_idx[dst]]
            if cu != cv:
                comp_out[cu].add(cv)
                comp_in[cv].add(cu)

    # Bottom-up Kahn topological order on the condensation DAG (sinks = layer 0 bedrock).
    comp_layer = [0] * n_scc
    indeg_out = [len(comp_out[c]) for c in range(n_scc)]
    ready = [c for c in range(n_scc) if indeg_out[c] == 0]
    topo_order: list[int] = []
    head = 0
    while head < len(ready):
        c = ready[head]
        head += 1
        topo_order.append(c)
        for parent in comp_in[c]:
            cand = comp_layer[c] + 1
            if cand > comp_layer[parent]:
                comp_layer[parent] = cand
            indeg_out[parent] -= 1
            if indeg_out[parent] == 0:
                ready.append(parent)

    comp_cnt = [len(m) for m in scc_members]
    comp_loc = [sum(measured_locs[u] for u in m) for m in scc_members]

    drain_sets: list[set[int]] = [{c} for c in range(n_scc)]
    for c in reversed(topo_order):
        for dep in comp_out[c]:
            drain_sets[dep].update(drain_sets[c])

    prereq_sets: list[set[int]] = [{c} for c in range(n_scc)]
    for c in topo_order:
        for parent in comp_in[c]:
            prereq_sets[parent].update(prereq_sets[c])

    blast_radius = [sum(comp_cnt[x] for x in drain_sets[scc_of[u]]) - 1 for u in range(n)]
    blast_radius_loc = [sum(comp_loc[x] for x in drain_sets[scc_of[u]]) for u in range(n)]
    downstream_reach = [sum(comp_cnt[x] for x in prereq_sets[scc_of[u]]) - 1 for u in range(n)]
    layers = [comp_layer[scc_of[u]] for u in range(n)]

    # Bow-tie nucleus & shell classification (vizz graph_analysis.py).
    biggest_cid = max(range(n_scc), key=lambda c: comp_cnt[c])
    nucleus: set[int] = set()
    if comp_cnt[biggest_cid] >= 4:
        nucleus.update(scc_members[biggest_cid])
    else:
        scored = sorted(
            range(n),
            key=lambda u: (
                -(blast_radius[u] + len(in_adj[all_paths[u]]) * 3),
                -(downstream_reach[u] + len(out_adj[all_paths[u]])),
                all_paths[u],
            ),
        )
        cap = min(16, max(1, n // 10))
        nucleus.update(
            u
            for u in scored[:cap]
            if len(in_adj[all_paths[u]]) > 0 or len(out_adj[all_paths[u]]) > 0
        )

    def _bfs_hops(adj_map: Mapping[str, Sequence[str]]) -> dict[int, int]:
        dist: dict[int, int] = {}
        frontier: list[int] = []
        for u in sorted(nucleus):
            for nb_path in adj_map.get(all_paths[u], ()):
                nb = path_to_idx[nb_path]
                if nb not in nucleus and nb not in dist:
                    dist[nb] = 1
                    frontier.append(nb)
        idx_f = 0
        while idx_f < len(frontier):
            u = frontier[idx_f]
            idx_f += 1
            for nb_path in adj_map.get(all_paths[u], ()):
                nb = path_to_idx[nb_path]
                if nb not in nucleus and nb not in dist:
                    dist[nb] = dist[u] + 1
                    frontier.append(nb)
        return dist

    west_hop = _bfs_hops(in_adj)
    east_hop = _bfs_hops(out_adj)
    shells: list[BowtieShell] = []
    for u, path in enumerate(all_paths):
        if u in nucleus:
            shells.append("nucleus")
        elif u in west_hop and u not in east_hop:
            shells.append("west")
        elif u in east_hop and u not in west_hop:
            shells.append("east")
        elif u in west_hop and u in east_hop:
            shells.append("west" if west_hop[u] <= east_hop[u] else "east")
        elif in_adj[path] or out_adj[path]:
            shells.append("tendril")
        else:
            shells.append("satellite")

    return {
        "layers": layers,
        "shells": shells,
        "blast_radius": blast_radius,
        "blast_radius_loc": blast_radius_loc,
        "downstream_reach": downstream_reach,
    }


def _build_depth_profile(files: Sequence[Mapping[str, Any]]) -> dict[str, object]:
    """Build topological import-depth strata (``L0..Lmax``) over measured SLOC by family."""
    if not files:
        return {
            "labels": [],
            "total_files": [],
            "total_code_lines": [],
            "unmeasured_files": [],
            "series": [],
        }

    max_layer = max(int(f["layer"]) for f in files)
    if max_layer < MAX_DEPTH_BINS:
        n_bins = max_layer + 1
        labels = [f"L{b}" for b in range(n_bins)]
    else:
        n_bins = MAX_DEPTH_BINS
        labels = [*(f"L{b}" for b in range(MAX_DEPTH_BINS - 1)), f"L{MAX_DEPTH_BINS - 1}+"]

    total_files = [0] * n_bins
    total_code_lines = [0] * n_bins
    unmeasured_files = [0] * n_bins
    fam_bins: dict[str, list[int]] = {}
    fam_totals: Counter[str] = Counter()

    for f in files:
        b = min(n_bins - 1, max(0, int(f["layer"])))
        total_files[b] += 1
        cl = f["code_lines"]
        if cl is None:
            unmeasured_files[b] += 1
            continue
        cl_int = int(cl)
        total_code_lines[b] += cl_int
        fam = str(f["family"])
        arr = fam_bins.setdefault(fam, [0] * n_bins)
        arr[b] += cl_int
        fam_totals[fam] += cl_int

    ranked_fams = [
        fam
        for fam, tot in sorted(fam_totals.items(), key=lambda kv: (-kv[1], kv[0]))
        if fam != "other" and tot > 0
    ]
    top_fams = ranked_fams[:MAX_DEPTH_SERIES]
    top_set = set(top_fams)
    tail_fams = [fam for fam in sorted(fam_totals) if fam not in top_set and fam_totals[fam] > 0]

    series: list[dict[str, object]] = [
        {
            "id": fam,
            "distribution_key": f"family:{fam}",
            "values": fam_bins[fam],
        }
        for fam in top_fams
    ]
    if tail_fams:
        other_vals = [sum(fam_bins[fam][b] for fam in tail_fams) for b in range(n_bins)]
        if any(v > 0 for v in other_vals):
            series.append(
                {
                    "id": "other",
                    "distribution_key": "other",
                    "values": other_vals,
                }
            )

    return {
        "labels": labels,
        "total_files": total_files,
        "total_code_lines": total_code_lines,
        "unmeasured_files": unmeasured_files,
        "series": series,
    }


def _build_audit(files: Sequence[Mapping[str, Any]]) -> dict[str, object]:
    """Compute structural hotspots over the full selected graph population."""

    def _effective_lines(f: Mapping[str, Any]) -> int:
        if f["code_lines"] is not None:
            return int(f["code_lines"])
        if f["physical_lines"] is not None:
            return int(f["physical_lines"])
        return 0

    tangle_hotspots = sorted(
        (
            {
                "path": f["path"],
                "served_path": f["served_path"],
                "group": f["group"],
                "family": f["family"],
                "in_degree": f["in_degree"],
                "out_degree": f["out_degree"],
                "tangle_index": f["tangle_index"],
                "blast_radius": f["blast_radius"],
                "code_lines": f["code_lines"],
                "physical_lines": f["physical_lines"],
                "symbol_count": f["symbol_count"],
                "layer": f["layer"],
            }
            for f in files
            if f["role"] == "authored-source"
            and int(f["in_degree"]) >= 3
            and int(f["out_degree"]) >= 3
            and _effective_lines(f) >= TANGLE_HOTSPOT_MIN_LINES
        ),
        key=lambda x: (-int(x["tangle_index"]), -int(x["code_lines"] or 0), str(x["path"])),
    )[:MAX_AUDIT_ITEMS]

    monoliths = sorted(
        (
            {
                "path": f["path"],
                "served_path": f["served_path"],
                "group": f["group"],
                "family": f["family"],
                "code_lines": f["code_lines"],
                "physical_lines": f["physical_lines"],
                "symbol_count": f["symbol_count"],
                "in_degree": f["in_degree"],
                "out_degree": f["out_degree"],
                "layer": f["layer"],
            }
            for f in files
            if bool(f["is_monolith"])
        ),
        key=lambda x: (-int(x["physical_lines"] or 0), -int(x["code_lines"] or 0), str(x["path"])),
    )[:MAX_AUDIT_ITEMS]

    high_blast_radius = sorted(
        (
            {
                "path": f["path"],
                "served_path": f["served_path"],
                "group": f["group"],
                "family": f["family"],
                "blast_radius": f["blast_radius"],
                "blast_radius_loc": f["blast_radius_loc"],
                "in_degree": f["in_degree"],
                "out_degree": f["out_degree"],
                "code_lines": f["code_lines"],
                "physical_lines": f["physical_lines"],
                "layer": f["layer"],
            }
            for f in files
            if f["role"] == "authored-source" and int(f["blast_radius"]) >= 5
        ),
        key=lambda x: (-int(x["blast_radius"]), -int(x["in_degree"]), str(x["path"])),
    )[:MAX_AUDIT_ITEMS]

    isolated_heavyweights = sorted(
        (
            {
                "path": f["path"],
                "served_path": f["served_path"],
                "group": f["group"],
                "family": f["family"],
                "code_lines": f["code_lines"],
                "physical_lines": f["physical_lines"],
                "symbol_count": f["symbol_count"],
            }
            for f in files
            if f["role"] == "authored-source"
            and int(f["in_degree"]) == 0
            and int(f["out_degree"]) == 0
            and not bool(f["is_wrapper"])
            and _effective_lines(f) >= ISOLATED_HEAVYWEIGHT_MIN_LINES
        ),
        key=lambda x: (-int(x["code_lines"] or x["physical_lines"] or 0), str(x["path"])),
    )[:MAX_AUDIT_ITEMS]

    by_group: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for f in files:
        if f["role"] == "authored-source":
            by_group[str(f["group"])].append(f)
    wrapper_ceremony: list[dict[str, Any]] = []
    for grp, gfiles in sorted(by_group.items()):
        wrappers = [f for f in gfiles if bool(f["is_wrapper"])]
        runtime = [f for f in gfiles if not bool(f["is_wrapper"])]
        if len(wrappers) >= 4 and len(wrappers) / max(1, len(runtime)) >= 0.75:
            wrapper_ceremony.append(
                {
                    "group": grp,
                    "wrapper_files": len(wrappers),
                    "runtime_files": len(runtime),
                    "ratio": round(len(wrappers) / max(1, len(runtime)), 2),
                    "targets": [str(f["path"]) for f in wrappers[:15]],
                }
            )
    wrapper_ceremony.sort(
        key=lambda x: (-float(x["ratio"]), -int(x["wrapper_files"]), str(x["group"]))
    )

    return {
        "tangle_hotspots": tangle_hotspots,
        "monoliths": monoliths,
        "high_blast_radius": high_blast_radius,
        "isolated_heavyweights": isolated_heavyweights,
        "wrapper_ceremony": wrapper_ceremony[:6],
    }


def _disambig_annotation_id(prefix: str, rel_path: str, base_counts: Counter[str]) -> str:
    base = posixpath.basename(rel_path)
    if base_counts[base] <= 1:
        return f"{prefix}-{base}"
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", rel_path).strip("-")
    return f"{prefix}-{slug}"


def _build_annotations(
    files: Sequence[Mapping[str, Any]],
    audit: Mapping[str, Any],
    cycles: Sequence[Sequence[str]],
) -> list[dict[str, object]]:
    """Generate zero-overlay Tier-2 Spatial Review Lens annotations from measured graph facts."""
    annotations: list[dict[str, object]] = []
    annotated_single_paths: set[str] = set()

    # 1. Circular code dependency SCCs
    if cycles:
        cyc_paths = [p for comp in cycles for p in comp]
        annotations.append(
            {
                "id": "h-code-cycles",
                "scope": "cluster",
                "targets": cyc_paths[:15],
                "posture": "boundary-friction",
                "provenance": "measured",
                "title": (
                    f"{len(cycles)} circular code dependency "
                    f"{'cycle' if len(cycles) == 1 else 'cycles'} across {len(cyc_paths)} files"
                ),
                "observation": (
                    f"{len(cyc_paths)} source files form {len(cycles)} strongly connected "
                    "import cycle(s)."
                ),
                "why_it_matters": (
                    "Circular imports blur layering boundaries, complicate isolated testing, "
                    "and widen change blast radius."
                ),
                "evidence": f"{len(cycles)} SCC(s) · {len(cyc_paths)} cyclic files",
            }
        )

    # 2. Top 4 high-tangle hubs
    raw_tangles: Sequence[Mapping[str, Any]] = audit.get("tangle_hotspots") or ()
    tangle_items = list(raw_tangles)[:4]
    tangle_bases = Counter(posixpath.basename(str(item["path"])) for item in tangle_items)
    for th in tangle_items:
        tp = str(th["path"])
        base = posixpath.basename(tp)
        annotated_single_paths.add(tp)
        loc_desc = (
            f"{int(th['code_lines']):,} code lines"
            if th["code_lines"] is not None
            else f"{int(th['physical_lines'] or 0):,} physical lines"
        )
        annotations.append(
            {
                "id": _disambig_annotation_id("h-tangle", tp, tangle_bases),
                "scope": "file",
                "targets": [tp],
                "posture": "structural-note",
                "provenance": "heuristic",
                "title": f"High-centrality hub: {base} (in×out = {th['tangle_index']})",
                "observation": (
                    f"Connects {th['in_degree']} incoming callers and {th['out_degree']} outgoing "
                    f"dependencies across {loc_desc}."
                ),
                "why_it_matters": (
                    "High fan-in combined with high fan-out marks either an essential orchestrator "
                    "or mixed responsibilities worth splitting."
                ),
                "evidence": (
                    f"in={th['in_degree']} · out={th['out_degree']} · "
                    f"blast={th['blast_radius']} · {loc_desc}"
                ),
            }
        )

    # 3. Top 3 monoliths not already highlighted as tangle hubs
    mono_items = [
        m for m in audit.get("monoliths", ()) if str(m["path"]) not in annotated_single_paths
    ][:3]
    mono_bases = Counter(posixpath.basename(str(item["path"])) for item in mono_items)
    for mono in mono_items:
        mp = str(mono["path"])
        base = posixpath.basename(mp)
        annotated_single_paths.add(mp)
        cl = mono["code_lines"]
        pl = int(mono["physical_lines"] or 0)
        measure = (
            f"{int(cl):,} code lines ({pl:,} physical)"
            if cl is not None
            else f"{pl:,} physical lines"
        )
        annotations.append(
            {
                "id": _disambig_annotation_id("h-monolith", mp, mono_bases),
                "scope": "file",
                "targets": [mp],
                "posture": "possible-accidental",
                "provenance": "measured",
                "title": f"Large module: {base}",
                "observation": f"Spans {measure} with {mono['symbol_count']} declared symbols.",
                "why_it_matters": (
                    "Very large modules concentrate review surface and merge conflicts; "
                    "cohesive submodules are easier to reason about."
                ),
                "evidence": (
                    f"{measure} · {mono['symbol_count']} symbols · "
                    f"in={mono['in_degree']} · out={mono['out_degree']}"
                ),
            }
        )

    # 4. Top 3 high blast-radius bedrock/core chokepoints
    bedrock_items = [
        b
        for b in audit.get("high_blast_radius", ())
        if int(b["in_degree"]) >= 3 and str(b["path"]) not in annotated_single_paths
    ][:3]
    bedrock_bases = Counter(posixpath.basename(str(item["path"])) for item in bedrock_items)
    for br in bedrock_items:
        bp = str(br["path"])
        base = posixpath.basename(bp)
        annotated_single_paths.add(bp)
        annotations.append(
            {
                "id": _disambig_annotation_id("h-bedrock", bp, bedrock_bases),
                "scope": "file",
                "targets": [bp],
                "posture": "essential-core",
                "provenance": "measured",
                "title": f"Core chokepoint: {base}",
                "observation": (
                    f"Transitively depended on by {br['blast_radius']} files at layer L{br['layer']} "
                    f"({br['in_degree']} direct importers)."
                ),
                "why_it_matters": (
                    "Changes to high-blast-radius foundations ripple widely across the repository; "
                    "keep its interface small and well-tested."
                ),
                "evidence": (
                    f"blast={br['blast_radius']} files · in={br['in_degree']} · "
                    f"out={br['out_degree']} · L{br['layer']}"
                ),
            }
        )

    # 5. Wrapper ceremony clusters
    for wc in list(audit.get("wrapper_ceremony", ()))[:2]:
        grp = str(wc["group"])
        targets = list(wc["targets"])
        if not targets:
            continue
        annotations.append(
            {
                "id": f"h-ceremony-{re.sub(r'[^A-Za-z0-9._-]+', '-', grp).strip('-')}",
                "scope": "cluster",
                "targets": targets,
                "posture": "possible-accidental",
                "provenance": "heuristic",
                "title": f"Wrapper ceremony in {grp}/ ({wc['wrapper_files']}:{wc['runtime_files']})",
                "observation": (
                    f"{wc['wrapper_files']} thin barrel/declaration wrappers sit beside "
                    f"{wc['runtime_files']} runtime files."
                ),
                "why_it_matters": (
                    "Heavy re-export or shim layers increase directory noise and can drift "
                    "from underlying implementations."
                ),
                "evidence": f"{wc['ratio']}x wrapper-to-runtime ratio",
            }
        )

    # 6. Isolated heavyweights
    iso_items = [
        iso
        for iso in audit.get("isolated_heavyweights", ())
        if str(iso["path"]) not in annotated_single_paths
    ][:2]
    iso_bases = Counter(posixpath.basename(str(item["path"])) for item in iso_items)
    for iso in iso_items:
        ip = str(iso["path"])
        base = posixpath.basename(ip)
        annotated_single_paths.add(ip)
        loc_desc = (
            f"{int(iso['code_lines']):,} code lines"
            if iso["code_lines"] is not None
            else f"{int(iso['physical_lines'] or 0):,} physical lines"
        )
        annotations.append(
            {
                "id": _disambig_annotation_id("h-isolated", ip, iso_bases),
                "scope": "file",
                "targets": [ip],
                "posture": "verification-gap",
                "provenance": "heuristic",
                "title": f"Isolated heavyweight: {base}",
                "observation": (
                    f"Substantial standalone module ({loc_desc}, {iso['symbol_count']} symbols) "
                    "with 0 resolved internal import edges."
                ),
                "why_it_matters": (
                    "Large zero-edge files may be CLI entrypoints, dynamically loaded modules, "
                    "or unused code worth verifying."
                ),
                "evidence": f"in=0 · out=0 · {loc_desc} · {iso['symbol_count']} symbols",
            }
        )

    annotations.sort(
        key=lambda a: (
            _POSTURE_RANK.get(str(a["posture"]), 9),
            str(a["id"]),
        )
    )
    return annotations[:MAX_ANNOTATIONS]


def _classify_region(in_deg: int, out_deg: int, scc_id: int | None) -> GraphRegion:
    if scc_id is not None:
        return "cycle"
    if in_deg == 0 and out_deg == 0:
        return "halo"
    if in_deg == 0:
        return "entry"
    if out_deg == 0:
        return "bedrock"
    return "nucleus"


__all__ = [
    "BARCODE_BUCKETS",
    "BLAST_RADIUS_MAX_HOPS",
    "DEFAULT_MAX_GRAPH_FILES",
    "DEFAULT_MAX_SYMBOLS_PER_FILE",
    "GRAPH_EXTENSIONS",
    "GRAPH_LANGUAGES",
    "GRAPH_LANGUAGE_ALIASES",
    "ISOLATED_HEAVYWEIGHT_MIN_LINES",
    "MAX_ANNOTATIONS",
    "MAX_AUDIT_ITEMS",
    "MAX_CYCLES",
    "MAX_DEPTH_BINS",
    "MAX_DEPTH_SERIES",
    "MAX_EXTERNAL_DEPS",
    "MAX_GRAPH_FILES",
    "MAX_SYMBOLS_PER_FILE",
    "MONOLITH_MIN_PHYSICAL_LINES",
    "SUPPORTED_GRAPH_SCHEMAS",
    "TANGLE_HOTSPOT_MIN_LINES",
    "AnnotationPosture",
    "AnnotationScope",
    "BowtieShell",
    "FileMetricsHint",
    "FileRole",
    "GraphAccumulator",
    "GraphLanguage",
    "GraphRegion",
    "UnsupportedGraphSchemaError",
    "classify_file_role",
    "classify_module_group",
    "family_for_graph_language",
    "is_wrapper_file",
    "language_for_path",
    "parse_graph_languages",
]
