---
type: is
id: is-01m8qhwdxrsqcjym8wvahfv6na
title: Isolate variability in the release tally performance comparison
kind: task
status: in_progress
priority: 1
version: 7
spec_path: docs/project/specs/active/plan-2026-08-21-load-time-performance.md
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47016891963
    at: 2026-12-03T02:07:14.307Z
delegate: codex@spud10
labels: []
dependencies:
  - type: blocks
    target: is-01m8s3chqd6ywj42jg434p2gnj
parent_id: is-01m8qggczycmm87fjykkd43ef9
hold: null
hold_until: null
created_at: 2026-12-01T01:00:39.222Z
updated_at: 2026-12-03T02:07:14.308Z
started_at: 2026-12-01T01:00:39.942Z
---
The first five release rehearsal pairs matched rows and tallies with tally median 522.6 to 525.1 ms. The independent repeat preserved equivalent results but measured 730.2 to 1293.3 ms across marginal medians amid concurrent shared-host checks. The slowdown is in the post-index concurrent tally measurement. Separate native and CLI feature branches from current main with identical locked dependencies and repeat in both orders before accepting the release performance result.

## Notes

Exact main and integrated wheel pairs used identical locked dependencies and both orders. Every response-equivalence check passed. One candidate tally pair exceeded 1.3x out of five, as did one main-versus-published pair out of five. An identical-wheel diagnostic reproduced ratios from 0.226x to 1.580x without any code or dependency change, including 3214.4 ms and 727.2 ms within one pair. Astra found no changed settled tally or provider hot path. Retain the earlier slowdown as shared-host evidence and run final backend and headed-browser acceptance at the exact release head.

Release engineering follow-up: retained PyPI 0.15.0 control wheel verified at SHA-256 917f477a04feb03379ec100d89f0227a78e1aaef2d6f79913291925a7cc491c2 (tag commit 32575b57390ddebaa082075b5107aa966fba7f55). Reuse the corpus and re-time control beside the final candidate. KPress and SoftSchema require different exact versions across the two releases, so use separate lock-resolved environments and preserve the stock comparator refusal while running the whole-release hard-budget comparisons. Durable dry-run-verified manifest: /Volumes/spud-ext2/agent-evidence/metabrowser-mb-a04b-release-comparison/comparison-manifest.sh. It needs the final green SHA and the numbered protocol. No prior timings substitute for same-run pairs.

Hosted diagnostic smoke 47004273444 completed with source-attested control and candidate installs and one valid cold pair. Verified artifact 15671772487 digest 558928cd6f33c5e1188357131b78b8531d230ae13572cd9cb4b82a28df992381. The release campaign still needs the final landed source SHA and the required project-10 five-pair run. The exact isolated benchmark protocol is prepared on the diagnostic branch.
