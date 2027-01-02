---
sandbox: true
path:
  - ../../.venv/bin
env:
  TERM: "dumb"
  TZ: "UTC"
  METABROWSER_PLUGINS_DIRS: ""
  METABROWSER_LOG_LEVEL: "WARNING"
  METABROWSER_STATE_DIR: "$PWD/state"
patterns:
  HEX: '[0-9a-f]+'
before: >-
  mkdir -p workroot &&
  printf '{"hello": "world"}\n' > workroot/sample.json &&
  printf '{}\n' > empty.json
---
# Golden tests: plugin backend overlay routes and CLI

`/api/plugins/assets` serves the active plugin asset table, `/api/backends` reports
attached plugin backends, `/api/backends/<id>/log` exposes the bounded redacted
diagnostic log buffer, and `/api/plugin/<plugin>/<route>` dispatches dynamic remote
backend data hooks (returning 404 when no remote hook owns the path).

## Test: /api/backends reports the base overlay when no backends are attached

```console
$ metab api /api/backends -C workroot
api: /api/backends
status: 200
{
  "server_instance_id": "[HEX]",
  "generation": 0,
  "overlay_digest": "base",
  "backends": [],
  "diagnostics": []
}
? 0
```

## Test: /api/plugins/assets reports base plugin assets and generation metadata

```console
$ metab api /api/plugins/assets -C workroot --json > assets.json
? 0
```

```console
$ python3 -c "import json; d=json.load(open('assets.json')); print(d['generation'], d['overlay_digest'], 'markdown' in d['plugins'], d['plugins']['markdown'].get('hotLoadable', False))"
0 base True False
? 0
```

## Test: /api/backends/<id>/log and dynamic /api/plugin/<plugin>/<route> return 404 when unknown

```console
$ metab api /api/backends/missing/log -C workroot
api: /api/backends/missing/log
status: 404
{
  "error": "unknown backend 'missing'"
}
Error: /api/backends/missing/log returned HTTP 404
? 1
```

```console
$ metab api /api/plugin/missing/hook -C workroot
api: /api/plugin/missing/hook
status: 404
{
  "error": "unknown plugin hook 'missing/hook'"
}
Error: /api/plugin/missing/hook returned HTTP 404
? 1
```

## Test: /api/plugin route serves built-in hooks alongside the dynamic fallback

```console
$ metab api '/api/plugin/structured/parsed?path=sample.json' -C workroot > /dev/null
? 0
```

## Test: metab backends ps with an empty state directory

```console
$ metab backends ps --json
{
  "servers": [],
  "count": 0
}
? 0
```

## Test: metab backends list discovers candidates passively and loopback toggle routes refuse unknown/unapproved backends

```console
$ metab backends list --root workroot --json > backends.json
? 0
```

```console
$ python3 -c "import json; d=json.load(open('backends.json')); print(d['count'], d['is_linked_worktree'], d['backends'])"
0 False []
? 0
```

```console
$ metab api /api/backends/missing/enable -C workroot --data empty.json
api: /api/backends/missing/enable
status: 404
{
  "code": "not_found",
  "error": "Backend 'missing' was not found for this checkout.",
  "detail": "backend 'missing' was not discovered for [..]"
}
Error: /api/backends/missing/enable returned HTTP 404
? 1
```

```console
$ metab api /api/backends/missing/disable -C workroot --data empty.json
api: /api/backends/missing/disable
status: 404
{
  "code": "not_found",
  "error": "backend 'missing' is not running"
}
Error: /api/backends/missing/disable returned HTTP 404
? 1
```
