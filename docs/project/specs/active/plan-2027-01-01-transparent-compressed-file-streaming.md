# Feature: Transparent Streaming and Viewing for Individually Compressed Files

**Date:** 2027-01-01 (last updated 2027-01-01)

**Author:** Joshua Levy (github.com/jlevy) with LLM assistance

**Status:** Phase 1 complete on `feat/compressed-file-streaming`; Phase 2 planned

## Overview

Teams commonly store text, logs, structured data, documents, and media as individually
compressed files at rest—for example `.md.zst`, `.json.zst`, `.yaml.bz2`, `.csv.xz`,
`.jsonl.zst`, `.patch.gz`, `.html.zst`, `.svg.zst`, or `.pdf.zst`—to achieve 5x–50x
storage savings while keeping each file independently addressable and streamable.

Whenever a compressed file wraps a format Metabrowser already renders, Metabrowser
should open, classify, and stream it seamlessly through the same viewers as its plain
counterpart, without conflating single-file compression with multi-file container
archives (`.zip`, `.tar`, `.tar.gz`, `.tar.zst`, tracked separately under epic
`mb-p7ts`).

This plan generalizes Metabrowser’s `ArtifactPath` layer (`src/metabrowser/gz_io.py`)
into a single bounded five-codec streaming registry (`.gz`, `.zst`, `.zlib`, `.bz2`,
`.xz`), eliminates hardcoded two-codec assumptions across Python and JavaScript, removes
eager full-stream scans on bounded previews, fixes latent compressed-file boundary bugs,
and defines a clean Phase 2 aligning SoftSchema folder Table collections and Git pinned
revisions with transparent compression.

## Goals

- **Unified five-codec streaming in `gz_io.py`:** support `.gz` (`gzip`), `.zst`
  (`zstd`), `.zlib` (`zlib`), `.bz2` (`bzip2`), and `.xz` (`xz`) through one
  `CompressionCodec` registry with shared compressed-input, decompressed-output, and CPU
  resource bounds.
- **Zero-duplication codec metadata:** inject codec suffixes, canonical names, and
  single-character tree glyphs from `gz_io.py` through `settings.py` into
  `METABROWSER_SETTINGS`, eliminating hardcoded `(".gz", ".zlib")` lists and glyph
  ternaries in Python and browser code.
- **Clean single-file vs.
  container-archive seam:** unwrap only stacked-suffix single files whose inner name is
  a non-archive, non-compressed file (or a known extensionless source basename such as
  `Makefile.zst`), leaving `.tar.gz`, `.tar.zst`, `.tar.bz2`, `.tar.xz`, bare
  `.zst`/`.gz`, and double-compressed `.md.zst.zst` opaque for future archive browsing
  (`mb-p7ts`).
- **Non-eager bounded previews and raw-bytes escape hatch:** stop decompressing entire
  compressed files upfront during `/api/file` preview opens, generalize `/raw` HTTP
  `Content-Encoding` passthrough across codecs (`gzip`, `zstd`), and add `/raw?raw=1`
  (with optional `&download=1`) plus file-header uncompressed-size and raw-download UX.
- **Seamless plugin and agent alignment:** fix `TableHandle._local_path` for compressed
  files, enable single-file SoftSchema `Record`/`Schema` tabs on compressed records, and
  route `agents` `.jsonl.zst` reading through `ArtifactPath` (staying compatible with
  the agents Phase 4 `backports.zstd==1.9.0` pin and helpers under `mb-j6jn`).
- **Phase 2 collection and Git pin parity:** bring compressed records into SoftSchema
  folder Table collections (via a small first-party `softschema` update after the
  SoftSchema discovery and warm-cache fix `mb-p21l` merges) and extend bounded streaming
  decompression to pinned Git revisions.

## Non-Goals

- **Multi-file archive browsing** (`.zip`, `.jar`, `.whl`, `.epub`, `.tar`, `.tar.*`).
  Those remain opaque archive/binary files in this plan and belong to the separate
  archive browsing effort (`mb-p7ts`).
- **Brotli (`.br`) in Phase 1.** Unlike `.bz2` and `.xz` (stdlib) and `.zst` (stdlib on
  3.14+ with already-vetted `backports.zstd==1.9.0` on 3.12–3.13), Brotli needs a new
  third-party dependency and waits for concrete demand (`mb-min4`).
- **Live tailing (`/api/stream`) of compressed files.** Compressed artifacts are sealed
  write-once files and continue to return HTTP 400 on `/api/stream`.
- **Changing `File Rollup Format` compound-extension keys.** Tree nodes keep `ext`
  (`derive_ext`, e.g., `.md.zst` or `.tar.zst`) for rollup conformance while using
  `logical_ext` (`.md`) for viewer and icon dispatch.

## Background

Issue [#1445](https://github.com/jlevy/metabrowser/issues/1445) and roadmap beads
`mb-epis` / `mb-min4` capture the need for transparent `.zst` and single-file codec
support. Auditing the current implementation on `main` revealed six concrete gaps:

1. **Hardcoded two-codec branching:** `gz_io.py`, `file_extensions.py`, `server.py`,
   `static/app.js`, and `static/plugin-sdk-views.js` each hardcode `.gz`/`.zlib` logic,
   and `server.py` handles damaged gzip differently from damaged zlib in three branches.
2. **Archive misclassification:** `ArtifactPath.is_compressed` currently treats
   `archive.tar.gz` and bare `foo.gz` as transparently compressed, forcing full
   decompression scans on tarballs before discovering binary tar bytes.
3. **Eager double decompression in `api_file`:** `_api_file_impl` evaluates
   `artifact.logical_size` before reading the preview window, decompressing every
   compressed file twice and rejecting large compressed logs with 413 even when only the
   first preview chunk is requested.
4. **Latent `TableHandle._local_path` bug:** `table_source._local_path` returns the
   on-disk path even for compressed files, causing `SqliteSource` to hand raw compressed
   bytes directly to SQLite.
5. **SoftSchema `0.11.0` contract:** `softschema.collection._scan_reader` filters
   `file.path` strictly to `{".md", ".yaml", ".yml", ".json"}` and asserts
   `len(raw) == file.size` against `list_files()`. Single-file `Record` tabs can strip
   the codec suffix inside `_SingleRecordReader` immediately, while folder Table
   collections need a clean first-party `softschema` extension so directory listing
   stays O(`stat`).
6. **Git pin mismatch:** `git/content_routes.py` tags Git tree nodes with
   `ArtifactPath(Path(name))` (showing logical icons and badges), while
   `git/tree_source.py` (`blob_logical_ext`) and pin content routes do not decompress
   blobs.

## Design

### Approach

Map backward from the end-state: every core viewer (`markdown`, `text`, `structured`,
`delimited`, `unknown-jsonl`, `agent-log`, `event-log`, `diff`, `html`, `mermaid`,
`image`, `pdf`) already reads through `ArtifactPath`, `ContentRef`, or `/raw`. Replacing
per-codec branches in `gz_io.py` with one `CompressionCodec` table and fixing the four
boundary sites delivers seamless five-codec streaming across all of those viewers in a
single cohesive Phase 1 change.

To avoid merge friction with the agents Phase 4 branch
(`feat/agents-phase4-live-meter-and-stats`, `mb-j6jn`), Phase 1 adopts the exact
dependency pin (`backports.zstd>=1.9.0; python_version < '3.14'`), supply-chain review
record, `devtools/check_plugin_deps.py` backport handling, and public helper names
(`ZSTD_SUFFIX`, `is_zstd`, `compress_zstd`).

### Components

#### 1. Shared Codec Registry (`src/metabrowser/gz_io.py`)

Define a frozen `CompressionCodec` dataclass:

| Field | Purpose |
| --- | --- |
| `suffix` | Lowercase on-disk extension (`.gz`, `.zst`, `.zlib`, `.bz2`, `.xz`) |
| `name` | Canonical envelope tag (`gzip`, `zstd`, `zlib`, `bzip2`, `xz`) |
| `glyph` | Single-character `.compression-badge` icon (`G`, `Z`, `L`, `B`, `X`) |
| `label` | Human-readable file-header badge label (`Gzip`, `Zstd`, `Zlib`, `Bzip2`, `XZ`) |
| `http_encoding` | RFC 9110 `Content-Encoding` token (`gzip`) or `None` |
| `raw_mime_type` | MIME type returned when serving unmodified bytes via `/raw?raw=1` |

Registered codecs:

- **`.gz` (`gzip`, `G`, `Content-Encoding: gzip`):** stdlib `gzip.GzipFile` wrapped by
  `_BoundedCompressedReader` + `_BoundedStreamReader`.
- **`.zst` (`zstd`, `Z`, no HTTP passthrough):** stdlib `compression.zstd` on Python
  3.14+ and `backports.zstd==1.9.0` on Python 3.12–3.13, wrapped by
  `_BoundedCompressedReader` + `_BoundedStreamReader` with an explicit window-memory cap
  (`ARTIFACT_MAX_ZSTD_WINDOW_LOG`) and concurrency slot cap.
  Supports concatenated frames and rejects empty, truncated, or trailing-garbage
  streams. HTTP `Content-Encoding: zstd` passthrough is disabled because browsers enforce
  RFC 9659’s 8 MiB window cap and fail on valid high-window frames; `/raw` serves
  bounded identity bytes with strong `ETag` and `Content-Length` instead.
- **`.zlib` (`zlib`, `L`, no HTTP passthrough):** incremental `zlib.decompressobj()`
  under `_BoundedDecompressorReader` with `max_length`.
- **`.bz2` (`bzip2`, `B`, no HTTP passthrough):** incremental `bz2.BZ2Decompressor()`
  under `_BoundedDecompressorReader` with `max_length` (supporting multi-stream bzip2
  and rejecting trailing garbage or truncated streams).
- **`.xz` (`xz`, `X`, no HTTP passthrough):** incremental
  `lzma.LZMADecompressor(memlimit=ARTIFACT_MAX_LZMA_MEMLIMIT_BYTES)` under
  `_BoundedDecompressorReader` with `max_length` (supporting multi-stream xz and
  rejecting trailing garbage or truncated streams).

**Stacked-suffix single-file guard:** `ArtifactPath._codec` resolves a codec only when:

1. The outer suffix matches a registered codec in `CODECS`, and
2. Stripping that outer suffix leaves an inner name whose extension is non-empty (or
   whose lowercased basename is in `SYNTAX_LANGUAGE_BY_BASENAME`, e.g., `Makefile.zst`),
   and
3. That inner extension is not in `_NON_STREAMABLE_INNER_EXTS` (multi-file container
   archives `.tar`, `.cpio`, `.pax`, `.ar`, `.zip`, `.jar`, `.war`, `.ear`, `.aar`,
   `.apk`, `.ipa`, `.whl`, `.egg`, `.nupkg`, `.vsix`, `.xpi`, `.epub`, `.docx`, `.xlsx`,
   `.pptx`, `.odt`, `.ods`, `.odp`, `.kmz`, `.7z`, `.rar`, `.iso`, `.dmg`, `.cab`,
   `.deb`, `.rpm`, `.asar`) and not a compression suffix (`.gz`, `.zst`, `.zlib`,
   `.bz2`, `.xz`, `.br`, `.lz4`, `.lz`, `.lzma`, `.z`, `.tgz`, `.tbz2`, `.txz`,
   `.tzst`).

Files excluded by this guard report `is_compressed == False`, `compression is None`, and
their real on-disk extension and size.

#### 2. Settings and Browser Wiring (`file_extensions.py`, `settings.py`, `static/`)

- `file_extensions.syntax_language_for_path` strips any suffix in
  `gz_io.COMPRESSED_SUFFIXES` (preserving archive-exclusion semantics via
  `ArtifactPath`).
- `settings.client_settings_dict()` exports `COMPRESSION_CODECS` (mapping codec `name`
  to `{suffix, glyph, label}` from `gz_io.serialize_compression_codecs()`).
- `static/app.js` replaces `COMPRESSION_SUFFIX_BY_FORMAT` and the `"G" / "Z"` glyph
  ternary with lookups against `METABROWSER_SETTINGS.COMPRESSION_CODECS`.
- `static/plugin-sdk-views.js` replaces `[".gz", ".zlib"]` in `langForPath` with the
  injected codec suffixes.
- `static/view-header.js` renders the codec label pill (`.badge-compressed`), appends
  the uncompressed size beside the on-disk size when `size_uncompressed` is present
  (e.g., `18 KB (240 KB uncompressed)` or compact `18 KB → 240 KB` with tooltip), and
  renders a compact raw-file download button pointing to
  `/raw?path=...&raw=1&download=1`.

#### 3. Non-Eager Preview Streaming & Generalized `/raw` (`src/metabrowser/server.py`)

- **`_api_file_impl`:** Stop calling `artifact.logical_size` upfront before opening a
  compressed file.
  - Text preview: `_read_artifact_text_chunk` reads `offset + limit + 1` bytes in one
    pass. When `text_offset == 0` and `not content_has_more`, `bytes_read` is the exact
    `size_uncompressed` at zero extra cost.
    When `content_has_more` is `True`, return the bounded preview immediately with
    `content_truncated: true` and no full-stream scan.
  - JSONL preview: `parse_jsonl_file_cached` already streams in one pass; attach
    `size_uncompressed` from its decoded byte count when the read completed without
    truncation.
  - Image / PDF / binary files: do not require an eager full-file decompression scan on
    `/api/file`; the viewer fetches bytes through `/raw` or bounded `ContentRef` reads.
  - Consistent fail-closed errors: remove `if artifact.is_gzip:` special-casing in
    `_api_file_impl` and `_api_kpress_render_impl` so every codec maps
    `ArtifactCompressionError` to a structured error response consistently.
- **`/raw` and `/raw/{path}`:**
  - Generalize `_accepts_gzip` into `_accepts_encoding(accept_encoding, token)`.
  - Pass through on-disk bytes with `Content-Encoding: gzip` and `Vary: Accept-Encoding`
    only in trusted mode (`active_content`) within `ARTIFACT_MAX_COMPRESSED_BYTES` when
    the client accepts `gzip`; under `--untrusted` and for `.zst`/`.bz2`/`.xz`/`.zlib`,
    stream-decompress under `ArtifactPath.open_binary` bounds with strong `ETag`,
    `Content-Length`, and `304` validation.
  - Add `?raw=1` query switch to return exact unmodified on-disk bytes (exempted from
    outer `TimedGZipMiddleware`, no `Content-Encoding`, `Content-Type` from
    `codec.raw_mime_type` or `application/octet-stream`), plus `&download=1` to include
    a sanitized `Content-Disposition: attachment; filename="..."` header.

#### 4. Plugin Boundary Alignments

- **`src/metabrowser/table_source.py` (`_local_path`):** Return `None` when
  `ArtifactPath(target).is_compressed` so `SqliteSource` and future `local_path` table
  adapters never open compressed bytes directly on disk.
- **`src/metabrowser/builtin_plugins/softschema/routes.py`:** Strip any recognized
  single-file codec suffix from `record_rel` when constructing `_SingleRecordReader`
  while keeping the real on-disk `path` in the wire payload, so single-file SoftSchema
  `Record` and `Schema` tabs work immediately on `.md.zst`/`.yaml.zst`/`.json.zst`.
- **`src/metabrowser/builtin_plugins/agents/`:** Route `JsonlReader` through
  `ArtifactPath.open_binary`, remove `.zst` skips in `claude.py` and `codex.py`, retire
  the obsolete `agent-thread` binary fallback for `rollout-*.jsonl.zst` on `main` (which
  otherwise becomes unreachable once `.jsonl.zst` classifies as `agent-log`, tripping
  `devtools/check_parity.py`), and update `tests/agents_synthetic_home.py` to emit real
  Zstandard frames via `compress_zstd`.

#### 5. Phase 2: SoftSchema Folder Collections & Git Pin Parity

- **SoftSchema folder collections (after `mb-p21l` merges):**
  - Extend first-party `softschema` (`CollectionFile` / `_scan_reader`) with an optional
    logical extension or unknown decoded size mode so `list_files()` remains O(`stat`)
    and `read_file()` stays bounded by `max_file_bytes` and `max_total_bytes`.
  - Update `builtin_plugins/softschema/` (`offer.py`, `indexer.py`, `source.py`,
    `pinned_reader.py`) to match compressed record filenames via `gz_io` and stream
    bounded prefixes through `ArtifactPath.open_binary(source=...)` while preserving
    `O_NOFOLLOW | O_NONBLOCK` and `fstat` identity checks.
- **Git pin transparent decompression:**
  - Teach `git/tree_source.py` (`blob_logical_ext`) and `git/content_routes.py`
    (`git_revision_file`, `git_revision_raw`, `git_revision_kpress_render`) to reuse
    `gz_io`’s stream decompressors over bounded Git blob streams so committed `*.md.zst`
    / `*.jsonl.gz` files render identically on pins and PR trees.

### API Changes

- `/api/file` envelope:
  - `compression` may now take `"gzip"`, `"zstd"`, `"zlib"`, `"bzip2"`, or `"xz"`.
  - `size_uncompressed` is populated whenever the decoded stream completed within the
    read pass, and omitted when a large compressed file is served as a truncated bounded
    preview.
- `/raw` and `/raw/{path}`:
  - Keeps trusted-mode `Content-Encoding: gzip` passthrough within
    `ARTIFACT_MAX_COMPRESSED_BYTES`; serves bounded identity bytes (with `ETag`,
    `Content-Length`, and `304` revalidation) for `.zst` (avoiding browser RFC 9659 8
    MiB window failures), non-HTTP codecs (`.bz2`, `.xz`, `.zlib`), and all compressed
    files under `--untrusted`.
  - Adds query flags `raw=1` (serve exact unmodified on-disk compressed bytes without
    `Content-Encoding`, exempted from outer `TimedGZipMiddleware`) and `download=1`
    (attach `Content-Disposition: attachment` with the sanitized basename).
- `METABROWSER_SETTINGS`:
  - Adds `COMPRESSION_CODECS` (`dict[str, {suffix, glyph, label}]`).

## Implementation Plan

### Phase 1: Five-Codec Streaming, Safe Boundaries, and Header UX (Single PR)

- [x] **1.1 Codec registry and `backports.zstd` dependency:** Add
  `backports.zstd>=1.9.0; python_version < '3.14'` to `pyproject.toml` + `uv.lock`,
  record the supply-chain review in `SUPPLY-CHAIN-SECURITY.md`, update
  `devtools/check_plugin_deps.py`, refactor `src/metabrowser/gz_io.py` into the
  five-codec `CompressionCodec` registry with unified bounded readers and the
  single-file stacked-suffix guard.
- [x] **1.2 Server streaming, `/raw`, and plugin boundaries:** Remove eager upfront
  `logical_size` scan in `server.py` `_api_file_impl`, unify `ArtifactCompressionError`
  handling, generalize `/raw` `Content-Encoding` passthrough + `?raw=1`/`&download=1`,
  guard `table_source._local_path`, fix single-file SoftSchema `_SingleRecordReader`,
  and update `agents` (`readers.py`, `claude.py`, `codex.py`, `manifest.toml`,
  `index.js`, `session.js`) for transparent `.jsonl.zst`.
- [x] **1.3 Settings injection and browser UI:** Export `COMPRESSION_CODECS` from
  `settings.py`, update `file_extensions.py`, `static/app.js`,
  `static/plugin-sdk-views.js`, `static/types.d.ts`, and `static/view-header.js`
  (uncompressed size display + raw download affordance).
- [x] **1.4 Tests, goldens, and documentation:** Parameterize
  `tests/test_gzip_transparency.py` (and keep focused `tests/test_zstd_transparency.py`
  coverage) across all five codecs, viewers, resource bounds, corrupt/truncated/trailing
  streams, archive exclusions, non-eager large previews, `/raw?raw=1`, SQLite boundary,
  and single-file SoftSchema; update affected agent fixtures/goldens,
  `docs/reference-files.md`, `tests/test_user_guide_values.py`,
  `docs/project/architecture/arch-server-and-content.md`,
  `docs/project/architecture/arch-views-models-routes.md`, and
  `docs/project/architecture/arch-parity-registry.md`; pass `make verify`.

### Phase 2: SoftSchema Folder Collections and Git Pin Parity (Follow-Up PRs)

- [ ] **2.1 SoftSchema compressed folder collections:** Land the small first-party
  `softschema` `CollectionFile` compressed-record update and wire
  `builtin_plugins/softschema/` (`offer.py`, `indexer.py`, `source.py`,
  `pinned_reader.py`) after `mb-p21l` merges.
- [ ] **2.2 Git pin transparent decompression:** Extend `git/tree_source.py` and
  `git/content_routes.py` to stream-decompress compressed Git blobs through `gz_io`
  under shared resource bounds.

## Testing Strategy

- **Parameterized five-codec transparency matrix** (`.gz`, `.zst`, `.zlib`, `.bz2`,
  `.xz`): round-trip `/api/file` equivalence against plain files for Markdown, JSON,
  YAML, CSV, JSONL, diff/patch, HTML, Mermaid, SVG, and PDF.
- **Safety and malformed-stream tests (all five codecs):** compressed input limit (413),
  decompressed output bomb limit (413), CPU budget timeout (504), empty file, truncated
  stream, corrupt magic/CRC, trailing garbage bytes, and multi-frame/multi-stream
  concatenation (`.gz`, `.zst`, `.bz2`, `.xz`).
- **Archive-exclusion invariants:** `.tar.gz`, `.tar.zst`, `.tar.bz2`, `.tar.xz`,
  `.zip.gz`, bare `blob.zst`, bare `blob.gz`, `double.md.zst.zst`, and
  `double.md.gz.zst` stay `is_compressed == False` and trigger zero decompression on
  `/api/file`.
- **Non-eager preview invariant:** a compressed file whose full uncompressed payload
  exceeds a tight preview budget (or full-stream cap) opens its first bounded text
  preview chunk cleanly without scanning the whole stream.
- **`/raw` contracts:** trusted-mode `Content-Encoding: gzip` passthrough when accepted
  within compressed-size bounds, bounded identity stream decompression with `ETag` and
  `Content-Length` for `.zst`, `.bz2`, `.xz`, `.zlib`, and all compressed files under
  `--untrusted`, and `?raw=1` / `&download=1` returning byte-identical on-disk
  compressed bytes exempted from outer `TimedGZipMiddleware`.
- **Plugin boundary tests:** `TableHandle._local_path` returns `None` for compressed
  `.sqlite.zst`/`.db.gz`; single-file SoftSchema `describe` validates `.md.zst` and
  `.yaml.zst`; `agents` reads real `.jsonl.zst` transcripts cleanly.
- **Browserless DOM & CLI goldens:** tree icon + codec glyph rendering, header
  uncompressed-size + raw download button, `metab show` / `metab api` goldens,
  `tests/test_user_guide_values.py`, `tests/test_docs_discipline.py`,
  `devtools/check_parity.py`, and full `make verify`.

## Rollout Plan

1. Land Phase 1 on `main` as one reviewed PR from `feat/compressed-file-streaming` with
   full `make verify` and green CI (`ci-ok` and `macOS app`).
2. Rebase the agents Phase 4 branch (`mb-j6jn`) onto the landed `gz_io.py` and
   `backports.zstd` foundation.
3. After the SoftSchema discovery fix (`mb-p21l`) merges, execute Phase 2.1 (first-party
   `softschema` + SoftSchema folder collections) and Phase 2.2 (Git pin decompression)
   as focused follow-up PRs.

## Open Questions

Tentative decisions adopted in Phase 1 are tracked as open `tbd` decision beads under
the effort epic for post-implementation review:

1. **Codec tree glyphs:** tentative `G` (gzip), `Z` (zstd), `L` (zlib), `B` (bzip2), `X`
   (xz) so every badge remains one character inside the 7px `.compression-badge`.
2. **Extensionless basenames and compressed SQLite:** tentative unwrapping of
   `SYNTAX_LANGUAGE_BY_BASENAME` (`Makefile.zst`, `Gemfile.gz`, `Rakefile.bz2`) and
   returning `None` from `TableHandle._local_path` for compressed files so small
   `.sqlite.zst` files use the bounded copy path rather than crashing SQLite.
3. **Non-eager `size_uncompressed` vs.
   Zstd `Frame_Content_Size`:** tentative omission of upfront `logical_size` scans
   (exact `size_uncompressed` when EOF fits in one read, omitted on truncated large
   previews) rather than trusting single-frame Zstd headers.
4. **`/raw` passthrough under `--untrusted` and `?raw=1` flag naming:** tentative
   `gzip`/`zstd` passthrough matching existing gzip behavior and `?raw=1` +
   `&download=1` query parameters.

## References

- GitHub Issue [#1445](https://github.com/jlevy/metabrowser/issues/1445)
- Archive browsing design epic `mb-p7ts` (archive contents and browsing archives as
  folders)
- Agents Phase 4 work (`mb-j6jn`: live token meter, WAL stats rollups,
  `backports.zstd==1.9.0` vetting)
- SoftSchema discovery and warm-cache fixes (`mb-p21l`)
- [Server and Content](../../architecture/arch-server-and-content.md)
- [Views, Models, and Routes](../../architecture/arch-views-models-routes.md)
- [Supply-Chain Security](../../../../SUPPLY-CHAIN-SECURITY.md)
- Roadmap beads `mb-epis` and `mb-min4`

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
