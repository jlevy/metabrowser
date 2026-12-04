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
$ metab root --api '/api/plugin/log-tail/records?path=run.log' --format json > first.json
$ jq -c '{lines,more,earlier,reset}' first.json
{"lines":[{"start":0,"end":6,"text":"first"},{"start":6,"end":13,"text":"second"}],"more":false,"earlier":false,"reset":false}
$ printf ' record\n' >> root/run.log
$ cursor=$(jq -r '.cursor' first.json) && metab root --api "/api/plugin/log-tail/records?path=run.log&after=$cursor" --format json | jq -c '{lines,more,earlier,reset}'
{"lines":[{"start":13,"end":28,"text":"partial record"}],"more":false,"earlier":false,"reset":false}
```
