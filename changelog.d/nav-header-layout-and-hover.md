- Reordered the navigation column header to group `[Repo name] [i] [gear]` on the left
  and right-align `[refresh] [cloud status]` on the right, anchoring the Metabrowser
  menu cleanly inside the navigation column at narrow widths.

- Unified the frameless chrome hover treatment (`--chrome-hover-*` tokens: transparent
  resting border raising a hairline hover border, hover surface, and matching corner
  radius with zero layout shift) across the navigation Home link (`.header-path`),
  header icon buttons and their open-menu states, eyebrow folder crumbs, object-list
  disclosures, GitHub list search-clear icon button, and table header/chip chrome
  controls.
