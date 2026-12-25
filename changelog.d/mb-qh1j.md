- Align the `/pulls` operational status bar and advisory banner with the main pane
  content gutter (`--content-padding-x` plus `--reading-inset`) instead of sidebar
  padding, stop rendering breathing loading skeletons or an empty-filter message when
  saved GitHub data fails with `newer_cache` or another refresh failure, and expose the
  **Reset saved data** recovery action on Overview, Pulse, Activity, and Contributors
  notices. One press of **Reset saved data** now recovers every view: Overview, Pulse,
  Activity, Contributors, the Pulls tab, `/pulls`, the pull request page, and the stack
  page all fetch again, where before only the view pressed did (`mb-qh1j`).
