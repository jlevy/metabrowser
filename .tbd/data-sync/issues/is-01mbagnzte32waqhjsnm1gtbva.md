---
type: is
id: is-01mbagnzte32waqhjsnm1gtbva
title: "PR #1461 A3: _PayloadCache.__setitem__ allows serialize=False downgrade and over-budget projection=yaml spawns needless thread"
kind: bug
status: closed
priority: 2
version: 3
spec_path: docs/project/specs/active/plan-2027-01-01-scalable-softschema-and-structured-browsing.md
delegate: antigravity-1971732f@spud10.local
labels: []
dependencies: []
parent_id: is-01mbafm5xf08v4s7kwqdk5fbmt
hold: null
hold_until: null
review: null
created_at: 2027-01-02T06:16:37.449Z
updated_at: 2027-01-02T07:22:57.899Z
started_at: 2027-01-02T06:16:58.770Z
closed_at: 2027-01-02T07:22:57.899Z
close_reason: "Fixed in commit 75edff84f1dd47b41f15f416cd00072628ef57d2 (PR #1461 Review A); verified by targeted DOM/pytest/golden regression tests and 24/24 green CI checks."
resolution: null
duplicate_of: null
---
Review A (https://github.com/jlevy/metabrowser/pull/1461#pullrequestreview-6588527903) A3 (Medium). Location: src/metabrowser/builtin_plugins/structured/parser.py:424-441,581-590, structured/__init__.py:267-276. Prevent _PayloadCache.__setitem__ from downgrading a serialized=True entry to serialized=False, short-circuit over-budget ?projection=yaml without thread dispatch, and add unit tests.
