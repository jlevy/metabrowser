---
sandbox: true
path:
  - ../../.venv/bin
env:
  TERM: "dumb"
  TZ: "UTC"
  METABROWSER_PLUGINS_DIRS: ""
  METABROWSER_LOG_LEVEL: "WARNING"
patterns:
  VERSION: '[0-9]+\.[0-9]+\.[0-9]+[0-9A-Za-z.+]*'
  DIGEST: '[0-9a-f]{64}'
  SHORT_DIGEST: '[0-9a-f]{12}'
before: >-
  mkdir -p userhome
---
# Golden Tests: Bundled Agent Skill (`metab skill`)

Console goldens for `metab skill` (`install`, `status`, `uninstall`, `show`) per
`tbd guidelines golden-testing-guidelines`. Each command runs in an isolated sandbox
home and working directory.

## Bare Resource Group Help

```console
$ HOME=$PWD/userhome metab skill
Usage: metab skill [OPTIONS] COMMAND [ARGS]...

  Install, inspect, or remove the bundled agent skill (install, status, uninstall,
  show).

Global Options:
  --format <fmt>       Output format: text, json, yaml (default: text).
  --json               Output structured JSON (shorthand for --format json).
  --yaml               Output structured YAML (shorthand for --format yaml).
  --color <when>       Colorize output: auto, always, never (default: auto).
  --cache-dir <path>   Override repository cache directory (METABROWSER_CACHE_DIR).
  --config-dir <path>  Override configuration directory (METABROWSER_CONFIG_DIR).
  --log-level <level>  Log verbosity: debug, info, warning, error, critical.
  -h, --help           Show this message and exit.

Commands:
  install    Install or update the bundled metabrowser agent skill.
  status     Report bundled skill digest and installed global/project status.
  uninstall  Safely remove an installed metabrowser agent skill directory.
  show       Print the bundled SKILL.md verbatim to stdout.
? 0
```

## Status Before Installation

```console
$ HOME=$PWD/userhome metab skill status --json
{
  "skill": "metabrowser",
  "version": "[VERSION]",
  "bundled_digest": "[DIGEST]",
  "bundled_files": [
    "SKILL.md",
    "agents/openai.yaml"
  ],
  "locations": [
    {
      "scope": "global",
      "path": "[CWD]/userhome/.agents/skills/metabrowser",
      "status": "not_installed",
      "installed_digest": null,
      "is_symlink": false,
      "symlink_target": null
    },
    {
      "scope": "project",
      "path": "[CWD]/.agents/skills/metabrowser",
      "status": "not_installed",
      "installed_digest": null,
      "is_symlink": false,
      "symlink_target": null
    }
  ]
}
? 0
```

## Global Install and Idempotent Re-Install

```console
$ HOME=$PWD/userhome metab skill install --global --json
{
  "skill": "metabrowser",
  "version": "[VERSION]",
  "scope": "global",
  "path": "[CWD]/userhome/.agents/skills/metabrowser",
  "action": "installed",
  "digest": "[DIGEST]",
  "files": [
    "SKILL.md",
    "agents/openai.yaml"
  ]
}
? 0
```

```console
$ HOME=$PWD/userhome metab skill install --global --json
{
  "skill": "metabrowser",
  "version": "[VERSION]",
  "scope": "global",
  "path": "[CWD]/userhome/.agents/skills/metabrowser",
  "action": "unchanged",
  "digest": "[DIGEST]",
  "files": [
    "SKILL.md",
    "agents/openai.yaml"
  ]
}
? 0
```

## Project Install With Claude Link and Status

```console
$ HOME=$PWD/userhome metab skill install --project --claude --json
{
  "skill": "metabrowser",
  "version": "[VERSION]",
  "scope": "project",
  "path": "[CWD]/.agents/skills/metabrowser",
  "action": "installed",
  "digest": "[DIGEST]",
  "files": [
    "SKILL.md",
    "agents/openai.yaml"
  ],
  "claude": {
    "path": "[CWD]/.claude/skills/metabrowser",
    "action": "installed",
    "mode": "symlink",
    "target": "../../.agents/skills/metabrowser"
  }
}
? 0
```

```console
$ HOME=$PWD/userhome metab skill status
Bundled skill: metabrowser [VERSION] ([SHORT_DIGEST])
  global: current  [CWD]/userhome/.agents/skills/metabrowser ([SHORT_DIGEST])
  project: current  [CWD]/.agents/skills/metabrowser ([SHORT_DIGEST])
  claude_project: current  [CWD]/.claude/skills/metabrowser ([SHORT_DIGEST]) -> ../../.agents/skills/metabrowser
? 0
```

## Protect Local Changes Until `--force` Is Passed

```console
$ printf '%s\n' '---' 'name: metabrowser' 'description: Local edit' '---' '# Local' > .agents/skills/metabrowser/SKILL.md && printf 'team note\n' > .agents/skills/metabrowser/team-notes.md
? 0
```

```console
$ HOME=$PWD/userhome metab skill status --json
{
  "skill": "metabrowser",
  "version": "[VERSION]",
  "bundled_digest": "[DIGEST]",
  "bundled_files": [
    "SKILL.md",
    "agents/openai.yaml"
  ],
  "locations": [
    {
      "scope": "global",
      "path": "[CWD]/userhome/.agents/skills/metabrowser",
      "status": "current",
      "installed_digest": "[DIGEST]",
      "is_symlink": false,
      "symlink_target": null
    },
    {
      "scope": "project",
      "path": "[CWD]/.agents/skills/metabrowser",
      "status": "modified",
      "installed_digest": "[DIGEST]",
      "is_symlink": false,
      "symlink_target": null,
      "detail": "local changes detected: modified SKILL.md; extra team-notes.md"
    },
    {
      "scope": "claude_project",
      "path": "[CWD]/.claude/skills/metabrowser",
      "status": "modified",
      "installed_digest": "[DIGEST]",
      "is_symlink": true,
      "symlink_target": "../../.agents/skills/metabrowser",
      "detail": "local changes detected: modified SKILL.md; extra team-notes.md"
    }
  ]
}
? 0
```

```console
$ HOME=$PWD/userhome metab skill install --project
Error: refusing to replace [CWD]/.agents/skills/metabrowser: local changes detected: modified SKILL.md; extra team-notes.md; move or back up local changes, or pass --force to overwrite
? 1
```

```console
$ HOME=$PWD/userhome metab skill uninstall --project
Error: refusing to uninstall [CWD]/.agents/skills/metabrowser: local changes detected: modified SKILL.md; extra team-notes.md; move or back up local changes, or pass --force to remove
? 1
```

```console
$ test -f .agents/skills/metabrowser/team-notes.md
? 0
```

```console
$ HOME=$PWD/userhome metab skill install --project --force --json
{
  "skill": "metabrowser",
  "version": "[VERSION]",
  "scope": "project",
  "path": "[CWD]/.agents/skills/metabrowser",
  "action": "updated",
  "digest": "[DIGEST]",
  "files": [
    "SKILL.md",
    "agents/openai.yaml"
  ]
}
? 0
```

```console
$ test ! -e .agents/skills/metabrowser/team-notes.md
? 0
```

## Show Bundled SKILL.md

```console
$ HOME=$PWD/userhome metab skill show > shown-skill.md
? 0
```

```console
$ head -n 3 shown-skill.md
---
name: metabrowser
description: >-
? 0
```

## Uninstall Cleanly and Idempotently

```console
$ HOME=$PWD/userhome metab skill uninstall --project --claude --json
{
  "skill": "metabrowser",
  "scope": "project",
  "path": "[CWD]/.agents/skills/metabrowser",
  "action": "uninstalled",
  "claude": {
    "path": "[CWD]/.claude/skills/metabrowser",
    "action": "uninstalled"
  }
}
? 0
```

```console
$ HOME=$PWD/userhome metab skill uninstall --global --json
{
  "skill": "metabrowser",
  "scope": "global",
  "path": "[CWD]/userhome/.agents/skills/metabrowser",
  "action": "uninstalled"
}
? 0
```

```console
$ HOME=$PWD/userhome metab skill uninstall --global --json
{
  "skill": "metabrowser",
  "scope": "global",
  "path": "[CWD]/userhome/.agents/skills/metabrowser",
  "action": "not_installed"
}
? 0
```

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
