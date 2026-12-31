---
sandbox: true
path:
  - ../fixtures/github-status
  - ../fixtures/fdu-status
  - ../../.venv/bin
env:
  TERM: "dumb"
  TZ: "UTC"
  METABROWSER_PLUGINS_DIRS: ""
  METABROWSER_OPEN_IN: "browser"
patterns:
  FAKE_FDU: '[^\s"]+/fixtures/fdu-status/fdu'
before: >-
  mkdir -p folder &&
  printf 'print("hello")\n' > folder/app.py
---
# Golden tests: Code Analysis `fdu` status and self-disable

`code-analysis` declares `[plugin] availability` so it enables itself when
`fdu >= 0.8.0` is on `PATH` and disables itself cleanly without raising a discovery
error when `fdu` is missing or older than `0.8.0`.

## Test: /api/plugin/code-analysis/status with fdu 0.8.1 stand-in

```console
$ metab api /api/plugin/code-analysis/status -C folder --json
{
  "state": "ok",
  "message": "fdu 0.8.1 is available; the Code Analysis tab is enabled.",
  "fdu_path": "[FAKE_FDU]",
  "fdu_version": "0.8.1",
  "fdu_minimum": "0.8.0",
  "graph_supported": true,
  "graph_ignored_flag_supported": false,
  "remedy": null
}
? 0
```

## Test: /api/plugin/code-analysis/status detects native graph --ignored support

```console
$ FAKE_FDU_STATUS=ok-graph-ignored metab api '/api/plugin/code-analysis/status?fresh=1' -C folder --json
{
  "state": "ok",
  "message": "fdu 0.9.0 is available; the Code Analysis tab is enabled.",
  "fdu_path": "[FAKE_FDU]",
  "fdu_version": "0.9.0",
  "fdu_minimum": "0.8.0",
  "graph_supported": true,
  "graph_ignored_flag_supported": true,
  "remedy": null
}
? 0
```

## Test: fdu below minimum disables code-analysis cleanly with upgrade remedy

```console
$ FAKE_FDU_STATUS=too-old metab plugins show code-analysis --json
{
  "plugin": {
    "name": "code-analysis",
    "display_name": "Code Analysis",
    "version": "0.0.1",
    "sdk_version": "0.10",
    "source": "builtin",
    "enabled": false,
    "availability_summary": "fdu 0.7.0 is older than 0.8.0; the Code Analysis tab is disabled.",
    "remedy": {
      "text": "Update fdu to 0.8.0 or later to enable Code Analysis.",
      "command": null,
      "url": "https://github.com/jlevy/fdu"
    },
    ...
  },
  "errors": []
}
? 0
```
