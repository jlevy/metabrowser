---
type: is
id: is-01mbanxj89j82avwbqp3r1n1hn
title: "Decision: packages/metabrowser-backend/ in-repo packaging and PyPI cadence"
kind: task
status: open
priority: 1
version: 2
spec_path: docs/project/specs/active/plan-2027-01-01-plugin-backend-protocol.md
labels:
  - decision
  - tentative-decision
dependencies: []
parent_id: is-01mbaf78h4wzpzbhjtthx91j82
review: pending
review_changed_at: 2027-01-02T07:56:48.166Z
created_at: 2027-01-02T07:48:08.554Z
updated_at: 2027-01-02T07:56:48.166Z
---
Options: (A) in-repo workspace package packages/metabrowser-backend/ with standalone pyproject.toml (zero metabrowser dep), unpublished during v1 validation then published to PyPI; (B) separate standalone repo; (C) copyable single file.

## Notes

Tentative decision (Option A): keep packages/metabrowser-backend/ in-repo with standalone pyproject.toml and zero dependency on metabrowser so CI exercises it against metab backends check on every commit; publish to PyPI as metabrowser-backend after validating against a real downstream consumer.
