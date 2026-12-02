---
type: is
id: is-01m8pysqq8j8hc77hrskx26zft
title: Document the troubleshooting handoff and verify Setup on the rebuilt native app
kind: task
status: in_progress
priority: 2
version: 6
spec_path: docs/project/specs/active/plan-2026-11-30-setup-doctor-and-agent-troubleshooting.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1000
    at: 2026-12-01T11:09:07.731Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8pycdsqg2smy0x5w4q870fs
hold: null
hold_until: null
created_at: 2026-11-30T19:27:08.007Z
updated_at: 2026-12-01T18:58:32.230Z
started_at: 2026-11-30T19:27:19.723Z
---
Document entry points in the CLI, agent skill, and app, then prove one end-to-end failure, diagnosis, remediation and rerun. Verify native Setup and Check Setup, log and built-in plugin navigation, and restart the rebuilt local app with the updated CLI.

## Notes

Local development preview d281ae33 built from the reviewed Setup, CLI settings, and alpha runtime-policy branches. Installed the preview runtime with uv and verified metab 0.16.0.dev11+d281ae3, the accelerated parser, and one restored app server. The published global CLI remains 0.15.0. Settings override and reset were verified in isolated config. Guided PR review and CI are still pending.

Final implementation candidate b7b00651 adds the Astra-reviewed Setup wording corrections and records the new Doctor help. Fifty focused docs checks, 28 combined help/Doctor/settings golden commands, 860 native tests, and the authorized ad hoc release rehearsal passed. The app was relaunched on combined production build 71c5ef90 with three verified private-runtime children. Exact final package audit and normal pre-push are in progress or recorded by the branch gate.

Local build 6714 deployed on 2026-12-01 from 2f9a30d1fd398804ef7ae9330eac2495e0c20b70 with selected metab 0.16.0.dev67+2f9a30d. Source combines green f5cc74682, reviewed native Setup and resize, the oversized YAML fallback, and cached SoftSchema progress. Installed candidate passed Doctor, pinned collection/table counts, oversized Values fallback, the existing native CLI contract, and app signature verification. Relaunch adopted the exact isolated runtime and retained prior app/preferences as rollback evidence.
