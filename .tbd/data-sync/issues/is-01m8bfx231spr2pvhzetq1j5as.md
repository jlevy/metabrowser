---
type: is
id: is-01m8bfx231spr2pvhzetq1j5as
title: "macOS app: the repository bar for undecided clones"
kind: task
status: closed
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-11-12-plugin-sources.md
labels: []
dependencies: []
parent_id: is-01m78ftefp9ks9100ebsm7sm29
review: null
created_at: 2026-11-26T08:35:09.537Z
updated_at: 2027-01-02T04:29:27.858Z
closed_at: 2027-01-02T04:29:27.858Z
close_reason: "Superseded: archiving plan-2026-11-12-plugin-sources.md and retiring PR stack #944-#949 in favor of a new end-to-end plan for separate trusted HTTP plugin backends."
resolution: null
duplicate_of: null
---
Phase 4, macOS app (plan: The macOS App), split from mb-mtpe. The repository bar for an undecided clone or a new provider: Trust (grants confined where a backend exists, by running metab ROOT --plugins-trust --expect SHA256 with the hash it displayed), Review (the full consent and the choice of full), and Not Now (for the window, not recorded). A missing environment is reported with what the repository documents and never set up. Each command and key the bar reads is declared in apps/macos/metab-contract.toml with its golden block and a changelog fragment, the metab release is a minor, and MetabRequirement.minimumRelease is raised; there is no path for an older metab. A live test stops a folder and checks that no worker remains. README and arch-macos-app.md sections.
