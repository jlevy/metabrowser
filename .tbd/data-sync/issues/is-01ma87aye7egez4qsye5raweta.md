---
type: is
id: is-01ma87aye7egez4qsye5raweta
title: "PR #1130 A2: Resolve canonical full commit OID for metab --show /commit/<rev>"
kind: bug
status: closed
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-11-14-object-data-model-and-views.md
delegate: antigravity-b5b5500d@192.168.2.128
labels: []
dependencies: []
parent_id: is-01ma87afha714qvzse5xzwx9yf
hold: null
hold_until: null
review: null
created_at: 2026-12-19T22:39:07.718Z
updated_at: 2026-12-19T22:47:15.200Z
started_at: 2026-12-19T22:39:54.724Z
closed_at: 2026-12-19T22:47:15.200Z
close_reason: "Fixed in 23f52e94a: resolved canonical full commit OID in show_cli.py and updated cli-api-git.tryscript.md; confirmed by test_cli_show_mode.py and tryscript."
resolution: null
duplicate_of: null
---
Severity: High. PR #1130 (https://github.com/jlevy/metabrowser/pull/1130#pullrequestreview-6426798208). Location: src/metabrowser/cli/show_cli.py:692-696 and tests/golden/cli-api-git.tryscript.md:460-467. Extract canonical full commit OID from payload['resolved']['right']['id'] instead of emitting raw revision string.
