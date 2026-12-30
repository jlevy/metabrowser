- Add a **Show merges** checkbox (off by default) to the Commits tab toolbar, move the
  commit tally into its own metadata band directly below to match Files, Pulls, and
  Issues, and make the commit graph’s edge swappable via `data-graph-side` (defaulting
  to `"left"`, with `"right"` mirroring the graph onto the right edge).
  When **Show merges** is unchecked, plain merge commits omit their repetitive messages
  and compress into spring-spaced graph connectors while keeping uniform commit dots,
  click/hover support, and full-height ref chips on ref-bearing merges; checking **Show
  merges** restores full rows instantly without refetching
  ([Git History Interface](docs/project/architecture/arch-interface-git-history.md#show-merges-and-compact-merge-rows)).

- Style the Files tab’s right-aligned byte totals in the navigation metadata band with
  the shared `.size` / `.size-large` byte-size hue (dimmed on the ignored line to match
  gitignored tree rows below;
  [Navigation Metadata Line](docs/design-system.md#navigation-metadata-line)).
