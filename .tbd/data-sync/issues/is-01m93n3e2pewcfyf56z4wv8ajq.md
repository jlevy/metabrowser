---
type: is
id: is-01m93n3e2pewcfyf56z4wv8ajq
title: Qualify user-facing Find for any native Bytes rendering change
kind: task
status: open
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-11-10-native-macos-app.md
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47510217416/artifacts/15929061011
    title: Chrome Find accessibility attachment unresolved
    at: 2026-12-05T17:50:18.004Z
labels: []
dependencies: []
parent_id: is-01m748xpx7bjg68tfaf3q4nxmj
created_at: 2026-12-05T17:47:47.668Z
updated_at: 2026-12-05T17:50:18.005Z
---
Preserve the authentic WebKit small positive PageFind result (47500694998) and Chrome unassociated Accessibility window result (47510217416). Keep existing Bytes 128 block defaults. If a proposed change can affect discoverability, test real plain and accent Find and reveal on that candidate in each relevant engine via supported owned or manual path. Synthetic window.find and Cmd-F without query cannot establish user behavior. Keep this evidence independent of layout timing.
