- **App contract:** The macOS app now requires `metab` 0.20.0 for
  `metab font pull --all --builtins-only`. Background downloads skip custom sources.
  An app launched with `METABROWSER_OFFLINE=1` passes that setting to its servers and
  skips the font command.
