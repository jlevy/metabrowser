---
type: is
id: is-01mba6nws8dzspxkcyb44r93fg
title: "Decision: Stacked-suffix single-file unwrapping for extensionless basenames and compressed SQLite"
kind: task
status: open
priority: 2
version: 1
spec_path: docs/project/specs/active/plan-2027-01-01-transparent-compressed-file-streaming.md
labels:
  - decision
dependencies: []
parent_id: is-01mba6mjf16tpv4a5ct4dsctf6
created_at: 2027-01-02T03:21:48.583Z
updated_at: 2027-01-02T03:21:48.583Z
---
Tentative choice implemented in Phase 1: allow transparent unwrapping for known extensionless source basenames in SYNTAX_LANGUAGE_BY_BASENAME (Makefile.zst, Gemfile.gz, Rakefile.bz2) while rejecting arbitrary bare single-suffix files (blob.zst) and container archives (.tar.*, .zip.*). For compressed SQLite (.sqlite.zst, .db.gz), return None from TableHandle._local_path so small databases open safely through the bounded ContentRef copy path rather than handing raw compressed bytes to SQLite. Alternative: disallow extensionless basenames and exclude .sqlite/.db from is_compressed entirely. Accountable decider: Joshua Levy. Review after Phase 1.
