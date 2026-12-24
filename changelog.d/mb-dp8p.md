- Softened light-theme branch chip colors (`--git-ref-local` to `oklch(0.5 0.065 205)`,
  `--git-ref-remote` to `oklch(0.5 0.08 259.52)`), preserving WCAG AA contrast against
  `--git-ref-bg`.
- Unified box header and tab bar heights onto a 3-step vertical rhythm using the new
  `--section-bar-height: 30px` token across tab bars, plain and Markdown diff file
  headers, pull request card headers, and guided review outline headers.
- Switched clickable button-like badges (`Checks failing`, the pull request stack
  trigger, clickable table references, and image fallback chips) to full pills
  (`--radius-pill`), while keeping static badges square (`--radius-chrome`) and branch
  chips softly rounded (`--radius-tag`).
- Separated compact (`16px`, `11.05px`, `0 4px` padding) and standard (`20px`, `13px`,
  `0 6px` padding) branch chip tiers, retired `--tag-height`, and kept branch chips
  compact inside the branch chooser menu while leaving the top-level Files-tab trigger
  at standard size.
