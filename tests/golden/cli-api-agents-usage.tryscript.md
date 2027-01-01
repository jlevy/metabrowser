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
# Golden tests: `/api/plugin/agents/usage` across all four providers

Pins the built-in WAL-ledger-backed metering route across Claude Code, Codex (including
compressed `.jsonl.zst` rollouts), Antigravity (inclusive input conservation), and
Gemini CLI single-document chats, plus live bucket selection and parameter refusals.

## Test: 24h rollup across all four providers and compressed archives

```console
$ METABROWSER_CACHE_DIR=$PWD/cache metab api '/api/plugin/agents/usage?range=24h&sync=1&now=1800000000' -C root
api: /api/plugin/agents/usage?range=24h&sync=1&now=1800000000
status: 200
{
  "folder": "",
  "range": "24h",
  "now": 1800000000.0,
  "start": 1799913600.0,
  "bucket_seconds": 1800,
  "totals": {
    "responses": 13,
    "input": 882,
    "output": 252,
    "details": {
      "cached_input": {
        "tokens": 94,
        "reported": 4
      },
      "cache_write_input": {
        "tokens": 0,
        "reported": 0
      },
      "reasoning_output": {
        "tokens": 0,
        "reported": 0
      }
    }
  },
  "groups": [
    {
      "agent": "antigravity",
      "model": null,
      "responses": 1,
      "input": 50,
      "output": 10,
      "details": {
        "cached_input": {
          "tokens": 0,
          "reported": 0
        },
        "cache_write_input": {
          "tokens": 0,
          "reported": 0
        },
        "reasoning_output": {
          "tokens": 0,
          "reported": 0
        }
      }
    },
    {
      "agent": "antigravity",
      "model": "gemini-test-flash",
      "responses": 1,
      "input": 40,
      "output": 12,
      "details": {
        "cached_input": {
          "tokens": 0,
          "reported": 0
        },
        "cache_write_input": {
          "tokens": 0,
          "reported": 0
        },
        "reasoning_output": {
          "tokens": 0,
          "reported": 0
        }
      }
    },
    {
      "agent": "antigravity",
      "model": "gemini-test-pro",
      "responses": 2,
      "input": 360,
      "output": 65,
      "details": {
        "cached_input": {
          "tokens": 60,
          "reported": 1
        },
        "cache_write_input": {
          "tokens": 0,
          "reported": 0
        },
        "reasoning_output": {
          "tokens": 0,
          "reported": 0
        }
      }
    },
    {
      "agent": "claude",
      "model": "claude-sub-1",
      "responses": 1,
      "input": 3,
      "output": 2,
      "details": {
        "cached_input": {
          "tokens": 0,
          "reported": 0
        },
        "cache_write_input": {
          "tokens": 0,
          "reported": 0
        },
        "reasoning_output": {
          "tokens": 0,
          "reported": 0
        }
      }
    },
    {
      "agent": "claude",
      "model": "claude-test-1",
      "responses": 2,
      "input": 29,
      "output": 12,
      "details": {
        "cached_input": {
          "tokens": 4,
          "reported": 1
        },
        "cache_write_input": {
          "tokens": 0,
          "reported": 0
        },
        "reasoning_output": {
          "tokens": 0,
          "reported": 0
        }
      }
    },
    {
      "agent": "claude",
      "model": "claude-test-2",
      "responses": 1,
      "input": 20,
      "output": 8,
      "details": {
        "cached_input": {
          "tokens": 0,
          "reported": 0
        },
        "cache_write_input": {
          "tokens": 0,
          "reported": 0
        },
        "reasoning_output": {
          "tokens": 0,
          "reported": 0
        }
      }
    },
    {
      "agent": "codex",
      "model": "gpt-test-1",
      "responses": 2,
      "input": 160,
      "output": 65,
      "details": {
        "cached_input": {
          "tokens": 20,
          "reported": 1
        },
        "cache_write_input": {
          "tokens": 0,
          "reported": 0
        },
        "reasoning_output": {
          "tokens": 0,
          "reported": 0
        }
      }
    },
    {
      "agent": "codex",
      "model": "gpt-test-2",
      "responses": 2,
      "input": 130,
      "output": 48,
      "details": {
        "cached_input": {
          "tokens": 0,
          "reported": 0
        },
        "cache_write_input": {
          "tokens": 0,
          "reported": 0
        },
        "reasoning_output": {
          "tokens": 0,
          "reported": 0
        }
      }
    },
    {
      "agent": "gemini",
      "model": "gemini-cli-2.5",
      "responses": 1,
      "input": 90,
      "output": 30,
      "details": {
        "cached_input": {
          "tokens": 10,
          "reported": 1
        },
        "cache_write_input": {
          "tokens": 0,
          "reported": 0
        },
        "reasoning_output": {
          "tokens": 0,
          "reported": 0
        }
      }
    }
  ],
  "buckets": [
    {
      "start": 1799913600,
      "responses": 13,
      "input": 882,
      "output": 252,
      "details": {
        "cached_input": {
          "tokens": 94,
          "reported": 4
        },
        "cache_write_input": {
          "tokens": 0,
          "reported": 0
        },
        "reasoning_output": {
          "tokens": 0,
          "reported": 0
        }
      },
      "groups": [
        {
          "agent": "antigravity",
          "model": null,
          "responses": 1,
          "input": 50,
          "output": 10,
          "details": {
            "cached_input": {
              "tokens": 0,
              "reported": 0
            },
            "cache_write_input": {
              "tokens": 0,
              "reported": 0
            },
            "reasoning_output": {
              "tokens": 0,
              "reported": 0
            }
          }
        },
        {
          "agent": "antigravity",
          "model": "gemini-test-flash",
          "responses": 1,
          "input": 40,
          "output": 12,
          "details": {
            "cached_input": {
              "tokens": 0,
              "reported": 0
            },
            "cache_write_input": {
              "tokens": 0,
              "reported": 0
            },
            "reasoning_output": {
              "tokens": 0,
              "reported": 0
            }
          }
        },
        {
          "agent": "antigravity",
          "model": "gemini-test-pro",
          "responses": 2,
          "input": 360,
          "output": 65,
          "details": {
            "cached_input": {
              "tokens": 60,
              "reported": 1
            },
            "cache_write_input": {
              "tokens": 0,
              "reported": 0
            },
            "reasoning_output": {
              "tokens": 0,
              "reported": 0
            }
          }
        },
        {
          "agent": "claude",
          "model": "claude-sub-1",
          "responses": 1,
          "input": 3,
          "output": 2,
          "details": {
            "cached_input": {
              "tokens": 0,
              "reported": 0
            },
            "cache_write_input": {
              "tokens": 0,
              "reported": 0
            },
            "reasoning_output": {
              "tokens": 0,
              "reported": 0
            }
          }
        },
        {
          "agent": "claude",
          "model": "claude-test-1",
          "responses": 2,
          "input": 29,
          "output": 12,
          "details": {
            "cached_input": {
              "tokens": 4,
              "reported": 1
            },
            "cache_write_input": {
              "tokens": 0,
              "reported": 0
            },
            "reasoning_output": {
              "tokens": 0,
              "reported": 0
            }
          }
        },
        {
          "agent": "claude",
          "model": "claude-test-2",
          "responses": 1,
          "input": 20,
          "output": 8,
          "details": {
            "cached_input": {
              "tokens": 0,
              "reported": 0
            },
            "cache_write_input": {
              "tokens": 0,
              "reported": 0
            },
            "reasoning_output": {
              "tokens": 0,
              "reported": 0
            }
          }
        },
        {
          "agent": "codex",
          "model": "gpt-test-1",
          "responses": 2,
          "input": 160,
          "output": 65,
          "details": {
            "cached_input": {
              "tokens": 20,
              "reported": 1
            },
            "cache_write_input": {
              "tokens": 0,
              "reported": 0
            },
            "reasoning_output": {
              "tokens": 0,
              "reported": 0
            }
          }
        },
        {
          "agent": "codex",
          "model": "gpt-test-2",
          "responses": 2,
          "input": 130,
          "output": 48,
          "details": {
            "cached_input": {
              "tokens": 0,
              "reported": 0
            },
            "cache_write_input": {
              "tokens": 0,
              "reported": 0
            },
            "reasoning_output": {
              "tokens": 0,
              "reported": 0
            }
          }
        },
        {
          "agent": "gemini",
          "model": "gemini-cli-2.5",
          "responses": 1,
          "input": 90,
          "output": 30,
          "details": {
            "cached_input": {
              "tokens": 10,
              "reported": 1
            },
            "cache_write_input": {
              "tokens": 0,
              "reported": 0
            },
            "reasoning_output": {
              "tokens": 0,
              "reported": 0
            }
          }
        }
      ],
      "segments": [],
      "segments_omitted": 0
    }
  ],
  "latest": {
    "at": 1799914120.0,
    "agent": "gemini",
    "model": "gemini-cli-2.5",
    "input": 90,
    "output": 30,
    "cached_input": 10,
    "cache_write_input": null,
    "reasoning_output": null
  },
  "rate_limits": [],
  "oldest_response_at": 1799913609.0,
  "revised_responses": 0,
  "coverage": {
    "partial": true,
    "notes": [
      "Some cataloged sessions have no local metering source.",
      "Some metering records lack a readable response identity or token counts."
    ],
    "sampled_files": 15,
    "sources": [
      ".claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111.jsonl",
      ".claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111/subagents/agent-aaa.jsonl",
      ".claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111/subagents/agent-bbb.jsonl",
      ".claude/projects/-work-alpha/22222222-2222-4222-8222-222222222222.jsonl",
      ".claude/projects/-work-alpha/33333333-3333-4333-8333-333333333333.jsonl.zst",
      ".codex/sessions/2026/11/18/rollout-2026-11-18T00-00-00-00000000-0000-4000-8000-000000000001.jsonl.zst",
      ".codex/sessions/2026/11/18/rollout-2026-11-18T01-00-00-00000000-0000-4000-8000-000000000003.jsonl.zst",
      ".codex/sessions/2026/11/18/rollout-2026-11-18T02-00-00-00000000-0000-4000-8000-000000000004.jsonl.zst",
      ".codex/sessions/2026/11/18/rollout-2026-11-18T03-00-00-00000000-0000-4000-8000-000000000004_00000000-0000-4000-8000-0000000000a4.jsonl.zst",
      ".codex/sessions/2026/11/18/rollout-2026-11-18T04-00-00-00000000-0000-4000-8000-000000000008.jsonl",
      ".gemini/antigravity/brain/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1/.system_generated/logs/transcript_full.jsonl",
      ".gemini/antigravity/brain/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa2/.system_generated/logs/transcript_full.jsonl",
      ".gemini/antigravity/brain/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa3/.system_generated/logs/transcript.jsonl",
      ".gemini/tmp/proj-zeta/chats/session-2026-11-18T10-00-gemini1.json",
      ".gemini/tmp/proj-zeta/chats/session-2026-11-18T11-00-gemini2.json"
    ],
    "pending_homes": 0,
    "empty_codex_catalogs": 0,
    "discovery_errors": 0,
    "limited_homes": 0,
    "unavailable_sessions": 3,
    "unsupported_files": 0,
    "unsampled_files": 0,
    "unavailable_files": 0,
    "partial_files": 0,
    "legacy_files": 0,
    "invalid_records": 1,
    "history_state": "ready",
    "history_cache": "disk",
    "index_full": 0,
    "history_files_done": 15,
    "history_files_total": 15,
    "oldest_response_at": 1799913609.0,
    "large_archives": 0,
    "sources_omitted": 0,
    "engines": {
      "usage": "builtin",
      "pricing": null
    }
  }
}
? 0
```

## Test: All-time rollup includes earlier resumed records with dynamic bucketing

```console
$ METABROWSER_CACHE_DIR=$PWD/cache metab api '/api/plugin/agents/usage?range=all&sync=1&now=1800000000' -C root
api: /api/plugin/agents/usage?range=all&sync=1&now=1800000000
status: 200
{
  "folder": "",
  "range": "all",
  "now": 1800000000.0,
  "start": 1799912609.0,
  "bucket_seconds": 3600,
  "totals": {
    "responses": 14,
    "input": 883,
    "output": 253,
    "details": {
      "cached_input": {
        "tokens": 94,
        "reported": 4
      },
      "cache_write_input": {
        "tokens": 0,
        "reported": 0
      },
      "reasoning_output": {
        "tokens": 0,
        "reported": 0
      }
    }
  },
  "groups": [
    {
      "agent": "antigravity",
      "model": null,
      "responses": 1,
      "input": 50,
      "output": 10,
      "details": {
        "cached_input": {
          "tokens": 0,
          "reported": 0
        },
        "cache_write_input": {
          "tokens": 0,
          "reported": 0
        },
        "reasoning_output": {
          "tokens": 0,
          "reported": 0
        }
      }
    },
    {
      "agent": "antigravity",
      "model": "gemini-test-flash",
      "responses": 1,
      "input": 40,
      "output": 12,
      "details": {
        "cached_input": {
          "tokens": 0,
          "reported": 0
        },
        "cache_write_input": {
          "tokens": 0,
          "reported": 0
        },
        "reasoning_output": {
          "tokens": 0,
          "reported": 0
        }
      }
    },
    {
      "agent": "antigravity",
      "model": "gemini-test-pro",
      "responses": 2,
      "input": 360,
      "output": 65,
      "details": {
        "cached_input": {
          "tokens": 60,
          "reported": 1
        },
        "cache_write_input": {
          "tokens": 0,
          "reported": 0
        },
        "reasoning_output": {
          "tokens": 0,
          "reported": 0
        }
      }
    },
    {
      "agent": "claude",
      "model": "claude-old",
      "responses": 1,
      "input": 1,
      "output": 1,
      "details": {
        "cached_input": {
          "tokens": 0,
          "reported": 0
        },
        "cache_write_input": {
          "tokens": 0,
          "reported": 0
        },
        "reasoning_output": {
          "tokens": 0,
          "reported": 0
        }
      }
    },
    {
      "agent": "claude",
      "model": "claude-sub-1",
      "responses": 1,
      "input": 3,
      "output": 2,
      "details": {
        "cached_input": {
          "tokens": 0,
          "reported": 0
        },
        "cache_write_input": {
          "tokens": 0,
          "reported": 0
        },
        "reasoning_output": {
          "tokens": 0,
          "reported": 0
        }
      }
    },
    {
      "agent": "claude",
      "model": "claude-test-1",
      "responses": 2,
      "input": 29,
      "output": 12,
      "details": {
        "cached_input": {
          "tokens": 4,
          "reported": 1
        },
        "cache_write_input": {
          "tokens": 0,
          "reported": 0
        },
        "reasoning_output": {
          "tokens": 0,
          "reported": 0
        }
      }
    },
    {
      "agent": "claude",
      "model": "claude-test-2",
      "responses": 1,
      "input": 20,
      "output": 8,
      "details": {
        "cached_input": {
          "tokens": 0,
          "reported": 0
        },
        "cache_write_input": {
          "tokens": 0,
          "reported": 0
        },
        "reasoning_output": {
          "tokens": 0,
          "reported": 0
        }
      }
    },
    {
      "agent": "codex",
      "model": "gpt-test-1",
      "responses": 2,
      "input": 160,
      "output": 65,
      "details": {
        "cached_input": {
          "tokens": 20,
          "reported": 1
        },
        "cache_write_input": {
          "tokens": 0,
          "reported": 0
        },
        "reasoning_output": {
          "tokens": 0,
          "reported": 0
        }
      }
    },
    {
      "agent": "codex",
      "model": "gpt-test-2",
      "responses": 2,
      "input": 130,
      "output": 48,
      "details": {
        "cached_input": {
          "tokens": 0,
          "reported": 0
        },
        "cache_write_input": {
          "tokens": 0,
          "reported": 0
        },
        "reasoning_output": {
          "tokens": 0,
          "reported": 0
        }
      }
    },
    {
      "agent": "gemini",
      "model": "gemini-cli-2.5",
      "responses": 1,
      "input": 90,
      "output": 30,
      "details": {
        "cached_input": {
          "tokens": 10,
          "reported": 1
        },
        "cache_write_input": {
          "tokens": 0,
          "reported": 0
        },
        "reasoning_output": {
          "tokens": 0,
          "reported": 0
        }
      }
    }
  ],
  "buckets": [
    {
      "start": 1799910000,
      "responses": 1,
      "input": 1,
      "output": 1,
      "details": {
        "cached_input": {
          "tokens": 0,
          "reported": 0
        },
        "cache_write_input": {
          "tokens": 0,
          "reported": 0
        },
        "reasoning_output": {
          "tokens": 0,
          "reported": 0
        }
      },
      "groups": [
        {
          "agent": "claude",
          "model": "claude-old",
          "responses": 1,
          "input": 1,
          "output": 1,
          "details": {
            "cached_input": {
              "tokens": 0,
              "reported": 0
            },
            "cache_write_input": {
              "tokens": 0,
              "reported": 0
            },
            "reasoning_output": {
              "tokens": 0,
              "reported": 0
            }
          }
        }
      ],
      "segments": [],
      "segments_omitted": 0
    },
    {
      "start": 1799913600,
      "responses": 13,
      "input": 882,
      "output": 252,
      "details": {
        "cached_input": {
          "tokens": 94,
          "reported": 4
        },
        "cache_write_input": {
          "tokens": 0,
          "reported": 0
        },
        "reasoning_output": {
          "tokens": 0,
          "reported": 0
        }
      },
      "groups": [
        {
          "agent": "antigravity",
          "model": null,
          "responses": 1,
          "input": 50,
          "output": 10,
          "details": {
            "cached_input": {
              "tokens": 0,
              "reported": 0
            },
            "cache_write_input": {
              "tokens": 0,
              "reported": 0
            },
            "reasoning_output": {
              "tokens": 0,
              "reported": 0
            }
          }
        },
        {
          "agent": "antigravity",
          "model": "gemini-test-flash",
          "responses": 1,
          "input": 40,
          "output": 12,
          "details": {
            "cached_input": {
              "tokens": 0,
              "reported": 0
            },
            "cache_write_input": {
              "tokens": 0,
              "reported": 0
            },
            "reasoning_output": {
              "tokens": 0,
              "reported": 0
            }
          }
        },
        {
          "agent": "antigravity",
          "model": "gemini-test-pro",
          "responses": 2,
          "input": 360,
          "output": 65,
          "details": {
            "cached_input": {
              "tokens": 60,
              "reported": 1
            },
            "cache_write_input": {
              "tokens": 0,
              "reported": 0
            },
            "reasoning_output": {
              "tokens": 0,
              "reported": 0
            }
          }
        },
        {
          "agent": "claude",
          "model": "claude-sub-1",
          "responses": 1,
          "input": 3,
          "output": 2,
          "details": {
            "cached_input": {
              "tokens": 0,
              "reported": 0
            },
            "cache_write_input": {
              "tokens": 0,
              "reported": 0
            },
            "reasoning_output": {
              "tokens": 0,
              "reported": 0
            }
          }
        },
        {
          "agent": "claude",
          "model": "claude-test-1",
          "responses": 2,
          "input": 29,
          "output": 12,
          "details": {
            "cached_input": {
              "tokens": 4,
              "reported": 1
            },
            "cache_write_input": {
              "tokens": 0,
              "reported": 0
            },
            "reasoning_output": {
              "tokens": 0,
              "reported": 0
            }
          }
        },
        {
          "agent": "claude",
          "model": "claude-test-2",
          "responses": 1,
          "input": 20,
          "output": 8,
          "details": {
            "cached_input": {
              "tokens": 0,
              "reported": 0
            },
            "cache_write_input": {
              "tokens": 0,
              "reported": 0
            },
            "reasoning_output": {
              "tokens": 0,
              "reported": 0
            }
          }
        },
        {
          "agent": "codex",
          "model": "gpt-test-1",
          "responses": 2,
          "input": 160,
          "output": 65,
          "details": {
            "cached_input": {
              "tokens": 20,
              "reported": 1
            },
            "cache_write_input": {
              "tokens": 0,
              "reported": 0
            },
            "reasoning_output": {
              "tokens": 0,
              "reported": 0
            }
          }
        },
        {
          "agent": "codex",
          "model": "gpt-test-2",
          "responses": 2,
          "input": 130,
          "output": 48,
          "details": {
            "cached_input": {
              "tokens": 0,
              "reported": 0
            },
            "cache_write_input": {
              "tokens": 0,
              "reported": 0
            },
            "reasoning_output": {
              "tokens": 0,
              "reported": 0
            }
          }
        },
        {
          "agent": "gemini",
          "model": "gemini-cli-2.5",
          "responses": 1,
          "input": 90,
          "output": 30,
          "details": {
            "cached_input": {
              "tokens": 10,
              "reported": 1
            },
            "cache_write_input": {
              "tokens": 0,
              "reported": 0
            },
            "reasoning_output": {
              "tokens": 0,
              "reported": 0
            }
          }
        }
      ],
      "segments": [],
      "segments_omitted": 0
    }
  ],
  "latest": {
    "at": 1799914120.0,
    "agent": "gemini",
    "model": "gemini-cli-2.5",
    "input": 90,
    "output": 30,
    "cached_input": 10,
    "cache_write_input": null,
    "reasoning_output": null
  },
  "rate_limits": [],
  "oldest_response_at": 1799912610.0,
  "revised_responses": 0,
  "coverage": {
    "partial": true,
    "notes": [
      "Some cataloged sessions have no local metering source.",
      "Some metering records lack a readable response identity or token counts."
    ],
    "sampled_files": 15,
    "sources": [
      ".claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111.jsonl",
      ".claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111/subagents/agent-aaa.jsonl",
      ".claude/projects/-work-alpha/11111111-1111-4111-8111-111111111111/subagents/agent-bbb.jsonl",
      ".claude/projects/-work-alpha/22222222-2222-4222-8222-222222222222.jsonl",
      ".claude/projects/-work-alpha/33333333-3333-4333-8333-333333333333.jsonl.zst",
      ".codex/sessions/2026/11/18/rollout-2026-11-18T00-00-00-00000000-0000-4000-8000-000000000001.jsonl.zst",
      ".codex/sessions/2026/11/18/rollout-2026-11-18T01-00-00-00000000-0000-4000-8000-000000000003.jsonl.zst",
      ".codex/sessions/2026/11/18/rollout-2026-11-18T02-00-00-00000000-0000-4000-8000-000000000004.jsonl.zst",
      ".codex/sessions/2026/11/18/rollout-2026-11-18T03-00-00-00000000-0000-4000-8000-000000000004_00000000-0000-4000-8000-0000000000a4.jsonl.zst",
      ".codex/sessions/2026/11/18/rollout-2026-11-18T04-00-00-00000000-0000-4000-8000-000000000008.jsonl",
      ".gemini/antigravity/brain/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1/.system_generated/logs/transcript_full.jsonl",
      ".gemini/antigravity/brain/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa2/.system_generated/logs/transcript_full.jsonl",
      ".gemini/antigravity/brain/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa3/.system_generated/logs/transcript.jsonl",
      ".gemini/tmp/proj-zeta/chats/session-2026-11-18T10-00-gemini1.json",
      ".gemini/tmp/proj-zeta/chats/session-2026-11-18T11-00-gemini2.json"
    ],
    "pending_homes": 0,
    "empty_codex_catalogs": 0,
    "discovery_errors": 0,
    "limited_homes": 0,
    "unavailable_sessions": 4,
    "unsupported_files": 0,
    "unsampled_files": 0,
    "unavailable_files": 0,
    "partial_files": 0,
    "legacy_files": 0,
    "invalid_records": 1,
    "history_state": "ready",
    "history_cache": "disk",
    "index_full": 0,
    "history_files_done": 15,
    "history_files_total": 15,
    "oldest_response_at": 1799912610.0,
    "large_archives": 0,
    "sources_omitted": 0,
    "engines": {
      "usage": "builtin",
      "pricing": null
    }
  }
}
? 0
```

## Test: Live range with explicit 30s bucket

```console
$ METABROWSER_CACHE_DIR=$PWD/cache metab api '/api/plugin/agents/usage?range=live&bucket=30s&now=1800000000' -C root
api: /api/plugin/agents/usage?range=live&bucket=30s&now=1800000000
status: 200
{
  "folder": "",
  "range": "live",
  "now": 1800000000.0,
  "start": 1799999280.0,
  "bucket_seconds": 30,
  "totals": {
    "responses": 0,
    "input": 0,
    "output": 0,
    "details": {
      "cached_input": {
        "tokens": 0,
        "reported": 0
      },
      "cache_write_input": {
        "tokens": 0,
        "reported": 0
      },
      "reasoning_output": {
        "tokens": 0,
        "reported": 0
      }
    }
  },
  "groups": [],
  "buckets": [],
  "latest": null,
  "recent": [],
  "rate_limits": [],
  "oldest_response_at": null,
  "revised_responses": 0,
  "coverage": {
    "partial": true,
    "notes": [
      "Session discovery is in progress.",
      "Some cataloged sessions have no local metering source.",
      "Compressed and non-JSONL sources are outside this live sample.",
      "Some metering records lack a readable response identity or token counts."
    ],
    "sampled_files": 1,
    "sources": [
      ".codex/sessions/2026/11/18/rollout-2026-11-18T04-00-00-00000000-0000-4000-8000-000000000008.jsonl"
    ],
    "pending_homes": 4,
    "empty_codex_catalogs": 0,
    "discovery_errors": 0,
    "limited_homes": 0,
    "unavailable_sessions": 4,
    "unsupported_files": 4,
    "unsampled_files": 0,
    "unavailable_files": 0,
    "partial_files": 0,
    "legacy_files": 0,
    "invalid_records": 1
  }
}
? 0
```

## Test: Refusals reject invalid range, bucket on non-live range, and non-finite clock

```console
$ METABROWSER_CACHE_DIR=$PWD/cache metab api '/api/plugin/agents/usage?range=5m&bucket=10s' -C root
api: /api/plugin/agents/usage?range=5m&bucket=10s
status: 400
{
  "error": "bucket applies to the live range",
  "code": "bad_param",
  "param": "bucket"
}
Error: /api/plugin/agents/usage?range=5m&bucket=10s returned HTTP 400
? 1
```

```console
$ METABROWSER_CACHE_DIR=$PWD/cache metab api '/api/plugin/agents/usage?range=live&now=nan' -C root
api: /api/plugin/agents/usage?range=live&now=nan
status: 400
{
  "error": "now must be finite",
  "code": "bad_param",
  "param": "now"
}
Error: /api/plugin/agents/usage?range=live&now=nan returned HTTP 400
? 1
```
