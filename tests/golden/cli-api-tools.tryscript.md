---
sandbox: true
path:
  - ../fixtures/doctor
  - ../fixtures/fdu-status
  - ../../.venv/bin
env:
  TERM: "dumb"
  TZ: "UTC"
  HOME: "/tmp/metabrowser-tools-golden-never-created/home"
  METABROWSER_PLUGINS_DIRS: ""
  METABROWSER_LOG_LEVEL: "ERROR"
  METABROWSER_EVENT_LOG: "0"
  METABROWSER_NETWORK_PROBE: "0"
patterns:
  FAKE_GIT: '[^\s"]+/fixtures/doctor/git'
  FAKE_FDU: '[^\s"]+/fixtures/fdu-status/fdu'
before: >-
  mkdir -p toolsroot &&
  printf 'print("hello")\n' > toolsroot/app.py
---
# Golden tests: `GET /api/tools`

`GET /api/tools` reports cached availability, version floors, capabilities, and remedies
for core `git` followed by every discovered plugin `[[external_tool]]` entry (including
disabled plugins). Passing `?fresh=1` bypasses the cache and re-probes on demand.

## Test: /api/tools with git 2.56.1 and fdu 0.8.1 stand-ins

```console
$ metab api /api/tools -C toolsroot --json
{
  "schema": "metabrowser.tools/1",
  "tools": [
    {
      "id": "git",
      "binary": "git",
      "display_name": "Git",
      "state": "ok",
      "enabled": true,
      "path": "[FAKE_GIT]",
      "version": "2.56.1",
      "min_version": "2.43.7",
      "meter_channel": "git_sync",
      "missing_state": "warning",
      "message": "git version 2.56.1, which meets every floor.",
      "remedy": null,
      "capabilities": {
        "cloning": true,
        "partial_clone": true,
        "file_ages": true
      },
      "plugins": []
    },
    {
      "id": "fdu",
      "binary": "fdu",
      "display_name": "fdu (Code Analysis)",
      "state": "ok",
      "enabled": true,
      "path": "[FAKE_FDU]",
      "version": "0.8.1",
      "min_version": "0.8.0",
      "meter_channel": "tool",
      "missing_state": "info",
      "message": "fdu 0.8.1 is available; the Code Analysis tab is enabled.",
      "remedy": null,
      "capabilities": {
        "graph_supported": true,
        "graph_ignored_flag_supported": false,
        "graph_languages": [
          "python",
          "javascript",
          "jsx",
          "typescript",
          "tsx",
          "rust",
          "lean"
        ],
        "capabilities_probed": false
      },
      "plugins": [
        "code-analysis"
      ]
    }
  ]
}
? 0
```

## Test: /api/tools?fresh=1 reflects upgraded fdu capabilities

```console
$ FAKE_FDU_STATUS=ok-graph-ignored metab api '/api/tools?fresh=1' -C toolsroot --json
{
  "schema": "metabrowser.tools/1",
  "tools": [
    {
      "id": "git",
      "binary": "git",
      "display_name": "Git",
      "state": "ok",
      "enabled": true,
      "path": "[FAKE_GIT]",
      "version": "2.56.1",
      "min_version": "2.43.7",
      "meter_channel": "git_sync",
      "missing_state": "warning",
      "message": "git version 2.56.1, which meets every floor.",
      "remedy": null,
      "capabilities": {
        "cloning": true,
        "partial_clone": true,
        "file_ages": true
      },
      "plugins": []
    },
    {
      "id": "fdu",
      "binary": "fdu",
      "display_name": "fdu (Code Analysis)",
      "state": "ok",
      "enabled": true,
      "path": "[FAKE_FDU]",
      "version": "0.9.0",
      "min_version": "0.8.0",
      "meter_channel": "tool",
      "missing_state": "info",
      "message": "fdu 0.9.0 is available; the Code Analysis tab is enabled.",
      "remedy": null,
      "capabilities": {
        "graph_supported": true,
        "graph_ignored_flag_supported": true,
        "graph_languages": [
          "python",
          "javascript",
          "jsx",
          "typescript",
          "tsx",
          "rust",
          "lean"
        ],
        "capabilities_probed": false
      },
      "plugins": [
        "code-analysis"
      ]
    }
  ]
}
? 0
```

## Test: /api/tools includes disabled plugin tools with upgrade remedy when too old

```console
$ FAKE_FDU_STATUS=too-old metab api /api/tools -C toolsroot --json
{
  "schema": "metabrowser.tools/1",
  "tools": [
    {
      "id": "git",
      "binary": "git",
      "display_name": "Git",
      "state": "ok",
      "enabled": true,
      "path": "[FAKE_GIT]",
      "version": "2.56.1",
      "min_version": "2.43.7",
      "meter_channel": "git_sync",
      "missing_state": "warning",
      "message": "git version 2.56.1, which meets every floor.",
      "remedy": null,
      "capabilities": {
        "cloning": true,
        "partial_clone": true,
        "file_ages": true
      },
      "plugins": []
    },
    {
      "id": "fdu",
      "binary": "fdu",
      "display_name": "fdu (Code Analysis)",
      "state": "too_old",
      "enabled": false,
      "path": "[FAKE_FDU]",
      "version": "0.7.0",
      "min_version": "0.8.0",
      "meter_channel": "tool",
      "missing_state": "info",
      "message": "fdu 0.7.0 is older than 0.8.0; the Code Analysis tab is disabled.",
      "remedy": {
        "text": "Update fdu to 0.8.0 or later to enable Code Analysis.",
        "command": null,
        "url": "https://github.com/jlevy/fdu"
      },
      "capabilities": {},
      "plugins": [
        "code-analysis"
      ]
    }
  ]
}
? 0
```

## Test: /api/tools includes missing optional tool with install remedy

```console
$ CLEAN_PATH=$(printf '%s\n' "$PATH" | tr ':' '\n' | while IFS= read -r d; do [ -n "$d" ] && [ ! -x "$d/fdu" ] && printf '%s:' "$d"; done) && PATH="${CLEAN_PATH%:}" metab api /api/tools -C toolsroot --json
{
  "schema": "metabrowser.tools/1",
  "tools": [
    {
      "id": "git",
      "binary": "git",
      "display_name": "Git",
      "state": "ok",
      "enabled": true,
      "path": "[FAKE_GIT]",
      "version": "2.56.1",
      "min_version": "2.43.7",
      "meter_channel": "git_sync",
      "missing_state": "warning",
      "message": "git version 2.56.1, which meets every floor.",
      "remedy": null,
      "capabilities": {
        "cloning": true,
        "partial_clone": true,
        "file_ages": true
      },
      "plugins": []
    },
    {
      "id": "fdu",
      "binary": "fdu",
      "display_name": "fdu (Code Analysis)",
      "state": "missing",
      "enabled": false,
      "path": null,
      "version": null,
      "min_version": "0.8.0",
      "meter_channel": "tool",
      "missing_state": "info",
      "message": "fdu is not on PATH; the Code Analysis tab is disabled.",
      "remedy": {
        "text": "Install fdu to enable the Code Analysis tab.",
        "command": "uv tool install --no-build fdu",
        "url": "https://github.com/jlevy/fdu"
      },
      "capabilities": {},
      "plugins": [
        "code-analysis"
      ]
    }
  ]
}
? 0
```

## Test: /api/tools rejects invalid fresh parameter

```console
$ metab api '/api/tools?fresh=bogus' -C toolsroot --json
{
  "error": "fresh must be 0 or 1",
  "code": "invalid_parameter",
  "param": "fresh"
}
Error: /api/tools?fresh=bogus returned HTTP 400
? 1
```
