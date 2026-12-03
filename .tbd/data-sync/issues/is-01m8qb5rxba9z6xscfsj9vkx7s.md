---
type: is
id: is-01m8qb5rxba9z6xscfsj9vkx7s
title: Make the macOS Settings window larger and resizable
kind: bug
status: closed
priority: 2
version: 8
spec_path: docs/project/specs/active/plan-2026-11-30-setup-doctor-and-agent-troubleshooting.md
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/pull/1000#issuecomment-7333614094
    title: Syntax-checked Doctor and resize integration patch
    at: 2026-12-02T03:11:23.140Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1029
    at: 2026-12-03T01:14:26.358Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8pycdsqg2smy0x5w4q870fs
hold: null
hold_until: null
review: null
created_at: 2026-11-30T23:03:25.350Z
updated_at: 2026-12-03T06:13:24.080Z
started_at: 2026-11-30T23:03:38.515Z
closed_at: 2026-12-03T06:13:24.079Z
close_reason: "Resizable Settings shipped in #1029, atomic merge d0e2e37. Real-window geometry, frame preservation and exact hosted native checks passed."
resolution: null
duplicate_of: null
---
Open the native Settings window at a modestly larger size, allow dragging its edge, and keep the user’s chosen size while switching between Setup, Plugins, and Check Setup. Preserve usable minimums and fit on smaller displays.

## Notes

Implemented and independently reviewed at 6abf839f. All 13 native Settings tests passed,
including viewport bounds and frame preservation across tabs and reopening.
Deployed the integrated development app d7d8eb09, preserving the already selected
preview runtime 6d50a92 and its Contents update.
Guide ready for the dependent PR after Setup publishes.

2026-12-03 release preparation: published focused draft PR
https://github.com/jlevy/metabrowser/pull/1029 on codex/native-settings-resize-release,
exact child 64ce97941e7b44c0e43825db6b160d136ac45c7e. Formal stack #1030 is #1000
(unchanged b254b186fbefe50199b834ea6caeca0c4ae6f271) then #1029. Adapted preserved
reviewed resize commit 97cc37b41bf7d8f617774286ad4aef5ada316eff; parent Doctor model
remains byte-for-byte unchanged.
AppKit owns the resizable viewport, switching panes/reopening/report changes preserve
its chosen frame, and each pane has one scrolling body.
One shared Copy Command footer action makes duplicates impossible and retains the parent
safe-copy guard. Independent Astra review cleared exact child source.
Exact primary and combined-stack CI 47008925217 attempt 2 passed; native 47008925055
passed 881 Swift tests (796 unit/live,61 WebKit,23 Settings/Folder window,1 exit
stress), app/DMG builds, ad-hoc release rehearsal and both downloader checks.
The documented mb-y7lw tooltip-row flake passed one targeted retry without changes.
Local lint/syntax/Markdown checks passed; no local full make verify or native execution
was claimed for this child while disk constrained.
Guide pins and every reference verified.
Native artifact source is Actions merge d41ef657a6863b2ef79d812733c4301e0dab1e3a, not
the literal child head.
Both layers remain draft/unmerged for coordinator review; human resize/VoiceOver checks
and signed release qualification remain separate.
Neither layer blocks CLI 0.16.0; no CLI minimum/global tool/live app change.
