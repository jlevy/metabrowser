- Replaced manual “Show more” and “Load more” pagination buttons across the Network
  Events popover, Event Log, `/pulls`, `/issues`, Issues sidebar, Contributors
  directory, Agent session event stream, Pulse expanded Releases, and Activity feed with
  automatic scroll-driven pagination via `mb.mountInfiniteScrollSentinel`, backed by a
  static gate (`docs/design-system.md#automatic-scroll-driven-pagination`).
