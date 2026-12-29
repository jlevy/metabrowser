- **Thinner, surface-blended scrollbars everywhere (`mb-uwpk`):** Gate standard
  `scrollbar-width: thin` behind `@supports not selector(::-webkit-scrollbar)` (and
  reset KPress’s `scrollbar-width: thin` declarations on embedded code, table, math,
  diagram, tab, and annotation scrollers) so Chromium and macOS WKWebView actually apply
  `*::-webkit-scrollbar` instead of falling back to wide classic bars; slim the shared
  track and inset pill thumb with transparent tracks and `content-box`-clipped borders
  so scrollbars blend cleanly into every navigation, preview, menu, popover, and code
  surface in light, dark, and forced-colors themes while keeping docked KPress TOC and
  horizontal tab-strip scrollbars hidden
  ([Scrollbars](docs/design-system.md#scrollbars)).
