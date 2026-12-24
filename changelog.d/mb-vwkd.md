- Added read-only `/issue/<n>` detail pages with shared Conversation rendering,
  right-hand metadata rail, sticky scroll header, comment permalinks, reactions,
  minimized disclosures, full issue and pull-request timelines, chronologically nested
  pull-request review threads with suggestion previews, `#N` / `GH-N` / `owner/repo#N`
  autolinking, issue hover previews, in-app `Activity` issue links, and `Contributors`
  issue metrics and recent issues.

- **App contract:** Added `"issue"` to `PresentKind`
  (`metab open <url> --dry-run --json`) and `SelectionKind`, and reduced GitHub
  `/issues`, `/issues/<n>[#issuecomment-<id>]`, and `/pulls` URLs to `/issues`,
  `/issue/<n>[#issuecomment-<id>]`, and `/pulls`.
