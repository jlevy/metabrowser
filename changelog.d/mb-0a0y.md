- Use the shared `.content-body` outer gutter consistently across Pulse, Activity,
  Contributors, and Treemap (with `--content-wide-max-width` on wide dashboards), flush
  Overview section headers, and tighter leading padding on notched tag chips.

- Use a compact branch/tag chip inside the Files-tab chooser trigger and replace the
  duplicated current-ref row at the top of the opened chooser menu with a single muted
  mode heading (`Local mode`, `Local mode · read-only revision`, `Cloud mirror mode`, or
  `Local mirror mode`).

- Replace generated `U+2009` thin-space pseudo-elements on inline link destination icons
  with CSS inline padding (`--link-icon-gap`) so serif webfonts never render
  missing-glyph boxes between link icons and text.

- Rename Overview headings to `Repo Summary` and `Files Summary`, unify Overview preview
  lists (`Top Contributors`, `Recent Branches`, `Releases`, and `Recent Activity`) on
  `OVERVIEW_PREVIEW_LIMIT` with `Total` qualifiers on sliced heading tallies, remove
  interior horizontal rules around sub-sections inside `Repo Summary`, promote
  `Releases` to the sub-section heading register, and drop duplicate latest-release and
  CI status items from the root standing line.

- Align leading icons and disclosure toggles on multiline Activity and `mountList` rows
  to the first line.

- Lower Markdown automatic table-of-contents thresholds (`TOC_MIN_HEADINGS` and
  `TOC_MIN_WORDS`) so repository READMEs and medium-length guides display a table of
  contents while short notes remain uncluttered.
