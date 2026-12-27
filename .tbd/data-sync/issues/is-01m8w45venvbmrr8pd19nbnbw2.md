---
type: is
id: is-01m8w45venvbmrr8pd19nbnbw2
title: Remove the vidtk submodule once vidtk is on npm
kind: task
status: closed
priority: 3
version: 10
spec_path: docs/project/specs/active/plan-2026-12-01-shared-demo-toolkit.md
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8q4gntff7xgxwf2wddarzpg
hold: null
hold_until: null
review: null
created_at: 2026-12-02T19:37:20.082Z
updated_at: 2026-12-27T15:42:12.137Z
started_at: 2026-12-03T22:05:39.021Z
closed_at: 2026-12-04T00:14:27.107Z
close_reason: null
resolution: null
duplicate_of: null
---
Remove the transition-time vidtk submodule at vendor/vidtk once vidtk is released on npm with what Metabrowser's demos use (the GUI backends, prepare, check).

docs/development.md, "Leaving the Submodule", lists the steps: add vidtk at that exact version as a dev dependency reviewed under SUPPLY-CHAIN-SECURITY.md's Audited First-Party Exceptions (so `make audit` covers it); point explorations/gui-demo/demo.mjs (VIDTK) at the installed package; `git rm vendor/vidtk` and remove the `vidtk` and `demo-audit` targets, install's vidtk line, the demo CI job's submodule checkout, NPM_AUDIT_SCOPE, and the vendor/ exclusions in public_hygiene.py, .flowmarkignore, pyproject.toml, and SUPPLY-CHAIN-SECURITY.md's "vidtk Submodule" section; rerun every demo on the release and keep `make demo-check` in CI.

Added by https://github.com/jlevy/metabrowser/pull/1016 (branch claude/vendor-vidtk).

## Notes

State on 2026-12-02 (PR #1016, layer 5 of native stack 988 on #1014: gui-demo toolkit deleted, adapter kept).
- Pin: vendor/vidtk at ce7bd25 (phase-2-macos: merges phase-2-chrome be0551b, jlevy/vidtk#6, and adds the macOS backend; no vidtk PR or CI run at ce7bd25 yet). Move it to vidtk stack 7 tip once the macOS layer and #8 join.
- Takes through the submodule (results in #1016): transitions-chrome 9/9. quick-chrome 8/9 and quick-macos-frame 8-9/10 fail only loading (once holds) on Metabrowser busy states: "Loading the guide" 33-290 ms as a pull page opens (past the 50 ms --loading-state-delay); a Pulls row change line pending while its files list is read. Fixed demo-side: README take needs DEMO_FLAGS=--setup (kept cache falls behind GitHub), setup turns the frame off with its camera.
- macOS privacy: no TCC request attributed to vidtk-macos-host, node, or metab in either take span; host requests were preflights.
- vidtk bug blocking publishing (fix in vidtk): vidtk prepare refuses GUI make deliveries ("has a receipt vidtk did not write"): receipts are vidtk.gui-render, src/publish/files.ts accepts only vidtk.render.
- Publishing: declaration at vidtk default docs/demos/metabrowser-demo.json; release targets (tag demos) belong to #1012; make demo-prepare only runs prepare, embed, check, and no gh. Both #1012 and #1016 define demo-check.

2026-12-03: Adopt the exact vidtk-cli 0.2.0 package under the first-party rule; credit the existing verified Metabrowser demo set a4049eccc24d in the README. Preserve the recorded media. Verify the live registry artifact and its lock integrity. Release operations are coordinated separately.

Delivered in https://github.com/jlevy/metabrowser/pull/1065. The PR is ready for review after 21 hosted checks passed. Official vidtk 0.2.0 passed six scenario checks. Published demo set a4049eccc24d matched all four archived digests. The README credits vidtk next to the existing recording.
