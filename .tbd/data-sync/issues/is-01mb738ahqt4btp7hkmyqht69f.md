---
type: is
id: is-01mb738ahqt4btp7hkmyqht69f
title: Responsive main-pane and nav-column horizontal gutters via continuous container ramps
kind: task
status: closed
priority: 2
version: 4
delegate: antigravity-52589921@spud10.local
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
hold: null
hold_until: null
review: null
created_at: 2026-12-31T22:24:14.902Z
updated_at: 2027-01-01T01:41:38.087Z
started_at: 2026-12-31T22:25:02.749Z
closed_at: 2027-01-01T01:41:38.087Z
close_reason: "Merged to main via PR #1393 (Stack #1392, bca77e9): continuous pane-width responsive main and nav gutters with registered @property lengths, leaf-subtree firewall, and smooth nav-collapse glide."
resolution: null
duplicate_of: null
---
Key --content-padding-x/--content-padding-y on .preview-frame inline-size (16px floor -> smooth 6cqi-24px ramp -> 96px cap) and introduce --nav-padding-x on .tree-pane inline-size (8px floor -> smooth 4cqi ramp hitting 12px at 300px default -> 20px cap) with a leaf-subtree style firewall (6.1x faster on 28k nodes), decoupling pre-existing double-padding in Source/Agents and updating nav-collapse glide & toggle anchoring.

## Notes

PR #1393: https://github.com/jlevy/metabrowser/pull/1393
