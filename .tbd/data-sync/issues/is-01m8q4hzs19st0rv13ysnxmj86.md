---
type: is
id: is-01m8q4hzs19st0rv13ysnxmj86
title: "gui-demo: window camera and optional window frame (ScreenCaptureKit, no grant)"
kind: task
status: in_progress
priority: 2
version: 4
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
updated_at: 2026-11-30T21:08:29.021Z
started_at: 2026-11-30T21:08:29.015Z
---
ScreenCaptureKit films the host's own window via SCShareableContent.currentProcess with no Screen Recording grant. Cameras window and window-frame; the frame is AppKit's own title bar rendered in-process (whole-window capture shows macOS's sharing indicator in place of the traffic lights), accent pinned per process. Stage frame mode draws the title bar, 17pt corners, and a macOS shadow. Done when a framed and an unframed native video pass all 8 verify checks.
