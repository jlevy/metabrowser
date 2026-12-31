- [Font cache cleanup](docs/reference-cli.md#font-themes-and-local-font-cache) keeps
  editable definitions.
  Upgrades use the new defaults without rewriting those files.
  Saving an edit during a pull keeps the previous offline fonts available.
  Automatic downloads skip custom and edited fontsets.
  Offline mode blocks retries, and an online pull repairs damaged fonts.
  A pull that would fill a directory beyond its limit stops before installing files.
