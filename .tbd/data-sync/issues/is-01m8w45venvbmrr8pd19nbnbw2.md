---
type: is
id: is-01m8w45venvbmrr8pd19nbnbw2
title: Remove the vidtk submodule once vidtk is on npm
kind: task
status: open
priority: 3
version: 3
labels: []
dependencies: []
parent_id: is-01m8q4gntff7xgxwf2wddarzpg
created_at: 2026-12-02T19:37:20.082Z
updated_at: 2026-12-02T23:32:30.375Z
---
Remove the transition-time vidtk submodule at vendor/vidtk once vidtk is released on npm with what Metabrowser's demos use (the GUI backends, prepare, check).

docs/development.md, "Leaving the Submodule", lists the steps: add vidtk at that exact version as a dev dependency reviewed under SUPPLY-CHAIN-SECURITY.md's Audited First-Party Exceptions (so `make audit` covers it); point explorations/gui-demo/demo.mjs (VIDTK) at the installed package; `git rm vendor/vidtk` and remove the `vidtk` and `demo-audit` targets, install's vidtk line, the demo CI job's submodule checkout, NPM_AUDIT_SCOPE, and the vendor/ exclusions in public_hygiene.py, .flowmarkignore, pyproject.toml, and SUPPLY-CHAIN-SECURITY.md's "vidtk Submodule" section; rerun every demo on the release and keep `make demo-check` in CI.

Added by https://github.com/jlevy/metabrowser/pull/1016 (branch claude/vendor-vidtk).

## Notes

State on 2026-12-02 (PR #1016, layer 5 of native stack 988 on #1014, which it starts: gui-demo toolkit deleted, adapter kept).
- Pin: vendor/vidtk at be0551b (phase-2-chrome, jlevy/vidtk#6, top of vidtk stack 7 today). Move it to the stack tip once #8 joins stack 7.
- Filmed through the submodule: transitions-chrome and quick-chrome on Chrome; results are in #1016. quick-chrome fails only the loading/holds checks, on Metabrowser busy states (Pulls title .mb-refreshing, the guide loading line), which belong in the app.
- Deferred: quick-macos-frame and every macOS demo. The macOS layer is a follow-up after vidtk stack 7.
- vidtk bug to fix there, not here: vidtk prepare refuses a GUI make MP4 ("has a receipt vidtk did not write"); src/publish/files.ts expects kind vidtk.render, GUI make writes vidtk.gui-render (src/render/gui.ts).
- Publishing: the README demo declaration is vidtk default docs/demos/metabrowser-demo.json; the release targets (tag demos) belong to #1012. make demo-prepare runs only prepare, embed, check, and runs no gh.
