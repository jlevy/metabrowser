- **Corpus-aware compact ref-chip labels in Commits navigation rows:** Added
  `mb.compactRefLabel` and `mb.compactRefLabels` in `static/plugin-sdk-views.js` to
  compact long branch and tag names in space-tight contexts by preferentially eliding
  shared subsequences across known ref names while preserving the opening prefix and
  avoiding collisions, and added `displayLabel` to `mb.refChip` / `mb.refChipHtml` so
  Commits navigation rows show compacted chips while keeping full ref names in tooltips,
  `aria-label`, action menus, and all other surfaces
  ([Compact Labels in Tight Spaces](docs/project/architecture/arch-interface-git-history.md#compact-labels-in-tight-spaces),
  `mb-6zrm`).
