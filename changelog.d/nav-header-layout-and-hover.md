- Reordered the navigation column header to group `[Repo name] [i] [gear]` on the left
  and right-align `[refresh] [cloud status]` on the right, keeping header controls
  non-overlapping down to the 180 px minimum sidebar width and floating the Metabrowser
  menu on the document body anchored under the gear button so it never clips at narrow
  sidebars or detaches at wide sidebars.

- Unified the frameless chrome hover treatment (`--chrome-rest-border` and
  `--chrome-hover-*` tokens: transparent resting border raising a hairline hover border,
  hover surface, and matching corner radius with zero layout shift, with distinct
  `Canvas` / `Highlight` borders in `forced-colors: active` mode) across the navigation
  Home link (`.header-path`), header icon buttons and their open-menu states, eyebrow
  folder crumbs, object-list disclosures, GitHub list search-clear icon button, and
  table header/chip chrome controls.
