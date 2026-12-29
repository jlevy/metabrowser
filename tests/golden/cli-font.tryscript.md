---
sandbox: true
path:
  - ../../.venv/bin
env:
  TERM: "dumb"
  TZ: "UTC"
  METABROWSER_PLUGINS_DIRS: ""
  METABROWSER_LOG_LEVEL: "WARNING"
  METABROWSER_CONFIG_DIR: "/tmp/metabrowser-font-golden-never-created/config"
  METABROWSER_STATE_DIR: "/tmp/metabrowser-font-golden-never-created/state"
patterns:
  SANDBOX: '[^\s"]+/tryscript-[A-Za-z0-9]+'
  ETAG: '[0-9a-f]{16}'
before: >-
  mkdir -m 700 cache &&
  printf 'id: Bad_ID\ndelivery: cached\n' > invalid.fontset.yml
---
# Golden tests: `metab font` subcommands

Verifies the curated built-in fontsets (`kpress`, `hyperlegible`, `noto`, `public`,
`hanken`, `plex`, `system`), structured JSON output, detailed inspection
(`metab font show`), and strict Fontset/v1 validation.

## Test: `metab font list` prints curated built-in fontsets

```console
$ METABROWSER_CACHE_DIR=$PWD/cache metab font list
ID            LABEL         SOURCE   DELIVERY  STATUS      SIZE
------------  ------------  -------  --------  ----------  ----
kpress*       KPress        builtin  cached    not_cached     -
hyperlegible  Hyperlegible  builtin  cached    not_cached     -
noto          Noto          builtin  cached    not_cached     -
public        Public        builtin  cached    not_cached     -
hanken        Hanken        builtin  cached    not_cached     -
plex          Plex          builtin  cached    not_cached     -
system        System        builtin  system    system         -

Default: kpress (*)
Cache:   [SANDBOX]/cache/fonts
? 0
```

## Test: `metab font show noto` prints roles, OpenType features, and weights

```console
$ METABROWSER_CACHE_DIR=$PWD/cache metab font show noto
id:          noto
label:       Noto
description: Noto Sans, Noto Serif, and Google Sans Code (ss01 single-story g, variable fonts).
source:      builtin
status:      not_cached
cached:      -
etag:        [ETAG]

roles:
  sans: Noto Sans (VF)
  serif: Noto Serif (VF)
  mono: Google Sans Code (VF, features="ss01" 1)

weights:
  sans: light=370 regular=400 medium=520 bold=670
  prose: regular=400 headings=410 bold=660
  mono: regular=400 bold=650
? 0
```

## Test: `metab font validate` accepts valid built-in fontsets and rejects invalid files

```console
$ METABROWSER_CACHE_DIR=$PWD/cache metab font validate noto
valid noto (Noto, cached)  builtin:noto
? 0
```

```console
$ METABROWSER_CACHE_DIR=$PWD/cache metab font validate invalid.fontset.yml --json
{
  "valid": false,
  "target": "invalid.fontset.yml",
  "id": null,
  "label": null,
  "delivery": null,
  "errors": [
    "roles: Field required",
    "metrics: Field required",
    "id: String should match pattern '^[a-z0-9][a-z0-9-]{0,31}$'",
    "label: Field required"
  ]
}
? 1
```
