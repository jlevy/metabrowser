---
sandbox: true
path:
  - ../../.venv/bin
env:
  TERM: "dumb"
  TZ: "UTC"
  METABROWSER_PLUGINS_DIRS: ""
  METABROWSER_LOG_LEVEL: "WARNING"
  METABROWSER_CONFIG_DIR: "/tmp/metabrowser-api-fonts-golden-never-created/config"
  METABROWSER_STATE_DIR: "/tmp/metabrowser-api-fonts-golden-never-created/state"
patterns:
  ETAG: '[0-9a-f]{16}'
before: >-
  mkdir -p served &&
  mkdir -m 700 cache &&
  printf '# Sample\n' > served/README.md &&
  printf '{}\n' > empty.json
---
# Golden tests: `/api/fonts/*` routes

Pins the fontset listing envelope, deterministic compiled CSS delivery, and zero-network
pull semantics for `system` via `metab api`.

## Test: `GET /api/fonts/fontsets` lists curated built-in fontsets

```console
$ METABROWSER_CACHE_DIR=$PWD/cache metab api /api/fonts/fontsets -C served > fontsets.out
? 0
```

```console
$ python3 -c 'import json; lines=open("fontsets.out").read().splitlines(); print("\n".join(lines[:2])); data=json.loads("\n".join(lines[2:])); print(json.dumps({"default": data["default"], "ids": [f["id"] for f in data["fontsets"]], "statuses": {f["id"]: f["status"] for f in data["fontsets"]}, "roleSummary": {f["id"]: f["roleSummary"] for f in data["fontsets"] if f["id"] in ("hyperlegible", "public", "plex")}}, indent=2))'
api: /api/fonts/fontsets
status: 200
{
  "default": "kpress",
  "ids": [
    "kpress",
    "public",
    "hanken",
    "hyperlegible",
    "noto",
    "plex",
    "system"
  ],
  "statuses": {
    "kpress": "not_cached",
    "public": "not_cached",
    "hanken": "not_cached",
    "hyperlegible": "not_cached",
    "noto": "not_cached",
    "plex": "not_cached",
    "system": "system"
  },
  "roleSummary": {
    "public": {
      "sans": "Public Sans (0\u20139: Noto Sans 101.3%)",
      "serif": "Gelasio (103.4%)",
      "mono": "Google Sans Code (98.8%; w450)"
    },
    "hyperlegible": {
      "sans": "Atkinson Hyperlegible Next (0\u20139: Noto Sans 93.6%)",
      "serif": "Gelasio (97.6%)",
      "mono": "Google Sans Code (93.3%; ss01; w460)"
    },
    "plex": {
      "sans": "IBM Plex Sans",
      "serif": "IBM Plex Serif",
      "mono": "IBM Plex Mono"
    }
  }
}
? 0
```

## Test: `GET /api/fonts/fontsets/noto.css` returns compiled CSS with `ss01` and heading ladder

```console
$ METABROWSER_CACHE_DIR=$PWD/cache metab api /api/fonts/fontsets/noto.css -C served > noto.css.out
? 0
```

```console
$ grep -E '^(api:|status:|/\* Compiled|  --font-mono-features:|  --weight-medium:)' noto.css.out
api: /api/fonts/fontsets/noto.css
status: 200
/* Compiled fontset: noto */
  --weight-medium: 500;
  --font-mono-features: "liga" 0, "calt" 0, "ss01" 1;
? 0
```

## Test: `POST /api/fonts/fontsets/system/pull` succeeds offline with zero downloads

```console
$ METABROWSER_CACHE_DIR=$PWD/cache metab api /api/fonts/fontsets/system/pull --data empty.json -C served > pull.out
? 0
```

```console
$ python3 -c 'import json; lines=open("pull.out").read().splitlines(); print("\n".join(lines[:2])); data=json.loads("\n".join(lines[2:])); print(json.dumps({"pulled": data["pulled"], "id": data["fontset"]["id"], "status": data["fontset"]["status"]}, indent=2))'
api: /api/fonts/fontsets/system/pull
status: 200
{
  "pulled": {
    "id": "system",
    "status": "system",
    "downloadedBytes": 0,
    "totalBytes": 0,
    "faceCount": 0,
    "sweptBlobs": []
  },
  "id": "system",
  "status": "system"
}
? 0
```
