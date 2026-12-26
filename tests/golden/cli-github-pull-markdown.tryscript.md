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
  > fixture.log 2>&1
---
# Golden tests: a pull request’s text, rendered from the cache

`tests/github_pull_fixture.py` builds `home` before these commands run, as for
`cli-github-pull.tryscript.md`: a mirror of `https://github.com/octo/demo` and the
records of pull requests 7 to 10, each fetched once with a fake `gh` and a fixed clock.
Every command below answers from that cache, and `gh` is
`tests/fixtures/github-pull/no-gh/gh`, which fails every command.

## Test: the page’s text is Markdown rendered from the cached record

`pull-markdown` renders one text of the record through KPress in its sanitized mode: the
description (`body`), or one comment, review, or review comment by ID. The answer is the
record’s fetch time, the part, its rendered HTML, and the manifest of KPress’s
stylesheets, the same for every text.

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/home metab api '/api/plugin/github/pull-markdown?number=7&part=body' -C https://github.com/octo/demo/pull/7
selection: pull-request
pin: 85fcb2fa9e77eb5db485ffef445cbbc645d6db4a (pull request 7 head)
pull_request: 7 (open; fetched 2026-09-17T12:00:00Z by gh:octo-reader)
api: /api/plugin/github/pull-markdown?number=7&part=body
status: 200
{
  "number": 7,
  "fetched_at": "2026-09-17T12:00:00Z",
  "record_revision": "dade9f3faf6b6e041c070b8754f348a1c088df0b1dc467c3761acc88c9fc5e98",
  "part": "body",
  "html": "\n<div><div><p>The app counts to one.</p>\n<p>This teaches it <strong>two</strong>.</p></div></div>",
  "assets": {
    "schema_version": "kpress-asset-manifest-v2",
    "assets": [
      {
        "id": "css/style-tokens.css",
        "kind": "package",
        "path": "css/style-tokens.css",
        "mode": "hosted",
        "media_type": "text/css",
        "content_hash": "8efb2fa07a0a0370",
        "output_path": "css/style-tokens.css",
        "public_url": "/kpress-static/@d5d8f1b526343e97/v0.3.12/css/style-tokens.css",
        "entry_point": true,
        "loading": "stylesheet"
      },
      {
        "id": "css/syntax.css",
        "kind": "package",
        "path": "css/syntax.css",
        "mode": "hosted",
        "media_type": "text/css",
        "content_hash": "807cf5be35b5a8dd",
        "output_path": "css/syntax.css",
        "public_url": "/kpress-static/@d5d8f1b526343e97/v0.3.12/css/syntax.css",
        "entry_point": true,
        "loading": "stylesheet"
      },
      {
        "id": "css/document.css",
        "kind": "package",
        "path": "css/document.css",
        "mode": "hosted",
        "media_type": "text/css",
        "content_hash": "bc14c4d38a7a4d65",
        "output_path": "css/document.css",
        "public_url": "/kpress-static/@d5d8f1b526343e97/v0.3.12/css/document.css",
        "entry_point": true,
        "loading": "stylesheet"
      },
      {
        "id": "css/components.css",
        "kind": "package",
        "path": "css/components.css",
        "mode": "hosted",
        "media_type": "text/css",
        "content_hash": "dd7a6187fed676c7",
        "output_path": "css/components.css",
        "public_url": "/kpress-static/@d5d8f1b526343e97/v0.3.12/css/components.css",
        "entry_point": true,
        "loading": "stylesheet"
      },
      {
        "id": "css/print.css",
        "kind": "package",
        "path": "css/print.css",
        "mode": "hosted",
        "media_type": "text/css",
        "content_hash": "8a8f7b928ad6be2f",
        "output_path": "css/print.css",
        "public_url": "/kpress-static/@d5d8f1b526343e97/v0.3.12/css/print.css",
        "entry_point": true,
        "loading": "stylesheet"
      },
      {
        "id": "css/print-fonts.css",
        "kind": "package",
        "path": "css/print-fonts.css",
        "mode": "hosted",
        "media_type": "text/css",
        "content_hash": "f4a0751b8416f372",
        "output_path": "css/print-fonts.css",
        "public_url": "/kpress-static/@d5d8f1b526343e97/v0.3.12/css/print-fonts.css",
        "entry_point": true,
        "loading": "stylesheet"
      },
      {
        "id": "css/mono-planetaire-400-normal.css",
        "kind": "package",
        "path": "css/mono-planetaire-400-normal.css",
        "mode": "hosted",
        "media_type": "text/css",
        "content_hash": "9a5f82ca54019902",
        "output_path": "css/mono-planetaire-400-normal.css",
        "public_url": "/kpress-static/@d5d8f1b526343e97/v0.3.12/css/mono-planetaire-400-normal.css",
        "entry_point": true,
        "loading": "stylesheet"
      },
      {
        "id": "css/mono-planetaire-700-normal.css",
        "kind": "package",
        "path": "css/mono-planetaire-700-normal.css",
        "mode": "hosted",
        "media_type": "text/css",
        "content_hash": "c5232ad5d38dc5a6",
        "output_path": "css/mono-planetaire-700-normal.css",
        "public_url": "/kpress-static/@d5d8f1b526343e97/v0.3.12/css/mono-planetaire-700-normal.css",
        "entry_point": true,
        "loading": "stylesheet"
      },
      {
        "id": "css/mono-planetaire-400-italic.css",
        "kind": "package",
        "path": "css/mono-planetaire-400-italic.css",
        "mode": "hosted",
        "media_type": "text/css",
        "content_hash": "34bd1d5b7aa5a794",
        "output_path": "css/mono-planetaire-400-italic.css",
        "public_url": "/kpress-static/@d5d8f1b526343e97/v0.3.12/css/mono-planetaire-400-italic.css",
        "entry_point": true,
        "loading": "stylesheet"
      },
      {
        "id": "css/mono-planetaire-700-italic.css",
        "kind": "package",
        "path": "css/mono-planetaire-700-italic.css",
        "mode": "hosted",
        "media_type": "text/css",
        "content_hash": "8fe04148a6caac2d",
        "output_path": "css/mono-planetaire-700-italic.css",
        "public_url": "/kpress-static/@d5d8f1b526343e97/v0.3.12/css/mono-planetaire-700-italic.css",
        "entry_point": true,
        "loading": "stylesheet"
      }
    ]
  }
}
? 0
```

A part the record does not hold, or one that is not a part’s name, is refused.

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/home metab api '/api/plugin/github/pull-markdown?number=7&part=review/1' -C https://github.com/octo/demo/pull/7
selection: pull-request
pin: 85fcb2fa9e77eb5db485ffef445cbbc645d6db4a (pull request 7 head)
pull_request: 7 (open; fetched 2026-09-17T12:00:00Z by gh:octo-reader)
api: /api/plugin/github/pull-markdown?number=7&part=review/1
status: 404
{
  "error": "the record has no such part",
  "code": "unknown_part"
}
Error: /api/plugin/github/pull-markdown?number=7&part=review/1 returned HTTP 404
? 1
```

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/home metab api '/api/plugin/github/pull-markdown?number=7&part=../body' -C https://github.com/octo/demo/pull/7
selection: pull-request
pin: 85fcb2fa9e77eb5db485ffef445cbbc645d6db4a (pull request 7 head)
pull_request: 7 (open; fetched 2026-09-17T12:00:00Z by gh:octo-reader)
api: /api/plugin/github/pull-markdown?number=7&part=../body
status: 400
{
  "error": "name a part of the pull request",
  "code": "invalid_part"
}
Error: /api/plugin/github/pull-markdown?number=7&part=../body returned HTTP 400
? 1
```

With no record cached there is nothing to render, and the answer says so.

```console
$ METABROWSER_CONFIG_DIR=$PWD/config METABROWSER_CACHE_DIR=$PWD/home metab api '/api/plugin/github/pull-markdown?number=14&part=body' -C https://github.com/octo/demo/pull/14
selection: pull-request
pin: c691256511d05858850bc7684ae062fea0d41132 (default branch topic)
pull_request: 14 (not opened: pull request 14 of https://github.com/octo/demo: gh exited 1 without an HTTP response (gh_failed); the pin is the default branch)
api: /api/plugin/github/pull-markdown?number=14&part=body
status: 404
{
  "error": "This pull request has not been loaded.",
  "code": "not_cached"
}
Error: /api/plugin/github/pull-markdown?number=14&part=body returned HTTP 404
? 1
```
