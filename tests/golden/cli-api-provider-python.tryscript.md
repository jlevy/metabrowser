---
sandbox: true
path:
  - ../../.venv/bin
env:
  TERM: "dumb"
  TZ: "UTC"
  METABROWSER_PLUGINS_DIRS: ""
  METABROWSER_LOG_LEVEL: "WARNING"
  METABROWSER_INVENTORY_PROVIDER: "python"
  METABROWSER_CONFIG_DIR: "/tmp/metabrowser-provider-golden-never-created/config"
patterns:
  ROOT_ARG: '\[ROOT\]'
before: >-
  mkdir -p root &&
  printf 'one\n' > root/one.txt &&
  touch -t 202311142213.20 root/one.txt root &&
  mkdir -m 700 conf badconf caseconf &&
  printf 'config:\n  inventory_provider: python\n' > conf/config.yml &&
  printf 'config:\n  inventory_provider: nope\n' > badconf/config.yml &&
  printf 'config:\n  inventory_provider: Python\n' > caseconf/config.yml &&
  mkdir -m 700 brokenconf &&
  printf 'not: [yaml\n' > brokenconf/config.yml &&
  chmod 600 conf/config.yml badconf/config.yml caseconf/config.yml brokenconf/config.yml &&
  mkdir -m 755 sharedconf
---
# Golden tests: the Python provider names itself, and how it was chosen

Every other transcript matches the inventory provider’s name as `[PROVIDER]`, and where
it was chosen as `[..]`, so the goldens run against whichever provider
`METABROWSER_INVENTORY_PROVIDER` selects.
This one selects the Python provider itself and pins the name the inventory routes
report for it; each provider in the default install has a transcript like it.

The frontmatter selects it with the variable and names a configuration directory that
does not exist, so no `config.yml` is read unless a command names one: `conf` sets
`inventory_provider: python`, `badconf` sets a name no provider has, `caseconf` sets it
in capitals, `brokenconf` holds a file that is not YAML, and `sharedconf` is a directory
other users can read, which the owner-only check refuses.
Only the `config` mapping is read for the choice, so these files hold nothing else.
An empty variable counts as unset.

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
  "provider": "python",
  "contract": "inventory-provider-v1",
  "issues": []
}
? 0
```

## Test: index metadata names what was requested and where

`provider` is the name the provider reports for itself; `provider_requested` and
`provider_source` are the host’s, the provider this process was asked for and where that
was chosen: `flag`, `environment`, `config`, or `default`.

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
  "provider": "python",
  "provider_requested": "python",
  "provider_source": "environment",
  "contract": "inventory-provider-v1",
  "watch_mode": "[..]",
  "watch_state": "[..]",
  "watch_reason": "[..]",
  "issues": []
}
? 0
```

## Test: the flag beats the variable

```console
$ metab root --api /api/capabilities --inventory-provider python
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
    "provider": "python",
    "provider_requested": "python",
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

## Test: config.yml chooses when no flag or variable does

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
  "provider": "python",
  "provider_requested": "python",
  "provider_source": "config",
  "contract": "inventory-provider-v1",
  "watch_mode": "[..]",
  "watch_state": "[..]",
  "watch_reason": "[..]",
  "issues": []
}
? 0
```

## Test: the variable beats config.yml, and the flag beats both

The flag ignores case and surrounding space, as the variable does, and the request is
reported in the provider names’ case.

```console
$ METABROWSER_CONFIG_DIR=$PWD/conf metab root --api /api/capabilities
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
    "provider": "python",
    "provider_requested": "python",
    "provider_source": "environment",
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

```console
$ METABROWSER_CONFIG_DIR=$PWD/conf metab root --api /api/capabilities --inventory-provider PYTHON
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
    "provider": "python",
    "provider_requested": "python",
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

## Test: with nothing chosen, the default serves

```console
$ METABROWSER_INVENTORY_PROVIDER= metab root --api /api/capabilities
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
    "provider": "python",
    "provider_requested": "python",
    "provider_source": "default",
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

## Test: a name no provider has is refused, never replaced

A name from the variable or `config.yml` is one `Error:` line that names where it was
read, the value read there, and the names this build knows, with status 1; one given to
the flag is a usage error, with status 2. Nothing falls back to another provider.

```console
$ METABROWSER_INVENTORY_PROVIDER=nope metab root --api /api/index/meta 2>&1
Error: METABROWSER_INVENTORY_PROVIDER 'nope' is not an inventory provider this build knows; set it to python or fdu, or unset it
? 1
```

```console
$ METABROWSER_INVENTORY_PROVIDER= METABROWSER_CONFIG_DIR=$PWD/badconf metab root --api /api/index/meta 2>&1
Error: inventory_provider 'nope' in [CWD]/badconf/config.yml is not an inventory provider this build knows (python or fdu); fix inventory_provider there, or choose with --inventory-provider or METABROWSER_INVENTORY_PROVIDER, which are read first
? 1
```

The flag and the variable ignore case, so a name in capitals that works there is refused
only in `config.yml`, whose line says the file’s value is case-sensitive and how the
name is spelled.

```console
$ METABROWSER_INVENTORY_PROVIDER= METABROWSER_CONFIG_DIR=$PWD/caseconf metab root --api /api/index/meta 2>&1
Error: inventory_provider 'Python' in [CWD]/caseconf/config.yml is not an inventory provider this build knows: config.yml's value is case-sensitive, so spell it python there, or choose with --inventory-provider or METABROWSER_INVENTORY_PROVIDER, which are read first
? 1
```

```console
$ metab root --api /api/index/meta --inventory-provider nope 2>&1
Usage: metab [OPTIONS] [ROOT_ARG]
Try 'metab --help' for help.
╭─ Error ──────────────────────────────────────────────────────────────────────╮
│ Invalid value for --inventory-provider: 'nope' is not an inventory provider  │
│ this build knows; choose python or fdu                                       │
╰──────────────────────────────────────────────────────────────────────────────╯
? 2
```

## Test: a config.yml that cannot be read leaves the default, with one warning

Browsing read no `config.yml` before this setting, so a file that cannot be read does
not stop a folder from being browsed: the default serves, `provider_source` is
`default`, and one `Warning:` line names the problem and points at `metab --doctor`. A
name the file gives that no provider has is still refused, as above.

```console
$ METABROWSER_INVENTORY_PROVIDER= METABROWSER_CONFIG_DIR=$PWD/brokenconf metab root --api /api/capabilities 2>&1
Warning: [CWD]/brokenconf/config.yml is not YAML; until it is fixed, metab serves the default inventory provider, python. Run metab --doctor to check the setup.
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
    "provider": "python",
    "provider_requested": "python",
    "provider_source": "default",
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

```console
$ METABROWSER_INVENTORY_PROVIDER= METABROWSER_CONFIG_DIR=$PWD/sharedconf metab root --api /api/capabilities --format json 2>&1
Warning: The Metabrowser storage directory is accessible to other users (mode 0755). Run chmod 700 on it, or set the applicable override (METABROWSER_CACHE_DIR or METABROWSER_CONFIG_DIR) to a private directory you own. Until then, metab serves the default inventory provider, python. Run metab --doctor to check the setup.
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
    "provider": "python",
    "provider_requested": "python",
    "provider_source": "default",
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

## Test: the flag and the variable are read before config.yml

So either one still chooses while the file names no provider.

```console
$ METABROWSER_CONFIG_DIR=$PWD/badconf metab root --api /api/index/progress --format json
{
  "status": "done",
  "indexed_files": 1,
  "max_files": 500000,
  "truncated": false,
  "complete": true,
  "active": false,
  "provider": "python",
  "contract": "inventory-provider-v1",
  "issues": []
}
? 0
```

## Test: the flag applies only to a mode that opens an inventory

```console
$ metab --doctor --inventory-provider python 2>&1
Usage: metab [OPTIONS] [ROOT_ARG]
Try 'metab --help' for help.
╭─ Error ──────────────────────────────────────────────────────────────────────╮
│ --inventory-provider not valid with --doctor                                 │
╰──────────────────────────────────────────────────────────────────────────────╯
? 2
```
