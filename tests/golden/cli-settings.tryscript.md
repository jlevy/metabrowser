---
sandbox: true
path:
  - ../../.venv/bin
env:
  TERM: "dumb"
  TZ: "UTC"
  METABROWSER_PLUGINS_DIRS: ""
  METABROWSER_LOG_LEVEL: "WARNING"
---
# Golden Tests: Global Settings

The operator setting starts with a code default, and only a deliberate change writes an
override. These commands run in separate processes against one private config.
`tests/test_user_settings.py` covers preserved fields and comments, waiting writers,
failed publication, hand-edit repair, and folder/Git consumer budgets.

## Default Without a File

```console
$ METABROWSER_CONFIG_DIR=$PWD/operator-config metab config show
Configuration: [CWD]/operator-config/config.yml
inventory_max_files = 1000000 (default)
  Maximum files indexed per root. Higher limits use more memory and discovery time.
  New folder inventories, Git revision sources, and walks; restart existing servers.
open_in = auto (default)
  Where `metab open` opens a target: auto (app then browser), app, or browser.
  Every `metab open` invocation unless overridden by --open-in or METABROWSER_OPEN_IN.
present_browser = true (default)
  Allow `metab open` to start a detached browser server when not using the app.
  Read from config.yml alone by `metab open`; no flag or env var overrides false.
? 0
```

```console
$ METABROWSER_CONFIG_DIR=$PWD/operator-config metab config show --json
{
  "config_file": "[CWD]/operator-config/config.yml",
  "settings": [
    {
      "name": "inventory_max_files",
      "value": 1000000,
      "default": 1000000,
      "source": "default",
      "type": "integer",
      "help": "Maximum files indexed per root. Higher limits use more memory and discovery time.",
      "applies": "New folder inventories, Git revision sources, and walks; restart existing servers.",
      "minimum": 1,
      "maximum": 9007199254740991
    },
    {
      "name": "open_in",
      "value": "auto",
      "default": "auto",
      "source": "default",
      "type": "choice",
      "help": "Where `metab open` opens a target: auto (app then browser), app, or browser.",
      "applies": "Every `metab open` invocation unless overridden by --open-in or METABROWSER_OPEN_IN.",
      "choices": [
        "auto",
        "app",
        "browser"
      ]
    },
    {
      "name": "present_browser",
      "value": true,
      "default": true,
      "source": "default",
      "type": "boolean",
      "help": "Allow `metab open` to start a detached browser server when not using the app.",
      "applies": "Read from config.yml alone by `metab open`; no flag or env var overrides false."
    }
  ]
}
? 0
```

```console
$ test ! -e operator-config
? 0
```

## Deliberate Override and a Fresh Read

```console
$ METABROWSER_CONFIG_DIR=$PWD/operator-config metab config set inventory_max_files 750000
Configuration: [CWD]/operator-config/config.yml
inventory_max_files = 750000 (config; default 1000000)
  Maximum files indexed per root. Higher limits use more memory and discovery time.
  New folder inventories, Git revision sources, and walks; restart existing servers.
? 0
```

```console
$ METABROWSER_CONFIG_DIR=$PWD/operator-config metab config show --json
{
  "config_file": "[CWD]/operator-config/config.yml",
  "settings": [
    {
      "name": "inventory_max_files",
      "value": 750000,
      "default": 1000000,
      "source": "config",
      "type": "integer",
      "help": "Maximum files indexed per root. Higher limits use more memory and discovery time.",
      "applies": "New folder inventories, Git revision sources, and walks; restart existing servers.",
      "minimum": 1,
      "maximum": 9007199254740991
    },
    {
      "name": "open_in",
      "value": "auto",
      "default": "auto",
      "source": "default",
      "type": "choice",
      "help": "Where `metab open` opens a target: auto (app then browser), app, or browser.",
      "applies": "Every `metab open` invocation unless overridden by --open-in or METABROWSER_OPEN_IN.",
      "choices": [
        "auto",
        "app",
        "browser"
      ]
    },
    {
      "name": "present_browser",
      "value": true,
      "default": true,
      "source": "default",
      "type": "boolean",
      "help": "Allow `metab open` to start a detached browser server when not using the app.",
      "applies": "Read from config.yml alone by `metab open`; no flag or env var overrides false."
    }
  ]
}
? 0
```

## Invalid Inputs Leave the Saved Value Alone

```console
$ METABROWSER_CONFIG_DIR=$PWD/operator-config metab config set inventory_max_files 0
Error: inventory_max_files must be an integer between 1 and 9007199254740991
? 1
```

```console
$ METABROWSER_CONFIG_DIR=$PWD/operator-config metab config set missing_setting 1
Error: Unknown setting 'missing_setting'; available settings: inventory_max_files, open_in, present_browser
? 1
```

## Reset Removes the Override

```console
$ METABROWSER_CONFIG_DIR=$PWD/operator-config metab config reset inventory_max_files
Configuration: [CWD]/operator-config/config.yml
inventory_max_files = 1000000 (default)
  Maximum files indexed per root. Higher limits use more memory and discovery time.
  New folder inventories, Git revision sources, and walks; restart existing servers.
? 0
```

```console
$ grep inventory_max_files operator-config/config.yml
? 1
```

## Explicitly Choosing the Default Also Leaves No Key

```console
$ METABROWSER_CONFIG_DIR=$PWD/absent-config metab config set inventory_max_files 1000000 --json
{
  "config_file": "[CWD]/absent-config/config.yml",
  "settings": [
    {
      "name": "inventory_max_files",
      "value": 1000000,
      "default": 1000000,
      "source": "default",
      "type": "integer",
      "help": "Maximum files indexed per root. Higher limits use more memory and discovery time.",
      "applies": "New folder inventories, Git revision sources, and walks; restart existing servers.",
      "minimum": 1,
      "maximum": 9007199254740991
    }
  ]
}
? 0
```

```console
$ test ! -e absent-config
? 0
```

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
