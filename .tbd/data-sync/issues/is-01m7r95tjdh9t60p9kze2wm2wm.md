---
type: is
id: is-01m7r95tjdh9t60p9kze2wm2wm
title: Structured file view fails on YAML dates, binary, sets and non-finite numbers
kind: bug
status: closed
priority: 3
version: 3
labels: []
dependencies: []
parent_id: is-01m7wysdnvzch4gb5zvqwvn04e
review: null
created_at: 2026-11-18T21:32:02.497Z
updated_at: 2026-12-31T01:15:06.864Z
closed_at: 2026-12-31T01:15:06.864Z
close_reason: "Merged in PR #1342 (commit 817048f63ae069c83461f815179b510bb3640df2): JSONL/NDJSON TableSource, envelope-wrapped YAML/JSON record-list tables, and structured parser hardening; all 4 Round-1 reviews (A-D) addressed and 25/25 CI checks passed."
resolution: null
duplicate_of: null
---
Found by review D6 of PR #557. GET /api/plugin/structured/parsed answers plugin_error (TypeError: Object of type date is not JSON serializable) for a YAML file holding a date, and JSONResponse fails likewise on .inf, !!binary and !!set. The rendered diff (diff/structured_projection.py) reads YAML through the bounded loader (frontmatter_yaml.py) and coerces such values with json_safe_scalar, so Rendered draws a tree the file view cannot. Fix: read the file view's YAML through the same bounded loader and coercion, so the two views agree; this also covers the alias expansion of mb-7th1.
