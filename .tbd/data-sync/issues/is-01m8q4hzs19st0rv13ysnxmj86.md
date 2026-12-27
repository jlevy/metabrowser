---
type: is
id: is-01m8q4hzs19st0rv13ysnxmj86
title: "gui-demo: window camera and optional window frame (ScreenCaptureKit, no grant)"
kind: task
status: closed
priority: 2
version: 7
spec_path: docs/project/specs/active/plan-2026-12-01-shared-demo-toolkit.md
delegate: claude-code@spud10
labels: []
dependencies:
  - type: blocks
    target: is-01m8q4j1atbjfy9t1jzz8y8c0y
  - type: blocks
    target: is-01m8q4j9qgexfz4p89pz55607v
parent_id: is-01m8q4gntff7xgxwf2wddarzpg
hold: null
hold_until: null
created_at: 2026-11-30T21:07:45.563Z
updated_at: 2026-12-27T15:42:12.137Z
started_at: 2026-11-30T21:08:29.015Z
closed_at: 2026-11-30T22:13:17.559Z
close_reason: Window camera and optional frame done (a34d3a01b, 9a48814ac). Framed and unframed native quick videos pass all 8 verify checks; frames compared by decoded picture.
resolution: null
duplicate_of: null
---
ScreenCaptureKit films the host's own window via SCShareableContent.currentProcess with no Screen Recording grant. Cameras window and window-frame; the frame is AppKit's own title bar rendered in-process (whole-window capture shows macOS's sharing indicator in place of the traffic lights), accent pinned per process. Stage frame mode draws the title bar, 17pt corners, and a macOS shadow. Done when a framed and an unframed native video pass all 8 verify checks.

## Notes

Committed a34d3a01b on claude/gui-demo-native (PR #989). Window camera (window, window-frame) films the host window with no grant. Frame = AppKit title bar still rendered in-process with NSWindowSharingSessionRecipientIndicator hidden (macOS lays it over the traffic lights while SCK films); accent pinned via argument-domain defaults; stage draws 17pt corners (measured from SCK alpha, 35 px at 2x) and shadow. First framed video passed all 8 verify checks (before the indicator fix). Remaining: re-render framed and unframed after the fix and confirm verify ok.
