---
type: is
id: is-01m8amasgvvv1ydqchcttqw0dc
title: "PDF preview golden fails under devtools.run_goldens on macOS: C.UTF-8 locale makes BSD sed reject PDF bytes"
kind: bug
status: in_progress
priority: 3
version: 6
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/957
    at: 2026-11-29T03:16:01.097Z
delegate: codex@spud10.local
labels: []
dependencies: []
hold: null
hold_until: null
created_at: 2026-11-26T00:33:19.386Z
updated_at: 2026-11-29T03:30:32.079Z
started_at: 2026-11-29T03:12:39.757Z
closed_at: 2026-11-29T03:13:55.090Z
close_reason: Fixed locally in b160d2c9ec1a7d3e39d5d0418b4116dc099468db. The binary PDF sed sets LC_ALL=C only for its own process. Reproduced on unchanged b0c894fe7 with env -u LC_ALL make test-goldens GOLDENS=tests/golden/cli-api-pdf-preview.tryscript.md (16 passed, 2 failed, BSD sed illegal byte sequence); identical command after fix passed 18/18. Pinned Flowmark 0.3.2 check, codespell, normal commit hooks, and git diff --check passed. Local commit awaits integration.
resolution: null
duplicate_of: null
---
tests/golden/cli-api-pdf-preview.tryscript.md fails under devtools.run_goldens on macOS since 3e7eda713: Python's PEP 538 locale coercion puts LC_CTYPE=C.UTF-8 in the child environment, and BSD sed -i rejects the PDF's non-UTF-8 bytes ('illegal byte sequence'). Passes via tryscript directly and on Linux CI. Fix by construction: run the golden's sed with LC_ALL=C, or replace sed on binary files with a byte-safe tool.
