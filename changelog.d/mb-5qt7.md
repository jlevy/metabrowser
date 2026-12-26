- Split GitHub API self-ceilings and prefetch reserves cleanly between REST (`core`) and
  GraphQL (`graphql`), refund zero-point and `304 Not Modified` prefetch runs, schedule
  `NetworkSlots` by lane priority with separate Git transfer and interactive API pools,
  warm pull-request status/checks, visible stack members, and repository labels online
  for offline reading, remove redundant per-page account checks during pull-request file
  pagination, and skip redundant `state.yml` rewrites and noisy startup fetches while
  offline.

- Add trust-profile-safe conditional `ETag` / `304 Not Modified` validation across
  pinned Git revision content routes, `GET /api/kpress/render`, and rendered GitHub
  pull-request assets; split pull-request conversation timelines into cache-only
  `GET /api/plugin/github/pull-timeline` and coordinator-managed
  `POST /api/plugin/github/pull-timeline-refresh` with incremental partial-page
  persistence; unify client keeps (`view=types`, `pull-size`, stack comparisons, and
  hover prefetch ETags); and fall back gracefully offline for external avatars, broken
  inert images, print preview, link cards, and guided reviews.
