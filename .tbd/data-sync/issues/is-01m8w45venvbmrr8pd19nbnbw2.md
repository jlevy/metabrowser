---
type: is
id: is-01m8w45venvbmrr8pd19nbnbw2
title: Remove the vidtk submodule once vidtk is on npm
kind: task
status: in_progress
priority: 3
version: 6
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8q4gntff7xgxwf2wddarzpg
hold: null
hold_until: null
created_at: 2026-12-02T19:37:20.082Z
updated_at: 2026-12-03T22:07:52.111Z
started_at: 2026-12-03T22:05:39.021Z
---
Remove the transition-time vidtk submodule at vendor/vidtk once vidtk is released on npm with what Metabrowser's demos use (the GUI backends, prepare, check).

docs/development.md, "Leaving the Submodule", lists the steps: add vidtk at that exact version as a dev dependency reviewed under SUPPLY-CHAIN-SECURITY.md's Audited First-Party Exceptions (so `make audit` covers it); point explorations/gui-demo/demo.mjs (VIDTK) at the installed package; `git rm vendor/vidtk` and remove the `vidtk` and `demo-audit` targets, install's vidtk line, the demo CI job's submodule checkout, NPM_AUDIT_SCOPE, and the vendor/ exclusions in public_hygiene.py, .flowmarkignore, pyproject.toml, and SUPPLY-CHAIN-SECURITY.md's "vidtk Submodule" section; rerun every demo on the release and keep `make demo-check` in CI.

Added by https://github.com/jlevy/metabrowser/pull/1016 (branch claude/vendor-vidtk).

## Notes

Adopt the exact vidtk-cli 0.2.0 release under the first-party rule and credit the existing verified Metabrowser demo set a4049eccc24d in the README. Do not regenerate the recording. The coordinated PR will use the live registry tarball and its lock integrity; media publication and merge are coordinated separately.
