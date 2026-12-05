# CLI Input-Cadence Diagnostic

Status: locally prepared and mock-tested; no browser campaign launched by this bundle’s
author. The [protocol](PROTOCOL.md) is a diagnostic plan under `mb-guj3`. The exp-152
release hold and its qualification thresholds remain unchanged.

This self-contained directory consumes the same installed environments, public corpus,
Chrome executable, and wheel attestations as verified run
[47443952084](https://github.com/jlevy/metabrowser/actions/runs/47443952084). It needs
no sibling diagnostic directory.
[Provenance](provenance.json) pins the copied sources;
[the launch contract](launch-contract.json) defines the crossed schedule.

From this directory, prepare and check the bundle:

```shell
node prepare.cjs
node smoke.cjs
node smoke_campaign.cjs
node smoke-dephased.cjs
uv run --no-project --offline --python "$DIAG_SUPPORT/candidate-env/bin/python" python smoke_replay.py
uv run --no-project --offline --python "$DIAG_SUPPORT/candidate-env/bin/python" python smoke_empty_observer.py
```

The operator supplies task-specific `TMPDIR`, `UV_CACHE_DIR`, and `CARGO_TARGET_DIR`,
the frozen runtime versions, and a fresh durable evidence directory.
`DIAG_SUPPORT` must contain `project-10`, `control-env`, `candidate-env`,
`control.wheel-path`, and `candidate.wheel-path`, as in the successful campaign.
No installation or corpus generation occurs in this launcher.

```shell
node campaign.cjs --support "$DIAG_SUPPORT" --output "$DIAG_EVIDENCE" --chrome "$DIAG_CHROME"
```

The launcher runs capability capture, then the fixed sequential schedule.
It retains partial evidence and stops on failure; it never replaces an observation.
Outputs include `campaign.json`, `comparison.json`, per-capture `.dephased.json`,
`.json.cadence.json`, all native receipts, the independent observer replay, raw bounded
traces, browser network timings, server phases, and operational logs.
Source and evidence must remain outside disposable scratch.

Expected measurement time on the previous runner is roughly five minutes plus setup,
native replay, corpus verification, and any bounded quiet waits.
The maximum quiet wait is inherited from the original launcher and can dominate this
estimate. A failed frame fit or failed phase spread retains the capture and refuses that
inference; it does not trigger a replacement run.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
