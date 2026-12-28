- About Metabrowser now reports the connected `metab` CLI version alongside the native
  app version when a verified backend runtime is available, using the same font size and
  ink across both version lines.
- Settings panes, status views, and native informational labels (including the selected
  `metab` CLI version) are now mouse-selectable and copyable, external browser links use
  a shared `ExternalLink` control with an outward-arrow icon, hover underline, pointing
  cursor, and URL tooltip, and these rules are documented under the native macOS design
  system.
- Repository loading views now anchor the spinner, status headline, and target path at a
  fixed vertical position while waiting notices and clone progress appear and wrap below
  in one consistent body font size and secondary ink.
- Empty title-bar space between the repository chooser and the Back arrow is now
  natively draggable and zoomable while Back and Forward stay at a fixed horizontal slot
  and long repository names truncate with an ellipsis.
