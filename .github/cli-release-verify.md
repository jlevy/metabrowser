# Hosted CLI Release Verification

This diagnostic runs the settled release source through the repository’s complete
`make verify` target on a fresh GitHub-hosted Ubuntu runner with official Chrome.
It stays on `codex/hosted-cli-release-verify`; it is not a product workflow or a release
publisher. The performance campaign has its own workflow and runner.

The initial `.github/cli-release-verify-source` contains `hold`. A successful held run
validates preparation only: its `verify` job is skipped and no full test run occurs.
Do not replace `hold` until the release owner supplies the settled full source SHA.

## Launch

On this diagnostic branch, put the supplied 40-character lowercase commit SHA on the
only line of `.github/cli-release-verify-source`, commit that one change, and push this
branch explicitly. That push launches the verifier; no workflow dispatch, tag, pull
request, or release is required.
An invalid parameter fails before source checkout.
Only this branch and changes to its workflow or source parameter trigger it.

The source checkout is pinned to that SHA and includes history for the package version.
The job uses the current `ci.yml` checkout, uv, and Node pins, with local caches on its
fresh runner and a read-only token.
Before arming a later source, confirm those pins still match that source’s CI bootstrap.

## Evidence

The run must finish successfully with its `verify` job executed.
Its artifact is named `cli-verify-<source-sha>-<run-attempt>` and contains:

- `manifest.json`: requested and actual source commits, source tree, diagnostic workflow
  commit, run identity, command, outcome, runner image, and final source cleanliness.
- `verify.log` and `exit-status.json`: the full gate output and both the gate and log
  capture exit statuses.
- Tool versions, before/after disk reports, timestamps, final Git status, and
  `SHA256SUMS`.

The upload step records the archive digest and artifact link in the run summary.
Retrieve the log and artifact with the GitHub CLI:

```shell
gh run view <run-id> --log
gh run download <run-id> --name cli-verify-<source-sha>-<run-attempt> --dir <durable-evidence-directory>
```

Verify `SHA256SUMS` in the downloaded directory and compare the manifest’s requested and
actual commits with the supplied release pin.
Record the source, workflow commit, run, artifact digest, and verdict on the release
bead. Archive evidence outside disposable scratch before its GitHub retention expires.
This manifest binds evidence to the source and run; it is not a signed publishing or
provenance attestation.

The workflow preserves failure output and does not retry or hide a failed gate.
It does not build the native app, alter product workflows, publish a package, or create
a tag. The full interpreter matrix and the native release have their own gates.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
