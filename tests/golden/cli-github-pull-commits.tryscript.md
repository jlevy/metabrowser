---
sandbox: true
path:
  - ../fixtures/github-pull/no-gh
  - ../../.venv/bin
env:
  TERM: "dumb"
  TZ: "UTC"
  METABROWSER_PLUGINS_DIRS: ""
  METABROWSER_LOG_LEVEL: "WARNING"
patterns:
  TIMESTAMP: '\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z'
  APP_HOME: '[^\s"]+/home'
  BUILD: '[0-9a-f]{12}'
  STORE: '[0-9a-f]{16}'
before: >-
  METABROWSER_CONFIG_DIR="$PWD/config"
  uv --config-file "$TRYSCRIPT_TEST_DIR/../../uv.toml" run --frozen --no-sync
  --project "$TRYSCRIPT_TEST_DIR/../.." python "$TRYSCRIPT_TEST_DIR/../github_pull_fixture.py" .
  > fixture.log 2>&1 &&
  printf '{"number": 7}\n' > refresh-7.json &&
  mkdir plain && printf 'hello\n' > plain/README.md
---
# Golden tests: GitHub pull-request commits routes

`GET /api/plugin/github/pull-commits`, `POST /api/plugin/github/pull-commits-refresh`,
and `GET /api/plugin/github/pull-commit-comparison` power the Pull Request `Commits`
(`M`) tab and `/pull/<n>/commits/<sha>` single-commit view.
Every `GET` route is strictly offline and fails closed on non-GitHub folders or uncached
pull requests.

## Test: local pull-request commits list, refresh, and single-commit comparison

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/home metab api '/api/plugin/github/pull-commits?number=7' -C https://github.com/octo/demo > commits-7.json
? 0
```

```console
$ grep -E '"(state|commit_source|total|comparison_available|short_sha|href)"' commits-7.json
  "state": "current",
  "commit_source": "local",
  "total": 2,
  "comparison_available": true,
    "total": 3,
    "state": "pending"
      "short_sha": "f7c5a99",
      "href": "/pull/7/commits/f7c5a9918657080d6aeb455902615b6e17df760a"
      "short_sha": "85fcb2f",
      "href": "/pull/7/commits/85fcb2fa9e77eb5db485ffef445cbbc645d6db4a"
? 0
```

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/home metab api /api/plugin/github/pull-commits-refresh -C https://github.com/octo/demo --data refresh-7.json > refresh-7.out
? 0
```

```console
$ grep -E '"(refresh|state|commit_source|total)"' refresh-7.out
  "refresh": "started",
    "state": "current",
    "commit_source": "local",
    "total": 2,
      "total": 3,
      "state": "pending"
  "state": "current",
  "commit_source": "local",
  "total": 2,
    "total": 3,
    "state": "pending"
? 0
```

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/home metab api '/api/plugin/github/pull-commit-comparison?number=7&revision=85fcb2fa9e77eb5db485ffef445cbbc645d6db4a' -C https://github.com/octo/demo > comp-7.json
? 0
```

```console
$ grep -E '"(path|files|additions|deletions)"' comp-7.json | head -n 12
    "files": [
          "path": "docs/new.md",
        "additions": 1,
        "deletions": 0
          "path": "src/app.txt",
          "path": "src/app.txt",
        "additions": 1,
        "deletions": 1
      "files": 2,
      "additions": 2,
      "deletions": 1,
? 0
```

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/home metab show /pull/7/commits -C https://github.com/octo/demo
show: /pull/7/commits
route: /pull/7/commits
object: pull-request 7
kind: pull-request
views: pull-request (default)
model: pull envelope; state=stale pull_state=open fetched_at=2026-09-17T12:00:00Z reader=gh:octo-reader issue_comments=1 reviews=2 review_comments=2 checks=pass:2,pending:1 tab=commits; commits_state=stale commit_source=local commits_total=2
? 0
```

## Test: non-GitHub folder and invalid requests fail closed

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/home metab api '/api/plugin/github/pull-commits?number=7' -C plain > plain-commits.json
? 0
```

```console
$ grep -E '"(state|reason|total)"' plain-commits.json
  "state": "absent",
  "reason": "not_github",
  "total": 0,
? 0
```

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/home metab api /api/plugin/github/pull-commits-refresh -C plain --data refresh-7.json
api: /api/plugin/github/pull-commits-refresh
status: 409
{
  "error": "this server serves no GitHub repository",
  "code": "not_github"
}
Error: /api/plugin/github/pull-commits-refresh returned HTTP 409
? 1
```

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/home metab api '/api/plugin/github/pull-commit-comparison?number=7&revision=abc' -C https://github.com/octo/demo
api: /api/plugin/github/pull-commit-comparison?number=7&revision=abc
status: 400
{
  "error": "a pull commit comparison requires a full commit ID",
  "code": "invalid_request"
}
Error: /api/plugin/github/pull-commit-comparison?number=7&revision=abc returned HTTP 400
? 1
```

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
