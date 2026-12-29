---
type: is
id: is-01mb21r57ck2zak4pak8xy13q0
title: "Harmonize PR and Issue headers: ages row after title, unified badge+label row, branch row before author merge sentence"
kind: task
status: open
priority: 1
version: 2
labels: []
dependencies: []
parent_id: is-01m7wysf407hkpj5n35r533gzc
created_at: 2026-12-29T23:21:44.427Z
updated_at: 2026-12-29T23:25:25.657Z
---
On Pull Request pages (and consistently on Issue pages and Stack pages where applicable):
1. Title + #number
2. Dedicated ages/meta row immediately under the title: 'Opened 2d ago · [💬 N comments] · Browse code' (plus stack chip at trailing edge on PRs)
3. Unified wrapping row of status/readiness badges AND GitHub labels/issue-type tags together on one line: e.g. '[ Open ] [ Ready to merge ] [ repo tooling ] [ plans and docs ] [ research ]' on PRs and '[ Open ] [ Issue Type ] [ label1 ] [ label2 ]' on Issues
4. On PRs: '<head> → <base>' branch line ABOVE '<author> wants to merge N commit(s)', followed by the commit/files/diff size summary line.
