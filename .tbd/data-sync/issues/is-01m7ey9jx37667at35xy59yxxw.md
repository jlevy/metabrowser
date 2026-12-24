---
type: is
id: is-01m7ey9jx37667at35xy59yxxw
title: CLI option defaults duplicate settings constants as literals
kind: bug
status: closed
priority: 3
version: 3
spec_path: docs/project/specs/done/plan-2026-11-14-documentation-from-first-principles.md
labels: []
dependencies: []
parent_id: is-01m7ey9fq9v53mp3c974mg2d89
review: null
created_at: 2026-11-15T06:28:41.506Z
updated_at: 2026-12-24T01:52:19.960Z
closed_at: 2026-12-24T01:52:19.960Z
close_reason: "Resolved by subcommand CLI redesign (PRs #1169, #1170 -> main c812c28); cli/core/options.py centralizes option default constants"
resolution: null
duplicate_of: null
---
cli/main.py hard-codes --max-depth, --max-files, and --index-timeout defaults that copy INVENTORY_MAX_DEPTH, INVENTORY_MAX_FILES, and INDEX_READY_TIMEOUT_S; --zone has an unexplained default. Use the constants.
