---
type: is
id: is-01m8mpk1zkd407t57z6b9pny7v
title: "PR #965 B1: preserve body type below the header measurement context"
kind: bug
status: closed
priority: 2
version: 3
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m8mpja43gwjvwye1yvf87bzr
hold: null
hold_until: null
created_at: 2026-11-29T22:25:11.663Z
updated_at: 2026-11-29T22:59:11.891Z
started_at: 2026-11-29T22:28:52.040Z
closed_at: 2026-11-29T22:59:11.889Z
close_reason: Fixed shared header type inheritance at a06bf309b; production Chrome confirmed default and enlarged font geometry. Astra Review C approved.
resolution: null
duplicate_of: null
---
B1 Medium from Review B https://github.com/jlevy/metabrowser/pull/965#pullrequestreview-6105110051 at 0bdab30b3fed2c1f80b1064c3614041848a4c795, src/metabrowser/static/styles.css:5790. Common header small-font measurement context leaks into Agent Session stat values/family links/status and expanded Pull error Details, shrinking body text from 14 to 12 px. Restore content-child body inheritance without overriding explicit typography; test body content and normal/enlarged metadata geometry.
