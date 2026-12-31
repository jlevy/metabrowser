- **Plugin SDK 0.10.** The host rejects SDK 0.9 manifests.
  Update the plugin dependency and manifest together.
  `window.metabrowser.renderIndexProgress` now takes a typed descriptor as its second
  argument. See the
  [migration example](docs/plugin-sdk-reference.md#moving-from-sdk-09-to-010). Keep SDK
  0.9 plugins on CLI 0.19.0 until they are ready.

- Overview, sidebar and GitHub views now show loading indicators and measured progress
  counts while they update.

- Harmonized merged pull-request icons with an upper-right completion checkmark,
  regular-weight merge commits in the Commits tab and PR Commits view,
  `--label-font-size` PR commit day headings with relative freshness ages, vertical-rail
  Conversation timeline events with first-line avatar alignment, and wrapping
  `.section-heading-row` heading headers so Overview tallies and action links (such as
  `RELEASES · 10 Total` and `All releases`) never collide or truncate.
