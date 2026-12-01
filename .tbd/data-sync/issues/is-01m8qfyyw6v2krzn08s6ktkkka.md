---
type: is
id: is-01m8qfyyw6v2krzn08s6ktkkka
title: "gui-demo: native overview tooltip wait failed twice under load"
kind: bug
status: open
priority: 2
version: 1
labels: []
dependencies: []
created_at: 2026-12-01T00:27:04.955Z
updated_at: 2026-12-01T00:27:04.955Z
---
In two native (macos, window-frame) takes of scenarios/quick.md at load averages 66-145, a tooltip wait fell back to its bound: once tooltip.shows(src) after hovering overview.cell(src/), once tooltip.shows(files) on the Python legend. The page saw the final pointer move on the target. Probes (attic/gui-demo/probe/tipnative.mjs) with the camera on, the helper injected, and a fresh corpus clone all pass, and an instrumented take passed. Mechanism not found: find it before calling it anything else.
