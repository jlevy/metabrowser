# Publishing

The Python package and the native macOS app have independent versions, tags, and release
notes. Either product can ship on its own.
See [Release Notes](#release-notes).

- **Python package.** The [release checklist](#release-checklist) publishes the CLI from
  a `v` tag through `publish.yml` and PyPI trusted publishing.
  Keep long-lived PyPI tokens out of the repository.
- **Native app.** The [macOS app checklist](#app-release-checklist) covers a `macos-v`
  tag and a signed, notarized disk image.
  The owner unlocks the signing keychain, checks the download, and approves the image
  checksum and notes. The agent publishes the approved draft.

## Agent-Operated Releases

For a Python package release, the coding agent runs the checklist, lands the
release-preparation pull request, creates the approved GitHub release, watches the
publish workflow, and runs post-release verification.
The maintainer reviews the release and controls the platform entitlements.

Record the reviewed, gated full commit SHA as `RELEASE_COMMIT` before requesting
approval. Obtain approval for that exact commit and the complete release notes.
A branch name can advance after approval, so use the recorded SHA when creating the
release.

Before publication, confirm the version tag is absent or resolves to that approved
commit. Stop if an existing tag resolves elsewhere; `--target` chooses the commit only
when GitHub creates a new tag.
If any preflight check cannot be completed, do not publish.

The agent creates the approved release with the GitHub CLI:

```shell
gh release create vX.Y.Z --target "$RELEASE_COMMIT" --title vX.Y.Z --notes-file <notes>
```

`.claude/scripts/ensure-gh-cli.sh` installs a checksum-pinned `gh` and authenticates
from the session’s `GH_TOKEN`, which must carry `contents: write`. In proxied remote
sessions, route GitHub hosts directly with `NO_PROXY` before running the script — the
session’s HTTPS relay can intercept GitHub with its own 403 even when the environment’s
egress policy allows it; `gh` honors `NO_PROXY` natively.
Run `tbd shortcut setup-github-cli` for the verified recipe and the diagnostic decision
tree. Session git credentials are branch-scoped, so tags and releases go through `gh`,
never `git push --tags`. A release created this way fires `release: published` normally,
which is what triggers `publish.yml`; do not add `workflow_dispatch` to `publish.yml`
(the supply-chain check rejects it) and do not create releases from workflow
`GITHUB_TOKEN` credentials, whose events do not trigger workflows.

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

4. Review changes since the previous release, choose a semantic version
   ([Choosing a Version](#choosing-a-version)), and assemble the changelog in the
   release-preparation pull request:

   ```shell
   uv --config-file uv.toml run --frozen python -m devtools.changelog assemble
   ```

   It writes every fragment in `changelog.d/` at the top of `CHANGELOG.md`’s Unreleased
   section, the most recently landed first, and deletes the fragments.
   Then add a `## X.Y.Z` heading right below the Unreleased section’s note, so the
   entries fall under the version and Unreleased keeps only its note.
   The changelog check in `make lint-check` lets this pull request through, because the
   entries it adds come from the fragments it deletes.

5. Once that lands, confirm CI is green for the exact commit to be tagged and record its
   full SHA as `RELEASE_COMMIT`. Confirm that the commit holds no fragment, which this
   command shows by listing only `changelog.d/README.md`:

   ```shell
   git ls-tree --name-only "$RELEASE_COMMIT" changelog.d/
   ```

6. After approval of the exact commit and notes, check the version tag as described
   above and create a GitHub release with a `vX.Y.Z` tag targeting `RELEASE_COMMIT`.
   Verify that the resulting tag resolves to the approved commit.
   The workflow checks out that exact tag, rejects non-semantic tags, and verifies that
   the derived package version matches before publishing.
   Its job runs only for a tag that starts with `v`, so a release of the macOS app,
   tagged `macos-v<version>` ([macOS App Releases](#macos-app-releases)), never reaches
   PyPI.

7. Watch the `Publish to PyPI` workflow through completion.

8. Verify the published metadata and files on PyPI, including the AGPL license, Python
   classifiers, source and issue links, and release notes.

9. Run isolated smoke tests against the released version.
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

10. Verify a fresh, project-local installation of the public Agent Skill.
    Review and record an exact `skills` installer version under the
    [supply-chain policy](../SUPPLY-CHAIN-SECURITY.md).
    Export the skill directly from the approved `RELEASE_COMMIT` before invoking the
    installer. This keeps the source pin independent of the installer’s GitHub ref
    handling.

    Install the exact Skill installer in a fresh npm prefix.
    Use the repository’s npm configuration and an exact UTC cutoff so the installer and
    its dependencies clear the cool-off down to the second.
    Run the installed binary by its path to keep this check independent of global tools
    and cached `npx` installs.

    ```shell
    SKILLS_INSTALLER_VERSION='<reviewed-exact-version>'
    release_npmrc="$PWD/.npmrc"
    skills_cutoff="$(node -p 'new Date(Date.now() - 14 * 86400000).toISOString()')"
    skill_check_dir="$(mktemp -d)"
    mkdir -p "$skill_check_dir/source" "$skill_check_dir/project" \
      "$skill_check_dir/installer"
    (
      cd "$skill_check_dir/installer" || exit 1
      NPM_CONFIG_BEFORE="$skills_cutoff" npm --userconfig "$release_npmrc" \
        install "skills@$SKILLS_INSTALLER_VERSION"
    ) || exit 1
    git archive --format=tar --output="$skill_check_dir/skill.tar" \
      "$RELEASE_COMMIT" skills/metabrowser
    tar -xf "$skill_check_dir/skill.tar" -C "$skill_check_dir/source"
    (
      cd "$skill_check_dir/project" || exit 1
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
    Record the installer version, source commit, installed path and comparison result as
    the fresh-install evidence.

For the first release, the intended tag and package version are `v0.1.0` and `0.1.0`.
The macOS app releases on its own, under its own tags, with the
[App Release Checklist](#app-release-checklist).

## Choosing a Version

Versions are semantic, `X.Y.Z`. The CLI and desktop app advance on their own schedules.

- **A change the app depends on ships in a CLI minor or major release.** Change both
  sides together. The [app contract](project/architecture/arch-app-contract.md) covers
  flags, routes, JSON fields, output lines, and exit statuses.
  Its checks require a changelog entry and guard the CLI release version.
- **A bug fix that keeps the app contract may ship as a CLI patch.**

For each desktop alpha, use the latest published `metab` as the app’s minimum.
Set it in `MetabRequirement.minimumRelease`, verify the app against that version, and
document the requirement in the app notes and
[installation guide](installation.md#release-status).
Earlier installations get an upgrade prompt.
Revisit the compatibility policy as the app matures.

A pending contract change can target the next CLI minor release in development.
The checkout reports that minor as its development version and rebuilds it after commits
or tags, so `make install` can supply the new runtime.
Leave `MetabRequirement.isReleased` false until the required CLI is on PyPI. Confirm the
published CLI before approving the desktop release commit.

## macOS App Releases

The native app is released on its own under `macos-v<version>` tags.
The [app release runbook](../apps/macos/README.md#each-release) describes how the owner
approves the draft and the agent publishes it with `--latest=false`. Its tag is created
on GitHub before the draft, since a draft does not create its tag and
`gh release create --verify-tag` refuses a missing one.
One rule covers every app release:

1. Record the approved, gated full commit SHA as `RELEASE_COMMIT`, as in
   [Agent-Operated Releases](#agent-operated-releases).

2. Check the tag. It must be absent, which this command reports as a 404, or, on a retry
   after a transient failure, already resolve to `RELEASE_COMMIT`, in which case skip
   step 3. Stop if it resolves to any other commit.

   ```shell
   gh api repos/jlevy/metabrowser/git/ref/tags/macos-vX.Y.Z --jq .object.sha
   ```

3. Create the tag at that SHA, then confirm it resolves to `RELEASE_COMMIT`:

   ```shell
   gh api repos/jlevy/metabrowser/git/refs \
     -f ref=refs/tags/macos-vX.Y.Z -f sha="$RELEASE_COMMIT"
   gh api repos/jlevy/metabrowser/git/ref/tags/macos-vX.Y.Z --jq .object.sha
   ```

4. Create the draft on that tag with
   `gh release create macos-vX.Y.Z --draft --verify-tag --latest=false`, the
   [approved app notes](../apps/macos/README.md#release-notes), and the release assets.

5. After the owner checks the draft’s download and approves the image’s SHA-256 and the
   notes, publish it without making it the Latest release, so the Python package’s
   release stays Latest:

   ```shell
   gh release edit macos-vX.Y.Z --draft=false --latest=false
   gh api repos/jlevy/metabrowser/releases/latest --jq .tag_name   # not macos-vX.Y.Z
   ```

   In the web UI, untick “Set as the latest release” before publishing.

Never push a tag from a clone: session git credentials are branch-scoped, and the API
call takes the approved SHA itself, so nothing local resolves it.
The agent runs these commands once the owner has approved `RELEASE_COMMIT`, as it
creates the Python package’s tag; the owner decided that on November 17, 2026 (Q8 of the
[macOS publishing plan](project/specs/active/plan-2026-11-16-macos-app-publishing.md#open-questions)).

### App Release Checklist

The app’s releases follow
[the release runbook](../apps/macos/README.md#building-a-release), whose steps this
checklist names in order; the runbook has the commands.

1. The owner’s setup is done: `make macos-signing-check` on the build Mac reports
   nothing missing, and O5’s repository settings are on.
2. The latest published `metab` is verified on PyPI and set as the app’s minimum.
   `RELEASE_COMMIT` includes that requirement, `MetabRequirement.isReleased` set to
   true, and the app version and notes.
   The owner approved that commit.
3. The tag is created at `RELEASE_COMMIT`, as above.
4. The owner unlocked the release keychain, and `make macos-release` built, signed,
   notarized, and checked the image; the owner locked the keychain again.
5. The draft holds the image and its checksum, with the notes, not as Latest.
   A release that records a new demo also holds it, attached by `make release-demo`
   ([The Demo Video](#the-demo-video)).
6. `make macos-check-release` with `BUILT=local` and `EXPECTED_TEAM_ID` passes on the
   draft, and passes with `LAUNCH=1` at the Mac.
7. The owner opened the draft’s download on a Mac or VM that has not run the app.
8. The owner approved the image’s SHA-256 and the notes; the draft is published with
   `--latest=false`, and the check passes again on the published release.
9. The release’s approval record holds what the runbook lists.
10. A release that recorded a new demo: `make demo-check-release` passes, and a pull
    request commits the declaration and the README that step 5 wrote.

### The Demo Video

The README opens with a demo of the app, and none of its files is committed.
The animated WebP the README shows (`metabrowser-demo.webp`), the GIF that browsers
without WebP fall back to (`metabrowser-demo.gif`), the still shown to a reader who asks
for reduced motion (`metabrowser-demo.png`), and the MP4 linked below the image
(`metabrowser-demo.mp4`) are assets of the release that holds the recording: the first
recording is on the CLI’s `v0.15.0`, and a re-record goes on the release it is made for.
`images/metabrowser-demo.json` declares that release and each asset’s size and SHA-256,
and the README names the tag in each URL, so an old commit’s README keeps its own
recording. GitHub serves a release asset as a download, which a README can show as an
image but cannot play as a video, so the README embeds a `<picture>` of the still, the
WebP, and the GIF, and links the MP4 on its own line below it.
A link around the picture would make a click on the image download the video.
[The plan](project/specs/active/plan-2026-12-01-readme-demo-video-release-artifact.md)
has the reasons.

Attach a recording to the release by its tag, with the owner’s yes:

```shell
make release-demo RELEASE=<the tag> DEMO_WEBP=<the WebP> DEMO_GIF=<the GIF> \
  DEMO_STILL=<the PNG> DEMO_VIDEO=<the MP4>
```

An app release takes it on its draft, before the owner publishes it, so the flow holds
once releases are immutable.
A CLI release is created published, so it takes the recording only while it is mutable.
The command never creates, publishes, or deletes a release, and never replaces an asset:
it refuses one of the same name with other bytes, which `gh release delete-asset`
removes from a mutable release.
It uploads the files under their asset names, requires GitHub’s recorded size and digest
to match, writes the declaration, and points the README’s demo URLs at the release; for
the first demo it prints the embed to put in the README instead.
`make macos-check-release` admits the demo’s four files, all or none, and leaves their
bytes to `make demo-check-release`, which reads the declared release.
That check fails while the release is a draft, whose assets nobody else can read: commit
the declaration and the README once the owner has published it, so `main` never shows a
broken image. `make lint-check` runs `make demo-check`, which needs no network: the
README’s demo references, outside comments and code blocks, are exactly the declared
URLs, the images in one `<picture>` and the MP4 in one link, and git tracks no
`metabrowser-demo` media file.
A release that keeps the recording does nothing: the README keeps naming the release
that recorded it.

## Release Notes

Write each release from the point of view of someone who already uses that product.
Compare its candidate with the last published tag in the same series.
For a first release, describe the capabilities it ships and link to the source at its
tag.

| Build product | Published history | Where changes are recorded |
| --- | --- | --- |
| CLI and server package | `v*` tags, PyPI, and [CHANGELOG.md](../CHANGELOG.md) | [CLI fragments](../changelog.d/README.md) record effects of installing the new runtime, including the web UI, plugin framework, and built-in plugins. |
| Native macOS app | `macos-v*` tags and signed disk images | [Native fragments](../apps/macos/changelog.d/README.md) record effects of installing the new app. The release prep folds them into the [app notes](../apps/macos/README.md#release-notes). |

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
has the owner turn them on before the app’s first release (its step O5), with a tag
ruleset that stops `v*` and `macos-v*` tags being moved or deleted.

- If publication succeeds with a defective artifact, on PyPI or in an app release, fix
  the defect and publish a new patch version; do not delete and reuse the version.
- If `publish.yml` fails for a transient reason, such as a network error or an outage,
  or because of the trusted-publisher configuration on PyPI, fix that configuration if
  needed and re-run the failed run, which checks out the same tag.
- If it fails for a reason that needs a change to the code or the workflow, fix it on a
  branch, rerun `make verify`, and release the next patch version from the validated
  commit. A run takes its workflow from the tagged commit, so the existing tag cannot
  pick up the fix. The spent version’s GitHub release stays, with no package on PyPI
  behind it: edit its notes, which stay editable, to say it was not published and to
  name the replacement version.
- The macOS app follows the same rule from the moment its `macos-v*` tag exists, which
  is before anything is signed: a transient failure, such as a notary timeout, is
  retried at the same tag, and a failure that needs a change, such as a rejected
  notarization or a draft that fails its check, is fixed in a new commit released under
  the next version.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
