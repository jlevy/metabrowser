---
sandbox: true
path:
  - ../../.venv/bin
env:
  TERM: "dumb"
  TZ: "UTC"
  METABROWSER_PLUGINS_DIRS: ""
  METABROWSER_LOG_LEVEL: "WARNING"
before: >-
  PYTHONPATH="$TRYSCRIPT_TEST_DIR/../.." uv --config-file "$TRYSCRIPT_TEST_DIR/../../uv.toml" run --frozen --no-sync
  --project "$TRYSCRIPT_TEST_DIR/../.." python -m tests.agents_interrupted_fixture root
  > fixture.log 2>&1
---
# Golden Test: Explicit Session Interruptions

A native interrupted ending has its own session status and filter.
The same status survives a cache reload; missing history and orphaned in-progress turns
remain unknown. Unsupported native source names remain visible as unknown origins.

## Test: Interruptions Filter and Reload From Cache

```console
$ METABROWSER_CACHE_DIR=$PWD/cache metab root --api '/api/plugin/agents/sessions?sync=1&now=1800000000&status=interrupted' --format json > interrupted.json
```

```console
$ jq '{total, statuses: [.sessions[].status], terminal: [.sessions[] | .ended_at != null]}' interrupted.json
{
  "total": 1,
  "statuses": [
    "interrupted"
  ],
  "terminal": [
    true
  ]
}
? 0
```

```console
$ METABROWSER_CACHE_DIR=$PWD/cache metab root --api '/api/plugin/agents/sessions?sync=1&now=1800000000&status=interrupted' --format json > interrupted-cached.json
```

```console
$ jq '{total, statuses: [.sessions[].status], cache_only: (.progress.read == 0), complete: .progress.complete}' interrupted-cached.json
{
  "total": 1,
  "statuses": [
    "interrupted"
  ],
  "cache_only": true,
  "complete": true
}
? 0
```

```console
$ METABROWSER_CACHE_DIR=$PWD/cache metab root --api '/api/plugin/agents/sessions?sync=1&now=1800000000&status=unknown' --format json > unknown-status.json
```

```console
$ jq '{total, statuses: [.sessions[].status], orphan_turns: ([.sessions[] | select(.turns == 1)] | length)}' unknown-status.json
{
  "total": 5,
  "statuses": [
    "unknown",
    "unknown",
    "unknown",
    "unknown",
    "unknown"
  ],
  "orphan_turns": 1
}
? 0
```

## Test: Unrecognized Sources Remain Filterable

```console
$ METABROWSER_CACHE_DIR=$PWD/cache metab root --api '/api/plugin/agents/sessions?sync=1&now=1800000000&origin=unknown' --format json > unknown-origin.json
```

```console
$ jq '{total, origins: [.sessions[].origin]}' unknown-origin.json
{
  "total": 1,
  "origins": [
    "unknown"
  ]
}
? 0
```

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
