---
cwd: ../..
sandbox: false
env:
  TZ: "UTC"
---
# Golden test: the Conversation view’s state machines

The `/api/plugin/agents/conversation` route owns bounded file, indexed, and document
paging (`cli-api-agents-conversation.tryscript.md`). This session runs the production
browser modules (`conversation-state.js` and `conversation.js#structuredMessage`)
without a browser to pin every browser-owned transition:

- **Subject identity (`childSubject`, `sessionKey`):** result-record children open by
  their transcript path, spawn children open by qualified identity, and distinct
  sessions produce distinct ancestry keys.
- **Grouping and boundary merging (`conversationGroups`, `planBoundaryActivityMerge`):**
  prompts and assistant replies stay standalone while consecutive non-message activity
  records collapse into bounded Activity groups (`MAX_ACTIVITY_GROUP_ROWS`), and
  prepending or appending pages merges adjacent boundary activity rows without exceeding
  the per-group ceiling.
- **Windowed DOM eviction (`computeWindowTrim`):** stays within `MAX_RENDERED_GROUPS`,
  evicting from the start on live append and from the end on earlier-message prepend.
- **Paging and cursors (`createConversationState`):** issues one single-RTT request on
  open, collapses duplicate assistant `message_id` chunks, preserves live cursors on
  transient non-reset `unavailable` answers, tracks `before`/`after`/reset cursors, and
  aborts in-flight reads on `dispose()`.
- **Loaded-record search (`createConversationSearch`):** NFC-normalizes queries across
  message text, tool metadata, and attachment labels, wraps cleanly forward/backward,
  and drops evicted row IDs on window trim.
- **Tool call/output pairing (`createConversationToolPairs`):** links exact 1:1 call and
  result pairs, removes ambiguous links when a provider repeats an ID, and clears
  dangling peers when a row is evicted from the DOM window.
- **Structured inline JSON (`structuredMessage`):** recognizes plain JSON objects/arrays
  and fenced `json` blocks while rejecting prose and primitive scalars.

```console
$ node tests/dom/agents-conversation-session.js
{
  "subjects": {
    "resultChild": {
      "path": ".claude/projects/-work/s-main/subagents/agent-a.jsonl"
    },
    "spawnChild": {
      "agent": "claude",
      "id": "agent-b",
      "home": ".claude"
    },
    "distinctKeys": true
  },
  "grouping": {
    "groupShapes": [
      "message:1",
      "activity:3",
      "message:1",
      "activity:1"
    ],
    "boundedActivityShapes": [
      "activity:80",
      "activity:5"
    ],
    "beforeMerge": {
      "merged": [
        "a0"
      ],
      "standalone": [
        "message:1"
      ]
    },
    "afterMerge": {
      "merged": [
        "a7"
      ],
      "standalone": [
        "message:1"
      ]
    },
    "cappedMergeBlocked": true
  },
  "windowTrim": {
    "ceiling": 200,
    "under": {
      "side": "start",
      "dropCount": 0
    },
    "overAfter": {
      "side": "start",
      "dropCount": 12
    },
    "overBefore": {
      "side": "end",
      "dropCount": 5
    }
  },
  "paging": {
    "queries": 5,
    "preservedAfterOnUnavailable": true,
    "painted": [
      {
        "direction": "latest",
        "reset": false,
        "rows": [
          "m2:text",
          "m2-dup:context"
        ]
      },
      {
        "direction": "before",
        "reset": false,
        "rows": [
          "p1:prompt"
        ]
      },
      {
        "direction": "after",
        "reset": false,
        "rows": [
          "m3:text"
        ]
      },
      {
        "direction": "after",
        "reset": true,
        "rows": [
          "r-new:prompt"
        ]
      }
    ],
    "disposedAborted": true
  },
  "search": {
    "initial": {
      "active": true,
      "count": 2,
      "position": 0
    },
    "walk": [
      "s1",
      "s3",
      "s1",
      "s3"
    ],
    "afterEvict": {
      "active": true,
      "count": 1,
      "position": 1
    }
  },
  "toolPairs": {
    "linked": [
      "tc1",
      "tr1"
    ],
    "invalidated": [
      "tc1",
      "tr1"
    ],
    "affectedByEvict": [
      "tr2"
    ]
  },
  "structuredMessage": {
    "plain": {
      "ok": true,
      "count": 2
    },
    "fenced": [
      1,
      2,
      3
    ],
    "prose": null,
    "scalar": null,
    "prerenderableProse": [
      "Assistant **bold** prose",
      "1. Step one"
    ],
    "tailSplit": {
      "limit": 8,
      "small": {
        "immediate": [
          "Assistant **bold** prose",
          "1. Step one"
        ],
        "deferred": []
      },
      "start": {
        "immediate": [
          "turn-1",
          "turn-2",
          "turn-3",
          "turn-4",
          "turn-5",
          "turn-6",
          "turn-7",
          "turn-8"
        ],
        "deferred": [
          "turn-9",
          "turn-10"
        ]
      },
      "end": {
        "immediate": [
          "turn-3",
          "turn-4",
          "turn-5",
          "turn-6",
          "turn-7",
          "turn-8",
          "turn-9",
          "turn-10"
        ],
        "deferred": [
          "turn-1",
          "turn-2"
        ]
      }
    }
  }
}
? 0
```
