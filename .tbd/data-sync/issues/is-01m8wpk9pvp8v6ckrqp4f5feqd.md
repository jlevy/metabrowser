---
type: is
id: is-01m8wpk9pvp8v6ckrqp4f5feqd
title: Prepare source-pinned hosted CLI make verify without local disk growth
kind: task
status: closed
priority: 1
version: 10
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
review: null
created_at: 2026-12-03T00:59:15.034Z
updated_at: 2026-12-03T03:10:04.901Z
started_at: 2026-12-03T00:59:33.197Z
closed_at: 2026-12-03T03:10:04.900Z
close_reason: Hosted stock make verify passed for exact landed source 541f4ddb73fc014fc868f09ecffc21ec10d5b3e7 in run 47019914457; complete source-bound evidence and verified artifact digests are archived durably, including the first diagnostic setup failure and its proven recovery.
resolution: null
duplicate_of: null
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

FINAL: corrected hosted stock make verify passed at https://github.com/jlevy/metabrowser/actions/runs/47019914457, verify job 143958804190 in 38m25s. Artifact manifest confirms requested and actual source 541f4ddb73fc014fc868f09ecffc21ec10d5b3e7, source tree cf25fc2b05975f760b613cee76b0dd6018c79a88, diagnostic workflow commit 53b754d18b83879e99e8b0b71f993718bda4c8e3, clean checkout after the gate, and make/log exit statuses 0/0.

Exact results: 11,375 parallel tests passed (84 expected platform/opt-in skips, 1 xfail); 84 serial tests passed (1 skip); 102 Chrome tests passed; all 169 golden files and 1,247 commands passed. All lint/type/format/parity checks passed. npm found 0 vulnerabilities; uv found no known vulnerabilities or adverse project statuses in 70 packages. Both sdist and wheel were built as 0.16.0.dev161+541f4dd; distribution inspection and isolated installed-wheel smoke tests passed. Only non-failing existing String.raw lint annotations appeared.

Successful artifact 15681420488 is retained as evidence.zip and extracted evidence/ under the durable run-47019914457 directory. Its archive SHA256, matched to GitHub metadata, is 30a8649590a0b8096d647b9d0fd5d91ed189948c253b0e63d49a7455caf16d5e. Every internal SHA256SUMS entry passed. validated-result.json pins all identities and the verified result. Full job log, tools and storage records are retained; the runner used Ubuntu 26, Python 3.13.14, uv 0.11.26, Node 24.18.0, Git 2.56.1 and official Chrome 158.0.8127.36, with 85 GiB free after the gate.

The first failed run and its artifact remain intact as setup-recovery evidence. Only the isolated diagnostic driver changed; tested source, product tests, publishing workflows, user preview, tags and release channels were untouched. The final source-specific full verification task is complete; release ownership remains with the parent.
