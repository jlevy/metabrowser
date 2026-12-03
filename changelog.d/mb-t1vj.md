- Pull request and stack change summaries stop waiting when a metadata request times
  out, allowing other summaries to load while retaining the normal retry delay.
- A stalled request can no longer keep a stack’s changed files loading indefinitely.
  Slow comparison downloads retain their normal lifetime.
