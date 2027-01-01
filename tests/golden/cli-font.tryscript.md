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

Verifies the curated built-in fontsets (`kpress`, `public`, `hanken`, `hyperlegible`,
`noto`, `plex`, `system`), structured JSON output, detailed inspection
(`metab font show`), and strict Fontset/v1 validation.

## Test: `metab font list` prints curated built-in fontsets

```console
$ METABROWSER_CACHE_DIR=$PWD/cache metab font list
ID            LABEL         SOURCE   DELIVERY  STATUS      SIZE
------------  ------------  -------  --------  ----------  ----
kpress        KPress        builtin  cached    not_cached     -
public*       Public        builtin  cached    not_cached     -
hanken        Hanken        builtin  cached    not_cached     -
hyperlegible  Hyperlegible  builtin  cached    not_cached     -
noto          Noto          builtin  cached    not_cached     -
plex          Plex          builtin  cached    not_cached     -
system        System        builtin  system    system         -

Default: public (*)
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
  sans: light=370 regular=400 medium=500 bold=650
  prose: regular=380 headings=380 bold=630
  mono: regular=400 bold=580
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

## Test: `metab font export --format json` exports deterministic curated catalog

```console
$ METABROWSER_CACHE_DIR=$PWD/cache metab font export --format json > export.json
? 0
```

```console
$ python3 -c 'import json; d=json.load(open("export.json")); print(json.dumps({"contract": d["contract"], "default": d["default"], "schema_sha256_len": len(d["schema_sha256"]), "builtin_order": d["builtin_order"], "ids": [f["id"] for f in d["fontsets"]], "has_digests": all(len(f["sources_digest"]) == 64 and isinstance(f["fontset"], dict) for f in d["fontsets"])}, indent=2))'
{
  "contract": "metabrowser.fonts:Fontset/v1",
  "default": "public",
  "schema_sha256_len": 64,
  "builtin_order": [
    "kpress",
    "public",
    "hanken",
    "hyperlegible",
    "noto",
    "plex",
    "system"
  ],
  "ids": [
    "kpress",
    "public",
    "hanken",
    "hyperlegible",
    "noto",
    "plex",
    "system"
  ],
  "has_digests": true
}
? 0
```

## Test: Automatic font warmup skips edited and custom definitions

```console
$ mkdir -p cache/fonts/installed && jq '.fontsets[] | select(.id == "public") | .fontset | .weights.sans_medium = 605' export.json > cache/fonts/installed/public.fontset.json
? 0
```

```console
$ jq '.id = "studio"' cache/fonts/installed/public.fontset.json > cache/fonts/installed/studio.fontset.json
? 0
```

```console
$ METABROWSER_OFFLINE=1 METABROWSER_CACHE_DIR=$PWD/cache metab font pull --all --builtins-only --json > warmup.json
? 1
```

```console
$ jq -r '.errors[] | [.id, .error] | join(" ")' warmup.json
kpress cannot download fonts while offline (METABROWSER_OFFLINE is set)
hanken cannot download fonts while offline (METABROWSER_OFFLINE is set)
hyperlegible cannot download fonts while offline (METABROWSER_OFFLINE is set)
noto cannot download fonts while offline (METABROWSER_OFFLINE is set)
plex cannot download fonts while offline (METABROWSER_OFFLINE is set)
? 0
```
