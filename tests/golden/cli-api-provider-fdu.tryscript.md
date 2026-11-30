---
sandbox: true
path:
  - ../../.venv/bin
env:
  TERM: "dumb"
  TZ: "UTC"
  METABROWSER_PLUGINS_DIRS: ""
  METABROWSER_LOG_LEVEL: "WARNING"
  METABROWSER_INVENTORY_PROVIDER: "fdu"
  METABROWSER_CONFIG_DIR: "/tmp/metabrowser-provider-golden-never-created/config"
before: >-
  mkdir -p root &&
  printf 'one\n' > root/one.txt &&
  touch -t 202311142213.20 root/one.txt root &&
  mkdir -m 700 conf &&
  printf 'config:\n  inventory_provider: fdu\n' > conf/config.yml &&
  chmod 600 conf/config.yml
---
# Golden tests: the experimental fdu provider names itself, and how it was chosen

Every other transcript matches the inventory provider’s name as `[PROVIDER]`, so the
goldens run against whichever provider `METABROWSER_INVENTORY_PROVIDER` selects.
This one selects the experimental fdu provider and pins the name the inventory routes
report for it, and what `/api/capabilities` reports for a root it cannot observe.
The `fdu` extra installs that provider, so this transcript runs only where it is
installed: `make test-fdu` runs it, and `devtools/run_goldens.py` leaves it out
elsewhere and says so.
`cli-api-provider-python.tryscript.md` pins the refusals, which name every provider this
build knows.

The frontmatter selects fdu with the variable and names a configuration directory that
does not exist, so no `config.yml` is read unless a command names one: `conf` sets
`inventory_provider: fdu`.

## Test: index progress names the provider

```console
$ metab root --api /api/index/progress
api: /api/index/progress
status: 200
{
  "status": "done",
  "indexed_files": 1,
  "max_files": 500000,
  "truncated": false,
  "complete": true,
  "active": false,
  "provider": "fdu",
  "contract": "inventory-provider-v1",
  "issues": []
}
? 0
```

## Test: index metadata names what was requested and where

```console
$ metab root --api /api/index/meta
api: /api/index/meta
status: 200
{
  "status": "done",
  "indexed_files": 1,
  "indexed_dirs": 1,
  "max_files": 500000,
  "truncated": false,
  "complete": true,
  "oldest_mtime_ns": 1700000000000000000,
  "newest_mtime_ns": 1700000000000000000,
  "suffixes": [
    {
      "ext": ".txt",
      "count": 1
    }
  ],
  "provider": "fdu",
  "provider_requested": "fdu",
  "provider_source": "environment",
  "contract": "inventory-provider-v1",
  "watch_mode": "[..]",
  "watch_state": "[..]",
  "watch_reason": "[..]",
  "issues": []
}
? 0
```

## Test: the flag chooses it as the variable does

```console
$ METABROWSER_INVENTORY_PROVIDER=python metab root --api /api/capabilities --inventory-provider FDU
api: /api/capabilities
status: 200
{
  "backends": [
    {
      "prefix": ".",
      "mode": "[..]",
      "reason": "[..]",
      "state": "[..]"
    }
  ],
  "index": {
    "status": "done",
    "complete": true,
    "indexed_files": 1,
    "max_files": 500000,
    "truncated": false,
    "provider": "fdu",
    "provider_requested": "fdu",
    "provider_source": "flag",
    "contract": "inventory-provider-v1",
    "issues": []
  },
  "events": {
    "stream": "live",
    "reason": "[..]"
  },
  "capabilities": {
    "active_content": true,
    "mutations": false
  }
}
? 0
```

## Test: config.yml chooses it when no flag or variable does

```console
$ METABROWSER_INVENTORY_PROVIDER= METABROWSER_CONFIG_DIR=$PWD/conf metab root --api /api/index/meta
api: /api/index/meta
status: 200
{
  "status": "done",
  "indexed_files": 1,
  "indexed_dirs": 1,
  "max_files": 500000,
  "truncated": false,
  "complete": true,
  "oldest_mtime_ns": 1700000000000000000,
  "newest_mtime_ns": 1700000000000000000,
  "suffixes": [
    {
      "ext": ".txt",
      "count": 1
    }
  ],
  "provider": "fdu",
  "provider_requested": "fdu",
  "provider_source": "config",
  "contract": "inventory-provider-v1",
  "watch_mode": "[..]",
  "watch_state": "[..]",
  "watch_reason": "[..]",
  "issues": []
}
? 0
```

## Test: a root fdu cannot observe streams nothing

fdu has no polling observer, so a root asked to be polled is served unobserved: the
watcher reads `failed` with `polling-unavailable`, the index carries an
`observation_gap`, and `events.stream` is `off`, never `polling`, because nothing polls.
Every transcript elides the stream’s reason;
`test_a_root_fdu_cannot_observe_turns_the_event_stream_off` in
`tests/test_fdu_provider.py` pins it as `inventory-watch-failed`.

```console
$ WATCHFILES_FORCE_POLLING=1 metab root --api /api/capabilities
api: /api/capabilities
status: 200
{
  "backends": [
    {
      "prefix": ".",
      "mode": "none",
      "reason": "polling-unavailable",
      "state": "failed"
    }
  ],
  "index": {
    "status": "done",
    "complete": true,
    "indexed_files": 1,
    "max_files": 500000,
    "truncated": false,
    "provider": "fdu",
    "provider_requested": "fdu",
    "provider_source": "environment",
    "contract": "inventory-provider-v1",
    "issues": [
      {
        "code": "observation_gap",
        "detail": "native observation is not trusted here (env=WATCHFILES_FORCE_POLLING) and fdu has no polling observer; this root is not observed",
        "path": null,
        "transient": true
      }
    ]
  },
  "events": {
    "stream": "off",
    "reason": "[..]"
  },
  "capabilities": {
    "active_content": true,
    "mutations": false
  }
}
? 0
```

## Test: a text walk says it is the Python walker’s when the flag names fdu

`--walk`’s plain text report and `--stream` are the Python walker’s output whatever
engine is chosen (`mb-iyu7`); a walk whose `--inventory-provider` names fdu says so, and
JSON or YAML walk with fdu.

```console
$ metab root --walk --inventory-provider fdu
Warning: --walk prints its text report from the Python walker, not the fdu engine chosen from --inventory-provider; --format json or yaml walks with fdu.
walk: root
status: done
counts: files=1 dirs=1 symlinks=0
totals: total_files=1 total_size=4

entries:
  . [dir] files=1 size=4
  one.txt [file] size=4
? 0
```
