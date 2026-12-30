- **App contract:** `metab plugins list --json` now includes `enabled`,
  `availability_summary`, and `remedy` on each plugin entry so Settings > Plugins in the
  macOS app can display self-disabled plugins, their reason, and copyable install or
  upgrade steps.

- **Declarative plugin availability checks:** Plugins can declare
  `[plugin] availability` (`module:callable`) returning a `PluginAvailability` so
  plugins with optional external tool prerequisites disable themselves cleanly at
  discovery time, report their state in `metab plugins list` and `metab doctor`, and
  expose shared external-CLI helpers in `plugin_api.py` and
  `mb.fileTypes.distributionColor` in the browser SDK.
