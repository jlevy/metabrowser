---
type: is
id: is-01m8x1nm1dnmn0s5hr86de704s
title: Verify published CLI 0.16.0 and fresh project-local skill installation
kind: task
status: closed
priority: 1
version: 7
spec_path: docs/dev-publishing.md
refs:
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47039008960
    at: 2026-12-03T05:01:14.600Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8s3chqd6ywj42jg434p2gnj
hold: null
hold_until: null
review: null
created_at: 2026-12-03T04:12:45.484Z
updated_at: 2026-12-03T08:07:51.283Z
started_at: 2026-12-03T04:15:50.030Z
closed_at: 2026-12-03T05:01:15.035Z
close_reason: "Independent hosted docs/publishing steps 8–10 passed for approved CLI 0.16.0 source: public metadata and file hashes, three pinned invocations, doctor, exact reviewed Skill installer and copied project-local skill bytes/policy. All artifact hashes and source identities verified and archived durably."
resolution: null
duplicate_of: null
---
Run independent hosted post-publication metadata/files, all three pinned CLI invocations and doctor, and approved-source project-local Skill installation with reviewed skills 1.9.0. Verify source/tag identity, PyPI SHA256, npm SRI/cool-off, installed bytes and runner policy. Keep diagnostic changes off main and retain durable evidence; no local heavy installs or release mutations.

## Notes

Prepared independent hosted post-publication protocol on codex/cli-0160-postpublication-checks, exact local head 2ad4169b34ec02277e1f574fb64d3fb4e86ca952. It changes only .github/cli-postpublication-check.py and its diagnostic workflow; no main/product/publishing workflow changes. Scope is docs/publishing.md steps 8–10 for approved release 0.16.0 at 86902f246ac4d6b2ca93155d17d38fd1f3d42bb6.

Checks include exact source/tag and public GitHub release identity; AGPL/Python classifiers/range/README/source-and-issue links from published PyPI metadata against approved source; downloads and verifies every PyPI file SHA256 and size; runs all three documented pinned help invocations, exact metab 0.16.0 --version and parsed --doctor --json, with a package-scoped first-party cool-off exception and refreshed package metadata. Fresh skills@1.9.0 installer must clear the 14-day UTC cutoff and match the reviewed SHA512 SRI, both its registry tarball and installed lock. It uses repository npm config with scripts disabled, approved git archive, a fresh project, --agent codex --yes --copy, cmp for installed SKILL.md files, and an explicit local-metab/uvx-latest runner-policy check.

Scoped checks passed: Python AST and negative guard, YAML, all shell blocks, exact branch/read-only-token guards, Ruff format/lint, codespell, check_ci, check_supply_chain and git diff --check. No local environments or package installations created. Actual package/installer downloads and smoke commands run only hosted; local records are compact orchestration/evidence under ignored .bench/cli-postpublication/0.16.0/.

Publication run 47033347281 is still executing its full release gate and PyPI returns 404 for 0.16.0. Diagnostic push is held until public metadata appears so the smoke is a real post-publication check rather than an expected propagation failure. Parent is monitoring publication; this agent owns the independent smoke through final artifact verification. No duplicate full make verify, tags, release mutation, or user preview.

COMPLETE: independent hosted post-publication run https://github.com/jlevy/metabrowser/actions/runs/47039008960 passed in 33s, job 144022334031, diagnostic source 86f31aa0a6066435b5543e64ad425e701c2ad51e. Exact approved release/tag/source 86902f246ac4d6b2ca93155d17d38fd1f3d42bb6 and raw decoded release-note SHA256 6cb4f589ed2d0ae113d308b9e4531a394a8032ce6b4a608e53b1478dfe7c02ed matched; source remained clean.

PyPI metadata matches source: AGPL-3.0-or-later, Python range/classifiers, README, homepage/repository/documentation/issues links. Both downloaded files matched PyPI hashes and sizes: metabrowser-0.16.0-py3-none-any.whl, 5700255 bytes, SHA256 4187401ec5a87f78d3727206bfedc311e39b09a247420e79fa15facccff99795; metabrowser-0.16.0.tar.gz, 17447477 bytes, SHA256 55b63dab1e7448d7d2a315f7b22a690e53296aa1f5d3cd11a911a4dee0495039.

All three exact docs/publishing.md pinned --help invocations passed, refreshing metabrowser metadata and exempting only that first-party release from the dependency cool-off. Exact version output was metab 0.16.0. --doctor --json exited zero with ok:true, plugin_count:18, problems:[]. The fresh Ubuntu runner has no macOS app or signed-in user GitHub account; these are not claimed tested. The documented base package commands report the pure SoftSchema parser because they request no accelerator extra; the parent owns global macOS installation and verified its doctor separately.

Fresh project-local Skill install passed using exact skills 1.9.0. Registry publication 2026-11-16T10:30:48.447Z preceded the precise 14-day cutoff 2026-11-19T04:58:05.900953Z. Downloaded installer and package-lock both matched reviewed SRI sha512-8p27fa6SnpDLrGIpqbhNIHg8+uukR2lg/0qDoKPk85pU3/zyXiU67tEjvXHLrzybBefIAWpWZ2Oc+enlvSSVqg==. Installation used approved git archive, repository npm configuration with lifecycle scripts disabled, a fresh project, and --agent codex --yes --copy. Installed SKILL.md at /tmp/mb-postpublication.6tBUpwHs/tmp/postpublication-xs2u4ap6/project/.agents/skills/metabrowser/SKILL.md matched cmp exactly; SHA256 523276f55b8a76d49073e20adcc36b4deb305afa269e21bf980a49911c92bdf8. Local metab preference and uvx metabrowser@latest fallback policy remain intact.

Artifact 15687266638 is preserved under durable ignored .bench/cli-postpublication/0.16.0/run-47039008960/. The archive digest matches GitHub: SHA256 21c3ce055324de38636e4751bf2c5a048a8e67effeab1e2ac528291359454076. All 50 internal SHA256SUMS verified while streaming package members, without expanding duplicate package files on the Mac. All 20 recorded command exits are zero. validated-result.json, full job log, raw metadata, installer lock, command outputs and parsed doctor evidence are retained.

Publication was delayed only by a local native Lefthook launcher hang before hooks executed (first a stale external-drive path, then the local binary). Stopped only owned push/hook processes. Parent explicitly authorized process-scoped LEFTHOOK=0 for exact diagnostic push 86f31aa only: the sole configured pre-push quality command was already excluded and precommit/static checks had passed. No shared hook/config edits, product changes, extra full verification, tags, release mutation, or user preview occurred.
