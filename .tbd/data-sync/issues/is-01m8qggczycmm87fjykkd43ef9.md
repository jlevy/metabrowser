---
type: is
id: is-01m8qggczycmm87fjykkd43ef9
title: Verify current main and the CLI release choice before the first macOS alpha
kind: task
status: closed
priority: 1
version: 10
spec_path: docs/project/specs/active/plan-2026-11-16-macos-app-publishing.md
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46542797383
    at: 2026-12-01T00:38:26.002Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46618209107
    at: 2026-12-01T15:39:01.399Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1000
    at: 2026-12-01T15:39:01.400Z
delegate: codex@spud10
labels: []
dependencies:
  - type: blocks
    target: is-01m8s3chqd6ywj42jg434p2gnj
parent_id: is-01m8mq08gc376p3yqgrgdtpp61
child_order_hints:
  - is-01m8qhwdxrsqcjym8wvahfv6na
hold: null
hold_until: null
created_at: 2026-12-01T00:36:36.477Z
updated_at: 2026-12-01T15:39:01.900Z
started_at: 2026-12-01T00:38:20.816Z
closed_at: 2026-12-01T15:39:01.899Z
close_reason: Verified current green main aa2069e82 and its reviewed integration rehearsal de0827b8. The combined regression run passed 229 focused tests and all three browser TypeScript configurations. Earlier native and installed-wheel rehearsals covered both published CLI 0.15.0 and the integrated runtime, including cached SoftSchema tables. Choose 0.16.0 for the reviewed app contract and new CLI capabilities. The exact candidate gates and publication are tracked separately in mb-a32r.
resolution: null
duplicate_of: null
---
Rehearse the first app from current merged main plus the reviewed stability candidates. Compare the published CLI and the integrated wheel in an isolated native runtime and cached collection smoke. Determine which fixes can ship as a patch under the app-contract version gate and which product capabilities need the next minor. Preserve the installed preview and global CLI during the rehearsal.

## Notes

Latest merged main 234449b670da40afed50e0f4848d22ff9f8c9342 passes CI. The isolated rehearsal c886567ce2b01e2e6bac79d4f3dcf0e72c5b8ae8 combines that main with Setup and resize, sparse settings, cached SoftSchema progress, and oversized YAML fallback. Locked dependency audits, wheel and sdist inspection, and installed-wheel smoke checks passed. Published 0.15.0 returned unsupported_for_subject on the real pinned Universe collection. Astra confirmed 0.15.0 supplies the native shell fields and can run the app, while directory plugin APIs and cached collection product scope need a newer CLI. The Setup App contract change requires the next minor by policy. Keep 0.15.1 available for a targeted patch if a separate stable-release defect needs it. Test both installed runtimes before choosing the exact publish candidate.

Actual installed-wheel rehearsal: Universe revision a82367923bee34147da575dbd0cef17b5bc285a8 had one 577-row People table with an available schema and rows. The scan checked 5,478 paths and read 4,992 files. Trading had 20 tables and 364 rows. The reported Trading frontmatter answered in Values, Tree and Source, and the oversized Investment Research document returned a bounded Values preview without a grid. The native suite passed against published 0.15.0 and against the candidate wheel in a trusted private runtime, including real process validation, start/stop and Open Recent. The candidate on the external volume was correctly rejected by native runtime discovery because an ancestor is group-writable. The installed user app remains build 6697 from d16d63c0, which carries the resize fix plus the latest merged main and Contents update.
