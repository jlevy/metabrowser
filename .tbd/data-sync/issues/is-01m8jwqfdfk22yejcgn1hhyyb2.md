---
type: is
id: is-01m8jwqfdfk22yejcgn1hhyyb2
title: Audit Metabrowser typography across browser and macOS
kind: task
status: closed
priority: 2
version: 5
spec_path: docs/project/specs/done/plan-2026-12-24-navigation-history-stack-and-macos-polish.md
labels: []
dependencies: []
parent_id: is-01m8hj8hnhgn8342g68ddfp1ra
created_at: 2026-11-29T05:33:59.077Z
updated_at: 2026-12-25T01:50:04.845Z
closed_at: 2026-11-29T05:35:35.808Z
close_reason: Completed the web/native inventory, verified the existing font contract in Chrome, and recorded packaging and AppKit tradeoffs.
resolution: null
duplicate_of: null
---
Audit the resolved monospace families for corresponding code-like content and the Clean and System sans families across the web app and macOS. Check actual font packaging and native platform guidance, and record the scope of any consistency change.

## Notes

Clean uses KPress Source Sans 3 for web chrome. PT Serif remains the default document reading face, with Sans as a reader preference. Source, diffs, code in Markdown, and raw logs share the same mono token. The native URL and diagnostics use AppKit/SwiftUI system mono, matching WebKit on macOS. Chromium on macOS generally resolves Menlo. A bundled cross-engine mono would be an explicit design-system and metrics change. Clean intentionally uses an optional sidebar alias to prevent late layout shifts. The System mode preload still fetches Source Sans without rendering it. The source runtime provides Latin WOFF2; the native package has no desktop fonts. Apple recommends the system variants for title, controls, menus, and tooltips. Matching Clean for app-drawn native text is feasible with desktop font assets, process-local registration, and preference/metrics integration. The typography contract, embedded sidebar delivery check, and short-commit sizing tests passed locally (19 focused checks and live Chromium).
