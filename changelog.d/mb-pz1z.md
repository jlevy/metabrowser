- Added a symmetric CLI-to-app minimum version floor (`MINIMUM_MACOS_APP_VERSION` in
  `src/metabrowser/cli/present.py`): `metab open` now refuses macOS app builds whose
  `CFBundleShortVersionString` is missing, unreadable, or below the floor with
  `app_too_old` (falling back to a browser under `open_in: auto`), and `metab doctor`
  reports an outdated app build as a warning with a GitHub Releases upgrade link
  (`mb-pz1z`).
