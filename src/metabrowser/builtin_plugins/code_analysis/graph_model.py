"""Streaming ``fdu.graph/1`` JSONL ingestion, edge resolution, and graph analytics.

Ingests ``fdu --extract=graph --format=jsonl`` records line by line without retaining raw
JSONL in memory, resolves written ``imports``, ``inherits``, and ``implements`` targets
across Python, JavaScript/JSX, TypeScript/TSX, Rust, and Lean 4 into file-level internal
dependency edges, runs iterative Tarjan strongly connected component analysis, computes
bounded upstream blast radius and downstream reachability, and builds bounded per-file
symbol arrays and fixed-bucket symbol-DNA barcodes for the Code Analysis visualizations.
"""

from __future__ import annotations

import json
import posixpath
from collections import Counter, defaultdict, deque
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
]
type GraphRegion = Literal["entry", "nucleus", "cycle", "bedrock", "halo"]

GRAPH_LANGUAGES: Final[tuple[GraphLanguage, ...]] = (
    "python",
    "javascript",
    "jsx",
    "typescript",
    "tsx",
    "rust",
    "lean",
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

# Symbol-DNA barcode bucket codes (priority order when multiple symbols share a bucket):
#   0 = empty, 1 = class/struct/interface/trait/enum, 2 = function,
#   3 = method/constructor, 4 = constant/field/variable, 5 = type_alias/other
_BARCODE_KIND_CODE: Final[dict[str, int]] = {
    "class": 1,
    "interface": 1,
    "struct": 1,
    "trait": 1,
    "enum": 1,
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
    {"class", "interface", "struct", "trait", "enum"}
)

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
    """Optional SLOC/size hints supplied from ``fdu.report/14`` for one file."""

    code_lines: int | None = None
    comment_lines: int | None = None
    blank_lines: int | None = None
    physical_lines: int | None = None
    bytes: int = 0
    allocated: int = 0
    file_type: str | None = None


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
    bytes: int = 0
    allocated: int = 0
    symbol_count: int = 0
    max_line: int = 0
    symbols: list[_RawSymbol] = field(default_factory=list)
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


class GraphAccumulator:
    """Streaming accumulator for one or more ``fdu.graph/1`` JSONL runs."""

    def __init__(self, *, max_symbols_per_file: int = DEFAULT_MAX_SYMBOLS_PER_FILE) -> None:
        self._max_symbols_per_file = max_symbols_per_file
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
    ) -> _RawFile:
        existing = self._files.get(rel_path)
        if existing is not None:
            return existing
        rec = _RawFile(
            path=rel_path,
            language=language_for_path(rel_path),
            bytes=size_bytes,
            allocated=allocated,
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
        if language and rec.language is None:
            rec.language = language
        rec.symbol_count += 1
        if end_line > rec.max_line:
            rec.max_line = end_line
        code = _barcode_code(kind)
        rec.barcode_spans.append((start_line, end_line, code))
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
        self._raw_edges.append((source_path, kind, language, target))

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
        def measured_sloc(path: str) -> int:
            hint = metrics.get(path)
            return hint.code_lines if hint and hint.code_lines is not None else 0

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
        kept_paths = ranked_paths[:max_files]
        kept_set = set(kept_paths)

        # Bounded BFS for upstream blast radius and downstream reachability on full graph.
        blast_by_file: dict[str, int] = {}
        reach_by_file: dict[str, int] = {}
        for path in kept_paths:
            blast_by_file[path] = _bounded_bfs_count(path, in_adj, BLAST_RADIUS_MAX_HOPS)
            reach_by_file[path] = _bounded_bfs_count(path, out_adj, BLAST_RADIUS_MAX_HOPS)

        # Build bounded file records and subdirectory roll-ups.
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
        region_counts: Counter[str] = Counter()
        total_symbols = 0

        # Graph totals describe the selection. Only the detailed records and their
        # directory roll-ups are limited to the displayed files.
        for path in ranked_paths:
            rec = source_files[path]
            in_deg = len(in_adj[path])
            out_deg = len(out_adj[path])
            scc_id = scc_by_file.get(path)
            region = _classify_region(in_deg, out_deg, scc_id)
            region_counts[region] += 1
            total_symbols += rec.symbol_count
            if path not in kept_set:
                continue

            hint = metrics.get(path)
            code_lines = hint.code_lines if hint and hint.code_lines is not None else None
            comment_lines = hint.comment_lines if hint and hint.comment_lines is not None else None
            blank_lines = hint.blank_lines if hint and hint.blank_lines is not None else None
            physical_lines = (
                hint.physical_lines
                if hint and hint.physical_lines is not None
                else (rec.max_line if rec.max_line > 0 else None)
            )
            size_bytes = hint.bytes if hint and hint.bytes > 0 else rec.bytes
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
            if scc_id is not None:
                sd["cycle_files"] += 1

            files_out.append(
                {
                    "path": path,
                    "served_path": _join_served_path(served_base_path, path),
                    "dir": parent_dir,
                    "language": rec.language,
                    "bytes": size_bytes,
                    "allocated": allocated,
                    "code_lines": code_lines,
                    "comment_lines": comment_lines,
                    "blank_lines": blank_lines,
                    "physical_lines": physical_lines,
                    "in_degree": in_deg,
                    "out_degree": out_deg,
                    "coupling": in_deg + out_deg,
                    "blast_radius": blast_by_file[path],
                    "downstream_reach": reach_by_file[path],
                    "scc_id": scc_id,
                    "region": region,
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

        return {
            "schema": "metabrowser.code_analysis.graph/1",
            "fdu_schema": "fdu.graph/1",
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
            "supported_languages": list(GRAPH_LANGUAGES),
            "files": files_out,
            "edges": edges_out,
            "cycles": cycles_out,
            "external_deps": external_deps_out,
            "subdirectories": subdirectories_out,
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
            if schema != "fdu.graph/1":
                raise UnsupportedGraphSchemaError(f"unsupported fdu graph schema: {schema!r}")
            self._saw_header = True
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
                if self._allowed_files is not None and rel_path not in self._allowed_files:
                    return
                attrs = node.get("attrs")
                size_bytes = 0
                allocated = 0
                if isinstance(attrs, Mapping):
                    raw_size = attrs.get("size")
                    raw_alloc = attrs.get("allocated")
                    if isinstance(raw_size, int):
                        size_bytes = raw_size
                    if isinstance(raw_alloc, int):
                        allocated = raw_alloc
                self._file_key_to_path[key] = rel_path
                self._acc._register_file(
                    rel_path,
                    size_bytes=size_bytes,
                    allocated=allocated,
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
    """Resolve written targets in Python, JS/TS, Rust, and Lean 4 against indexed files."""

    def __init__(self, files: Mapping[str, _RawFile]) -> None:
        self._files = set(files)
        self._py_modules: dict[str, str] = {}
        self._lean_modules: dict[str, str] = {}
        self._rust_crate_roots: list[str] = []
        self._unique_type_symbols: dict[str, str | None] = {}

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

            for sym in rec.symbols:
                if sym.kind in _TYPE_ENTITY_KINDS:
                    if sym.name not in self._unique_type_symbols:
                        self._unique_type_symbols[sym.name] = path
                    elif self._unique_type_symbols[sym.name] != path:
                        self._unique_type_symbols[sym.name] = None

        self._rust_crate_roots.sort(key=lambda p: -len(p))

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


def _bounded_bfs_count(
    start: str,
    adj: Mapping[str, Sequence[str]],
    max_hops: int,
) -> int:
    visited: set[str] = {start}
    queue: deque[tuple[str, int]] = deque([(start, 0)])
    while queue:
        node, depth = queue.popleft()
        if depth >= max_hops:
            continue
        for nxt in adj.get(node, ()):
            if nxt not in visited:
                visited.add(nxt)
                queue.append((nxt, depth + 1))
    return len(visited) - 1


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
    "MAX_CYCLES",
    "MAX_EXTERNAL_DEPS",
    "MAX_GRAPH_FILES",
    "MAX_SYMBOLS_PER_FILE",
    "FileMetricsHint",
    "GraphAccumulator",
    "GraphLanguage",
    "GraphRegion",
    "UnsupportedGraphSchemaError",
    "language_for_path",
    "parse_graph_languages",
]
