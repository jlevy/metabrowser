---
type: is
id: is-01m8wpk9pvp8v6ckrqp4f5feqd
title: Prepare source-pinned hosted CLI make verify without local disk growth
kind: task
status: in_progress
priority: 1
version: 8
spec_path: docs/project/specs/active/plan-2026-11-10-native-macos-app.md
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47010232916
    at: 2026-12-03T01:19:02.920Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47016841980
    at: 2026-12-03T02:06:35.227Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47019914457
    at: 2026-12-03T02:28:57.899Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8s3chqd6ywj42jg434p2gnj
hold: null
hold_until: null
created_at: 2026-12-03T00:59:15.034Z
updated_at: 2026-12-03T02:29:24.252Z
started_at: 2026-12-03T00:59:33.197Z
---
Prepare an isolated branch-only GitHub Actions verifier for a settled full CLI source SHA. Reuse current CI action, uv, Node, and official Ubuntu/Chrome bootstrap; keep the token read-only, the performance campaign on a separate runner, and product workflows untouched. The initial publication must remain inert until the release owner supplies the settled source pin. Preserve source/workflow/run identity, full make verify output, result, and artifact digests. No tag, release, or production restart.

## Notes

Prepared and published only the isolated diagnostic branch codex/hosted-cli-release-verify at 24c21e6742d275fea2145e0df01bcb61e2179b2b. Three files: branch-only workflow, immutable source parameter, and operating/evidence instructions. Source remains exactly hold. No PR, tag, release, production restart, product workflow change, or full verification was performed.

Hosted preparation run https://github.com/jlevy/metabrowser/actions/runs/47010232916 completed successfully at that exact commit. select-source job 143925874793 passed; verify job 143926081473 was explicitly skipped. Read the own job log: Ubuntu 26.04.1 LTS image 20261129.15.1, official Google Chrome 158.0.8127.88, 87 GiB free. This is preparation evidence, not a make verify pass.

Local scoped validation: parsed YAML; asserted exact diagnostic branch trigger, contents:read and held source; all 9 shell blocks pass bash -n; all 8 source-parameter positive/negative cases pass; 4 exact pipeline probes preserve make statuses 0/7/23 and log-capture failure 9. check_ci, check_supply_chain, public_hygiene, exact Flowmark 0.3.2, git diff --check and precommit codespell passed. All actions use reviewed full SHA pins; checkout/uv/Node bootstrap matches project CI and upload-artifact matches the existing native workflow. Confirmed setup-uv supports working-directory at its exact action pin. No actionlint/shellcheck claimed. Precommit Markdown hook excluded only after exact pinned formatting; pre-push quality excluded under the explicit instruction to avoid disk-heavy local validation. The full product suite has not run for this diagnostic preparation.

When the release owner supplies the settled full SHA, confirm the pinned bootstrap still matches that source, replace the sole hold line with its 40-character lowercase SHA, commit the parameter, and push this branch explicitly. A fresh separate hosted runner checks out exactly that source and runs the unmodified make verify target. The evidence archive contains manifest, source tree/workflow/run identity, complete log, make and log exit statuses, tools, timestamps, disk, final cleanliness and SHA256SUMS. The run summary includes artifact URL and archive SHA-256. Retrieve with gh run view --log and gh run download; preserve the downloaded evidence outside disposable scratch before hosted retention expires. This is source/run evidence, not signed publishing provenance.

Preparation is ready and deliberately held pending the parent's final release source. Performance campaign stays on its independent branch/runner.

The release owner supplied final landed source 541f4ddb73fc014fc868f09ecffc21ec10d5b3e7; GitHub's main ref matched it before dispatch. Diagnostic commit 0490061df6e25feaaa29d5f9a676b012e9e34eec changed only the source marker and launched https://github.com/jlevy/metabrowser/actions/runs/47016841980. Bootstrap and full lint passed. The parallel test tier then reported 105 failed, 11270 passed, 84 skipped, 1 xfailed in 726.61s. Later verify tiers did not run. The source remained exact and clean. Uploaded evidence artifact 15676888523 was downloaded durably and both archive digest and internal SHA256SUMS verified; archive SHA256 is 49d1b2360c635e77b4cd57cd38ced3221ac4a212ccaea19c8c99bbf3b2d10324.

The diagnostic driver placed TMPDIR under RUNNER_TEMP, inside Linux HOME, making displayed paths home-relative rather than the absolute fixture expectations. Reviewed all 105 failure sections: 97 show home-abbreviated assertions directly; the remaining eight are identity/header/progress path assertions with abbreviated output. No independent failure signature was found. Two representative unchanged present/checkout tests reproduced two failures inside HOME (4.32s), then two passes outside HOME (3.41s), using the existing local environment. Test and relevant present/home source files are identical between this prepared checkout and the selected release source. The KPress .venv setup concern did not occur.

With explicit release-owner direction, diagnostic-only commit 53b754d18b83879e99e8b0b71f993718bda4c8e3 now allocates TMPDIR with mktemp under /tmp, outside HOME, preserving upload storage and the unchanged exact source pin. All shell blocks, YAML, check_ci and diff checks passed. Corrected full stock make verify is running at https://github.com/jlevy/metabrowser/actions/runs/47019914457. No product, tests, publishing workflow, tag, release or user preview changed.

Durable ignored evidence is under .bench/cli-release-verify/541f4ddb73fc014fc868f09ecffc21ec10d5b3e7/ in the author workspace. The first failed run, archive, digest, complete log, manifest and representative probes are preserved; the corrected run has its own run-47019914457 subdirectory. Final verdict remains pending.
