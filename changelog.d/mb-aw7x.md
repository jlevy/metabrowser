- Add a **Show merges** checkbox (off by default) to the Commits tab toolbar, moving the
  commit tally into its own metadata band directly below to match Files, Pulls, and
  Issues. When unchecked, plain merge commits omit their repetitive messages and compress
  into spring-spaced graph connectors that tighten across consecutive merge runs while
  staying clickable and hoverable; ref-bearing merges keep their chips without their
  merge subject, and checking **Show merges** restores full rows instantly without
  refetching
  ([Git History Interface](docs/project/architecture/arch-interface-git-history.md#show-merges-and-compact-merge-rows)).
