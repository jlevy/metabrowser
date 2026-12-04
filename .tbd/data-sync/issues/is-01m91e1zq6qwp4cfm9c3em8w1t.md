---
type: is
id: is-01m91e1zq6qwp4cfm9c3em8w1t
title: Repair archived release-note links after CLI changelog assembly
kind: bug
status: in_progress
priority: 1
version: 4
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47423498236
    at: 2026-12-04T21:09:04.140Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1097
    at: 2026-12-04T21:09:04.141Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8ywz3kvj56k7ksdgak8jvnn
hold: null
hold_until: null
created_at: 2026-12-04T21:06:11.301Z
updated_at: 2026-12-04T21:10:22.940Z
started_at: 2026-12-04T21:06:34.250Z
---
Main CI run https://github.com/jlevy/metabrowser/actions/runs/47423498236 fails docs relative-link and experiment-storage checks because release assembly removed changelog.d/mb-6ai1.md still linked by the exp-151 archive. Redirect exp-151 and incoming exp-152 to the assembled 0.17.0 changelog; merge current main into PR #1097 and retain exp-152 full verifier completion without clearing its independent performance hold.

## Notes

Local corrective head e080db5e11fd764d1f36b8762f9e0e4b52502786 on PR #1097 branch codex/cli-0170-exp-152-evidence; not pushed. Its merge parent 1f22bc236cac552085928c55986fa16b9008f060 contains failed main 8123c583ab43d4e902b1795a2caaf34ee19ec2a4. Both exp-151 and exp-152 now link to CHANGELOG.md#0170; reviewed all eight assembled fragment names with no remaining affected links. Exp-152 records full verification 47417365733 success and independently checked artifact ZIP/internal hashes; performance hold remains. Validation: tests/test_docs_discipline.py and tests/test_experiment_storage.py, 390 passed in 15.76s; make format-markdown with pinned flowmark-rs 0.3.2, precommit codespell and Markdown hook, git diff --check all passed. No frontmatter/run-ledger change, so generated report remains unchanged. Root owns push after newest main run completes and corrective CI before close.
