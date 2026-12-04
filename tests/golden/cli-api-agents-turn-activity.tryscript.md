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
  --project "$TRYSCRIPT_TEST_DIR/../.." python -m tests.agents_synthetic_home root
  > fixture.log 2>&1 &&
  uv --config-file "$TRYSCRIPT_TEST_DIR/../../uv.toml" run --frozen --no-sync --project "$TRYSCRIPT_TEST_DIR/../.."
  python -c 'import sqlite3; db = sqlite3.connect("root/.codex/thread_history_1.sqlite"); db.execute("UPDATE thread_turns SET started_at = completed_at - 5 WHERE completed_at IS NOT NULL"); db.commit(); db.close()'
---
# Golden Tests for Recorded Codex Turn Concurrency

Two sessions run overlapping turns.
One resumes in a second segment during its first segment’s recorded interval.
The bins count that session once throughout.

```console
$ METABROWSER_CACHE_DIR=$PWD/cache metab root --api '/api/plugin/agents/turn-activity?range=5m&sync=1&now=1799913810' --format json > activity.json
```

```console
$ jq '{metric, coverage:{state:.coverage.state,turns:.coverage.turn_intervals},active:[.buckets[] | select(.peak>0)]}' activity.json
{
  "metric": "codex-turn-concurrency",
  "coverage": {
    "state": "ready",
    "turns": 4
  },
  "active": [
    {
      "start": 1799913795,
      "end": 1799913800,
      "peak": 2,
      "agent_seconds": 8.0
    },
    {
      "start": 1799913800,
      "end": 1799913805,
      "peak": 2,
      "agent_seconds": 6.0
    },
    {
      "start": 1799913805,
      "end": 1799913810.0,
      "peak": 1,
      "agent_seconds": 3.0
    }
  ]
}
? 0
```

```console
$ METABROWSER_CACHE_DIR=$PWD/cache metab root --api '/api/plugin/agents/turn-activity?folder=.claude&range=5m&sync=1&now=1799913810' --format json > claude-activity.json
```

```console
$ jq '{state:.coverage.state,buckets}' claude-activity.json
{
  "state": "unavailable",
  "buckets": []
}
? 0
```
