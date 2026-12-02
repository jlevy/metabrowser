---
type: is
id: is-01m8amasgvvv1ydqchcttqw0dc
title: "PDF preview golden fails under devtools.run_goldens on macOS: C.UTF-8 locale makes BSD sed reject PDF bytes"
kind: bug
status: closed
priority: 3
version: 7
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
updated_at: 2026-11-29T03:49:12.339Z
started_at: 2026-11-29T03:12:39.757Z
closed_at: 2026-11-29T03:49:12.338Z
close_reason: "Merged PR #957 exact reviewed head b160d2c9ec1a7d3e39d5d0418b4116dc099468db as338b0f044f4026d587500191dbcd5bc8d5ef9700 after successful exact main46220735735. Independent senior Review A https://github.com/jlevy/metabrowser/pull/957#pullrequestreview-6101209341 clear and independently passed18/18 macOS golden commands. Exact candidate CI46219468597 success with documented golden-only Chrome skip. Exact postmerge mainCI46221419015 attempt1 completed success:47 successful jobs including all20Chrome, only standalone stack-integration skip. https://github.com/jlevy/metabrowser/actions/runs/46221419015. The golden scopes LC_ALL=C to its binary sed operation; production renderer and surrounding locale unchanged."
resolution: null
duplicate_of: null
---
tests/golden/cli-api-pdf-preview.tryscript.md fails under devtools.run_goldens on macOS since 3e7eda713: Python's PEP 538 locale coercion puts LC_CTYPE=C.UTF-8 in the child environment, and BSD sed -i rejects the PDF's non-UTF-8 bytes ('illegal byte sequence'). Passes via tryscript directly and on Linux CI. Fix by construction: run the golden's sed with LC_ALL=C, or replace sed on binary files with a byte-safe tool.
