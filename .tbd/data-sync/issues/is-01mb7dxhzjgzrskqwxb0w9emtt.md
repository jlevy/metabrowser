---
type: is
id: is-01mb7dxhzjgzrskqwxb0w9emtt
title: Remove website/build.py KPress standalone workarounds after jlevy/kpress#112 lands
kind: task
status: open
priority: 3
version: 1
labels: []
dependencies: []
created_at: 2027-01-01T01:30:36.401Z
updated_at: 2027-01-01T01:30:36.401Z
---
Upstream issue: https://github.com/jlevy/kpress/issues/112. Once KPress natively sets 0644/0755 permissions on materialized assets, adds media=print on print.css/print-fonts.css, supports early host font-override tokens before style-tokens.css, and prunes unused theme.js/syntax.css/fonts (plus exposes license notices), remove the corresponding post-processing workarounds in website/build.py.
