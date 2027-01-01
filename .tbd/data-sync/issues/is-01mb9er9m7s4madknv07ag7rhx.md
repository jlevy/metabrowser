---
type: is
id: is-01mb9er9m7s4madknv07ag7rhx
title: Adopt upstream KPress embedded-prose, measure, table, and print CSS hooks (jlevy/kpress#113)
kind: task
status: open
priority: 3
version: 1
spec_path: docs/project/specs/active/plan-2027-01-01-unified-text-width-measure.md
labels: []
dependencies: []
parent_id: is-01mb9dv7q9ecbdxf4t65n6evfj
created_at: 2027-01-01T20:23:41.445Z
updated_at: 2027-01-01T20:23:41.445Z
---
Once jlevy/kpress#113 (https://github.com/jlevy/kpress/issues/113) lands in a released KPress version, remove Metabrowser's local CSS overrides in src/metabrowser/static/styles.css for: --kpress-measure host bridge / 2px card border delta, compact .chrome-prose blockquote and list indents, upright sans h2 override, table wrapping/align defaults, heading+block proximity, bare indented pre framing, and WebKit @page margin fallback.
