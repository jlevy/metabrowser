---
type: is
id: is-01mb5epc5qzqdar8w3n8z0xdsv
title: Follow up on native setup and port recovery from the release review
kind: bug
status: open
priority: 2
version: 3
spec_path: TODO.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1356
    at: 2026-12-31T07:07:16.856Z
labels: []
dependencies: []
parent_id: is-01mb566n42rj23gsv8d3zq5wyg
created_at: 2026-12-31T07:05:40.787Z
updated_at: 2026-12-31T07:07:18.772Z
---
PR #1356 user requested a separate native owner. A7 covers reporting denied deletion during Clear Recent, expiry or legacy migration and retrying cleanup. A8 covers a development CLI with the expected minor but missing --builtins-only support, including saved installations. Optional A14 covers bounded retry after a failed network warmup. Pair with mb-xrzg and mb-ul67. The setup list and uv wording are the follow-up owner’s work.

## Notes

The user delegated the native follow-up to another agent. The separate worktree retains draft Places looked work. The release branch excludes the Places looked and uv wording changes. The reviewed runtime checklist should reuse the existing cb9-era app contract and preserve the offline guard.
