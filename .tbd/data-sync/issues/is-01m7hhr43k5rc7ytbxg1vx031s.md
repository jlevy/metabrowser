---
type: is
id: is-01m7hhr43k5rc7ytbxg1vx031s
title: Prepare the first signed Metabrowser macOS 0.1.0 release
kind: task
status: closed
priority: 1
version: 37
spec_path: docs/project/specs/active/plan-2026-11-16-macos-app-publishing.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/958
    at: 2026-11-29T04:04:11.241Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1000
    at: 2026-12-01T15:27:11.175Z
  - kind: other
    url: https://pypi.org/project/metabrowser/0.15.0/
    at: 2026-12-01T15:27:11.176Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46795867881
    title: Green native baseline on f2ceeda88
    at: 2026-12-02T03:11:22.762Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1029
    at: 2026-12-03T02:09:08.298Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46999845181
    at: 2026-12-03T02:09:08.991Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46999845225
    at: 2026-12-03T02:09:08.992Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47008925217
    at: 2026-12-03T02:09:08.992Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47008925055
    at: 2026-12-03T02:09:08.992Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1058
    at: 2026-12-03T22:19:12.889Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47217345105
    at: 2026-12-03T22:27:31.635Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47222282663
    at: 2026-12-03T23:05:05.556Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47469200684
    at: 2026-12-05T02:53:03.587Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47469744895
    at: 2026-12-05T02:53:03.588Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47485783235/artifacts/15917608965
    title: Exact candidate ad hoc package and native graceful quit proof
    at: 2026-12-05T06:06:34.954Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m7hgpc9550w78kmwqsvv64xh
child_order_hints:
  - is-01m8jgrweze68w5w297vw5q06j
hold: null
hold_until: null
review: null
created_at: 2026-11-16T06:47:09.682Z
updated_at: 2026-12-27T15:40:36.092Z
started_at: 2026-11-29T04:04:10.809Z
closed_at: 2026-12-27T15:40:36.092Z
close_reason: "Superseded by two-stage macOS release rollout: unsigned alpha macos-v0.1.0 shipped (mb-hijo closed, 9be96cd39); notarized 0.2.0 tracked by mb-r3gg."
resolution: null
duplicate_of: null
---

## Notes

PR #1058 (4ce776232, Review B approved, CI 47747700114 & macOS app 47747700071 green) merged to main at 68c49336c49ae169b4325b1361dd97f7a57aa35c. Qualified locally against published PyPI metab 0.17.0 (LiveMetabTests passed in 94.2s, all Swift/script/WebKit-gate tests and 44 Python pin/doc/changelog/hygiene checks passed). MetabRequirement.minimumRelease = [0, 17, 0], isReleased = true, Info.plist MetabrowserMinimumMetab = 0.17.0, apps/macos/changelog.d/ holds README.md only. Next: owner signing/notarization setup (or CI macos-release workflow + environment secrets) and macos-v0.1.0 release.
