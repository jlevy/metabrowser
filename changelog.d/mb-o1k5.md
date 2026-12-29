- Upgraded the repository Events model (`/api/updates` and `/api/updates/item`) with a
  single-source verb-first taxonomy (`updates/verbs.py`), deterministic R1–R6
  subsumption (`updates/subsumption.py`) folding release tags, merge commits, head
  branch creations and deletions, and native PR stacks into pre-collapsed
  `Associated events` payloads without data loss, enriched inline PR review comments,
  ready-for-review transitions, and issue-closer attribution, and snapshot-anchored `v2`
  multi-span pagination (`anchored_now`) that walks Git history past
  `UPDATES_COMMITS_CAP` without resetting on minute boundaries
  ([Unified Activity Events Model](docs/project/architecture/arch-object-model.md#unified-activity-events-model-apiupdates)).

- Rebuilt the `Activity` (`Y`) tab around virtualized (`windowed: true`) infinite
  scrolling defaulting to the `All` window, verb-first wide rows with compact `[💬 N]`
  comment tallies, pre-collapsed `Associated events (N)` disclosures (inline and lazy
  `/api/updates/item` resolution plus stack PR/plumbing sub-groups), `Comments` and
  conditional `Stacks` filter chips with honest `raw_counts_by_kind` badges, automatic
  ungrouping and a `Raw` toggle with `via …` provenance links, inline GitHub
  source-horizon dividers, and end-of-window expansion controls
  ([Activity Tab](docs/project/architecture/arch-interface-files.md#activity-tab)).

- Upgraded Repository Overview’s `Recent Activity` panel with `selectOverviewEvents`
  (prioritizing Tier-1 workflow milestones and standalone Tier-2 Git events over Tier-3
  ref plumbing, with local-Git fallback) and verb-first single-line rows carrying
  semantic badges, `gitMerge` checkmark glyphs, entity refs (`Stack #N`, `#N`, tag
  chips, short SHAs), `[💬 N]` comment tallies, and avatar-preserving repaints
  ([Activity Events and Overview Highlights](docs/design-system.md#activity-events-and-overview-highlights)).
