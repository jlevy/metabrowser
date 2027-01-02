---
sandbox: true
path:
  - ../fixtures/doctor
  - ../fixtures/github-status
  - ../fixtures/fdu-status
  - ../../.venv/bin
env:
  TERM: "dumb"
  TZ: "UTC"
  HOME: "/tmp/metabrowser-doctor-golden-never-created/home"
  METABROWSER_PLUGINS_DIRS: ""
  METABROWSER_LOG_LEVEL: "WARNING"
  METABROWSER_OPEN_IN: "browser"
  METABROWSER_CONFIG_DIR: "/tmp/metabrowser-doctor-golden-never-created/config"
  METABROWSER_CACHE_DIR: "/tmp/metabrowser-doctor-golden-never-created/cache"
  METABROWSER_STATE_DIR: "/tmp/metabrowser-doctor-golden-never-created/state"
  METABROWSER_EVENT_LOG: "1"
  METABROWSER_CACHE_RESERVE_MB: "0"
  METABROWSER_PURE_YAML: "0"
  SOFTSCHEMA_PURE_YAML: "1"
patterns:
  FAKE_GH: '[^\s"]+/fixtures/github-status/gh'
  FAKE_FDU: '[^\s"]+/fixtures/fdu-status/fdu'
  FAKE_GIT: '[^\s"]+/fixtures/doctor/git'
  METAB_VERSION: '[0-9]+\.[0-9]+\.[0-9]+[0-9A-Za-z.+]*'
  EXECUTABLE: '[^\s"]+/bin/metab'
  PYTHON: '[0-9]+\.[0-9]+\.[0-9]+[0-9A-Za-z.+]* at [^\s"]+'
  INSTALL_LOCATION: '(?:from the source checkout|in the Python environment) [^\s"]+'
  SANDBOX: '[^\s"]+/tryscript-[A-Za-z0-9]+'
  FREE: '(?:[0-9]+\.[0-9] GB|[0-9]+ MB|under 1 MB)'
  TMP_DIR: '(?:/private)?/tmp'
  MOUNT_POINT: '/[^\n"]*'
  FS_TYPE: '(?:apfs|hfs|ufs|ext[234]|xfs|btrfs|zfs|tmpfs|f2fs|bcachefs|overlay)'
  FORMAT: 'github-c[0-9]+-[0-9a-f]{12}'
before: >-
  mkdir -m 700 config cache badconfig &&
  mkdir -m 755 shared &&
  printf 'not: [yaml\n' > badconfig/config.yml &&
  chmod 600 badconfig/config.yml
---
# Golden tests: the setup checks of `metab --doctor`

After the plugin verdict, where `--present` opens a target, and GitHub CLI’s sign-in,
`metab --doctor` checks the setup: this `metab`, the `git` on `PATH`, and the
configuration and cache directories, and the event log.
`--doctor --json` serves all of them, the plugins and `open_in` first, as `checks`,
which the macOS app’s Help > Check Setup… decodes into one row each;
`src/metabrowser/cli/doctor.py` documents the shape and each check.

`git` here is `tests/fixtures/doctor/git`, which names the version `FAKE_GIT_VERSION`
chooses, and `gh` is `tests/fixtures/github-status/gh`, so neither the host’s Git nor a
signed-in `gh` decides the answer.
The frontmatter names configuration, cache, and state directories that do not exist and
that metab can create, as on a Mac where `metab` has not run yet; the doctor creates
neither. The other commands name theirs in the sandbox, or under `/nonexistent`, which
this user cannot create.
`METABROWSER_OPEN_IN=browser` looks for no app, so the `metab` check has no app’s
minimum to compare; `tests/test_doctor.py` covers that comparison.
`METABROWSER_EVENT_LOG` is set on, as the Makefile’s goldens otherwise turn it off.
The patterns elide what the host decides: the `metab` version and executable, the
Python, the install location, and the free space.
A source checkout may keep its Python virtual environment on an external scratch volume.
`METABROWSER_CACHE_RESERVE_MB` is 0, so the cache check never warns of low free space;
`tests/test_doctor.py` covers that warning.

## Test: a clean setup, as text

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/cache metab doctor 2>/dev/null
metab doctor: open_in browser (environment); metab open looks for no app
metab doctor: 17 plugin(s) OK (1 disabled)
plugin requirements:
  agents: requires structured
  delimited: requires table
  diff: requires structured, pdf, markdown
  event-log: requires agents
  folder: requires markdown
  github: requires markdown, diff
  markdown: requires pdf
  softschema: requires markdown, structured, table
  sqlite: requires table
  structured: requires table
  unknown-jsonl: requires agents, table
github: ok: GitHub CLI is signed in to github.com as octo-reader.
  gh: [FAKE_GH] (version 2.98.0; needs 2.81.0 or later)
  account: octo-reader (token from keyring)
  scopes: gist, read:org, repo, workflow
metab: ok: metab [METAB_VERSION]
  version: [METAB_VERSION]
  executable: [EXECUTABLE]
  python: [PYTHON]
  Metabrowser YAML parser: c-first
  SoftSchema YAML parser: pure (on CPython+GIL, install accelerator with: uv tool install --python 3.14+gil 'metabrowser[yaml-accelerator]@latest')
  installed: [INSTALL_LOCATION]
  app: not looked for
  version policy: checks the app's declared minimum when known and tool capability/security floors; does not query the latest release
  GitHub capabilities: missing, old, or signed-out gh prevents opening uncached pull requests; local folders and cached pull requests remain usable subject to the Git and cache checks; missing_scope limits uncached access to public repositories
  scope: this process's effective configuration and executables; rerun in the same launch environment after a fix, or use the app's Check Setup for its servers
  exit status: 0 allows warnings about affected capabilities; 1 means at least one reported problem; inspect its check for the affected operation and fix, and inspect the GitHub state
  rerun: [EXECUTABLE] doctor --json
  help: [EXECUTABLE] --help
  documentation: https://github.com/jlevy/metabrowser/blob/main/docs/guide-installation.md#diagnose-your-setup
  agent handoff: share this JSON report with the failing command and its error; built-in structured details omit token values and arbitrary configuration values, but paths, accounts, plugin/discovery diagnostics and other text may contain private data; review the complete report before sharing
git: ok: git version 2.56.1, which meets every floor
  executable: [FAKE_GIT]
  version: git version 2.56.1
  file ages: available
  cloning and fetching: available; meets the security floor
  partial-clone revisions: available; meets the security and partial-clone floors
  unaffected: browsing local folders and their filesystem times needs no Git
  after upgrading: ensure the intended git is on PATH, then rerun Doctor; the executable above is the one this process uses
  documentation: https://github.com/jlevy/metabrowser/blob/main/docs/guide-installation.md#diagnose-your-setup
config: ok: the configuration directory is private
  directory: [SANDBOX]/config
  source: METABROWSER_CONFIG_DIR
  config.yml: none
cache: ok: the cache directory is private and writable
  directory: [SANDBOX]/cache
  source: METABROWSER_CACHE_DIR
  free space: [FREE]
cache_filesystem: ok: local filesystem supports SQLite WAL
  directory: [SANDBOX]/cache
  mount point: [MOUNT_POINT]
  filesystem: [FS_TYPE]
  sqlite wal: safe (local_sqlite_safe)
fonts: ok: no cached fontsets yet; run metab font pull --all to cache curated fontsets locally
  directory: [SANDBOX]/cache/fonts
  kpress: not cached
  public: not cached
  hanken: not cached
  hyperlegible: not cached
  noto: not cached
  plex: not cached
  system: system (zero network)
event_log: ok: this environment allows event logging; no saved event-log directory exists yet
  directory: /tmp/metabrowser-doctor-golden-never-created/state/events
  source: METABROWSER_STATE_DIR
  policy: enabled (default)
  not recorded: a server whose folder is the events directory or inside it suppresses event logging so browsing the log does not change it; an ancestor folder suppresses only requests for the log's own files
  scope: this process's environment and saved storage; does not observe a running server
skill: info: No managed agent skill installed.
  fix: Install the bundled agent skill globally: metab skill install --global
fdu: info: Disabled while in progress
? 0
```

## Test: the JSON report, before metab has created either directory

This is the report the app’s Check Setup… reads.

```console
$ metab doctor --json
{
  "ok": true,
  "plugin_count": 17,
  "problems": [],
  "open_in": {
    "value": "browser",
    "source": "environment",
    "present_browser": true,
    "app": null
  },
  "github": {
    "host": "github.com",
    "state": "ok",
    "message": "GitHub CLI is signed in to github.com as octo-reader.",
    "fix": null,
    "remedy": null,
    "gh_path": "[FAKE_GH]",
    "gh_version": "2.98.0",
    "gh_minimum": "2.81.0",
    "account": "octo-reader",
    "token_source": "keyring",
    "scopes": [
      "gist",
      "read:org",
      "repo",
      "workflow"
    ]
  },
  "checks": [
    {
      "id": "plugins",
      "title": "Plugins",
      "state": "ok",
      "summary": "17 active plugins (1 disabled) and the packaged cache record contracts check out",
      "details": [
        {
          "name": "plugins",
          "value": "17"
        },
        {
          "name": "disabled",
          "value": "1"
        }
      ],
      "remedy": null
    },
    {
      "id": "open_in",
      "title": "Opening from a terminal",
      "state": "ok",
      "summary": "open_in browser (environment); metab open looks for no app",
      "details": [
        {
          "name": "open_in",
          "value": "browser (environment)"
        },
        {
          "name": "present_browser",
          "value": "true"
        },
        {
          "name": "app",
          "value": "not looked for"
        }
      ],
      "remedy": null
    },
    {
      "id": "metab",
      "title": "metab",
      "state": "ok",
      "summary": "metab [METAB_VERSION]",
      "details": [
        {
          "name": "version",
          "value": "[METAB_VERSION]"
        },
        {
          "name": "executable",
          "value": "[EXECUTABLE]"
        },
        {
          "name": "python",
          "value": "[PYTHON]"
        },
        {
          "name": "Metabrowser YAML parser",
          "value": "c-first"
        },
        {
          "name": "SoftSchema YAML parser",
          "value": "pure (on CPython+GIL, install accelerator with: uv tool install --python 3.14+gil 'metabrowser[yaml-accelerator]@latest')"
        },
        {
          "name": "installed",
          "value": "[INSTALL_LOCATION]"
        },
        {
          "name": "app",
          "value": "not looked for"
        },
        {
          "name": "version policy",
          "value": "checks the app's declared minimum when known and tool capability/security floors; does not query the latest release"
        },
        {
          "name": "GitHub capabilities",
          "value": "missing, old, or signed-out gh prevents opening uncached pull requests; local folders and cached pull requests remain usable subject to the Git and cache checks; missing_scope limits uncached access to public repositories"
        },
        {
          "name": "scope",
          "value": "this process's effective configuration and executables; rerun in the same launch environment after a fix, or use the app's Check Setup for its servers"
        },
        {
          "name": "exit status",
          "value": "0 allows warnings about affected capabilities; 1 means at least one reported problem; inspect its check for the affected operation and fix, and inspect the GitHub state"
        },
        {
          "name": "rerun",
          "value": "[EXECUTABLE] doctor --json"
        },
        {
          "name": "help",
          "value": "[EXECUTABLE] --help"
        },
        {
          "name": "documentation",
          "value": "https://github.com/jlevy/metabrowser/blob/main/docs/guide-installation.md#diagnose-your-setup"
        },
        {
          "name": "agent handoff",
          "value": "share this JSON report with the failing command and its error; built-in structured details omit token values and arbitrary configuration values, but paths, accounts, plugin/discovery diagnostics and other text may contain private data; review the complete report before sharing"
        }
      ],
      "remedy": null
    },
    {
      "id": "git",
      "title": "Git",
      "state": "ok",
      "summary": "git version 2.56.1, which meets every floor",
      "details": [
        {
          "name": "executable",
          "value": "[FAKE_GIT]"
        },
        {
          "name": "version",
          "value": "git version 2.56.1"
        },
        {
          "name": "file ages",
          "value": "available"
        },
        {
          "name": "cloning and fetching",
          "value": "available; meets the security floor"
        },
        {
          "name": "partial-clone revisions",
          "value": "available; meets the security and partial-clone floors"
        },
        {
          "name": "unaffected",
          "value": "browsing local folders and their filesystem times needs no Git"
        },
        {
          "name": "after upgrading",
          "value": "ensure the intended git is on PATH, then rerun Doctor; the executable above is the one this process uses"
        },
        {
          "name": "documentation",
          "value": "https://github.com/jlevy/metabrowser/blob/main/docs/guide-installation.md#diagnose-your-setup"
        }
      ],
      "remedy": null
    },
    {
      "id": "config",
      "title": "Configuration",
      "state": "ok",
      "summary": "the configuration directory is not created yet; metab creates it when it first saves a setting",
      "details": [
        {
          "name": "directory",
          "value": "/tmp/metabrowser-doctor-golden-never-created/config"
        },
        {
          "name": "source",
          "value": "METABROWSER_CONFIG_DIR"
        },
        {
          "name": "config.yml",
          "value": "none"
        }
      ],
      "remedy": null
    },
    {
      "id": "cache",
      "title": "Cache",
      "state": "ok",
      "summary": "the cache directory is not created yet; metab creates it on first use",
      "details": [
        {
          "name": "directory",
          "value": "/tmp/metabrowser-doctor-golden-never-created/cache"
        },
        {
          "name": "source",
          "value": "METABROWSER_CACHE_DIR"
        },
        {
          "name": "free space",
          "value": "[FREE]"
        }
      ],
      "remedy": null
    },
    {
      "id": "cache_filesystem",
      "title": "Cache filesystem",
      "state": "ok",
      "summary": "local filesystem supports SQLite WAL",
      "details": [
        {
          "name": "directory",
          "value": "[TMP_DIR]/metabrowser-doctor-golden-never-created/cache"
        },
        {
          "name": "mount point",
          "value": "[MOUNT_POINT]"
        },
        {
          "name": "filesystem",
          "value": "[FS_TYPE]"
        },
        {
          "name": "sqlite wal",
          "value": "safe (local_sqlite_safe)"
        }
      ],
      "remedy": null
    },
    {
      "id": "fonts",
      "title": "Fonts",
      "state": "ok",
      "summary": "no cached fontsets yet; run metab font pull --all to cache curated fontsets locally",
      "details": [
        {
          "name": "directory",
          "value": "/tmp/metabrowser-doctor-golden-never-created/cache/fonts"
        },
        {
          "name": "kpress",
          "value": "not cached"
        },
        {
          "name": "public",
          "value": "not cached"
        },
        {
          "name": "hanken",
          "value": "not cached"
        },
        {
          "name": "hyperlegible",
          "value": "not cached"
        },
        {
          "name": "noto",
          "value": "not cached"
        },
        {
          "name": "plex",
          "value": "not cached"
        },
        {
          "name": "system",
          "value": "system (zero network)"
        }
      ],
      "remedy": null
    },
    {
      "id": "event_log",
      "title": "Event log",
      "state": "ok",
      "summary": "this environment allows event logging; no saved event-log directory exists yet",
      "details": [
        {
          "name": "directory",
          "value": "/tmp/metabrowser-doctor-golden-never-created/state/events"
        },
        {
          "name": "source",
          "value": "METABROWSER_STATE_DIR"
        },
        {
          "name": "policy",
          "value": "enabled (default)"
        },
        {
          "name": "not recorded",
          "value": "a server whose folder is the events directory or inside it suppresses event logging so browsing the log does not change it; an ancestor folder suppresses only requests for the log's own files"
        },
        {
          "name": "scope",
          "value": "this process's environment and saved storage; does not observe a running server"
        }
      ],
      "remedy": null
    },
    {
      "id": "skill",
      "title": "Agent skill",
      "state": "info",
      "summary": "No managed agent skill installed.",
      "details": [],
      "remedy": {
        "text": "Install the bundled agent skill globally:",
        "command": "metab skill install --global",
        "url": null
      }
    },
    {
      "id": "fdu",
      "title": "fdu (Code Analysis)",
      "state": "info",
      "summary": "Disabled while in progress",
      "details": [],
      "remedy": null
    }
  ]
}
? 0
```

## Test: a directory metab cannot create is a problem

```console
$ METABROWSER_CONFIG_DIR=/nonexistent/metabrowser-doctor-golden/config METABROWSER_CACHE_DIR=/nonexistent/metabrowser-doctor-golden/cache metab doctor 2>doctor.txt >/dev/null; echo "exit: $?"; sed -n '1,3p' doctor.txt; grep -A4 '^config:' doctor.txt; grep -A4 '^cache:' doctor.txt
exit: 1
metab doctor: 2 problem(s):
  • config: the configuration directory does not exist, and metab cannot create it: / is not writable by this user
  • cache: the cache directory does not exist, and metab cannot create it: / is not writable by this user
config: problem: the configuration directory does not exist, and metab cannot create it: / is not writable by this user
  directory: /nonexistent/metabrowser-doctor-golden/config
  source: METABROWSER_CONFIG_DIR
  config.yml: none
  fix: Create it with mode 700 yourself, or set METABROWSER_CONFIG_DIR to a private directory you own.
cache: problem: the cache directory does not exist, and metab cannot create it: / is not writable by this user
  directory: /nonexistent/metabrowser-doctor-golden/cache
  source: METABROWSER_CACHE_DIR
  free space: [FREE]
  fix: Create it with mode 700 yourself, or set METABROWSER_CACHE_DIR to a private directory you own.
? 0
```

## Test: a Git below the floor for cloning is a warning with its remedy

A warning never changes the exit status: a folder is served without cloning anything.

```console
$ FAKE_GIT_VERSION=apple-old METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/cache metab doctor > doctor.txt 2>/dev/null ; echo "exit: $?" ; grep -A9 '^git:' doctor.txt
exit: 0
git: warning: git version 2.39.5 (Apple Git-154) is below the floor for cloning, 2.43.7 or a patched release at least 2.50.1 on a newer track, so metab clones no Git source and shows no branch or tag of a checkout
  executable: [FAKE_GIT]
  version: git version 2.39.5 (Apple Git-154)
  file ages: needs Git 2.53 or newer, so a Git revision shows no By age
  cloning and fetching: unavailable; needs Git 2.43.7 or a patched release at least 2.50.1 on a newer track with the required security patches
  partial-clone revisions: unavailable; needs the security floor and Git 2.45.4 or a patched release at least 2.50.1 on a newer track
  unaffected: browsing local folders and their filesystem times needs no Git
  after upgrading: ensure the intended git is on PATH, then rerun Doctor; the executable above is the one this process uses
  documentation: https://github.com/jlevy/metabrowser/blob/main/docs/guide-installation.md#diagnose-your-setup
  fix: Update Git with the package manager that installed it, or from Git's downloads. https://git-scm.com/downloads
? 0
```

## Test: a Git below a partial clone’s release

```console
$ FAKE_GIT_VERSION=before-partial-clone METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/cache metab doctor > doctor.txt 2>/dev/null ; echo "exit: $?" ; grep -A9 '^git:' doctor.txt
exit: 0
git: warning: git version 2.44.4 shows no branch or tag of a partial clone, which needs 2.45.4 or a patched release at least 2.50.1 on a newer track
  executable: [FAKE_GIT]
  version: git version 2.44.4
  file ages: needs Git 2.53 or newer, so a Git revision shows no By age
  cloning and fetching: available; meets the security floor
  partial-clone revisions: unavailable; needs the security floor and Git 2.45.4 or a patched release at least 2.50.1 on a newer track
  unaffected: browsing local folders and their filesystem times needs no Git
  after upgrading: ensure the intended git is on PATH, then rerun Doctor; the executable above is the one this process uses
  documentation: https://github.com/jlevy/metabrowser/blob/main/docs/guide-installation.md#diagnose-your-setup
  fix: Update Git with the package manager that installed it, or from Git's downloads. https://git-scm.com/downloads
? 0
```

## Test: a Git that clones but reads no file ages is a warning with its remedy

`git last-modified`, which dates the files of a Git revision, is Git 2.53’s, so a Git
that meets every floor for cloning still shows a revision no By age.
The report says so, and says which release it needs, and the exit status stays 0.

```console
$ FAKE_GIT_VERSION=before-file-ages METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/cache metab doctor > doctor.txt 2>/dev/null ; echo "exit: $?" ; grep -A9 '^git:' doctor.txt
exit: 0
git: warning: File ages on Git revisions need Git 2.53 or newer (found 2.50.1)
  executable: [FAKE_GIT]
  version: git version 2.50.1
  file ages: needs Git 2.53 or newer, so a Git revision shows no By age
  cloning and fetching: available; meets the security floor
  partial-clone revisions: available; meets the security and partial-clone floors
  unaffected: browsing local folders and their filesystem times needs no Git
  after upgrading: ensure the intended git is on PATH, then rerun Doctor; the executable above is the one this process uses
  documentation: https://github.com/jlevy/metabrowser/blob/main/docs/guide-installation.md#diagnose-your-setup
  fix: Update Git with the package manager that installed it, or from Git's downloads. https://git-scm.com/downloads
? 0
```

## Test: a Git that names no version

```console
$ FAKE_GIT_VERSION=unreadable METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/cache metab doctor > doctor.txt 2>/dev/null ; echo "exit: $?" ; grep -A9 '^git:' doctor.txt
exit: 0
git: warning: git at [FAKE_GIT] did not name a version metab can read
  executable: [FAKE_GIT]
  version: a build of git that names no version
  file ages: needs Git 2.53 or newer, so a Git revision shows no By age
  cloning and fetching: unavailable; needs Git 2.43.7 or a patched release at least 2.50.1 on a newer track with the required security patches
  partial-clone revisions: unavailable; needs the security floor and Git 2.45.4 or a patched release at least 2.50.1 on a newer track
  unaffected: browsing local folders and their filesystem times needs no Git
  after upgrading: ensure the intended git is on PATH, then rerun Doctor; the executable above is the one this process uses
  documentation: https://github.com/jlevy/metabrowser/blob/main/docs/guide-installation.md#diagnose-your-setup
  fix: Update Git with the package manager that installed it, or from Git's downloads. https://git-scm.com/downloads
? 0
```

## Test: a gh older than the minimum is too old by its version

The stand-in signs in as a current gh does, so only its version, 2.80.0, says it is too
old.

```console
$ FAKE_GH_STATUS=old-version METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/cache metab doctor > doctor.txt 2>/dev/null ; echo "exit: $?" ; grep -A3 '^github:' doctor.txt
exit: 0
github: gh_too_old: GitHub CLI 2.80.0 cannot report the signed-in account, so Metabrowser opens no pull request it has not cached; that needs gh 2.81.0 or later. To update it: https://cli.github.com/.
  gh: [FAKE_GH] (version 2.80.0; needs 2.81.0 or later)
  unaffected: local folder and Git browsing work fine without gh; only GitHub features need it
  fix: https://cli.github.com/
? 0
```

## Test: a configuration directory other users can read is a problem

A problem is listed with the plugin problems, the report goes to stderr, and the exit
status is 1. `--present` reads `config.yml` from the same directory, and the `open_in`
check notes that it did not read it there, so the problem is listed once, at its cause.

```console
$ METABROWSER_CONFIG_DIR=$PWD/shared METABROWSER_CACHE_DIR=$PWD/cache metab doctor 2>doctor.txt >/dev/null; echo "exit: $?"; sed -n '1,2p' doctor.txt; grep -A3 '^config:' doctor.txt
exit: 1
metab doctor: 1 problem(s):
  • config: The Metabrowser storage directory is accessible to other users (mode 0755). Run chmod 700 on it, or set the applicable override (METABROWSER_CACHE_DIR or METABROWSER_CONFIG_DIR) to a private directory you own.
config: problem: The Metabrowser storage directory is accessible to other users (mode 0755). Run chmod 700 on it, or set the applicable override (METABROWSER_CACHE_DIR or METABROWSER_CONFIG_DIR) to a private directory you own.
  directory: [SANDBOX]/shared
  source: METABROWSER_CONFIG_DIR
  fix: Correct the storage ownership, permissions, or path problem above, or set METABROWSER_CONFIG_DIR to a private absolute directory you own. Change the environment that launches metab; relaunch the app if applicable, then rerun Doctor.
? 0
```

## Test: a config.yml this release cannot read is a problem

```console
$ METABROWSER_CONFIG_DIR=$PWD/badconfig METABROWSER_CACHE_DIR=$PWD/cache metab doctor 2>doctor.txt >/dev/null ; echo "exit: $?" ; grep -A5 '^config:' doctor.txt
exit: 1
config: problem: config.yml cannot be read: config.yml is not portable YAML
  directory: [SANDBOX]/badconfig
  source: METABROWSER_CONFIG_DIR
  config.yml: unreadable
  fix: Move [SANDBOX]/badconfig/config.yml aside; metab writes a fresh one.
cache: ok: the cache directory is private and writable
? 0
```

## Test: a cache override that is not an absolute path is a problem

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=relative metab doctor --json 2>/dev/null
{
  "ok": false,
  "plugin_count": 17,
  "problems": [
    "cache: METABROWSER_CACHE_DIR must be a nonempty absolute path without '..' components."
  ],
  "open_in": {
    "value": "browser",
    "source": "environment",
    "present_browser": true,
    "app": null
  },
  "github": {
    "host": "github.com",
    "state": "ok",
    "message": "GitHub CLI is signed in to github.com as octo-reader.",
    "fix": null,
    "remedy": null,
    "gh_path": "[FAKE_GH]",
    "gh_version": "2.98.0",
    "gh_minimum": "2.81.0",
    "account": "octo-reader",
    "token_source": "keyring",
    "scopes": [
      "gist",
      "read:org",
      "repo",
      "workflow"
    ]
  },
  "checks": [
    {
      "id": "plugins",
      "title": "Plugins",
      "state": "ok",
      "summary": "17 active plugins (1 disabled) and the packaged cache record contracts check out",
      "details": [
        {
          "name": "plugins",
          "value": "17"
        },
        {
          "name": "disabled",
          "value": "1"
        }
      ],
      "remedy": null
    },
    {
      "id": "open_in",
      "title": "Opening from a terminal",
      "state": "ok",
      "summary": "open_in browser (environment); metab open looks for no app",
      "details": [
        {
          "name": "open_in",
          "value": "browser (environment)"
        },
        {
          "name": "present_browser",
          "value": "true"
        },
        {
          "name": "app",
          "value": "not looked for"
        }
      ],
      "remedy": null
    },
    {
      "id": "metab",
      "title": "metab",
      "state": "ok",
      "summary": "metab [METAB_VERSION]",
      "details": [
        {
          "name": "version",
          "value": "[METAB_VERSION]"
        },
        {
          "name": "executable",
          "value": "[EXECUTABLE]"
        },
        {
          "name": "python",
          "value": "[PYTHON]"
        },
        {
          "name": "Metabrowser YAML parser",
          "value": "c-first"
        },
        {
          "name": "SoftSchema YAML parser",
          "value": "pure (on CPython+GIL, install accelerator with: uv tool install --python 3.14+gil 'metabrowser[yaml-accelerator]@latest')"
        },
        {
          "name": "installed",
          "value": "[INSTALL_LOCATION]"
        },
        {
          "name": "app",
          "value": "not looked for"
        },
        {
          "name": "version policy",
          "value": "checks the app's declared minimum when known and tool capability/security floors; does not query the latest release"
        },
        {
          "name": "GitHub capabilities",
          "value": "missing, old, or signed-out gh prevents opening uncached pull requests; local folders and cached pull requests remain usable subject to the Git and cache checks; missing_scope limits uncached access to public repositories"
        },
        {
          "name": "scope",
          "value": "this process's effective configuration and executables; rerun in the same launch environment after a fix, or use the app's Check Setup for its servers"
        },
        {
          "name": "exit status",
          "value": "0 allows warnings about affected capabilities; 1 means at least one reported problem; inspect its check for the affected operation and fix, and inspect the GitHub state"
        },
        {
          "name": "rerun",
          "value": "[EXECUTABLE] doctor --json"
        },
        {
          "name": "help",
          "value": "[EXECUTABLE] --help"
        },
        {
          "name": "documentation",
          "value": "https://github.com/jlevy/metabrowser/blob/main/docs/guide-installation.md#diagnose-your-setup"
        },
        {
          "name": "agent handoff",
          "value": "share this JSON report with the failing command and its error; built-in structured details omit token values and arbitrary configuration values, but paths, accounts, plugin/discovery diagnostics and other text may contain private data; review the complete report before sharing"
        }
      ],
      "remedy": null
    },
    {
      "id": "git",
      "title": "Git",
      "state": "ok",
      "summary": "git version 2.56.1, which meets every floor",
      "details": [
        {
          "name": "executable",
          "value": "[FAKE_GIT]"
        },
        {
          "name": "version",
          "value": "git version 2.56.1"
        },
        {
          "name": "file ages",
          "value": "available"
        },
        {
          "name": "cloning and fetching",
          "value": "available; meets the security floor"
        },
        {
          "name": "partial-clone revisions",
          "value": "available; meets the security and partial-clone floors"
        },
        {
          "name": "unaffected",
          "value": "browsing local folders and their filesystem times needs no Git"
        },
        {
          "name": "after upgrading",
          "value": "ensure the intended git is on PATH, then rerun Doctor; the executable above is the one this process uses"
        },
        {
          "name": "documentation",
          "value": "https://github.com/jlevy/metabrowser/blob/main/docs/guide-installation.md#diagnose-your-setup"
        }
      ],
      "remedy": null
    },
    {
      "id": "config",
      "title": "Configuration",
      "state": "ok",
      "summary": "the configuration directory is private",
      "details": [
        {
          "name": "directory",
          "value": "[SANDBOX]/config"
        },
        {
          "name": "source",
          "value": "METABROWSER_CONFIG_DIR"
        },
        {
          "name": "config.yml",
          "value": "none"
        }
      ],
      "remedy": null
    },
    {
      "id": "cache",
      "title": "Cache",
      "state": "problem",
      "summary": "METABROWSER_CACHE_DIR must be a nonempty absolute path without '..' components.",
      "details": [
        {
          "name": "source",
          "value": "METABROWSER_CACHE_DIR"
        }
      ],
      "remedy": {
        "text": "Unset METABROWSER_CACHE_DIR to use its default, or set it to a nonempty absolute path without '..' components. Set METABROWSER_CACHE_DIR and METABROWSER_CONFIG_DIR to separate, non-overlapping directories. Change the environment that launches metab; relaunch the app if applicable, then rerun Doctor.",
        "command": null,
        "url": null
      }
    },
    {
      "id": "cache_filesystem",
      "title": "Cache filesystem",
      "state": "warning",
      "summary": "the cache directory does not resolve: METABROWSER_CACHE_DIR must be a nonempty absolute path without '..' components.",
      "details": [],
      "remedy": null
    },
    {
      "id": "fonts",
      "title": "Fonts",
      "state": "warning",
      "summary": "the cache directory, which holds local fonts, does not resolve: METABROWSER_CACHE_DIR must be a nonempty absolute path without '..' components.",
      "details": [],
      "remedy": null
    },
    {
      "id": "event_log",
      "title": "Event log",
      "state": "ok",
      "summary": "this environment allows event logging; no saved event-log directory exists yet",
      "details": [
        {
          "name": "directory",
          "value": "/tmp/metabrowser-doctor-golden-never-created/state/events"
        },
        {
          "name": "source",
          "value": "METABROWSER_STATE_DIR"
        },
        {
          "name": "policy",
          "value": "enabled (default)"
        },
        {
          "name": "not recorded",
          "value": "a server whose folder is the events directory or inside it suppresses event logging so browsing the log does not change it; an ancestor folder suppresses only requests for the log's own files"
        },
        {
          "name": "scope",
          "value": "this process's environment and saved storage; does not observe a running server"
        }
      ],
      "remedy": null
    },
    {
      "id": "skill",
      "title": "Agent skill",
      "state": "info",
      "summary": "No managed agent skill installed.",
      "details": [],
      "remedy": {
        "text": "Install the bundled agent skill globally:",
        "command": "metab skill install --global",
        "url": null
      }
    },
    {
      "id": "fdu",
      "title": "fdu (Code Analysis)",
      "state": "info",
      "summary": "Disabled while in progress",
      "details": [],
      "remedy": null
    }
  ]
}
? 1
```

## Test: a future recent-targets.yml is a problem with upgrade guidance

```console
$ mkdir -m 700 future-recent && printf 'format: mf99\ntargets: []\n' > future-recent/recent-targets.yml && chmod 600 future-recent/recent-targets.yml && METABROWSER_CONFIG_DIR=$PWD/future-recent METABROWSER_CACHE_DIR=$PWD/cache metab doctor 2>doctor.txt >/dev/null; echo "exit: $?"; grep -A5 '^config:' doctor.txt
exit: 1
config: problem: the recent targets file uses format mf99, and this release reads formats up to mf01. Upgrade Metabrowser to list or record recent targets
  directory: [SANDBOX]/future-recent
  source: METABROWSER_CONFIG_DIR
  config.yml: none
  recent-targets.yml: mf99
  fix: Upgrade Metabrowser to a release that reads this recent-targets format, or set METABROWSER_CONFIG_DIR to a different private absolute directory. Keep the newer file intact.
? 0
```

## Test: a newer pull catalog in this version’s own store is a problem with its remedy

Each version of Metabrowser keeps a repository’s GitHub data in the provider store that
its format names, so the store it checks is its own.
The remedy clears that store alone.

```console
$ (umask 077 && python -c 'import os, sqlite3; from metabrowser.cache.paths import source_pulls_catalog; p = "future-cache/" + source_pulls_catalog("octo-demo-0123456789a"); os.makedirs(os.path.dirname(p)); c = sqlite3.connect(p); c.execute("PRAGMA user_version = 99"); c.close()') && METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/future-cache metab doctor 2>doctor.txt >/dev/null; echo "exit: $?"; grep -A5 '^cache:' doctor.txt
exit: 1
cache: problem: 1 cached source store(s) cannot be read by this release
  directory: [SANDBOX]/future-cache
  source: METABROWSER_CACHE_DIR
  free space: [FREE]
  octo-demo-0123456789a/provider/[FORMAT]/catalog.sqlite3: newer: catalog schema 99, where this release reads up to 9
  fix: Open the repository in Metabrowser and choose Reset saved data on its GitHub notice, or run `echo '{}' | metab api /api/plugin/github/cache-clear -C . --data -` in a checkout of it. Either clears only what this version of Metabrowser saved for the repository, and the next refresh fetches it again. Affected: octo-demo-0123456789a.
? 0
```

## Test: an unknown pull catalog journal format in this version’s own store is a problem

```console
$ (umask 077 && python -c 'import os, sqlite3; from metabrowser.cache.paths import source_pulls_catalog; p = "unknown-cache/" + source_pulls_catalog("octo-demo-0123456789a"); os.makedirs(os.path.dirname(p)); c = sqlite3.connect(p); c.execute("CREATE TABLE t(x)"); c.close(); b = bytearray(open(p, "rb").read()); b[18:20] = b"\x03\x03"; open(p, "wb").write(b)') && METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/unknown-cache metab doctor 2>doctor.txt >/dev/null; echo "exit: $?"; grep -A5 '^cache:' doctor.txt
exit: 1
cache: problem: 1 cached source store(s) cannot be read by this release
  directory: [SANDBOX]/unknown-cache
  source: METABROWSER_CACHE_DIR
  free space: [FREE]
  octo-demo-0123456789a/provider/[FORMAT]/catalog.sqlite3: unknown: the catalog uses an unsupported SQLite journal format
  fix: Open the repository in Metabrowser and choose Reset saved data on its GitHub notice, or run `echo '{}' | metab api /api/plugin/github/cache-clear -C . --data -` in a checkout of it. Either clears only what this version of Metabrowser saved for the repository, and the next refresh fetches it again. Affected: octo-demo-0123456789a.
? 0
```

## Test: what another version keeps for a source is not a finding, and is left as it is

A release before provider stores keeps the same data in the source’s `pulls` directory,
and a build with another provider format keeps it in a store of its own.
Neither catalog is this version’s to read, so one this version could not use is no
problem here, and the check changes neither.

```console
$ (umask 077 && for store in pulls provider/github-c9-0123456789ab; do mkdir -p other-cache/sources/octo-demo-0123456789a/$store && python -c 'import sqlite3, sys; c = sqlite3.connect(sys.argv[1]); c.execute("PRAGMA user_version = 99"); c.close()' other-cache/sources/octo-demo-0123456789a/$store/catalog.sqlite3; done) && cp -Rp other-cache/sources kept && METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/other-cache metab doctor >doctor.txt 2>/dev/null; echo "exit: $?"; grep -A3 '^cache:' doctor.txt; diff -r other-cache/sources kept && echo 'both catalogs are unchanged'
exit: 0
cache: ok: the cache directory is private and writable
  directory: [SANDBOX]/other-cache
  source: METABROWSER_CACHE_DIR
  free space: [FREE]
both catalogs are unchanged
? 0
```

## Test: an environment that turns the event log off is a warning

The owner’s aim is that latency is always captured, so a log that is off is said, with
the setting that turned it off and the step that undoes it.
It is a warning, not a problem: a folder is served without a log.

```console
$ METABROWSER_EVENT_LOG=0 METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/cache metab doctor > doctor.txt 2>/dev/null; echo "exit: $?"; grep -A5 '^event_log:' doctor.txt
exit: 0
event_log: warning: METABROWSER_EVENT_LOG disables structured event logging in this environment; Doctor does not observe running servers
  directory: /tmp/metabrowser-doctor-golden-never-created/state/events
  source: METABROWSER_STATE_DIR
  policy: disabled (environment)
  scope: this process's environment and saved storage; does not observe a running server
  fix: Unset METABROWSER_EVENT_LOG, or set it to 1, then restart the server.
? 0
```

## Test: a state directory that cannot be created is a warning

```console
$ METABROWSER_STATE_DIR=/nonexistent/metabrowser-doctor-golden/state METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/cache metab doctor > doctor.txt 2>/dev/null; echo "exit: $?"; grep -A6 '^event_log:' doctor.txt
exit: 0
event_log: warning: the event log's directory does not exist, and metab cannot create it: / is not writable by this user
  directory: /nonexistent/metabrowser-doctor-golden/state/events
  source: METABROWSER_STATE_DIR
  policy: enabled (default)
  not recorded: a server whose folder is the events directory or inside it suppresses event logging so browsing the log does not change it; an ancestor folder suppresses only requests for the log's own files
  scope: this process's environment and saved storage; does not observe a running server
  fix: Create the state directory with mode 700 yourself, or set METABROWSER_STATE_DIR to a private directory you own.
? 0
```

## Test: the events directory a server has written counts its segments

```console
$ mkdir -m 700 state state/events && touch state/events/events-20260101T000000Z-p1-000.jsonl && METABROWSER_STATE_DIR=$PWD/state METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/cache metab doctor > doctor.txt 2>/dev/null; echo "exit: $?"; grep -A6 '^event_log:' doctor.txt
exit: 0
event_log: ok: this environment allows event logging and saved storage exists here; Doctor does not check whether a live server is recording
  directory: [SANDBOX]/state/events
  source: METABROWSER_STATE_DIR
  policy: enabled (default)
  not recorded: a server whose folder is the events directory or inside it suppresses event logging so browsing the log does not change it; an ancestor folder suppresses only requests for the log's own files
  segments: 1
  scope: this process's environment and saved storage; does not observe a running server
...
? 0
```

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
