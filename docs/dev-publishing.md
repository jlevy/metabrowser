# Publishing

The Python package and the native macOS app have independent versions, tags, and release
notes. Either product can ship on its own.
See [Release Notes](#release-notes).

- **Python package.** The [release checklist](#release-checklist) publishes the CLI from
  a `v` tag through `publish.yml` and PyPI trusted publishing.
  Keep long-lived PyPI tokens out of the repository.
- **Native app.** The [macOS app checklist](#app-release-checklist) covers a `macos-v`
  tag and a signed, notarized disk image built and drafted automatically in CI, verified
  on a physical Mac, and published with `--latest=false`.

## Agent-Operated Releases

For a Python package release, the coding agent lands the release-preparation pull
request, runs the rehearsal and readiness checks, creates the immutable `vX.Y.Z` tag on
GitHub, watches `publish.yml` publish and verify the package on PyPI, creates the public
GitHub release with `--verify-tag`, and runs post-release verification.
The maintainer reviews the release and controls the platform entitlements.

Record the reviewed, gated full commit SHA as `RELEASE_COMMIT` before requesting
approval. Obtain approval for that exact commit and the complete release notes.
A branch name can advance after approval, so always use the recorded SHA when rehearsing
or creating the tag.

Before publication, confirm the version tag is absent or resolves to that approved
commit. Stop if an existing tag resolves elsewhere.
If any preflight check cannot be completed, do not publish.

The Python release pipeline runs on `v*` tags.
App tags use `macos-v*`.

1. `plan` (`devtools/release_plan.py validate-tag`) validates strict semver `vX.Y.Z`,
   exact match with `metabrowser.__version__`, ancestry on `origin/main`, a non-empty
   `## X.Y.Z` section in `CHANGELOG.md`, macOS app-contract version rules against the
   previous `v*` tag, empty `[tool.uv.sources]`, and clean documentation pins.
2. `gate` calls `.github/workflows/_release-gate.yml` (`contents: read`,
   `cache-mode: none`): parallel full Tier 4 verification (lint + audit, demo, 4-Python
   `unit`/`goldens`/`serial`/`chrome`, all three pinned `admitted-git` releases,
   `macos-26` `make test-macos`) plus build-once wheel/sdist packaging that writes and
   verifies `dist/artifact-manifest.json` and `dist/SHA256SUMS`.
3. `publish-pypi` is the only job holding `environment: pypi` and `id-token: write`
   (zero `contents: write`); it re-verifies every artifact SHA-256 against the manifest,
   checks PyPI for idempotent retries (`absent` publishes; `matches` skips upload;
   `conflict` fails closed), and runs `uv publish --trusted-publishing always`.
4. `verify-pypi` runs clean PyPI smoke tests (`--refresh-package metabrowser`) and
   verifies the published digests.
   Its `release-evidence.json` records the initial PyPI state, final match and exact
   smoke commands.

Create the tag through the GitHub API (never `git push --tags`):

```shell
gh api repos/jlevy/metabrowser/git/refs \
  -f ref=refs/tags/vX.Y.Z -f sha="$RELEASE_COMMIT"
```

Once `Publish to PyPI` (`publish.yml`) completes green on PyPI, create the public GitHub
release on that verified tag:

```shell
gh release create vX.Y.Z --verify-tag --title "CLI vX.Y.Z" --notes-file <notes>
```

`.claude/scripts/ensure-gh-cli.sh` installs a checksum-pinned `gh` and authenticates
from the session’s `GH_TOKEN`, which must carry `contents: write`. In proxied remote
sessions, route GitHub hosts directly with `NO_PROXY` before running the script — the
session’s HTTPS relay can intercept GitHub with its own 403 even when the environment’s
egress policy allows it; `gh` honors `NO_PROXY` natively.
Run `tbd shortcut setup-github-cli` for the verified recipe and the diagnostic decision
tree. Never add `workflow_dispatch` to `publish.yml` (the supply-chain check rejects it)
and never create tags from workflow `GITHUB_TOKEN` credentials, whose events do not
trigger workflows.

## Testing and Rehearsing the Release Process Safely

Rehearse the product you plan to release at the candidate’s full commit SHA on `main`.
The rehearsal workflows hold no publication or Apple signing credentials.
They validate the candidate’s files at that SHA even if `main` has advanced.

```shell
# For a CLI release, run the cache-free gate and isolated wheel probes.
gh workflow run release-rehearsal.yml --ref main -f commit_sha="$RELEASE_COMMIT"

# For an app release, run native CI if the push skipped its path filters.
gh workflow run macos-app.yml --ref main -f commit_sha="$RELEASE_COMMIT"

# Rehearse the app tests and ad hoc disk image separately.
gh workflow run macos-release-rehearsal.yml --ref main -f commit_sha="$RELEASE_COMMIT"
```

Wait for the relevant workflows to pass.
Run the matching check from a clean checkout with an up-to-date `origin/main` and `gh`
access to Actions artifacts.

```shell
make release-check RELEASE_CHECK_FLAGS="--product python --version X.Y.Z --commit $RELEASE_COMMIT --require-rehearsal"
make release-check RELEASE_CHECK_FLAGS="--product macos --commit $RELEASE_COMMIT --require-rehearsal"
```

Both checks require a successful `ci-ok` job for the push to `main`. The app also
requires native CI at that commit.
The checker verifies the evidence archive against the Actions digest and matches its
product, mode, input SHA, checked-out SHA, artifact records and run attempt.
An earlier dispatch can qualify the commit even if a newer one tested another commit.
If the evidence expires, repeat the rehearsal.
Omit `--require-rehearsal` for an initial diagnostic run only.

The Python build passes its manifest digest and build attempt to later jobs separately
from the distributions.
Before promotion, those jobs verify the fetched version tag, checkout, package names and
versions, file sizes and checksums.
After publication the PyPI files must match those same digests.
On a retry, rerun the failed jobs to reuse the verified build.

## What Must Be Checked Before Every Release

[Rehearse the candidate](#testing-and-rehearsing-the-release-process-safely) at
`RELEASE_COMMIT` and require the matching readiness check to pass with
`--require-rehearsal`. Use the checklist for the product being tagged.

| Product | Before tagging |
| --- | --- |
| [CLI](#before-tagging-the-cli) | Use `--product python --version X.Y.Z`. Require the cache-free [release gate](../.github/workflows/_release-gate.yml), `CHANGELOG.md` and macOS app-contract readiness, inspect the rehearsed wheel, compare performance and check upgrades. |
| [macOS app](#app-release-checklist) | Use `--product macos`. Require native CI and the [app rehearsal](../.github/workflows/macos-release-rehearsal.yml), then check the app with its published CLI minimum. |

For either product, review Nightly’s `live-github` job.
Confirm it passed public reads and refused to publish reader data with the Actions
installation token.
Then run the [signed-in GitHub checks](dev-e2e-testing.md#test-tiers)
from the rehearsed checkout with `gh` signed in as a user.

```shell
make test-live-github
```

Record both results with `RELEASE_COMMIT` before tagging.
The readiness report treats Nightly failures as warnings and cannot verify the local
sign-in.

## First-Time PyPI Setup

Create a pending trusted publisher for:

- PyPI project: `metabrowser`;
- GitHub owner: `jlevy`;
- GitHub repository: `metabrowser`;
- workflow: `publish.yml`;
- environment: `pypi`.

The repository must be public before the first trusted-publisher release if required by
the selected PyPI configuration.
Confirm the repository’s public-hygiene gate is green before changing visibility.

## Release Checklist

### Before Tagging the CLI

1. Update local `main` and confirm the worktree is clean.

2. Run the complete gate:

   ```shell
   make verify
   ```

3. Compare the candidate with the previous published release using the
   [previous-release performance loop](../explorations/performance-loop/README.md#comparing-a-candidate-with-the-previous-release).
   Record the ranges and verdict in a committed experiment and regenerate the
   performance report. Every candidate run must pass the hard responsiveness and
   correctness gates, and a repeatable wrong-way metric blocks the release until it is
   fixed or explicitly accepted.
   For the first release, record a baseline instead.

   On a machine that has not run the loop before, build the corpus first — it is
   gitignored and machine-local, so a fresh checkout has none:
   [Building the corpus](../explorations/performance-loop/README.md#building-the-corpus).
   Label the runs with the experiment number rather than `release` or `candidate`; a
   label reused from an earlier round pools across corpora, and `compare` will refuse
   it.

   An intended change to a response makes the backend comparison report `valid: false` —
   a schema bump moves `tallies`, and the harness cannot know it was deliberate.
   Read `equivalence`: differing rows is a regression until shown otherwise, and
   differing tallies confined to what the changelog describes is the explicit acceptance
   this step allows.

4. Review changes since the previous `v*` tag
   (`git log --first-parent <prev-tag>..HEAD`, path-scoped diffs across `src/`,
   `skills/`, and `docs/`, and referenced `tbd` beads), choose a semantic version
   ([Choosing a Version](#choosing-a-version)), verify the macOS app-contract version
   rule directly against the previous tag, and draft the `## X.Y.Z` section in
   `CHANGELOG.md` in the release-preparation pull request:

   ```shell
   uv --config-file uv.toml run --frozen python -m devtools.check_app_contract \
     check-release --version X.Y.Z
   ```

   Exercise editorial judgment following `tbd guidelines release-notes-guidelines` and
   [Release Notes](#release-notes): consolidate multi-PR work into concise, scannable,
   human- and agent-friendly bullets grouped under `### Features`, `### Fixes`,
   `### Performance`, `### Guidelines and Content`, and `### Documentation` (omitting
   empty sections), excluding unreleased regressions and internal-only churn.

5. Once that lands, record the full SHA as `RELEASE_COMMIT` and complete the
   [rehearsal, readiness and live checks](#what-must-be-checked-before-every-release)
   (passing `--version X.Y.Z` to `make release-check` so `CHANGELOG.md` and the macOS
   app-contract version rules are checked against the previous `v*` tag).
   Download `release-dist` from the successful Python rehearsal.
   Match the wheel’s checksum to the rehearsal evidence and install it in a clean
   environment. The rehearsed wheel may carry a development version.
   The tag workflow builds the release version later.

6. Compare the candidate’s `metab docs installation`, `metab docs cli` and
   `metab docs plugins` with the manuals at that commit.
   Check `metab open`, `metab doctor` and `metab docs`. Review the
   [walkthrough screenshots](guide-ui-walkthrough.md) against the running browser UI on
   public or synthetic examples and run the
   [macOS hand checks](project/qa/qa-macos-app-hand-checks.md) with the candidate CLI.

7. Test an upgrade from the previous published version to the rehearsed wheel.
   Start with a disposable cache populated by the previous version.
   Check pull requests, issues and activity offline before the upgrade, after it, after
   restart and again with the previous CLI. Keep the older plugin environment available
   and check the [SDK migration](plugin-sdk-reference.md#the-sdk-version) before
   announcing compatibility.
   Record the versions tested and the
   [rollback procedure](guide-installation.md#upgrade-and-roll-back).

### Publish the CLI

1. After approval of the exact commit and notes, verify the tag is absent (or already
   resolves to `RELEASE_COMMIT`) and create tag `vX.Y.Z` at `RELEASE_COMMIT` via
   `gh api`:

   ```shell
   gh api repos/jlevy/metabrowser/git/refs \
     -f ref=refs/tags/vX.Y.Z -f sha="$RELEASE_COMMIT"
   ```

   Creating the `vX.Y.Z` tag triggers `publish.yml` (`plan` → cache-free parallel
   `_release-gate.yml` → isolated `publish-pypi` → `verify-pypi`).

2. Watch the `Publish to PyPI` workflow through completion, then create the public
   GitHub Release on that verified tag:

   ```shell
   gh release create vX.Y.Z --verify-tag --title "CLI vX.Y.Z" --notes-file <notes>
   ```

   If `publish.yml` fails after PyPI upload (for example during CDN propagation in
   `verify-pypi`), rerunning the workflow is safe: `devtools/release_plan.py pypi-state`
   detects identical SHA-256 digests on PyPI, skips re-uploading, and runs
   `verify-pypi`, while failing closed if PyPI holds differing digests.

### After Publication

1. Verify the published metadata and files on PyPI, including the AGPL license, Python
   classifiers, source and issue links, and release notes.

2. Run isolated smoke tests against the released version.
   As in the [publish workflow](../.github/workflows/publish.yml), exempt only the
   reviewed Metabrowser release from the cool-off and refresh its package metadata on
   each probe. Dependencies retain the configured cool-off.

   ```shell
   release_version=X.Y.Z
   release_bound="$(date -u +%Y-%m-%d)T23:59:59Z"
   uv --config-file uv.toml tool run \
     --refresh-package metabrowser \
     --exclude-newer-package "metabrowser=$release_bound" \
     "metabrowser@$release_version" --help
   uv --config-file uv.toml tool run \
     --refresh-package metabrowser \
     --exclude-newer-package "metabrowser=$release_bound" \
     --from "metabrowser==$release_version" metab --help
   uv --config-file uv.toml tool run \
     --refresh-package metabrowser \
     --exclude-newer-package "metabrowser=$release_bound" \
     --from "metabrowser==$release_version" metabrowser --help
   ```

3. Verify a fresh, project-local installation of the bundled Agent Skill from the exact
   published wheel in a disposable directory.
   Export `skills/metabrowser/` from the approved `RELEASE_COMMIT` so the byte
   comparison is independent of the working tree:

   ```shell
   release_uv_toml="$PWD/uv.toml"
   skill_check_dir="$(mktemp -d)"
   mkdir -p "$skill_check_dir/source" "$skill_check_dir/home" "$skill_check_dir/project"
   git archive --format=tar --output="$skill_check_dir/skill.tar" \
     "$RELEASE_COMMIT" skills/metabrowser
   tar -xf "$skill_check_dir/skill.tar" -C "$skill_check_dir/source"
   (
     cd "$skill_check_dir/project" || exit 1
     HOME="$skill_check_dir/home" uv --config-file "$release_uv_toml" tool run \
       --refresh-package metabrowser \
       --exclude-newer-package "metabrowser=$release_bound" \
       --from "metabrowser==$release_version" \
       metab skill install --project --json
     cmp "$skill_check_dir/source/skills/metabrowser/SKILL.md" \
       ".agents/skills/metabrowser/SKILL.md"
     cmp "$skill_check_dir/source/skills/metabrowser/agents/openai.yaml" \
       ".agents/skills/metabrowser/agents/openai.yaml"
     HOME="$skill_check_dir/home" uv --config-file "$release_uv_toml" tool run \
       --refresh-package metabrowser \
       --exclude-newer-package "metabrowser=$release_bound" \
       --from "metabrowser==$release_version" \
       metab skill install --project --json
     HOME="$skill_check_dir/home" uv --config-file "$release_uv_toml" tool run \
       --refresh-package metabrowser \
       --exclude-newer-package "metabrowser=$release_bound" \
       --from "metabrowser==$release_version" \
       metab skill status --json
     HOME="$skill_check_dir/home" uv --config-file "$release_uv_toml" tool run \
       --refresh-package metabrowser \
       --exclude-newer-package "metabrowser=$release_bound" \
       --from "metabrowser==$release_version" \
       metab skill uninstall --project --json
   )
   ```

   Confirm that the first install reports `"action": "installed"`, both `cmp` checks
   succeed, the repeat install reports `"action": "unchanged"`, `status` reports
   `"status": "current"`, and `uninstall` reports `"action": "uninstalled"`.

   Also verify the fallback third-party `skills` installer path if you publish skill
   updates for environments without a local `metab` executable.
   Review and record an exact `skills` installer version under the
   [supply-chain policy](../SUPPLY-CHAIN-SECURITY.md), export the skill directly from
   `RELEASE_COMMIT`, and install the exact Skill installer in a fresh npm prefix using
   the repository’s npm configuration and an exact UTC cutoff so the installer and its
   dependencies clear the cool-off down to the second:

   ```shell
   SKILLS_INSTALLER_VERSION='<reviewed-exact-version>'
   release_npmrc="$PWD/.npmrc"
   skills_cutoff="$(node -p 'new Date(Date.now() - 14 * 86400000).toISOString()')"
   mkdir -p "$skill_check_dir/fallback-project" "$skill_check_dir/installer"
   (
     cd "$skill_check_dir/installer" || exit 1
     NPM_CONFIG_BEFORE="$skills_cutoff" npm --userconfig "$release_npmrc" \
       install "skills@$SKILLS_INSTALLER_VERSION"
   ) || exit 1
   (
     cd "$skill_check_dir/fallback-project" || exit 1
     git init -q
     "$skill_check_dir/installer/node_modules/.bin/skills" add \
       "$skill_check_dir/source/skills/metabrowser" --skill metabrowser
   )
   ```

   Select project-local installation in that directory when prompted.
   Record the absolute path of its installed `SKILL.md` within that project as
   `INSTALLED_SKILL`, then verify its bytes:

   ```shell
   cmp "$skill_check_dir/source/skills/metabrowser/SKILL.md" "$INSTALLED_SKILL"
   ```

   Confirm that the installed skill retains the documented local-`metab` or
   `uvx metabrowser@latest` runner policy.
   Record the release version, source commit, installed paths, and comparison results as
   the fresh-install evidence.

4. Run the installed skill’s local invocation with the published CLI. Check the version
   a fallback `uvx metabrowser@latest` actually selects under the operator’s cutoff.
   Confirm the published wheel’s manuals and commands match the candidate checks.

## Choosing a Version

Versions are semantic, `X.Y.Z`. The CLI and desktop app advance on their own schedules.

- **A change the app depends on ships in a CLI minor or major release.** Change both
  sides together. The [app contract](project/architecture/arch-app-contract.md) covers
  flags, routes, JSON fields, output lines, and exit statuses.
  `devtools/check_app_contract.py check-release` and `devtools/release_plan.py` compare
  the declared surface against the previous `v*` tag and refuse a patch release when it
  changed.
- **A bug fix that keeps the app contract may ship as a CLI patch.**

For each desktop alpha, use the latest published `metab` as the app’s minimum.
Set it in `MetabRequirement.minimumRelease`, verify the app against that version, and
document the requirement in the app notes and
[installation guide](guide-installation.md#release-status).
Earlier installations get an upgrade prompt.
Revisit the compatibility policy as the app matures.

A pending contract change can target the next CLI minor release in development.
The checkout reports that minor as its development version and rebuilds it after commits
or tags, so `make install` can supply the new runtime.
While `MetabRequirement.isReleased` is false, native CI checks the development CLI
against the declared minimum and probes every app command.
The app release stays blocked.
Once the required CLI reaches PyPI, run the same probes against its exact wheel before
setting `isReleased` in the app preparation commit.

```shell
uv --config-file uv.toml run --frozen python -m devtools.check_app_contract qualify .venv/bin/metab --require-published
```

With `isReleased` true, native CI and the app rehearsal check both executables.
The tag workflow also requires the published wheel before signing.

## macOS App Releases

The 0.2.0 alpha shipped with CLI 0.19.0. The first Developer ID signed and notarized
release (`0.3.1`, superseding the unpublished `macos-v0.3.0` tag) is qualified against
published CLI 0.20.0, whose app contract includes
`metab font pull --all --builtins-only` and `METABROWSER_OFFLINE`. The tag workflow
requires Developer ID signing and notarization.
The [release runbook](../apps/macos/README.md#owner-setup) records the CI signing setup
and GitHub protections under O4 and O5.

### App Release Checklist

1. Verify the latest published CLI on PyPI and qualify the app against that exact wheel
   (`devtools.check_app_contract qualify .venv/bin/metab --require-published`). In the
   app preparation pull request set `MetabRequirement.minimumRelease` and
   `isReleased = true`, update `apps/macos/VERSION`, and write
   `apps/macos/release-notes/<VERSION>.md`
   ([app notes](../apps/macos/README.md#release-notes)). Run `make verify` and
   `make macos-test`.

2. Record the landed commit’s full SHA as `RELEASE_COMMIT`, confirm O4 secrets and O5
   tag protections are intact, and verify the `macos-v<VERSION>` tag is absent before
   creating it via the GitHub API:

   ```shell
   V="$(cat apps/macos/VERSION)"
   gh api "repos/jlevy/metabrowser/git/ref/tags/macos-v$V" --jq .object.sha
   gh api repos/jlevy/metabrowser/git/refs \
     -f ref="refs/tags/macos-v$V" -f sha="$RELEASE_COMMIT"
   gh api "repos/jlevy/metabrowser/git/ref/tags/macos-v$V" --jq .object.sha
   ```

3. The tag automatically triggers
   [the release workflow](../.github/workflows/macos-release.yml): `check` → cache-free
   `test` (including PyPI wheel qualification) → `sign` (ephemeral keychain, Developer
   ID signing, Apple notarization, stapling) → `draft` (build provenance attestation and
   draft GitHub Release titled `macOS App v<VERSION>`).

4. From a physical Mac at `RELEASE_COMMIT`, verify the draft with
   `make macos-check-release TAG="macos-v$V" BUILT=ci EXPECTED_TEAM_ID="$EXPECTED_TEAM_ID"`
   (full local XProtect `syspolicy_check distribution`, `spctl`, stapled tickets,
   `codesign --check-notarization`, checksum, and build provenance attestation).
   Publish with `--draft=false --latest=false`, re-run `make macos-check-release` to
   verify the immutable release attestation, and confirm the CLI remains Latest.

5. **Promote the published app release on `metabrowser.dev`:** Update
   `apps/macos/PUBLISHED_RELEASE.json` (`version` and `minimum_cli`) on `main` (small
   PR). Because `render.yaml`’s `buildFilter.paths` includes
   `apps/macos/PUBLISHED_RELEASE.json`, Render automatically rebuilds
   `https://metabrowser.dev` and `https://metabrowser.dev/releases.json` so the
   **Download for Mac** button and published CLI requirement advance together with zero
   404 window during preparation and zero manual version edits in `README.md` or prose
   in `docs/guide-installation.md`. Verify the live homepage download link returns `302`
   to the published DMG.

## Routine Release Matrix (CLI, App, and Paired)

`README.md` and `website/` never hardcode CLI or macOS app version strings: the CLI
commands always use `metabrowser@latest`, and the website’s **Download for Mac** button
and `releases.json` read `apps/macos/PUBLISHED_RELEASE.json`. Only the files below
change per release type:

| Release type | Pre-tag edits and release flow | Post-publish website / README step |
| --- | --- | --- |
| **CLI only (`vX.Y.Z`)** | Edit `CHANGELOG.md` (`## X.Y.Z`), rehearse, tag `vX.Y.Z`, and wait for PyPI + GitHub Release. | **None.** `README.md` and `metabrowser.dev` already use `metabrowser@latest`; Render auto-rebuilds only if `docs/` or `README.md` changed. |
| **macOS app only (`macos-vA.B.C`)** | Edit `apps/macos/VERSION` and `apps/macos/release-notes/A.B.C.md` (plus `MetabVersion.swift`, `Info.plist` `MetabrowserMinimumMetab`, and the single test-pinned minimum line in `docs/guide-installation.md` if the required CLI changed), rehearse, tag, verify on a physical Mac, and publish `--draft=false --latest=false`. | Update `apps/macos/PUBLISHED_RELEASE.json` (`version: A.B.C`, `minimum_cli`) on `main` after publishing the verified DMG; Render auto-deploys `metabrowser.dev` and `releases.json`. **Zero `README.md` edits.** |
| **Paired CLI + macOS app (most common)** | 1) Land CLI prep PR (`CHANGELOG.md`), rehearse, tag `vX.Y.Z`, and wait for PyPI + GitHub Release. 2) Qualify the app against published PyPI `X.Y.Z`, then land the app prep PR (`apps/macos/VERSION`, `MetabVersion.swift` `minimumRelease = [X, Y, Z]` + `isReleased = true`, `Info.plist`, `docs/guide-installation.md` minimum line, `apps/macos/release-notes/A.B.C.md`), rehearse, tag `macos-vA.B.C`, verify on a physical Mac, and publish `--draft=false --latest=false`. | Update `apps/macos/PUBLISHED_RELEASE.json` (`version: A.B.C`, `minimum_cli: X.Y.Z`) on `main` after publishing `macos-vA.B.C`; confirm `https://metabrowser.dev` links to `Metabrowser-A.B.C-arm64.dmg` and `https://metabrowser.dev/releases.json` reports both fields. |

## Release Notes

Write each release from the point of view of someone who already uses that product.
Compare its candidate with the last published tag in the same series.
For a first release, describe the capabilities it ships and link to the source at its
tag.

| Build product | Published history | How release notes are drafted |
| --- | --- | --- |
| CLI and server package | `v*` tags, PyPI, and [CHANGELOG.md](../CHANGELOG.md) | Drafted once in the release-preparation PR from `git log --first-parent <prev-tag>..HEAD`, diffs of `src/`, `skills/`, and `docs/`, and referenced `tbd` beads. Covers effects of installing the new runtime, including the web UI, plugin framework, and built-in plugins. |
| Native macOS app | `macos-v*` tags and signed disk images | Drafted once in the app release-preparation PR from `git log --first-parent <prev-macos-tag>..HEAD -- apps/macos` and referenced beads into `apps/macos/release-notes/<VERSION>.md` ([app notes](../apps/macos/README.md#release-notes)). |

Feature and fix pull requests do not edit `CHANGELOG.md`. When a change carries a
non-obvious breaking behavior, migration note, SDK bump, or security advisory, record it
in the pull request description or the bead’s `close_reason` so the release author picks
it up naturally when synthesizing the release.

At release time, follow `tbd guidelines release-notes-guidelines` and exercise editorial
judgment to produce concise, helpful notes for both humans and agents: describe the
aggregate user-visible delta from the previous published tag, consolidate multi-PR work,
name affected CLI commands or SDK APIs in backticks, and omit unreleased regressions and
internal-only churn.

A CLI-only release leaves the app version alone.
When preparing an app release, use the latest published CLI, which may be a release
users already have. For a change spanning both products, give each audience the part it
needs to understand or act on.
Keep runtime changes in the CLI history and link to them from the app notes when
relevant.

For the app, state the required CLI version and link to installation instructions.
Test the app with that published version.
A new app dependency on a CLI contract follows
[Choosing a Version](#choosing-a-version).
Mention other dependency updates where they change compatibility, security, or something
users can do.

Use short groups for CLI and core behavior, the plugin framework, built-in plugins, and
the native app. Include only the groups that apply.
Describe the aggregate user-visible difference, including notable changes to shipped
content such as the Agent Skill.
Mention a fix as such when the previous public release had the problem.

Use public links to the same product’s version comparison.
Keep private issue identifiers, repository links, local paths, and unreleased consumer
details out of the notes.
If older notes need a correction or backfill, verify it against the published artifact
and its tag. Date substantive corrections and preserve prior release identities and
artifacts. See [Keep a Changelog](https://keepachangelog.com/en/2.0.0/#release-notes).

## Failure Handling

Treat a version as spent once its tag exists.
PyPI releases are immutable.
With immutable releases on, GitHub enforces the same for published releases: their tag
“cannot be deleted while the release exists”, and once the release is deleted its tag
name cannot be reused
([Immutable releases](https://docs.github.com/en/code-security/supply-chain-security/understanding-your-software-supply-chain/immutable-releases)).
The
[macOS publishing plan](project/specs/active/plan-2026-11-16-macos-app-publishing.md)
records the repository setting and tag protections under O5. Confirm them before
creating a release tag.

- If publication succeeds with a defective artifact, on PyPI or in an app release, fix
  the defect and publish a new patch version; do not delete and reuse the version.
- If `publish.yml` fails for a transient reason, such as a network error or an outage,
  or because of the trusted-publisher configuration on PyPI, fix that configuration if
  needed and re-run the failed run, which checks out the same tag.
- If it fails for a reason that needs a change to the code or the workflow, fix it on a
  branch, rerun `make verify`, and release the next patch version from the validated
  commit. A run takes its workflow from the tagged commit, so the existing tag cannot
  pick up the fix. If a GitHub release already exists for a version absent from PyPI,
  correct its notes and name the replacement version.
- The macOS app follows the same rule from the moment its `macos-v*` tag exists, which
  is before anything is signed: a transient failure, such as a notary timeout, is
  retried at the same tag, and a failure that needs a change, such as a rejected
  notarization or a draft that fails its check, is fixed in a new commit released under
  the next version.

The release owner keeps the Mac release on hold if the CLI fails verification.
For an app-only failure, keep the qualified CLI available and pause further app
promotion. Record a contact for installation and crash reports and monitor them through
the first day. Point affected users to the
[previous compatible pair](guide-installation.md#upgrade-and-roll-back).

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
