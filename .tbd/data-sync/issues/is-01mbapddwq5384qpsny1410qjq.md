---
type: is
id: is-01mbapddwq5384qpsny1410qjq
title: "Decision: universal authenticated loopback HTTP transport and --ready-file handshake for mb-backend/v1"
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
review_changed_at: 2027-01-02T07:56:53.830Z
created_at: 2027-01-02T07:56:48.400Z
updated_at: 2027-01-02T07:56:53.830Z
---
Options: (A) authenticated loopback HTTP (127.0.0.1:0 + mandatory 256-bit bearer via env/file/stdin + pre-mount 401 probe + --ready-file JSON {port, instance_id}) as the single universal v1 transport, deferring AF_UNIX as a future enhancement; (B) AF_UNIX default on POSIX plus loopback for dev/Windows.

## Notes

Tentative decision (Option A, confirmed in chat): standardize v1 on authenticated loopback HTTP with pre-mount 401 enforcement and --ready-file handshake to avoid two transports, stale socket files, and macOS 104-byte sun_path limits; keep AF_UNIX as a future optional enhancement.
