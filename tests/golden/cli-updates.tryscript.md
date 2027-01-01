---
sandbox: true
path:
  - ../../.venv/bin
env:
  TERM: "dumb"
  TZ: "UTC"
  METABROWSER_PLUGINS_DIRS: ""
  METABROWSER_LOG_LEVEL: "WARNING"
  METABROWSER_OFFLINE: "1"
  METABROWSER_CACHE_DIR: "/tmp/metabrowser-updates-golden-never-created/cache"
patterns:
  METAB_VERSION: '[0-9]+\.[0-9]+\.[0-9]+[0-9A-Za-z.+]*'
  METAB_RELEASE: '[0-9]+\.[0-9]+\.[0-9]+'
---
# Golden tests: `metab updates`

`metab updates` evaluates local CLI-versus-app compatibility offline first and reports
prioritized update actions in both JSON and human-readable text.
These transcripts run under `METABROWSER_OFFLINE=1` so the golden is deterministic and
never touches the network.

## CLI behind the macOS app’s required minimum (JSON)

```console
$ metab updates --offline --app-version 0.3.2 --app-min-cli 99.0.0 --json
{
  "schema_version": 1,
  "status": "action_required",
  "remote_status": "offline",
  "checked_at": null,
  "cli": {
    "installed": "[METAB_VERSION]",
    "app_minimum": "99.0.0",
    "latest": null,
    "behind_app_minimum": true,
    "update_available": false,
    "update_command": "uv tool install metabrowser@latest"
  },
  "app": {
    "installed": "0.3.2",
    "cli_minimum": "0.2.0",
    "latest": null,
    "latest_minimum_cli": null,
    "behind_cli_minimum": false,
    "update_available": false,
    "download_url": null,
    "release_url": null,
    "website_url": "https://metabrowser.dev"
  },
  "recommendations": [
    {
      "id": "cli_minimum",
      "priority": 2,
      "severity": "required",
      "title": "Update metab to 99.0.0 or later",
      "summary": "metab [METAB_RELEASE] is older than 99.0.0, recommended by this Metabrowser app.",
      "action": "Update metab in your terminal or open Settings > CLI Setup.",
      "command": "uv tool install metabrowser@latest",
      "url": "https://metabrowser.dev/docs/installation.html"
    }
  ],
  "remote_errors": []
}
? 0
```

## Native macOS app behind this CLI’s minimum (text)

```console
$ metab updates --offline --app-version 0.1.0 --app-min-cli 0.1.0
metab CLI: [METAB_VERSION] (app recommends 0.1.0+)
Metabrowser.app: 0.1.0

1. Update Metabrowser to 0.2.0 or later
   Metabrowser 0.1.0 is older than 0.2.0, required by metab [METAB_RELEASE].
   Visit https://metabrowser.dev, download the latest disk image, quit Metabrowser, drag it to Applications to replace your current copy, and reopen.
   URL: https://metabrowser.dev
? 0
```

## Local compatibility clean while offline (text)

```console
$ metab updates --offline --app-version 0.3.2 --app-min-cli 0.1.0
metab CLI: [METAB_VERSION] (app recommends 0.1.0+)
Metabrowser.app: 0.3.2

Offline mode active. Local compatibility checks passed.
? 0
```
