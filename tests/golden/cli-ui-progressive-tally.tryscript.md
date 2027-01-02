---
cwd: ../..
sandbox: false
env:
  TZ: "UTC"
---
# Golden tests: SDK progressive tally primitives UI session

Runs the production browser SDK progressive tally helpers (`formatIndexProgressText`,
`createTallyProgress`, and `fetchPluginDataStream` in `static/plugin-sdk-views.js`)
without a browser. Pins Tier 1 to Tier 2 in-place upgrades on one persistent
`.mb-delayed-loading` wrapper, empty-verb and `detail` count formatting, plain JSON and
chunked NDJSON streaming with split UTF-8 lines, animation-frame coalescing and
cancellation, non-coalesced batch delivery, pre-stream and mid-stream error shapes,
`AbortSignal` cancellation, and truncated EOF handling.

## Test: Progressive tally primitives preserve delayed host identity and stream contracts

```console
$ node tests/dom/progressive-tally-session.js
{
  "tally": {
    "wrapper_identity_preserved": true,
    "delayed_added_once_never_removed": true,
    "busy_spinner_reused": true,
    "dispose_and_clear_noop_after": true,
    "texts": {
      "zero_of_total": "0 of 861 commits scanned",
      "mid_commits": "480 of 861 commits scanned",
      "phase_graphed": "1,240 of 2,110 files graphed",
      "approx_count": "~1,200 files graphed",
      "empty_verb_total": "18 of 50 records",
      "empty_verb_count_only": "18 records",
      "detail_plural": "1,420 files searched · 38 matches",
      "detail_singular": "1,420 files searched · 1 match",
      "detail_zero": "1,420 files searched · 0 matches",
      "render_index_progress": "18 of 50 records"
    }
  },
  "stream": {
    "plain_json": {
      "url": "http://localhost/api/plugin/code-analysis/report?path=src&cols=a&cols=b",
      "accept": "application/x-ndjson, application/json",
      "result": {
        "ok": true,
        "files": 42
      }
    },
    "ndjson_chunked": {
      "coalesced_progress_counts": [
        480
      ],
      "batch_count": 2,
      "batches": [
        {
          "data": [
            "hit-1"
          ],
          "progress": {
            "count": 500,
            "unit": "file",
            "verb": "searched",
            "detail": {
              "count": 1,
              "unit": "match",
              "pluralUnit": "matches"
            }
          }
        },
        {
          "data": [
            "hit-2"
          ],
          "progress": null
        }
      ],
      "result": {
        "summary": "café · —",
        "commits": 861
      },
      "raf_cancelled_count": 4
    },
    "mid_stream_error": {
      "message": "git log timed out",
      "status": 504,
      "payload": {
        "error": "git log timed out",
        "code": "timeout"
      }
    },
    "pre_stream_http_503": {
      "message": "fetchPluginDataStream code-analysis/graph: 503",
      "status": 503,
      "payload": {
        "error": "fdu unavailable",
        "code": "tool_missing"
      }
    },
    "abort": {
      "name": "AbortError",
      "reader_cancelled": true
    },
    "truncated_eof_error": "fetchPluginDataStream code-analysis/graph: stream ended without a terminal frame",
    "no_raf_text_fallback": {
      "progress_counts": [
        7
      ],
      "result": {
        "fallback": true
      }
    }
  }
}
? 0
```

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
