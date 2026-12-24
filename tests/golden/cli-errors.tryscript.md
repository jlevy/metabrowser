---
sandbox: true
path:
  - ../../.venv/bin
env:
  TERM: "dumb"
  TZ: "UTC"
  METABROWSER_PLUGINS_DIRS: ""
---
# Golden tests: usage errors

The usage-error matrix for the subcommand `metab` CLI: unknown commands, unknown
options, missing required targets, extra arguments, value validation, and operational
refusals. Usage errors report on stderr with the failing command’s usage line and
`--help` pointer, and exit 2, so commands merge streams with `2>&1`.

## Test: bare directory path is not a subcommand

```console
$ metab . 2>&1
Usage: metab [OPTIONS] COMMAND [ARGS]...
Try 'metab --help' for help.

Error: No such command '.'.
? 2
```

## Test: unknown option on a subcommand points to that subcommand’s help

```console
$ metab walk . --port 9000 2>&1
Usage: metab walk [OPTIONS] [TARGET]
Try 'metab walk --help' for help.

Error: No such option: --port (Possible options: --color, --format, --path)
? 2
```

## Test: serve requires a target

```console
$ metab serve --no-open 2>&1
Usage: metab serve [OPTIONS] [TARGET]
Try 'metab serve --help' for help.

Error: Missing argument 'TARGET'. Pass a directory, file, or URL (e.g. `metab serve .`), or use `metab logs`.
? 2
```

## Test: walk requires a target

```console
$ metab walk 2>&1
Usage: metab walk [OPTIONS] [TARGET]
Try 'metab walk --help' for help.

Error: Missing argument 'TARGET'. Pass a directory, file, or URL (e.g. `metab walk .`), or use `metab logs`.
? 2
```

## Test: fetch requires a URL

```console
$ metab fetch 2>&1
Usage: metab fetch [OPTIONS] URL
Try 'metab fetch --help' for help.

Error: Missing argument 'URL'.
? 2
```

## Test: check requires a target

```console
$ metab check 2>&1
Usage: metab check [OPTIONS] [TARGET]
Try 'metab check --help' for help.

Error: Missing argument 'TARGET'. Pass a directory, file, or URL (e.g. `metab check .`), or use `metab logs`.
? 2
```

## Test: plugins list rejects extra arguments

```console
$ metab plugins list . 2>&1
Usage: metab plugins list [OPTIONS]
Try 'metab plugins list --help' for help.

Error: Got unexpected extra argument(s) (.)
? 2
```

## Test: remote requires a path when only host is given

```console
$ metab remote vm 2>&1
Usage: metab remote [OPTIONS] HOST [PATH]
Try 'metab remote --help' for help.

Error: Missing remote directory PATH. Pass `metab remote <host> <path>` or `metab remote <host>:<path>`.
? 2
```

## Test: remote rejects conflicting host:path and second PATH

```console
$ metab remote vm:/runs /other 2>&1
Usage: metab remote [OPTIONS] HOST [PATH]
Try 'metab remote --help' for help.

Error: Pass either `HOST:PATH` or `HOST PATH`, not both.
? 2
```

## Test: invalid --format value on walk

```console
$ metab walk . --format xml 2>&1
Usage: metab walk [OPTIONS] [TARGET]
Try 'metab walk --help' for help.

Error: Invalid value for --format: 'xml' is not one of text, json, yaml
? 2
```

## Test: invalid --port value on serve

```console
$ metab serve . --port 0 2>&1
Usage: metab serve [OPTIONS] [TARGET]
Try 'metab serve --help' for help.

Error: Invalid value for '--port': 0 is not in the range 1<=x<=65535.
? 2
```

## Test: invalid --color value

```console
$ metab --color bogus --version 2>&1
Usage: metab [OPTIONS] COMMAND [ARGS]...
Try 'metab --help' for help.

Error: Invalid value for --color: 'bogus' is not one of auto, always, never
? 2
```

## Test: nonexistent serve target fails cleanly

```console
$ metab serve ./missing --no-open 2>&1
Error: [CWD]/missing is not a directory
? 1
```

## Test: an https source is not walked

```console
$ metab walk https://example.com/owner/repo.git 2>&1
Error: `metab walk` runs the filesystem inventory walker, and a Git source has no filesystem to walk (https://example.com/owner/repo.git). Read a pinned tree with `metab api '/api/tree?depth=N' -C <url>`, or walk a local directory.
? 1
```

## Test: ssh is not acquired by fetch

```console
$ metab fetch ssh://git@example.com/owner/repo.git 2>&1
Error: ssh Git sources are not acquired yet (ssh://git@example.com/owner/repo.git)
? 1
```

## Test: ssh api does not acquire

```console
$ metab api /api/cache/layout -C ssh://git@example.com/owner/repo.git 2>&1
Error: ssh Git sources are not acquired yet (ssh://git@example.com/owner/repo.git)
? 1
```

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
