---
type: is
id: is-01mbapdkjdphffgd0cc7b3pj5d
title: "Decision: separate loopback admin control listener with 0600 token file for out-of-DOM control"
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
review_changed_at: 2027-01-02T07:58:45.118Z
created_at: 2027-01-02T07:56:54.214Z
updated_at: 2027-01-02T07:58:45.118Z
---
Options: (A) separate loopback-only 127.0.0.1:0 HTTP control listener per metab serve instance authenticated by a random 256-bit control_token in an owner-only 0600 JSON file inside 0700 state_directory()/run/; (B) POSIX AF_UNIX control socket.

## Notes

Tentative decision (Option A): use a separate loopback-only control listener authenticated by a 0600 descriptor file inside 0700 state_directory()/run/, preserving strict out-of-DOM isolation (distinct port/origin and token unavailable to browser DOM or non-loopback binds) without requiring AF_UNIX.
