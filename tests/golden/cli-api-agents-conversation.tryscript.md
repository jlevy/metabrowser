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
  > fixture.log 2>&1 &&
  uv --config-file "$TRYSCRIPT_TEST_DIR/../../uv.toml" run --frozen --no-sync
  --project "$TRYSCRIPT_TEST_DIR/../.." python "$TRYSCRIPT_TEST_DIR/../agents_synthetic_home.py" root --gemini-only
  >> fixture.log 2>&1
---
# Golden tests: `/api/plugin/agents/conversation` across all four providers

Pins the live `conversation` route over Claude Code rollouts, Codex compressed indexed
history, Antigravity transcripts, and Gemini CLI single-document JSON chats, plus typed
parameter and cursor refusals.

## Test: Claude Code rollout conversation with family children

```console
$ METABROWSER_CACHE_DIR=$PWD/cache metab api '/api/plugin/agents/conversation?sync=1&path=.claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111.jsonl' -C root
api: /api/plugin/agents/conversation?sync=1&path=.claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111.jsonl
status: 200
{
  "session": {
    "agent": "claude",
    "session_id": "11111111-1111-4111-8111-111111111111",
    "home": ".claude",
    "title": "Synthetic session",
    "parent_id": null,
    "child_ids": [
      "agent-aaa"
    ],
    "origin": "human",
    "project": "/work/alpha",
    "git_branch": "main",
    "started_at": 1799913600.0,
    "ended_at": 1799913631.0,
    "last_activity": 1799913640.0,
    "duration_seconds": 31.0,
    "size_bytes": 3346,
    "records": 17,
    "replayed_records": 2,
    "turns": 2,
    "models": [
      "claude-test-1",
      "claude-test-2"
    ],
    "status": "finished",
    "summarized": true,
    "source_paths": [
      ".claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111.jsonl"
    ]
  },
  "source": {
    "kind": "rollout",
    "path": ".claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111.jsonl",
    "watch_path": ".claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111.jsonl",
    "generation": "[..]",
    "notices": []
  },
  "before": null,
  "after": "[..]",
  "more": false,
  "reset": false,
  "lookback_pages": 0,
  "rows": [
    {
      "id": "rollout:.claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111.jsonl:450:0",
      "kind": "context",
      "role": null,
      "message_id": null,
      "timestamp": 1799913600.0,
      "title": "queue-operation",
      "text": null,
      "tool_name": null,
      "locator": {
        "source": "rollout",
        "path": ".claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111.jsonl",
        "ordinal": null,
        "offset": 450
      },
      "raw": {
        "type": "queue-operation",
        "sessionId": "11111111-1111-4111-8111-111111111111",
        "timestamp": "2027-01-14T08:00:00Z",
        "operation": "enqueue"
      },
      "raw_omitted": null,
      "children": [],
      "replay": false
    },
    {
      "id": "rollout:.claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111.jsonl:592:0",
      "kind": "context",
      "role": null,
      "message_id": null,
      "timestamp": null,
      "title": "custom-title",
      "text": null,
      "tool_name": null,
      "locator": {
        "source": "rollout",
        "path": ".claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111.jsonl",
        "ordinal": null,
        "offset": 592
      },
      "raw": {
        "type": "custom-title",
        "sessionId": "11111111-1111-4111-8111-111111111111",
        "customTitle": "Synthetic session"
      },
      "raw_omitted": null,
      "children": [],
      "replay": false
    },
    {
      "id": "rollout:.claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111.jsonl:706:0",
      "kind": "prompt",
      "role": "user",
      "message_id": null,
      "timestamp": 1799913610.0,
      "title": null,
      "text": "Please list files",
      "tool_name": null,
      "locator": {
        "source": "rollout",
        "path": ".claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111.jsonl",
        "ordinal": null,
        "offset": 706
      },
      "raw": {
        "type": "user",
        "sessionId": "11111111-1111-4111-8111-111111111111",
        "timestamp": "2027-01-14T08:00:10Z",
        "cwd": "/work/alpha",
        "gitBranch": "main",
        "turnOrigin": "human",
        "message": {
          "role": "user",
          "content": "Please list files"
        }
      },
      "raw_omitted": null,
      "children": [],
      "replay": false
    },
    {
      "id": "rollout:.claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111.jsonl:940:0",
      "kind": "thinking",
      "role": null,
      "message_id": null,
      "timestamp": 1799913612.0,
      "title": "Reasoning",
      "text": "plan",
      "tool_name": null,
      "locator": {
        "source": "rollout",
        "path": ".claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111.jsonl",
        "ordinal": null,
        "offset": 940
      },
      "raw": {
        "type": "assistant",
        "sessionId": "11111111-1111-4111-8111-111111111111",
        "timestamp": "2027-01-14T08:00:12Z",
        "cwd": "/work/alpha",
        "message": {
          "id": "msg_1",
          "model": "claude-test-1",
          "content": [
            {
              "type": "thinking",
              "thinking": "plan"
            },
            {
              "type": "text",
              "text": "Listing."
            },
            {
              "type": "tool_use",
              "id": "toolu_1",
              "name": "Bash",
              "input": {
                "command": "ls"
              }
            }
          ],
          "usage": {
            "input_tokens": 10,
            "output_tokens": 5
          }
        }
      },
      "raw_omitted": null,
      "children": [],
      "replay": false
    },
    {
      "id": "rollout:.claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111.jsonl:940:1",
      "kind": "text",
      "role": "assistant",
      "message_id": null,
      "timestamp": 1799913612.0,
      "title": null,
      "text": "Listing.",
      "tool_name": null,
      "locator": {
        "source": "rollout",
        "path": ".claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111.jsonl",
        "ordinal": null,
        "offset": 940
      },
      "raw": {
        "type": "assistant",
        "sessionId": "11111111-1111-4111-8111-111111111111",
        "timestamp": "2027-01-14T08:00:12Z",
        "cwd": "/work/alpha",
        "message": {
          "id": "msg_1",
          "model": "claude-test-1",
          "content": [
            {
              "type": "thinking",
              "thinking": "plan"
            },
            {
              "type": "text",
              "text": "Listing."
            },
            {
              "type": "tool_use",
              "id": "toolu_1",
              "name": "Bash",
              "input": {
                "command": "ls"
              }
            }
          ],
          "usage": {
            "input_tokens": 10,
            "output_tokens": 5
          }
        }
      },
      "raw_omitted": null,
      "children": [],
      "replay": false
    },
    {
      "id": "rollout:.claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111.jsonl:940:2",
      "kind": "tool-call",
      "role": null,
      "message_id": null,
      "timestamp": 1799913612.0,
      "title": "Bash",
      "text": "{\"command\": \"ls\"}",
      "tool_name": "Bash",
      "tool_activity": {
        "id": "claude:tool:toolu_1",
        "phase": "call",
        "command": "ls"
      },
      "locator": {
        "source": "rollout",
        "path": ".claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111.jsonl",
        "ordinal": null,
        "offset": 940
      },
      "raw": {
        "type": "assistant",
        "sessionId": "11111111-1111-4111-8111-111111111111",
        "timestamp": "2027-01-14T08:00:12Z",
        "cwd": "/work/alpha",
        "message": {
          "id": "msg_1",
          "model": "claude-test-1",
          "content": [
            {
              "type": "thinking",
              "thinking": "plan"
            },
            {
              "type": "text",
              "text": "Listing."
            },
            {
              "type": "tool_use",
              "id": "toolu_1",
              "name": "Bash",
              "input": {
                "command": "ls"
              }
            }
          ],
          "usage": {
            "input_tokens": 10,
            "output_tokens": 5
          }
        }
      },
      "raw_omitted": null,
      "children": [],
      "replay": false
    },
    {
      "id": "rollout:.claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111.jsonl:1355:0",
      "kind": "tool-result",
      "role": null,
      "message_id": null,
      "timestamp": 1799913614.0,
      "title": "Tool output",
      "text": null,
      "tool_name": null,
      "tool_activity": {
        "id": "claude:tool:toolu_1",
        "phase": "result",
        "output": "a b"
      },
      "locator": {
        "source": "rollout",
        "path": ".claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111.jsonl",
        "ordinal": null,
        "offset": 1355
      },
      "raw": {
        "type": "user",
        "sessionId": "11111111-1111-4111-8111-111111111111",
        "timestamp": "2027-01-14T08:00:14Z",
        "message": {
          "role": "user",
          "content": [
            {
              "type": "tool_result",
              "tool_use_id": "toolu_1",
              "content": "a b"
            }
          ]
        },
        "permissionDecision": {
          "decision": "allow"
        }
      },
      "raw_omitted": null,
      "children": [],
      "replay": false
    },
    {
      "id": "rollout:.claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111.jsonl:1618:0",
      "kind": "context",
      "role": null,
      "message_id": null,
      "timestamp": 1799913615.0,
      "title": "attachment",
      "text": null,
      "tool_name": null,
      "locator": {
        "source": "rollout",
        "path": ".claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111.jsonl",
        "ordinal": null,
        "offset": 1618
      },
      "raw": {
        "type": "attachment",
        "sessionId": "11111111-1111-4111-8111-111111111111",
        "timestamp": "2027-01-14T08:00:15Z",
        "attachment": {
          "type": "hook_success"
        }
      },
      "raw_omitted": null,
      "children": [],
      "replay": false
    },
    {
      "id": "rollout:.claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111.jsonl:1771:0",
      "kind": "context",
      "role": null,
      "message_id": null,
      "timestamp": 1799913616.0,
      "title": "Context compacted",
      "text": null,
      "tool_name": null,
      "locator": {
        "source": "rollout",
        "path": ".claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111.jsonl",
        "ordinal": null,
        "offset": 1771
      },
      "raw": {
        "type": "system",
        "sessionId": "11111111-1111-4111-8111-111111111111",
        "timestamp": "2027-01-14T08:00:16Z",
        "subtype": "compact_boundary"
      },
      "raw_omitted": null,
      "children": [],
      "replay": false
    },
    {
      "id": "rollout:.claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111.jsonl:1911:0",
      "kind": "error",
      "role": null,
      "message_id": null,
      "timestamp": 1799913617.0,
      "title": "API error",
      "text": null,
      "tool_name": null,
      "locator": {
        "source": "rollout",
        "path": ".claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111.jsonl",
        "ordinal": null,
        "offset": 1911
      },
      "raw": {
        "type": "system",
        "sessionId": "11111111-1111-4111-8111-111111111111",
        "timestamp": "2027-01-14T08:00:17Z",
        "subtype": "api_error"
      },
      "raw_omitted": null,
      "children": [],
      "replay": false
    },
    {
      "id": "rollout:.claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111.jsonl:2044:0",
      "kind": "tool-call",
      "role": null,
      "message_id": null,
      "timestamp": 1799913620.0,
      "title": "Task",
      "text": "{\"description\": \"Explore\"}",
      "tool_name": "Task",
      "tool_activity": {
        "id": "claude:tool:toolu_task",
        "phase": "call"
      },
      "locator": {
        "source": "rollout",
        "path": ".claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111.jsonl",
        "ordinal": null,
        "offset": 2044
      },
      "raw": {
        "type": "assistant",
        "sessionId": "11111111-1111-4111-8111-111111111111",
        "timestamp": "2027-01-14T08:00:20Z",
        "message": {
          "id": "msg_2",
          "model": "claude-test-2",
          "content": [
            {
              "type": "tool_use",
              "id": "toolu_task",
              "name": "Task",
              "input": {
                "description": "Explore"
              }
            },
            {
              "type": "tool_use",
              "id": "toolu_mcp",
              "name": "mcp__srv__lookup",
              "input": {}
            }
          ],
          "usage": {
            "input_tokens": 20,
            "output_tokens": 8
          }
        }
      },
      "raw_omitted": null,
      "children": [],
      "replay": false
    },
    {
      "id": "rollout:.claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111.jsonl:2044:1",
      "kind": "tool-call",
      "role": null,
      "message_id": null,
      "timestamp": 1799913620.0,
      "title": "mcp__srv__lookup",
      "text": "{}",
      "tool_name": "mcp__srv__lookup",
      "tool_activity": {
        "id": "claude:tool:toolu_mcp",
        "phase": "call"
      },
      "locator": {
        "source": "rollout",
        "path": ".claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111.jsonl",
        "ordinal": null,
        "offset": 2044
      },
      "raw": {
        "type": "assistant",
        "sessionId": "11111111-1111-4111-8111-111111111111",
        "timestamp": "2027-01-14T08:00:20Z",
        "message": {
          "id": "msg_2",
          "model": "claude-test-2",
          "content": [
            {
              "type": "tool_use",
              "id": "toolu_task",
              "name": "Task",
              "input": {
                "description": "Explore"
              }
            },
            {
              "type": "tool_use",
              "id": "toolu_mcp",
              "name": "mcp__srv__lookup",
              "input": {}
            }
          ],
          "usage": {
            "input_tokens": 20,
            "output_tokens": 8
          }
        }
      },
      "raw_omitted": null,
      "children": [],
      "replay": false
    },
    {
      "id": "rollout:.claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111.jsonl:2451:0",
      "kind": "context",
      "role": null,
      "message_id": null,
      "timestamp": 1799913622.0,
      "title": "attachment",
      "text": null,
      "tool_name": null,
      "locator": {
        "source": "rollout",
        "path": ".claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111.jsonl",
        "ordinal": null,
        "offset": 2451
      },
      "raw": {
        "type": "attachment",
        "sessionId": "11111111-1111-4111-8111-111111111111",
        "timestamp": "2027-01-14T08:00:22Z",
        "attachment": {
          "type": "brand_new_attachment"
        }
      },
      "raw_omitted": null,
      "children": [],
      "replay": false
    },
    {
      "id": "rollout:.claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111.jsonl:2612:0",
      "kind": "context",
      "role": null,
      "message_id": null,
      "timestamp": 1799913624.0,
      "title": "never-seen-type",
      "text": null,
      "tool_name": null,
      "locator": {
        "source": "rollout",
        "path": ".claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111.jsonl",
        "ordinal": null,
        "offset": 2612
      },
      "raw": {
        "type": "never-seen-type",
        "sessionId": "11111111-1111-4111-8111-111111111111",
        "timestamp": "2027-01-14T08:00:24Z"
      },
      "raw_omitted": null,
      "children": [],
      "replay": false
    },
    {
      "id": "rollout:.claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111.jsonl:2730:0",
      "kind": "context",
      "role": null,
      "message_id": null,
      "timestamp": null,
      "title": "cost-state",
      "text": null,
      "tool_name": null,
      "locator": {
        "source": "rollout",
        "path": ".claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111.jsonl",
        "ordinal": null,
        "offset": 2730
      },
      "raw": {
        "type": "cost-state",
        "sessionId": "11111111-1111-4111-8111-111111111111",
        "totalCostUsd": 0.5
      },
      "raw_omitted": null,
      "children": [],
      "replay": false
    },
    {
      "id": "rollout:.claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111.jsonl:2827:0",
      "kind": "context",
      "role": null,
      "message_id": null,
      "timestamp": null,
      "title": "file-history-snapshot",
      "text": null,
      "tool_name": null,
      "locator": {
        "source": "rollout",
        "path": ".claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111.jsonl",
        "ordinal": null,
        "offset": 2827
      },
      "raw": {
        "type": "file-history-snapshot",
        "sessionId": "11111111-1111-4111-8111-111111111111",
        "snapshot": {}
      },
      "raw_omitted": null,
      "children": [],
      "replay": false
    },
    {
      "id": "rollout:.claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111.jsonl:2930:0",
      "kind": "prompt",
      "role": "user",
      "message_id": null,
      "timestamp": 1799913630.0,
      "title": null,
      "text": "second prompt",
      "tool_name": null,
      "locator": {
        "source": "rollout",
        "path": ".claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111.jsonl",
        "ordinal": null,
        "offset": 2930
      },
      "raw": {
        "type": "user",
        "sessionId": "11111111-1111-4111-8111-111111111111",
        "timestamp": "2027-01-14T08:00:30Z",
        "turnOrigin": "human",
        "message": {
          "role": "user",
          "content": [
            {
              "type": "text",
              "text": "second prompt"
            }
          ]
        }
      },
      "raw_omitted": null,
      "children": [],
      "replay": false
    }
  ],
  "family": {
    "parent": null,
    "children": [
      {
        "agent": "claude",
        "session_id": "agent-aaa",
        "home": ".claude",
        "title": "Explore code",
        "status": "finished",
        "last_activity": 1799913626.0,
        "source_paths": [
          ".claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111/subagents/agent-aaa.jsonl"
        ],
        "unavailable_reason": null
      }
    ],
    "children_total": 1
  }
}
? 0
```

## Test: Codex compressed rollout falls back to hardened indexed SQLite history

```console
$ METABROWSER_CACHE_DIR=$PWD/cache metab api '/api/plugin/agents/conversation?sync=1&path=.codex/sessions/2026/11/18/rollout-2026-11-18T00-00-00-00000000-0000-4000-8000-000000000001.jsonl.zst' -C root
api: /api/plugin/agents/conversation?sync=1&path=.codex/sessions/2026/11/18/rollout-2026-11-18T00-00-00-00000000-0000-4000-8000-000000000001.jsonl.zst
status: 200
{
  "session": {
    "agent": "codex",
    "session_id": "00000000-0000-4000-8000-000000000001",
    "home": ".codex",
    "title": "Gamma thread",
    "parent_id": null,
    "child_ids": [
      "00000000-0000-4000-8000-000000000002"
    ],
    "origin": "human",
    "project": "/work/gamma",
    "git_branch": "main",
    "started_at": 1799995800.0,
    "ended_at": 1799996400.0,
    "last_activity": 1799996400.0,
    "duration_seconds": 600.0,
    "size_bytes": 567,
    "records": 11,
    "replayed_records": 0,
    "turns": 2,
    "models": [
      "gpt-test-1"
    ],
    "status": "failed",
    "summarized": true,
    "source_paths": [
      ".codex/sessions/2026/11/18/rollout-2026-11-18T00-00-00-00000000-0000-4000-8000-000000000001.jsonl.zst"
    ]
  },
  "source": {
    "kind": "indexed",
    "path": ".codex/thread_history_1.sqlite",
    "watch_path": null,
    "generation": null,
    "notices": []
  },
  "before": null,
  "after": "[..]",
  "more": false,
  "reset": false,
  "lookback_pages": 0,
  "rows": [
    {
      "id": "indexed:.codex/thread_history_1.sqlite:2:0",
      "kind": "prompt",
      "role": "user",
      "message_id": null,
      "timestamp": 1799913702.0,
      "title": null,
      "text": "hello codex",
      "tool_name": null,
      "locator": {
        "source": "indexed",
        "path": ".codex/thread_history_1.sqlite",
        "ordinal": 2,
        "offset": null
      },
      "raw": {
        "type": "userMessage",
        "content": [
          {
            "type": "text",
            "text": "hello codex"
          }
        ]
      },
      "raw_omitted": null,
      "children": [],
      "replay": null
    },
    {
      "id": "indexed:.codex/thread_history_1.sqlite:3:0",
      "kind": "thinking",
      "role": null,
      "message_id": null,
      "timestamp": 1799913703.0,
      "title": "Reasoning summary",
      "text": "thinking it over",
      "tool_name": null,
      "locator": {
        "source": "indexed",
        "path": ".codex/thread_history_1.sqlite",
        "ordinal": 3,
        "offset": null
      },
      "raw": {
        "type": "reasoning",
        "summary": [
          "thinking it over"
        ]
      },
      "raw_omitted": null,
      "children": [],
      "replay": null
    },
    {
      "id": "indexed:.codex/thread_history_1.sqlite:4:0",
      "kind": "text",
      "role": "assistant",
      "message_id": null,
      "timestamp": 1799913704.0,
      "title": null,
      "text": "hello human",
      "tool_name": null,
      "locator": {
        "source": "indexed",
        "path": ".codex/thread_history_1.sqlite",
        "ordinal": 4,
        "offset": null
      },
      "raw": {
        "type": "agentMessage",
        "text": "hello human"
      },
      "raw_omitted": null,
      "children": [],
      "replay": null
    },
    {
      "id": "indexed:.codex/thread_history_1.sqlite:5:0",
      "kind": "tool-result",
      "role": null,
      "message_id": null,
      "timestamp": 1799913705.0,
      "title": "commandExecution",
      "text": null,
      "tool_name": "commandExecution",
      "tool_activity": {
        "id": "codex:item:item-01-5",
        "phase": "complete",
        "command": "ls -l",
        "exit_code": 0,
        "duration_ms": 12
      },
      "locator": {
        "source": "indexed",
        "path": ".codex/thread_history_1.sqlite",
        "ordinal": 5,
        "offset": null
      },
      "raw": {
        "type": "commandExecution",
        "command": "ls -l",
        "exitCode": 0,
        "durationMs": 12
      },
      "raw_omitted": null,
      "children": [],
      "replay": null
    },
    {
      "id": "indexed:.codex/thread_history_1.sqlite:6:0",
      "kind": "tool-result",
      "role": null,
      "message_id": null,
      "timestamp": 1799913706.0,
      "title": "lookup",
      "text": null,
      "tool_name": "lookup",
      "tool_activity": {
        "id": "codex:item:item-01-6",
        "phase": "complete"
      },
      "locator": {
        "source": "indexed",
        "path": ".codex/thread_history_1.sqlite",
        "ordinal": 6,
        "offset": null
      },
      "raw": {
        "type": "mcpToolCall",
        "server": "srv",
        "tool": "lookup"
      },
      "raw_omitted": null,
      "children": [],
      "replay": null
    },
    {
      "id": "indexed:.codex/thread_history_1.sqlite:7:0",
      "kind": "tool-result",
      "role": null,
      "message_id": null,
      "timestamp": 1799913707.0,
      "title": "fileChange",
      "text": null,
      "tool_name": "fileChange",
      "tool_activity": {
        "id": "codex:item:item-01-7",
        "phase": "complete",
        "paths": [
          "a.txt"
        ]
      },
      "locator": {
        "source": "indexed",
        "path": ".codex/thread_history_1.sqlite",
        "ordinal": 7,
        "offset": null
      },
      "raw": {
        "type": "fileChange",
        "changes": [
          {
            "path": "a.txt"
          }
        ]
      },
      "raw_omitted": null,
      "children": [],
      "replay": null
    },
    {
      "id": "indexed:.codex/thread_history_1.sqlite:9:0",
      "kind": "tool-result",
      "role": null,
      "message_id": null,
      "timestamp": 1799913709.0,
      "title": "webSearch",
      "text": null,
      "tool_name": "webSearch",
      "tool_activity": {
        "id": "codex:item:item-01-9",
        "phase": "complete"
      },
      "locator": {
        "source": "indexed",
        "path": ".codex/thread_history_1.sqlite",
        "ordinal": 9,
        "offset": null
      },
      "raw": {
        "type": "webSearch",
        "query": "synthetic query"
      },
      "raw_omitted": null,
      "children": [],
      "replay": null
    },
    {
      "id": "indexed:.codex/thread_history_1.sqlite:10:0",
      "kind": "tool-result",
      "role": null,
      "message_id": null,
      "timestamp": 1799913710.0,
      "title": "spawn_agent",
      "text": "",
      "tool_name": "spawn_agent",
      "locator": {
        "source": "indexed",
        "path": ".codex/thread_history_1.sqlite",
        "ordinal": 10,
        "offset": null
      },
      "raw": {
        "type": "collabAgentToolCall",
        "tool": "spawn_agent"
      },
      "raw_omitted": null,
      "children": [],
      "replay": null
    },
    {
      "id": "indexed:.codex/thread_history_1.sqlite:11:0",
      "kind": "context",
      "role": null,
      "message_id": null,
      "timestamp": 1799913711.0,
      "title": "Context compacted",
      "text": null,
      "tool_name": null,
      "locator": {
        "source": "indexed",
        "path": ".codex/thread_history_1.sqlite",
        "ordinal": 11,
        "offset": null
      },
      "raw": {
        "type": "contextCompaction"
      },
      "raw_omitted": null,
      "children": [],
      "replay": null
    },
    {
      "id": "indexed:.codex/thread_history_1.sqlite:12:0",
      "kind": "context",
      "role": null,
      "message_id": null,
      "timestamp": 1799913712.0,
      "title": "holographicThing",
      "text": null,
      "tool_name": null,
      "locator": {
        "source": "indexed",
        "path": ".codex/thread_history_1.sqlite",
        "ordinal": 12,
        "offset": null
      },
      "raw": {
        "type": "holographicThing",
        "x": 1
      },
      "raw_omitted": null,
      "children": [],
      "replay": null
    },
    {
      "id": "indexed:.codex/thread_history_1.sqlite:13:0",
      "kind": "error",
      "role": null,
      "message_id": null,
      "timestamp": 1799913713.0,
      "title": "Error",
      "text": "item failed",
      "tool_name": null,
      "locator": {
        "source": "indexed",
        "path": ".codex/thread_history_1.sqlite",
        "ordinal": 13,
        "offset": null
      },
      "raw": {
        "type": "error",
        "message": "item failed"
      },
      "raw_omitted": null,
      "children": [],
      "replay": null
    }
  ],
  "family": {
    "parent": null,
    "children": [
      {
        "agent": "codex",
        "session_id": "00000000-0000-4000-8000-000000000002",
        "home": ".codex",
        "title": "title 2",
        "status": "unknown",
        "last_activity": 1799996500.0,
        "source_paths": [],
        "unavailable_reason": null
      }
    ],
    "children_total": 1
  }
}
? 0
```

## Test: Antigravity transcript conversation with nested subagent

```console
$ METABROWSER_CACHE_DIR=$PWD/cache metab api '/api/plugin/agents/conversation?sync=1&path=.gemini/antigravity/brain/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1/.system_generated/logs/transcript_full.jsonl' -C root
api: /api/plugin/agents/conversation?sync=1&path=.gemini/antigravity/brain/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1/.system_generated/logs/transcript_full.jsonl
status: 200
{
  "session": {
    "agent": "antigravity",
    "session_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1",
    "home": ".gemini/antigravity",
    "title": "Auth inspection",
    "parent_id": null,
    "child_ids": [
      "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa2"
    ],
    "origin": "human",
    "project": "/work/delta",
    "git_branch": null,
    "started_at": 1799913700.0,
    "ended_at": 1799913718.0,
    "last_activity": 1799913718.0,
    "duration_seconds": 18.0,
    "size_bytes": 1516,
    "records": 7,
    "replayed_records": 0,
    "turns": 1,
    "models": [
      "gemini-test-pro"
    ],
    "status": "finished",
    "summarized": true,
    "source_paths": [
      ".gemini/antigravity/brain/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1/.system_generated/logs/transcript_full.jsonl"
    ]
  },
  "source": {
    "kind": "rollout",
    "path": ".gemini/antigravity/brain/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1/.system_generated/logs/transcript_full.jsonl",
    "watch_path": ".gemini/antigravity/brain/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1/.system_generated/logs/transcript_full.jsonl",
    "generation": "[..]",
    "notices": []
  },
  "before": null,
  "after": "[..]",
  "more": false,
  "reset": false,
  "lookback_pages": 0,
  "rows": [
    {
      "id": "rollout:.gemini/antigravity/brain/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1/.system_generated/logs/transcript_full.jsonl:0:0",
      "kind": "context",
      "role": null,
      "message_id": null,
      "timestamp": 1799913700.0,
      "title": "SYSTEM",
      "text": "Workspace ready",
      "tool_name": null,
      "locator": {
        "source": "rollout",
        "path": ".gemini/antigravity/brain/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1/.system_generated/logs/transcript_full.jsonl",
        "ordinal": null,
        "offset": 0
      },
      "raw": {
        "step_index": 0,
        "type": "SYSTEM_MESSAGE",
        "source": "SYSTEM",
        "status": "DONE",
        "created_at": "2027-01-14T08:01:40Z",
        "content": "Workspace ready"
      },
      "raw_omitted": null,
      "children": [],
      "replay": null
    },
    {
      "id": "rollout:.gemini/antigravity/brain/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1/.system_generated/logs/transcript_full.jsonl:150:0",
      "kind": "prompt",
      "role": "user",
      "message_id": null,
      "timestamp": 1799913705.0,
      "title": null,
      "text": "Inspect the auth module",
      "tool_name": null,
      "locator": {
        "source": "rollout",
        "path": ".gemini/antigravity/brain/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1/.system_generated/logs/transcript_full.jsonl",
        "ordinal": null,
        "offset": 150
      },
      "raw": {
        "step_index": 1,
        "type": "USER_INPUT",
        "source": "USER_EXPLICIT",
        "status": "DONE",
        "created_at": "2027-01-14T08:01:45Z",
        "content": "Inspect the auth module"
      },
      "raw_omitted": null,
      "children": [],
      "replay": null
    },
    {
      "id": "rollout:.gemini/antigravity/brain/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1/.system_generated/logs/transcript_full.jsonl:311:0",
      "kind": "thinking",
      "role": null,
      "message_id": null,
      "timestamp": 1799913708.0,
      "title": "Reasoning",
      "text": "Check auth files first",
      "tool_name": null,
      "locator": {
        "source": "rollout",
        "path": ".gemini/antigravity/brain/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1/.system_generated/logs/transcript_full.jsonl",
        "ordinal": null,
        "offset": 311
      },
      "raw": {
        "step_index": 2,
        "type": "PLANNER_RESPONSE",
        "source": "MODEL",
        "status": "DONE",
        "created_at": "2027-01-14T08:01:48Z",
        "model": "gemini-test-pro",
        "thinking": "Check auth files first",
        "content": "Reading auth.py now.",
        "tool_calls": [
          {
            "name": "read_file",
            "args": {
              "Path": "/work/delta/auth.py"
            }
          },
          {
            "name": "mcp_docs_search",
            "args": {
              "query": "oauth"
            }
          }
        ],
        "input_tokens": 120,
        "output_tokens": 45,
        "cache_read_tokens": 60
      },
      "raw_omitted": null,
      "children": [],
      "replay": null
    },
    {
      "id": "rollout:.gemini/antigravity/brain/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1/.system_generated/logs/transcript_full.jsonl:311:1",
      "kind": "text",
      "role": "assistant",
      "message_id": null,
      "timestamp": 1799913708.0,
      "title": null,
      "text": "Reading auth.py now.",
      "tool_name": null,
      "locator": {
        "source": "rollout",
        "path": ".gemini/antigravity/brain/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1/.system_generated/logs/transcript_full.jsonl",
        "ordinal": null,
        "offset": 311
      },
      "raw": {
        "step_index": 2,
        "type": "PLANNER_RESPONSE",
        "source": "MODEL",
        "status": "DONE",
        "created_at": "2027-01-14T08:01:48Z",
        "model": "gemini-test-pro",
        "thinking": "Check auth files first",
        "content": "Reading auth.py now.",
        "tool_calls": [
          {
            "name": "read_file",
            "args": {
              "Path": "/work/delta/auth.py"
            }
          },
          {
            "name": "mcp_docs_search",
            "args": {
              "query": "oauth"
            }
          }
        ],
        "input_tokens": 120,
        "output_tokens": 45,
        "cache_read_tokens": 60
      },
      "raw_omitted": null,
      "children": [],
      "replay": null
    },
    {
      "id": "rollout:.gemini/antigravity/brain/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1/.system_generated/logs/transcript_full.jsonl:311:2",
      "kind": "tool-call",
      "role": null,
      "message_id": null,
      "timestamp": 1799913708.0,
      "title": "read_file",
      "text": "{\"Path\": \"/work/delta/auth.py\"}",
      "tool_name": "read_file",
      "tool_activity": {
        "id": "antigravity:tool:2:0",
        "phase": "call"
      },
      "locator": {
        "source": "rollout",
        "path": ".gemini/antigravity/brain/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1/.system_generated/logs/transcript_full.jsonl",
        "ordinal": null,
        "offset": 311
      },
      "raw": {
        "step_index": 2,
        "type": "PLANNER_RESPONSE",
        "source": "MODEL",
        "status": "DONE",
        "created_at": "2027-01-14T08:01:48Z",
        "model": "gemini-test-pro",
        "thinking": "Check auth files first",
        "content": "Reading auth.py now.",
        "tool_calls": [
          {
            "name": "read_file",
            "args": {
              "Path": "/work/delta/auth.py"
            }
          },
          {
            "name": "mcp_docs_search",
            "args": {
              "query": "oauth"
            }
          }
        ],
        "input_tokens": 120,
        "output_tokens": 45,
        "cache_read_tokens": 60
      },
      "raw_omitted": null,
      "children": [],
      "replay": null
    },
    {
      "id": "rollout:.gemini/antigravity/brain/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1/.system_generated/logs/transcript_full.jsonl:311:3",
      "kind": "tool-call",
      "role": null,
      "message_id": null,
      "timestamp": 1799913708.0,
      "title": "mcp_docs_search",
      "text": "{\"query\": \"oauth\"}",
      "tool_name": "mcp_docs_search",
      "tool_activity": {
        "id": "antigravity:tool:2:1",
        "phase": "call"
      },
      "locator": {
        "source": "rollout",
        "path": ".gemini/antigravity/brain/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1/.system_generated/logs/transcript_full.jsonl",
        "ordinal": null,
        "offset": 311
      },
      "raw": {
        "step_index": 2,
        "type": "PLANNER_RESPONSE",
        "source": "MODEL",
        "status": "DONE",
        "created_at": "2027-01-14T08:01:48Z",
        "model": "gemini-test-pro",
        "thinking": "Check auth files first",
        "content": "Reading auth.py now.",
        "tool_calls": [
          {
            "name": "read_file",
            "args": {
              "Path": "/work/delta/auth.py"
            }
          },
          {
            "name": "mcp_docs_search",
            "args": {
              "query": "oauth"
            }
          }
        ],
        "input_tokens": 120,
        "output_tokens": 45,
        "cache_read_tokens": 60
      },
      "raw_omitted": null,
      "children": [],
      "replay": null
    },
    {
      "id": "rollout:.gemini/antigravity/brain/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1/.system_generated/logs/transcript_full.jsonl:737:0",
      "kind": "tool-result",
      "role": null,
      "message_id": null,
      "timestamp": 1799913710.0,
      "title": "Tool output",
      "text": null,
      "tool_name": null,
      "tool_activity": {
        "id": null,
        "phase": "complete",
        "status": "DONE",
        "exit_code": 0,
        "output": "def verify(): return True"
      },
      "locator": {
        "source": "rollout",
        "path": ".gemini/antigravity/brain/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1/.system_generated/logs/transcript_full.jsonl",
        "ordinal": null,
        "offset": 737
      },
      "raw": {
        "step_index": 3,
        "type": "GENERIC",
        "source": "MODEL",
        "status": "DONE",
        "created_at": "2027-01-14T08:01:50Z",
        "content": "def verify(): return True",
        "exit_code": 0
      },
      "raw_omitted": null,
      "children": [],
      "replay": null
    },
    {
      "id": "rollout:.gemini/antigravity/brain/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1/.system_generated/logs/transcript_full.jsonl:905:0",
      "kind": "tool-call",
      "role": null,
      "message_id": null,
      "timestamp": 1799913712.0,
      "title": "invoke_subagent",
      "text": "{\"Role\": \"Security Reviewer\"}",
      "tool_name": "invoke_subagent",
      "tool_activity": {
        "id": "antigravity:tool:4:0",
        "phase": "call"
      },
      "locator": {
        "source": "rollout",
        "path": ".gemini/antigravity/brain/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1/.system_generated/logs/transcript_full.jsonl",
        "ordinal": null,
        "offset": 905
      },
      "raw": {
        "step_index": 4,
        "type": "PLANNER_RESPONSE",
        "source": "MODEL",
        "status": "DONE",
        "created_at": "2027-01-14T08:01:52Z",
        "model": "gemini-test-pro",
        "tool_calls": [
          {
            "name": "invoke_subagent",
            "args": {
              "Role": "Security Reviewer"
            }
          }
        ],
        "input_tokens": 180,
        "output_tokens": 20
      },
      "raw_omitted": null,
      "children": [],
      "replay": null
    },
    {
      "id": "rollout:.gemini/antigravity/brain/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1/.system_generated/logs/transcript_full.jsonl:1180:0",
      "kind": "context",
      "role": null,
      "message_id": null,
      "timestamp": 1799913715.0,
      "title": "Checkpoint",
      "text": "Checkpoint saved",
      "tool_name": null,
      "locator": {
        "source": "rollout",
        "path": ".gemini/antigravity/brain/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1/.system_generated/logs/transcript_full.jsonl",
        "ordinal": null,
        "offset": 1180
      },
      "raw": {
        "step_index": 5,
        "type": "CHECKPOINT",
        "source": "MODEL",
        "status": "DONE",
        "created_at": "2027-01-14T08:01:55Z",
        "content": "Checkpoint saved",
        "input_tokens": 50,
        "output_tokens": 10
      },
      "raw_omitted": null,
      "children": [],
      "replay": null
    },
    {
      "id": "rollout:.gemini/antigravity/brain/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1/.system_generated/logs/transcript_full.jsonl:1367:0",
      "kind": "context",
      "role": null,
      "message_id": null,
      "timestamp": 1799913718.0,
      "title": "FUTURE_STEP_TYPE",
      "text": null,
      "tool_name": null,
      "locator": {
        "source": "rollout",
        "path": ".gemini/antigravity/brain/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1/.system_generated/logs/transcript_full.jsonl",
        "ordinal": null,
        "offset": 1367
      },
      "raw": {
        "step_index": 6,
        "type": "FUTURE_STEP_TYPE",
        "source": "MODEL",
        "status": "DONE",
        "created_at": "2027-01-14T08:01:58Z",
        "content": "unknown shape"
      },
      "raw_omitted": null,
      "children": [],
      "replay": null
    }
  ],
  "family": {
    "parent": null,
    "children": [
      {
        "agent": "antigravity",
        "session_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa2",
        "home": ".gemini/antigravity",
        "title": "Security Reviewer",
        "status": "finished",
        "last_activity": 1799913714.0,
        "source_paths": [
          ".gemini/antigravity/brain/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa2/.system_generated/logs/transcript_full.jsonl"
        ],
        "unavailable_reason": null
      }
    ],
    "children_total": 1
  }
}
? 0
```

## Test: Gemini CLI single-document JSON chat conversation

```console
$ METABROWSER_CACHE_DIR=$PWD/cache metab api '/api/plugin/agents/conversation?sync=1&path=.gemini/tmp/proj-zeta/chats/session-2026-11-18T10-00-gemini1.json' -C root
api: /api/plugin/agents/conversation?sync=1&path=.gemini/tmp/proj-zeta/chats/session-2026-11-18T10-00-gemini1.json
status: 200
{
  "session": {
    "agent": "gemini",
    "session_id": "session-2026-11-18T10-00-gemini1",
    "home": ".gemini",
    "title": "Summarize the build scripts",
    "parent_id": null,
    "child_ids": [],
    "origin": "human",
    "project": "/work/zeta",
    "git_branch": null,
    "started_at": 1799914100.0,
    "ended_at": 1799914140.0,
    "last_activity": 1799914140.0,
    "duration_seconds": 40.0,
    "size_bytes": 790,
    "records": 3,
    "replayed_records": 0,
    "turns": 1,
    "models": [
      "gemini-cli-2.5"
    ],
    "status": "finished",
    "summarized": true,
    "source_paths": [
      ".gemini/tmp/proj-zeta/chats/session-2026-11-18T10-00-gemini1.json"
    ]
  },
  "source": {
    "kind": "document",
    "path": ".gemini/tmp/proj-zeta/chats/session-2026-11-18T10-00-gemini1.json",
    "watch_path": ".gemini/tmp/proj-zeta/chats/session-2026-11-18T10-00-gemini1.json",
    "generation": "[..]",
    "notices": []
  },
  "before": null,
  "after": "[..]",
  "more": false,
  "reset": false,
  "lookback_pages": 0,
  "rows": [
    {
      "id": "document:.gemini/tmp/proj-zeta/chats/session-2026-11-18T10-00-gemini1.json:1:0",
      "kind": "prompt",
      "role": "user",
      "message_id": "m1",
      "timestamp": 1799914100.0,
      "title": null,
      "text": "Summarize the build scripts",
      "tool_name": null,
      "locator": {
        "source": "document",
        "path": ".gemini/tmp/proj-zeta/chats/session-2026-11-18T10-00-gemini1.json",
        "ordinal": 1,
        "offset": null
      },
      "raw": {
        "id": "m1",
        "timestamp": "2027-01-14T08:08:20Z",
        "type": "user",
        "content": "Summarize the build scripts"
      },
      "raw_omitted": null,
      "children": [],
      "replay": null
    },
    {
      "id": "document:.gemini/tmp/proj-zeta/chats/session-2026-11-18T10-00-gemini1.json:2:0",
      "kind": "thinking",
      "role": null,
      "message_id": null,
      "timestamp": 1799914120.0,
      "title": "Plan",
      "text": "Plan\n\nRead Makefile first",
      "tool_name": null,
      "locator": {
        "source": "document",
        "path": ".gemini/tmp/proj-zeta/chats/session-2026-11-18T10-00-gemini1.json",
        "ordinal": 2,
        "offset": null
      },
      "raw": {
        "id": "m2",
        "timestamp": "2027-01-14T08:08:40Z",
        "type": "gemini",
        "model": "gemini-cli-2.5",
        "thoughts": [
          {
            "subject": "Plan",
            "description": "Read Makefile first"
          }
        ],
        "content": "The Makefile drives formatting and tests.",
        "toolCalls": [
          {
            "id": "tc1",
            "name": "read_file",
            "args": {
              "file_path": "Makefile"
            },
            "status": "success",
            "resultDisplay": "all: test"
          }
        ],
        "tokens": {
          "input": 90,
          "output": 30,
          "cached": 10
        }
      },
      "raw_omitted": null,
      "children": [],
      "replay": null
    },
    {
      "id": "document:.gemini/tmp/proj-zeta/chats/session-2026-11-18T10-00-gemini1.json:2:1",
      "kind": "text",
      "role": "assistant",
      "message_id": "m2",
      "timestamp": 1799914120.0,
      "title": null,
      "text": "The Makefile drives formatting and tests.",
      "tool_name": null,
      "locator": {
        "source": "document",
        "path": ".gemini/tmp/proj-zeta/chats/session-2026-11-18T10-00-gemini1.json",
        "ordinal": 2,
        "offset": null
      },
      "raw": {
        "id": "m2",
        "timestamp": "2027-01-14T08:08:40Z",
        "type": "gemini",
        "model": "gemini-cli-2.5",
        "thoughts": [
          {
            "subject": "Plan",
            "description": "Read Makefile first"
          }
        ],
        "content": "The Makefile drives formatting and tests.",
        "toolCalls": [
          {
            "id": "tc1",
            "name": "read_file",
            "args": {
              "file_path": "Makefile"
            },
            "status": "success",
            "resultDisplay": "all: test"
          }
        ],
        "tokens": {
          "input": 90,
          "output": 30,
          "cached": 10
        }
      },
      "raw_omitted": null,
      "children": [],
      "replay": null
    },
    {
      "id": "document:.gemini/tmp/proj-zeta/chats/session-2026-11-18T10-00-gemini1.json:2:2",
      "kind": "tool-call",
      "role": null,
      "message_id": null,
      "timestamp": 1799914120.0,
      "title": "read_file",
      "text": "{\"file_path\": \"Makefile\"}",
      "tool_name": "read_file",
      "tool_activity": {
        "id": "gemini:tool:tc1",
        "phase": "call"
      },
      "locator": {
        "source": "document",
        "path": ".gemini/tmp/proj-zeta/chats/session-2026-11-18T10-00-gemini1.json",
        "ordinal": 2,
        "offset": null
      },
      "raw": {
        "id": "m2",
        "timestamp": "2027-01-14T08:08:40Z",
        "type": "gemini",
        "model": "gemini-cli-2.5",
        "thoughts": [
          {
            "subject": "Plan",
            "description": "Read Makefile first"
          }
        ],
        "content": "The Makefile drives formatting and tests.",
        "toolCalls": [
          {
            "id": "tc1",
            "name": "read_file",
            "args": {
              "file_path": "Makefile"
            },
            "status": "success",
            "resultDisplay": "all: test"
          }
        ],
        "tokens": {
          "input": 90,
          "output": 30,
          "cached": 10
        }
      },
      "raw_omitted": null,
      "children": [],
      "replay": null
    },
    {
      "id": "document:.gemini/tmp/proj-zeta/chats/session-2026-11-18T10-00-gemini1.json:2:3",
      "kind": "tool-result",
      "role": null,
      "message_id": null,
      "timestamp": 1799914120.0,
      "title": "Tool output",
      "text": null,
      "tool_name": "read_file",
      "tool_activity": {
        "id": "gemini:tool:tc1",
        "phase": "result",
        "status": "success",
        "output": "all: test"
      },
      "locator": {
        "source": "document",
        "path": ".gemini/tmp/proj-zeta/chats/session-2026-11-18T10-00-gemini1.json",
        "ordinal": 2,
        "offset": null
      },
      "raw": {
        "id": "m2",
        "timestamp": "2027-01-14T08:08:40Z",
        "type": "gemini",
        "model": "gemini-cli-2.5",
        "thoughts": [
          {
            "subject": "Plan",
            "description": "Read Makefile first"
          }
        ],
        "content": "The Makefile drives formatting and tests.",
        "toolCalls": [
          {
            "id": "tc1",
            "name": "read_file",
            "args": {
              "file_path": "Makefile"
            },
            "status": "success",
            "resultDisplay": "all: test"
          }
        ],
        "tokens": {
          "input": 90,
          "output": 30,
          "cached": 10
        }
      },
      "raw_omitted": null,
      "children": [],
      "replay": null
    },
    {
      "id": "document:.gemini/tmp/proj-zeta/chats/session-2026-11-18T10-00-gemini1.json:3:0",
      "kind": "context",
      "role": null,
      "message_id": null,
      "timestamp": 1799914130.0,
      "title": "info",
      "text": "Context compacted",
      "tool_name": null,
      "locator": {
        "source": "document",
        "path": ".gemini/tmp/proj-zeta/chats/session-2026-11-18T10-00-gemini1.json",
        "ordinal": 3,
        "offset": null
      },
      "raw": {
        "id": "m3",
        "timestamp": "2027-01-14T08:08:50Z",
        "type": "info",
        "content": "Context compacted"
      },
      "raw_omitted": null,
      "children": [],
      "replay": null
    }
  ],
  "family": {
    "parent": null,
    "children": [],
    "children_total": 0
  }
}
? 0
```

## Test: typed refusals on conflicting or corrupted cursors

```console
$ METABROWSER_CACHE_DIR=$PWD/cache metab api '/api/plugin/agents/conversation?path=.claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111.jsonl&before=a&after=b' -C root
api: /api/plugin/agents/conversation?path=.claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111.jsonl&before=a&after=b
status: 400
{
  "error": "use either before or after",
  "code": "bad_param",
  "param": "before"
}
Error: /api/plugin/agents/conversation?path=.claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111.jsonl&before=a&after=b returned HTTP 400
? 1
```

```console
$ METABROWSER_CACHE_DIR=$PWD/cache metab api '/api/plugin/agents/conversation?path=.claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111.jsonl&after=not-a-valid-cursor' -C root
api: /api/plugin/agents/conversation?path=.claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111.jsonl&after=not-a-valid-cursor
status: 400
{
  "error": "Invalid conversation cursor",
  "code": "bad_param",
  "param": "after"
}
Error: /api/plugin/agents/conversation?path=.claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111.jsonl&after=not-a-valid-cursor returned HTTP 400
? 1
```
