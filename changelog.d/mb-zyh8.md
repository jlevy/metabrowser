- Made the `Pulls` and `Issues` tabs symmetrically overview-first: both open on `/pulls`
  and `/issues` on first visit and after Home (`0`), restore the last viewed item or
  filtered list across tab switches, return to the overview page when re-clicking the
  already-active tab (resetting filtered overviews and scrolling clean overviews to the
  top without pushing history), and mount a shared `.view-header-eyebrow` breadcrumb
  with `↑` / `U` (`header.parent`) navigation on `/pull/<n>`, `/stack/<n>`, and
  `/issue/<n>` pages ([The Tab Bar](docs/design-system.md#the-tab-bar)).

- Synchronized `Open`, `Closed`, and `All` state toggles between the sidebar and the
  `/pulls` and `/issues` overview pages without clobbering active search, facet, sort,
  or density parameters; replaced `"Fetching issues…"` on `/issues` with the delayed
  skeleton; standardized `"Pull requests"` heading casing; and closed Issues sidebar
  parity gaps (row reveal scrolling and out-of-filter switching, `aria-current="page"`,
  `1`–`9` numbered filter shortcuts, `home()` focus reset, Quick Search `openIssue` lazy
  host loading, and `/issue/<n>` native history label selectors).
