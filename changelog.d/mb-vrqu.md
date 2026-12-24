- Sharpened the left notch angle on tag chips (`--git-ref-tag-notch: 6px` compact, `8px`
  standard) so tags separate clearly from branches at a glance.
- Expanded the branch chooser dropdown to fill available viewport height while clamping
  it strictly inside the viewport and re-measuring on window resize.
- Aligned upstream Activity, Pulse, and Contributors surfaces with the badge and icon
  system: replaced the Activity contributor filter chip’s Unicode `×` with the shared
  Lucide `x` SVG (`ACTIVITY_REMOVE_GLYPH`), updated `.folder-activity-feed-pill` to the
  compact square tag tokens, and converted raw `file-header-badge` spans in Activity,
  Pulse Releases, and Contributors profile headers to `mb.statusBadge(...)`.
