---
type: is
id: is-01maz140arb2f3yk87vs8ff41s
title: Build interactive Design System Playground (docs, diffs, widgets, repo overview + live font/token choosers)
kind: feature
status: closed
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-12-28-design-system-playground.md
delegate: antigravity-969a4d86@spud10.local
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
hold: null
hold_until: null
review: null
created_at: 2026-12-28T19:13:00.758Z
updated_at: 2026-12-28T21:09:46.406Z
started_at: 2026-12-28T19:13:51.981Z
closed_at: 2026-12-28T21:09:46.406Z
close_reason: Implemented modular Design System Playground reusing live Metabrowser ASGI app and dogfooding Metabrowser widgets, verified in Chrome with zero errors, committed e965f3553
resolution: null
duplicate_of: null
---
Build a reusable local developer tool (devtools/design_playground.py) serving a single representative Metabrowser design-system page with tabs for Large Docs (rendered via real KPress from repo docs like docs/design-system.md and README.md), Large Diffs (real multi-file repo diff using production diff styles & markup), Widgets & Controls (real filterControls, refChip/compactRefLabels, actorIdentity, counterpartButton, buttons, badges, menus, scrollbars, narrow nav pane), and Repo Overview & Lists (real .view-header, standing bar, overview panels, Commits nav rows, commit page, Pulls/Issues rows), plus a sticky live tuning bar with Theme (Light/Dark/Monochrome), UI Font Set (Clean/System), Reading Font (Serif/Sans), Monospace Font chooser (Platform, Planetaire Mono Text, Source Code Pro, Google Sans Code, IBM Plex Mono, Geist Mono, Commit Mono, JetBrains Mono), live token sliders (inline/block mono scales, font sizes, scrollbar width, selection check marks, optical centerline debug overlay), live x-height ratio readouts, and Copy CSS / Reset controls.
