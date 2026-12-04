---
type: is
id: is-01m904cb07g2130wxhdmhkzyt2
title: Remove the unsupported Vidtk npm exemption and keep the audited pin
kind: bug
status: open
priority: 2
version: 1
labels: []
dependencies: []
parent_id: is-01m9045ej0f9cwp4v6g69taxzw
created_at: 2026-12-04T08:57:50.342Z
updated_at: 2026-12-04T08:57:50.342Z
---
Senior review A1 on #1065 observed npm 11.16.0 warning that min-release-age-exclude is unsupported. Preserve min-release-age and ignore-scripts, rely on the reviewed exact lock for the existing Vidtk version, and verify a clean hosted replay.
