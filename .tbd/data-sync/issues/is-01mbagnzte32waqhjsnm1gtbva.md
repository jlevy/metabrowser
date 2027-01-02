---
type: is
id: is-01mbagnzte32waqhjsnm1gtbva
title: "PR #1461 A3: _PayloadCache.__setitem__ allows serialize=False downgrade and over-budget projection=yaml spawns needless thread"
kind: bug
status: in_progress
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2027-01-01-scalable-softschema-and-structured-browsing.md
delegate: antigravity-1971732f@spud10.local
labels: []
dependencies: []
parent_id: is-01mbafm5xf08v4s7kwqdk5fbmt
hold: null
hold_until: null
created_at: 2027-01-02T06:16:37.449Z
updated_at: 2027-01-02T06:16:58.771Z
started_at: 2027-01-02T06:16:58.770Z
---
Review A (https://github.com/jlevy/metabrowser/pull/1461#pullrequestreview-6588527903) A3 (Medium). Location: src/metabrowser/builtin_plugins/structured/parser.py:424-441,581-590, structured/__init__.py:267-276. Prevent _PayloadCache.__setitem__ from downgrading a serialized=True entry to serialized=False, short-circuit over-budget ?projection=yaml without thread dispatch, and add unit tests.
