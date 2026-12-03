---
type: is
id: is-01m8q07z8rm3md5t8avwznqgjr
title: Make the inventory file budget an explicit CLI setting
kind: task
status: closed
priority: 2
version: 11
spec_path: docs/project/specs/active/plan-2026-11-30-global-cli-settings.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1048
    at: 2026-12-03T17:59:10.958Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47167638028
    at: 2026-12-03T18:08:25.740Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1056
    at: 2026-12-03T20:33:39.177Z
delegate: codex@spud10
labels: []
dependencies:
  - type: blocks
    target: is-01m8yfp85r75j6tc64cx6841rf
parent_id: is-01m0k5wh7jgr0dgs5y78kwwke1
hold: null
hold_until: null
review: null
created_at: 2026-11-30T19:52:23.062Z
updated_at: 2026-12-03T20:45:01.136Z
started_at: 2026-11-30T19:53:01.106Z
closed_at: 2026-12-03T20:45:01.134Z
close_reason: "Merged through #1056 into main at 7d342d7. Each original reviewed PR is marked merged by GitHub. Exact standard CI passed and native development build 6942 was restarted with the merged managed CLI. Post-merge and full source-attested runs are tracked on #1056."
resolution: null
duplicate_of: null
---
Implement one declarative metab --settings mode and the first operator setting inventory_max_files. List effective value/source without writes. Store only explicit non-default overrides in private operator config, preserve other preferences, and reset exactly one key. Apply the effective capacity to inventory consumers and explain the default, coverage, and memory/time tradeoff in the README.

## Notes

Implemented at 39bcaafd9 and independently reviewed by Astra. The app applied an isolated CLI override of three to a five-file folder and reported three indexed plus truncation. Reset returned all five with the 500,000 default. Listing and explicitly selecting the default created no config file. CLI golden and focused settings, trust, Git and browser checks passed. The feature is in the installed local development preview; full branch verification and guided PR are pending.

The full suite exposed that the old local-browse tests assumed no operator config read and flagged a raw exception message. Correction 6117f183 keeps inaccessible config on the runtime default, preserves explicit CLI diagnostics, limits reads to private config and leaves the cache uninitialized. Astra accepted the correction. The provider-selection draft PR #982 should extend this registry when its independent stack is reviewed; it is not a prerequisite. Corrected exact-head make verify is running.

The corrected settings implementation passed 11,414 parallel Python tests. Final settings candidate 9e0f3342 adds only the recorder-generated help snapshot; the shared surface plus settings transcripts pass 14 commands. Combined Setup and settings help also passed without a conflict. Exact final package audit and normal pre-push are running.
