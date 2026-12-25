---
type: is
id: is-01m8jxgm8wn002rax31cqnh4xr
title: Use Source Sans 3 for the native project title and URL in Clean mode
kind: task
status: closed
priority: 2
version: 8
spec_path: docs/project/specs/done/plan-2026-12-24-navigation-history-stack-and-macos-polish.md
labels: []
dependencies: []
parent_id: is-01m8hj8h41e2h8xzznm95n3bpq
created_at: 2026-11-29T05:47:43.259Z
updated_at: 2026-12-25T01:50:05.413Z
closed_at: 2026-11-29T06:33:22.026Z
close_reason: "Approved and verified in #941 on 62ac3e1a. Linux and macOS CI passed, guided reviews are pinned, and the isolated app demo is rebuilt."
resolution: null
duplicate_of: null
---
Use Source Sans 3 Semibold project titles and 13-point Regular URL text in Clean mode. Honor System Fonts. Use separate borderless Copy and Open in Default Browser icons before a plain address label. Check compact layout, proportional fitting, and the exact link handed to the browser.

## Notes

Final head 62ac3e1a uses 13-point Source Sans 3 Regular for Clean URL text, Semibold for the project title, and the system faces in System Fonts. Plain address, separate Copy and Open in Default Browser icons. AppKit verified both icons and address at 480 and 1,000 points, including exact accessibility help on compact addresses. The isolated demo remains open. Clipboard matched the full branch URL, and the arrow handed it to the macOS default browser (Arc); the demo server recorded a separate successful load of the exact URL. Astra review P and both exact CI runs are complete.
