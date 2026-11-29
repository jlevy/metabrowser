---
type: is
id: is-01m8jggen93tp83dg7czsmf1g7
title: Run hosted complete make verify for the exact CLI 0.14 release preparation source
kind: task
status: in_progress
priority: 1
version: 4
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46214082031
    at: 2026-11-29T02:07:07.347Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8hmakgyx3k77mn13v0yj6ek
hold: null
hold_until: null
created_at: 2026-11-29T02:00:26.020Z
updated_at: 2026-11-29T02:07:07.348Z
started_at: 2026-11-29T02:00:53.145Z
---
Run the trusted successful verify job from workflow commit 7e7cda99c30d2b4d6fdd6c2109e3bd3247097154 against corrected exact release source47fbd95262722ac969ddede053fb6264adba3973. Use isolated branch codex/cli-014-exact-verify-4ee15b1; retain only verify with an explicit candidate checkout. No main change, existing diagnostic-branch mutation, PR, merge, tag, release, or publication. Wait for complete hosted make verify, including distribution and installed-wheel smoke evidence.

## Notes

Tracked hosted run46214082031 at isolated workflow head4d830adfb506def56b0d1646fc4b056d208bac99; CANDIDATE_SHA pins exact source47fbd95262722ac969ddede053fb6264adba3973. The retained verify job is semantically identical to the known successful7e7cda99c job, with full pinned actions/toolchain and read-only token permissions. Comparison job and unused control input removed. Source shipping/tool code and dependency locks match previous verified runtime62340bb757119ca3dbcd98cba552dc4aa174f7c9. Former ac917 source was superseded before launch. Run46213901630 at4ee15b1 completed failure on a known source hygiene issue; root corrected only experiment-record prose and removed a private URL, then explicitly authorized retargeting. New workflow update changed only CANDIDATE_SHA. YAML parse/structure assertions and git diff checks passed; normal precommit ran (no matching code files). Only the named previously authorized local pre-push quality command was excluded; exact full make verify now runs hosted. Existing diagnostic branch head was compared before/after both pushes and is unchanged.
