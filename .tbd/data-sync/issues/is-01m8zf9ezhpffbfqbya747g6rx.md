---
type: is
id: is-01m8zf9ezhpffbfqbya747g6rx
title: "PR #1066 (merge): Refresh origin refs when entering revision lists"
kind: task
status: in_progress
priority: 1
version: 6
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1066
    at: 2026-12-04T02:49:17.347Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47249882240
    at: 2026-12-04T02:49:17.347Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1066#pullrequestreview-6182359334
    at: 2026-12-04T02:58:13.614Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1066#pullrequestreview-6182399845
    at: 2026-12-04T02:58:13.615Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47235013476
    at: 2026-12-04T02:58:13.615Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1067
    at: 2026-12-04T03:16:15.256Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47257640270
    at: 2026-12-04T03:16:15.257Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8z21dggyxv1pfh3x1n1vwr2
hold: null
hold_until: null
created_at: 2026-12-04T02:49:16.016Z
updated_at: 2026-12-04T03:16:15.257Z
started_at: 2026-12-04T02:49:16.663Z
---
Follow the complete tbd review and merge workflow at the pinned PR head. Verify all findings, dedicated review coverage, live main and PR CI, and direct merge after the locked dependency audit is green.

## Notes

Merge workflow for standalone PR #1066. Pinned head 579dde42ec7c75a0e1bab80c3e3d32438e282f91, merge base a3a2fda4dfe6d92b46799deca42d9a62dbafcd65, current main f5b2d8d4ee0694813e30da41991ed4384720f4d4. Hosted CI tested merge commit 3d34633b053c5bdbdd48f35a2c19076c72850038 with those exact PR and main parents and Git tree 3bb3f24937d9eba76dcd7454a436cedf5e5ffdf3, independently reproduced via git merge-tree. Latest main push CI 47235013476 is completed and green. GitHub reports MERGEABLE, UNSTABLE. There is no policy or CI workflow change and no formal stack membership.

Verified the trusted review markers and pins for A (senior), B (correctness), C–E (follow-up), F (dedicated performance, https://github.com/jlevy/metabrowser/pull/1066#pullrequestreview-6182359334), and G (dedicated security, https://github.com/jlevy/metabrowser/pull/1066#pullrequestreview-6182399845). Published dispositions for B1 and B2 are present; the fixes remain on the pinned head and their beads mb-bsj5 and mb-26hp are closed. A, C, D, E, F, and G reported no remaining findings. The fresh review sweep found no unresolved inline discussions or review comments.

All hosted application test tiers passed in 47249882240. The lint job’s locked npm audit failed on current DOMPurify 3.4.18 (GHSA-hrxw-jjj6-2g2j). ci-ok failed solely because of that audit. npm and GitHub metadata confirm that the first fixed release, 3.5.0, clears the project’s 14-day gate on 2026-12-06T14:32:04.961Z. Exact artifact provenance and remediation steps are recorded on dependency mb-eb0l. No dependency upgrade, audit exception, merge, or release occurred.

After the patched dependency can be landed on main, qualify #1066 against that main using a fresh tested merge result and full repository verification. Re-read policy grants, the reviews, workflow and exact GitHub head before a direct merge. Verify the resulting merge SHA, then close and sync the relevant beads. Keep both the merge request and feature tracking open while the audit is unresolved.
