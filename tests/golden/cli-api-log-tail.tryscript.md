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
$ metab show run.log -C root
show: run.log
route: /view/run.log
object: file run.log
kind: text
views: source (default), tail (key L)
model: text envelope; size=20 content_bytes=20 content_truncated=False
```

```console
$ metab api '/api/plugin/log-tail/records?path=run.log' -C root --format json > first.json
```

```console
$ jq -c '{lines,more,earlier,reset}' first.json
{"lines":[{"start":0,"end":6,"text":"first"},{"start":6,"end":13,"text":"second"}],"more":false,"earlier":false,"reset":false}
```

```console
$ printf ' record\n' >> root/run.log
```

```console
$ cursor=$(jq -er '.resume' first.json) && metab api "/api/plugin/log-tail/records?path=run.log&after=$cursor" -C root --format json > second.json
```

```console
$ jq -c '{lines,more,earlier,reset}' second.json
{"lines":[{"start":13,"end":28,"text":"partial record"}],"more":false,"earlier":false,"reset":false}
```

## Test: a large agent log keeps Session and Tail

The Session view reads native session routes without the full JSONL projection.
For a standalone file, it points to Tail instead of mounting an empty Log.

```console
$ printf '%s\n' '{"type":"system","subtype":"init","session_id":"s1","model":"m1"}' > root/huge.jsonl
```

```console
$ node -e 'const fs = require("node:fs"); fs.truncateSync("root/huge.jsonl", 64 * 1024 * 1024); fs.appendFileSync("root/huge.jsonl", "\n{\"event\":\"recent\"}\n");'
```

```console
$ metab show huge.jsonl -C root
show: huge.jsonl
route: /view/huge.jsonl
object: file huge.jsonl
kind: agent-log
views: session (default, key E), tail (key L)
model: jsonl envelope; size=67108884
? 0
```

```console
$ metab api '/api/file?path=huge.jsonl' -C root --format json > agent-file.json
```

```console
$ jq -c '{kind,projection_limited,views:[.views[].id],events:(.events|length)}' agent-file.json
{"kind":"agent-log","projection_limited":true,"views":["session","tail"],"events":0}
```

```console
$ metab api '/api/plugin/log-tail/records?path=huge.jsonl' -C root --format json > huge.json
```

```console
$ jq -c '{lines: [.lines[].text],earlier,more}' huge.json
{"lines":["{\"event\":\"recent\"}"],"earlier":true,"more":false}
```

## Test: a large generic JSONL file still offers only Tail

```console
$ node -e 'const fs = require("node:fs"); fs.writeFileSync("root/huge-unknown.jsonl", "{\"event\":\"ordinary\"}\n"); fs.truncateSync("root/huge-unknown.jsonl", fs.statSync("root/huge.jsonl").size);'
```

```console
$ metab api '/api/file?path=huge-unknown.jsonl' -C root --format json > generic-file.json
```

```console
$ jq -c '{kind,projection_limited,views:[.views[].id]}' generic-file.json
{"kind":"unknown-jsonl","projection_limited":true,"views":["tail"]}
```

## Test: an alias remains browseable

```console
$ ln -s run.log root/latest.log
```

```console
$ metab api '/api/file?path=latest.log' -C root --format json > alias.json
```

```console
$ jq -c '[.views[].id]' alias.json
["source"]
```
