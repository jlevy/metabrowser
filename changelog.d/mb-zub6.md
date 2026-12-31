- **App contract:** The built-in `softschema` plugin now declares
  `requires = ["markdown", "structured", "table"]` in `metab plugins list --json`.

- Rebuilt the optional SoftSchema collection plugin cleanly on top of the shared Table
  and Structured primitives: honest bounded folder discovery (excluding schema files and
  prose false positives, sharded-directory sampling, scope-honest cache offers, unified
  gitignored-subtree scanning, and explicit hidden schema pointers), folder **Table**
  shortcut `V`, `$defs`/`$ref` resolution, scalar-list and list-of-reference chips,
  authored-order default columns, multi-key O(1) cross-table references, focused-folder
  first indexing, `GET /api/plugin/softschema/describe`, single-table auto-open with
  clean `#table` catalog URLs, bounded per-collection mounted-table LRU, Pause-safe
  external live updates, rich Collection Overview, layered Markdown/structured Record
  views, and standalone **Record** and **Schema** views on SoftSchema files (`mb-zub6`).
