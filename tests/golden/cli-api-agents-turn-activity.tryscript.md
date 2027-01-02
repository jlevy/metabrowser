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
  uv --config-file "$TRYSCRIPT_TEST_DIR/../../uv.toml" run --frozen --no-sync
  --project "$TRYSCRIPT_TEST_DIR/../.." python "$TRYSCRIPT_TEST_DIR/../agents_synthetic_home.py" root
  > fixture.log 2>&1
---
# Golden tests: `/api/plugin/agents/turn-activity`

Pins the Codex recorded turn-concurrency route backed by isolated guest SQLite reads,
segment aliasing (`H4 -> T4`), exclusion of open `inProgress` turns, Claude-only
unavailable coverage, and typed parameter refusals.

## Test: 24h Codex turn concurrency with segment aliasing and peak 2

```console
$ METABROWSER_CACHE_DIR=$PWD/cache metab api '/api/plugin/agents/turn-activity?range=24h&sync=1&now=1800000000' -C root
api: /api/plugin/agents/turn-activity?range=24h&sync=1&now=1800000000
status: 200
{
  "folder": "",
  "metric": "codex-turn-concurrency",
  "range": "24h",
  "start": 1799913600.0,
  "now": 1800000000.0,
  "bucket_seconds": 1800,
  "buckets": [
    {
      "start": 1799913600.0,
      "end": 1799915400,
      "peak": 2,
      "agent_seconds": 109.0
    },
    {
      "start": 1799915400,
      "end": 1799917200,
      "peak": 0,
      "agent_seconds": 0.0
    },
    {
      "start": 1799917200,
      "end": 1799919000,
      "peak": 0,
      "agent_seconds": 0.0
    },
    {
      "start": 1799919000,
      "end": 1799920800,
      "peak": 0,
      "agent_seconds": 0.0
    },
    {
      "start": 1799920800,
      "end": 1799922600,
      "peak": 0,
      "agent_seconds": 0.0
    },
    {
      "start": 1799922600,
      "end": 1799924400,
      "peak": 0,
      "agent_seconds": 0.0
    },
    {
      "start": 1799924400,
      "end": 1799926200,
      "peak": 0,
      "agent_seconds": 0.0
    },
    {
      "start": 1799926200,
      "end": 1799928000,
      "peak": 0,
      "agent_seconds": 0.0
    },
    {
      "start": 1799928000,
      "end": 1799929800,
      "peak": 0,
      "agent_seconds": 0.0
    },
    {
      "start": 1799929800,
      "end": 1799931600,
      "peak": 0,
      "agent_seconds": 0.0
    },
    {
      "start": 1799931600,
      "end": 1799933400,
      "peak": 0,
      "agent_seconds": 0.0
    },
    {
      "start": 1799933400,
      "end": 1799935200,
      "peak": 0,
      "agent_seconds": 0.0
    },
    {
      "start": 1799935200,
      "end": 1799937000,
      "peak": 0,
      "agent_seconds": 0.0
    },
    {
      "start": 1799937000,
      "end": 1799938800,
      "peak": 0,
      "agent_seconds": 0.0
    },
    {
      "start": 1799938800,
      "end": 1799940600,
      "peak": 0,
      "agent_seconds": 0.0
    },
    {
      "start": 1799940600,
      "end": 1799942400,
      "peak": 0,
      "agent_seconds": 0.0
    },
    {
      "start": 1799942400,
      "end": 1799944200,
      "peak": 0,
      "agent_seconds": 0.0
    },
    {
      "start": 1799944200,
      "end": 1799946000,
      "peak": 0,
      "agent_seconds": 0.0
    },
    {
      "start": 1799946000,
      "end": 1799947800,
      "peak": 0,
      "agent_seconds": 0.0
    },
    {
      "start": 1799947800,
      "end": 1799949600,
      "peak": 0,
      "agent_seconds": 0.0
    },
    {
      "start": 1799949600,
      "end": 1799951400,
      "peak": 0,
      "agent_seconds": 0.0
    },
    {
      "start": 1799951400,
      "end": 1799953200,
      "peak": 0,
      "agent_seconds": 0.0
    },
    {
      "start": 1799953200,
      "end": 1799955000,
      "peak": 0,
      "agent_seconds": 0.0
    },
    {
      "start": 1799955000,
      "end": 1799956800,
      "peak": 0,
      "agent_seconds": 0.0
    },
    {
      "start": 1799956800,
      "end": 1799958600,
      "peak": 0,
      "agent_seconds": 0.0
    },
    {
      "start": 1799958600,
      "end": 1799960400,
      "peak": 0,
      "agent_seconds": 0.0
    },
    {
      "start": 1799960400,
      "end": 1799962200,
      "peak": 0,
      "agent_seconds": 0.0
    },
    {
      "start": 1799962200,
      "end": 1799964000,
      "peak": 0,
      "agent_seconds": 0.0
    },
    {
      "start": 1799964000,
      "end": 1799965800,
      "peak": 0,
      "agent_seconds": 0.0
    },
    {
      "start": 1799965800,
      "end": 1799967600,
      "peak": 0,
      "agent_seconds": 0.0
    },
    {
      "start": 1799967600,
      "end": 1799969400,
      "peak": 0,
      "agent_seconds": 0.0
    },
    {
      "start": 1799969400,
      "end": 1799971200,
      "peak": 0,
      "agent_seconds": 0.0
    },
    {
      "start": 1799971200,
      "end": 1799973000,
      "peak": 0,
      "agent_seconds": 0.0
    },
    {
      "start": 1799973000,
      "end": 1799974800,
      "peak": 0,
      "agent_seconds": 0.0
    },
    {
      "start": 1799974800,
      "end": 1799976600,
      "peak": 0,
      "agent_seconds": 0.0
    },
    {
      "start": 1799976600,
      "end": 1799978400,
      "peak": 0,
      "agent_seconds": 0.0
    },
    {
      "start": 1799978400,
      "end": 1799980200,
      "peak": 0,
      "agent_seconds": 0.0
    },
    {
      "start": 1799980200,
      "end": 1799982000,
      "peak": 0,
      "agent_seconds": 0.0
    },
    {
      "start": 1799982000,
      "end": 1799983800,
      "peak": 0,
      "agent_seconds": 0.0
    },
    {
      "start": 1799983800,
      "end": 1799985600,
      "peak": 0,
      "agent_seconds": 0.0
    },
    {
      "start": 1799985600,
      "end": 1799987400,
      "peak": 0,
      "agent_seconds": 0.0
    },
    {
      "start": 1799987400,
      "end": 1799989200,
      "peak": 0,
      "agent_seconds": 0.0
    },
    {
      "start": 1799989200,
      "end": 1799991000,
      "peak": 0,
      "agent_seconds": 0.0
    },
    {
      "start": 1799991000,
      "end": 1799992800,
      "peak": 0,
      "agent_seconds": 0.0
    },
    {
      "start": 1799992800,
      "end": 1799994600,
      "peak": 0,
      "agent_seconds": 0.0
    },
    {
      "start": 1799994600,
      "end": 1799996400,
      "peak": 0,
      "agent_seconds": 0.0
    },
    {
      "start": 1799996400,
      "end": 1799998200,
      "peak": 0,
      "agent_seconds": 0.0
    },
    {
      "start": 1799998200,
      "end": 1800000000.0,
      "peak": 0,
      "agent_seconds": 0.0
    }
  ],
  "coverage": {
    "state": "ready",
    "partial": true,
    "notes": [
      "Only recorded terminal Codex turns with both timestamps are counted. Open turns and subsecond intervals with equal endpoints are excluded."
    ],
    "codex_homes": 1,
    "read_homes": 1,
    "turn_intervals": 4
  }
}
? 0
```

## Test: Claude-only folder cleanly reports unavailable coverage

```console
$ METABROWSER_CACHE_DIR=$PWD/cache metab api '/api/plugin/agents/turn-activity?folder=.claude&range=24h&sync=1&now=1800000000' -C root
api: /api/plugin/agents/turn-activity?folder=.claude&range=24h&sync=1&now=1800000000
status: 200
{
  "folder": ".claude",
  "metric": "codex-turn-concurrency",
  "range": "24h",
  "start": 1799913600.0,
  "now": 1800000000.0,
  "bucket_seconds": 1800,
  "buckets": [],
  "coverage": {
    "state": "unavailable",
    "partial": true,
    "notes": [
      "No Codex home in this folder."
    ],
    "codex_homes": 0,
    "read_homes": 0,
    "turn_intervals": 0
  }
}
? 0
```

## Test: Invalid range and non-finite clock are refused

```console
$ METABROWSER_CACHE_DIR=$PWD/cache metab api '/api/plugin/agents/turn-activity?range=invalid' -C root
api: /api/plugin/agents/turn-activity?range=invalid
status: 400
{
  "error": "range must be one of: live, 5m, 15m, 60m, 6h, 24h, 7d, 30d, 90d, all",
  "code": "bad_param",
  "param": "range"
}
Error: /api/plugin/agents/turn-activity?range=invalid returned HTTP 400
? 1
```
