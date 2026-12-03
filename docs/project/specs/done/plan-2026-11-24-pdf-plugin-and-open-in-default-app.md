# Plan for a PDF Plugin and Opening Files in Their Default App

**Date:** 2026-11-24

**Author:** Joshua Levy (github.com/jlevy) with LLM assistance

**Status:** The PDF plugin, the native open action, and the link policy landed in #799,
#800, #804, and #808. The cross-browser and app verification (`mb-klkl`) remains open.
The wider default-link effort stays tracked separately (`mb-8nnc`). `mb-hwyo` for the
app’s bridge, and `mb-klkl` for verification).
Phase 2 planned: the owner’s decisions of 2026-11-24 are in
[Decisions for Phase 2](#decisions-for-phase-2), and its two policy changes wait for the
threat model (`mb-31vb`).

## Overview

A PDF opens in Metabrowser as bytes: no plugin claims `.pdf`, so the file falls through
to the `binary` kind and its Bytes view.
This plan adds a self-contained built-in `pdf` plugin that previews a PDF with the
browser’s own viewer, and a way to open any browsed file in the app the operating system
assigns to its type, which for a PDF on macOS is Preview unless the user chose another.

The two halves meet in one piece of markup.
The plugin draws an Open link to the file’s raw bytes, marked as a download.
A browser downloads it and applies its own rule for that type; the macOS app intercepts
the same link and hands the file to Launch Services.
The page never asks which host it is in.

## Goals

- A `pdf` kind and a Preview view, entirely inside `builtin_plugins/pdf/`, that render a
  PDF with the host’s native viewer and leave `/raw`’s sandbox as it is.
- A PDF never loads inside another view: the file’s own view mounts the viewer, and any
  other context gets a card, with a preview image from Phase 2.
- One Open action per PDF that opens it in its default app in the macOS app and follows
  the browser’s download rule in a browser.
- A host bridge in the macOS app that opens a marked link’s file with its default
  handler, for any file type a plugin marks, with a refusal list for types whose default
  handler runs code.
- Parity: the kind, its classification, and the view’s states have goldens; only the
  native viewer’s paint is browser-only, with a named exemption.

## Non-Goals

- **PDF.js or any rendering library.** GitHub renders with PDF.js, which gives
  first-pages previews and thumbnails at the cost of a large on-demand bundle, a
  third-party dependency under the 14-day cool-off, and parsing untrusted PDFs on the
  application’s origin, where PDF.js has had script execution (CVE-2024-4367). The
  native viewer needs none of that.
  Revisit only if a page-bounded preview inside other views is wanted.
- **Page counts and thumbnails in Phase 1.** Both need a PDF parser or a platform tool
  (`sips`, `qlmanage`, `pdftoppm`); Phase 1’s card shows the name and size, and Phase 2
  adds a server-rendered preview.
- **A generic action registry.** Per-file actions belong to the action menu of the
  [menu primitives plan](../paused/plan-2026-08-06-menu-primitives-and-file-actions.md)
  (Phase 1, `mb-ojvf`), which is not built.
  The plugin draws its own controls inside its view until then.
- **Opening a file from a browser in a native app.** No web API launches a native
  handler; see [Options Considered](#options-considered).
- **Changing `/raw`’s sandbox or cache rules.** Its content type changed once: a file
  whose name gives no type takes one from its leading bytes, so an extensionless PDF is
  not downloaded.

## Background

### What Happens to a PDF Today

- No `[[kind]]` matches `.pdf`, so classification ends at `binary` and the Bytes view
  shows the file’s first bytes.
- A Markdown embed of a PDF (`![[report.pdf]]` or `<embed src="report.pdf">`) resolves
  with `mediaKind` `resource` and becomes a plain link to `/raw` (`createMediaElement`
  in `builtin_plugins/markdown/wiki-enhancer.js`). Following it replaces the whole page
  with the PDF.
- The file-type registry already gives PDF a label, a color, and an icon
  (`data/file-rollup-format/recommended-file-types.json`).

### What GitHub Does

Observed on 2026-11-24 on `mozilla/pdf.js` `test/pdfs/tracemonkey.pdf`, a 14-page file:

- The file page mounts an iframe on a separate origin,
  `viewscreen.githubusercontent.com/view/pdf`, with
  `sandbox="allow-scripts allow-same-origin allow-top-navigation"`.
- Inside it PDF.js draws pages onto canvases.
  It drew 5 pages and showed a More Pages button for the rest.
- GitHub’s documentation says only that PDFs render and that links within them are
  ignored
  ([Working with non-code files](https://docs.github.com/en/repositories/working-with-files/using-files/working-with-non-code-files)).
  It states no size limit and nothing about PDFs in diffs.

GitHub pays for a second origin and a rendering library to keep a PDF’s parser away from
github.com. Metabrowser gets the same separation from the browser: the native viewer
parses the PDF in its own process and origin.

### Which Embedding Survives the `/raw` Sandbox

Every `/raw` response carries `Content-Security-Policy: sandbox …`
(`_RawTrustHeaderMiddleware` in `server.py`), with `allow-scripts` only under the
trusted profile. A server sending those exact headers served a 20-page, 216 KB PDF, and
each embedding was captured in a `WKWebView` snapshot (the engine of the macOS app) and
in headless Chrome:

| Embedding | WebKit | Chrome |
| --- | --- | --- |
| `<iframe src="/raw…">`, sandboxed response | blank | blank |
| `<embed type="application/pdf" src="/raw…">`, sandboxed response | renders | viewer loads |
| Top-level navigation to `/raw…`, sandboxed response | renders | viewer loads |
| `<iframe>`, response with no sandbox | renders | renders |

A sandboxed document disables the native viewer in a frame, so an iframe is out.
`<embed>` renders under both profiles without weakening the sandbox.
Headless Chrome drew its viewer’s toolbar but not the page content in any case, so the
Chrome column shows that the viewer was allowed, not that it painted.
`tests/test_pdf_preview_chrome.py` repeats it on Metabrowser itself: Chrome runs an
`<embed>`’s viewer as a target of its own, which loads under the trusted profile, and
the top-level `/raw` tab loads it under both profiles.

## Options Considered

How an Open control can reach a native handler, by host:

| Option | Browser | macOS app | Verdict |
| --- | --- | --- | --- |
| New tab on `/raw` | The browser’s own viewer | Hands the URL to the default browser | Viewing, not opening |
| Download (`<a download>`) | The browser’s rule for the type | Intercepted, opened with Launch Services | **Chosen** |
| `file://` link | Blocked from an `http` page | Not needed | Not viable |
| Custom URL scheme handled by the app | Hands off when the app is installed | Not needed | Later, if wanted |
| Server route that runs `open` | Opens on the server’s machine | Not needed | Rejected |

- **Download** is the closest a page can come to the default handler in a browser.
  Safari opens “safe” files, PDFs and images among them, in their default app after
  downloading, and that preference is on by default.
  Chrome lists the download and lets the user open it, or always open that type.
  Firefox has a per-type setting: its own viewer, the system default, or save.
  Each leaves a copy in the Downloads folder.
- **A custom URL scheme** (`metabrowser://open?…`) would reach the app from any browser,
  but any website could fire it, so the app would have to confirm every request, and
  under `metab --remote` the file is on another machine.
- **A server route that runs `open`** acts on the machine the server runs on.
  Under `metab --remote` that is the remote host, and on any machine it lets a page that
  can reach the port launch applications.

## Design

### Approach

Three principles, from what the app already does:

1. **The page asks for a web-standard action; each host carries it out its own way.**
   `PagePrintRequests` replaces `window.print` in the app so the page’s Print button
   prints natively, and `WebViewRequests` intercepts marked GitHub links in an isolated
   content world. The Open link follows them: a download in a browser, Launch Services in
   the app.
2. **No host detection in plugins.** Nothing reads the user agent or asks whether it is
   in the app. If a later feature needs to know what its host can do, the app publishes a
   descriptor of action names, never a host name; see
   [Host Capabilities Later](#host-capabilities-later).
3. **The facts that gate a local action are decided where they are known.** The app
   knows its own session, so it knows whether a path is a file on this disk or bytes of
   a pinned revision or mirror; the server is never asked to launch anything.

### What Decides Which Actions a PDF Gets

Three facts, each read where it is known, decide what the plugin draws:

| Fact | Values | Known by | How the plugin reads it |
| --- | --- | --- | --- |
| Host | the macOS app, or a browser | the page’s host | `mb.host.supports("open-file")` |
| Subject | a folder on disk, or a pinned revision or mirror | the server | `mb.sourceKind()`: `filesystem` or `git_revision` |
| Trust profile | active content on or off | the server | `mb.capabilities().activeContent` |

- **Host** is the one fact the server cannot know: any browser can reach the app’s
  server port, and `--exit-on-eof` marks how the server was started, not who is viewing.
  So the app says it, in the page.
- **Subject** decides what Open opens in the app: the file itself for a folder, a
  read-only copy of the served bytes for a revision or mirror, which has no file on
  disk.
- **Trust profile** decides whether the viewer can be inline.
  The untrusted shell policy has `object-src 'none'` (`untrusted_shell_csp` in
  `capabilities.py`), which blocks `<embed>`. A pinned revision or mirror is always
  served under it, so every GitHub URL, pull request, and `--untrusted` folder gets the
  card instead of the inline viewer.

What the plugin draws from them:

| Host | Trust | Inline viewer | Actions |
| --- | --- | --- | --- |
| App | active | yes | Open, Download |
| App | inert | no, a card | Open, Download |
| Browser | active | yes | Download, Open in new tab |
| Browser | inert | no, a card | Download, Open in new tab |

- **Open** (app only) opens the file in the app macOS assigns to PDF, Preview unless the
  user chose another.
- **Download** saves a copy: the app shows its save panel, as for any download, and a
  browser follows its rule for the type, which in Safari opens the PDF in Preview by
  default.
- **Open in new tab** (browser only) shows the PDF in the browser’s viewer at full size.
  A top-level `/raw` document renders under the sandbox, as measured above.
  The app leaves it out: its Open already shows the PDF at full size, in Preview.

### Components

#### The `pdf` Plugin

Everything PDF-specific lives in `src/metabrowser/builtin_plugins/pdf/`:

- **`manifest.toml`:** two `[[kind]]` rules with `id = "pdf"`, which combine with OR.
  One matches the magic `%PDF-` (hex `255044462d`) at offset 0, for a PDF whose prefix
  sniffs as binary, whatever its name; the other matches `exts = [".pdf"]`, for a PDF
  whose first 8 KiB is plain ASCII and so sniffs as text.
  One `[[view]]`, `preview`, labelled PDF, client-rendered, default, and not printable:
  the browser’s viewer prints the PDF itself, and Command-P on the page prints the
  shell’s line saying the view is not printable.
- **`index.js`:** registers `pdf/preview`. It draws an action bar and, below it, either
  the viewer or the card; it holds no state but its elements, and `dispose` removes
  them. The viewer is `<embed type="application/pdf" src="/raw?path=<identity>">`,
  filling the content area’s height.
- **`styles.css`:** the bar, the card, and the viewer’s height, in design tokens.

The links use `/raw`’s query form with the path’s identity, which every subject answers.
The path form is refused for a pin (`git_revision_raw` answers 409). Download carries
`download="<basename>"`, since the query form’s file would otherwise be named `raw`.

#### SDK Additions

Two read-only accessors on `window.metabrowser`, both additive, so `PLUGIN_SDK_VERSION`
stays `0.8`:

- **`mb.host`:** `supports(action)` and `actions()`, read from a frozen
  `window.metabrowserHost` the host publishes.
  A browser publishes none, so it supports nothing.
  Plugins ask about an action, never about a host name, so another host (an app for
  another platform, an editor’s web view) can offer the same action by name.
- **`mb.capabilities()`:** `{activeContent, mutations}`, from the `CAPABILITIES` block
  the server already writes into `METABROWSER_SETTINGS`, the profile this page was
  served under.

Both are installed on `window.metabrowser` by `static/view-composition.js`, the
compositor every view mounts through, not by the eager `plugin-sdk.js`: they put the
shell 226 bytes over its startup-script budget, and only a view reads them
(`performance-budgets.toml` has the measurement).

#### The App’s Open-File Bridge

In `apps/macos`, beside `PagePrintRequests` and `WebViewRequests`:

- **Host descriptor:** a user script at document start, in the page’s world and its main
  frame, defines a frozen `window.metabrowserHost = {actions: ["open-file"]}`. It skips
  a document with an opaque origin, so a sandboxed `/raw` document gets none.
  It is a hint for drawing; the bridge checks every request itself.
- **Open-file requests:** a capture-phase click listener in an isolated content world,
  as `WebViewRequests` installs, takes a trusted, unmodified primary click on an
  `a[data-metabrowser-open-file]`, prevents the link’s default, and posts the link’s
  `href`, the attribute’s value (`filesystem` or `git_revision`), and its `download`
  name. The listener skips a document with an opaque origin, and the handler accepts a
  request only from the main frame of the server’s origin
  (`NavigationPolicy.isAppDocument`), naming a `/raw` address on that origin.
- **Opening:**
  - For `filesystem` in a folder window, the app resolves the `path` parameter under the
    folder, takes the real path, and requires it to be a regular file inside the
    folder’s real path; then Launch Services opens it.
  - For `git_revision`, or in a repository window, WebKit downloads the `href` into the
    app’s cache folder (`Caches/<bundle>/Opened/<unique>/<name>`). The app marks the
    copy read-only and quarantined (`URLResourceKey.quarantinePropertiesKey`), then
    opens it.
  - A failure shows an alert that names the file and the reason.
- **Which types open:** only a file whose type conforms to `com.adobe.pdf`,
  `public.image`, or `public.audiovisual-content`, and not to `public.svg-image`: an SVG
  runs scripts, and its default handler is often a browser (`OpenFileTypes` in
  `OpenFilePlan.swift`). Any other is refused, and the alert offers Reveal in Finder for
  a file on disk. A copy is checked by its name before it is downloaded and by its
  content type after. The default handler of a script, an application, an installer
  package, a disk image, or an internet location runs or mounts something, and a page’s
  link should never do that.
  The bridge is generic, so a later plugin widens the list in one place.

### What Stays Unchanged

- `/raw`, its sandbox, and the untrusted shell policy.
- A Markdown link to a PDF, which already opened the file’s view.
  A Markdown embed of one changed in Phase 2 (`mb-x0a6`): see
  [Decisions for Phase 2](#decisions-for-phase-2) and Open Question 2.
- The shell’s file header, which keeps Copy path in its eyebrow and View on GitHub in
  its corner (design system, View Headers).

### Host Capabilities Later

The descriptor is how any later feature asks what its host can do: Reveal in Finder,
Open in an editor, Quick Look.
Each is an action name the app adds to `actions` and a handler it installs; the plugin
asks `mb.host.supports(name)`. A feature that needs the subject or the profile reads
them as above, so no feature needs to know which host it is in.

## Decisions for Phase 2

The owner decided these on 2026-11-24, after Phase 1 was served on a GitHub repository
and its pull request showed a PDF as a binary file’s line and a note.

- **Embed only on the file page, on every source.** The file’s own page shows the
  browser’s viewer for a trusted folder, an `--untrusted` folder, and a pin alike, which
  needs the untrusted page policy to admit `object-src <origin>/raw` (Open Question 1).
  Seeing more is worth it there.
  No other surface embeds a viewer: a diff, a Markdown page, or an overview that holds a
  PDF must not grow heavy because of it.
- **A preview everywhere else.** A small image of the first page, rendered on the server
  and kept in the cache keyed by a hash of the PDF’s bytes, so it is idempotent, shared
  by every source holding the same bytes, and refreshed by a new key when the bytes
  change. Clicking it opens the PDF in its default app, or downloads it where no app is
  assigned or the host cannot open files.
  Download is always offered.
  On the file page it stands in while the viewer starts.
  In a Markdown document the card links to the PDF’s view in Metabrowser instead, by the
  owner’s rule that default links keep the reader in Metabrowser’s views (`mb-8nnc`).
- **No PDF JavaScript.** No PDF.js or other JavaScript PDF library: the browser’s viewer
  draws the file page, and the preview is a static image.
  The preview is rendered by `pypdfium2` (PDFium) in a bounded subprocess.
- **Plugins declare their Python packages.** Each plugin’s manifest lists the
  third-party packages it imports, and a check keeps the lists true, so the packages
  only plugins need are known if the plugins are moved out of the package.
  `pypdfium2` arrives declared by `pdf` as plugin-only.
- **Links keep the reader in Metabrowser.** A Markdown link or embed to a PDF opens its
  view in Metabrowser, not `/raw` (Open Question 2); the general rule is `mb-8nnc`.
- **A `.pdf` is claimed by its bytes.** A file named `.pdf` that does not start with
  `%PDF-` gets the text or bytes view, not a viewer that shows an error.
- **The viewer’s title stays.** Chrome titling its toolbar `raw` is accepted (Open
  Question 3).
- **A threat model first.** Admitting `/raw` objects on untrusted pages and parsing
  untrusted PDFs on the server are justified against a written threat model (`mb-31vb`),
  and each policy and its accepted risk is documented (`mb-cvpn`).

## Implementation Plan

Phase 1 landed as one pull request: the plugin, the SDK accessors, and the app’s bridge
together, since the app’s contract pins the marker the plugin draws.
Phase 2 is stacked on it, one pull request for each group below that is ready.

### Phase 1: PDF Plugin and the Open-File Bridge

- [x] `pdf` plugin: manifest, view, styles, and the lists of built-ins (the shim’s,
  `test_plugin_requirements.py`, `check_distribution.py`, `cli-plugins` and the plugin
  counts in other goldens)
- [x] SDK: `mb.host` and `mb.capabilities()`, their types in `types.d.ts`, and
  `docs/plugin-sdk-reference.md`
- [x] Parity: `kind: pdf` in `cli-show.tryscript.md`, the `pdf.preview` functional row
  with a browserless session and golden, and a paint exemption for the native viewer
- [x] App: host descriptor, open-file requests, the opening and type policy, alerts,
  their tests, `metab-contract.toml` entries, and the app documents
- [x] Map row in `arch-views-models-routes.md`, a `docs/plugin-sdk-reference.md` note,
  and a changelog fragment
- [ ] Verification: the inline viewer and each action in Safari, Chrome, and the app, on
  a folder, a pinned revision, and an `--untrusted` folder

### Phase 2: Previews, the Embed Everywhere, and Plugin Dependencies

Ready now:

- [x] Plugin Python dependencies (`mb-vdh3`): a `python_requires` manifest field, and
  `devtools/check_plugin_deps.py` in `make lint-check`, which holds every plugin import
  to a declaration and every declaration to an import and a runtime dependency, fails a
  runtime dependency nothing imports (`psutil` moved to the dev group), and prints the
  plugin-only packages (today `prettyfmt`, for `agents`). `metab --plugins --json` and
  `--plugin NAME` show each list.
  Which packages are plugin-only is the check’s answer, not the CLI’s: telling needs
  every core import, which a source check reads and an installed `metab` should not.
- [x] Claim by bytes and no viewer in a diff (`mb-d00o`): the `.pdf` rule requires
  `%PDF-`, and the surfaces session asserts a mounted diff holds no `<embed>`,
  `<object>`, or `<iframe>`
- [x] The app (`mb-0fwu`): a pin’s copy named with the extension of its served type, and
  Open saving to Downloads where no app is assigned.
  `OpenFileTypes.copyName` names the copy from `/raw`’s `Content-Type`, renaming only to
  a type the app opens, and the copy is checked by that name; a name that gives no type
  now downloads rather than being refused first.
  `OpenFileHandoff` and `OpenFileSaves` save a copy in Downloads, never replacing a
  file, where `NSWorkspace.urlForApplication(toOpen:)` names no app.
  The contract declares the reading as `raw-media-type`.
- [x] The threat model and security policy (`mb-31vb`, `mb-cvpn`):
  [arch-threat-model.md](../../architecture/arch-threat-model.md), with each threat’s
  policy, evidence, and accepted risk, its known gaps as beads, and SECURITY.md’s
  summary for users. It decides the preview’s rendering rule: an untrusted source’s PDF
  is rendered only in a sandboxed child (no network, no writes, a deadline; on macOS a
  `sandbox-exec` profile), and where none is available its card has no image

After the threat model:

- [x] The embed on every file page (`mb-g427`): `object-src <origin>/raw` and
  `frame-src <origin>/raw` in the untrusted page policy (Chrome draws an `<embed>`’s PDF
  in a frame of its address and checks `frame-src` too, measured by the Chrome test),
  pinned by the policy tests, the surfaces golden showing `viewer` on every surface, and
  the Chrome test loading it untrusted with no violation while an object at another
  address is refused
- [x] The preview (`mb-7tcl`): `/api/plugin/pdf/preview` (by `path`, or a blob by `oid`)
  and `/api/plugin/pdf/preview-image`, which render the first page with `pypdfium2` in a
  child process bounded in time, CPU, input, and output (and address space on Linux),
  and keep the PNG in the cache keyed by content, renderer version, and size, written
  atomically and evicted least recently used past a measured bound.
  Where it differs from the plan:
  - The child runs `python -I -B render_child.py` by its path, not `-m`: importing the
    package cost about 200 ms of every render.
  - The area is `plugins/pdf/previews/`, inside the plugin cache directory
    `plugin_api.plugin_cache_directory` keeps owner-only, not a new top-level area.
  - Where the probe finds a sandbox, a trusted folder’s PDFs are rendered in it too; the
    T7 rule decides only what happens without one (`preview_isolation.isolation_for`).
  - The card is drawn in a diff’s binary `.pdf` change (its new side, or the old one for
    a deletion, by blob) and as the first page behind the file page’s viewer.
    Folder overviews have no thumbnail mechanism to draw it in, so they have none; a PDF
    named without `.pdf` gets no diff card, since the comparison does not sniff a side;
    and a diff’s card has no Open or Download of its own, since `/raw` serves only the
    served tree, so the file bar’s View file reaches them.
  - The evidence is `cli-api-pdf-preview.tryscript.md` (render, reuse, the same bytes
    under another name, a changed file, no PDF, an unreadable one, the refusals), the
    surfaces golden’s first-page and card lines, and `tests/test_pdf_preview*.py`.
- [x] Links (`mb-x0a6`): Markdown links and embeds to a PDF open its view and draw the
  card. A link (`[x](report.pdf)`, `[[report.pdf]]`) already reached the view.
  An embed (`![](report.pdf)` and `<img src="report.pdf">`, which KPress keeps as an
  image, `![[report.pdf]]`, and an `<object data="report.pdf">` should one reach the
  enhancer) is a slot holding a plain link to the view, named by the file, until
  `mb.plugins.load("pdf")` answers, then the card (`mountPdfCard`) with one View link to
  the view (`link-enhancer.js` `mountPdfEmbed`; `markdown` now requires `pdf`). The kind
  is decided by the authored `.pdf` extension, as an image’s is; a PDF named without it
  embeds as before, through `/raw`. Where it differs from the plan:
  - The card in a document links to the view, not the default app (Decisions for Phase
    2), and its image is not a link, as `card.js` draws it everywhere.
  - KPress drops `<object>`, `<embed>`, and `<iframe>` under both profiles and says so
    in `sanitizer_diagnostics`, so neither profile can hand the page a viewer; only the
    image forms and the wiki embed reach the enhancer.
  - Under the untrusted profile the inert allowlist drops the wiki placeholders’
    attributes, so `![[report.pdf]]` is its text there, as every wiki link is; the image
    forms draw the card in both profiles.
  - A card prints its first page only once it has asked for it, which it does near the
    viewport; `print-ready.js` then makes the image eager.
    One the reader never neared prints as its name and View link.
  - Where the plugin cannot load the slot keeps its link, and a document replaced before
    the plugin answers mounts no card.
  - The evidence is the `pdfEmbeds` block of `cli-ui-markdown-functional.tryscript.md`,
    the PDF section of `cli-api-untrusted-markdown.tryscript.md` (what KPress keeps of
    each form, trusted and untrusted), the wiki enhancer’s replacement checks in
    `tests/dom/markdown-wiki-enhancer-behavior.js`, and the resolver fixtures’ `pdf`
    media kind.

## Testing Strategy

- **Classification:** a PDF with a binary prefix, one with an ASCII prefix, a file named
  `.pdf` that is not a PDF (it stays `pdf` by name, and the viewer shows the browser’s
  error), and a PDF with another name.
  Fixtures carry a high byte after the header, as real PDFs do.
- **Browserless session** (`tests/dom/pdf-preview-session.js`, golden
  `cli-ui-pdf-preview.tryscript.md`): the exact production `index.js` mounted for each
  row of the actions table, with the `/raw` URLs a folder path and a pin’s wire produce,
  replacement, and disposal.
- **Every surface, from the real server** (`tests/test_pdf_surfaces_session.py` records,
  `tests/dom/pdf-surfaces-session.js` replays, golden
  `cli-ui-pdf-surfaces.tryscript.md`): for a trusted folder, an `--untrusted` folder,
  and a pin, the shell’s trust block and embedding policy, the file route’s kind and
  views, and the `/raw` answer each action links to, with the production view mounted on
  them in a browser and in the app; and the pin’s comparison mounted through the
  production diff view.
  Its transcript says, one line per file per surface, whether the reader sees the
  viewer, the note, or a binary file’s line, and its test holds that a drawn viewer is
  on a page whose policy admits it and that every action reaches the PDF. It found the
  extensionless PDF answered as `application/octet-stream`, which `/raw` now types by
  its leading bytes.
- **SDK:** `mb.host` with no descriptor, with one, and with a malformed one;
  `mb.capabilities()` under each profile.
- **Swift, pure:** the request parsing, the path resolution (`..`, a symlink out of the
  folder, a directory, a missing file), and the type policy.
- **Swift, WebKit:** a trusted click reaches the handler and the link does not navigate;
  a scripted click and a click in a sandboxed `/raw` document do not; the page cannot
  post to the isolated handler; the descriptor appears in the page and not in a
  sandboxed document.
- **Manual:** the matrix in the last task of Phase 1, with screenshots in the pull
  request.

## Rollout Plan

The plugin and the SDK accessors ship in the next `metab` release.
The app reads no new server field: it reads the plugin’s marker, which its contract
pins, so `MetabRequirement.minimumRelease` stays where it is.
An older app shows the plugin’s Download and Open in new tab, since it publishes no
descriptor.

## Open Questions

1. **The inline viewer for untrusted subjects.** `object-src` could admit the query form
   of `/raw` alone (`object-src <origin>/raw`; a source path without a trailing slash
   matches that exact path, and the query is not part of the match).
   Every `/raw` answer is sandboxed, so an object there is a PDF in the browser’s
   viewer, an image, or a scriptless opaque document.
   That would give GitHub URLs and pull requests the inline viewer.
   Recommendation: make that change in its own pull request, reviewed as a policy
   change. **Decided:** admit it, after the threat model (`mb-g427`).
2. **Markdown embeds.** `![[report.pdf]]` stays a link to `/raw`, which replaces the
   page. Should it instead link to the file’s view in Metabrowser, or draw the plugin’s
   card? Either is a change to the Markdown plugin.
   **Decided:** the view, with the card for an embed (`mb-x0a6`). Landed in Phase 2: the
   embed is the card, whose one link opens the view.
3. **The viewer’s title.** Chrome’s viewer titles its toolbar with the address’s last
   segment, `raw`, since the plugin uses `/raw`’s query form, the one a pin answers.
   The path form would show the file’s name for a folder.
   Is that worth a second address for folders only?
   **Decided:** no.
4. **A size bound.** The viewer runs out of the page’s process and loads the file
   progressively, so the plan sets no bound on the file’s own view.
   The verification task measures a large PDF; a bound comes only from that measurement.
5. **An extensionless PDF in the app.** Open reaches the app’s type policy, which reads
   a file’s type from its name (`OpenFileTypes.type(of:)`) and so refuses one with no
   extension, which Launch Services would not open in Preview either.
   A pin’s copy could take an extension from the served type; a folder’s file is opened
   as it is. **Decided:** name a pin’s copy by its type, and download where no app is
   assigned (`mb-0fwu`).

## References

- Bead `mb-df0r`: the survey, measurements, and options
- [Menu primitives and file actions](../paused/plan-2026-08-06-menu-primitives-and-file-actions.md)
- [Opening anything from the CLI and the app](../active/plan-2026-11-17-open-anything-from-cli-and-app.md)
- [Rendering large content](../../../arch-large-content-rendering.md)
- [Plugin system](../../architecture/arch-plugin-system.md) and
  [Parity Registry](../../architecture/arch-parity-registry.md)

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
