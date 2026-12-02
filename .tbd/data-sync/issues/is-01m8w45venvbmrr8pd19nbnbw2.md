---
type: is
id: is-01m8w45venvbmrr8pd19nbnbw2
title: Remove the vidtk submodule once vidtk is on npm
kind: task
status: open
priority: 3
version: 2
labels: []
dependencies: []
parent_id: is-01m8q4gntff7xgxwf2wddarzpg
created_at: 2026-12-02T19:37:20.082Z
updated_at: 2026-12-02T19:52:58.926Z
---
Remove the transition-time vidtk submodule at vendor/vidtk once vidtk is released on npm with what Metabrowser's demos use (the GUI backends, prepare, check).

docs/development.md, "Leaving the Submodule", lists the steps: add vidtk at that exact version as a dev dependency reviewed under SUPPLY-CHAIN-SECURITY.md's Audited First-Party Exceptions (so `make audit` covers it); point explorations/gui-demo/demo.mjs (VIDTK) at the installed package; `git rm vendor/vidtk` and remove the `vidtk` and `demo-audit` targets, install's vidtk line, the demo CI job's submodule checkout, NPM_AUDIT_SCOPE, and the vendor/ exclusions in public_hygiene.py, .flowmarkignore, pyproject.toml, and SUPPLY-CHAIN-SECURITY.md's "vidtk Submodule" section; rerun every demo on the release and keep `make demo-check` in CI.

Added by https://github.com/jlevy/metabrowser/pull/1016 (branch claude/vendor-vidtk).
