---
type: is
id: is-01m8man7ht6445k067teksa6g4
title: Fix the native app window maximize control
kind: bug
status: closed
priority: 2
version: 6
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/962
    at: 2026-11-29T19:16:36.612Z
delegate: codex@spud10.local
labels:
  - macos
dependencies:
  - type: blocks
    target: is-01m8men4j995t96p5m3f8n64y3
hold: null
hold_until: null
created_at: 2026-11-29T18:56:39.988Z
updated_at: 2026-11-29T23:19:53.530Z
started_at: 2026-11-29T18:58:51.969Z
closed_at: 2026-11-29T23:19:53.528Z
close_reason: "Merged #962 at 7eb14ccea29b8e667ee74ad2eb137ec492044883 after exact hosted make verify, both hosted CI runs, 852 local Swift tests, Astra Review B and verified standard green control fullscreen entry and exact frame restoration on macOS 26.5.2. Exact fix deployed locally as development build 6568."
resolution: null
duplicate_of: null
---
The user reports that the native Metabrowser window’s maximize button has no effect. Investigate the green window control, native zoom and fullscreen behavior, and effective macOS window settings. Fix the confirmed cause in a standalone PR and verify the native interaction.

## Notes

Review A1 fixed by 4f86f8eff in PR #962. A physical click on the previous app raised an AppKit exception while the title bar moved into its fullscreen companion window. On macOS 26.5.2 the isolated fixed app activated the standard green control through AppKit, completed visible fullscreen entry and returned to the exact starting frame on exit. The full local native suite passed (852 Swift tests). The fixed build was exercised through the native action. Physical click and Option-click are manual checks. Review disposition: https://github.com/jlevy/metabrowser/pull/962#issuecomment-7263715502. The unrelated external APFS watcher failure is tracked as mb-vk94.
