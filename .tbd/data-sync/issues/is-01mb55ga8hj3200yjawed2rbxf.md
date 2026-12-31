---
type: is
id: is-01mb55ga8hj3200yjawed2rbxf
title: "Owner setup O6: publish rendered metabrowser-app Homebrew cask to jlevy/tap after notarized macos-v0.3.0"
kind: task
status: deferred
priority: 4
version: 2
spec_path: docs/project/specs/active/plan-2026-11-16-macos-app-publishing.md
labels: []
dependencies: []
parent_id: is-01mb55f2xrsnyvvgp5qe1ab5en
created_at: 2026-12-31T04:25:05.038Z
updated_at: 2026-12-31T07:24:16.089Z
---
After notarized macos-v0.3.0 is verified and published (and cask lint mb-eoez passes), publish apps/macos/build/metabrowser-app.rb to Casks/metabrowser-app.rb in jlevy/homebrew-tap and document brew install --cask jlevy/tap/metabrowser-app in docs/guide-installation.md.

## Notes

Deferred per owner (2026-12-30): Homebrew is not a priority anytime soon; uv + direct GitHub Release DMG work well.
