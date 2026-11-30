---
type: is
id: is-01m8qav21tg6xabjagss63vy5y
title: Make shared visibility components own app motion
kind: task
status: open
priority: 2
version: 1
labels:
  - design-system
dependencies: []
created_at: 2026-11-30T22:57:34.260Z
updated_at: 2026-11-30T22:57:34.260Z
---
Give shell and plugin widgets shared stateful reveal and disclosure components. Callers change semantic visibility, and the component owns mounting, inert or focus behavior, exit cleanup, and reduced motion. Reuse the existing disclosure structure and reveal timing, and expose the same stateful API to plugin surfaces. Route new work through those components and migrate recurring custom show/hide paths. Preserve instant navigation and responsive layout changes where the design system calls for them. Keep individual call sites free of animation durations and sequencing.
