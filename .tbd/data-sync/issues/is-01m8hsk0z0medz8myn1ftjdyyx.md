---
type: is
id: is-01m8hsk0z0medz8myn1ftjdyyx
title: Serve and link source-qualified code views
kind: task
status: closed
priority: 2
version: 19
spec_path: docs/project/specs/done/plan-2026-12-24-navigation-history-stack-and-macos-polish.md
delegate: codex@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01m8hsk1j3j63phape41hbvq5f
parent_id: is-01m8hj8hnhgn8342g68ddfp1ra
child_order_hints:
  - is-01m8j581hnzxjs0wfdbr95dn39
  - is-01m8j5825ynh5y7hqkcxjkdbzs
  - is-01m8j582v3df8haa60kvwavhsx
  - is-01m8j583ds2m9dvnqmxbdzf4sg
  - is-01m8j583ys04jv8y4a48zqfkhd
  - is-01m8j584h8fktvqypc21gm350b
  - is-01m8j5zn2e4a6gcfc4xgg6yy82
  - is-01m8j5znhvpagsgj2ydxr7qq8s
  - is-01m8j6e58v78yc102fm4fqw6vr
  - is-01m8j7yys1ydcfr2d07nsgants
  - is-01m8jvbck8gr2h0f0appbpap4q
  - is-01m8jw0xn9cmz3jf1tzx36w3ws
hold: null
hold_until: null
created_at: 2026-11-28T19:19:53.055Z
updated_at: 2026-12-25T01:48:50.595Z
started_at: 2026-11-28T22:19:48.682Z
closed_at: 2026-11-29T05:44:03.822Z
close_reason: "The navigation stack #942 passed exact-head Linux and macOS workflows across #930, #940 and #941. Browser and native history, branch freshness, pinned revisions, clipboard, and title-bar layout were verified end to end. Independent reviews, guides, and disposition replies are published."
resolution: null
duplicate_of: null
---
Keep the source in page, data, raw media, and generated links. Point Browse code and source selection at ordinary links. Use the existing shared page lifecycle for freshness.

## Notes

Browser layer #941 at f56264f5 has its clean Astra follow-up in review G. It covers the source chooser, Home and View on GitHub, qualified raw and live-log reads, cached-origin commit links, and metadata-only file existence checks.
