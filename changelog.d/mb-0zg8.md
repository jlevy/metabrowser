- **CLI-first Cloud Status and Event Log rows:** Remote-scoped live views
  (`filter=network` and remote-only `traffic=` queries) now promote actual `gh` and
  upstream `git` CLI invocations directly to top-level rows with plain domain semantics
  instead of hiding them under internal Python job wrappers like `pull_cores._prepare`,
  while revealing full caller provenance (job label, Python job name, parent request,
  and slot wait) inside each row’s expanded details
  ([CLI-First Event Log Rows](docs/design-system.md#cli-first-event-log-rows)).

- **Full untruncated CLI arguments with secret-only redaction:** Event log recording for
  `gh` and `git` subprocesses now preserves non-secret fields, headers, `--jq` filters,
  and full GraphQL queries (raising `MAX_LINE_BYTES` to fit the largest batched GraphQL
  queries without `…` truncation) while continuing to redact tokens, URL credentials,
  and sensitive headers or fields such as `Authorization`, `Cookie`, `X-Api-Key`,
  `token`, `password`, and `secret` (`mb-0zg8`).
