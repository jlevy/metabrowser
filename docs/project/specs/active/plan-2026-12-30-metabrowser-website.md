# Feature: Metabrowser at metabrowser.dev

**Date:** 2026-12-30

**Author:** Drafted with Codex for maintainer review

**Status:** Draft (website epic `mb-nh92`, planning task `mb-zqpz`)

## Overview

Lead with speed at scale and the ability to follow many agents at work.
Give visitors one link to see Metabrowser in action and try it on their own folder.
Make the page feel like a document open in Metabrowser.
Give the walkthrough the most space and put the command above it.

## Goals

- Show a real task in each view, with just enough text to try it.
- Let a maintainer edit one Markdown page or add a recording without touching the
  layout.
- Share the app’s typography and colors.
  Serve all assets from the site’s origin so a returning visitor can reuse unchanged
  files.

## Non-Goals

Keep the manuals and plugin reference in the repository.
The site needs no backend, account, file upload, or hosted Metabrowser session.

## Design

### The first screen

Pair the [app icon](../../../../images/metabrowser-icon.png) and **Metabrowser** on the
left of a thin header.
Set the wordmark in bold Public Sans with the
[demo’s small caps and letter spacing](https://github.com/jlevy/vidtk/blob/b9affc3eb0df4ea8b5d66b24ee168b76ad986c79/stage/gui.html#L410-L417).
Keep the text `Metabrowser` and use `font-variant-caps: all-small-caps`. Align the tops
and baselines of the letters with the **M** and **B** inside the icon.
Place **Features**, **Plugins**, **Docs**, and **GitHub** on the right.

Start the document with this draft copy.

> **The fastest way to browse millions of files and thousands of PRs.**

> See what dozens or hundreds of agents are changing on local or remote filesystems.
> Works offline. Fully extensible.

**This folder** · **CPython** · **Mathlib** ·
[Install uv](../../../guide-installation.md#install-uv)

```shell
uvx metabrowser@latest serve .
```

Keep one selectable command at `#get-started` with a quiet **Copy** action.
Default to **This folder**. For **CPython** or **Mathlib**, replace `.` with the
[CPython](https://github.com/python/cpython) or
[Mathlib](https://github.com/leanprover-community/mathlib4) repository URL. Keep these
examples in the Markdown.
Selecting one only changes the command and hint.
Mention that
[Git clones the repository on first use](../../../reference-plugin-github.md#large-repositories)
and suggest a filename to try with
[Quick Search](../../../reference-files.md#quick-search).

Put the wide walkthrough directly below it.
Link to [installation](../../../guide-installation.md) for everyday use and the Mac
preview.

### Below the walkthrough

Show what makes Metabrowser faster than GitHub.com for cached PR review and more
customizable than VS Code for browsing project data.
Time the first visible diff line on the same PR, then open it offline.
For customization, show a plugin that turns a project’s files into a browsable view with
the same navigation and CLI access as a built-in view.

Group the first examples under **Features** (`#features`). Give each clip a linkable
heading and one caption.
Let the examples explain the controls.

| Heading | Draft caption | Media |
| --- | --- | --- |
| Agents | Open an [active session](../../../reference-plugin-agents.md#browsing-agent-history) or watch files change [over SSH](../../../reference-files.md#browsing-a-remote-host). | New clip of **Active sessions** and **Recent**. |
| GitHub | Press **T** to search thousands of files. Find how CPython approximates π with fractions or how Mathlib proves π is irrational. | New clip opening Python code and a Lean proof from GitHub. |
| Files | Find the largest folder in **Treemap**, then group files by age to see what changed. | Files clip and [document beside its file tree](../../../../images/screenshot-files.jpg) |
| Commits | Ask [your agent](../../../guide-working-with-agents.md) to show you what changed in the last commit. | Show the request opening the [split diff](../../../../images/screenshot-commits.jpg) alongside the Pulse clip. |
| Pulls | Reopen cached PRs offline. [See where diffs open faster than on GitHub.com.](../../../metabrowser-system-design.md#keep-very-large-diffs-readable) | Review clip and [changed files](../../../../images/screenshot-pull-request.jpg) |
| Plugins | Every built-in view is a plugin. [Build your own in two files](../../../plugin-quickstart.md), without the setup of a [VS Code custom editor](../../../metabrowser-system-design.md#where-metabrowser-fits). | Show a custom view beside the same file in Source. |

End with **Plugins** (`#plugins`) and links to **Get started**, the
[walkthrough](../../../guide-ui-walkthrough.md), and [docs](../../../README.md).

### A document with room for the product

Follow the [design system](../../../design-system.md).
Keep text left-aligned at the app’s reading width.
Let figures extend equally beyond the text column.
Use italic section headings, compact sans labels, monospace commands, fine rules, blue
links, and visible keyboard focus.
The capture supplies the window frame and most of the color.
Place a linked screenshot detail by each caption so the same view never fills the page
twice.

Follow the system light or dark appearance.
On phones, wrap the navigation and stack each caption with its figure.
Keep the command easy to select.
Reserve space using each figure’s aspect ratio.
Show the whole video and offer full-size stills for small details.

## Build and Delivery

### Markdown and KPress

The
[KPress Pages workflow](https://github.com/jlevy/kpress/blob/0b58aa4aa2b0f735282f7c3f3b0d50bb4f281cbd/.github/workflows/pages.yml)
publishes the directory its
[homepage builder](https://github.com/jlevy/kpress/blob/0b58aa4aa2b0f735282f7c3f3b0d50bb4f281cbd/examples/modules/build.py)
produces. Borrow its small template and versioned assets.
Omit the document chooser, source views, settings, and table of contents.

- `website/index.md` owns the text, order, links, and captions.
  Link straight to checked-in screenshots and demo declarations, for example
  `[Watch the walkthrough](../docs/demos/metabrowser-demo.json)`. Replacing a recording
  changes only the declaration.
- `website/build.py` renders sanitized Markdown with the [locked](../../../../uv.lock)
  KPress `render_fragment` and its asset manifest.
  The site template expands local media references into figures and resolves guide links
  to GitHub. Reject broken references.
  Set the canonical URL to `https://metabrowser.dev/` and use the opening text and
  poster for link previews.
- Keep the template, layout CSS, playback module, and Render Blueprint under `website/`.
  Build from the repository root with a proposed `make website` target.
  Publish only `website/dist/`. Exclude the site from Python distributions.
  The CLI, app routes, and plugin SDK stay unchanged.

### The Public fontset and shared tokens

Load
[the built-in Public definition](../../../../src/metabrowser/data/fontsets/builtin/public.fontset.yml)
with `load_builtin_fontset("public")`. Use
[`pull_fontset`](../../../../src/metabrowser/fonts/cache.py) with isolated storage for
an explicit refresh.
Keep the reviewed `FontsetManifest`, original WOFF2 files, provenance, and license
notices under `website/fonts/`. Verify the source digest, face coverage, file sizes, and
hashes. Publish the notices.

Pass the manifest to
[`compile_fontset_base_css`](../../../../src/metabrowser/fonts/css.py) with
`face_src_fn` returning local, digest-named URLs.
This preserves the app’s font roles, numeral overrides, weights, and optical adjustments
without relying on a developer’s cache or contacting Google at page load.

Share the light and dark declarations for `--bg`, `--text`, `--muted`, `--border`,
`--link`, and `--code-bg` from
[the app stylesheet](../../../../src/metabrowser/static/styles.css).
Keep the `--kpress-doc-*` mapping on `.kpress`. Extract only the declarations and
heading rules both consumers need.
Keep the app’s loading path intact and its shell CSS out of the page.

### Recordings and screenshots

Use the [README declaration](../../../demos/metabrowser-demo.json) for the opening MP4.
Older sets on the
[demos release](https://github.com/jlevy/metabrowser/releases/tag/demos) are previous
takes. Review the distinct
[Files, Pulse, and Pulls recordings](../../../../explorations/gui-demo/README.md#run-it)
for private content, legibility, and current behavior.
Choose poster frames showing the interface, skipping opening titles.
Refresh dated stills, especially the indexing limit visible in Files.

Record the Agents clip with a demo project and synthetic session data.
Open an active Claude Code or Codex session to inspect a tool call.
Then switch to a folder served with
[`metab remote`](../../../reference-cli.md#remote-directories).
Set **Modified within** to **Live** and follow new files into
[Recent](../../../reference-files.md#filters-and-the-recent-view) as agents write them.
Show the host switch so viewers can tell where the work is happening.

Record the GitHub clip at normal speed in the two cached repositories.
Use Quick Search to open
[`fractions.py`](https://github.com/python/cpython/blob/4617783c057a3e678fd1d1fd708462c459c2d494/Lib/fractions.py#L388-L395)
at `limit_denominator`, then
[`Pi/Irrational.lean`](https://github.com/leanprover-community/mathlib4/blob/36604be04486b321ab9e5691261df4788458d294/Mathlib/Analysis/Real/Pi/Irrational.lean#L283)
at `irrational_pi`. Label the cached state so the clip shows navigation speed separately
from the initial download.

Extend [demo publication](../../../dev-workflow.md#publishing-a-demo-from-a-release) to
publish verified sets for those clips independently of the README. For each new clip,
publish its set, commit its declaration and link it from Markdown.
Stage the declared MP4s and posters from the release during the build.
Check size and digest even on cache hits.
Fail the build on missing or corrupt assets.
Keep masters and local takes out of the build.

### Quiet playback

Start with a still, a text description, and a working MP4 link.
Enhance to native video with controls, muted and inline.
Let only the most visible clip start.
Load its video source on demand.
Explicit play wins over visibility and pauses any other clip.
Pause when offscreen or in a hidden tab.
Resume only a clip paused by the page.
Ignore stale play results and leave paused or finished clips for the viewer to restart.

Keep playback manual for reduced motion, data saving where signaled, or
[blocked autoplay](https://developer.mozilla.org/en-US/docs/Web/Media/Guides/Autoplay).
Make [pause](https://www.w3.org/WAI/WCAG22/Understanding/pause-stop-hide.html) and
replay keyboard accessible.
Provide a text equivalent for visual steps and captions for any narration.

### Render and caching

Use a [Render Static Site](https://render.com/docs/static-sites) with the repository
root as build context.
Disable automatic dependency installation and use the locked build.
Set disjoint [header rules](https://render.com/docs/static-site-headers) in the
[Blueprint](https://render.com/docs/blueprint-spec).

| URL | Browser policy |
| --- | --- |
| `/`, `/index.html`, other mutable paths | `Cache-Control: no-cache` with a validator. Reuse the stored response after revalidation. |
| `/assets/*` | Long-lived `public` caching with `immutable`. Only content-addressed fonts, scripts, CSS, screenshots, posters, and MP4s go here. |

Resolve nested URLs before hashing their parent stylesheet.
Render invalidates its CDN on deploy.
[Versioned URLs](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Cache-Control#immutable)
let the browser retain unchanged files.
If an older tab requests a retired clip, keep the caption and offer to reload the page.

## Implementation Plan

- [ ] Build the page, share the design tokens and Public fontset, and stage reviewed
  media.
- [ ] Add playback and offline checks to the repository gates.
- [ ] Verify one complete preview on Render before a separate domain cutover.

## Testing and Rollout

- Check the headline against the release before publishing.
  Show the [inventory setting](../../../reference-files.md#the-files-tab) used for
  millions of files and distinguish
  [cached PRs](../../../reference-plugin-github.md#offline-and-cached-reading) from
  first fetches. The
  [GitHub comparison](../../../metabrowser-system-design.md#keep-very-large-diffs-readable)
  found faster first diff text on three PRs and a slower result on the largest.
  Back “fastest” with a reproducible comparison and show what the plugin changes.
- Check the agent example at the advertised scale with concurrent writers.
  Distinguish active sessions from saved history and show remote updates over a live
  connection.
- Check that **Copy** always matches the visible command, including after switching back
  to **This folder**. Keep the local command usable without JavaScript.
  Try each public [GitHub URL](../../../reference-cli.md#github-urls) with Git and no
  GitHub sign-in, first with an empty cache and then from the local mirror.
- Run routine checks offline with small media fixtures and a clean home.
  Require reproducible output, working links, the
  [README quick start](../../../../README.md#quick-start), and rejection of damaged
  media and incomplete font manifests.
  Exercise competing clips, manual pause, and late play results against the production
  playback module.
- In Chromium and Safari, check actual rendered faces, both themes, keyboard navigation,
  zoom, phones, blocked playback, reduced motion, fast scrolling, and disabled
  JavaScript. Confirm no offscreen MP4 transfer or third-party requests on first load.
- Test real releases on Render.
  Inspect cold and warm transfers, conditional HTML requests, video byte ranges and
  seeking, and missing assets.
  Leave a tab open through a clip replacement.
  A copy edit should change only HTML. Measure transfer and layout shifts before adding
  preloads or smaller video renditions.
- Add [the apex domain](https://render.com/docs/custom-domains) first so `www` redirects
  to it. Confirm who hosts DNS. If it’s Namecheap, follow
  [Render’s guide](https://render.com/docs/configure-namecheap-dns) for the apex A
  record and `www` CNAME. Save existing records and preserve mail and verification
  entries. Check HTTPS, redirects, link previews, and deep links before pointing the
  README at the site. Restore the prior deploy or the saved web records if cutover fails.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
