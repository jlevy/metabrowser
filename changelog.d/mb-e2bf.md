- **App contract:** `metab plugins list --json` now reports
  `requires: ["agents", "table"]` for the built-in `unknown-jsonl` plugin, reflecting
  its new standalone `.jsonl`/`.ndjson` **Table** (`A`) view and `TableSource` adapter.

- Added standalone `.jsonl` and `.ndjson` table browsing (`unknown-jsonl` `TableSource`
  and **Table** `A` view) with measured streaming bounds, scalar-list and typed column
  inference, honest diagnostic rows for mixed malformed lines, and full precedence for
  specialized `agent-log` and `event-log` files.

- Added envelope-wrapped YAML and JSON record-list table support
  (`?table=<json-pointer>`) with compact inline sub-table previews and **Open as table**
  links in **Values**, unified multi-document YAML mapping streams across
  `projection_byte_limit`, suppressed oversized table offers above
  `STRUCTURED_PARSE_MAX_BYTES`, and hardened `structured/parser.py` for YAML dates,
  `!!binary`, `!!set`, non-finite numbers, deep nesting, and alias expansion.
