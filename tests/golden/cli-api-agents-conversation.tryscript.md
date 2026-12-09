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
  --project "$TRYSCRIPT_TEST_DIR/../.." python -m tests.agents_conversation_fixture root
  > fixture.log 2>&1
---
# Golden Tests for Conversation Sources

The indexed Codex window exposes an explicit spawn, including its original item.
The Claude rollout points to its source file and preserves source byte offsets.
The output projects out opaque cursors and the rollout’s filesystem generation.

## Test: Recorded Message Representations Preserve Their Sources

Codex can record one message twice with the same item ID and different timestamps.
Show its prose once, keep both source objects, retain inter-agent text, and distinguish
readable reasoning from an opaque record.

```console
$ METABROWSER_CACHE_DIR=$PWD/cache metab root --api '/api/plugin/agents/conversation?sync=1&now=1800000000&path=.codex/sessions/2026/11/18/rollout-2026-11-18T04-00-00-00000000-0000-4000-8000-000000000008.jsonl&limit=6' --format json > codex-message-source.json
```

```console
$ jq '[.rows[] | {kind, role, message_id, title, text, raw}]' codex-message-source.json
[
  {
    "kind": "text",
    "role": "assistant",
    "message_id": "reply-1",
    "title": null,
    "text": "A recorded reply",
    "raw": {
      "type": "event_msg",
      "timestamp": "2026-01-01T00:00:01.001Z",
      "payload": {
        "type": "item_completed",
        "item": {
          "type": "AgentMessage",
          "id": "reply-1",
          "content": [
            {
              "type": "text",
              "text": "A recorded reply"
            }
          ]
        }
      }
    }
  },
  {
    "kind": "context",
    "role": null,
    "message_id": "reply-1",
    "title": "Additional message source",
    "text": null,
    "raw": {
      "type": "response_item",
      "timestamp": "2026-01-01T00:00:01.192Z",
      "payload": {
        "type": "message",
        "id": "reply-1",
        "role": "assistant",
        "content": [
          {
            "type": "output_text",
            "text": "A recorded reply"
          }
        ]
      }
    }
  },
  {
    "kind": "agent-message",
    "role": null,
    "message_id": null,
    "title": "Agent message",
    "text": "The child finished its review",
    "raw": {
      "type": "response_item",
      "payload": {
        "type": "agent_message",
        "author": "reviewer",
        "recipient": "parent",
        "content": [
          {
            "type": "text",
            "text": "The child finished its review"
          },
          {
            "type": "reasoning",
            "encrypted_content": "opaque"
          }
        ]
      }
    }
  },
  {
    "kind": "thinking",
    "role": null,
    "message_id": null,
    "title": "Reasoning (no readable content)",
    "text": null,
    "raw": {
      "type": "response_item",
      "payload": {
        "type": "reasoning",
        "summary": [],
        "encrypted_content": "opaque"
      }
    }
  },
  {
    "kind": "thinking",
    "role": null,
    "message_id": null,
    "title": "Reasoning summary",
    "text": "A readable summary",
    "raw": {
      "type": "response_item",
      "payload": {
        "type": "reasoning",
        "summary": [
          {
            "type": "summary_text",
            "text": "A readable summary"
          }
        ]
      }
    }
  },
  {
    "kind": "thinking",
    "role": null,
    "message_id": null,
    "title": "Reasoning",
    "text": "Recorded thinking",
    "raw": {
      "type": "event_msg",
      "payload": {
        "type": "item_completed",
        "item": {
          "type": "Reasoning",
          "summary_text": [],
          "raw_content": [
            "Recorded thinking"
          ]
        }
      }
    }
  }
]
? 0
```

## Test: indexed parent window includes the spawn

```console
$ METABROWSER_CACHE_DIR=$PWD/cache metab root --api '/api/plugin/agents/conversation?sync=1&now=1800000000&agent=codex&home=.codex&id=00000000-0000-4000-8000-000000000001&limit=4' --format json > codex-conversation.json
```

```console
$ jq '{source:.source.kind, older:(.before != null), follow:(.after != null), spawn:[.rows[] | select(.children | length > 0) | {kind, locator, raw, children:[.children[] | {session_id,home,unavailable_reason}]}]}' codex-conversation.json
{
  "source": "indexed",
  "older": true,
  "follow": true,
  "spawn": [
    {
      "kind": "tool-result",
      "locator": {
        "source": "indexed",
        "path": ".codex/thread_history_1.sqlite",
        "ordinal": 10,
        "offset": null
      },
      "raw": {
        "type": "collabAgentToolCall",
        "tool": "spawn_agent",
        "receiverThreadIds": [
          "00000000-0000-4000-8000-000000000002"
        ]
      },
      "children": [
        {
          "session_id": "00000000-0000-4000-8000-000000000002",
          "home": ".codex",
          "unavailable_reason": null
        }
      ]
    }
  ]
}
? 0
```

## Test: rollout tool result points to its verified child

```console
$ METABROWSER_CACHE_DIR=$PWD/cache metab root --api '/api/plugin/agents/conversation?sync=1&now=1800000000&path=.claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111.jsonl&limit=4' --format json > claude-conversation.json
```

```console
$ jq '{source:.source.kind, path:.source.watch_path, spawn:[.rows[] | select(.children | length > 0) | {kind, locator, children:[.children[] | {session_id,home,unavailable_reason}]}]}' claude-conversation.json
{
  "source": "rollout",
  "path": ".claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111.jsonl",
  "spawn": [
    {
      "kind": "tool-result",
      "locator": {
        "source": "rollout",
        "path": ".claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111.jsonl",
        "ordinal": null,
        "offset": 3346
      },
      "children": [
        {
          "session_id": "agent-aaa",
          "home": ".claude",
          "unavailable_reason": null
        }
      ]
    }
  ]
}
? 0
```

## Test: Retain Each Source for a Paired Tool Call

A command’s invocation and result can appear in separate windows.
Both carry the provider-backed call identity.
Each row retains its own source.

```console
$ TARGET=.codex/sessions/2026/11/18/rollout-2026-11-18T04-00-00-00000000-0000-4000-8000-000000000008.jsonl && printf '%s\n' '{"type":"event_msg","payload":{"type":"exec_command_begin","call_id":"demo-count","command":["wc","demo.txt"],"cwd":"/fixture"}}' '{"type":"event_msg","payload":{"type":"exec_command_end","call_id":"demo-count","status":"completed","exit_code":0,"duration":{"secs":0,"nanos":10000000},"aggregated_output":"1 demo.txt"}}' >> "root/$TARGET" && METABROWSER_CACHE_DIR=$PWD/cache metab root --api "/api/plugin/agents/conversation?sync=1&now=1800000000&path=$TARGET&limit=2" --format json > tool-activity.json
? 0
```

```console
$ jq -c '.rows[] | {kind,tool_activity,source_type:.raw.payload.type}' tool-activity.json
{"kind":"tool-call","tool_activity":{"id":"codex:exec:demo-count","phase":"call","command":"wc demo.txt","cwd":"/fixture"},"source_type":"exec_command_begin"}
{"kind":"tool-result","tool_activity":{"id":"codex:exec:demo-count","phase":"result","status":"completed","exit_code":0,"duration_ms":10,"output":"1 demo.txt"},"source_type":"exec_command_end"}
? 0
```

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
