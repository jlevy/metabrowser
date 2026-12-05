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
  --project "$TRYSCRIPT_TEST_DIR/../.." python -m tests.agents_usage_fixture root
  > fixture.log 2>&1
---
# Golden Tests for Agent Usage

The same response ID in two homes counts once per home.
The Claude source repeats a message block, and the Codex source echoes the primary
meter.

## Test: trailing minute across both homes

```console
$ METABROWSER_CACHE_DIR=$PWD/cache metab root --api '/api/plugin/agents/usage?range=live&sync=1&now=1800000000' --format json > live.json
```

```console
$ jq '{totals, latest, buckets:[.buckets[] | {start,responses,segments:[.segments[].model]}],coverage:.coverage.partial}' live.json
{
  "totals": {
    "responses": 2,
    "input": 117,
    "output": 31,
    "details": {
      "cached_input": {
        "tokens": 90,
        "reported": 2
      },
      "cache_write_input": {
        "tokens": 3,
        "reported": 1
      },
      "reasoning_output": {
        "tokens": 5,
        "reported": 1
      }
    }
  },
  "latest": {
    "at": 1799999998.0,
    "agent": "codex",
    "model": "codex-synthetic",
    "input": 100,
    "output": 22,
    "cached_input": 80,
    "cache_write_input": null,
    "reasoning_output": 5
  },
  "buckets": [
    {
      "start": 1799999995,
      "responses": 2,
      "segments": [
        "claude-synthetic",
        "codex-synthetic"
      ]
    }
  ],
  "coverage": true
}
? 0
```

## Test: history includes the earlier Codex turn and scopes out the Claude home

```console
$ METABROWSER_CACHE_DIR=$PWD/cache metab root --api '/api/plugin/agents/usage?range=5m&folder=.codex&sync=1&now=1800000000' --format json > history.json
```

```console
$ jq '{totals, groups:[.groups[] | {agent,model,responses}], bucket_seconds}' history.json
{
  "totals": {
    "responses": 2,
    "input": 200,
    "output": 44,
    "details": {
      "cached_input": {
        "tokens": 160,
        "reported": 2
      },
      "cache_write_input": {
        "tokens": 0,
        "reported": 0
      },
      "reasoning_output": {
        "tokens": 10,
        "reported": 2
      }
    }
  },
  "groups": [
    {
      "agent": "codex",
      "model": "codex-synthetic",
      "responses": 1
    },
    {
      "agent": "codex",
      "model": "old-model",
      "responses": 1
    }
  ],
  "bucket_seconds": 5
}
? 0
```

## Test: the wider live window keeps the same bounded sources and clock-aligned bins

```console
$ METABROWSER_CACHE_DIR=$PWD/cache metab root --api '/api/plugin/agents/usage?range=live&bucket=10s&sync=1&now=1800000000' --format json > wide-live.json
```

```console
$ jq -n -c --slurpfile before live.json --slurpfile after wide-live.json '$after[0] | {duration:(.now-.start), bucket_seconds, responses:.totals.responses, models:[.buckets[].segments[].model], same_sources:(.coverage.sources==$before[0].coverage.sources)}'
{"duration":240,"bucket_seconds":10,"responses":3,"models":["old-model","claude-synthetic","codex-synthetic"],"same_sources":true}
```

```console
$ jq -n -c --slurpfile before live.json --slurpfile after wide-live.json '{same_recent:($after[0].recent==$before[0].recent), most_recent:[$after[0].recent[-2:][] | {model,input,output}]}'
{"same_recent":true,"most_recent":[{"model":"claude-synthetic","input":17,"output":9},{"model":"codex-synthetic","input":100,"output":22}]}
```

## Test: six hours includes a completion beyond the live tail

```console
$ METABROWSER_CACHE_DIR=$PWD/cache metab root --api '/api/plugin/agents/usage?range=6h&folder=.codex&sync=1&now=1800000000' --format json > six-hours.json
```

```console
$ jq '{responses:.totals.responses,earliest:.coverage.oldest_response_at,state:.coverage.history_state,models:[.groups[].model]}' six-hours.json
{
  "responses": 3,
  "earliest": 1799989200.0,
  "state": "ready",
  "models": [
    "codex-synthetic",
    "earlier-model",
    "old-model"
  ]
}
? 0
```
