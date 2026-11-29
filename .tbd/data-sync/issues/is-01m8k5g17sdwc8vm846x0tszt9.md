---
type: is
id: is-01m8k5g17sdwc8vm846x0tszt9
title: Refine Values disclosure, previews, and notice actions
kind: task
status: in_progress
priority: 2
version: 7
spec_path: docs/project/specs/active/plan-2026-11-26-structured-data-views.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/960
    at: 2026-11-29T08:19:47.224Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/960#pullrequestreview-6102063582
    at: 2026-11-29T08:23:04.772Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46242010435
    at: 2026-11-29T08:23:05.671Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8amwhv15ckjw7prckfmmggr
hold: null
hold_until: null
created_at: 2026-11-29T08:07:12.361Z
updated_at: 2026-11-29T08:23:06.280Z
started_at: 2026-11-29T08:08:22.893Z
---
Make a branch preview and chevron one flat toggle. Draw bounded format-aware previews independently of inline expansion, use muted field labels and counts, and share the notice action layout with View Source.

## Notes

PR #960 at 6eddd9d70 received an independent Astra senior review. The exact guided-review comparison and all six references resolved through Metabrowser. The focused Chrome test covered pointer and keyboard disclosure, compact sizing, narrow clipping, YAML and JSON fences, and the side-by-side View Source action. Seventy-two projection tests, eighteen API transcript commands, both interaction goldens, parity, and nine shared Binary and Source checks passed. The native app was relaunched and its actual schema Values model and static renderer verified. An interleaved projection check found approximately 2–3 KB additional raw data for a sample record and 10 KB for a wide mapping. The three positive median latency deltas were 0.35–1.32 ms, with the wide YAML sample within timing jitter. Exact local full gate and hosted CI remain in progress.
