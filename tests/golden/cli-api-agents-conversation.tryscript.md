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
