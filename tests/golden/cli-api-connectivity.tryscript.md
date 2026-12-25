---
sandbox: true
path:
  - ../../.venv/bin
env:
  TERM: "dumb"
  TZ: "UTC"
  METABROWSER_PLUGINS_DIRS: ""
  METABROWSER_LOG_LEVEL: "ERROR"
  METABROWSER_NETWORK_PROBE: "0"
  METABROWSER_ORIGIN_STORE: "0"
  GIT_CONFIG_GLOBAL: "/dev/null"
  GIT_CONFIG_SYSTEM: "/dev/null"
  GIT_AUTHOR_NAME: "Test"
  GIT_AUTHOR_EMAIL: "test@example.com"
  GIT_COMMITTER_NAME: "Test"
  GIT_COMMITTER_EMAIL: "test@example.com"
  GIT_AUTHOR_DATE: "2020-01-01T00:00:00Z"
  GIT_COMMITTER_DATE: "2020-01-01T00:00:00Z"
patterns:
  TIMESTAMP: '\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z'
before: >-
  unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_COMMON_DIR GIT_OBJECT_DIRECTORY GIT_ALTERNATE_OBJECT_DIRECTORIES GIT_PREFIX GIT_NAMESPACE GIT_CEILING_DIRECTORIES METABROWSER_OFFLINE &&
  mkdir -p plainroot checkout &&
  printf 'hello\n' > plainroot/README.md &&
  cd checkout &&
  git init -q --initial-branch=main . &&
  printf 'hello\n' > README.md &&
  git add -A &&
  git commit -q -m 'first commit' &&
  cd .. &&
  printf '{}\n' > empty.json &&
  printf '{"hint": "offline", "constrained": true, "reason": "browser_offline"}\n' > hint-offline.json &&
  printf '{"hint": "online", "constrained": false, "reason": "browser_online"}\n' > hint-online.json &&
  printf '{"manual_offline": true, "reason": "user_toggle"}\n' > manual-on.json &&
  printf '{"hint": "maybe"}\n' > bad-hint.json &&
  printf '{"unknown": true}\n' > bad-key.json
---
# Golden tests: `POST /api/source/connectivity` and CLI `--offline`

`POST /api/source/connectivity` updates and reports the app-scoped
`ConnectivityCoordinator` across every server mode (plain folder, repository checkout,
and cloud mirror). `metab` also accepts `--offline` / `METABROWSER_OFFLINE=1` to enter
explicit `manual_offline` mode and refuses `--offline` on `metab fetch` and
`metab remote`.

## Test: plain folder reports online state on an empty request

```console
$ metab api /api/source/connectivity -C plainroot --data empty.json
api: /api/source/connectivity
status: 200
{
  "state": "online",
  "manual_offline": false,
  "constrained": false,
  "recovery_epoch": 0,
  "recovered_at": null,
  "hosts": {}
}
? 0
```

## Test: repository checkout accepts offline and online hints

```console
$ metab api /api/source/connectivity -C checkout --data hint-offline.json
api: /api/source/connectivity
status: 200
{
  "state": "offline",
  "manual_offline": false,
  "constrained": true,
  "recovery_epoch": 0,
  "recovered_at": null,
  "hosts": {}
}
? 0
```

```console
$ metab api /api/source/connectivity -C checkout --data hint-online.json
api: /api/source/connectivity
status: 200
{
  "state": "online",
  "manual_offline": false,
  "constrained": false,
  "recovery_epoch": 1,
  "recovered_at": "[TIMESTAMP]",
  "hosts": {}
}
? 0
```

## Test: manual offline via body, CLI flag, and environment variable

```console
$ metab api /api/source/connectivity -C plainroot --data manual-on.json
api: /api/source/connectivity
status: 200
{
  "state": "manual_offline",
  "manual_offline": true,
  "constrained": false,
  "recovery_epoch": 0,
  "recovered_at": null,
  "hosts": {}
}
? 0
```

```console
$ metab api --offline /api/source/connectivity -C plainroot --data empty.json
api: /api/source/connectivity
status: 200
{
  "state": "manual_offline",
  "manual_offline": true,
  "constrained": false,
  "recovery_epoch": 0,
  "recovered_at": null,
  "hosts": {}
}
? 0
```

```console
$ METABROWSER_OFFLINE=1 metab api /api/source/connectivity -C plainroot --data empty.json
api: /api/source/connectivity
status: 200
{
  "state": "manual_offline",
  "manual_offline": true,
  "constrained": false,
  "recovery_epoch": 0,
  "recovered_at": null,
  "hosts": {}
}
? 0
```

## Test: invalid connectivity bodies return HTTP 400

```console
$ metab api /api/source/connectivity -C plainroot --data bad-hint.json
api: /api/source/connectivity
status: 400
{
  "error": "\"hint\" must be \"online\", \"offline\", or null",
  "code": "invalid_request"
}
Error: /api/source/connectivity returned HTTP 400
? 1
```

```console
$ metab api /api/source/connectivity -C plainroot --data bad-key.json
api: /api/source/connectivity
status: 400
{
  "error": "a connectivity request names only \"hint\", \"constrained\", \"manual_offline\", and \"reason\"",
  "code": "invalid_request"
}
Error: /api/source/connectivity returned HTTP 400
? 1
```

## Test: `metab fetch --offline` and `metab remote --offline` are refused

```console
$ metab fetch --offline https://github.com/octo/demo
Error: --offline is not valid with `metab fetch`, which acquires or refreshes a source from its origin
? 1
```

```console
$ metab remote --offline example.org:/srv/repo
Error: --offline is not valid with `metab remote`, which requires an SSH or GCP network tunnel
? 1
```
