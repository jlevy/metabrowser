# Feature: Metabrowser at metabrowser.dev

**Date:** 2026-12-30

**Author:** Drafted with Codex for maintainer review

**Status:** In progress (website epic `mb-nh92`, homepage `mb-qqoi`, manuals `mb-8b0z`)

## Overview

Lead with speed at scale and the ability to follow many agents at work.
Give visitors one link to see Metabrowser in action and try it on their own folder.
Publish a Metabrowser document with a short interactive example.
Recommend the native app on supported Macs.
Let anyone open a local folder in a browser from the CLI. Use the same manuals readers
can open offline with `metab docs`.

## Goals

- Show a real task in each view, with just enough text to try it.
- Let a maintainer edit one Markdown page or add a recording without touching the
  layout.
- Give the app and its static pages a single source for typography, control states,
  document rendering, and reading width.
  Serve all assets from the site’s origin so a returning visitor can reuse unchanged
  files.

## Non-Goals

Keep editing the manuals in the repository.
The site needs no separate documentation tree, backend, account, file upload, or hosted
Metabrowser session.

## Design

### The first screen

Pair the [app icon](../../../../images/metabrowser-icon.png) and **Metabrowser** on the
left of a thin header.
Set the wordmark in bold Public Sans with the
[demo’s small caps and letter spacing](https://github.com/jlevy/vidtk/blob/b9affc3eb0df4ea8b5d66b24ee168b76ad986c79/stage/gui.html#L410-L417).
Keep the text `Metabrowser` and use `font-variant-caps: all-small-caps`. Align the tops
and baselines of the letters with the **M** and **B** inside the icon.
Use the app’s compact tab labels, tracking, thin rule, and blue underline for both
navigation rows. Keep **Get started**, **Features**, **Plugins**, **Docs**, and
**GitHub** as real links.
Keep **Docs** text-only.
Use the app’s GitHub mark for the repository and its
[Lucide glyphs](../../../design-system-icons.md) for screenshots and copying.

Start the document with this draft copy.

> **The fastest way to browse millions of files and thousands of PRs.**

> See what dozens or hundreds of agents are changing on local or remote filesystems.
> Works offline. Fully extensible.
> Built for people and agents.

Give both starting paths space above the gallery.
Lead with **Download for Mac**, the recommended path on Apple silicon.
Use the app’s primary button and show the minimum macOS version.
Explain that the app guides people through installing uv and the CLI. On download, show
how to move the app into Applications and choose **Continue Setup**. Link to the
[installation guide](../../../guide-installation.md#the-macos-app) for verification and
the [native setup flow](../../../../apps/macos/Sources/Metabrowser/SetupGuideView.swift)
for implementation details.
Check first launch on a Mac without `metab`, with an older CLI, and with a compatible
one.

**Use your browser on any platform.** Run the CLI command in a terminal.
Show the [README’s one-time command](../../../../README.md#quick-start) and **Copy
command**. Keep [Install uv](../../../guide-installation.md#install-uv) nearby.

```shell
uvx metabrowser@latest serve .
```

Default to **This folder**. For **CPython** or **Mathlib**, replace `.` with the
[CPython](https://github.com/python/cpython) or
[Mathlib](https://github.com/leanprover-community/mathlib4) repository URL. Keep these
examples in the Markdown.
Selecting one only changes the command and hint.
Keep the
[GitHub cache requirements](../../../guide-installation.md#git-and-github-setup) with
the remote examples and suggest a filename to try with
[Quick Search](../../../reference-files.md#quick-search).

Use one compact frame for the [feature tabs](../../../../website/index.md).
Start on the repository overview.
Switch the caption, still, and short film together without changing the page height.
The **Screenshot** link opens the selected view at full resolution.
**Full walkthrough** plays a separate film on request, with native controls.
Closing it returns to the same demo.
Link to [installation](../../../guide-installation.md) for everyday use.

### Below the gallery

Show what makes Metabrowser faster than GitHub.com for cached PR review and more
customizable than VS Code for browsing project data.
Time the first visible diff line on the same PR, then open it offline.
For customization, show a plugin that turns a project’s files into a browsable view with
the same navigation and CLI access as a built-in view.

Give **Features** (`#features`) one short example per task.
Cover navigating code and math, following agent sessions, reading cached PRs and stacks,
rendering documents, inspecting GitHub calls, and using the CLI from an agent.
Link to [active sessions](../../../reference-plugin-agents.md#browsing-agent-history),
[remote browsing](../../../reference-files.md#browsing-a-remote-host),
[agent commands](../../../guide-working-with-agents.md), and the
[GitHub comparison](../../../metabrowser-system-design.md#keep-very-large-diffs-readable).
Let the examples in the gallery explain the controls.

End with **Plugins** (`#plugins`) and links to **Get started**, the
[walkthrough](../../../guide-ui-walkthrough.md), and [docs](../../../README.md).

### A document with room for the product

Follow the [design system](../../../design-system.md).
Keep text left-aligned at the app’s reading width.
Let figures extend equally beyond the text column.
Use italic section headings, compact sans labels, monospace commands, fine rules, blue
links, and visible keyboard focus.
Use the captured app itself as the image.
Omit the desktop, window dressing, and title cards.

Follow the system light or dark appearance.
On phones, wrap the navigation and stack each caption with its figure.
Keep the command easy to select.
Reserve space using each figure’s aspect ratio.
Show the whole video and offer full-size stills for small details.

## Build and Delivery

### One publisher for the homepage and manuals

The
[KPress Pages workflow](https://github.com/jlevy/kpress/blob/0b58aa4aa2b0f735282f7c3f3b0d50bb4f281cbd/.github/workflows/pages.yml)
publishes the directory its
[homepage builder](https://github.com/jlevy/kpress/blob/0b58aa4aa2b0f735282f7c3f3b0d50bb4f281cbd/examples/modules/build.py)
produces. Reuse the same separation of build and hosting.
The app reads a file on demand.
The website knows the complete set at build time.
Use the same renderer and controls in both places and change how they get their data.

- [The page](../../../../website/index.md) owns the copy, examples, tab order, and
  captions. A demo’s key names its WebP and MP4.
- Publish the [repository Quick Start](../../../../README.md#quick-start) with its
  feature, built-in view and scale sections at `/docs/quick-start.html`. Take the
  browser command, disk image, release tag and minimum macOS version from the same
  Markdown. Check the command and Mac requirements against the
  [installed guide](../../../guide-installation.md) before publishing.
  The version under development can be newer than the public download.
- [The inventory](../../../../website/manuals.py) maps
  [the docs index](../../../README.md) to `/docs/` and each
  [CLI topic](../../../../src/metabrowser/cli/help_topics.py) to `/docs/<topic>.html`.
  Read those files in place.
  This gives the CLI, app and site the same Markdown without mirroring a directory or
  following symlinks into a deploy.
- [The build](../../../../website/build.py) passes sanitized Markdown to the
  [locked](../../../../uv.lock) KPress `render_page`. The app’s `render_view` uses the
  same fragment renderer.
  Share [document options](../../../../src/metabrowser/kpress_adapter.py) for the title,
  heading depth, table of contents, and diagram policy.
  Keep the complete KPress page, including its icon sprites, code controls, print rules,
  and heading targets.
  Only the homepage needs a gallery or playback script.
- Give KPress a [shared header](../../../../website/header.html) and a footer.
  Insert the trusted [demo controls](../../../../website/template.html) at the named
  slot after sanitizing the Markdown.
  Keep the homepage free of reader settings and a table of contents.
  Long guides retain their outline and in-page navigation.
- Resolve authored links against the original document with
  [the app’s path resolver](../../../../src/metabrowser/embedded_resources.py).
  Map published manuals to local links, preserve queries and fragments, and send
  repository-only references to GitHub.
  Copy only approved local images.
  Check the links in the final HTML, including those in a fresh build without the app
  running.
- Merge the requested asset manifests and use `materialize_package_assets` to preserve
  relative imports under one
  [content stamp](../../../../src/metabrowser/asset_stamps.py).
  Load math or diagram assets only for documents that use them.
  Before adding a manual with Mermaid fences, share the app’s
  [diagram loader](../../../../src/metabrowser/builtin_plugins/markdown/diagrams.js) and
  verify the vendored modules work from a static host.
  Publish only `website/dist/`. Exclude the site from Python distributions.
- Run `make website` for the checked-in screenshots and existing README demo link.
  Pass `WEBSITE_MEDIA` to build with a complete local set of clips, posters, and the
  full walkthrough. See [the build instructions](../../../../website/README.md).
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

Pass the manifest to [`compile_fontset_css`](../../../../src/metabrowser/fonts/css.py)
with `face_src_fn` returning local, digest-named URLs.
This preserves the app’s font roles, numeral overrides, weights, and optical adjustments
without relying on a developer’s cache or contacting Google at page load.

### Control and document parity

Use [the app stylesheet](../../../../src/metabrowser/static/styles.css) as the source.
Mark the shared regions there so the app still loads one file.
The [static build](../../../../website/visuals.py) includes those regions, binds the
KPress theme attribute to the same dark palette, and scopes controls above the prose
link rules.
Reserve [site CSS](../../../../website/site.css) for placement, the wordmark,
responsive wrapping, and media framing.

| Surface | Shared owner | Check in the browser |
| --- | --- | --- |
| Wordmark and Home | App header path | Align capitals with the icon and show the framed hover surface without shifting it. |
| Navigation, CLI targets, gallery | Tab bar and tab button | Keep the standard row height. Compare idle, hover, selected and keyboard focus against an app tab in both themes. |
| Selection | Active tab rule | Use its ink and underline. Never stretch a tab to the height of an enclosing header or substitute the link color. |
| Copy, download, playback | Button family | Check the border, ink and focus ring. A button never gets a prose link underline. |
| Reading | Public headings, body, mono and the KPress bridge | Compare line lengths, tables, headings, outline targets and code in the same manual in the app and on the site. |

Keep app-only services out of the static runtime.
A page reload, a direct link into a guide, or the back button must work on a plain file
server with no calls to `/api`, `/raw`, or `/kpress-static`.

### Recordings and screenshots

Make a 5–10 second loop and matching still for each tab from the same take.
Use the app’s existing [vidtk takes](../../../../explorations/gui-demo/README.md#run-it)
and record missing views with named actions and waits on the rendered state.
Keep each recipe independent so changing one view requires one short capture.
Select the poster by time in the edit, away from transitions and loading states.

| Tab | Action |
| --- | --- |
| Overview | Open Metabrowser’s home view and scroll through its README. |
| Treemap | Explore Flowmark’s tree by file count and by bytes. |
| Documents | Read a wide table, math, and a Mermaid diagram in one document. |
| Pull requests | Scroll a large list, open two PRs, and show the rendered descriptions. |
| Quick Search | Jump to a file and a PR. |
| Grouping | Group the Files pane by age or type. |
| Network | Inspect actual GitHub API requests made through `gh`, including response codes and timing. Verify remote activity is visible in the poster. |

Record scroll positions at the delivery frame rate.
Park the pointer away from hover targets before a hold.
For an animated control, capture intermediate states through settling.
A pause followed by a still discards the entire transition.
The treemap changes its layout in one paint.
Use a brief editorial dissolve between the two real layouts and leave time to compare
them. Review the loop seam and the walkthrough cuts for incidental tooltips, loading
flashes, and repeated moving frames.
Use separate unedited runs for timing claims.

Cut a roughly 70-second walkthrough from these scenes with additional footage of Pulse,
the commit graph, and guided review.
Check every frame for private content before publication.
Keep the first tab as the page’s opening visual.
The [README recording](../../../demos/metabrowser-demo.json) remains independent.

#### Later recordings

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
Load only the selected clip, muted and inline, when its frame becomes visible.
Loop that clip until the viewer pauses, switches tabs, or opens the full walkthrough.
Pause offscreen and in a hidden tab.
Resume only a clip paused by the page.
A late play result from a discarded video must never change the current tab.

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

- [x] Build the Markdown homepage and gallery with a repeatable capture and edit list.
- [x] Share document options, Public typography, native controls, and the manual
  inventory.
- [x] Verify document and interaction parity, real media playback, and a clean offline
  build.
- [ ] Publish the approved film set and verify the Mac setup path against the release.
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
