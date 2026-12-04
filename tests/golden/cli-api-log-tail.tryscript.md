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
  mkdir root &&
  printf 'first\nsecond\npartial' > root/run.log
---
# Tail a file through the plugin data hook

The initial read returns complete records with byte positions.
The continuation uses the last complete boundary, so an unfinished line can complete
between reads.

## Test: recent and appended records

```console
$ metab root --show run.log
show: run.log
route: /view/run.log
kind: text
views: source (default), tail (key L)
model: text envelope; size=20 content_bytes=20 content_truncated=False
```

```console
$ metab root --api '/api/plugin/log-tail/records?path=run.log' --format json > first.json
```

```console
$ jq -c '{lines,more,earlier,reset}' first.json
{"lines":[{"start":0,"end":6,"text":"first"},{"start":6,"end":13,"text":"second"}],"more":false,"earlier":false,"reset":false}
```

```console
$ printf ' record\n' >> root/run.log
```

```console
$ cursor=$(jq -er '.resume' first.json) && metab root --api "/api/plugin/log-tail/records?path=run.log&after=$cursor" --format json > second.json
```

```console
$ jq -c '{lines,more,earlier,reset}' second.json
{"lines":[{"start":13,"end":28,"text":"partial record"}],"more":false,"earlier":false,"reset":false}
```
