---
type: is
id: is-01mb5epc5qzqdar8w3n8z0xdsv
title: Follow up on native setup and port recovery from the release review
kind: bug
status: open
priority: 2
version: 6
spec_path: TODO.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1356
    at: 2026-12-31T07:07:16.856Z
labels: []
dependencies: []
parent_id: is-01mb566n42rj23gsv8d3zq5wyg
created_at: 2026-12-31T07:05:40.787Z
updated_at: 2026-12-31T09:18:24.192Z
---
PR #1356 user requested a separate native owner. A7 covers reporting denied deletion during Clear Recent, expiry or legacy migration and retrying cleanup. A8 covers a development CLI with the expected minor but missing --builtins-only support, including saved installations. Optional A14 covers bounded retry after a failed network warmup. Pair with mb-xrzg and mb-ul67. The setup list and uv wording are the follow-up owner’s work.

## Notes

Status update after PR #1359 and PR #1356 merged to main: Places looked and uv wording shipped in #1359 (89a19a6d2); C1 (fdu trust against final selection) and E1 (setup manual check links) shipped in #1356 (0587f580e). Remaining open items in mb-q6kb: A7 (StickyPortStore denied deletion error reporting/retry), A8 (--builtins-only probe for older dev CLIs), and optional A14 (FontWarmup bounded retry after failed network warmup).
