---
type: is
id: is-01m8qjbn97qqk9ynbv5rbty6p2
title: Use consistent notices and loading progress on GitHub stack pages
kind: bug
status: closed
priority: 2
version: 15
spec_path: docs/design-system.md
refs:
  - kind: pr
    url: https://github.com/jlevy/fdu/pull/219
    at: 2026-12-01T01:12:24.990Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/997
    at: 2026-12-01T04:38:36.131Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
hold: null
hold_until: null
created_at: 2026-12-01T01:08:58.277Z
updated_at: 2026-12-01T05:11:04.268Z
started_at: 2026-12-01T01:08:59.039Z
closed_at: 2026-12-01T05:11:04.265Z
close_reason: null
resolution: null
duplicate_of: null
---
On real fdu PR stacks, skipped-member and comparison-fetching messages appear as colored document text. Use shared, boxed notice styling for actionable stack-integrity and comparison notices. Render transient fetching with the shared delayed loading pattern and a progress bar when work is in flight. Audit the other stack status variants for the same inline-message pattern. Preserve current comparison semantics, member information and accessible actions. Prove the observed fdu case and the generic variants with the production browserless transcript and focused browser checks.

## Notes

Confirmed GitHub stack 228 in public jlevy/fdu for the reported #218, #219 and #220. Implementation is isolated in codex/stack-status-notices. Astra reviewed the shared notice and loading conventions, recommended boxed notices and direct links to each omitted pull request Changes tab, and specified accessible indeterminate progress after the shared quiet delay. The existing stack semantics and retained comparison remain part of the acceptance tests.

Published metab 0.15.0 hydrated the real public stack 228. It moved from twelve pending members to five and then to a current comparison with thirteen members. Newer layers left no omitted changes once settled. The regression fixture preserves the reported six omitted links, and the public stack verifies clearing as more layers arrive.

The implementation team's subsequent live read at 01:32 UTC showed the mutable public stack current with all thirteen member records, no pending work, and one omitted layer, #219. The candidate displayed a single boxed notice with its linked Changes action. Also reviewed corrected light-mode 375px and dark-mode desktop screenshots, with the normal navigation and overlays closed.

Exact implementation a97ab3e1f1c4464f2490c60f4301efeccfa94a57 on codex/stack-status-notices passed complete lint-check, browser types, eighty-eight focused tests, both stack goldens, and the final Chrome lifecycle rerun. Astra signed off on this exact head after confirming retained comparison warnings, retry shortcut order, cleared announcements, and a fresh probe after reconnect. Normal reading screenshots and the live public repro are retained in the external agent evidence folder. Full verify and guided publication are queued.

Full verification on a97ab3e1f found one undefined CSS token, with 11,364 other unit cases passing. Corrected head a051cdbb50b8a00da1d56877b1a24e58e75682ad uses the shared square chrome radius. All 100 focused design/notice checks and the focused Chrome lifecycle passed. Astra re-reviewed the exact corrected head, confirmed unchanged computed geometry and found no outstanding issue. The exact full gate is rerunning.

Exact a051cdbb50b8a00da1d56877b1a24e58e75682ad fully passed make verify: 11,365 parallel cases, 84 serial cases, 101 Chrome cases, 168 golden files and 1,241 commands, locked audits, distribution checks, and isolated installed wheel. The normal push gate has started. The restored isolated fdu preview on the same commit shows a current comparison omitting #219, with #220 pending at the latest read. Adjacent PR/Guided Review and sidebar findings are tracked under mb-anjb and mb-33dm.

The combined local release rehearsal at 1e210aa78e7bcd8647ecf33f8149fdd8033ca96f contains all three reviewed notice fixes, the test-only rendered typography fix, and the existing CLI/native release candidates. All five affected UI goldens, 19 commands, four focused Chrome scenarios, and the app contract check passed. This is isolated rehearsal evidence, separate from the exact branch gates.

Guided PR https://github.com/jlevy/metabrowser/pull/997 passed the ordinary push hook (168 goldens and 1,241 commands), verified all three published review steps through metab, and passed exact hosted CI run https://github.com/jlevy/metabrowser/actions/runs/46577190303. Merged with the usual merge commit after the preceding main run was green. Merge commit 8008980ab8545a0096e2d9c08ef93044afb8267f is on main.

Main CI attempt 2 passed at the feature merge commit. The only failure in attempt 1 was reproduced as a newly tracked Chrome test interception race in mb-off2, whose reviewed test-only correction is still going through its exact gate. The stack behavior is merged and the live fdu preview remains available.
