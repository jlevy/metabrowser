---
type: is
id: is-01m8t3q5rz2cqdzmdbdm65dqqc
title: Make copied native Doctor rerun commands safe for unusual executable paths
kind: bug
status: in_progress
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-11-30-setup-doctor-and-agent-troubleshooting.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1000
    at: 2026-12-02T00:53:29.755Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8pycdsqg2smy0x5w4q870fs
hold: null
hold_until: null
created_at: 2026-12-02T00:50:50.266Z
updated_at: 2026-12-02T01:03:44.224Z
started_at: 2026-12-02T00:53:09.162Z
---
Found during exact PR #1000 review. Copy Command and report context use LaunchSpec.commandLine for paths that can contain line breaks or control/format characters. Use the CLI Doctor hint’s copy-safety semantics so unsupported paths cannot produce a misleading shell-ready command. Preserve shell quoting and actual process launch.

## Notes

Fixed in the local #1000 branch. Copy Command withholds exact shell commands containing invisible path characters and preserves quoting for visible paths. Copied report context displays controls safely. Astra cleared the repair and the exact 42-test Swift run passed. Full gate queued.
