# Design System

Metabrowser’s interface is an information-dense developer tool.
Its design system prioritizes readable file contents, stable spatial relationships,
keyboard-sized controls, and consistent status cues over decorative chrome.

Use the [token layers](#token-layers) for colors and spacing and the
[control families](#control-families) for actions.
The [Icon Catalog](design-system-icons.md) identifies the glyph for each action or
object.
[Reader Messages](design-system-messages.md) covers errors, notices, and recovery
instructions. To tune typefaces, numeric variable-font weights, monospace scales,
scrollbars, and widgets live against real repository docs, diffs, and overviews, run
`make playground` (`python -m devtools.design_playground`).

## Principles

Each principle states a reusable rule first, followed by concrete examples from the
interface and the check that holds it where one exists.

1. **The selected item is primary.** Navigation and surrounding chrome stay compact so
   the active document, diff, pull request, or folder overview receives most of the
   viewport.
   - *Examples:* Sidebar rows cap to two lines with compact metadata; view headers keep
     status, counts, and actions in thin rows so prose and diffs start above the fold.
2. **Color has one meaning.** Status, file type, chart threshold, and selection colors
   come from semantic OKLCH tokens rather than ad-hoc literals.
   - *Examples:* Pull-request purple (`--github-pull-merged`), freshness amber
     (`--file-age-live`), and destructive red (`--status-error-text`) never swap roles
     across plugins; `tests/test_design_vocabulary.py` rejects raw hex, `rgb()`, and
     `hsl()` literals.
3. **Text remains selectable.** Render labels and data as real DOM text, and opt every
   informational view into selection in the native macOS app; reserve canvas for charts.
   - *Examples:* Commit SHAs, branch names, file paths, metadata chips, and table cells
     stay copyable DOM nodes rather than painted bitmaps.
4. **Large content degrades gracefully.** Truncation, lazy mounting, virtualization, and
   background indexing remain honest and visible to the reader, and every size bound is
   backed by a measurement.
   - *Examples:* Windowed lists (`mb.objects.mountList`) keep mounted DOM rows bounded
     while scrolling long histories; raw huge-file partial-content notices state the
     exact loaded range. See [rendering large content](arch-large-content-rendering.md)
     for the cost model, strategy ladder, and measured limits.
5. **Light and dark themes share semantics.** Theme overrides adjust lightness and
   chroma for contrast against the theme’s background, never the meaning or hue of a
   token.
   - *Examples:* Every chromatic token defined in both themes keeps the same OKLCH hue
     while meeting AA contrast (`tests/test_design_vocabulary.py`).
6. **Everything is effortlessly fast.** Speed is a product requirement, not an
   afterthought, and a visible loading state is a failure to plan rather than a neutral
   way to spend time.
   - *Examples:* Prefetch subfolders in view and the next surface of the selected item
     when cost is bounded; stage asynchronous replacements off-screen and swap
     atomically while keeping prior useful content visible.
     Where waiting is unavoidable, [Motion](#motion) governs what may appear and when.
7. **Never make the user click for the obvious.** When the reader’s intent is already
   clear, fetch and update automatically in place rather than gating progress behind a
   manual button; reserve explicit actions for real resource bounds, explicit user pins
   or pauses, and error recovery.
   - *Examples:* Live views update in place while preserving scroll position
     ([Automatic Live Updates](#automatic-live-updates)); scrolling toward the end of a
     list, feed, table, or dropdown automatically loads the next page instead of showing
     a `"Show more"` or `"Load more"` button; only huge raw-file partial-content safety
     caps (`.metabrowser-load-more`), user-pinned comparisons, and failed-fetch `Retry`
     controls ask for a click.
   - *Enforced by:* `test_live_updates_follow_automatically_by_construction` in
     `tests/test_design_vocabulary.py`.
8. **States are shapes, never status prose.** Communicate transient waiting and
   background refreshing through silence inside the quiet period, breathing
   placeholders, breathing existing factual content, or a single delayed neutral
   spinner—never by writing status sentences onto the page.
   - *Examples:* Missing panels reserve space with
     `createLoadingProgress("missing", ...)` placeholders; refreshing `/pulls`,
     `/issues`, `/pull/<N>`, or `/issue/<N>` breathes the existing `"Updated 3 min ago"`
     age or mounts a delayed neutral spinner instead of painting `"Refreshing…"`,
     `"Fetching…"`, `"Checking…"`, or bare `"Scanning…"`; visible words beside a spinner
     are reserved strictly for measured numeric progress (`"~1,200 files scanned"`,
     `"34 of 120 checked"`).
   - *Enforced by:* `tests/test_loading_states.py` and
     `test_only_the_sdk_constructs_browser_progress_markup` in
     `tests/test_design_vocabulary.py`.
9. **Reflect the true underlying model consistently at every density.** Stay faithful to
   how Git and GitHub actually work without hiding real objects or dumping low-level
   plumbing into tight spaces: keep one canonical visual vocabulary across densities,
   lead with high-signal cues at a glance, and expose every underlying object type
   cleanly on inspection.
   - *Examples:* Issues and pull requests carry the same comment-tally icon across
     compact nav rows (avatar-only with no author name), overview wide rows, detail
     headers (with constituent conversation vs.
     review breakdown in PR tooltips), and activity rows; PR reviews surface semantic
     verdicts (`Approved`, `Changes requested`, `Review required`) rather than inflated
     wrapper-review counts; activity feeds lead with workflow milestones (stacks landed,
     releases, PR merges) while linking every underlying commit, tag, and branch event
     for inspection without data loss.
10. **Minimize visual tiers, and make real distinctions unmistakable across more than
    one dimension.** Keep the visual vocabulary sparse—never invent near-duplicate font
    sizes, weights, or borders when fewer tiers are clearer—and when two elements carry
    an essential difference in role or state, coordinate at least two quiet, intentional
    dimensions rather than a timid single-axis tweak or color alone.
    - *Examples:* Avoid three subtly different text sizes where two suffice, and when
      genuine fine print sits beneath serif prose, separate it across size, typeface
      (sans), and muted ink together; keep chooser options at identical font size and
      weight (zero layout jitter) while signaling selection through both a surface/ink
      change and a pre-budgeted checkmark; distinguish merged PRs from unmerged closed
      PRs by hue, shape, and completion mark together (purple merge glyph with
      upper-right checkmark vs.
      red glyph with `×`, mirroring the completed issue checkmark); and render merge
      commits in the Commits tab at regular weight so substantive authored commits stand
      out over integration merges—ensuring legibility on monochrome displays and for
      readers with color-vision impairments.

## Token Layers

`static/styles.css` defines tokens in layers:

- base surfaces, text, borders, links, and shadows;
- semantic status colors;
- file-type foreground, background, and border triplets;
- aggregate-distribution category, track, and neutral-tail colors;
- chart colors and annotation states;
- component dimensions, radii, typography, and motion.

Components consume semantic tokens.
They should not copy OKLCH, HSL, or hexadecimal values from another component.
When a new concept needs a color, add a token with a semantic name and define its
dark-theme override alongside it.

Color families use OKLCH because its lightness and chroma steps are more perceptually
uniform than HSL steps.

Plugin styles may consume host tokens.
A plugin-specific visual language belongs in the plugin stylesheet, including any new
domain tokens, rather than in core `styles.css`.

## Color and Theming

**Every color is declared in `oklch`**: there are no hex, `hsl`, or `rgb` literals, and
`tests/test_design_vocabulary.py` rejects new ones.
One notation is not a style preference: `oklch` separates the three things a theme has
to reason about, lightness, chroma, and hue, so they can be compared across tokens and
across themes. In `hsl` they cannot, so a token’s chroma or hue can drift between themes
without anyone choosing it.

> A token defined in both themes names **one color seen against two backgrounds**: its
> **hue is the invariant**, while lightness and chroma are tuned for the background it
> sits on: dark surfaces generally want less chroma, not more.

Near-neutrals are the one exemption: below the near-neutral chroma (`_NEUTRAL_CHROMA` in
`tests/test_design_vocabulary.py`) the hue is not perceptible, so requiring it to match
would constrain a number nobody can see, and would force the dark theme’s cool grays to
adopt the light theme’s warm ones.

Consequences worth knowing:

- A token that needs a different hue in one theme is two different colors and should be
  two tokens with names that say so.
- A token defined in one theme only is a bug in waiting: a literal tuned for a light
  background is unreadable on a dark one.
- The graph lane colors are the documented exception, and the reason is in the
  stylesheet beside them: they are one *set*, chosen so the five stay distinguishable
  from one another, and that property belongs to the set rather than to any member, so
  they are identical in both themes and are never returned individually.
- A GitHub label’s colors are the other exception
  ([Label Colors](project/architecture/arch-plugin-github-interface.md#label-colors)):
  the color is GitHub’s data, not a token, and the formula that paints it is
  github.com’s, written in `rgb()` and `hsl()` of the label’s own custom properties, so
  it paints what github.com paints.

`tests/test_design_vocabulary.py` enforces both halves: every color is `oklch`, and
every chromatic token defined in both themes carries the same hue in each.

The `agents` plugin keeps the one categorical palette a plugin owns: a color for each
event kind and each tool family, `--agent-kind-<kind>-*` and `--agent-tool-<family>-*`
in `builtin_plugins/agents/agent-log.css`, each with a `-bg` and `-text` for a badge and
a `-fill` for a chart series, a tally bar, or a timeline segment.
A kind is one color in every place it appears, and the agent and the origin are labels,
never colors. `tests/test_agent_kind_palette.py` holds each `-text` to the contrast of
its `-bg` in both themes, each token to its hue between themes, and every pair of fills
in a theme to `MIN_FILL_DISTANCE`, since kinds and families are drawn together.

## File Age

File age is one shared primitive across navigation rows, file headers, recent-filter
menus, Live badges, Group by’s age sections
([Grouping the Files Tree](project/architecture/arch-interface-files.md#grouping-the-files-tree)),
and plugin-rendered age labels.
Each state owns two parallel OKLCH tokens in `static/styles.css`:

- `--file-age-<state>` is an accessible text foreground
- `--file-age-fill-<state>` is a translucent surface or area fill

Live is an activity state, not an elapsed-age bucket, but it shares the freshest amber
token and bold weight with the freshest tier.
That warm family stays distinct from the deeper destructive red and from success green,
and from the orange of the shell’s warning ink, which a merge conflict takes
([Pull Request Status Vocabulary](project/architecture/arch-plugin-github-interface.md#pull-request-status-vocabulary)):
an age is never read as a warning.
The freshest tier is a step before the minute tier’s yellow, near enough to read as the
same ramp and far enough to be told from it at a glance; the comment beside
`--file-age-live` in `static/styles.css` records the step and the distance from the
warning ink. The elapsed-age tiers are `AGE_TIERS` in `static/formatters.js`. They move
from amber through yellow-green while chroma and prominence fall monotonically toward a
warm neutral.

Text color is the sole age hue signal; dates and Live labels never gain a dot, swatch,
or adjacent color cue.
Light-theme text takes the hues of the approved reference ramp, amber for Live and the
freshest tier, then a high-saturation yellow followed by progressively quieter
yellow-green and neutral endpoints, at a lightness dark enough to read as UI text and a
chroma high enough to carry the color in the text alone.
The `.age-live` and `.age-*` classes select tokens only, so new consumers reuse the
primitive rather than reconstructing colors.
The navigation age menu’s Live entry and under-one-minute labels in file rows therefore
have identical computed color and bold weight.

Adjust this family only at its token definitions, preserve the semantic ordering in both
themes, and run `tests/test_file_age_palette.py` to verify the approved light palette,
OKLCH structure, semantic ordering, and dark-theme surface contrast.

### Age

One primitive produces every age: `MetabrowserFormatters.age()` returns a label and
freshness class (`.age-live` … `.age-old`), and the shared class rule owns its hue,
weight, and tabular numerals.
One builder draws every age shown: `ageLabel` and `ageLabelHtml` in
`static/formatters.js` draw a span of the label in its freshness class, after the call
site’s own class. `retellAge` in `static/plugin-sdk-views.js` tells a drawn age again as
time passes, swapping its freshness class, the one in the `age-` namespace, and keeping
every other. It is not a startup script’s, as only a view that keeps its ages tells them
again. Plugins reach them as `metabrowser.ageLabel`, `metabrowser.ageLabelHtml`, and
`metabrowser.retellAge`. So no surface puts an age on the page without its ink, and a
call site’s class only places the age.
No stylesheet sets an age’s color, weight, size, or numerals but the freshness rule, and
`tests/test_age_single_source.py` holds both halves: no rule whose subject is an age
sets them, and no module paints an age from `formatAge`’s class.
It also holds the `age-` namespace to freshness classes, so a call site names its own
class `<surface>-age`. A Pulls row’s age drew gray when its column’s rule set `--muted`
on it, a selector more specific than the freshness rule’s. It sets no size: an age reads
at the size of the text it sits in, a navigation row’s or a header line’s
([Type Scale](#type-scale)). Dense navigation uses the compact style (`<1m`, `5m`, `2h`,
`3d`, `2w`). Full metadata and conversation cards use the relative style: `2h ago`,
`just now`, or `in 2h` for a future timestamp.
In relative ages with an affix (`45m ago`, `in 2h`), only the duration (`45m`, `2h`)
receives the freshness color, recent bold weight, and tabular numerals (inside
`<span data-age-value>`); the repeated affix (` ago`, `in `) is `--muted` at regular
weight wherever the age sits, body text included.
Prominence matches significance: the duration carries the signal, so styling it alone
keeps relative ages harmonious with compact ages (`45m`) in dense navigation.
Unknown times have no age label.
The Pulls sidebar, file tree, compact Git history, and the ref selector’s list remain
condensed navigation; PR headers, comments, reviews, full commit summaries and file and
folder view headers use relative ages.
Call sites choose the presentation style and positioning, never their own suffix,
abbreviation, color, weight, or size.
A plugin draws an age with `metabrowser.ageLabel` and puts the exact time in its `tip`,
its `data-tip-text`, on a surface that has tooltips
([Tooltips Add Information](#tooltips-add-information)). `metabrowser.formatAge` gives
the label alone, for words: an accessible name, or a sentence.
Offline notices such as “Offline · fetched 2 min ago via GitHub CLI” retain their
sentence formatter. When a summary shows created or opened and updated ages, omit the
updated age when its displayed label matches the closed or merged age beside it, or else
the created or opened age, and add the exact updated time to the tooltip of the age it
repeats.

### Ages End the Row

In a list row with an age and no size, a timestamp or an age ends the row, right-aligned
at its end, so the ages of a list read as one column a reader scans down for what
changed last.
A Commits row’s age ends its line after the author icon (`.git-graph-age`),
a ref selector row’s after its commit (`.source-ref-selector-age`), an agents session
row’s after its title (`.agents-row-age`), and a guide’s commit row’s after its subject.
A table, such as the agents Sessions table or an event log’s rows, gives its times a
column of their own, so they read as one wherever its columns put it.
An age that is not in a list row stays where its words put it:

- inline prose, such as a card’s head, “jlevy commented 3d ago”;
- a page header’s metadata line, “Opened 3d ago · updated 2h ago”, which reads as a
  sentence;
- a single-line item with no column under it, such as a tally, “3,310 commits begun 4mo
  ago”.

A size outranks an age for the row’s end.
When a row shows both, its size or count ends the row, right-aligned, and its age sits
before it, because sizes compared down one column are worth more than ages are.
A Files tree row places the age just after the name and its size or count at the right
edge. Pull request and issue rows across the navigation sidebars, `/pulls` and `/issues`
overview pages, and Activity place the bold `#N` identifier in the upper-right corner
(preceded by the readiness glyph on pull requests) and follow one metadata order on the
second line: author, optional context (including `into [branch]` on Activity PR events),
age, and `[💬 N]` comment tally, with a pull request’s change totals right-aligned
directly below `#N` in Pulls lists or its canonical `[Layers] P/S` stack indicator
directly below `#N` in Activity.
Where a title wraps onto multiple lines (Pulls nav rows, Issues nav rows, stack menu
member rows, and pull request, issue, and stack page headers), the upper-right `#N`
identifier (and any line-1 header actions beside it) floats `inline-end` inside a
`display: flow-root` title block rather than claiming a dedicated vertical column.
Line 1 wraps cleanly with trailing breathing room to the left of `#N`, wrapped lines 2
and beyond span the full width below `#N`, and the subsequent metadata row stays
completely isolated below the `flow-root` title block.
Stack headings keep the same age spacing after the pull count.

## Latency

Operation latencies share one OKLCH spectrum across Event Log rows, detail facts, By
kind latency summaries, and Cloud Status GitHub API latency metrics, mirroring
[File Age](#file-age) and file sizes.
One helper owns the tier mapping — `latencyClass()` and `LATENCY_TIERS` in
`static/plugin-sdk-views.js` (exposed on `window.metabrowser.latencyClass` with zero
eager startup bytes) — and four shared classes in `static/styles.css` (`.latency-fast`,
`.latency-normal`, `.latency-moderate`, `.latency-slow`) bind the themed `--latency-*`
tokens and tabular numerals:

- Faster durations read lighter and greener (`--latency-fast`, `--latency-normal`) at
  normal weight.
- Mid-range durations shift into warm yellow (`--latency-moderate`).
- Slow durations take a darker golden yellow (`--latency-slow`) at bold weight
  (`--weight-bold`), never red (red is reserved for errors).

Active in-progress rows (`running` / `unfinished` / `still waiting`) pair the standard
inline progress spinner (`.spinner.spinner-sm`, stopped under
`prefers-reduced-motion: reduce`) with calm muted gray non-bold outcome text
(`--event-log-unfinished: var(--muted)`, `--weight-normal`) so active status matches the
neutral spinner and never competes with bold slow-latency readouts beside it; the
waterfall timeline bar uses warm orange-ish yellow (`--status-running`, well separated
from `--status-error`). `tests/test_design_vocabulary.py` holds WCAG AA contrast and
sRGB gamut bounds for every `--latency-*` and `--status-running` token in both themes.

### CLI-First Event Log Rows

Remote-focused Event Log and Cloud Status views (`filter=network` and remote-only
`traffic=` filters in `event_log_views.py`) promote real `gh …` and upstream `git …` CLI
invocations directly to top-level rows rather than nesting them under internal Python
background job wrappers such as `pull_cores._prepare`:

- **Lead with the actual command.** Subprocess rows show the scannable CLI invocation
  (`cli`, rendered in `--font-mono`) as the row headline and pair it with plain
  domain-language semantics (`summary`, rendered in muted `--font-sans` via
  `.event-log-semantic` in compact/narrow rows and inside the expanded detail drawer).
- **Never hide non-secret arguments behind ellipses.** `gh.loggable_args()` and
  `git/process.py:_loggable()` record non-secret field values, headers, `--jq` filters,
  and GraphQL queries in full (within `MAX_LINE_BYTES` in `event_log.py`) while strictly
  redacting credentials, tokens, URL userinfo, and sensitive headers or field names
  through `event_log.redact_secrets()`.
- **Reveal internal provenance at a deeper level.** Expanding any row displays its
  complete, shell-quoted, untruncated command, structured parameters (and full GraphQL
  query when present), response metrics, and internal caller context (`caller`: parent
  job label, Python job name, enclosing HTTP request, and network-slot queue wait),
  while full file logs and `filter=all` retain the complete
  `request -> job -> subprocess` waterfall.

## Typography

The shell uses a compact UI face for chrome, a monospaced face for rendered content, and
KPress typography for rendered Markdown.

### Faces: Chrome Is Sans, Content Is Mono

The dividing line is what the text *is*, not how technical it looks.

Chrome (everything the application itself says) uses `--font-sans`. That includes file
paths, and it includes the parent path and every ancestor segment: a path is navigation,
not code, so it reads in the same face as the navigation row it points at.
Key names, shortcut hints, labels, metadata, chips, tooltips, counts, and status text
are chrome too.

Monospace is for the user’s own content, where column alignment carries meaning:
highlighted source, code blocks, Markdown inline code, and raw log payloads.
Numeric alignment on its own does not justify monospace: byte counts, durations, and
timestamps stay sans and use `--tabular-numerals`.

One stack, `--app-mono`, serves all of it: `--font-mono` and KPress’s
`--kpress-host-font-mono` hook both read it, so highlighted source and the code in a
rendered Markdown document draw in the same face.
The platform face depends on the engine: SF Mono in WebKit (Safari and the macOS app),
and Menlo in Chromium on a Mac unless the user installed SF Mono.
Every monospace text rule normalizes rendered glyph height with `font-size-adjust`, so
optical x-height against enclosing prose stays invariant across monospace faces,
interface font sets, reading fonts, and rendering engines.
Commit-message prose (`.git-commit-body-plain` and `.github-commit-body-pre`) stays in
the chrome sans face, while code inside a commit body uses the monospace role.
The measurement behind the stack order sits beside `--app-mono` in `static/styles.css`.

The authoritative rule, the current list of deliberate exceptions, and the reasoning for
each live in the `── Typography roles ──` block of `static/styles.css`, next to the
tokens they govern. `tests/test_chrome_typography.py` enforces that list across the host
and plugin stylesheets, so a new monospace use site fails the build until it is
classified.

The shell’s font preload, Settings `Fontset` chooser (with its muted three-line
Sans/Serif/Mono role and customization summary directly below, sized to match the menu’s
`Default diff layout` chooser), and compiled stylesheet follow the active interface
fontset (`src/metabrowser/fonts/routes.py`, `src/metabrowser/fonts/css.py`, and
`src/metabrowser/static/fontset-switch.js`). Metabrowser ships seven curated fontsets in
fixed menu order (`kpress`, `public` as the default, `hanken`, `hyperlegible`, `noto`,
`plex`, and `system`), compiled deterministically into
`/api/fonts/fontsets/<id>.css?v=<etag>` and serving cached `.woff2` binaries exclusively
from same-origin `/api/fonts/blobs/<sha256>.woff2`. Every cached `@font-face` preserves
the typeface’s original family name with an explicit cache tag — `"<Family> (mb cache)"`
for primary roles, `"<Family> (mb cache, sidebar)"` for `font-display: optional` sidebar
faces, and `"<Family> (mb cache, <role> override)"` for role glyph overrides — with
automatic role disambiguation when two roles share a family, so DevTools font inspection
always identifies both the real typeface and its local cache origin.
A role may declare optional `size_adjust`, `stretch`, `feature_settings`, and
`overrides[]` (`unicode_range`, optional `size_adjust`, `stretch`, and
`feature_settings`) emitted directly onto its compiled `@font-face` rules: `public`
pairs Public Sans, Gelasio (`8.3°` italic matching Public Sans’s `8.1°` within `Δ0.2°`),
and Google Sans Code (native two-story `g` matching Public Sans) with an `Arimo`
`U+0030-0039` override to tighten Public Sans’s wide tabular numerals without
introducing a slashed zero; `hanken` pairs Hanken Grotesk, Charis SIL, and Google Sans
Code (native two-story `g` matching Hanken Grotesk); `hyperlegible` pairs Atkinson
Hyperlegible Next, Gelasio, and Google Sans Code (`ss01` single-story `g` matching
Atkinson) with a `Radio Canada` `U+0030-0039` override so its wide unslashed `0`
harmonizes with Google Sans Code instead of Atkinson’s reverse-slashed zero; `noto`
pulls Noto Sans, Noto Serif, and Google Sans Code (`ss01` single-story `g` matching Noto
Sans); and `plex` pairs the complete IBM Plex superfamily (IBM Plex Sans VF, IBM Plex
Serif, and IBM Plex Mono, sharing identical cap-height, x-height, and `2a/2g` anatomy
across all three roles).
`kpress` preserves stock KPress defaults, and every `delivery: cached` fontset preloads
its cached primary sans face (or falls back offline to bundled same-origin Source Sans 3
and PT Serif with matching baseline metrics and preload until pulled), while `system`
uses platform-native faces with no preload or network requests.

Rendered KPress math follows the active fontset and reading mode uniformly through
KPress’s Math Text contract (`src/metabrowser/fonts/css.py` and the on-demand module
`src/metabrowser/static/kpress-math.js`, loaded only when a rendered document contains
`.kpress-math-render` nodes so non-math pages pay zero startup bytes): `kpress` uses
KPress’s native PT Serif and Source Sans 3 math composites and tables; `system` sets
`data-kpress-math-text="katex"` on `<html>` so math uses stock KaTeX Computer Modern
without overriding Metabrowser’s host prose font stack; and every other cached fontset
compiles scoped `"MB Math Text - <id>"` and `"MB Math Text Sans - <id>"` composites
(preserving role `size_adjust`, OpenType features, and numeral overrides) paired at
runtime with offscreen-canvas KaTeX glyph measurements and cap-height/x-height scaled
KaTeX Greek `@font-face` rules.
A preload fetches a face even when the selected CSS stack never uses it, so the shell
reads the same `metabrowser.interfaceFont` cookie as the pre-paint font selection.
`test_shell_preloads_the_ui_font_only_when_the_font_set_uses_it` checks the generated
head for default, KPress, Public, Hanken, Hyperlegible, Noto, Plex, System, and
unrecognized preferences.

### Optical Fontset Calibration

Mixing independent sans, serif, and monospace typefaces at identical nominal CSS sizes
and numeric weights (`400`, `500`, `700`) produces three predictable visual defects:
toggling between Serif and Sans reading modes makes letters jump in height; inline
`<code>` feels too light or too tall beside heavier sans faces; and CSS bold weights
produce inconsistent contrast across typefaces whose `wght` axes have different slopes.
Every non-baseline curated fontset
(`src/metabrowser/data/fontsets/builtin/*.fontset.yml`) follows one repeatable
seven-step optical calibration procedure anchored to its own sans face (`kpress` keeps
stock KPress values unchanged as the reference default, aside from optically balancing
`mono_bold`):

1. **Fix the Sans anchor (`100%`, `sans_regular: 400`).** Measure the cached regular
   `.woff2` outlines directly from the font file: actual inked uppercase height (`A`,
   flat `H`), lowercase height (`s`, flat `x`), vertical stem thickness (mean mid-stem
   width of `n` and `I` in `em`), and average ink density (`ink/em²` on a mixed prose
   sample). Every other role in the fontset calibrates against these four anchor numbers.

2. **Balance uppercase (`A`) and lowercase (`s`) heights via geometric-mean scale.**
   Because one uniform scale factor multiplies both uppers and lowers, solve the
   log-least-squares optimum against the sans anchor for Serif and for standalone Mono:

   $$s_{\text{role}}^* = \sqrt{\frac{A_{\text{sans}}}{A_{\text{role}}} \cdot
   \frac{s_{\text{sans}}}{s_{\text{role}}}}$$

   Emit `roles.<role>.size_adjust` (percentage) on the compiled `@font-face` whenever
   $s_{\text{role}}^*$ departs from `100%` by more than `0.5%`, and scale
   `metrics.serif_char_advance` by $s_{\text{serif}}^*$ so document column measure
   tracks the scaled serif face.
   For inline `<code>` and Document `<pre>` blocks (where `styles.css` locks
   `font-size-adjust: 0.5` onto the parent’s `1ex`, canceling `@font-face`
   `size-adjust`), calibrate **both** `sizes.inline_code_scale` and
   `sizes.code_block_scale` with one uniform Step 2 geometric-mean ratio against the
   sans anchor (reproduced by `devtools/design_playground/assets/tuner.js`):

   $$\text{inline\_code\_scale} = 0.960 \cdot s_{\text{mono}}^* \cdot
   \frac{x_{\text{mono}}}{x_{\text{sans}}}, \qquad \text{code\_block\_scale} = 0.900
   \cdot s_{\text{mono}}^* \cdot \frac{x_{\text{mono}}}{x_{\text{sans}}}$$

   - **One unified inline scale (`0.960×` geometric mean everywhere):** Every inline
     `<code>` uses `--inline-code-scale` (`Public` `0.96`, `Hanken` `0.96`,
     `Hyperlegible` `0.945`, `Noto` `0.94`, and `Plex` `0.96`, with `KPress`/`System` at
     `0.95`) — quiet enough for wider fixed-pitch glyphs (`~0.60em` advance versus
     `~0.45–0.48em` proportional) yet optically level beside running prose across all
     curated fontsets, with no separate boxed-versus-unboxed size multiplier.
     Body-prose and tooltip inline `<code>` keeps a soft tinted fill with no border
     (`border: 0`); chrome inline `<code>` stays unboxed; and inline `<code>` inside
     headings (`h1`–`h6`) and tables (`table`) drops its background, border, and padding
     so tight-leading wrapped headings never collide and alternating-row tables stay
     calm.
   - **Shared `0.90×` dense-inset tier for Document tables and Document `<pre>`
     blocks:** Dense rendered Markdown tables (`.kpress-table` and fallback
     `.md-body table`) sit uniformly at `0.90×` of document prose
     (`--kpress-font-size-smaller`) across normal and wide layouts, and Document `<pre>`
     code blocks calibrate to `0.900×` geometric mean (`Public` `0.90`, `Hanken` `0.90`,
     `Hyperlegible` `0.885`, `Noto` `0.88`, `Plex` `0.90`, `KPress`/`System` `0.90`).
     Inside a `0.90×` table, inline `<code>` inherits its cell’s `1ex` and scales by
     `--inline-code-scale` (`0.90 × 0.960 = 0.864×`), landing visually flush beside
     Serif Document `<pre>` blocks (`~0.07px` on `Public`) and PR/Diff code blocks
     (`0.86×`).
   - **Compact `0.86×` blocks inside `.chrome-prose` and tooltips:** PR descriptions,
     issues, commit bodies (`.chrome-prose`), and tooltips (`.kpress-tooltip`) keep
     `<pre>` blocks at `--chrome-code-block-scale` (`0.86×`), preserving `0.01px`
     optical continuity with the `12px` Diff lines (`0.92×` of `14px`) directly beneath
     them.

3. **Match regular optical weight after scaling.** Scaling a role by $s$ also scales its
   rendered stroke thickness by $s$:
   - **Variable Serif (`prose_regular`):** Because serif faces pair thick vertical stems
     with thin horizontal hairlines, solve `wght` (rounded to the nearest `10` within
     the face’s axis range) minimizing the equal blend of scaled vertical-stem error and
     scaled ink-density error against the sans `400` anchor (for example, `Noto Serif`
     steps down slightly to match `Noto Sans`, while `Gelasio` starts at `400` and lands
     within ~2% of its paired sans ink density after `size_adjust`).
   - **Variable Mono (`mono_regular`):** Match monospace vertical stem thickness to the
     sans `400` anchor in **`em`-relative** proportion ($\text{stem}_{\text{mono}}(w)
     \approx \text{stem}_{\text{sans}}(400)$) rather than dividing by
     `inline_code_scale`. Dividing by `~0.92` forces a scaled-down inline glyph inside a
     shaded pill to carry the same absolute pixel stroke width as full-size prose,
     raising its stroke-to-counter ratio and ink density (~10% darker on fixed-pitch
     faces with wide bowls and terminal serifs like `Google Sans Code`) so inline code
     reads heavier than surrounding sans text.
     Matching `em`-relative stem proportion keeps inline code airy and optically
     balanced with prose while also leaving standalone code blocks evenly weighted.
   - **Static-weight roles** (such as `Charis SIL` `400/700` or `IBM Plex Serif` /
     `IBM Plex Mono` `400/500/600/700`): keep `400` as regular and rely on `size_adjust`
     for height alignment; note that the Settings role summary surfaces non-400 regular
     weights (`w<weight>`) and `size_adjust` percentages directly beneath the `Fontset`
     chooser.

4. **Apply consistent emboldening multipliers.** Rather than reusing raw CSS weight
   numbers across unrelated variable axes, target one consistent vertical-stem ratio
   relative to the anchored sans regular stem across every variable role:
   - **Light (`sans_light`):** `0.90×`
   - **Regular (`sans_regular`, `prose_regular`, `mono_regular`):** `1.00×`
   - **Medium (`sans_medium`):** `1.22×` (matching `Source Sans 3`’s baseline `500`
     step)
   - **Bold (`sans_bold`, `prose_bold`):** `1.58×` (matching `Source Sans 3` and hitting
     `600` cleanly across the static `IBM Plex` superfamily)
   - **Bold inline and block monospace (`mono_bold`) and heading code:** Fixed-pitch
     glyphs inside a tinted inline `<code>` pill read noticeably darker than
     proportional bold prose at the same numeric weight (and Menlo or SF Mono snaps
     weights above `600` directly to `700` bold).
     Target a calmer `mono_bold` (`580`–`600`, matching `IBM Plex Mono`’s semibold
     `600`) so bold inline code balances visually beside both bold Serif
     (`--mb-prose-bold-weight`) and bold Sans (`--weight-bold`, which
     `html[data-prose-font="sans"]` applies explicitly to `<strong>`/`<b>` instead of
     inheriting serif `prose_bold`). Inline `<code>` inside headings (`h1`–`h4`, `h6`,
     and `dt`) inherits the enclosing heading’s weight (`font-weight: inherit`) and
     stays upright and literal-case (`font-style: normal; text-transform: none`) across
     every fontset.

   Round each variable weight to the nearest `10` inside its `wght` axis bounds, and
   snap static-weight roles to the closest available static weight (`600` on `IBM Plex`,
   `700` on `Charis SIL` and `PT Serif`). Set `prose_headings` equal to `prose_regular`
   by default so document headings share the calibrated prose anchor unless a theme
   intentionally lifts them.

5. **Normalize all-caps weighted UI labels (`sizes.label_caps_scale`).** Every all-caps
   weighted label across the shell and built-in plugins — navigation tabs, menu group
   headings, table headers, section and visualization headers, and KPress’s embedded
   eyebrow titles (`--kpress-caps-label-size`) — consumes one semantic token:
   `--label-font-size: calc(var(--ui-small-font-size) * var(--label-caps-scale))`.
   Because sans typefaces vary by nearly 10% in uppercase cap height at the same nominal
   `12px` (`Source Sans 3` `0.660em` versus `Public Sans` `0.723em`), calibrate
   `sizes.label_caps_scale` as the cap-height ratio against the `KPress` reference
   baseline:

   $$\text{label\_caps\_scale} = \frac{C_{\text{ref}}}{C_{\text{sans}}}, \quad
   C_{\text{ref}} = 0.660\text{ em}$$

   This keeps all-caps weighted labels visually consistent (`~7.9px` cap height) across
   every fontset without hard-coding rules for individual tabs or panels.

6. **Tune prose leading and verify wrapped inline-code clearance.** Tall-em-box webfont
   monospaces (`hhea` line height `1.25–1.30em`, versus `SF Mono`’s compact macOS box)
   can cause consecutive wrapped `<code>` pill borders to nearly touch at
   `line-height: 1.5`. Combine tightened inline `<code>` `padding-block` in
   `static/styles.css` with a per-fontset `sizes.prose_line_height` (emitted onto
   `--kpress-line-height-normal` on both `:root` and `.kpress` hosts), and verify in
   headless Chrome (`tests/test_fonts_chrome.py`) and the Design System Playground
   (`make playground`) that wrapped inline-code borders maintain at least `2.0px`
   vertical clearance in both Serif and Sans prose and that uppercase `A` / lowercase
   `s` baselines read harmoniously before finalizing minor optical tweaks by eye.

7. **Curate `U+0030-0039` numeral overrides when native digits break tabular layout or
   zero harmony.** Leave sans families with clean native tabular digits unoverridden
   (`Source Sans 3`, `Noto Sans`, `Hanken Grotesk`, and `IBM Plex Sans`). Add a
   `roles.sans.overrides[]` entry only when native `tnum` digits are prohibitively wide
   (`Public Sans` at `0.700em`) or carry a permanent zero glyph clash with the paired
   monospace (`Atkinson Hyperlegible Next`’s un-toggleable reverse-slashed `0`). Select
   the donor face by measuring candidate `.woff2` outlines (`fontTools` and HarfBuzz
   shaping across light, regular, medium, bold, and italic) on five criteria:
   - **Zero bold width shift:** `400 → 700` tabular advance delta must equal `0.000em`
     so bold column totals remain vertically aligned.
   - **Plain `0` and uniform tabular digits:** Unslashed zero and uniform `0`–`9`
     advance box.
   - **Cap-height `size_adjust` and matched stem density:** Scale the donor by
     $C_{\text{host}} / C_{\text{donor}}$, then minimize scaled vertical-stem delta
     against the host’s `H`/`O` stems and internal sidebearing air so digits do not look
     spindly or loose (for example, `public` uses `Arimo` at `size_adjust: 105.1%`,
     matching Public Sans’s neo-grotesque stems within `−3%/0%/−4%` across `400/550/700`
     with `16.1%` air; `hyperlegible` uses `Radio Canada` at `size_adjust: 96.8%`,
     matching Atkinson’s stems within `−1%/−2%/+2%` with wide `0.74` hyperlegible
     ovals).
   - **Weight range and true italic slant:** Cover the fontset’s `sans_light` through
     `sans_bold` weights and match the host’s italic angle with a true italic face
     (`Radio Canada` covers `300..700` and matches Atkinson’s `12.0°` italic exactly).
   - **Keep `,` and `.` native to the host font:** Scope overrides strictly to
     `U+0030-0039`. Because CSS `unicode-range` is context-blind, overriding commas or
     periods replaces every prose comma and full stop, breaking 18–23
     letter-to-punctuation GPOS kerning pairs (`T.`, `V.`, `W.`, `Y.`, `F.`, `P.`, `r,`)
     per font and disrupting dot-shape harmony (square dots in `Public Sans` versus
     round dots in `Atkinson Hyperlegible Next`).
   - **Keep the primary family first with subtracted `unicode-range`:** Never prepend an
     override family ahead of the primary face in `font-family`. Blink skips a prepended
     `U+0030-0039` override when resolving `1ex` (since `x` is outside its range), but
     WebKit (`WKWebView` and Safari) resolves `1ex`, `1cap`, and line-box metrics from
     the **first** `@font-face` in the stack regardless of `unicode-range`. When `Arimo`
     (`size_adjust: 105.1%`, scaled `x = 0.5553em`) sat ahead of `Public Sans`
     (`0.517em`), every `--font-sans` monospace surface in WebKit inflated by `+7.4%`.
     Both `src/metabrowser/fonts/css.py` and
     `devtools/design_playground/assets/tuner.js` therefore subtract the union of
     emitted override codepoints from each primary `@font-face`’s `unicode-range` and
     list the primary family first, followed by its overrides, keeping `1ex`, `1cap`,
     and line metrics identical across WebKit and Blink while routing `0`–`9` cleanly to
     the override face.

**Design System Playground parity:** Whenever a new primary or numeral-override typeface
is added to a built-in fontset (`src/metabrowser/data/fontsets/builtin/*.fontset.yml`),
add it to `devtools/design_playground/fonts.py` with Chrome-measured optical, numeral,
and glyph-geometry profiles in `devtools/design_playground/profiles.py` so the
Playground’s Font Matrix, Tuner, and `.fontset.yml` round-trip stay consistent with the
shipped fontsets.

### Serif Is for Documents

Rendered text is one of two things, and the dividing line is again what the text is:

- **A document** is what the repository holds, rendered as one: a Markdown file in its
  Document view, a README on Overview, a note it transcludes, a Markdown file among a
  pull request’s Changes or opened from a pull request or a commit, and a plugin’s
  Markdown view. It reads in the reader’s reading font: serif by default, and sans when
  the reader chooses Sans.

- **Chrome prose** is text the app shows about the content: a pull request’s
  description, comments, and reviews, an issue’s description and comments, a commit
  message, a guide’s commentary, GitHub release notes, and any other message or Markdown
  in the app’s own interface.
  It is sans in either reading font, as the rest of the chrome is.

The reading font exists for reading a document at length.
A message is conversation about the content, and setting it in the document’s face makes
the two read as one thing.
Inside a document, the faces of KPress’s own roles, such as footnotes, tables, small
headings, and code, are KPress’s typography and do not change with either rule.

A message reads at the document’s size in `--prose-sans-font`. PR descriptions,
comments, and reviews share the rendered README’s resolved reading width, including when
the reading font is serif.
See [Reading Width](#reading-width).

Each context has one mechanism, and no other rule sets a face by context:

- **A document takes the reading font from `<html>`.** The pre-paint script and the
  settings menu set `data-prose-font` there, and `static/styles.css` points KPress’s
  `--kpress-host-font-prose` hook at the reading face.
  A plugin’s `md-body` view sets the same face on its text, its headings, paragraphs,
  lists, and quotes, and not on the view, so what the host or the plugin draws in the
  view keeps the chrome face, as KPress keeps `.kpress` sans around `.kpress-prose`.
  Nothing between `<html>` and a document sets a face, so a document keeps the reading
  font inside any page that shows it.

- **Chrome prose carries `.chrome-prose`** on the element that holds the text, never on
  a page or a pane. The class sets the text’s own face and points KPress’s prose hook at
  `--prose-sans-font`, so a KPress article inside it is sans too, and so is `md-body`
  Markdown, whose text reads the hook before KPress’s token.
  A plugin that shows a message puts the class on the message’s element.

An h2 is upright wherever the prose face is sans.
KPress sets its h2 italic, an accent of its serif that reads as slanted sans in the sans
face. So a serif document keeps the italic, and an h2 in chrome prose or in a document
under the Sans reading font is upright, with KPress’s size, weight, and spacing.
The one rule in `static/styles.css` keys on the two places that point the prose hook at
sans, `.chrome-prose` and `html[data-prose-font="sans"]`, not on each surface.
The rule leaves h4 and h6 italic, each for its own reason.
KPress sets h4 in its sans font under either reading font, so the h4 italic is KPress’s
own sans style, not the serif’s accent.
An h6 follows the reading face like an h2, and keeps its italic because the request this
rule answers named only h2s. The `md-body` fallback sets no italic in either face.

A document’s face rule is in KPress’s `document.css`, so a page that shows one must load
it. A rendered diff loads the stylesheets its projection names, each same-origin one
under `/kpress-static/` whatever KPress’s version (`kpressStylesheets` in
`builtin_plugins/diff/diff-markdown.js`), and warns in the console of one it leaves out
or one that does not load.
Without them, its document reads in sans.

`test_serif_is_only_for_documents` holds which rules may set a face and classifies every
KPress and `md-body` host so no chrome-prose surface can omit `.chrome-prose`.
`tests/test_prose_faces_chrome.py` reads the faces they draw in, and each Markdown
text’s h2 style, in Chrome, under both reading fonts and both font sets, and a pull
request’s rendered Markdown under a development KPress’s addresses.

### Type Scale

Every font size in the app comes from the type-scale tokens in the `── Type scale ──`
block of `static/styles.css`, which holds each token’s value and role.
Never inline a font-size literal at a use site.

**Text is sized by its role, and secondary metadata reads at the size of the text it
accompanies.** An age, an update or fetch time, a count, a size, a row’s second line, a
note, or a caption is never set a step smaller than the text beside it: it steps back by
its ink, muted, not by its size.
So “Refreshing…” at the end of a pull request’s author’s row reads at the body size of
the sentence before it, and the repository count in the Pulls tab reads at the list size
of the rows under it.

The chrome has two text sizes, and the one region set apart is the navigation column,
which takes the smaller one throughout, its metadata and its header path included: it is
a dense list in a pane narrower than the main view, read by scanning rather than at
length. Everything else in the main view reads at the body size, its text and its
metadata, a file’s or a folder’s view header and a diff file bar among them; a tree
drawn there is the navigation’s own component and keeps its rows’ size.
The column sets its size once, on `.tree-pane`, so a primitive it shares with the main
view, a notice or an age, sets no size and takes the column’s there and the body’s in
the main view.
Metadata whose container sets the size it reads at sets none, and inherits
it.

| Role | Token | Where |
| --- | --- | --- |
| Page title | `--page-title-font-size` | The title of every [view header](#view-headers): a file’s or a folder’s name, a pull request’s title, a commit’s subject. It stands above the regular first heading of the text below by its bold weight, not by its size |
| Document prose | `--document-body-font-size` | A rendered document and a message, one step above the app body, with KPress’s ramp under it (below) |
| Reading text | `--body-font-size` | The main view’s lines, cards, tables, inputs, notes, and empty and error states; a view header’s metadata line, a file’s or a folder’s size, count, and age; a diff file bar; a commit’s files outside the served folder; every line under a page header’s title, the Diff summary’s header among them ([Page Headers](#page-headers)); a dialog’s prose; a [section heading](#section-headings), in caps |
| Tooltip | `--tooltip-font-size` | The body size; its detail lines set none and read at it ([One Tooltip, and It Is Ours](#one-tooltip-and-it-is-ours)) |
| List text | `--nav-font-size` | The navigation column throughout: its header path, the Files, Pulls, and Commits rows, the [navigation metadata line](#navigation-metadata-line), and the freshness line at its foot; a view header’s eyebrow, its address and mirror note, the twin of the navigation’s path row across the divider ([View Headers](#view-headers)); a tree’s rows wherever one is drawn, the Diff summary’s file list among them; and Quick Search’s results and Help’s commands, the lists in those dialogs |
| Secondary metadata | The token of the text it accompanies | Ages, update and fetch times, counts, sizes, a row’s second line, notes, and captions |
| A short commit ID in a line | The token of the text it sits in | Its line’s size, its monospace face scaled to the sans’s x-height, `--font-sans-ex-height` ([Short Commit IDs](project/architecture/arch-interface-git-history.md#short-commit-ids)) |
| Controls | `--ui-small-font-size` | Chips and the counts in their menus, badges, buttons, filters, menus, fold expanders, and a tree row’s leading change letter, its slot’s glyph |
| Keycaps and their hint strips | `--kbd-font-size` | A [key](#keyboard-keys), and a strip of hints that labels keys, at the navigation column’s foot and in Quick Search, so a key and its word read as one mark |
| Labels | `--label-font-size` | All-caps tabs, table headers, stat labels, group headings, and dialog titles, at the controls’ size: labels differ by caps treatment, not by another size |
| Inline code | `--inline-code-font-size` | Code within a rendered heading, link, paragraph, list item, table cell, footnote, or KPress tooltip (including Markdown `<kbd>` and `<samp>`), and inline code in app chrome (notices, Event Log Details, dialogs), in the shared monospace face at one unified `--inline-code-scale` of enclosing `1ex` (borderless tinted pill in body prose and tooltips, unboxed in headings, tables, and chrome) |
| Prose code blocks | `--code-block-font-size` | `<pre>` and `<pre><code>` blocks inside Markdown documents, READMEs, rendered diffs, and fallback `.md-body` at `--code-block-scale` of enclosing `1ex` (matching dense `0.90×` Markdown tables), and inside commit bodies, pull requests, issues (`.chrome-prose`), and KPress tooltips at `--chrome-code-block-scale` (`0.86×`, locked to `12px` Diff lines), with bare 4-space indented `<pre>` blocks framed like `.kpress-code` |
| Monospace blocks | `--mono-block-font-size` | Standalone chrome monospace blocks — Source, Diff code lines (`.diff-line`, `.diff-split-side`), review hunks, Structured Tree, Data Table `.data-literal`, Event Log rows/facts/attributes/tables, Agent Log headers/raw payloads, and Binary bytes — at nominal `--ui-small-font-size` with `--mono-block-font-size-adjust` (`--mono-block-scale` of `--body-font-size` sans `1ex`). Diff hunk headers (`.diff-hunk-header`) and gap fold detail (`.diff-fold-detail`) take `--mono-block-font-size` in unadjusted chrome sans |
| Ref chip | `--git-ref-font-size` | One size in every context, the size a chip has in the navigation column: `--git-ref-font-scale` of `--nav-font-size`, and never of the text the chip sits in ([Branch Chips](project/architecture/arch-interface-git-history.md#branch-chips)) |
| Micro marks | `--micro-font-size` | Marks set deliberately under the controls, never running text: a chip’s count badge, a filled mark inside the chip, and the dot between a stack’s badges, after a stack member’s place in a stack menu, in a Pulls row, and in a guide’s pull request row |

A path reads at its region’s size, and its metadata with it.
The navigation column’s header path is list text, the size of the rows it heads, in a
row of one fixed height.
In the main view a view header’s eyebrow and metadata line, a diff file bar, and a
review comment’s file, in its card’s head, read at the body size, and a view header’s
size, count, age, and mirror note share their line’s size.
[Design Rule Measurements](../explorations/performance-loop/design-rule-measurements.md#type-by-role)
has the inventory behind this table.

Document (rendered prose) sizes are a single token:

- `--document-body-font-size`: prose, one step above the app body.
  Anything a reader reads as prose takes it, a pull request’s description and comments
  as much as a README, so the same text is the same size wherever it appears.

KPress derives the proportional sizes of secondary text, table cells, captions,
footnotes, and headings from `--kpress-host-font-size-base` on `:root`. Its graded
families preserve the size differences among these contexts.
The Contents label uses `--label-font-size` to match app labels.

Metabrowser owns optical monospace scaling across four explicit roles using
`font-size-adjust` so perceived glyph height stays face-independent across font sets,
reading fonts, and rendering engines:

- **Inline monospace (`--inline-code-scale`):** One universal rule sizes inline `<code>`
  (and Markdown `<kbd>`/`<samp>` inside `.kpress` and `.kpress-tooltip`) to
  `--inline-code-scale` of the enclosing text’s x-height (`1ex`), normalized via
  `--inline-code-x-height-ratio`. The same rule covers headings, links, paragraphs,
  lists, table cells, footnotes, KPress tooltips, fallback `.md-body`, chrome notices,
  Event Log Details, and dialogs.
  Body-prose and tooltip inline `<code>` (paragraphs, lists, blockquotes) keeps a soft
  tinted pill with no border (`border: 0`), while headings (`h1`–`h6`), tables
  (`table`), and chrome stay unboxed (`background: transparent; border: 0; padding: 0`)
  at the exact same scale so tight-leading wrapped headings never collide and
  alternating-row tables stay calm.
  Markdown `<kbd>` keycaps inside tables retain their keycap framing.
- **Dense tables and prose-embedded monospace blocks (`--kpress-font-size-smaller`,
  `--code-block-scale`, and `--chrome-code-block-scale`):** Rendered Markdown tables sit
  uniformly at `0.90×` of document prose (`--kpress-font-size-smaller` on
  `.kpress-table`, `0.9em` on fallback `.md-body table`), and Document `<pre>` blocks
  scale to `--code-block-scale` (`0.900×` geometric mean across curated fontsets) so
  both dense insets share one consistent step below body prose.
  Inside `.chrome-prose` (PRs, issues, commit bodies) and `.kpress-tooltip`, `<pre>`
  blocks step slightly tighter to `--chrome-code-block-scale` (`0.86×`), preserving
  `0.01px` continuity with the `12px` Diff lines directly below.
  Nested `pre code` resets `font-family`, `font-size`, and `font-size-adjust` to
  `inherit` so `1ex` never compounds.
  Bare 4-space indented `<pre>` blocks in KPress prose receive the same surface frame as
  fenced `.kpress-code` blocks.
- **Standalone chrome monospace blocks (`--mono-block-font-size` and
  `--mono-block-font-size-adjust`):** Source, Diff code lines, PR review hunks,
  Structured Tree, Data Table `.data-literal`, Event Log rows/facts/attributes/tables,
  Agent Log headers/raw payloads, and Binary bytes keep nominal `--ui-small-font-size`
  so Diff row reservation and Source line-number gutters retain fixed geometry, while
  `--mono-block-font-size-adjust` scales x-height to `--mono-block-scale` of
  `--body-font-size` sans `1ex` — matching commit-body code blocks optically to the diff
  lines directly beneath them.
  Sans-serif elements nested inside monospace containers (`.file-header-badge`,
  `.tok-meta`, `.event-log-name[data-prose="true"]`, `.table-stored-mark`) reset
  `font-size-adjust: none`.
- **Short commit IDs (`.git-commit-sha`):** Inherit their line’s size with
  `font-size-adjust: var(--font-sans-ex-height)` so every ID matches the x-height of the
  sans line around it.

Browser zoom scales the whole interface.
Diff code uses the app’s type scale even when the browser’s root font preference
changes.

Use the ramp for new size roles.
Keep KPress’s proportional sizes on its existing base-size hook.

`test_documents_read_in_the_reading_font_and_chrome_prose_in_sans` in
`tests/test_prose_faces_chrome.py` verifies optical x-height ratios within the test’s
optical tolerance across all four font-set and reading-font combinations for inline
code, fenced and 4-space indented prose code blocks, KPress tooltips, fallback
`.md-body`, chrome notices/details/dialogs, standalone chrome blocks, PR commit prose,
and commit-to-diff continuity.
`test_every_monospace_rule_declares_an_optical_scale` and
`test_no_unstyled_pre_class_omits_typography` in `tests/test_design_vocabulary.py`
enforce statically that every `--font-mono` text rule sets an approved optical scale and
every constructed `<pre>` maps to an explicit typography rule.

`test_font_sizes_come_from_the_type_scale` in `tests/test_design_vocabulary.py` holds
every stylesheet the app ships to this, plugins included.
A literal, or a `var()` that names no token in the table, fails the build unless its
exemption list names the selector and why: a treemap cell’s labels, sized from the
cell’s area, are one.
`test_secondary_metadata_reads_at_its_texts_size` holds the small size to the controls,
the keycaps, the labels, and the monospace blocks, and the micro size to its marks, each
rule that sets one named with its role, so a new rule that gives metadata a smaller size
fails until it is classified.
It holds the navigation column’s one size on `.tree-pane`, the hint strips to the
keycaps’ token, and the metadata named in its `_INHERITED_METADATA`, whose containers
set its size, the notice and a tooltip’s detail lines among it, to setting none; a rule
left off that list is not checked.
`tests/test_age_single_source.py` holds the age primitive and every age call site to
setting none. `tests/test_type_scale_chrome.py` reads the computed size of one of each
role on the Files, Pulls, and Commits panels and the navigation column’s foot, a file’s
and a folder’s header, a commit’s page and its Diff summary’s files, a pull request’s
Conversation and Checks, a tooltip, a menu, Help, and Quick Search in headless Chrome,
and holds each to this table and to the text it accompanies.

### Text Roles

Keep these roles distinct:

- labels and metadata use normal weight and muted text, and metadata reads at the size
  of the text it accompanies ([Type Scale](#type-scale));
- person names use `.actor-name`, and repository names use `.repository-name`: bold
  normal text ink, inheriting the surrounding context’s font size.
  Apply the same person-name primitive to commit authors, PR authors, mergers, comments,
  and reviews, and draw a person with an avatar’s box through the one
  [actor identity](#actor-identity);
- branch names use the shared
  [ref chip](project/architecture/arch-interface-git-history.md#branch-chips), including
  its color and hover-to-copy control, in navigation, headers, and histories;
- a commit is named by its
  [short ID](project/architecture/arch-interface-git-history.md#short-commit-ids),
  `.git-commit-sha`, one length, monospace, and gray wherever it appears;
- filenames are the identity of a row and carry bold weight at full contrast, while the
  parent path beside them is context and stays regular weight and muted;
- byte counts, durations, timestamps, and numeric table columns use tabular numerals;
- the numbers of a count summary are bold, and its words regular
  ([Count Summaries Bold Their Numbers](#count-summaries-bold-their-numbers));
- code uses monospaced text with optical x-height scaling (universal inline code
  anywhere in prose or chrome, prose code blocks, and standalone chrome blocks) without
  forcing prose into a code style; commit-message prose stays sans while code inside a
  commit body uses the monospace role, and paths stay in the sans navigation face.

Do not shrink essential text to fit.
Prefer truncation with an accessible full-value tooltip or allow a panel to scroll.

### View Headers

Every page the main view shows opens with one block above its content, a **view
header**, and each kind of page fills the same parts with what it has: a file, a folder,
a pull request, and a commit.

```text
+------------------------------------------------------------------------------+
| [Up] ~/wrk/project / docs / specs /  [copy]                                  |  1 eyebrow, optional; its rule
+------------------------------------------------------------------------------+    the top bar's
| [icon] Title, at the page title's size  [GitHub | v]  33.9 KB · 2h ago       |  2 heading row, its button, 3 metadata
| DOCUMENT   SOURCE                                                            |  4 tab bar
+------------------------------------------------------------------------------+  the tab bar's rule
| content                                                                      |
```

| Part | A file | A folder | A pull request | A commit |
| --- | --- | --- | --- | --- |
| 1. Eyebrow | Up, the address of the folder that holds it, and Copy path | Up, and the address of its parent; at the served root, the directory that holds the root | Only where it says something the rows under it do not (planned) | The same (planned) |
| 2. Heading row | The navigation row’s icon for its type, and its name and the metadata after it | The folder icon, or at the root its [kind mark](#source-kind-marks), and its name and the metadata after it | Its state icon, its title, and its number | The vertical commit icon (`gitCommitVertical`) and its subject |
| 3. Metadata | Its badges, size, and age, after its name | Its size, file count, and age, after its name | Its author line, branches, and ages, lines under the title ([Page Headers](#page-headers)) | Its author, revision, and age, lines under the title ([Page Headers](#page-headers)) |
| 4. Tab bar | Its views: Document, Source, and so on | Overview and Treemap | Guided Review when present, then Conversation, Docs, Changes, and Checks | None |
| The title’s button | [View on GitHub](#view-on-github) | The same | The same, after its number | The same |

Files and folders draw these parts today (`viewHeaderHtml` in `static/view-header.js`,
an on-demand bundle the shell fetches beside the view compositor), and route-backed
plugin pages such as `/pulls` mount the same shell-independent frame through
`mountFrame` (`mb.mountViewHeaderFrame`). A pull request’s page and a commit’s draw
their title and lines as [Page Headers](#page-headers) says, and move onto the same
rows, icon, and ground next (planned).
What another kind shares is the class structure, not that builder, which is the shell’s
own: a `.view-header` block holding `.view-header-eyebrow`, `.view-header-heading`,
which holds `.view-header-icon` and `.view-header-title-group` (the title,
`.view-header-title`, the slot for its button, `.view-header-end`, and its metadata
line, `.view-header-line`), whose rules are the rhythm and the ground below.
A plugin that draws a header, as the GitHub plugin draws a pull request’s, writes those
classes.

**The eyebrow** is a quiet line above the title: context, the address of the folder that
holds the item, whose crumbs are links.
It is the top bar’s half over the main view, the twin of the navigation’s path row
across the divider: that row’s height, `--pane-header-row-height`, its rule,
`1px solid var(--border)`, at the same height, and its text at that row’s size,
`--nav-font-size`, centered as that row centers its path, so the two rules are one line
across the window and the two rows’ text sits on one baseline.
Up is an icon button, the arrow alone at rest and the hover surface and its hairline
only while hovered or focused, as the navigation’s chevron is.
It is a target of `--view-header-up-size`, WCAG 2.2’s minimum target size
(`.view-header-eyebrow > .folder-up` in `static/styles.css`). It is optional by kind.
A file’s and a folder’s always have one, because where a file is matters: Up, which
keeps its place disabled at the served root, and the folders above the item, but not the
item, which is the title under it.
The served root’s whole address, such as `~/wrk/project`, is one crumb that opens the
root: the directories above the served root are not open, so none is a crumb of its own.
Each folder under the root, down to the item’s own folder, is a crumb that opens it, and
each crumb is followed by a slash that is text, never a link, so the address ends in a
slash, as `~/wrk/project / docs / specs /` does, and its last crumb is the folder Up
opens. A long root is cut from its start, so the end of its address survives; a served
mirror’s root is the repository’s name and is cut at its end (`.folder-crumb-root` in
`static/styles.css`). At the served root itself the eyebrow is the directory that holds
the root, dimmed and not a link, since nothing above the root is open.
A pull request’s or a commit’s has one only when it carries something the rows under it
do not, such as the repository and branch it belongs to.
Where a kind has no eyebrow, it writes it empty, and an empty eyebrow is left out: the
heading row starts the header and nothing holds empty space for one.
Where it has one, the eyebrow is the row’s height from first paint, so nothing under it
moves as it fills in.
A file’s eyebrow ends in Copy path, revealed on hover, so the heading row’s width is the
title’s and its metadata’s.

**The heading row** is the kind’s icon, then the title at `--page-title-font-size`,
bold, then a file’s or a folder’s metadata line.
The icon is the one the rest of the app draws for the item, at the title’s size: a
file’s is its navigation row’s icon for its type, through the same function, and a pull
request’s is its state icon.
A file’s or a folder’s name is whole, never cut short: a name too long for the row
wraps, anywhere, so it has no tooltip, since none of it is hidden
([Tooltips Add Information](#tooltips-add-information)), and the icon stays beside its
first line. A pull request’s title is cut short at two lines.
`.view-header-icon`, the title’s x-height centerline, and `.view-header-end` (View on
GitHub) share one vertical centerline on single-line titles: `.view-header-heading`
anchors `.view-header-icon` to line 1’s baseline with `align-items: first baseline` and
a zero-width inline strut (`::before`), and both the icon’s self-centered SVG and
`.view-header-end` align to the title’s x-height band via `vertical-align: middle`. When
a title wraps, `.view-header-icon` stays on line 1’s x-height centerline while
`.view-header-end` follows the last line’s x-height centerline, and `.view-header-line`
remains locked to the title’s alphabetic baseline.
The served root’s header leads with the root’s kind mark, the one the navigation’s
heading draws, because the root is a root wherever its name stands; a folder inside it
leads with the ordinary folder’s ([Source Kind Marks](#source-kind-marks)). The row
holds one control, the title’s button.
The header has no print button ([Print](#print)).

**The title’s button** is the page’s [View on GitHub](#view-on-github), directly after
the name it opens: after the last letter of a file’s or a folder’s title, wherever its
last line ends, and right-aligned on line 1 beside the subject on a commit’s page or
beside `#number` (and any stack button) on a pull request’s, an issue’s, and a stack’s.
Its slot, `.view-header-end`, has one height, `--view-header-counterpart-height`,
whatever it holds. On a page whose repository is on github.com the slot is marked
`data-counterpart` before the server has answered, and holds the button’s width,
`--view-header-counterpart-width` in `static/styles.css`, from first paint, so the
button arriving moves nothing after it.
A page with no counterpart, such as a file that is not committed, gives that width back
once the server says so.
A plain folder, a checkout whose `origin` is on another host or that has none, and a
mirror of a repository elsewhere mark no slot and hold no room.

**The metadata line** of a file or a folder follows its name in the heading row,
`--page-title-gap` after the name’s last letter and on its baseline, at the body size,
in muted ink; a pull request’s and a commit’s lines sit under their titles, the first
the same `--page-title-gap` under the title ([Page Headers](#page-headers)), so every
page leaves one space between its title and its metadata.
Each value keeps its own primitive: a size its chip, a count its count, an age its
freshness ink ([File Age](#file-age)), the same helpers a navigation row draws them
with. Badges lead and the values follow, each after a muted dot, `.summary-punctuation`,
with the age last: it is the one value that changes while nothing on disk does, “just
now” becoming “1m ago”, and last on its line it moves nothing when it does.

Where the room after the name’s last line does not hold the line, the line wraps whole
to the next line, at the name’s start.
The gap is the title’s end padding, so it stays behind, unseen, at the end of the line
above, rather than indenting the wrapped line.
A line wider than the row wraps between its items: an item and the dot before it are one
box that does not wrap, so no value is cut mid-number, and none is hidden.

While the line stays after the name, the heading row is the top pad and the title’s
line, and a value arriving, a skeleton becoming a number, or an age changing width moves
nothing but the values after it on the line.

On a GitHub repository root, `.view-header-standing` sits directly under the heading row
at `--view-header-standing-gap` with the repository’s visibility, stars, forks,
watchers, and license.
The row `.view-header-description` (`[data-repo-description]`) sits directly under
`.view-header-standing` at the same `--view-header-standing-gap` with the repository’s
description and any GitHub topic tags (`.view-header-topics` / `.view-header-topic`)
beside it (wrapping cleanly on narrow panes, with `data-tip-text` shown only when
overflowing). The description reserves `--ui-row-height` even when there is no
description or topic to show, so an empty reply leaves the tabs in place.
The homepage link `.view-header-homepage` (`[data-repo-homepage]`) sits directly below
it when the repository links a homepage URL. Each item is one line of text at the line’s
token’s height, so its baseline is its text’s whatever it holds, and a pending skeleton
sits the line where its number will.
At the width where the line no longer fits after the name, it wraps to the next line,
and what is under the header moves down by the line’s height.
That takes a name that nearly fills its row, which is rare, and wrapping keeps every
value in sight where a row of fixed height would cut one.
A folder’s line follows the inventory as it changes (`startFolderHeaderSubscription` in
`static/app.js`); a file’s line describes the content the view loaded, its size and age
when it was read, and a reload refreshes it (planned: following the file’s own change).

**The tab bar** is the one tab style, `.tab-bar` and `.tab-btn`, its labels on the
content’s inset, where a folder’s Overview labels start
([Folder Overview Is a Panel Stack](project/architecture/arch-interface-files.md#folder-overview-is-a-panel-stack)),
one tab’s padding in from the header’s rows.
Every tab bar in the main view sits on `--bg`, a pull request’s among them; a pull
request’s spans its reading column rather than the pane, and moves onto the pane’s width
with the rest of its header (planned).

**Ground and rules.** The header and its tab bar sit on the main view’s ground, `--bg`,
the ground the content under them has: `--sidebar-bg` is the navigation column’s, and
stops at the divider.
The header’s one rule is its eyebrow’s, the top bar’s rule continued across the main
view; there is none between the heading row and the tab bar, whose rule,
`1px solid var(--border)`, is under the tabs, across the pane.
A kind with no tab bar ends its header without one (planned for a commit’s page).
Every ink on the header is one the main view already sets on `--bg`: `--text`,
`--muted`, `--link`, the size chip’s, and the age inks, whose contrast on every age
surface, `--bg` among them, `tests/test_file_age_palette.py` holds.

The rhythm is tokens in `static/styles.css`: the top bar’s row height,
`--pane-header-row-height`, the eyebrow’s; `--view-header-*`, the pad above the heading
row and the pad under the last row, the metadata line’s height, and the title’s button’s
height and width; and `--page-title-gap`, between the title and the line after it.
`tests/test_view_header_chrome.py` draws a file’s, a folder’s, and the served root’s
header, and the header of a file whose name no pane holds on one line, in headless
Chrome at four pane widths in both themes, and a commit’s page at two.
It holds the rows to those tokens; the eyebrow’s rule to the navigation path row’s
height and its address to the navigation name’s baseline; the chevron and Up to the
Metabrowser menu’s gear’s line, and Up to no surface at rest and one while hovered; the
View on GitHub button to the title’s last line, the width its slot holds, and its open
menu to the main view at every width; the title and the line to their sizes and ink, the
line to the title’s baseline and gap or to the next line’s start; the long name whole
over several lines; the header and its tabs to one ground; every value whole and in
sight; and every box but the line’s own still while the line’s values change and it
stays after the name.

### Page Headers

A commit’s page, a pull request’s page, an issue’s page, and a native stack’s page open
with one kind of header, a `.page-header`: the title, then its lines, the first
`--page-title-gap` under the title, the space a view header leaves between its title and
the metadata line after it, and the rest one gap apart.
Pull request, stack, and issue pages (`pull-page.js`, `stack-page.js`, and
`issue-page.js`) wrap their heading and trailing line-1 controls (optional
`.github-pull-stacks` buttons on pull requests plus `.view-header-end` inside
`.github-pull-title-actions`) together in a `display: flow-root`
`.github-pull-title-row` block.
The leading state icon sits anchored to line 1 at the start of `.github-pull-title-row`
while `.github-pull-title-actions` (at `--view-header-counterpart-height` with
`--counterpart-icon-size` glyph) and `.github-pull-number` float `inline-end` on line
1’s box (`--page-title-font-size` times `--page-title-line-height`). Line 1 of
`.github-pull-title-text` leaves clean breathing room to the left of `#N`, and lines 2
and beyond flow across the full header width below `#N`, stack buttons, and View on
GitHub without leaving dead trailing whitespace or clipping long titles.
Keeping `.github-pull-title-with-state` out of an independent grid or `-webkit-box`
formatting context avoids both columnar width loss on wrapped titles and CSS Grid
`last baseline` collapse in WebKit.
Standalone commit pages (`/commit/<sha>`) and PR single-commit detail views lead their
titles with the vertical commit icon (`gitCommitVertical`). The title is as tall as its
own lines.
A title that held two lines from first paint, so a one-line title left the tab
bar where a two-line one put it, stood its empty second line between the title and its
author: 36.5 px of space to the author’s text on a pull request’s page and 34 px on a
commit’s, where a two-line title had 6 and 4 (Chrome 152, 2026-11-18). So moving between
pull requests, or stepping through commits, whose titles take different lines moves the
tab bar and the content under it by a line, as their content differs.
A pull request’s title while its record is on its way lands moving nothing
([The Pull Request Page](project/architecture/arch-plugin-github-interface.md#the-pull-request-page)).
Every line under the title is a `.page-header-line` at `--body-font-size`, the Diff
summary’s row, the last line, among them, whose header the diff plugin sets at the same
token; the rows that are not are the unified badges and labels row
(`.github-pull-labels`), a wrapping row of chips at a chip’s size, and a stack’s
members’ card, the stack menu’s member rows at the menu’s size under a toggle at the
line’s
([The Stack Page](project/architecture/arch-plugin-github-interface.md#the-stack-page)).
An age in a line takes the line’s size, as an age does everywhere
([Type Scale](#type-scale)). A chip in a line keeps its own size, a ref chip its
[one size](project/architecture/arch-interface-git-history.md#one-size), and a state
badge, readiness badge, issue type badge, and label at theirs
([Label Colors](project/architecture/arch-plugin-github-interface.md#label-colors)), and
a revision takes the line’s size
([Short Commit IDs](project/architecture/arch-interface-git-history.md#short-commit-ids)).

Pull request, issue, and stack headers follow one five-tier information hierarchy:

1. **Title:** state icon (or Layers glyph on a stack), wrapping title, bold `#number`
   floated upper-right on line 1, any stack selector button (on stacked pull requests,
   sized to `--view-header-counterpart-height` with a `--counterpart-icon-size` glyph),
   and the View on GitHub button.
2. **Who opened and when:** actor identity and sentence, relative ages, any progress or
   connectivity note, and a hidden `--badge-height` row strut so cold and settled rows
   keep one uniform envelope (discussion comment tallies sit on their own row directly
   above the change size line).
3. **All badges and labels:** state badge, readiness badge (open pull requests) or issue
   type badge (issues) or state tally badges (stacks), and all GitHub labels side by
   side in one wrapping chip row (`.github-pull-labels`) at uniform `--badge-height`
   sizing. Because every loaded entity carries a state badge, this row stays present even
   with zero labels, preventing cold-landing layout shift.
4. **Branches and browsing:** `<head> → <base>` on the left and **Browse code** pinned
   to the right end on pull requests (wrapping cleanly on narrow panes so long branch
   names never collide with Browse code), or `<head> → <base>` on stacks.
5. **Details of the change:** the change size line and Diff summary (with the stack’s
   members toggle between them on stack pages).

An issue omits tiers 4 and 5, keeping tiers 1 through 3 in the same order.
A commit shows its author, revision, age, size line, and Diff summary.

| Tier | A commit’s page | A pull request’s page | An issue’s page | A stack’s page |
| --- | --- | --- | --- | --- |
| 1. Title | The vertical commit glyph (`gitCommitVertical`), subject, `.page-heading`, and View on GitHub | The state icon, the wrapping title, and `#N`, `.page-heading`, with any stack button and View on GitHub floated upper-right on line 1 | The issue state icon, the wrapping title, and `#N`, `.page-heading`, with View on GitHub floated upper-right on line 1 | The Layers glyph, “Stack Overview”, and `#N`, with View on GitHub |
| 2. Who and when | The [actor identity](#actor-identity); “Committed 3d ago” follows the revision | `<avatar> author wants to merge N commits · Opened 3d ago`, optional note, and row strut | `<avatar> author opened 3d ago` (plus closed or updated age), optional note, and row strut | Every member’s author (or merger), “wants to merge N commits · Last opened 3d ago · Last update 1h ago”, optional offline note, and row strut |
| 3. Badges and labels | None | `[ Open ]`, `[ Ready to merge ]` (when open), and all GitHub labels in one wrapping row | `[ Open ]`, `[ Issue Type ]` (when set), and all GitHub labels in one wrapping row | State tally badges (`[ 1 Pull Draft ] [ 1 Pull Merged ]`) and union GitHub labels in one wrapping row |
| 4. Branches and browsing | The revision, its copy button, and its refs | `<head> → <base>` on the left, **Browse code** on the right | None | The top member’s head → the stack’s base |
| Status (when needed) | None | Actionable failure, message, remedy, or checkout offer | Actionable failure, message, or remedy | Boxed status notices (read error, comparison update, omitted layers, fetch failure) |
| 5. Details of the change | Change size line and Diff summary | Change size line and Diff summary | None | Change size line, “**N** Pulls” members toggle, and Diff summary |
| Under the header | The description, a card | The tab bar | Conversation and companion rail | The tab bar |

The commit’s age line gives its commit time.
Its refs and the pull request’s branches say where the change lives.
`test_page_headers_set_every_line_under_the_title_at_the_body_size` in
`tests/test_design_vocabulary.py` holds that each page writes the classes on every line
but the labels, and that no rule sets another size on a line.
Every metadata row centers its contents in `--page-header-row-height`, derived from the
body line, summary control, and labelled button boxes in `static/styles.css`. It is a
registered inherited length, computed once in the common header’s button font context,
so a browser’s minimum font preference gives every row and wrapped ref the same resolved
envelope. A label or ref chip keeps its own size inside that envelope.
The small measurement context stops at the header: its content children default to body
type through a zero-specificity rule, so explicit title, label, and control roles still
win. Agent Session facts and family links retain their reading size.
Header summary controls fill the envelope so opening their children keeps the toggle on
its metadata baseline.
The same `--page-header-line-gap` separates every pair of metadata rows, including the
size line, and each header keeps the content inset below its summary.
Wrapped commit refs keep that row envelope and gap on every continuation; a failure
message can grow to show its remedy.
The title keeps the larger `--page-title-gap`, so it remains distinct from metadata.
`tests/dom/git-panel-behavior.js` checks the commit’s header order.
`tests/test_page_header_chrome.py` draws both headers with their Diff summaries and
checks the row order, type sizes, title gap, equal compact row heights and gaps, and
wrapped commit refs under the default and raised browser minimum font preferences.
`tests/test_github_stack_page_chrome.py` measures the stack against the pull request in
both themes at desktop and phone widths, including the members toggle.
Its measurements are in
[Design Rule Measurements](../explorations/performance-loop/design-rule-measurements.md#page-headers).

### Actor Identity

A person is drawn through one shell component wherever a page names one with an avatar:
`metabrowser.actorIdentity(name, options)` as nodes and
`metabrowser.actorIdentityHtml(name, options)` as markup, in
`static/plugin-sdk-views.js`. It is a box, `--actor-avatar-size` square and centered on
the line, then the bold name, `.actor-name`, `--actor-identity-gap` after it.
The box holds the person’s avatar where the caller has an https address it vouches for,
and the shell’s person glyph, Lucide’s `circle-user-round` in muted ink, where it has
none; an image that fails to load gives its box to the glyph.
The glyph lives beside the component in the view bundle, not in the eager icon registry,
`static/icons.js`, which every folder’s first paint fetches
([Icons and Icon Buttons](#icons-and-icon-buttons)). The box is there from first paint
either way, so the name starts at one x and an avatar that arrives later or fails moves
nothing. Passing `iconOnly: true` renders only the avatar’s box (always kept even if
`placeholder` is false) with no visible `.actor-name`, carrying a non-empty `name` as
its accessible label (`role="img"` and `aria-label`, never a tooltip attribute) and
marking an unnamed icon `aria-hidden="true"`. A commit’s page and commit hover card draw
their full author through the markup form (`actorIdentityHtml`), resolving cached GitHub
contributor avatars when present and falling back to the person glyph otherwise; Commits
sidebar rows draw an icon-only `actorIdentity` (`iconOnly: true`) so the nav list stays
compact while the commit page and hover card carry the full author name; the GitHub
plugin’s `authorLabel` builds every author on pull request and issue pages (headers,
Conversation cards and inline commit rows, the Commits tab, the metadata rail, Pulls and
Issues rows, and stack menu members) through the nodes form, so the box is one size on
every surface and core reaches no plugin for it.
A pull request’s or commit’s author with no usable avatar shows the person glyph so
every surface reads consistently whether GitHub gave an avatar or not.
`tests/dom/actor-identity-session.js` holds what each form draws
(`cli-ui-actor-identity.tryscript.md`), `test_a_person_is_one_identity_on_every_page` in
`tests/test_design_vocabulary.py` that both pages draw through it, and
`tests/test_page_header_chrome.py` that both boxes are `--actor-avatar-size`, both names
start at one x, and an avatar of another size arriving in either box moves nothing,
which fails with the box left unsized.

### Count Summaries Bold Their Numbers

A count summary is a line of chrome that says what a list, a tree, or a change set
holds, in numbers and words: “8 files changed · 8 M · +120 −30”, “15,458 files 324.1
MB”, “3,310 commits begun 4mo ago”.
It is a line of the [navigation metadata band](#navigation-metadata-line), or a summary
line that heads a list or a change set; a remark on that band that counts
(`.nav-metadata-note`), as the Files filter’s “Filtered to 1,234 files.”, is one too,
since it reads against the totals above it.
A search’s or a process’s status is not one, though it counts: it says how far the
search or the process has got, not what a list holds.
In every count summary, each number is bold and the words around it keep the line’s
weight, so the counts read at a glance and two of them read against each other.
One token sets the weight, `--count-numeral-weight` in the shell’s stylesheet, which is
`--weight-bold`, the weight of the
[inline change stats](project/architecture/arch-plugin-diff-interface.md#inline-change-stats)
and of a
[pull request’s number](project/architecture/arch-plugin-github-interface.md#pull-request-numbers).
Every count’s numeral takes it, a count summary’s `.summary-number` and a
[heading’s tally](#heading-tallies), `.heading-tally-figure`, and none borrows
`--pull-number-weight`, which a pull request’s number, and a stack’s position read with
it, take. `.summary-number` in `static/styles.css` sets that weight alone: the number
keeps its line’s size and ink, muted in a muted half or note.
A number is the whole figure: its grouping and decimal marks, a sign, a lower bound’s
“+”, and a size’s unit, “394.6 MB”. Parentheses, separators, and words stay regular, and
an age keeps the [age primitive](#age), which has a weight of its own.

**In a count summary, the separators and the list punctuation are muted, the numbers
bold, and each status count bold in its status’s color, its number and its letter
alike.** The “ · ” that sets a line’s groups apart and the comma between a list’s
entries are `.summary-punctuation`, which sets `--muted` and nothing else, so the counts
and the words read and the marks recede: “**19** files changed · **10 A**, **5 D**, **4
M** · +1,234 −567”, its dots and commas gray, and “10 A” green, “5 D” red, and “4 M”
ochre. A status count, “10 A”, is a file change status’s count and its letter, the badge
its rows carry, as one unit, `.summary-status-count`: both are bold, at
`--count-numeral-weight`, and both are in the status’s color, which the shell’s status
primitive on the same span, `.file-change-status`, sets
([File Change Status](project/architecture/arch-interface-git-history.md#file-change-status)),
so each count reads as its status and the counts of a list read apart from one another.
Each status’s color keeps a text’s 4.5:1 contrast, at the line’s size and bold weight,
on every ground a count summary is drawn on, the page, the sidebar, a hovered header,
and a tooltip, in both themes.
A count that is not a status’s, as “19 files changed”, is a number, bold, in the line’s
ink, and its words keep the line’s ink and weight.
The dot is hidden from assistive technology, as a heading tally’s is, and a line that
shows letters tells a screen reader its statuses in words, “19 files changed: 10 added,
5 deleted, 4 modified”, so no letter is read out.
Where the line has no name that says it in words, as a paragraph or a plain line has
not, a comma is said in each hidden dot’s place, in the shell’s `.visually-hidden`. A
note that qualifies the line’s figures, as the Diff summary’s “(estimated)”, is muted
with its parentheses, as the marks are.
Each dot sits with the group before it, so a line that wraps breaks after a dot and no
line starts with one.
Parentheses around a figure, as the Files totals’ size, and a sign, which is part of its
number, are not this punctuation.

A count summary’s text comes in one shape of parts (`MetabrowserCountPart` in
`static/types.d.ts`): the words as strings, each number as `{number}`, a list’s comma as
`{punctuation}`, a separator’s dot as `{separator}`, with `spoken` for the comma said in
its place, and a status count as `{status, letter, count}`; “12,797 files” is
`[{number: "12,797"}, " files"]`, and “10 A” is
`[{status: "added", letter: "A", count: "10"}]`. They have one painter, in
`static/formatters.js`, which paints each kind in its one class: the shell paints
through `countPartsHtml` and `countPartsNodes` on `window.MetabrowserFormatters`, and a
plugin through the SDK’s `metabrowser.countPartsNodes`
([plugins](plugin-sdk-reference.md)), as the Diff summary and the Checks summary do.
What a change set holds is said once, by `changeSummary` beside them, as its file count
and its
[brief change line](project/architecture/arch-plugin-diff-interface.md#brief-change-line):
the Diff summary’s header and a commit’s hover card say it in its words.
The words and numbers of one phrase sit in one inline element: in a flex line, as a
navigation metadata line is, each would be an item of its own, parted by the line’s gap
and read as a run of its own.
So the line’s text and accessible name are unchanged: the span adds no words, the spaces
stay where they are written, and a header with an `aria-label`, as the Diff summary’s,
keeps it.

| Count summary | Where its numbers are painted |
| --- | --- |
| The [Diff summary](project/architecture/arch-plugin-diff-interface.md#diff-summary)’s header and its fallback totals line, on a commit’s page, in a pull request’s header, and in a patch’s toolbar | `renderDiffSummary` and `summaryOrTotals` in the diff plugin’s `diff-view.js`, through `metabrowser.countPartsNodes` for its file count and `metabrowser.changeLine` and `metabrowser.changeLineNodes` for the [brief change line](project/architecture/arch-plugin-diff-interface.md#brief-change-line) after it, from `describeChanges` (`filesParts`, `line`) and `plainTotals` (`filesParts`, `change`), with its status counts and its muted dots and commas, and through `listedNote` for a list cut short, “(2,000 listed)”; its line totals are the inline change stats, bold already |
| A commit’s totals line, in its Diff summary’s place until the commit’s diff draws the summary there, and where it is not drawn | `renderCommitTotals` in `static/git-panel.js`, through `changeSummary`, `countPartsHtml`, and `changeLineHtml`, in the Diff summary’s words and paint ([Git Commit Summary](project/architecture/arch-interface-git-history.md#git-commit-summary)) |
| The Files totals, tracked and ignored, and the live figures | `treeSummaryHtml`, `treeSummaryCountHtml`, and `treeSummarySizeHtml` in `static/navigation.js` |
| The Files filter’s remark, “Filtered to 1,234 files.” | `filteredTallyParts` in `static/tree-filter-model.js`, painted by `_renderFilteredTally` in `static/app.js` in one span of its line |
| The Commits tally | `renderHistorySummary` in `static/git-panel.js` |
| The Pulls and Issues sidebar counts (“448 pull requests · 12 open”, “15 issues · 0 open”) and filtered `/pulls` and `/issues` matching counts (“12 matching pull requests”) | `renderListNavTotalLine` and `renderListHeaderLine` in the GitHub plugin’s `github-list-chrome.js` (`.github-pulls-total-line` and `.view-header-line`), through `metabrowser.countPartsNodes` |
| A Pulls stack row’s size, “Stack #286 · 4 pulls” | `paintStackRow` in the GitHub plugin’s `pulls-panel.js`, through `metabrowser.countPartsNodes`, after the stack’s label ([Stack Groups in the Pulls Tab](project/architecture/arch-plugin-github-interface.md#stack-groups-in-the-pulls-tab)) |
| A pull request’s Checks summary, “Some checks were not successful: 1 failing · 3 successful” | `paintChecks` in the GitHub plugin’s `pull-page.js`, through `metabrowser.countPartsNodes`, after `gh`’s headline, its dots `.summary-punctuation` in a line muted already, each saying a comma in its place |
| A commit’s files outside the served folder, “2 files outside this folder” | `renderCommitDetail` in `static/git-panel.js`, in one span of its line |
| A commit’s hover card, “32 files changed · 56.9 KB compressed (193.9 KB raw diff)” over “4 A, 28 M · +1,921 −160” | `renderCommitChangeStats` in `static/git-panel.js`, through `changeSizeLineHtml`, `changeSummary`, and `changeLineHtml`, in the size line’s and the Diff summary’s words and paint ([Git Commit Summary](project/architecture/arch-interface-git-history.md#git-commit-summary)) |

The rule does not reach a number that is not a count summary’s:

- row metadata, as the right-aligned size and count of a tree row, and the size, count,
  and age of a view header’s metadata line, which the size and count chips set by their
  own threshold;
- a control’s label or a chip’s tally, as “Show 40 more” or the Pulls filters’ “Open
  30”;
- prose or a notice, as “wants to merge 6 commits” or “This commit changes 900 files;
  the diff below is bounded.”, where a number is text and keeps its line’s weight, as a
  pull request’s number does in prose;
- a search’s or a process’s status, as a Quick Search status, “12 matching files.”, a
  progress line, “~1,200 files scanned”, or a Pulls row’s file list while it fills or
  stops; and
- a labelled value, as a stat card’s, which has its own type.

`test_count_summaries_bold_their_numbers_through_one_token` in
`tests/test_design_vocabulary.py` holds every rule that reads `--count-numeral-weight`
or `--pull-number-weight` to its list, and no stylesheet to restyling a count summary’s
number. `tests/dom/diff-view-behavior.js`, `tests/dom/tree-summary-line-session.js`,
`tests/dom/tree-filter-model-behavior.js`, `tests/dom/git-panel-behavior.js`,
`tests/dom/github-pulls-panel-session.js`, and
`tests/dom/github-pull-core-preview-behavior.js` hold each surface’s numbers apart from
its words without a browser.
In Chrome, `tests/dom/diff-summary-chrome.mjs` reads the computed weights on a patch’s
Diff summary, a commit’s, and the Files totals and Commits tally beside it, and
`tests/dom/nav-metadata-chrome.mjs` the Files filter’s remark and the Pulls count’s;
both hold that every number is inline with its words, and the second that the remark
reads as one run.
`test_count_summaries_mute_their_punctuation_and_ink_their_status_counts` holds
`.summary-punctuation` to `--muted` alone, `.summary-status-count` to the count’s weight
alone, every surface to the one painter, and the diff plugin and the Checks summary to
writing none of its classes themselves, and `test_file_status_ink_is_shared_and_legible`
each status’s color to 4.5:1 on each ground in both themes.
`tests/dom/count-parts-session.js` pins each kind’s markup, the SDK’s nodes to the
shell’s, and `changeSummary`’s words (`cli-ui-count-parts.tryscript.md`);
`tests/dom/diff-view-behavior.js` holds the Diff summary’s status counts and marks by
class, `tests/dom/git-panel-behavior.js` the hover card’s, word for word the Diff
summary’s, and `tests/dom/github-pull-core-preview-behavior.js` the Checks summary’s.
`tests/dom/diff-summary-chrome.mjs` reads the inks and weights on a commit’s Diff
summary in both themes, and `tests/dom/git-commit-summary-chrome.mjs` the hover card’s:
each status count’s number and letter bold at its status’s token, with its contrast on
the ground under it, the file count bold at `--text` with its words regular, and each
mark at `--muted`; with `.summary-status-count`’s rule removed, both fail.
The latter holds too that the commit page’s header starts no line with a dot at any
width from 60 to 400 px, and the hover card none from 60 to 360 px, 1 px apart, and that
with each dot’s group dissolved both sweeps find a dot starting a line.
A heading tally’s dot (`.heading-tally-dot`) is muted with the rest of its tally, and is
not painted from these parts.

### KPress Base-Size Boundary

The app pins all sizes in px and deliberately does not scale with the browser’s
default-font-size preference.
Standalone KPress documents preserve browser-preference scaling through a `1rem` base,
but its embedded type system consumes the host’s px value through
`--kpress-host-font-size-base`. Within a container-query band, every proportional font
size and bullet offset derives from KPress’s internal base variable, while monospace
inline and block elements derive optically from their enclosing element’s `1ex` via
`font-size-adjust`, so changing the browser root size cannot distort the embedded
document’s type or monospace ratios.
The host hook lives on `:root` so body-portaled KPress overlays inherit the same scale,
and KPress can still re-root its internal base to the print size on paper.
KPress deliberately keeps layout lengths and container-query thresholds root-relative; a
root-size change near a responsive breakpoint can select a different heading tier.
Verify the type boundary at a pane width that stays in the same band and confirm
computed sizes are identical at two browser root sizes.

### Main View Gutter

The main view’s outer gutter (`--content-padding-x`) and block pad
(`--content-padding-y`) scale continuously with the main frame’s own inline size via
piecewise-linear `clamp()` ramps on `.preview-frame > *` in `static/styles.css`, rather
than stepping discretely at viewport media queries.
Narrow panes tighten to save space for content, mid-width panes pass through the `:root`
baseline, and wide panes open gradually up to an upper cap so content breathes against
the navigation divider and window edge without compressing KPress’s docked-TOC band.
The navigation column’s shared horizontal inset (`--pane-header-padding-x`) scales
continuously on `.tree-pane > *` by the same construction, keeping `:root`’s baseline
unchanged for main-pane viewer toolbars.
All three tokens are registered `@property` lengths (`syntax: "<length>"`) so `cqi`
resolves once on the pane’s direct children and inherits downward in resolved pixels
through nested `inline-size` containers (`.folder-overview-host`, `.diff-markdown`,
`.github-pull`, `.event-log-body`). A leaf-subtree style firewall in `static/styles.css`
stops custom-property invalidation from walking dense token, cell, and row subtrees
during pane-width drags, keeping resize recalculation fast.

Everything derived from `--content-padding-x` and `--content-padding-y` follows
automatically, including `--view-header-padding-top` (re-bound on `.preview-frame > *`),
every `.content-body` plugin host, and `static/nav-collapse.js`, which glides content
smoothly across both `--content-padding-x` and `--reading-inset` changes when hiding or
showing the navigation pane.
The collapse chevron (`.nav-collapse-toggle`) stays centered in narrow/medium gutters
and anchors beside the divider in wide gutters via `clamp()`.
`tests/test_reading_column_chrome.py` and `tests/test_nav_metadata_chrome.py` measure
both ramps in headless Chrome.

Every view host mounted with `.content-body` inherits this outer gutter and
`--reading-inset` directly from `.content-body`—plugins never replace horizontal padding
on their host container.
Only the three full-bleed viewer hosts are exempt: `.metabrowser-binary-host` (hex
dump), `.metabrowser-html-host` (sandboxed iframe), and `.metabrowser-pdf-host` (PDF
canvas). `test_content_body_hosts_preserve_shared_outer_gutter` in
`tests/test_design_vocabulary.py` enforces this across all manifests and stylesheets.

Inside that shared outer gutter, each view uses one of three horizontal width roles:

| Width role | Token | Views |
| --- | --- | --- |
| Reading column | `--doc-measure` and `--reading-column-measure` | Markdown documents, Overview, pull request Conversation / Guided Review / Checks, commits |
| Wide dashboard | `--content-wide-max-width` | Pulse, Activity, Contributors, and Treemap (each opts into `--reading-unit` when the nav pane is collapsed) |
| Full pane | Pane width less outer gutters | Source, Diff, Table, Event Log |

### Reading Width

Prose across standalone Markdown documents and boxed chrome surfaces (pull request
descriptions, comments, reviews, issues, guided review notes, and commit messages) reads
at one width the reader sets in **characters**, through “Max text width” in the
Metabrowser menu. Characters rather than a length because that is the decision a reader
has: 45–75 is the classic range for a single column, and a browser pane is wide enough
to sit above it. The default is `DOC_MAX_CHARS_DEFAULT` in `src/metabrowser/settings.py`
(with its measured fontset calibration recorded beside the constant), and a reader can
choose a narrower or wider target in the same control.
That adjustable target follows
[WCAG 2.2 SC 1.4.8, Visual Presentation (Level AAA)](https://www.w3.org/WAI/WCAG22/Understanding/visual-presentation.html).

Document and reading-column tokens live on `:root`.

| Token | Meaning |
| --- | --- |
| `--doc-max-chars` | the reader’s setting; the menu writes it, the pre-paint script seeds it |
| `--doc-char-advance` | average glyph advance per em for the active document reading face |
| `--sans-char-advance` | average glyph advance per em for the active interface sans face |
| `--doc-measure` | the resolved document text length: base × chars × `--doc-char-advance` |
| `--chrome-prose-measure` | the resolved sans text length for `.chrome-prose`: base × chars × `--sans-char-advance` |
| `--reading-column-measure` | `max(var(--doc-measure), var(--chrome-prose-measure))`, the inner text width for boxed reading columns |
| `--page-card-border-width` | shared `.page-card` border thickness |
| `--boxed-prose-frame-inline` | `--boxed-prose-padding-inline` + `--page-card-border-width`, the per-side card frame added back to reading columns |

`--doc-measure` converts the character setting to a length once for standalone Markdown
documents (via KPress’s bridge), Folder Overview cards, and the fallback `md-body` path.
Boxed chrome surfaces render in `--prose-sans-font` (`.chrome-prose`), so
`.page-reading-column` and GitHub’s detail layouts size their inner text from
`--reading-column-measure` and add `2 * var(--boxed-prose-frame-inline)` (plus any outer
pane gutter) to repay `.page-card`’s exact border and inline padding under
`box-sizing: border-box`:

- **Wide-sans fontsets (`Public`, `Hyperlegible`):** `--sans-char-advance` exceeds
  `--doc-char-advance`, so `--reading-column-measure` takes `--chrome-prose-measure` and
  boxed cards fit a full `--doc-max-chars` line of sans prose instead of wrapping short.
- **Narrow-sans fontsets (`KPress`, `Plex`, `Noto`, `Hanken`, `System`):**
  `--reading-column-measure` stays at `--doc-measure`, so boxed cards never shrink
  narrower than standalone documents.
- **Compact card insets inside `.chrome-prose .kpress-prose`:** Blockquotes reclaim
  KPress’s wide standalone-essay trailing pull-in and lists use a tighter left indent
  above the phone container breakpoint (while preserving KPress’s phone list indent in
  narrow panes), defined beside `.chrome-prose .kpress-prose` in
  `src/metabrowser/static/styles.css` without altering standalone Markdown documents.

Markdown rebuilt from an untrusted source goes through
`MetabrowserInertHtml.kpressProse`, which sets it in KPress’s prose element with the
classes the allowlist removed, so it reaches the same rules.
`test_every_prose_surface_reads_the_measure` and `tests/test_github_pull_text_chrome.py`
hold these invariants.

**Never read `--kpress-measure` from host CSS.** KPress declares that token on
`:root, .kpress, …` from a stylesheet that loads after the app’s, so on `:root` the
app’s value is overwritten and on `.kpress` it is shadowed on the element that consumes
it. Host CSS outside a `.kpress` scope therefore resolves KPress’s default rather than
the reader’s setting, and a README on Overview would read at a different width from the
same file opened on its own.
`--doc-measure` is app-owned and cannot be shadowed.
One bridge, `.metabrowser-kpress-host .kpress { --kpress-measure: var(--doc-measure) }`,
carries it into the document.

The advance ratio is measured, not assumed, for each reading face, and the sans reading
mode swaps `--doc-char-advance` to `--sans-char-advance` so the same character count
still holds; the measurement and its procedure are beside `--doc-char-advance` in
`static/styles.css`. It is the average advance, not the CSS `ch` unit, which is the
advance of “0” and overstates a proportional face.
KPress ships no per-face constants because a host may swap the face; Metabrowser pins
its own faces, so it owns the conversion.
Size and character-count changes are CSS inputs.

Verify a width change by measuring the *text* box with padding and borders excluded, in
both the single-column and wide bands, across both standalone Markdown documents and
boxed pull request cards.
A card can be the right width while the text inside it is a border-and-padding pair too
narrow.

### Rendered Markdown Layout

Document and Source keep the same outer pane gutter, `--content-padding-x`. Card borders
and source surfaces start at the first tab’s outer edge.
KPress keeps its normal padding inside the card, wider in the single-column band than in
the wide band, with its compact prose gutter on narrow panes.
Source and Raw keep their code-block padding and line-number columns inside the shared
outer gutter. KPress’s card and `--doc-measure` cap the reading column.
In KPress’s wide document band, a document with a table of contents puts the sticky
KPress rail to the right of the prose.
A thumbnail sits above the prose.
In KPress’s wide document band, a standalone table can grow past the prose column to its
natural width, up to the room in the reading pane.
The prose keeps its reading measure.
A sticky table of contents sits at the pane’s trailing edge on a page with a top-level
table, leaving the area before the rail available for the table.
A table that needs more room scrolls in its own container.
`tests/test_reading_column_chrome.py` measures the layout using the pipeline
architecture document’s three-column table.

In medium and narrow panes, tables follow KPress’s own layout, and the table of contents
opens from the trailing gutter to keep the beginning of each line clear.
The Folder Overview README shares the same prose edge and maximum measure, and its
tables stay within its panel.
Its panel headings and bodies follow the document card’s outer edge.
Their text starts on the active tab’s label rather than at the README’s responsive inner
inset; see
[Folder Overview Is a Panel Stack](project/architecture/arch-interface-files.md#folder-overview-is-a-panel-stack).
It keeps the table of contents the same file has opened on its own: in the wide band the
rail sits to the right of the card’s edge, and below it the overlay’s toggle keeps its
trailing gutter; see [Embedded Document Navigation](#embedded-document-navigation).

### Table Text Wrapping

Rendered Markdown tables (trusted KPress documents, Folder Overview READMEs, GitHub PR
and issue prose, fallback `.md-body` tables, and rendered Markdown diffs) follow a
five-part wrapping hierarchy so narrow and multi-column technical tables preserve
readable whole words while wrapping structured identifiers cleanly:

1. **Honest whole-word `min-content` sizing:** `src/metabrowser/static/styles.css` sets
   `word-break: normal; overflow-wrap: break-word; hyphens: none` on rendered Markdown
   tables and their `th`/`td` cells, overriding KPress’s `word-break: break-word`,
   KPress’s `th { hyphens: auto }`, and `.diff-markdown`’s inherited
   `overflow-wrap: anywhere`. Both `word-break: break-word` and
   `overflow-wrap: anywhere` collapse CSS `table-layout: auto` column `min-content`
   widths to a single character, causing column allocation to chop ordinary English
   words mid-word even when sibling columns have room to give; `hyphens: auto` on `th`
   similarly collapses header `min-content` to one syllable and hyphenates ALL-CAPS
   labels. Under `word-break: normal; overflow-wrap: break-word`, plain words negotiate
   honest whole-word column widths, while genuinely unbreakable tokens (such as
   40-character commit SHAs) still wrap inside the cell instead of overflowing into
   neighboring columns.
2. **Drop the artificial cell floor (`min-width: 0`):** Overrides KPress’s `6rem` cell
   minimum on `th` and `td` so narrow status, version, scale, or count columns take only
   the space they need instead of starving wider prose columns.
3. **Keep numeric cells unbroken (`white-space: nowrap`):** Pure numeric columns marked
   by KPress (`td[data-kpress-numeric="true"]`) never split across lines, keeping signed
   values, percentages, and currency figures intact.
4. **Server-side `<wbr>` opportunities on technical delimiters
   (`src/metabrowser/table_breaks.py`):** Under `word-break: normal`, neither Blink nor
   WebKit treats `/`, `_`, `.`, `:`, `?`, `&`, `=`, or long `camelCase` transitions as
   natural wrap points (only ASCII `-` wraps natively).
   `insert_table_cell_breaks` (wired through `kpress_adapter.render_kpress_view` and
   `diff/markdown_projection` block emission, with `"wbr"` admitted as a void tag in
   `src/metabrowser/inert_html.py` and `src/metabrowser/static/inert-html.js`) inserts
   zero-width `<wbr>` elements strictly inside `<th>`/`<td>` text nodes on structured
   technical delimiters while leaving plain words, tokens shorter than
   `MIN_BREAKABLE_TOKEN_LEN`, `camelCase` segments shorter than `MIN_CAMEL_SEGMENT_LEN`,
   decimal numbers, short trailing file extensions (`MAX_PRESERVED_EXTENSION_LEN`),
   short URL TLDs before `/`, tiny fragments (`MIN_SIDE_CHARS` and
   `MIN_SLASH_SIDE_CHARS`), `<pre>` blocks, math/diagram subtrees, and raw
   `<style>`/`<script>` elements untouched.
   Because `<wbr>` is an empty void element, `textContent`, clipboard copy,
   find-in-page, and screen readers observe the exact original text.
5. **Horizontal scroll for genuinely wide tables:** Tables whose honest whole-word
   columns still exceed the available reading width scroll cleanly inside
   `.kpress-table-wrap` rather than crushing prose columns into unreadable slivers.
   App chrome tables (`.data-grid`, `.structured-node-grid`, `.file-type-summary`,
   `.event-log-table`) use `table-layout: fixed` and are unaffected.

`tests/test_table_breaks.py` verifies every delimiter rule, skip subtree, entity
round-trip, and inert-HTML/rendered-diff integration, and
`tests/test_prose_faces_chrome.py` verifies the live CSS wrapping properties and `<wbr>`
delivery in headless Chrome.
See
[Design Rule Measurements](../explorations/performance-loop/design-rule-measurements.md#table-text-wrapping)
for the Blink and macOS `WKWebView` measurements behind these rules.

### Boxed Prose

A bordered box that holds prose gives that prose one inline padding, on each side:
`--boxed-prose-padding-inline`, declared once on `:root` in `static/styles.css` beside
`--page-card-border-width` and `--boxed-prose-frame-inline` (which pairs the padding and
`.page-card` border so reading-column width math repays the full box frame; see
[Reading Width](#reading-width)). It is the room between the box’s edge and the text, so
a heading that opens a text is never nearer the border than a paragraph is.
It replaced the pane inset, `--pane-header-padding-x`, which is the navigation column’s
alignment inset and not a reading measure: with it, an h2 in a pull request’s
description sat a few pixels inside the border and read as touching it (owner,
2026-11-20). No box that holds prose writes its own literal.

| Box | How it takes the token |
| --- | --- |
| A pull request’s description, a comment, a review, and a review comment | `.github-pull-text`’s padding is `--github-pull-text-inset`, which the page sets to the token |
| The head of those cards, a commit’s row in the Conversation, and a review comment’s hunk lines | The same `--github-pull-text-inset`, so a head’s avatar and the text under it start at one x, and the timeline’s line down the avatars’ centers moves with them ([Conversation Timeline](project/architecture/arch-plugin-github-interface.md#conversation-timeline)) |
| A commit’s message on its page | `.git-commit-body`’s inline padding, a message set as a pull request’s description is |

Four kinds of box keep their own padding, each for a reason:

- **A rendered document’s card**, a Markdown file’s or the Folder Overview’s README.
  KPress draws the card’s border only where its pane is wide enough for the card, and
  pads the text there by its band’s inset, wider than the token; below that the card is
  full-bleed and draws no border, so there is no edge for a heading to crowd
  ([Rendered Markdown Layout](#rendered-markdown-layout)).
- **A rendered Markdown diff’s blocks.** They pad `--content-padding-x` inside the diff
  file’s frame, a wider inset than the token, and their left edge is the change gutter,
  not a reading box’s.
- **A notice**, which holds the application’s own sentence and a control rather than a
  document’s prose, and sets its own padding ([Notices](#notices)).
- **A toolbar, a header row, or a tree row** that carries `--pane-header-padding-x`:
  they align with the navigation column, which is what that inset is for.

The pull request page and a commit’s page hold the only prose in a bordered box, and no
hover card or callout holds Markdown, so a new box that does takes the token, and a new
kind of box is added to the table.
`test_boxed_prose_takes_one_inline_padding` holds the declaration and each box’s use of
it, and `tests/test_github_pull_text_chrome.py` measures the padding the boxes lay out,
in a wide and a narrow pane, with nothing padded twice and no overflow.

### Block Rhythm and Heading Proximity

Prose blocks inside `.kpress-prose` keep vertical margins proportional to the paragraph
rhythm and never break heading proximity:

- Tables (`.kpress-table-wrap`), diagrams, figures, tabs, and videos use one compact
  block margin in `static/styles.css` rather than KPress’s oversized standalone-essay
  table spacing, and nested first/last blocks inside `.chrome-prose` `<blockquote>`,
  `<li>`, and `<details>` trim their outer margins against the enclosing box’s padding.
- Any table, blockquote, diagram, or figure immediately following a heading (`h1`–`h6`)
  tightens its top margin so every heading stays nearer the section it opens than the
  section before it. `tests/test_github_pull_text_chrome.py` measures this in Chrome
  across paragraphs, lists, code blocks, blockquotes, and tables.

### Rendered Diff Spacing

Rendered diff table headers and alternating rows use the diff plugin’s
`--diff-table-surface-bg`, a translucent version of KPress’s themed document surface.
The neutral surface composes with the added or removed band beneath it, preserving both
the table’s rhythm and the change tint.
Text and borders stay opaque.
Only `.diff-markdown` tables take this treatment; standalone Document and source tables
keep their existing appearance.
`tests/test_diff_markdown_spacing_chrome.py` compares actual table paint in both themes
and checks the standalone table with the diff stylesheet enabled and disabled.

A rendered Markdown diff, in a pull request’s Changes and Docs, is the document it
compares, so it spaces its blocks as the Document view of the same text does: the
distance from one block’s text to the next block’s is the Document view’s, between two
unchanged blocks, beside a changed one, and with its removed blocks hidden, which leaves
the new version. A reader who opens a file’s Document view and then its diff reads one
rhythm.

Each block of the diff is a row of its own, `.diff-markdown-block` in the diff plugin’s
`styles.css`, and a row sets no block padding or border.
So a block’s KPress margins pass through its row and collapse with the next row’s, as
two blocks of the document collapse.
A row used to pad its block and keep the block’s margins inside it, so two blocks’
margins added up, and an h2 sat well below where the document puts it
([Rendered Diff Block Spacing](../explorations/performance-loop/design-rule-measurements.md#rendered-diff-block-spacing)
has the before and after).

- **A change’s band** (its fill and its change gutter) is one box for each run of
  changed blocks of one kind, so consecutive added blocks read as one band and
  consecutive removed blocks as another, with nothing between them.
  `changeRuns` in the diff plugin’s `diff-markdown.js` places each run of changed rows
  in a `.diff-markdown-change`, and each run of one kind in it in a
  `.diff-markdown-run`, whose `::before` draws the band; a row draws none.
  Neither wrapper sets block padding or a border or starts a formatting context, so the
  rows’ margins collapse through them as they do through a row, and the band, which is
  drawn rather than laid out, moves no text: a block sits where it sits with no band at
  all. The band spans the run’s rows and the space between them, and reaches
  `--diff-markdown-band-extent` past the first row’s text and the last row’s, behind the
  text of every block, since the article isolates its paint.
  Current hides a change’s removed runs, and the change then draws one added band across
  the runs left, which draw none, so the edits it shows read as one band too.
  A removed run meets an added run only across the space between two blocks, and the
  extent is half the least of those, so their bands meet there at most and never overlap
  into a darker seam. An article drawn a chunk at a time joins a chunk to the change on
  either side of it (`joinChanges`), so a run that crosses chunks is still one box.
  When each row drew its own band, two changed blocks in a row left the document’s space
  between them unpainted, less the two extents: a 24 px gap from a paragraph to an added
  h2.
- **A list or a quote split into rows**, as a changed list is, one row per item, reads
  as one: between two rows of one list or quote, its own margins give way, so its items
  are spaced as KPress spaces them inside it, and its first and last rows keep the
  margins that set it apart in the document.
- **KPress’s rules that key on a previous sibling** see none, since the previous block
  is in another row. A paragraph straight after an h4, h5, or h6, which KPress sets close
  under it, is joined across rows, and past the removed run that Current hides, which
  leaves the heading the block before the paragraph.
  `h2 + h3` is not: joining it would restate KPress’s margin, so an h3 straight after an
  h2 keeps the space it has after a paragraph, a little more than the document’s.
  `markJoins` in `diff-markdown.js` marks each row from the rows shown before and after
  it, so no selector has to name the changes, runs, hidden removed runs, or chunk edges
  that may lie between two rows; a list or quote continued past a hidden removed item
  joins the same way.
- **The fold of unchanged blocks** is the diff’s [fold bar](#fold-expanders) and the
  group it opens, whose rows are its content.
  The group clips its content with `overflow: clip` where a code file’s fold uses
  `hidden`, which would start a formatting context and keep the last block’s margin
  inside the open fold.
- **A table** is the one block the rule does not reach yet.
  `withoutRenderWrappers` in `static/inert-html.js` unwraps the `<div>` KPress keeps
  around a table when it is the block’s only element, so the diff’s table has no
  `.kpress-table-wrap` and none of the wrapper’s margins.
  So an edited table’s removed and added versions have no space between them, and their
  bands overlap by two extents.

`tests/test_diff_markdown_spacing_chrome.py` measures the diff, the diff with its
removed blocks hidden, and both versions’ Document views in Chrome, in the serif and the
sans reading font, and holds every gap to the document’s and the h2-to-h3 case to the
h3’s own space. No test restates the band’s geometry or colors: the band is one box per
run by construction, and `tests/dom/diff-markdown-session.js` fails on any rendered row
placed otherwise, a changed row outside a run of its kind, two runs of one kind side by
side, or two changes side by side, through every step it plays, a long document’s chunks
drawn out of order among them.
It and `tests/dom/diff-current-session.js` also fail on a row shown without its joins,
or with joins the rows shown around it no longer make.
`tests/test_diff_markdown_fold_chrome.py` measures the fold closed and open.

### Embedded Document Themes

Metabrowser owns one theme input for the embedded document:
`data-kpress-resolved-theme="light|dark"` on the root.
KPress fragments carry no theme or palette attributes, so one cached render works in
both modes and a toggle never has to chase rendered elements.
The default fragment manifest omits KPress’s standalone theme resolver; the host loads
the entry points the manifest declares without maintaining a second exclusion list.
KPress’s symmetric theme selectors keep its palette and `color-scheme` aligned, while
the screen-only bridge maps the public `--kpress-doc-*` color tokens to Metabrowser’s
semantic surface, text, border, muted, link, accent, hover, and selection tokens
(`--kpress-doc-accent: var(--link)`, `--kpress-doc-surface-hover: var(--hover-bg)`, and
`--kpress-doc-surface-selected: var(--highlight-bg)`), and KPress’s corner tokens to the
app’s square corners, so embedded TOC selection/hover and document control focus states
match the navigation column in both themes while print keeps KPress’s print palette.
It keys on every KPress fragment in the page, not on `.metabrowser-kpress-host`: a
rendered Markdown diff mounts its `article.kpress` in the diff plugin’s host, so a
bridge on the document host left it in KPress’s own palette.
Tooltips, which KPress portals to the body, have always had a rule of their own,
`:root .kpress-tooltip`.
`test_the_app_owns_the_palette_and_corners_of_every_kpress_fragment` holds the scope,
`tests/test_overview_readme_toc_chrome.py` verifies TOC active/hover color parity with
the navigation column in both themes, and `tests/test_diff_markdown_fold_chrome.py`
measures a rendered diff’s quote and code against a document’s in both themes.

### Embedded Document Navigation

Metabrowser requests KPress’s normalized TOC collapse depth `1`, which keeps the
top-level section spine visible and lets scroll-follow open the active deeper branch.
At KPress’s wide document band, the docked TOC is a borderless companion rail with a
hidden but scrollable scrollbar that renders immediately without a fade-in animation so
it stays consistent with sibling companion rails on Overview, Pull Requests, and Issues
across resizes and navigation-pane toggles ([Companion Rails](#companion-rails)). The
narrow overlay drawer keeps its border and visible scrollbar so it remains distinct from
the document it covers.
The drawer and its backdrop open and close with the shared disclosure timing.

The overlay’s toggle belongs to its document.
It fades in once the pane has scrolled past KPress’s threshold and the reader has
reached the document, whose top is at or above the pane’s, and fades out above the
document or past its end.
An opened file’s document starts below its view header and tab bar, and a folder
Overview’s README below File Overview, both further down than the threshold, so the
toggle appears as the reader scrolls to the document’s beginning.
One rule in `builtin_plugins/markdown/toc-toggle.js` serves KPress’s table of contents
and an inert render’s.

A document’s fragments are places on the page that shows it.
On a folder’s Overview, a README entry or a link to one of its headings scrolls the
Overview and puts the fragment on the folder’s address, as GitHub’s repository page
does, rather than opening the README as a file.

### Print

Printing is the browser’s, and nothing in the shell stands in front of it.
Command-P, or Control-P outside macOS, prints the view shown, as Print in the macOS
app’s File menu does.
The print stylesheet hides the shell’s chrome and prints the active view when it is
printable, or a line saying it is not (`static/styles.css`, “Print adapter”). No page
handler takes either chord ([Browser and App Keys](#browser-and-app-keys)).

The shell’s header has no print button.
A rendered document whose view prints the document itself carries one, in the upper
right corner of its card: the Markdown file’s Document view, and the README on a
folder’s Overview, whose one printable panel is the README. A Markdown mount draws it
only when its host asks, with `printIndicator: true`, so a source view, a rendered diff,
and any other host have none, and Command-P is their print.
It is the `.icon-btn` primitive, bare at rest, named and labelled “Print document”, and
it calls `window.print()`, the print Command-P runs.
It is the page’s own control in the document, marked with `mb.ownDelegate`, which the
tooltip recognizes by the element itself, so it keeps the app’s tooltip there, and a
document that spells its markup, owner value and all, neither prints nor labels itself.
It comes last in the card, after the document’s text, so it is last in focus and reading
order though it is drawn at the top: placed first, it would take the place the card’s
leading-heading rules give its first heading.
Command-P is the keyboard route to print, wherever focus is.

The button sits in the card’s padding and covers no text.
It is centred in a corner square, `--print-indicator-corner` in
`builtin_plugins/markdown/markdown.css`, no larger than the card band’s block-start
padding and trailing inset, and it is absolute against the card, so its arrival moves
nothing. It is shown only on a card KPress draws (`data-kpress-card="on"`), under the
same container query on the pane as KPress’s card rule; narrower, KPress draws no card
and pads the text too little to hold it, so it is not shown.
markdown.css records KPress’s lengths beside the token.
The narrow table of contents toggle sits in the trailing gutter outside the card
(`--kpress-toc-toggle-clearance`), and the wide band’s rail beside the card, so neither
meets it. `tests/test_document_print_chrome.py` measures the placement, the stillness,
the toggle and the rail, the tooltip, a click, and print output, trusted and
`--untrusted`, and `tests/dom/markdown-print-indicator-session.js` holds which mounts
carry the button.

A rendered document prints in KPress’s print model, the page KPress’s own PDF export
draws: its `print.css` on white paper, its page margin and footer, and its static print
faces. Its card, the app’s chrome, and the app’s theme do not print.

- **Ready first.** A click on the button waits for the document before it prints
  (`builtin_plugins/markdown/print-ready.js`, at most `PRINT_READY_BOUND_MS`): its
  images not yet shown, which KPress loads lazily and WebKit prints as nothing; KPress’s
  print sans, which loads only once print layout asks for it, so a print drew the
  variable face’s Type3 outlines instead, as KPress’s export waits for it; and its
  diagrams. Command-P waits on nothing: Chrome loads the images itself, and the app’s
  File > Print prints what the page holds.
- **Light paper.** While a rendered document is mounted, a print resolves the page light
  and restores the theme after it (`holdLightPrintTheme` in `print-indicator.js`), and
  the app’s color bridge to KPress is screen-only (`static/styles.css`), so text, links,
  and code are KPress’s print ink whatever the theme.
- **What WebKit leaves out.** The macOS app prints with WebKit, which resolves no custom
  property in `@page`, applies no break rule inside a grid item or a size container, and
  ignores `break-after: avoid`. So the page margin is KPress’s token written out
  (`static/styles.css`, “Print adapter”); the document is one block column outside any
  container in print; and a heading reserves room below it for the next lines, and for
  an image under it the image’s own height, so it never ends a page alone
  (`builtin_plugins/markdown/markdown.css`). WebKit draws no `@page` margin boxes, so
  the app’s print has no footer or page numbers.
- **Authored alignment.** A README’s `align="center"` logo and title stay centred, which
  KPress’s print rule for paragraphs, justified, otherwise overrode.

`tests/dom/document-print-chrome.mjs` holds the print model in Chrome, and
`apps/macos/webkit-gate`’s driver (`webkit-driver print`) prints through the app’s own
path for a check by hand.

KPress’s `doc-actions` widget, an opt-in cluster pinned to its card’s corner, is where
the button belongs once KPress can carry it in an embedded document, as an option the
host turns on.
Until then `builtin_plugins/markdown/print-indicator.js` draws it, and its
header says what KPress lacks.

## Repository Details

The root icon and name in the navigation column link to Home.
The folder glyph identifies a local folder, a Git checkout, or a cloud mirror.
The adjacent Info button opens the root’s details.
Its accessible name and tooltip identify the kind, for example “Local folder details”.
The tooltip clears while the menu is open.
The circled i has a distinct dot and foot at sidebar size.
It uses the shared icon-only button with muted ink at rest and the same highlight on
hover, focus, or while the menu is open.
Its button owns the open state and closes as
[every menu closes](#every-menu-closes-alike).

The menu shows information about the folder, including its local path, file count, size,
and commit when available.
Mirrors and pinned checkouts include a short note about where the files come from.
The branch or tag and its actions are in the [Files revision row](#the-ref-selector).

If the root has a recognized GitHub repository, its URL appears above **Copy Link** and
**Open in Browser**. The copy glyph and external arrow are the same as those in the
[ref action menu](project/architecture/arch-interface-git-history.md#action-menu) and
the [View on GitHub menu](#view-on-github), which operate on their own destinations.

## View on GitHub

Every page that github.com has a page for has one **View on GitHub** split button,
placed directly to the right of the item it names: the repository, folder, file, commit,
or stack title, or the `#number` on a pull request page.
It is the one way to a page’s github.com counterpart, so no page also links to it from
its metadata.

```text
 ( [GitHub] | v )
            +-----------------+
            | Page URL        |
            | Copy Link       |
            | Open in Browser |
            +-----------------+
```

It is a split button, a [joined chip group](#control-families) of two parts:

- **The link**, an icon-only provider mark (`--counterpart-icon-size`) in full primary
  ink (`--text` at rest, hover, and focus) with the provider label in `aria-label`.
  Using `--text` at rest is an explicit design-system exception for a primary
  external-navigation landmark anchored beside the page title, giving the solid GitHub
  mark sufficient visual weight beside the bold `--text` heading in both themes.
  It is a real link to the counterpart, so a new tab, a copied address, and a screen
  reader all get the address; in a browser it opens the page in a new tab, and its
  tooltip is the address.
- **The chevron**, a chip menu’s trigger with the shell’s caret, stays muted (`--muted`)
  at rest and rises to `--text` on hover, focus, or when its menu is open, matching
  every other disclosure chevron in the shell.
  Both internal glyphs sit centered on the split button’s vertical midpoint with zero
  vertical translate because every SVG centers its own ink inside its `viewBox`. The
  menu shows the full destination URL in `.menu-link-url`
  ([URLs in Menus and Narrow Surfaces](#urls-in-menus-and-narrow-surfaces)) above **Copy
  Link** and **Open in Browser**. Copy Link puts the address on the clipboard and says
  “Link copied”, or “Copy failed”, for a moment in a status line under the button, where
  the menu was, which a screen reader announces as a polite live region; Open in Browser
  is a link to the same address in a new tab.

Both parts take a chip’s hover fill and focus ring, from tokens in both themes.
The menu is the shell’s `.menu` of `.menu-item` rows, opened under the button and always
inside the main view: on the button’s start edge where it fits there, else on the
button’s end edge where that fits, else on the main view’s own start edge.
It is measured against the main view, the box that shows the page and clips what runs
past it, never the window, whose start the navigation pane takes (`placeCounterpartMenu`
in `static/plugin-sdk-views.js`). It is a menu button’s menu: a click or Enter on the
chevron opens it with focus on its first item, ArrowDown or ArrowUp on the chevron opens
it at its first or last item, and the arrow keys, Home, and End move among the items.
Escape, a second click on the chevron, or choosing an item closes it and gives focus
back to the chevron; Tab or a press outside the button closes it and leaves focus where
the key or the press puts it, and so does focus that moves to another element, such as a
framed preview, which sends the page no press.
A key held with Command, Control, or Option is the browser’s and the app’s, as on every
page, but Option-Tab, with which Safari moves focus, closes the menu as Tab does.
The button is not numbered for the header’s number keys: it is the page’s, not a control
in a row.

The provider supplies the label, the mark, and the address, so the same component draws
another host’s counterpart; GitHub is the one provider today.
The button is `counterpartButton` in `static/plugin-sdk-views.js`, the on-demand view
helpers, and `mountCounterpart` asks the server for a page’s counterpart and puts the
button in a slot, once per address; both are on `window.metabrowser` for a plugin, as
the pull request page uses them.
The button comes with its header when it can: the shell asks for a file’s or a folder’s
counterpart as the page starts loading (`prefetchCounterpart`), and a page drawn again
shows its last answer at once and replaces it only when the server’s new one differs.
Another place that shows a page can hold the same button by giving it a slot.

**The macOS app** shows a counterpart in a native popover of its own rather than leaving
the app. The web page does nothing for it.
The root carries `data-view-on-<provider>`, as `data-view-on-github`, which names the
button, and the app reads two hooks on its links, a contract between the two that names
no site: the link is `<a data-web-view="open" href="…" target="_blank" rel="noopener">`,
and Open in Browser is
`<a data-web-view="external" href="…" target="_blank" rel="noopener">`. The app takes a
trusted primary click on the link for its web pane, when the `href` is on a site it
knows; Open in Browser, a modified click, and Copy Link do what they do in a browser.
Any other control may mark a link `data-web-view="open"` the same way.

### Where It Appears

A page has a View on GitHub control when github.com has a page for the same thing.
`GET /api/counterpart?page=<page>` (`src/metabrowser/counterpart.py`) is the one source
of where it goes: it answers the URL, or `null` and the reason there is none, and no
page builds a github.com URL itself.
`PAGES` in that module is this table, and `tests/test_counterpart.py` holds the two
together.

Each counterpart starts with `https://github.com/<owner>/<repository>`. At the
repository root, the default branch opens that URL and a named nondefault branch opens
its branch tree.
For a file or folder, `<ref>` is the branch or tag when the last fetched
version has the path, and otherwise the commit.
For a working tree, that commit is the newest one origin has in `HEAD`’s history.
That is `HEAD`’s own commit once it is pushed, and before then its merge base with the
upstream branch, or else with origin’s default branch.
So neither unpushed commits nor a file’s local edits take a page’s button away: it links
to the version origin has.
Only a path no commit origin has holds goes without one.
`<hash>` is GitHub’s anchor for a changed file, the SHA-256 of its path.
Every page also has none when the served folder has no repository on github.com
(`no_repository`), and an address that is none of these pages has none (`not_a_page`).

| Page | Counterpart | Other reasons it has none |
| --- | --- | --- |
| `/view/<path>` | `blob/<ref>/<repo path>` | `uncommitted`, `untracked`, `ignored`, `missing`, `not_on_origin` |
| `/view/<path>/` | `tree/<ref>/<repo path>` | `uncommitted`, `untracked`, `ignored`, `missing`, `not_on_origin` |
| `/view/` | `tree/<ref>/<served prefix>`, or repository URL, `tree/<name>`, `pulse`, `activity`, or `graphs/contributors` at the repository root | `uncommitted`, `untracked`, `ignored`, `missing`, `not_on_origin` |
| `/pull/<n>`, `/pull/<n>/conversation`, `/pull/<n>/commits`, `/pull/<n>/files`, `/pull/<n>/guided`, `/pull/<n>/checks` | `pull/<n>`, `pull/<n>`, `pull/<n>/commits`, `pull/<n>/files`, `pull/<n>`, `pull/<n>/checks` | None |
| `/pull/<n>/commits/<sha>` | `pull/<n>/commits/<sha>` | None |
| `/pull/<n>/files/<path>` | `pull/<n>/files#diff-<hash>` | None |
| `/commit/<sha>` | `commit/<sha>` | `not_on_origin` |
| `/commit/<sha>/<path>` | `commit/<sha>#diff-<hash>` | `not_on_origin` |
| `/pulls` | `pulls` | None |
| `/issues` | `issues` | None |
| `/issue/<n>` | `issues/<n>` | None |
| `/stack/<n>`, `/stack/<n>/guided`, `/stack/<n>/docs`, `/stack/<n>/changes`, `/stack/<n>/changes/<path>` | `stack/<n>` | None |

`CounterpartReason`, beside `PAGES`, says what each reason means.
A file and a folder are told apart by the commit’s tree, not by the trailing slash.
There is no page of a branch’s commits to map: the Commits tab is a pane, not an
address. Every page in the table draws the button: a file’s, a folder’s, and the served
root’s view header, the `/pulls` and `/issues` overview pages, each of a pull request’s
tabs and the changed file Changes is at, each issue page, a commit’s page, and each of a
native stack’s tabs.
A stack’s page, each of its tabs, and each file its Changes is at open GitHub’s page of
the whole stack, `stack/<n>`: the stack is the page’s subject, and its top member’s pull
request is one member of it
([The Stack Page](project/architecture/arch-plugin-github-interface.md#the-stack-page)).

## Control Families

Every button belongs to one role-specific primitive:

| Role | Primitive |
| --- | --- |
| Labelled action | `.btn` (add `.btn-primary` for one emphasized action beside neutral buttons; uses `min-block-size` and vertical padding, never a fixed `block-size` without `white-space: nowrap`, so wrapped labels such as long Guided Review pager step names stay enclosed inside the button border) |
| Icon-only action | `.icon-btn` |
| Bordered text entry | `.field-input` (single-line) and `.field-textarea` (multiline) |
| Bordered card or panel surface | `.panel-card` with `.panel-card-head` and `.panel-card-body` |
| Vertical hairline between toolbar groups | `.toolbar-divider` |
| Scrollable standalone page using `styles.css` | `body.standalone-page` |
| Filter value or filter menu | `.chip` and its variants, with `.chip-clear` the quiet reset ([Filter Controls](#filter-controls)) |
| Exclusive choice among labelled values | `.chip-group[data-select="one"]` |
| Menu row or segmented menu choice | `.menu-item` or `.menu-seg` |
| Tab | `.tab-btn` |
| Collapsible section title | `.section-disclosure-trigger` |
| Lines or content folded in place, which a press shows | [`.fold-expander`](#fold-expanders) |
| Action among links: a text action, below | The context’s text-action class, on `<a>` and `<button>` alike |

These primitives share the type scale, radii, semantic colors, focus treatment, and
motion tokens, while their shapes communicate different interaction roles.
Every text-bearing control also shares one **optical vertical-alignment contract**
(`static/styles.css`): every chip, badge, button, tab, keycap, card header, and tree row
trims and centers on the capital band (`--text-box-trim`, `trim-both cap alphabetic`)
inside a block container (`display: inline-block; align-content: center;`) or a child
text flex item (never directly on a `display: flex` or `inline-flex` container, where
CSS `text-box-trim` is a no-op).
Inline icons inside cap-trimmed block-container controls align to the same capital
centerline via `--inline-icon-cap-align` (and `--chip-check-cap-align` for selection
check marks), and engines without `text-box` support fall back cleanly to symmetric
`line-height` centering.
`tests/test_design_vocabulary.py` enforces token usage and rejects `text-box` on flex
containers. A use-site class may add positioning, visibility, or domain state, but it
must carry the primitive class in the markup and must not recreate the primitive’s
border, fill, typography, or focus rules.
Every non-submit button declares `type="button"`, and every icon-only button has an
accessible action name.
`test_every_plugin_button_carries_a_control_family_class` and
`test_every_shell_button_carries_a_control_family_class` in
`tests/test_plugin_design_consistency.py` hold every button the built-in plugins, the
shell’s modules, and the server’s markup build to one of these, or to an allowlisted
class with its reason.
A control that asks for something again takes its word and its widget from
[Refresh, Retry, and Reload Page](#refresh-retry-and-reload-page).

A **text action** is an action that sits among links in a line of chrome, with no border
or fill, because a bordered button would read as a different thing from the link beside
it. It is a link when the page already has the address, and a real `<button>` when
following it first switches the served pin, so that a new tab or a copied address never
opens something a click would not.
An action that opens nothing, such as a pull request’s Retry, is always a `<button>`.
Both forms look the same in their context, a tooltip and accessible name say which
commit opens and whether the pin switches, and keyboard and screen-reader users still
get the element they expect.
The diff file bar’s
[View file and View on branch](project/architecture/arch-plugin-diff-interface.md#diff-file-bar),
and
[Browse code, a review comment’s file, and Retry or Fetch](project/architecture/arch-plugin-github-interface.md#chrome)
on a pull request’s page, are text actions.
A sortable column header’s label, `.agents-sort` in the session table, is a text action
in this sense: a bordered button inside a header would read as a different thing from
the label it sits in.
It is a real `<button>` with the cell’s `aria-sort`, takes the label’s type, muted at
rest and `--text` on hover, shows the sorted direction as an arrow after the label, and
has the one focus ring.
Each context sets one look for the `<a>` and the `<button>`, box included: a `<button>`
is always an atomic inline box, so where a label can wrap, the `<a>` is one too, and
what follows a wrapped label starts on the next line in both forms.

### Refresh, Retry, and Reload Page

**A control that asks for something again says which of four things it does, in one
word, and a word means the same thing wherever it appears.** The words come from what
the control does, not from where the answer comes from:

| Word | What it does | Where |
| --- | --- | --- |
| Refresh | Asks for the current state of what the view shows, in place: the page stays, and what is on screen stays until the answer replaces it ([Refreshing Content](#refreshing-content)). The answer may come from the disk, the repository, GitHub, or a mirror’s origin; the reader asks for the same thing, so the word is the same | The top of the navigation pane on every page and under every tab, for everything the page shows; the Commits tab after “No commits yet.” |
| Fetch | The first ask for something not held at all, where there is nothing yet to refresh | A pull request’s status line before its record, and the Changes body’s “Changes have not been fetched.” |
| Retry | Asks again for what failed, beside the sentence that says what failed | A pull request’s status line after a failed fetch or refresh, the Changes body, a page of history, a commit a mirror lacks, a folder Overview panel |
| Reload page | Reloads the whole page, as the browser’s Reload does, where the page itself is out of date | The ref selector’s and the freshness row’s “The server now serves another revision” |

- **A label is the verb alone.** The sentence beside the control says what it acts on,
  so a failed page of history reads “Could not load these commits.”
  and then Retry, never “Retry loading history”.
  Reload page names the page because the page is what sets it apart.
- **Prose uses the same words.** A sentence that sends the reader to the browser says
  “Reload the page to try again.”, and one that points at a Refresh on screen names it
  by its label, Refresh.
  Nothing says “Refresh the page”: Refresh never reloads the page, so the phrase would
  name the one thing it does not do.
  A lowercase “refresh to try again” names no control, so it says “Reload the page”
  instead. Such a sentence is a reader message’s one remedy, and
  [Reader Messages](design-system-messages.md#what-a-message-contains) holds the rest of
  it: one statement, at most one remedy, no internals.
- **The same widget for the same word.** A `.btn` in a toolbar, inside the **Cloud
  Status** popover (`#nav-refresh` immediately right of **Work offline**, carrying its
  circular arrow glyph beside its label), or after a notice’s sentence; and a
  [text action](#control-families) in a line of chrome among links, as a pull request’s
  Retry or Fetch ends its status line.
  In the navigation’s header, Info (`#root-details`) sits immediately right of the root
  name so it clearly describes the served checkout or folder, while the **Cloud Status**
  meter and cloud (`#nav-network-btn`) and the Metabrowser menu gear
  (`#settings-control`) sit right-aligned in that order at the right edge of the header.
  While a refresh is running, the button stays in place with `aria-disabled` and a
  spinner in the glyph’s slot.
  A quick press shows the spinner briefly, including when the data was already fresh.
- **One Refresh for the page.** The Refresh inside the **Cloud Status** popover
  refreshes everything the page holds that can be read again, each part through the path
  it already had: the mirror’s or origin’s fetch, the pull request or Stack Overview in
  the main pane, the Files tree with the file or folder the pane shows, the Pulls list,
  the Commits history, which follows the revision the server serves, and (if a branch or
  tag chooser is open) that chooser’s list.
  A checkout’s working tree has no fetch its page waits for, so there the origin is
  fetched last, in the background, after the disk and the history are read again
  ([The Ref Selector](#the-ref-selector)). It refreshes what is on screen first, the tab
  in front and what holds the main pane, then what is behind the other tabs, so a tab
  turned to next is already fresh.
  Within each half the fetch comes first, since every other part reads what it brings.
  The button waits while the parts on screen refresh.
  Each part keeps its own busy state while it runs.
  The Refresh tooltip reports the most specific available completed read.
  A pull request shown in the main pane takes precedence.
  Stack Overview gives the oldest known member fetch time.
  The next fallbacks are the Pulls catalog when in front and the source’s last fetch or
  checkout observation.
  When a GitHub CLI receipt includes measurements, a second line gives the number of
  answered requests, response body size, elapsed time, and provider.
  The measurements describe that read, while Git, inventory, and other work keep their
  own event log spans.
  Older cached data can give its time without a measured receipt.
  `static/refresh-plan.js` holds the one order, and `cli-ui-refresh-plan.tryscript.md`
  shows it for each screen.
  A pull request’s page has no Refresh of its own.
  The freshness row below the navigation appears for fetch progress, source issues, and
  actions tied to a revision.
  The page offers Fetch or Retry only beside a sentence that says what it lacks or what
  failed, so the reader still has a remedy with the navigation pane hidden; the Commits
  tab’s Refresh after its two notices is the same kind of remedy.
- **Keys.** The navigation’s Refresh, and Retry or Fetch on a pull request’s status
  line, are situational and numbered; the status line’s is the page’s one way to ask
  again while the navigation pane, and its numbers, are hidden.
  The navigation’s Refresh comes first in reading order, so it is `1` under every tab,
  and the numbers after it follow from there.
  Other Retries and Reload page are rare and take no key ([The Rules](#the-rules)).

The owner found the Pulls tab’s Reload and a pull request’s Refresh doing the same thing
under two names (2026-11-24); before that a Reload meant three different things.
The owner then asked for one Refresh that refreshes the page and the list together
(2026-11-25), so the page’s own Refresh went, and the same day for it to be an icon at
the top of the navigation, beside the gear, then for it to refresh everything the page
shows under every tab, the parts on screen first; the freshness row’s pressable age went
with that. `test_asking_again_has_one_word_for_each_meaning` in
`tests/test_browser_copy.py` holds the shipped browser code to these words: no “Refresh
the page”, no lowercase “refresh to”, no Reload that does not name the page, and none of
the labels this replaced.
It reads what a reader could see through the reader-message check’s extractor, so a
console line or an error’s own text is not held to it.

### Link Destination Icons

An icon that identifies a link’s destination goes before its label in reading order.
The icon stays on the same line as the adjacent label text and aligns to the surrounding
text’s x-height centerline via `vertical-align: middle` in both chrome sans and KPress
prose (`PT Serif` and sans), with no pixel translates or baseline-sink formulas.
The rest of the link wraps with the surrounding prose.
Inline icons use their glyph’s natural width and a CSS inline-padding thin-space gap
(`--link-icon-gap` in `src/metabrowser/static/styles.css`, never a generated Unicode
space glyph that fonts may lack) beside the label.
Link cards use the navigation row’s icon gap.
A resolved file link, its tooltip, and the file’s navigation row use the same file-type
glyph and theme-aware color.
The icon is hidden from assistive technology, and the link keeps its authored label and
navigation.

The shared link decorator owns both kinds of inline icons.
It groups the icon with the adjacent character and leaves the remaining label in the
normal inline flow. The Chrome link-card test narrows a paragraph until the icon and
first word move together and later words wrap.

#### External GitHub Links

General GitHub, CLI, documentation, gist and API links use the GitHub mark.
Canonical issue and pull-request addresses use a neutral entity icon when their state is
unknown. Matching PR metadata supplies the existing open, closed, draft or merged icon;
the address alone never establishes a state.
The explicit **View on GitHub** action uses the GitHub brand mark even when its
destination is a PR. Other PR references use their entity or state icon.
The link keeps its focus behavior and safe external navigation attributes.

Use the shared `decorateExternalLink` view helper after source-link localization and
sanitization. The link card uses the same destination icon
([Tooltips on Links](#tooltips-on-links)). The decorator adds no metadata request,
remote image or SVG fetch, observer, or document-wide scan.
It uses the existing on-demand SDK view bundle and app-owned icon markup; document
sanitization keeps its allowlist.
Rendered Markdown retains its existing enhancement budget; links beyond the admitted
prefix keep their authored form.

A link whose whole content is images, a badge, or the chip an image the page does not
load becomes ([Images the Page Does Not Load](#images-the-page-does-not-load)), takes no
mark: github.com draws none on one, and the mark wrapped onto a line of its own under a
row of badges. A link with words of its own takes the icon before its content.
`decorateExternalLink` decides this from the link’s content (`holdsImagesOnly`), so
every caller, a trusted render and an untrusted one alike, gets it.

### Images the Page Does Not Load

A document from an untrusted source shows its images from the web over `https`, as
github.com does, with no referrer sent, unless the reader ticks **Block remote images**
in the Metabrowser menu.
Any image the page does not load, one over `http`, one with no address of its own, and
every image from the web with that box ticked, is its alt text in a small chip:
`.mb-image-fallback`, one line of `--ui-small-font-size` in a `--viz-border` box with
`--radius-pill` corners, an image mark before the text
([Icon Catalog](design-system-icons.md#ui-chrome-and-actions)), and the address the
image would have loaded in its tooltip (`data-tip-text`, as every tooltip is).
Inside a link with a card, as every link in rendered text has, that address is in the
link’s card, “Image from” it, and the chip has no tooltip of its own, so the reader sees
one ([Tooltips on Links](#tooltips-on-links)). The chip is the content of the link the
image was in, so a badge keeps its destination, and an image that was in no link is in a
link to the image, in the same chip.
So it is always a [clickable chip](#clickable-and-static-chips), in the link’s ink,
which a document’s lighter hover ink does not reach.
It is a badge’s height, so a row of chips lies on one line as a row of badges does, and
it never wraps its text: one wider than its line is cut with an ellipsis, and the
tooltip has the rest.
`inert_html.py` and `static/inert-html.js` write it, and nothing in a document can give
an element the class.
`tests/test_markdown_badges_chrome.py` measures the row in Chrome.

### Choosing Among Values

A control that offers two or more values, or one value on or off, is one of these.
They differ in shape because they offer different things, and they agree on what each
state looks like.

| Offers | Primitive | ARIA and keyboard | Used by |
| --- | --- | --- | --- |
| One of a few labelled values | `.chip-group[data-select="one"][data-layout="joined"]` | `radiogroup` of `radio` with `aria-checked`; one tab stop, arrow keys select | Split / Unified, Diff / Excerpt / Full, Rendered / Source, Files / Bytes, Branches / Tags, and for a checkout Branches / Remotes / Tags |
| Any of a set of labelled values | `.chip-group[data-select="many"]` | `group` of buttons with `aria-pressed`; each a tab stop | An agent log’s event types |
| One of a few values in a menu, where the glyph is the label | `.menu-chooser` of `.menu-seg` | `group` of `menuitemradio` with `aria-checked`; each a tab stop | Theme and reading font |
| One of a long list | A named trigger over a `.menu` | `aria-haspopup`, `aria-expanded`; the panel’s pattern within | Filter dropdowns and the Files revision chooser for mirrors and checkouts |
| A boolean whose polarity has to be legible | `.filter-check` | A real checkbox | Show ignored |
| A boolean with no room for a word | `.icon-btn[aria-pressed]` | A button with an accessible action name | The filter drawer |
| A boolean in the Metabrowser menu | `.menu-row` holding a real checkbox, `.menu-check` | A real checkbox, its label the row’s | Block remote images |

The chip group and the menu segment are two forms of one exclusive choice, because a
word and a glyph need different boxes.
A chip sizes to its word at `--chip-height` and sits in a row of chrome.
A segment holds one glyph, carries the weight of a word, and shares a menu’s whole width
at a target large enough to hit in a popup.

| State | Text and fill | Also |
| --- | --- | --- |
| Rest | `--muted`, no fill | Constant `--weight-medium` on `.chip`; neutral `--viz-border` frame and `--viz-border-subtle` dividers; budgeted `--chip-check-size` check slot at `opacity: 0` on selection chips |
| Hover | `--text` on `--hover-bg` | Borders, dividers, and weight unchanged |
| Selected | `--link` on `--highlight-bg` | Borders and interior dividers stay neutral (`--viz-border` / `--viz-border-subtle`); weight stays `--weight-medium` (zero width or letter-spacing shift); selection chips reveal the budgeted `::before` check mark at `opacity: 1` unless `showCheck: false` (`data-check="off"`) |
| Keyboard focus | Unchanged | A 2px `--link` ring, inset 2px |

Build a chip group with `metabrowser.filterControls.groupHtml` and `bind`, including
outside a filter bar: an exclusive choice is the same control whatever it chooses.
Use `metabrowser.filterControls.menuGroupHtml` (a `.chip-menu` over a `.menu` of
`menuitemradio` items) for sort and filter dropdowns rather than raw native `<select>`
elements, whose chevron geometry and control height diverge from the shell’s chrome
across platforms. A consumer may repaint the group from its state on every change, and
`bind` puts focus back on the chosen chip, so the arrow keys keep working.
The [diff toolbar](project/architecture/arch-plugin-diff-interface.md#diff-toolbar) uses
joined choices for the whole comparison.
An eligible file uses **Rendered** | **Source** in its own header.
Where only Source can be shown, Rendered stays dimmed and `aria-disabled`. Its tooltip
and accessible name say why.

`test_a_toggle_cannot_fork_the_family` fails when a stylesheet or a source states a
toggle’s ARIA outside this family,
`test_exclusive_choices_share_one_answer_to_each_state` holds the table above, and
`test_selection_chips_keep_neutral_borders_constant_weight_and_owned_check_marks` holds
the neutral-border, constant-weight, and check-mark ownership invariants across the core
and plugin stylesheets.

### Links Have a Base Color

A link is `--link`, and the shell says so once: `:where(a:any-link)` in
`static/styles.css` sets `color: var(--link)`. Without it a link no rule colors falls
through to the user agent’s blue, and its purple once visited, so a new view that forgot
would read as a different app.
The selector has zero specificity, so every context’s own color, hover, and ring wins
without a fight, and `:any-link` covers a visited link as well as a fresh one.
It sets the color and nothing else, deliberately: a context that keeps the user agent’s
underline at rest (rendered Markdown, Help, an event’s details) is unchanged, and no
ring is drawn that a context did not choose.

A context that wants the link’s full treatment says so itself, as the
[Link row](project/architecture/arch-plugin-github-interface.md#chrome) of a pull
request’s page does: `--link` and no underline at rest, an underline on hover, and the
[focus ring](#focus-ring) with its outset offset, since a bare inline link’s box is its
text. A link whose content is a chip is never underlined, whatever its context says
([Clickable and Static Chips](#clickable-and-static-chips)). A link that sets its own
ink, a Pulls row’s title, sets it on the link itself.
A new context does not add a rule of its own that only colors its anchors `--link`: the
base already does. `test_a_link_no_rule_colors_is_the_link_color` holds the base and
holds the three patches it replaced gone (older GitHub plugin rules that also set other
properties remain), and `tests/dom/agents-views-chrome.mjs` reads in Chrome that a bare
`<a href>` in a plugin view computes to `--link`, in both themes.

### Focus Ring

Every control’s keyboard focus is one ring, from four tokens in `static/styles.css`:
`--focus-ring-width`, `--focus-ring-color`, `--focus-ring-offset`, and
`--focus-ring-offset-outset`. A `:focus-visible` rule sets
`outline: var(--focus-ring-width) solid var(--focus-ring-color)` and
`outline-offset: var(--focus-ring-offset)`, which draws the ring inside the control’s
box, so no ancestor’s `overflow: hidden` clips it.
The outset offset is for a bare inline text link or a check, whose box is its text and
has no room for a ring; `_FOCUS_RING_OUTSET` in `tests/test_design_vocabulary.py` names
the controls that take it.
`test_every_focus_ring_is_the_one_ring` fails a stylesheet, a plugin’s included, that
writes a literal ring.

A button or `summary` that no rule rings draws the same ring:
`:where(button:focus-visible, summary:focus-visible)` in `static/styles.css` states it
at zero specificity, as [the link base](#links-have-a-base-color) states a link’s color,
so a family’s own rule wins and a control that sets no ring draws this one, not the user
agent’s outline in the platform’s accent color outside its box.
A diff file bar’s label drew the user agent’s until 2026-11-24. Links are not included:
a link’s ring is its context’s. `test_a_control_no_rule_rings_takes_the_one_ring` holds
the base.

Any rule that rings a control wins over the base, and that includes KPress’s document
sheet, which rings a `summary` inside `article.kpress` with a wider ring outside the
box. A `summary` the app draws inside a KPress article therefore states the one ring
itself. A rendered diff’s run of unchanged blocks draws the diff’s fold bar there, a
`button`, which KPress does not ring, so it keeps the base’s;
`tests/test_diff_markdown_fold_chrome.py` reads that ring with KPress’s sheets loaded.

### Text Fields

A typed or chosen value that is not a button carries `.field`: its border, recessed
`--bg` fill, ink, padding, hover border, and focus ring are stated once in
`static/styles.css`, and a use site sets only its layout, such as its width, text
alignment, or block padding.
The source ref selector’s filter, the font-set picker, and the line-length number carry
it in markup. `test_text_fields_carry_the_field_primitive` fails a field that restates
what `.field` owns.

### Chip Sizes

| Use | Height token | Components |
| --- | --- | --- |
| Compact inline labels, tags, and references | `--compact-chip-height`, including any border | Compact branch chips and tags (`.git-ref` in the Files-tab branch chooser trigger, commit history, `/pulls` overview wide rows, Repo Overview, ref-chooser menus, and dense tables), compact GitHub labels (`.github-pull-label-compact` in `/pulls` and `/issues` wide rows), `Required`, repository topics, ref chooser tags such as “checked out”, `.file-header-badge-compact`, and links to referenced table rows |
| Standard branch and tag chips | `--badge-height` | Prominent branch chips (`.git-ref-standard`, `--nav-font-size`) in detail page headers (pull-request, stack, and commit headers) |
| Standard status badges and GitHub labels | `--badge-height` | `.file-header-badge`, pull-request and issue state, readiness, review, check, requirement, stack tally, GitHub labels (`.github-pull-label` on detail headers and timelines), and the pull-request stack trigger |
| Toolbar and filter controls | `--chip-height` | Navigation filters (`.chip`), segmented chips, `View on GitHub` (`.counterpart-group`), removable table filters (`.table-chip`), and `.table-live-pill` |

Compact chips share `--compact-chip-padding-inline`, and standard inverse branch chips
share the trimmer `--tag-padding-inline`. Static bordered tags (`.github-pull-label`,
`.github-pull-required`, `.view-header-topic`, and `.source-ref-selector-badge`) use
square corners (`--radius-chrome`), clickable button-like badges and image chips take
full pills (`--radius-pill`), and `.git-ref` keeps `--radius-tag`
([Clickable and Static Chips](#clickable-and-static-chips)). A bordered chip fits its
line inside the shared height.
For GitHub labels, standard header and timeline labels share `.file-header-badge`’s
`--badge-height`, `--badge-padding-inline`, and `--weight-bold` with GitHub’s filled
color ground, while dense overview wide rows opt into `.github-pull-label-compact`
(`--compact-chip-height`). Center chip and badge labels on the capital band with
`text-box: var(--text-box-trim)` and `align-content: center` on block containers (or on
the text child of a flex chip such as `.git-ref-label` and `.table-chip-label`), which
balances capitals, digits, slashes, and ascenders visually inside compact and standard
pills and aligns inline badge glyphs (`--inline-icon-cap-align`) onto the exact same
horizontal centerline.
Keep the line height equal to the space inside the border for engines without `text-box`
support, and gate `overflow: hidden` descender padding inside
`@supports (text-box: trim-both cap alphabetic)`.

The tag notch has extra leading room.
A ref chip shows its full name in a tooltip whenever its label is compacted or cut off
horizontally.
In space-tight contexts—currently only Commits tab navigation rows—long ref
labels use the corpus-aware compactor `mb.compactRefLabels`
(`DEFAULT_COMPACT_REF_MAX_CHARS`, `DEFAULT_COMPACT_REF_MIN_PREFIX`, and
`DEFAULT_COMPACT_REF_MIN_SUFFIX` in `static/plugin-sdk-views.js`), passing the compacted
text as `displayLabel` while keeping the full name in `data-tip-text`, interactive
`aria-label` / non-button `.sr-only` text, and the action menu
([Compact Labels in Tight Spaces](project/architecture/arch-interface-git-history.md#compact-labels-in-tight-spaces));
every other surface displays full-length ref names.

A status chip beside running text shares the text’s alphabetic baseline
([Row Text Shares a Baseline](#row-text-shares-a-baseline)). Its own size and the
centering of its label inside its box stay the same.

### Badges

A status or file-type badge takes its fill and ink from a `--badge-<tone>-bg` and
`--badge-<tone>-text` pair, themed for both themes and held to 4.5:1 by
`test_status_and_badge_inks_read_in_both_themes`; a failure and a front-matter error are
one tone, `--badge-failed-*`. Badges center their labels on the capital band with
`text-box: var(--text-box-trim)` and `align-content: center`, and any leading badge
glyph (`.github-pull-badge-glyph`) aligns to the same centerline via
`--inline-icon-cap-align`. Ref chooser tags use the outlined form in the row’s muted
ink, at the shared [compact chip size](#chip-sizes).
A badge is static, except where it is a link’s content, as a pull request’s readiness is
([Clickable and Static Chips](#clickable-and-static-chips)).

### Clickable and Static Chips

**A chip says whether it is clickable, and the pointer’s answer is a ground, never an
underline.** GitHub’s Primer draws it the same way: an interactive token changes its
ground under the pointer, and a label or a state label shows nothing.

- **A clickable chip** is a control itself, a link or button whose whole visible content
  is the chip, or a chip a control is laid over.
  It shows the pointer, paints a ground of its own under the pointer, draws the
  [one focus ring](#focus-ring), and is never underlined, at rest, under the pointer, or
  focused.
- **A static chip** shows nothing under the pointer: the same ground, no pointer, and no
  underline. A tooltip that explains it is fine, and the cursor stays the page’s.
- **A selected chip** keeps its selected look under the pointer, and **a disabled chip**
  (`aria-disabled`) is static.
- **A chip that is a part of a larger control**, a badge in a log’s row or a ref chip in
  the revision chooser’s row, is the row’s: the row answers the pointer, and nothing
  underlines the chip.

The rule is one block of `static/styles.css`, “Clickable and static chips”, which names
the shell’s chip atoms once, in the list its rules share, and applies them by markup: a
chip that is a link or a button, or the child of one, is clickable, and every other chip
is static by having no rule.

- **Semantic corner radius.** Static status badges, non-clickable pull-request labels,
  `Required`, repository topics, and ref-chooser tags stay square (`--radius-chrome`).
  Labelled text buttons (`.btn`) take `--radius-button` (capped at half a single-line
  `.btn`’s height via `min(var(--radius-pill), …)` on `:root` so single-line buttons
  stay full pills while multi-line wrapped buttons never clip text across curved
  corners, decoupled from static chrome and tunable in one place).
  Clickable button-like badges (such as the pull-request Checks readiness link), the
  pull-request stack trigger, clickable table refs, image fallback chips, filter pills,
  and pill action groups take `--radius-pill`. Branch/ref chips (`.git-ref`) are an
  explicit exception and keep `--radius-tag` everywhere for distinct ref identity.
- **The hover ground is one layer over the whole chip**, `--chip-hover-overlay`, which
  darkens a chip’s fill and its ink together in the light theme and lightens both in the
  dark. So it works over any fill, a status tint, a label’s color, every ref chip’s solid
  inverse fill, or none, with no token for each, and the ink keeps its contrast: laid
  under the ink, the lowest clickable ink fell under 4.5:1 in the light theme.
  Its alpha takes `--hover-bg`’s step over `--bg`, and the figures are beside the token.
- **No context’s link rule reaches a chip.** A link or button that holds a chip is never
  underlined, by an important rule for that one property: the readiness badge’s link
  took the pull request header’s underline on hover, and an image’s chip a document’s.
- **The ring is the chip’s** where a control’s content is a chip, since an inline link’s
  own box is its line’s, not the chip’s.

| Family | Class | Clickable | Static |
| --- | --- | --- | --- |
| Filter chip | `.chip`, in `.chip-group`, `.chip-toggle`, and `.chip-menu-trigger` ([Filter Controls](#filter-controls)) | Always: its family answers the pointer with `--hover-bg` ([Choosing Among Values](#choosing-among-values)) | Its count, `.chip-badge`, is a part of it |
| Ref chip | `.git-ref`, from `mb.refChip` ([Branch Chips](project/architecture/arch-interface-git-history.md#branch-chips)) | As the button that opens its menu (`.git-ref-action`), or under the menu button a history row lays over it (`.git-ref-menu-hit`), which lays the ground | In a commit’s tooltip; in the revision chooser’s row, a part of the row |
| Badge | `.file-header-badge` and its tones ([Badges](#badges)) | As a link’s content: a pull request’s readiness in its header, a link to the Checks tab | A state, a review, a check, a requirement, the Merge status verdict, a stack’s tally, a file header’s, and a session’s |
| Image chip | `.mb-image-fallback` ([Images the Page Does Not Load](#images-the-page-does-not-load)) | Always: it is a link’s content, in a link’s ink that the document’s hover does not change | Never |
| Label | `.github-pull-label` ([Label Colors](project/architecture/arch-plugin-github-interface.md#label-colors)) | Never | Its description is its tooltip |
| Compact tag | `.source-ref-selector-badge`, `.github-pull-required` | Never | “checked out”, “default”, “Required” |
| Table reference | `.table-ref`, a link to the referenced row | Always: the table plugin’s rule lays the same token, under its text ink | Never |
| Table filter | `.table-chip` | Its remove control, `.table-chip-remove`, is a control of its own | The chip |
| Key hint | `.kbd-badge` ([Badge Targets and the Shift Reveal](#badge-targets-and-the-shift-reveal)) | Never | It takes no pointer |

`tests/test_chip_affordance_chrome.py` holds the rule in Chrome, in both themes, on the
surfaces that draw chips: a pull request’s header, Checks, and Changes, the Pulls tab, a
stack’s page, the Files tab, the revision chooser, the Commits tab, a commit’s page, a
table, a filtered table, a document’s image chips, and a compressed file’s header.
It finds every chip by its shape, not its class, and what control it is by what the
pointer reaches at its middle, so a new chip is held without being named; it reads each
ground from the page’s pixels, and each ink’s contrast on the ground under the pointer.
`test_a_clickable_chips_hover_keeps_its_inks_contrast` in
`tests/test_design_vocabulary.py` holds the inks of every chip that can be clickable to
4.5:1 under the token in both themes, and
`test_the_clickable_chip_rules_name_one_list_of_atoms` that every rule of the block
names the same atoms.

### Status Text Inks

A status color set as text takes a themed ink, `--status-success-text`,
`--status-warning-text`, or `--status-error-text`, defined in both themes against `--bg`
and `--hover-bg`, each at 4.5:1 or better
(`test_status_and_badge_inks_read_in_both_themes`). The unsuffixed `--status-*` tokens
are fills for dots, bars, tints, and borders and do not read as text in both themes;
`test_no_stylesheet_sets_text_in_a_status_fill` rejects one set as `color`.
`--diff-add-row-bg` and `--diff-del-row-bg` are the tints behind an added or removed
line.

A tally tree colors a leaf’s count by its label: `success` in the success ink, `failed`,
`error`, `critical`, and `kill` in the error ink (`critical` also bold), and `high` and
`elevated` in the warning ink.
Severities that share an ink are told apart by their label, not by color (`TALLY_COLORS`
in `static/charts.js`).

### Empty and Failed Loads in the Navigation Column

An empty list, `.recent-empty` or `.git-panel-empty`, is one look in every tab: the
column’s inset, left-aligned, muted.
A load that failed is not empty: it adds `.nav-error`, in the error text ink, as the
lazy-folder, history, and ref-selector failures are.
The warning ink (`--status-warning-text`) is for a degraded or partial result, and for a
merge conflict, Primer’s severe warning
([Pull Request Status Vocabulary](project/architecture/arch-plugin-github-interface.md#pull-request-status-vocabulary)).
A failure says what could not be done in a sentence with a period; the HTTP status is
for the console or a tooltip, never the visible text.

## Rows and Disclosures

A row is one activation target at one height, and a disclosure says what it holds and
travels the same way wherever it is.

### Navigation Tree Folders

A folder row is one activation target, including its chevron, name, and metadata.
Activating it selects the folder, opens its default **Overview** view, and toggles its
immediate children. Activating an already open folder collapses its children without
clearing the folder selection or replacing Overview.

The chevron is a state indicator within that target, not a second action with separate
navigation semantics.
Its direction and the child container’s visibility derive from the same expanded state
so they cannot drift.
Shift-activation applies the same open or close direction recursively, while still
selecting the folder and opening Overview.

Every nonempty folder controls one adjacent `.tree-children[role="group"]` element.
Server-rendered rows, live inventory inserts, and restored rows use the same child-group
markup contract: the row’s `expanded` or `collapsed` class, `aria-expanded`, and the
group’s `tree-children-collapsed` class always agree.
An inline display rule must not hide the group because it would outlive later class and
ARIA updates. `test_live_folder_insert_uses_the_canonical_collapsed_group_contract`
enforces the shared renderer path, and the headed Git revision scenario opens a folder
that arrived while the Files panel was inactive.

### Container Rows

A file whose kind declares the container capability keeps its file identity (icon, name,
size, selection) and additionally leads with the tree’s disclosure chevron in the same
slot a folder uses, `--tree-icon-slot` ([One Glyph Size](#one-glyph-size)), so names
stay aligned at every indent.
Its children are ordinary rows carrying a one-letter change badge in place of the file
icon. Clicking is one gesture, as on a folder row: it opens the file *and* toggles its
children. The keyboard splits them the same way, and every disclosure affordance in the
tree (ARIA state, arrow keys, filtering) asks whether a row owns a child group, never
what kind of row it is.
See
[navigation containers](project/architecture/arch-plugin-system.md#navigation-containers).

### A Click on the Toggle’s Line Toggles

**A click on a line that carries a disclosure toggle toggles it; a click on a larger
element that holds that line, and a toggle with it, does not.** This is the one rule for
every row with a disclosure toggle, and it is why a folder’s row and a Pulls item behave
differently under one design.

- **A folder’s row is one line, and the chevron is on it**, so a click anywhere on the
  row toggles its children ([Navigation Tree Folders](#navigation-tree-folders)), as a
  container file’s row does ([Container Rows](#container-rows)).
- **A pull request in the Pulls tab is one item, its link**, and its toggle is on its
  last line: the lines the pull request changes and the chevron after them, the summary
  the chevron expands
  ([Diff Summary](project/architecture/arch-plugin-diff-interface.md#diff-summary)). A
  click on the lines or the chevron opens or closes the changed files and opens no page.
  A click anywhere else on the item, the title, the place, the number, the author, the
  age, or the last line past the chevron, selects and opens the pull request and expands
  nothing, because those parts belong to the item, not to the toggle
  ([The Pulls Tab](project/architecture/arch-plugin-github-interface.md#the-pulls-tab)).

The keyboard sees the item, not its lines: an item is one stop and one selection, and
its keys are a folder’s ([Navigational Row Collections](#navigational-row-collections)).
Space on the item toggles, as a press on its toggle’s line does, and no line inside the
item takes focus of its own.

The item shows that it holds a narrower target.
The whole item takes one `--hover-bg` ground under the pointer, as a Files row does, and
while the pointer is on the toggle the chevron also stands on a `--border` plate in
`--text` ink, as an icon button’s glyph does on a plain ground.
The plate covers the chevron’s slot alone, so the toggle’s inks keep the grounds their
contrast is held on.
For assistive technology the toggle is the item’s, as it is for the keyboard.
Where the line is the item, as a folder’s row is, the line carries `aria-expanded`.
Where the item is a tree’s item holding the line, as a Pulls item is, its stop carries
`aria-expanded` and owns what it opens, and the toggle’s line is hidden (`aria-hidden`):
a tree’s item may own only items and groups, so a button inside it would make the tree
invalid. The line’s words, hidden too, describe the item’s stop (`aria-describedby`).

`tests/dom/github-pulls-row-lines-session.js` pins the rule for the Pulls item: a press
on the chevron or the lines flips exactly that item and opens no page, though they are
in the item’s link, a modified or middle press on them flips nothing and opens no tab, a
press on any other part opens the pull request and changes no expansion, and only Space,
Right, and Left change it from the keyboard, each on the item with focus.
`tests/dom/github-pulls-row-lines-chrome.mjs` measures the two hovers and the real
presses in Chrome, and reads the line’s place in Chrome’s accessibility tree.

### Section Disclosure Headers

Use the section-disclosure primitive when a labelled section may hide its body without
changing the selected file, folder, or top-level view.
Folder Overview panels use a button inside their visible `h2`; rendered-document
metadata keeps native `details` and `summary` semantics.
Both forms place the same gray Lucide chevron immediately after the title with
`--section-disclosure-chevron-gap`. Row-like triggers lead with the registry’s
`toggle-chevron` glyph instead (see One Chevron, One Row Contract below); the primitive
itself has no leading form.
The mark uses `--section-disclosure-chevron-size` in `em`, so it remains proportional to
the unchanged local heading typography at every type tier.
It points right when collapsed and rotates down when expanded.

The title and chevron form one focusable target.
A button trigger declares `type="button"`, `aria-expanded`, and `aria-controls`; its
section uses `aria-labelledby` to preserve the visible heading as the accessible name.
Collapsing an already mounted section hides its body without remounting or disposing its
renderer. Overview panels start expanded on each mount.
Markdown Frontmatter starts open in Values.
Its tab bar sits close to the heading and leaves the same space before the content in
Values, Tree, and Source.
The bar uses the same divider as the Values table rows.
Tree and Source fit short front matter to its content.
Their panes scroll vertically when the content exceeds
`--structured-excerpt-visible-lines` in `src/metabrowser/static/styles.css`. Tree opens
the document root and budgets initial nested expansion so fields can be scanned at a
glance. Tree rows fit the pane width.
Source preserves the original line breaks and scrolls long lines within its pane.
The scroll pane takes keyboard focus and uses the shared inset focus ring.

Diagnostics starts collapsed and uses the same field and value table styling as
Frontmatter. These defaults are not saved as user preferences.

This pattern does not replace the navigation-tree disclosure.
The tree keeps its leading chevron because that mark communicates hierarchy and shares
one activation target with folder navigation.

### One Chevron, One Row Contract

Every disclosure chevron in the product is the same Lucide mark: the registry’s leading
glyph on row-like targets (tree folders, a Pulls stack’s row, tally tree, diff file
bars) and the section-disclosure mask after heading-like titles, both in `--muted`,
pointing right when closed and rotating to point down when open.
A toggle that expands a diff summary is the one row-like target whose chevron comes
after its words: the Diff summary’s header, and a Pulls row’s lines
([Diff Summary](project/architecture/arch-plugin-diff-interface.md#diff-summary)); the
stack page’s members toggle, “**2** Pulls”, is the shell’s summary toggle,
`.summary-toggle`, as the Diff summary’s header it sits above is, one rule for both
([The Stack Page](project/architecture/arch-plugin-github-interface.md#the-stack-page)).
A [fold expander](#fold-expanders) takes no chevron: it sets withheld content back in
place rather than opening a row’s children, so it draws its own pair of glyphs.
Row-like activation targets share `--ui-row-height` and `--hover-bg`. A page header
gives its summary toggles `--page-header-row-height` through `--summary-toggle-height`,
so their controls fill the metadata row as their children open below.
These agreements are enforced by `tests/test_design_vocabulary.py`, which fails when a
surface forks the glyph, the row height, or the hover token, or puts the chevron on a
fold.

### Row Text Shares a Baseline

A row that sets text at two sizes on one line aligns that text on its baseline and
centers only its boxes.
Centering line boxes of two sizes leaves their baselines a fraction of a pixel apart,
because ascent grows with font size.
That fraction rounds differently at each zoom and pixel ratio, so the row looks
unsettled rather than consistently offset.

| Row | Text on the shared baseline | Boxes that stay centered |
| --- | --- | --- |
| File tree row, in Files and Recent | Name, age, size, and a container child’s change letter | Icon, chevron, activity spinner, loading skeletons |
| Git history row | Subject and age | Graph gutter, ref chips, author icon |
| Diff file bar | Change letter and path; change stats and notes, inside their box | Chevron, copy button, the box of change stats and notes, a Markdown, YAML, or JSON file’s **Rendered** \| **Source** chooser and its spinner, View file or View on branch control |

The row keeps `align-items: center`, and each text child opts in with
`align-self: baseline`. A box aligned to the baseline would sit its bottom edge on the
baseline, so no opt-in selector may match one.
Where a text slot can hold a box instead (a loading skeleton, or an age the activity
spinner replaces), the opt-in selector excludes it with `:not()` rather than a later
rule overriding it, so neither rule order nor specificity decides where a box sits.

Baseline alignment places the text group at the top of the row’s content box.
Inside a file tree row (`.tree-item`), `@supports (text-box: trim-both cap alphabetic)`
trims `.tree-item-name` and `.tree-item-size` with `var(--text-box-trim)` and pads
`.tree-item-name` symmetrically inside `--ui-row-height` so the baseline-aligned text
group’s capital centerline coincides with `.tree-toggle` chevrons and `.tree-item-icon`
glyphs across both font sets while keeping descenders unclipped under
`overflow: hidden`. `.tree-container-badge` trims its uppercase letter via
`var(--text-box-trim)` on the same shared baseline.

A chip has a text baseline too.
A centered flex or grid row that puts chip labels beside text uses `.inline-text-row` in
`static/styles.css`: its children share that baseline, while `.inline-text-box` leaves a
sizing strut or an independent menu control centered.
In a `.page-header-line`, `.inline-text-anchor` centers the text group’s body line with
equal block margins in the shared envelope.
Only the anchor takes these margins, so a badge enlarged by a minimum-font preference
still fits the envelope.
The pull request and stack ages and a guided review’s chip beside its step label use
this rule. Inline prose already shares a baseline, and Checks and requirement rows use
baseline flex or grid alignment.
Standalone chips keep their own optical centering (`--text-box-trim`).

**Leading icons and disclosures align to the first line on multiline rows.** When a
leading icon or disclosure chevron applies to a multi-row or wrapping item
(`.mb-object-row--wide-row`, `.mb-object-row--nav-row`, `.github-pull-title`), the
leading slot occupies row 1 only (`"lead title trail"` / `". meta trail"`) and centers
within the first line (`align-self: start; min-height: 1lh;`), never vertically centered
across multiple lines.
`tests/dom/github-pull-header-chrome.mjs` and
`tests/dom/github-stack-page-layout-chrome.mjs` put zero-height inline markers beside
the actual label and adjacent text to measure their baselines, including the Merged
state, stack tallies, guide steps, and Checks rows in both themes at wide and narrow
widths. The existing page-header checks hold the row envelope and gaps.

A header badge whose label changes in place sits in a slot as wide as its widest label
from first paint, so the change moves nothing after it: a one-column grid of the badge,
then a sizer of each label at no height, outside the badge so its trim still centers the
capitals. A run’s status badge is one, for Running, Live, Done, Failed, and Run ended,
and a pull request’s state badge is another; `tests/dom/github-pull-header-chrome.mjs`
checks both in Chrome.

The diff file bar’s change stats and notes, and its View file or View on branch control,
are boxes after the copy control, not text inside the toggle, so each is set at the
path’s own size and line height: text of one size and one line height centers onto one
baseline. The bar’s two groups
([Diff File Bar](project/architecture/arch-plugin-diff-interface.md#diff-file-bar)) are
centered rows of boxes too, and each, and the control between them, is centered in the
bar, so the toggle, the control, and the chooser share the bar’s center.

Two rows are deliberately not in the table.
A [view header](#view-headers)’s eyebrow sets its text at one size and centers it.
Its heading row sets the title and the metadata line after it at two sizes, and puts the
line on the title’s baseline by setting both as one run of inline text rather than by
these rules: aligned as a flex item, an item holding only a pending skeleton would sit
the skeleton’s bottom edge on the baseline (only `.view-header-heading` uses
`align-items: first baseline` to anchor the leading `.view-header-icon`’s strut to line
1’s baseline). The title’s View on GitHub button holds a mark and no text, so it aligns
to the title’s x-height centerline via `vertical-align: middle`, in a view header’s and
a commit’s title, and via a title-font strut inside `.github-pull-title-row` beside a
pull request’s, stack’s, or issue’s number, sharing one horizontal axis with the leading
title icon. The Git commit summary’s metadata line sets a monospace revision beside sans
text, and aligning the two faces on one baseline would grow the line, so it stays
centered; that was measured before a revision took its line’s size, and has not been
measured again.
[Design Rule Measurements](../explorations/performance-loop/design-rule-measurements.md#row-baselines)
has the offsets behind these decisions.
A [Pulls](project/architecture/arch-plugin-github-interface.md#the-pulls-tab) row left
the table when its title took multiple lines: Row 1 (`.github-pulls-heading`) places the
state icon, wrapping title, and upper-right readiness + `#N` in a 3-column grid aligned
to line 1, and Row 2 (`.github-pulls-tail`) centers `[Avatar] [Age] ([💬 N])` on the left
with lower-right `[+N −M ▾]` on one line height directly below `#N`.
`tests/dom/github-pulls-row-lines-chrome.mjs` holds Row 2 still as the lines arrive and
keeps it inside the row down to the 180 px minimum nav pane width.

`test_row_text_shares_one_baseline` in `tests/test_design_vocabulary.py` checks this
table against the stylesheets: every text slot opts in, and no rule that aligns to the
baseline matches a box, including a text slot in its box state.

### Fold Expanders

A run of content withheld until asked for, such as a long stretch of changed lines in a
diff, sits behind a full-width control at `--ui-row-height`, in `--highlight-bg`,
hovering with `--hover-bg`. The label states the count it holds
(`86 more changed lines`) and becomes the inverse when open (`Hide 86 lines`), because a
control that hides its size is a control the reader cannot judge.
A fold inside another disclosure stops its click, so expanding a fold never collapses
its container. It is one primitive, `.fold-expander` in `static/styles.css`, on a button
or a native `summary`. `test_section_headings_and_fold_expanders_are_primitives` holds
it.

The control leads with the **expand/contract pair** that KPress’s table of contents
draws for its expand-all button, not the registry’s chevron:

| State | Glyph | Says |
| --- | --- | --- |
| Closed | Lucide `chevrons-up-down` | Expand: the withheld content opens here |
| Open | Lucide `chevrons-down-up` | Contract: the content folds back into this bar |

A chevron says a row holds children, and it turns as they open.
A fold holds no children: what it withholds is the run’s own content, cut from its
middle and set back in place, so opening it opens no level of a tree.
The pair is the mark for expanding and contracting in place, the one a rendered
document’s table of contents already draws for its expand-all control.

The primitive draws the glyph, as a mask on `.fold-expander::before`, from the control’s
own state: a button’s `aria-expanded` or a native summary’s `details[open]`. A fold’s
markup holds only its words, so every fold, current or new, draws the pair without
asking for it, and none can carry a chevron.
The glyph is the chevron’s size, `--toggle-chevron-size`, and weight, in the place a
chevron would take, muted at rest and in `--text` under the pointer or the focus ring,
in both themes, and in `CanvasText` in forced colors, which would otherwise mask it out
on the bar’s `Canvas`. It swaps at once when the fold opens; only the group the fold
opens travels ([Disclosure Motion](#disclosure-motion)).
`test_a_fold_expander_draws_the_pair_not_the_chevron` in
`tests/test_design_vocabulary.py` holds the primitive, its two states, and that no fold
builds or turns a chevron;
[the icon catalog](design-system-icons.md#ui-chrome-and-actions) holds the drawings to
KPress’s.

Every fold of a diff is one **fold bar**, made by one factory, `foldExpander` in the
diff plugin’s `diff-fold.js`: a code file’s long run of changed lines
(`86 more changed lines`), the unchanged lines between a code file’s hunks
(`63 unchanged lines`), and a rendered Markdown file’s run of unchanged blocks
(`6 unchanged blocks`) draw the same bar, open and close alike, and differ only in what
the group they open holds.
Opening a Markdown fold sets the blocks it holds exactly as the unchanged blocks around
them. A new kind of fold in a diff calls the factory rather than drawing a bar of its
own. `tests/test_diff_markdown_fold_chrome.py` holds in Chrome that the two bars compute
alike at rest and under the pointer, and that a fold bar and a native summary’s fold
draw the pair in each state and theme, muted at rest and in the text’s ink under the
pointer and the focus ring, and in `CanvasText` with forced colors emulated;
`tests/test_diff_hunk_gap_chrome.py` holds that a gap’s bar draws the pair and computes
as a changed run’s does under the keyboard’s ring too, that its separator ends in an
ellipsis at a narrow width while its label stays whole, and that a gap opening above the
pane leaves the reader’s row where it is at every frame.

A hunk’s `@@` separator is such a bar where the diff can read the file’s lines, which a
comparison can and a patch file cannot.
The bar stands where the separator stood and keeps it after its label, muted as before
(`63 unchanged lines @@ -76,7 +77,7 @@ def main():`), so the hunk’s ranges and heading
still say where it is.
Below the last hunk a bar with no separator reads `Rest of the file` until the diff
knows where the file ends.
One open shows at most `DIFF_GAP_LINES` (settings.py) of a gap, or of very long lines
what one answer holds (`DIFF_LINE_ANSWER_MAX_BYTES`, settings.py), the ones nearest its
hunk, and a bar of the same kind stands for the rest at the far end of the group; the
open bar counts every line it shows, its steps’ among them (`Hide 50 lines`).
`Rest of the file` below a hunk that turns out to end the file goes when pressed, and
the keyboard goes on from the file’s bar.
While its lines load the bar is `aria-busy` beside the app’s delayed spinner; a load
that fails closes it with `Could not load 38 unchanged lines. Retry`, and a press asks
again. A file whose lines the comparison declines draws its plain separators under one
warning, `The unchanged lines of this file cannot be shown.`
`tests/golden/cli-ui-diff-hunk-gap.tryscript.md` pins each state.

### Disclosure Motion

The body and its own chevron use `--transition-disclosure` from `static/styles.css`. It
follows `--transition-fast` and shortens when the reader prefers reduced motion.
Fold glyphs swap with the control’s state.
A nested disclosure owns its own glyph.

- For retained content, use `.disclosure-slide` with one `.disclosure-slide-content`
  child. Its grid track grows to the content’s height.
  Keep spacing inside the clipped child so it can shrink to zero.
  The closing region becomes `inert` immediately and gives focus back to its trigger
  when necessary.
- Managed native `details` with one content child use `.disclosure-native`. The browser
  owns the open state, keyboard activation, and summary.
  A retained body can travel on `::details-content` where that pseudo-element is
  available. A lazy excerpt animates its managed child, so the renderer can observe
  completion and release the mounted view.
- Existing tree groups, diff folds, and other height-based bodies scope
  `interpolate-size: allow-keywords` to the body and travel between `auto` and `0`. An
  engine without intrinsic height interpolation swaps those bodies in place.
- Structured Values keeps real table rows and clips the contents of their cells during
  travel. Larger branches update in place at once and their chevron keeps the same
  motion. The limit and measurement are beside the Values renderer.
  Flat and windowed trees place their rows immediately and animate the toggled chevron.
- File-type families inside Overview Details also clip the cells of a native table.
  Their measured limit is `FAMILY_MOTION_MAX_ROWS` in the folder distribution renderer.

Structured keys use the regular text color and weight in Tree and Values.
A Values branch has an abbreviated preview while collapsed.
Its expanded row shows the count and chevron.
The row text is available directly without a duplicate tooltip.

The control updates `aria-expanded` when it changes state.
A closing row or body can stay mounted as inert paint until its transition finishes.
Cleanup runs immediately if the transition does not start, and reversal or disposal
clears obsolete paint.
Use `tests/test_design_vocabulary.py` for the shared timing checks and the Chrome
sessions for the position of content during travel.

Only a toggle the reader asked for travels.
When navigation reveals a path, as a link, Back, or Quick Search does, the tree opens
the folders on the way with `.tree-children-instant`, which lands them in place, because
an animated deep reveal moves the rows below it with no input
([measured](../explorations/performance-loop/design-rule-measurements.md#disclosure-motion)).
The reader’s next toggle of that folder travels again.
Such a reveal is the reader’s own doing, so it then scrolls the new selection into view
in the same frame, unless a folder above the row is still travelling, one the reader has
just opened or a landing’s: then the scroll waits for that travel to end.
A landing within the inline’s bounds needs no reveal: the server inlines the folders of
the address’s path, open, and the tree’s first paint selects and shows its row, so
nothing is fetched, opened, or scrolled after it.
The bounds are a folder’s whole listing within `_INLINE_INITIAL_TREE_ROWS`, the path’s
folders within `_INLINE_LANDING_ROWS` rows and `_INLINE_LANDING_DEPTH` folders, all in
`server.py`, and the inventory’s discovery complete.
A landing outside them inlines the root alone, and the page reveals its path after the
first paint with its folders travelling, which still moves the tree with no input.
Its row is scrolled into view once they are open (`folderTravelAbove` in `app.js`):
scrolled while they travelled, it was scrolled within the opening folder’s clipped body,
not the pane, and once the folder was open it lay below the pane.

### Disclosure Toggles Never Select Text

A **disclosure toggle** is any control that shows or hides content: a tree row that owns
a child group (a folder, a container file, a tally node, a pull request in the Pulls
list, a folder of its changed files, a folder of a Diff summary), a section-disclosure
trigger, a fold expander, a diff file bar, a Diff summary’s header, the stack page’s
members toggle, an expandable log event or data row, a `summary`, and a menu trigger
that carries the registry chevron.
A control with the chevron or a `summary`’s marker is a toggle, and so is one that sets
`aria-expanded` for content it shows in place.

Every one carries `.disclosure-toggle` in its markup, beside its own primitive’s class,
the way a notice carries `.notice`. The one rule for it is in `static/styles.css`, and
it sets `-webkit-user-select` and `user-select` to `--toggle-user-select`, which is
`none`. A native `summary` matches by element, so a disclosure a document writes for
itself, in a README or a pull request’s description, behaves the same.
Plugins use the same class; `plugin-sdk.js` lists it with the SDK’s visual helpers.

A click on a toggle is a command, not a reading gesture, so it must never leave a
selection behind: a double or triple click on a fold or a folder row would otherwise
select its label and the content it reveals.
WebKit, the macOS app’s engine, reads only the prefixed `-webkit-user-select`, so
declare the prefixed property beside every `user-select`, not only on toggles.

The rule is enough on its own, with no `mousedown` handler, in Chrome and in a
`WKWebView`
([measurements](../explorations/performance-loop/design-rule-measurements.md#disclosure-toggle-selection)).
A drag that starts in content still selects it, because the rule applies to the toggle
alone.
What a toggle reveals is its sibling, never its child, and stays selectable; never
put the class on a container that holds content.
The rule is paint only: focus, Enter and Space, `aria-expanded`, and the click target
are the toggle’s own and do not change.

Not toggles: a dialog trigger or an icon-only menu button with no chevron, such as the
settings gear and the overlays’ triggers, which have no label to select, and the search
field, a combobox whose text must stay editable.

`test_disclosure_toggles_never_select_text` in `tests/test_design_vocabulary.py` holds
the rule, its prefixed half on every `user-select`, that no stylesheet makes a toggle or
anything inside it selectable (content a toggle reveals beside it may be), and the
inventory: each registered toggle carries the class, every chevron and `summary` a
source builds is listed with the builder of the element it goes into, and a source that
sets `aria-expanded` is registered or named with the reason it builds no toggle.
The check reads source text, so it cannot see which element a listed chevron lands in;
it holds only that the builder it is listed with sits near it, and review holds the
rest.

## Notices and Partial Content

### Notices

A **notice** is any box the app draws to say something *about* the content it is
showing: that a file is only partly loaded, that a document could not be rendered.
They are one primitive, `.notice` in `static/styles.css`, in core and in plugins alike.

Its fill is always the ordinary surface (`var(--bg)`, white in the light theme), and
**severity is carried by the border alone**, as one `[data-severity]` override:

| Severity | Border | Means |
| --- | --- | --- |
| (none) | `var(--border)` | Neutral; the box is a container, not a signal |
| `warning` | `var(--status-warning)` | Incomplete, capped, or degraded: the content is fine as far as it goes |
| `error` | `var(--status-error)` | The thing could not be done at all |

One tone per box, and it is the one on the edge.
A tinted fill under a border of another severity says two things at once, so a tint
token such as `--status-info-bg` exists for surfaces that mean “informational” and is
never a message box’s fill.

A use site carries `.notice` in the markup alongside its own class, and owns only
**layout and position**: how it arranges its contents and where it sits.
It never restates the fill, border, or type, the same rule the
[control families](#control-families) follow, for the same reason.
Structured and partial-content notices place the bordered message first in a
`.notice-row` and their buttons directly to its right.
The row wraps when space is tight.
Keep the status or alert role on the message so it announces the explanation once.

`tests/test_notice_style.py` enforces the notice’s visual identity.
It fails the build if the primitive is redefined outside core, if its fill stops being
the surface, if a severity does anything but set a border color, if a use site declares
its own background, border, color, or font, or if any stylesheet uses a status tint as a
box fill.

Build a partial-content notice through `mb.partialNoticeHtml` rather than by hand, so a
new view gets the markup, the severity, and the placement together.
Build an inline recovery or empty-state notice through `mb.renderInlineNotice`
(`static/plugin-sdk-views.js`), which draws a `.notice-row` holding one calm `.notice`
sentence and at most one primary `.btn` action.

What a notice, an empty state, or an error may say, and where the detail it leaves out
goes, is the subject of [Reader Messages](design-system-messages.md): one statement in
the reader’s terms and at most one remedy, never a commit list, an internal path, or an
exception’s text.

### Operational Status

Operational health and error display follow a **Two-Tier Error UX Grammar** that keeps
ambient network noise off healthy views while preserving honest recovery when content is
missing:

- **Tier 1 (healthy local or cached content already renders):** Ambient connectivity,
  transient upstream, and rate-limit failures (`offline`, `network_error`,
  `rate_limited`, `github_unavailable`, `timeout`, and transient HTTP errors) do not
  interrupt usable local Git or cached GitHub views with inline banners.
  Surfaces report their degraded or offline state through
  `mb.objects.registerHealthProvider` (`static/plugin-sdk-views.js`) and unregister on
  disposal, surfacing the exact subsystem state in the header’s **Cloud Status** control
  instead.
- **Tier 2 (no content to show, corrupt saved data, or required setup):** Views with no
  local or cached content to display, saved data that needs **Reset saved data**
  (`newer_cache` and `unknown_cache`), or missing authentication show one calm inline
  notice (`mb.renderInlineNotice` or the surface’s shared notice slot) with at most one
  primary action. **Reset saved data** recovers every view at once, whichever view it was
  pressed in, and a reset that fails says one fixed sentence, never the server’s words.

Navigation operations report Tier 2 state in the status area below the scrollable list
(`pulls-panel.js`), while main-pane collection views such as `/pulls` place it directly
below the view header and above the scrollable list (`pulls-page.js`). The area uses the
navigation’s text size and spacing, keeps pull request counts, freshness, and rows in
place, announces state changes politely, and restores focus cleanly when its action
retires. Content advisories keep the bordered notice beside the affected text or object.

**Cloud Status control and popover.** The shell header places Info (`#root-details`)
immediately to the right of the root Home link so it clearly refers to the served
checkout or folder, and right-aligns `#nav-network-btn` (`static/health-status.js`,
loaded on demand in `shell-tools` right after the shared MenuMeters primitives in
`static/meter-primitives.js`, which plugin speedometers such as the Agents Token
Speedometer reuse via `ensureAsset("meter-primitives")` for conveyor-clock phase,
visibility/reduced-motion pause, `1 px` `--meter-idle` baseline hairlines, and
`--meter-bw-up-text` / `--meter-bw-down-text` directional readouts) immediately to the
left of the Metabrowser menu gear (`#settings-control`) at the right edge of the
navigation column. Inside `#nav-network-btn`, a calm MenuMeters-style completed-history
thumbnail (`HEADER_BAR_COUNT` stacked micro-bars with no live slot or pulsing chrome,
fading each newly completed bar in whole at rollover, `static/health-status.js`) sits
immediately to the left of a sculpted 3-puff status-colored cumulus Cloud glyph
(`CLOUD_SVG` in `shell_glyphs.py`). The Cloud glyph encodes connectivity by both color
and shape/fill using the WCAG-verified OKLCH status inks: solid green
(`--status-success-text`) when online, solid amber (`--status-warning-text`) when
degraded, hollow red (`--status-error-text`) when passively offline, hollow red with a
diagonal slash when **Work offline** is active, and dashed hollow red when the local
server is disconnected, with `forced-colors: active` rules.
Activity bars stack bottom-to-top in canonical `Git Sync -> API -> Errors -> Local`
order across three distinct cool traffic channels plus vivid red errors, anchoring
heavier remote and error slices at the bottom with lighter gray Local slices on top so
no non-error bar ever reads as an error in the compact header icon: rich royal purple
Git Sync (`--meter-git-sync`), vivid cobalt blue API (`--meter-api`), vivid red Errors
(`--meter-error`), and lighter cool gray Local (`--meter-local`, well separated in hue
and chroma from the green Cloud glyph `--status-success-text`, shifting to warm
amber-ochre `--meter-offline-local` while offline), with connectivity probes (`link`)
contributing only to Errors when failed rather than adding a fifth bar color.
Within each bucket, individual requests stack additively as uniform fixed-height bricks
(`--meter-brick-height`, configurable via `ACTIVITY_METER_CONFIG.barSliceMode`
defaulting to `"fixed"`) with no partial `1 px` top overflow slivers, so earlier bricks
never shrink or squeeze as more requests accumulate.
The taller popover chart starts at a consistent default stack capacity
(`POPOVER_MAX_DISCRETE_TICKS`, `ACTIVITY_METER_CONFIG.popoverTrackHeightPx`), uses
integer vertical header rhythm, integer-pixel-snapped horizontal glide, uniform fixed
bricks (`ACTIVITY_METER_CONFIG.brickHeightPx`), and generous transparent surface gaps
(`--meter-tick-gap` / `ACTIVITY_METER_CONFIG.tickGapPx`) so bricks and white-space gaps
never alias on scaled displays.
Whenever a larger burst arrives, `computePopoverStackCapacity` in
`static/health-status.js` monotonically raises the popover’s max stack size in clean
whole-brick increments (`ACTIVITY_METER_CONFIG.popoverMaxStackStep`, up to the viewport
safety ceiling `ACTIVITY_METER_CONFIG.popoverHardMaxDiscreteTicks`) and holds that
higher scale going forward so stacks are not cut off and the meter never bounces back
and forth. The compact header thumbnail drops vertical slice gaps
(`ACTIVITY_METER_CONFIG.headerTickGapPx` / `.nav-network-meter .nav-network-bar`) so its
narrow micro-bars paint as pure contiguous stacked bars up to
`HEADER_MAX_DISCRETE_TICKS`, keeps a shorter track
(`ACTIVITY_METER_CONFIG.headerTrackHeightPx` / `.nav-network-meter`) whose bottom aligns
with the Cloud glyph’s painted bottom and the root name’s alphabetic baseline so the
bars sit understated beside the Cloud icon, focuses solely on remote traffic (`API`,
`Git Sync`, and `Errors`, skipping `Local` via `filterActivityBar`), and snaps
horizontal glide to physical device pixels (`window.devicePixelRatio`). If a bucket
exceeds the compact header’s fixed height or the popover’s hard safety ceiling,
`planActivityBarTicks` fills all capacity bricks proportionally across every present
category via largest-remainder with a guaranteed minimum of one full-size brick per
present category (`error -> api -> gitSync -> local` tie-break priority) and marks
`data-overflow="true"` for hover tooltips and semantics without painting a thin top
sliver. Every wide popover column shares an exact integer pixel width
(`--meter-bar-width`) so the conveyor glides with zero horizontal width wobble.
Hovering shows a pointer-only summary tooltip via `MetabrowserTooltip.show`. Clicking
opens the body-portaled, dismissible, scrollable `#network-status-panel` popover at
nearly full viewport height consistently across all tabs, pairing a square, fixed-width
status badge (`.network-status-badge` inside `.file-header-badge-slot` sized with
`.file-header-badge-sizer` across every compact label in `NETWORK_STATUS_BADGE_LABELS`:
`Online`, `Degraded`, `Offline`, `No server`, `Reconnecting`, using `--radius-chrome`),
the interactive **Work offline** toggle and the page’s **Refresh** button
(`#nav-refresh`, wired by `static/refresh-plan.js` with a fixed-slot icon and spinner
that never shifts neighboring controls) immediately to its right on the left, and the
fixed-width square active/idle status badge (`.network-status-inflight`,
`--radius-chrome`) in the upper right on the same top line so clicking **Work offline**
or changing task counts never shifts adjacent controls (hiding the redundant
`.network-status-summary` line while healthy `"online"` and surfacing it only for
non-online diagnostics), a unified interactive top category chooser directly above the
bars ([Color Swatches](#color-swatches): toggleable `API`, `Git Sync`, and `Local`
buttons, defaulting to `API` and `Git Sync` active with `Local` off, never allowing zero
active categories, and immediately updating the popover chart, rolling counts, and every
Event Log tab together, beside the passive `Errors` indicator, with `API` and `Git Sync`
showing paused state while offline), a full-width activity meter (`POPOVER_BAR_COUNT`,
configured via `ACTIVITY_BUCKET_S`: gliding completed history bars sorted in canonical
bottom-to-top category order (`Git Sync`, `API`, `Errors`, `Local`, anchoring
heavier/darker remote and error slices at the bottom with lighter gray `Local` slices on
top and same-type slices adjacent) plus a trailing unboxed live bar separated by a clean
gap that stacks slices chronologically in arrival order as operations happen
(`reconcileLiveBrickOrder` in `static/health-status.js`) and canonicalizes into the
standard order as it glides whole into the history belt on rollover), a rolling
telemetry row ordered from slower rolling `ACTIVITY_WINDOW_S` muted totals on the left
to colored live sent (`↑`, `--meter-bw-up-text`) and received (`↓`,
`--meter-bw-down-text`) transfer speeds over `ACTIVITY_RATE_WINDOW_S` on the right
(consistently upload `↑` before download `↓` across rolling totals, live speeds, and bar
tooltips) with hover details, active subsystem summaries, an embedded live event-log
minibrowser (`mountLiveMinibrowser` in `builtin_plugins/event_log/index.js`, reading
`GET /api/event-log/view/*` and streaming new events silently in place on activity
updates while pausing automatically when scrolled down), a GitHub API summary tab, and a
minimal footer showing the subtle log folder location beside **Open full logs** (no CLI
command or raw JSON dump link, and writer status only when paused or unavailable).
Inside the compact popover minibrowser, category filtering is owned by the popover
header’s unified top chooser (`showFilterToggle: false`), rows carry semantic traffic
badges (`api`, `git sync`, `link`, `local`) and omit noisy `"ok"` outcomes on healthy
rows, and the summary strip locks onto a fixed 4-column tabular grid (`Records`,
`Spans`, always-present `Unfinished`, and `Covers` carrying the full `From` UTC
timestamp in a pointer tooltip) so live ticks and tab switches never shift widths or
wrap columns. The full-page event-log views (`Open full logs` and saved `events-*.jsonl`
files) retain the full engineering filter bar with human-readable `Status` labels
(`Succeeded`, `Failed`, `Timed out`, `Cancelled`, `Abandoned`, `Never completed`,
`In progress`). Live-updating readouts and every popover tab stay layout-stable during
streaming updates and tab switches: `#network-status-panel` locks consistent outer
dimensions with `scrollbar-gutter: stable` on `.network-status-body`, tab labels stay
single-line, active-task badges and transfer speed/total cells reserve fixed inline
widths with tabular numerals (`--tabular-numerals`) on a non-wrapping telemetry strip,
summary and GitHub API stat strips lock onto fixed 4-column grids, narrow
Timeline/Latency/Errors rows use fixed trailing column widths, and `By kind` and
`GitHub API` tables use `table-layout: fixed` with explicit numeric column widths so
changing counts and durations never shift neighboring controls or columns.
Diagnostics, transport causes, late waits, and logs live in `#network-status-panel`
rather than inline **Details** disclosures injected into content headers or footers.

### Continuing Partial Content

A view that shows part of a file offers the control that loads the rest **at both ends
of the content**, above it and below it, whenever more remains.

The reader who most wants the next chunk is the one who just finished the current one,
and they are at the bottom.
A single control in the pane header is out of view by then, so continuing means
scrolling back through everything already read to reach it: the longer the content, the
worse the cost, which is exactly backwards.
Both controls carry the same label, act on the same state, and appear and retire
together.

### State Progress Once

The notice is the only place a view reports how much of a file is loaded.
A second readout in the pane chrome would say the same sentence twice in two boxes and
give a reader two things to reconcile where there is one fact.
The view header states the file’s **size**, which is identity; the notice states
**progress**, which is state.
The two controls at the ends of the content are not a second statement: they bracket the
same content so the reader meets one of them wherever they are.

Three supporting rules follow from the same reasoning:

- **A notice that content is missing carries its own control.** Telling a reader that
  more exists and pointing them elsewhere to ask for it puts the explanation and the
  remedy in different places.
  The partial-content notice places **Load more** beside its message.
- **Retire the control when nothing remains.** A control that cannot do anything reads
  as a broken control, and any trailing rule or spacing it owns goes with it.
- **A bound on loading is not a refusal to show anything.** When a view caps how much it
  will load, it still opens the file and loads up to the cap; it then keeps the notice,
  drops the control, and says the limit was reached.
  “No control” and “you are seeing the whole file” look identical otherwise, and a
  reader who cannot see the rest needs telling either way.
  The byte view opens a binary above its preview ceiling this way.

Core provides both halves through `mb.renderTextTruncationWarning` and
`mb.renderTextLoadMoreFooter` for views whose progress comes from `/api/file`, and
`mb.partialNoticeHtml` for a view that tracks its own offsets.
A plugin gets the placement and the style by using them rather than by reproducing them.
See [Rendering Large Content](arch-large-content-rendering.md) for the loading policy
behind the chunk sizes these controls request.

## Keyboard Shortcuts

These are the rules every key follows: which key a meaning gets, how a key is matched,
named, and drawn, and how a command reaches what it acts on.
The reference of which key does what is
[Keyboard Shortcuts](reference-keyboard-shortcuts.md), and `tests/test_keymap.py` holds
its table to the keys the registry, the manifests, and the built-in plugins bind.
Help, the Shift reveal, the other documents, and the code’s comments link to the two
rather than restate them.

### The Rules

- **Letters for known meanings.** A letter names something a reader can guess and keep:
  `F` for Files, `P` for Pulls, `H` for commit History, `T` for the file finder, `U` for
  up. A letter means the same thing wherever it is live, except in an open menu with
  focus, whose rows’ own letters come first ([Keys in a Menu](#keys-in-a-menu)).
- **Reusable semantics.** Some letters are verbs that apply wherever their meaning does,
  as Vim’s motions do.
  `J` and `K` move down and up a row in every row list.
  Control-N and Control-P, on macOS and iOS, go to the next and previous item one level
  up: the pull requests of a stack, and on any later page with its own next and
  previous, that page’s. `V` and `S` switch a file between its rendered view and its
  source, whatever its tabs are called.
  A page with a natural next and previous uses Control-N and Control-P, a rendered view
  is always `V`, and no other meaning takes those keys.
- **Numbers for situational items.** Links and one-off actions that depend on what the
  screen shows, such as the Files tab’s filters or a pull request’s Retry, take `1`,
  `2`, `3`, and on, in reading order, up to `9`. A tenth and later get no key: no letter
  and no wrap-around, and `0` is not a tenth number.
  Numbers are positional, so `1` reaches a different control on a different screen; Help
  says so, and the Shift reveal shows what each reaches now.
  One mechanism numbers them, the registry’s `attachNumbered()`, which the shell calls
  directly and plugins call through the shortcut surface, so no surface picks its own
  digits.
- **`0` is Home.** It is the one digit with a fixed meaning, and it goes to the served
  folder’s home view on every screen ([Home](#home)). It sits past the numbers, which
  stop at `9`, so it never reaches a numbered control, and taking it moved no letter of
  a known meaning: `H`, Home’s first letter, is commit History.
  Shift-0 is `0`, as Shift with any digit is.
- **No key on an ancillary item.** Copying a path, a revision, or a hash; a per-row or
  per-file affordance, such as a changed file’s View on branch or its chooser of views,
  of which a page has many; and a control that shows only on hover take no key.
  Each stays reachable by pointer and Tab.
  A key goes on a major tab or a major button, and a rare one, such as the Metabrowser
  menu, print, Retry, or Reload page, goes without.
- **One key, and Control only for next and previous.** Every shortcut is a single key
  but Control-N and Control-P on macOS and iOS ([Control Chords](#control-chords)),
  Shift changes nothing, and Command, Option, and every other Control chord stay the
  browser’s ([Binding Grammar and Accessibility](#binding-grammar-and-accessibility)).

### Scopes and Collisions

- **Shell keys are reserved everywhere.** The keys in `RESERVED_SHELL_KEYS` in
  `src/metabrowser/keymap.py`, its letters and `0`, keep their meaning even where they
  do nothing, so a letter never means one thing on one screen and another elsewhere;
  only an open menu with focus puts its rows’ letters ahead of them
  ([Keys in a Menu](#keys-in-a-menu)). Control-N and Control-P reserve no letter: a
  view’s key is one letter alone.
  A manifest whose view takes one is refused: the loader rejects it, the plugin does not
  load, and `metab --doctor` reports why.
  The plugin shortcut surface refuses one too, with a console warning, and the control
  works without a key.
  Two views of one kind declaring the same free letter, in one manifest or across two,
  both load: the first in tab order keeps the letter, the later view is served without
  it, and `metab --doctor` reports the lost key.
  The same table reserves `1` to `9`, which only the numbering hands out, and a view’s
  key is one letter, so no view can take a digit.
- **Tab letters are scoped to their tab bar.** A tab with a reusable meaning takes its
  letter, `V` or `S`. Any other tab takes the first letter of its label, or when that is
  taken, the next distinctive free letter of its label, never a shell letter (a menu
  row’s letter may be one: [Keys in a Menu](#keys-in-a-menu)), and declares it beside
  the label rather than deriving it, so a rename never moves a key.
  Two tabs on one screen never share a letter; two bars never shown together may, as
  Charts and Conversation share `C`.
- **A collision is settled by the newcomer.** It takes the next free letter of its own
  label, as Checks takes `E`: `C` is Conversation’s, `H` is History, `K` moves a row up,
  and `S` is Source.
- **Numbers are scoped to the screen.** The live numbered controls, the navigation
  pane’s before the main pane’s, top to bottom, are `1` to `9` in that order.
- **An open menu’s letters are scoped to it.** While a menu whose rows have letters is
  open and has focus, those letters choose its rows, the one exception to the rules
  above ([Keys in a Menu](#keys-in-a-menu)).

### Main Tabs

The sidebar orders Files, Pulls, and Commits in that order, under `F`, `P`, and `H`:
Files and Pulls take the first letter of their label, and Commits takes `H`, for commit
History, because `C` is Charts’ and Conversation’s, view tabs that a shell letter,
reserved everywhere, would leave without a key.
The letters work outside text fields and dialogs, with or without Shift.
A letter opens its tab, or keeps the tab already shown, and moves focus to the panel’s
roving row, so `F` then `↓` walks the file tree; while the panel has no rows yet, the
tab button takes focus.
A missing tab has no target, so its letter does nothing and stays reserved.

### Browser and App Keys

A key held with Command, Control, or Option belongs to the browser, and in the macOS app
to the app’s menus, but for the two [Control chords](#control-chords) the keymap lists
on macOS and iOS. No other shortcut uses one, and no page handler takes one: a handler
that cancelled a chord would keep it from the browser, and the app’s web view hands
every key to the page before its menus.
`tests/test_modified_keys.py` lists each `keydown` handler and what leaves chords alone
in it. The other exception is Option-Tab inside a dialog or an open menu: its focus trap
keeps it, because Safari moves focus with Option-Tab.

So Command-R always reloads, whatever has focus: the `modified` part of
`tests/dom/key-reveal-session.js` presses it in each place the shell puts focus.
[Keyboard Shortcuts](reference-keyboard-shortcuts.md#browser-and-app-keys) is the user
reference, with the app’s menu keys.

### Control Chords

Control-N and Control-P are the only chords the registry binds, and only on macOS and
iOS. They walk a pull request’s stack: Control-N to the next member toward the stack’s
top, Control-P to the previous one toward its base.
Held, a chord walks once, and its repeats are consumed without walking.

- **Why these two.** The letters alone are worth more to the keymap than one walk
  through a stack: `N` is free, and `P` opens the Pulls tab.
  With Control they mean next and previous in Emacs, readline, and the macOS text
  system, which moves a field’s caret down and up a line with them, so the chords keep
  the meaning they have elsewhere.
- **Why Control, and only where it reaches the page.** On macOS and iOS, Command is the
  command key: the macOS app’s menus and the browsers there give Control with `N` or `P`
  no command, so both chords reach the page.
  On Windows and Linux, Control is the browser’s command key: Ctrl+N opens a new window,
  which a page never sees, and Ctrl+P prints.
  Bound there, one chord would be listed for a key that does something else and the
  other would take Print, a browser chord no page handler takes
  ([Browser and App Keys](#browser-and-app-keys)). So neither is bound there: Help and
  the Shift strip list neither, the browser keeps both, and the stack menu walks the
  stack. The registry reads the platform from the page’s navigator, client hints first,
  and refuses a chord where Control does not reach the page (`controlReachesPage()` in
  `static/keyboard-shortcuts.js`); without a navigator, as in a browserless session, it
  does not.
- **What the registry allows.** A binding declares Control with `control: true`, and
  only with `N` or `P` (`CONTROL_CHORD_KEYS` in `static/keyboard-shortcuts.js`). The
  chord matches Control held alone: Alt or Meta with it makes another chord, and AltGr,
  which reports Control and Alt, types its character.
  It never matches in a text field, even for a command that opted in, since the field
  moves its caret with it.
  Shift changes nothing, as for every key.
  A chord reserves no letter, since a view’s key is one letter alone.
- **How it is written.** Help, the Shift strip, and a badge write a chord `⌃N`, as macOS
  and iOS do; it is spoken “Control N”, a hidden phrase even for a chord alone, and
  announced as `Control+N` ([Canonical Key Names](#canonical-key-names)).
- **Another chord** is a design decision made here first.
  It must keep the meaning its chord has elsewhere and take no command from the browser
  or the platform where it is bound.
  Command and Option stay the browser’s and the app’s.

### Keyboard Keys

Every keyboard key rendered anywhere in the app uses the `.kbd` component: always all
caps, bold, with one thin border.
Never hand-set a key’s type or border at a use site, and never write a key as plain text
inside a sentence.

Write the key in its natural case in markup: the caps treatment is presentational, so
the accessible name stays what the markup says.
For alternative keys, emit one `.kbd` per key, joined by the word “or,” so each keeps
its own border.

The component, its tokens, and its markup contract are documented in the
`── Keyboard keys ──` blocks of `static/styles.css`. Because `.kbd` enforces uppercase
by contract (`--kbd-text-transform`), it centers its capital band with
`display: inline-block; align-content: center; text-box: var(--text-box-trim);`. The
Shift reveal’s badges are keycaps too: the `.kbd-badge` modifier changes only their
paint, as [Badge Targets and the Shift Reveal](#badge-targets-and-the-shift-reveal)
describes.

#### Canonical Key Names

Event matching, visible keycaps, spoken names, and `aria-keyshortcuts` are different
representations. The shared shortcut formatter derives every applicable representation
from one semantic binding; a caller never abbreviates a key or substitutes an arrow
glyph itself.

| Semantic key | Markup label | Spoken name | ARIA key token |
| --- | --- | --- | --- |
| `?` | `?` | Question mark | Omitted when matched as a produced character |
| `/` | `/` | Slash | Omitted when matched as a produced character |
| `#` | `#` | Hash | Omitted when matched as a produced character |
| Letter key | Uppercase letter, such as `T` | The letter | Uppercase letter, such as `T` |
| Digit key | The digit | The digit | The digit |
| `ArrowUp` | `↑` | Up arrow | `ArrowUp` |
| `ArrowDown` | `↓` | Down arrow | `ArrowDown` |
| `ArrowLeft` | `←` | Left arrow | `ArrowLeft` |
| `ArrowRight` | `→` | Right arrow | `ArrowRight` |
| `Enter` | `Enter` | Enter | `Enter` |
| Space (`KeyboardEvent.key === " "`) | `Space` | Space | `Space` |
| `Escape` | `Esc` | Escape | `Escape` |
| `Home` | `Home` | Home | `Home` |
| `End` | `End` | End | `End` |
| `Delete` | `Delete` | Delete | `Delete` |
| `F2` | `F2` | F2 | `F2` |
| `Shift`, a single key only | `⇧` | Shift | `Shift` |
| Control with `N` or `P`, on macOS and iOS | `⌃N` | Control N | `Control+N` |

`Shift` is a name for the formatter’s single-key entry point, `describeKey()` with
`appendKey()`, which renders a key that is not a binding, such as one named in a
sentence. No binding may use it.
Its keycap draws `⇧` hidden from assistive technology (`aria-hidden="true"`) alongside a
visually hidden “Shift” span, so a screen reader announces “Shift” rather than the
Unicode symbol’s name.
A [Control chord](#control-chords) is bound only on macOS and iOS, so it is one keycap
written as they write it.
Alone or among alternatives, it is spoken as a visually hidden phrase, “Control N”, with
the keycap hidden from assistive technology, since a screen reader may name `⌃` by its
Unicode name rather than as Control.

The `.kbd` text transform produces the visible caps treatment; source markup keeps the
mixed-case label in this table.
The
[WAI-ARIA definition of `aria-keyshortcuts`](https://www.w3.org/TR/wai-aria-1.2/#aria-keyshortcuts)
describes physical keys, not generated characters.
ARIA serialization is therefore a separate, optional formatter output: it uses `Escape`
instead of the visible `Esc` and `ArrowUp` instead of `↑`, but omits a character-matched
punctuation binding when the physical chord varies by keyboard layout.
Do not guess `Shift+/` for a `?` binding that intentionally works on any layout
producing that character.
Adding a key that is not in this vocabulary requires adding its display, spoken, and
ARIA policy together with formatter tests.

#### Binding Grammar and Accessibility

- Every shortcut is a single key, but for the two [Control chords](#control-chords),
  Control-N and Control-P, bound only on macOS and iOS. A binding declares Control with
  `control: true`, and the registry rejects it with any other key or on any other
  platform. No binding uses Alt or Meta, and the registry rejects a binding that states
  any other modifier policy, Shift included.
- Shift never changes what a key means: a letter matches in either case, a named key
  such as `↓` or `Home` matches with or without Shift outside a text field, and a digit
  matches the digit typed or, failing that, its key on the digit row, so Shift+`1` is
  `1`, and Shift+`0`, which types `)` on a US keyboard, is `0`. A character that is
  another binding’s key keeps it: German Shift+`7` types `/` and is Quick Search.
- Punctuation matches the character typed, so `?` and `/` stay distinct even where they
  share a key, and `/` works on layouts that type it with Shift.
- Alternative bindings use the word “or”: `T` or `/`.
- Ordered key sequences are not supported and must not be implied by adjacent keycaps.
- Direction pairs use “or,” not a slash or unexplained adjacency: `↑` or `↓`.

The visual and spoken forms are both generated.
An isolated key may use its natural-case `<kbd>` text as its accessible name.
A group of alternatives exposes one visually hidden phrase such as “T or slash” or “Down
arrow or J” and hides its visual punctuation and keycaps from assistive technology,
avoiding duplicate or ambiguous announcements.
An actionable control keeps its action as the accessible name and receives the
formatter’s `aria-keyshortcuts` value separately when the formatter can represent the
physical shortcut accurately.

### Keyboard Commands and Help

Application commands have one registry and one document-level dispatcher.
The same descriptors drive matching, the full Help list, compact hints,
`aria-keyshortcuts`, and shortcut hints in menus.
No surface keeps a parallel key-name map, copies command text, or installs another
document-level application-shortcut listener.

Widget behavior that belongs to a focused control, such as arrow navigation within a
menu or radiogroup, stays on that component’s root.
If that behavior is advertised in Help or another hint surface, its presentation still
comes from a registered descriptor.
Document-level commands ignore editable controls, composition, and previously handled
events. They never match while Alt or Meta is held, nor while Ctrl is unless the binding
is a [Control chord](#control-chords), which never matches in a text field; and inside a
text field Shift with an arrow, `Home`, or `End` belongs to the field, where it extends
the selection. They prevent browser behavior only after an enabled handler reports that
it acted.

A command may opt back into an editable target only for a key that field does not
already own. A combobox may claim the arrow keys, `Enter`, and `Escape`, because none of
them edit text. It may not claim `Home` or `End`: those move the caret, and taking them
leaves the user unable to reach the start or end of what they typed.
For the same reason, Shift with a selection key stays the field’s even for a command
that opted in: Shift+`↑` and Shift+`↓` extend the selection in Quick Search’s query,
while plain `↑` and `↓` move through results and `Enter` and `Esc` act with or without
Shift. When a list needs first-item and last-item reach behind an editable control, its
movement commands wrap instead of borrowing the caret keys.

Help lists the letters by meaning, group by group, and the numbers once, in an “On this
screen” group: `1`–`9`, “Numbered links and actions,” with the note that the numbers are
not fixed. It gives no number a fixed meaning; `0`, Home, is listed under Anywhere with
Help and Quick Search.
The registry marks the numbers’ command `situational`, so every surface renders them as
that one run, and no surface special cases them.

The shortcut strip at the navigation column’s foot lists Shift first, as Reveal keys,
ahead of `?` for Help, because Shift is the one key that shows all the others.
It is the strip’s one item that is not a command, since no binding may use Shift
([Canonical Key Names](#canonical-key-names)): Help draws it once, as a reminder with
the single-key entry point’s keycap, and hides it from assistive technology, as it hides
the badges and the revealed strip.
The `nav` surface’s commands follow in their order.
The strip is always one row, the one the server reserves for it before the shell’s tools
load: where its items do not all fit, Help hides them from the end (`keepStripOnOneRow`
in `static/keyboard-help.js`), so Quick Search goes first, then Help, and Shift always
shows.
A dropped item leaves the tab order, and its key stays in Help and on the revealed
strip, which Shift calls up.
Where Shift shows alone, the strip’s named group is hidden from assistive technology as
Shift is, rather than announced empty.
`tests/dom/shortcut-strip-session.js` runs that code browserlessly on injected widths.
The widths at which each item shows in Chrome are beside `.nav-shortcut-hints[hidden]`
in `static/styles.css`, and `tests/test_shortcut_strip_chrome.py` holds every pane width
from the narrowest to the default to the rule.

Holding Shift reveals the keys in place: each live letter’s control and each numbered
control carries its keycap, and the strip lists the common letters.
The keycaps ease in on the [reveal motion](#reveals) and go at once when Shift is
released. [Badge Targets and the Shift Reveal](#badge-targets-and-the-shift-reveal) has
the mechanism.

### Badge Targets and the Shift Reveal

A command whose key acts on a control on screen attaches that control as its target
(`attachTarget()`), and the control then carries the command’s `aria-keyshortcuts`, so
the key is announced at rest.
A command marked `targeted` is live only while one of its targets is connected, enabled,
outside any `inert` subtree, and visible, so a key whose control is hidden, staged, or
behind a modal leaves the event to the browser; the first live target runs the command
and carries its badge.

Every key runs a named activation path, the one its control’s click runs, plus the focus
a keyboard user needs next; no command synthesizes a click.
A main tab’s letter opens the tab and then focuses the panel’s roving row; a view tab’s
letter selects the tab and leaves focus where it was; a filter’s number opens its menu,
and the drawer that holds it, and focuses the checked row; `W` opens the branch list and
focuses its filter; `U` opens the parent folder; and `0` goes home through the folder’s
name’s click path, and badges the name beside it.
View tab letters are commands in a permanent `view-tabs` scope below `global`, one per
letter, held for the bar the main pane commits and never for one still staged; the
keymap check keeps them off the shell’s letters.

A situational control is numbered (`attachNumbered()`) instead of given a letter: its
number is its place among the live numbered controls in reading order, the first nine
only. The numbers are one `situational` command, so Help and every other surface show
them as the run `1`–`9`. The docstrings of both calls in `static/keyboard-shortcuts.js`
give the handles, ranks, and lifecycles.

Holding Shift alone outside a text field for the hold threshold reveals the keys: the
root gains `data-key-reveal`, each live command’s first live target carries one
`.kbd.kbd-badge` keycap, hidden from assistive technology, and the shortcut strip shows
a second layer listing the `reveal` surface’s live commands, with every binding of an
item that combines several, such as Control-N or Control-P. A key the registry handles
keeps the reveal and moves the badges to what is live after it; any other key, a chord,
even a Control chord the registry handles, a modifier, a pointer press, a wheel, the
window losing focus, a hidden page, focus entering a text field, or a lost `keyup` ends
it. Another key within the threshold, or pointer travel past the slop, keeps the reveal
from starting, so `?`, capitals, Shift+wheel, and Shift+click keep their meaning without
a flash.
The reveal never calls `preventDefault()` and never announces itself; badges and
the revealed strip exist only while it shows.
`static/key-reveal.js` is the state machine, and `static/shell-keymap.js` holds the
shell’s targeted commands.

The reveal is drawn in the live-row yellow, `--row-flash-bg`, which `--key-reveal-bg`
names for it:

- **A badge is a keycap.** It is a `.kbd` with the `.kbd-badge` modifier, which keeps
  the keycap’s type, caps, padding, and radius and changes only its paint: the yellow,
  translucent (`--kbd-badge-bg`), a deeper border of the same hue
  (`--kbd-badge-border`), the body text (`--kbd-badge-color`), and the small elevation.
  It is absolutely positioned and ignores the pointer, so it moves no box and a click
  reaches the target beneath it.
  No call site styles a badge.
- **Placement.** An `inline-end` badge sits inside its target over the inline-end
  padding, centered top to bottom: the default, for tabs, chips, and text buttons.
  A keycap is wider than a tab’s padding, so it covers the label’s last letter, which
  reads through the translucent fill.
  A `beside` badge also sits over its target’s own inline end, but is positioned within
  the nearest `[data-kbd-badge-anchor]`: a file’s or a folder’s view header, or the
  commit view’s heading.
  It serves icon buttons and targets in a row that clips, such as the view header’s Up
  control, where a badge inside the target would be cut off.
  It covers the icon or the crumb’s last letter, never the file name, note, size, path,
  or author that follows.
  The target and the anchor become containing blocks through zero-specificity rules, so
  one that already declares a position keeps it.
- **Hover-revealed controls take no key.** A control that appears only on hover or
  focus, such as either copy button, is ancillary
  ([Keyboard Shortcuts](#keyboard-shortcuts)), so it is never a badge target and the
  reveal never has to show it.
- **The revealed strip** is the same yellow, with `--text` and keycaps in a badge’s
  paint. Its layer sits against the strip’s bottom edge and grows upward over the panel,
  which neither reflows nor scrolls; the panel’s pinned headers and open menus stay
  above it.
- **Contrast.** Everything the reveal paints keeps 4.5:1 in both themes: a badge as
  composited over each surface a target sits on, and the strip’s labels and keycaps on
  the yellow, where `--muted` would not.
  The ratios are recorded beside the tokens in `static/styles.css`, and
  `tests/test_design_vocabulary.py` recomputes them.
- **Motion and print.** Badges and the strip ease in on the [reveal motion](#reveals),
  appear at once under `prefers-reduced-motion: reduce`, and go at once when the reveal
  ends. A badge that stays on its target while the badges move after a key keeps its
  node, so it does not fade in again.
  Neither prints.

### Navigational Row Collections

A row collection whose primary action replaces the main content behaves as one keyboard
control. Exactly one mounted row participates in the Tab order: the current row when one
exists, otherwise the first row.
All other rows remain programmatically focusable with `tabindex="-1"`, so Tab enters and
leaves the collection once instead of stopping on every item.

While a row has focus, Arrow Up and Arrow Down without Ctrl, Alt, or Meta move to the
adjacent mounted row and open it; Shift changes nothing, so Shift+Arrow moves one row.
K and J are aliases for Arrow Up and Arrow Down with the same guards, in either case and
with or without Shift; they never act from a text field and get no first-row or last-row
meaning. In the file tree, the first-row and last-row keys are Home and End alone.
Key repeat remains enabled for fast traversal.
In the file tree, as in the Pulls tab, a held key selects each row and replaces the
address as it reaches it, but opens only the row it stops on: when the key is let go, or
`WALK_SETTLE_MS` after its last repeat (`static/tree-keyboard-navigation.js`, and the
GitHub plugin’s `pulls-panel.js`). In the Pulls tab that matters most, because a pull
request’s page can cost a fetch where a file cannot.
In the file tree a repeat slower than the settle time opens each row as it reaches it,
for the rest of the hold.
A single press opens its row at once.
Movement clamps at the first and last row, prevents page scrolling, and does not reopen
the row at a clamped edge.
Activation updates the roving anchor without stealing focus.
Enter, Space, and pointer activation retain the control’s ordinary behavior.
A key’s move replaces the history entry in all three collections, so a skim through the
file tree, Git history, or the Pulls tab leaves its rows with one Back however many rows
it passed. The collections differ in the rest:

- **A pointer click** pushes an entry in the file tree, and in the Pulls tab for a row
  that is not the one open.
  In Commits it replaces the entry, as every selection there does that does not come
  from the address: a commit is a selection that holds the address while it is shown
  (`static/git-panel.js`, `selectCommit`).
- **Enter** in the Pulls tab opens the focused pull request and pushes an entry if it
  opens a different row.
  **Space** on a pull request toggles its changed files and keeps the current preview,
  focus, and history. On a file tree row, both keys toggle a folder or container file or
  show the next page and leave history alone.
  On a commit row, both keys select it again, replacing the entry.
- **A pull request** is one item and one stop: its toggle, the lines and the chevron, is
  never focused
  ([A Click on the Toggle’s Line Toggles](#a-click-on-the-toggles-line-toggles)). Up,
  Down, `J`, and `K` walk whole pull requests, past any open files, and expand nothing.
  Every key acts on the item with focus, even after a poll or a reveal has moved the
  list’s Tab stop to the open pull request.
  Its changed files are a folder’s children: Right opens them, or, open, goes to the
  first; Left closes them, or, closed, goes to the stack’s row it is under; and Space
  opens or closes them in place, and is consumed, so the list does not scroll from under
  the focused row. In its files, Left on a top-level row goes back to the pull request.
- **A stack’s row** in the Pulls tab, grouped by stack, is a stop of its own that opens
  nothing: Enter, Space, Right, and Left open, close, enter, and leave it as a folder’s.
  Its Stack Overview row is a folder as a pull request’s row is, of the stack’s changed
  files: Right, Left, and Space open and close them, and Enter opens the stack’s page
  ([Stack Groups in the Pulls Tab](project/architecture/arch-plugin-github-interface.md#stack-groups-in-the-pulls-tab)).
- **Object-collection lists** rendered through the shared on-demand list host
  (`static/object-list.js`, reached via `mb.objects.mountList`, such as `/pulls`) follow
  the same one-stop roving `tabindex` contract (`ArrowUp`, `ArrowDown`, `J`, `K`,
  `Home`, `End`, `Enter`), virtual variable-height windowing, keyed DOM reuse, and
  scroll-anchor preservation across live refreshes and facet arrivals.
- **The other keys** in the Pulls tab are `J` and `K`, with or without Shift, for its
  rows, and Control-N and Control-P on macOS and iOS for a pull request’s stack
  ([The Pull Request Page](project/architecture/arch-plugin-github-interface.md#the-pull-request-page)).
  Help reads the `pull-requests` and `pull-stack` groups of the shortcut registry, and
  no surface there names a key.

These differences are deliberate: making one collection conform to another changes a
plain folder’s Back.

Interaction work is proportional to the change, not the collection size.
Moving or selecting mutates only the prior and next anchor or selected row; a mounted
list may scan all rows when it is first synchronized, but an Arrow-key or pointer
activation must not rewrite every row before the main view can acknowledge the
selection. When a retained view contains many focusable controls, the newly focused row
may remain programmatically focusable at `tabindex="-1"` during the pending interval.
Its visible focus, selected state, route, and claim-owned busy state update in the input
task; the component finalizes the one-row Tab anchor after painted readiness.
This avoids a whole-document focus-order recalculation before the browser can paint the
acknowledgement.

The component owns this focused behavior; it is not a document-level application
shortcut. The maintained registry in
`test_nav_like_row_sets_share_the_vertical_keyboard_contract` covers the file tree, Git
history, pull-request rows, their changed-file trees, and the table view’s grid
([Data Tables](#data-tables)), whose arrows move without opening.
The adjacent `test_git_row_selection_avoids_full_collection_mutation` pins Git’s
interaction cost. Register every new navigational row collection in the shared check so
its Tab order and vertical navigation cannot silently fork this contract.

### Descriptor Contract

Every presented command is one descriptor: an identifier and scope, bindings that are
each one key or a [Control chord](#control-chords) declared with `control: true`, a
group, its copy, and the surfaces it appears on.
Equivalent keys are aliases of one descriptor, no call site hand-writes the ARIA a
control binding sets, and compact hints are a selected subset of Help, not a second
list. `ShortcutCommand` in `static/keyboard-shortcuts.js` holds the whole contract, and
the registry enforces it.

### Shortcut and Help Copy

Shortcut copy follows the general [interface-copy rules](#interface-copy) plus these
surface-specific constraints:

| Copy | Form | Example |
| --- | --- | --- |
| Action or trigger label | Short sentence-case noun or verb phrase; no punctuation | `Quick Search` |
| Compact hint | One to three words; sentence case; no punctuation | `Toggle folder` |
| Help description | One complete active-voice sentence describing context or result | `Open the selected file.` |
| Context note | One complete sentence saying when the group applies | `Available while a file-tree row has focus.` |

Copy never repeats the rendered key name, uses a slash to mean “or,” or says “click” for
an action that also works from the keyboard.
Use the canonical product terms “Help,” “Quick Search,” “navigation pane,” “file tree,”
and “main pane.” Key abbreviations belong only inside `.kbd`; ordinary prose uses the
full key name.

The Help surface is a modal dialog with three content blocks: a brief description of
Metabrowser, a descriptive link to the public project homepage, and registry-derived
shortcut groups. The description explains the folder, navigation, preview, and
trusted-plugin model in at most three short sentences; it links to longer documentation
instead of duplicating it.
The project link identifies GitHub and announces that it opens a new tab.
Help has a visible labelled trigger, so learning the `?` shortcut is never a
prerequisite for opening it.
The shortcut groups end with one note, “Press `Shift` to see relevant shortcut
reminders.”, its `Shift` a keycap from the registry’s single-key `appendKey()`. Each
group says when its keys apply, in the `context` that `GROUP_DEFINITIONS` in
`static/keyboard-shortcuts.js` gives it.

### Plugin Keys

Plugins follow the same rules, through two declarations:

- A view of a multi-view kind declares its tab’s letter as `key` in its manifest
  `[[view]]`: `v` for a rendered view, `s` for a source view, and otherwise a letter of
  its label.
- A plugin control takes a key through `metabrowser.shortcuts.attach()`: a letter for a
  known meaning, or `numbered: true` for a situational link or action, which then takes
  its number from its place on screen with the shell’s numbered controls.

A manifest view key that takes a reserved letter keeps the whole plugin from loading,
while a letter already held by an earlier view of the kind only costs the later view its
key ([Scopes and Collisions](#scopes-and-collisions)). A reserved letter passed to
`metabrowser.shortcuts.attach()` is refused with a warning.
[Keyboard Shortcuts in docs/plugin-sdk-reference.md](plugin-sdk-reference.md#keyboard-shortcuts)
has the API.

## Icons and Icon Buttons

The [Icon Catalog](design-system-icons.md) lists every icon the product draws, by what
it stands for, with its meaning, the one place it is defined, its ink, and its size, and
says how to choose between similar ones; `tests/test_icon_catalog.py` holds it to the
code.

Icons come from one Lucide-derived set in `static/icons.js`, rendered as inline SVG that
inherits `currentColor`. An icon never carries its own color.
A plugin’s own domain marks, which no other surface draws, are Lucide-derived the same
way and live with the plugin’s code, so a page that never shows them does not load them:
the GitHub plugin’s four pull-request states are in
`builtin_plugins/github/pull-state.js`. A shell mark that only a view draws lives with
the view helper that draws it: the person glyph of an [actor identity](#actor-identity)
is in `static/plugin-sdk-views.js`.

### One Glyph Size

Every icon in the chrome is drawn at `--icon-glyph`, whether it is a button, a file-type
mark on a tree or palette row, or a menu row’s leading mark.
Never inline a pixel size at a use site.
Where an icon reserves a column in a palette or menu row, or a file identity’s, the
alignment box around it is `--icon-box`, one step wider than the glyph, so the mark sits
optically centered. Every drawn, shell, and masked SVG centers its own ink inside its
`viewBox` (held by `tests/test_icon_catalog.py`), eliminating per-site pixel translates
and numeric `vertical-align` nudges across core and plugin stylesheets.
In untrimmed inline prose, destination icons align to the adjacent text’s x-height
centerline via `vertical-align: middle`; in cap-trimmed block controls, inline icons
align via `--inline-icon-cap-align` (or `--chip-check-cap-align` for selection check
marks); and in flex rows and icon-only controls, icons center on the flex axis while
adjacent text trims with `var(--text-box-trim)` so icon ink center and text capital
center coincide. `tests/test_text_icons_chrome.py` and
`tests/test_badge_alignment_chrome.py` verify true `getBBox()` SVG ink centers against
text capital centers (and x-height centers in untrimmed prose) in Chrome across both
themes and both fontsets (`kpress` and `system`). In the sidebar header (`.app-header`),
the source mark’s ink, the Info button, the Settings gear (grouped on the left beside
Info), Refresh, and Cloud Status (grouped on the right) all share the header’s single
flex centerline with no per-kind CSS translates, because each source-kind glyph carries
its centered `viewBox` in `static/source-kind-glyphs.json`.

A tree row’s leading slot is the glyph’s own width, `--tree-icon-slot`, which is
`--icon-glyph`: a folder’s or a container’s chevron, a file’s type icon, a change
letter, and a Pulls row’s chevron, state icon, and a Stack Overview row’s Layers icon
all take it, so chevrons and icons make one column and the names after them line up.
The chevron, `--toggle-chevron-size`, is narrower than the slot and centered in it, and
a file icon fills the slot, the row’s gap from its name.
`tests/test_files_tab_chrome.py` and `tests/test_github_pulls_stacks_chrome.py` measure
the slots and where the names start in Chrome.

Files and exact file extensions use the `.file-identity-icon` alignment-box primitive.
Resolve its complete host-owned `svg`, `className`, and `style` descriptor with
`window.metabrowser.fileTypeIcon()` and carry all three into the box; do not copy the
filename matcher, SVG, or palette into a component.
The navigation tree, plugin views, and aggregate rows therefore change together when a
file type is added. Ordinary inline file links draw at the same `--icon-glyph` height as
navigation, with their SVG’s intrinsic aspect ratio and `--link-icon-gap` padding before
the text. They reserve no fixed-width slot; navigation keeps its column.
Display contexts such as a view header and measured treemap labels keep their explicit
glyph sizing.

There are two deliberate exceptions, each documented at its rule.
`.menu-seg svg`, in the segmented theme and font choosers, is the segment’s label rather
than a mark beside text, and so carries the weight of a word.
The person glyph in an [actor identity](#actor-identity)’s box,
`.actor-avatar > :is(img, svg)`, stands in for an avatar image, so it takes the image’s
box, `--actor-avatar-size`, and not `--icon-glyph`: at the glyph size it would sit
smaller than the avatar it replaces, and the box and the name after it would differ with
and without an avatar.

### Source Kind Marks

**The root’s name at the top of the navigation leads with a mark for what is open: a
folder with a cloud for a mirror, a folder with Git’s branch for a Git checkout, and a
folder with its root node for a plain folder.** The three are the source kinds of the
[Icon Catalog](design-system-icons.md#source-kinds), which says what each means, how the
kind is decided, and where else each is drawn.
The rules for the page are:

- **A mark is a root’s and never an ordinary folder’s.** A source-kind glyph differs
  from the ordinary `folder`, which a subfolder’s view header draws, so the root of a
  window and any folder inside it never wear the same icon.
  The root’s own header in the main pane draws the kind mark too (`folderGlyphHtml` in
  `static/view-header.js` copies the navigation’s), so the one root has one icon in
  both.
- **The server writes the kind, its glyph, and its sentence.** The shell puts `kind` and
  `kind_tip` of `GET /api/identity`, and the one glyph for the kind, into its first
  paint, `.header-root-kind`, from `static/source-kind-glyphs.json`, so the mark is
  there with no script and no request, in a box that is there from the markup.
  The glyphs are not in the icon registry, which every page fetches before its first
  tree under a gated budget, and the page draws one of three.
- **A glyph-only mark names itself.** Its tooltip, `data-tip-text`, is its accessible
  name too: the kind and what it is of, “Cloud mirror of owner/repo”, “Local Git
  checkout (GitHub: owner/repo)”, or “Local folder”
  ([Tooltips Add Information](#tooltips-add-information), for a glyph-only mark).
  It is no control, and takes no focus.
- **It shares the Home link with the name.** [Home](#home) puts the hover surface and
  focus ring around both.
  The adjacent chevron opens [Repository Details](#repository-details).
- **It is drawn at `--icon-glyph` in `--muted`**, so the bold name stays the heading,
  like a folder’s glyph in a view header, and it shortens nothing: the name still ends
  in an ellipsis where the column is narrow.

`tests/test_root_identity.py` holds the page’s mark to the route for each kind,
`tests/test_icon_catalog.py` holds the three glyphs, the ordinary folder’s, and where
each is drawn to the catalog, and `tests/test_root_kind_mark_chrome.py` draws a folder,
a checkout, and a mirror’s page in Chrome, and holds the root’s header in the main pane
to the navigation’s mark and a folder inside it to the ordinary one.

### Every Icon-Only Control Is the Same Control

An icon-only button is one primitive, `.icon-btn`, documented in the
`── Icon buttons ──` block of `static/styles.css`. It pairs `--icon-glyph` with
`--icon-btn-size` for the hit target, so the settings gear, the navigation’s Refresh
beside it, the print action, and the copy buttons are interchangeable wherever they
appear.

At rest an icon button is a bare muted glyph with no border and no fill.
It raises a hover surface and a hairline border only while hovered, focused, or holding
a menu or popover open; hover, keyboard focus, and “my menu is open” are one visual
state.

The same frameless-at-rest hover contract (`--chrome-hover-border-width`,
`--chrome-rest-border`, `--chrome-hover-border`, `--chrome-hover-bg`, and
`--chrome-hover-radius` on `:root` in `static/styles.css`) governs every bare chrome
trigger beside it — the navigation Home link (`.header-path`), view-header folder crumbs
(`.folder-crumb`), object-list row disclosures (`.mb-object-disclosure`), and table
column-menu triggers (`.table-head-menu`). Each reserves a transparent 1 px border at
rest (switching to `Canvas` at rest and `Highlight` when surfaced under
`forced-colors: active`) and raises the shared hover surface, hairline border, and
corner radius on hover, focus, or open-popup state so layout never shifts under the
pointer. Use-site classes on `.icon-btn` (such as `.github-list-search-clear`) position
or resize the button through `--icon-btn-size` and never clear its border or override
its corner radius.

Do not give an icon button a resting border or background.
A permanent box around one icon makes it read as a heavier, more primary control than
the unboxed icon beside it, and two icons of equal standing stop looking like the same
kind of thing.
The hover surface is what signals “this is clickable”: a static frame adds
weight without adding information.

The one sanctioned resting surface is `.icon-btn-overlay`, for a button that floats
above content: a bare glyph over source text is unreadable, so it needs an opaque plate.

An icon button that cannot act now keeps its place with its glyph dimmed, at
`--dimmed-content-opacity`, and raises no surface under the pointer, since a press does
nothing.
Up at the served root is `disabled`; the navigation’s Refresh is `aria-disabled`
while it waits, which leaves it its focus, its tooltip, and its number
([Refresh, Retry, and Reload Page](#refresh-retry-and-reload-page)). The primitive holds
the state (`.icon-btn:is(:disabled, [aria-disabled="true"])`), so no use site draws its
own.

### Copyable Identifiers Use One Delegate

A copyable path, revision, or other exact identifier pairs its visible value with an
adjacent `.icon-btn.icon-btn-reveal` using the registry’s `copy` icon.
The visible value may be abbreviated when its meaning remains clear, but the copy
payload must preserve the complete identifier.
The Git commit header and the checkout’s folder details show the short revision
([Short Commit IDs](project/architecture/arch-interface-git-history.md#short-commit-ids))
and copy the full commit ID.

Explicit values use `data-mb-copy="text"`, carry their escaped payload in
`data-mb-copy-text`, and name the resting action in `data-mb-copy-label`,
`data-tip-text`, and `aria-label`. Source blocks use the same SDK delegate in `wrap`
mode through `wrapWithCopy`. Do not add a component-local clipboard listener or inline
handler.

Build every such control with the page’s owner stamp: `mb.ownDelegate(element)` on an
element, or `mb.delegateOwnerAttribute()` spliced into markup (`wrapWithCopy` and
`partialNoticeHtml` stamp their own buttons).
The delegate ignores an unstamped control, silently, because a trusted folder’s Markdown
keeps `data-*` and can write the same attributes; the stamp is a value drawn when the
page loads, which no document can carry.
The shared delegate owns successful, failed, and reset feedback, while the containing
row owns when an `.icon-btn-reveal` becomes visible.
Keep the button in the Tab order even while it is visually quiet.

`test_copyable_identifiers_share_the_copy_contract` maintains the registered path,
diff-file, and Git-revision consumers.
Add each new exact-identifier copy surface to that check.

### Parent Navigation

Moving to an enclosing folder is a navigation action, and it has two forms.
The labelled form, the treemap’s Zoom out, names the destination folder and is a
bordered button: `.btn` with `.parent-nav-btn`, the shared `.parent-nav-arrow`, and a
visible resting boundary.
Up alone, at the start of a view header’s eyebrow, is an icon button, `.icon-btn`: the
arrow alone at rest, and the hover surface and its hairline only while hovered or
focused, as the navigation’s chevron is, at the eyebrow’s control size
(`--view-header-up-size`), its destination in its accessible label and tooltip.
At the served root it keeps its place, disabled and dimmed, and surfaces nothing.
The owner asked for Up without a box but on hover, like the collapse chevron
(2026-11-18). `tests/test_view_header_chrome.py` holds Up to no surface at rest and one
while hovered, in both themes.

### Reveal on Hover Keeps Keyboard Reach

Buttons that appear only when their row or container is hovered use `.icon-btn-reveal`,
which fades opacity and drops `pointer-events` rather than setting `visibility: hidden`.
A hidden button leaves the tab order, so the control becomes mouse-only.
Every reveal trigger restores `pointer-events` along with the opacity, and keyboard
focus is itself a reveal trigger.
A button that shows only on hover is ancillary, so it takes no shortcut
([Keyboard Shortcuts](#keyboard-shortcuts)), and the Shift reveal never marks one.

## Filter Controls

Every filter in the app is built from one chip family, documented in the
`── Filter controls ──` block of `static/styles.css` and rendered by
`static/filter-controls.js`. A surface that needs a filter reaches for these rather than
inventing a pill of its own.
[Choosing Among Values](#choosing-among-values) says where the family fits among the
other controls that offer a choice.

Core and plugin views use the same renderer and interaction code.
Plugins reach it through `window.metabrowser.filterControls`; they may use a plugin
stylesheet to position the resulting control, but selected-state styling remains in the
host chip primitive.
Do not handwrite chip markup or add kind-specific selected colors.
If the shared renderer cannot express a filter, extend it and its behavior tests.

`.chip` is the atom.
`.chip-group[data-layout="joined"]` joins a short, single-row set into one bordered pill
with hairline dividers.
`.chip-group[data-layout="wrap"]` lays out a longer set as independently bordered pills
with consistent gaps, so the set can wrap without drawing one frame around several rows.
`.chip-toggle` is a standalone boolean.
`.chip-menu` is a chip that opens a dropdown, single- or multi-select.
`.chip-badge` carries a count, and `.chip-clear` is the quiet reset.

A `.chip-menu` composes the floating `.menu` surface rather than introducing a second
menu look, and adds what `.menu` and the native `.menu-select` lack: picking several
things. Its trigger summarises the selection the way a select does (`Any age`,
`Past week`, `.md +2`) so the closed control still answers “what is filtered?”. It
closes as [every menu closes](#every-menu-closes-alike), a press on the bar beside it
included. Opening one puts focus on its checked row, and closing it gives focus back to
the trigger ([Keys in a Menu](#keys-in-a-menu)). The trigger uses the shared Lucide
disclosure chevron at the standard chrome glyph size, rotated downward; do not
substitute a text caret or shrink it to fit the label.

A dropdown declares its kind the same way a group does, and for the same reason: `one`
gives `role="menuitemradio"` rows and closes on pick; `many` gives `menuitemcheckbox`
rows and stays open, because picking several is the point of it.
Only one dropdown is open at a time.
The list always leads with an any-row naming the dimension’s default (`Any type`), so
clearing one dimension is a pick rather than a separate control, and the option list
must not repeat that value under another name.

### Groups Or Dropdowns

Both exist because they fail differently as the value list grows.
A `.chip-group` shows every option at once, which is the right trade for a bounded set
on a surface where scanning all values matters.
Short sets use the joined layout.
Sets that can exceed one line, such as agent-log event types, use the wrapping
chip-cluster layout; segmented controls never wrap.
The one exception is a joined group in a navigation toolbar, whose pane can be dragged
narrower than a short set: while its whole line cannot hold it joined, it takes the
cluster layout, and it takes the joined layout back once its line can.
`filterControls.bind` keeps every such group fitted, and `data-fit="wrap"` on the group
is how it asks for the cluster; the Pulls and Issues tabs’ Show groups share this
contract ([Navigation Toolbars Wrap](#navigation-toolbars-wrap)). A `.chip-menu` costs a
click to see the options but stays one trigger wide however many there are, so use it
when the set is unbounded or the pane cannot afford the full group.

The nav filter bar uses dropdowns throughout, because its age windows and size steps as
segmented ramps would leave no room for anything else in a navigation pane.
The groups stay part of the family for surfaces with fewer, shorter values.

Age and file-type rows carry right-aligned file tallies in tabular numerals.
Fixed age windows remain in chronological order and show cumulative counts.
Open-ended type values are ranked by frequency and capped, so the menu cuts the long
tail rather than an arbitrary alphabetical slice.

A dropdown may lead with ordered named **preset sections**: shorthands standing for the
full set of values beneath them.
Each nonempty section is a menu group ([Groups in a Menu](#groups-in-a-menu)): a
`.group-heading` at the menu’s row inset naming a `.menu-group`, which draws the divider
above it, and a plain separator before the raw list.
The navigation type chooser uses broad group presets first, families grouped under the
recommended file-type definitions’ group labels second, and canonical/raw extension rows
last. Groups are listed Documentation first
([Grouping the Files Tree](project/architecture/arch-interface-files.md#grouping-the-files-tree)).
Empty groups and empty presets are omitted; an empty preset must never alias the Any
state. A preset is checked only when every value it names is selected, so a half-covered
group never claims to be on, and a selection that is exactly one preset shows by its
name rather than as `.md +21`. Other remains a family-section heading rather than a
broad preset because its unknown extension population is open-ended and cannot be
represented by a fixed token list.
Named families such as Log files remain selectable within that section.

Selecting a semantic family adds all declared canonical suffixes; selecting a broad
category adds its category-only filenames and all family members.
Removing a child clears its parent’s checked state.
A known canonical suffix matches declared compound tails, while an unknown raw extension
remains exact.

Where a row stands for an exact extension, it carries that type’s icon and leaves the
label plain. Aggregate category and family rows are text-only; the heading of a family
section names a category and leads with its icon
([File-Type Category Icons](#file-type-category-icons)). The icon is what identifies a
type everywhere else in the app, and tinting a whole column of labels makes the hues
compete with the selected-state mark instead of helping anyone scan the list.

### Selection Kind Is Visible Before the Click

A group declares its kind in `data-select`, and shape and layout communicate single-
versus multi-select before a click.
Every active, selected, or pressed chip shares one consistent selected vocabulary
(`--highlight-bg` fill and `--link` ink), keeping `--hover-bg` strictly for hover while
preserving neutral borders, constant font weight, and a budgeted-space check mark on
selection chips:

| Kind | Layout and ARIA | Active / selected cue |
| --- | --- | --- |
| `data-select="one"`: exclusive | Joined segmented control (`data-layout="joined"`), `role="radiogroup"`, `aria-checked` | `--highlight-bg` fill, `--link` ink, leading check mark (default on) |
| `data-select="many"`: additive | Independent pill cluster (`data-layout="wrap"`), `role="group"`, `aria-pressed` | `--highlight-bg` fill, `--link` ink, leading check mark (default on) |
| `.chip-toggle`: standalone boolean | Independent pill, `aria-pressed` | `--highlight-bg` fill, `--link` ink, leading check mark (default on) |
| `.chip-menu-trigger[data-active="true"]` / `.chip[data-active="true"]` | Independent pill | `--highlight-bg` fill, `--link` ink (no check slot) |

Three invariants hold across every selection chip by construction (`static/styles.css`
and `static/filter-controls.js`):

- **Neutral borders on selected cells.** Outer pill frames and standalone pill borders
  stay `--viz-border`, and interior dividers between joined segments stay
  `--viz-border-subtle`, across rest, hover, and selected states.
  Selection never recolors a border or an interior divider.
- **Constant `--weight-medium` across rest and selected states.** `.chip` sets
  `font-weight: var(--weight-medium)` at rest and keeps it unchanged on selection,
  press, and active states; dropdown rows (`.chip-menu-item`) keep constant
  `--weight-normal`, and icon-only `.menu-seg` buttons hold no text.
  Never use a font weight change as a selection cue: changing weight widens glyphs,
  alters letter spacing, and shifts neighboring segments when a reader toggles a choice.
- **Budgeted-space check mark (`--chip-check-size`, `::before` CSS mask).** Selection
  chips (`.chip-group[data-select="one"] > .chip`,
  `.chip-group[data-select="many"] > .chip`, and `.chip-toggle`) reserve a leading check
  slot in `static/styles.css` using a Lucide `check` CSS mask (drawn in `CanvasText`
  under `forced-colors: active` and cataloged in the
  [Icon Catalog](design-system-icons.md#ui-chrome-and-actions)). The slot stays at
  `opacity: 0` when unselected and transitions to `opacity: 1` when selected, giving
  monochrome and color-vision-deficiency readers a non-color selection signal with zero
  horizontal text shift.
  Non-selection chips (`.counterpart-group`, `.chip-menu-trigger`, `.chip-clear`,
  `.table-chip`, and icon-only `.icon-btn` toggles) never draw the check slot.
  Pass `showCheck: false` to `filterControls.groupHtml` or `filterControls.toggleHtml`
  to emit `data-check="off"` and omit the check slot when a chip already carries its own
  leading state indicator, as the traffic-category swatch chips
  (`.chip.event-log-traffic-chip`) do.

Because the stylesheet keys off those ARIA attributes, correct ARIA and correct
appearance are the same thing here: a group with the wrong role renders wrong, not just
inaccessibly.
`test_selection_chips_keep_neutral_borders_constant_weight_and_owned_check_marks` in
`tests/test_design_vocabulary.py`, `tests/test_browser_filter_ui.py`,
`tests/dom/filter-controls-behavior.js`, and `tests/test_badge_alignment_chrome.py`
enforce the neutral-border, constant-weight, `0.00px` toggle-shift, and check-mark
ownership rules statically and in headless Chrome across both themes, both font sets,
and `forced-colors: active`.

### Control Tallies

An inline numeric tally inside a tab (`.tab-btn`) or a filter chip and segmented chooser
(`.chip`) uses one shared shell primitive in `static/styles.css`: `.control-tally` for a
child span (or `tally` on `filterControls.groupHtml` options in
`static/filter-controls.js`), and `.tab-btn[data-count]::after` for attribute-driven tab
counts. Every surface that places a count beside a control label (Pulls and Issues
sidebar state choosers, `/pulls` and `/issues` header tabs, pull-request detail tabs,
Activity kind chips, and Agent Log kind chips) rides this single rule rather than adding
local margin, width, or color overrides.

- **One uniform gap (`--control-tally-gap`).** Every label-to-tally gap resolves from
  `--control-tally-gap` in `static/styles.css`, independent of digit count.
  Never set a fixed `min-width` with right alignment on a control tally: reserving
  digit-column width inside a horizontal chooser pushes short counts away from their
  labels (leaving a wide gap in `Open 23` beside tight `Closed 1,237` and `All 1,307`).
  Because `.control-tally` is `display: inline-block`, a leading semantic space inside
  the span collapses to zero at layout while preserving spaced `textContent`
  (`"Open 23"`) for assistive technology and copy/paste.
  Empty non-pending tallies collapse via `:empty:not(.tally-pending)` so they leave no
  trailing space, while `.control-tally.tally-pending` holds a compact shimmer width
  only until the figure arrives.
- **Unified inactive and active ink.** Tabs and segmented choosers use the same ink
  system for tallies. When a control is unselected, its label and its tally share the
  same muted ink (`--muted`). When a control is selected, its label highlights (`--text`
  on `.tab-btn.active`, `--link` on selected `.chip`) while its tally stays `--muted`,
  never taking a separate semantic count hue such as `--size-color`.
- **Tabular numerals at normal tracking.** Tallies inherit their control’s font size and
  weight, enable `font-variant-numeric: var(--tabular-numerals)`, and reset
  `letter-spacing: normal` so uppercase `.tab-btn` tracking does not stretch multi-digit
  figures.

`test_control_tallies_share_one_spacing_and_ink_primitive` in
`tests/test_design_vocabulary.py` and `tests/test_control_tally_chrome.py` enforce
uniform spacing across short and long counts and inactive/active ink parity in headless
Chrome across both themes and both font sets.

### One State Mechanism, With One Exception

Anything carrying a filter *value* is a `<button>` with `aria-pressed` or
`aria-checked`. No hidden checkbox inputs behind pill styling, and no reading state two
different ways depending on which control you picked.

The exception is a boolean whose *polarity* has to be legible, which takes a real
labelled checkbox (`.filter-check`). A pressed pill reading “Gitignored” does not say
whether pressed means those rows are shown or filtered away: the user has to click it to
find out. “Show ignored” with a tick states its own direction, uses the control everyone
already knows for that, and is visibly lighter than a pill sitting beside one.
Reach for it when the label has to name the *on* state; reach for a chip when the label
names a value.

Keyboard behavior follows the kind: an exclusive group is one tab stop with arrow-key
traversal and roving `tabindex`, while each chip in an additive group is its own tab
stop, because each is an independent control.

### Filters Say What They Do Not Know

A filter that prunes rows must not imply the result is complete when it is not.
Where a surface can only judge what it has loaded, it says so, and a filter, a search,
and a count of what a list did in a window follow one rule: “none” is said only of a
whole list. From a part of one, a count is a lower bound, “34+”, a zero is left out, and
an empty result is pending while the rest loads and otherwise says that the match may
not have been fetched yet
([a filtered Pull requests page](project/architecture/arch-plugin-github-interface.md#the-pulls-wide-row-page)).
Missing data is never treated as a non-match: a pending size, an absent mtime, or an
unclassified path leaves a row in place rather than making it flicker as filtered.

## File Types

File-type classes map each subtype to three custom properties:

```css
.ft-example {
  --ft-color: var(--ft-example);
  --ft-bg: var(--ft-example-bg);
  --ft-border: var(--ft-example-border);
}
```

The icon communicates the broad type; the hue communicates the subtype.
Reuse the same class in the tree, recent-file rows, and any plugin view that references
a file.

Add new file types through the declarative matcher and token triplet.
Do not add filename-specific CSS selectors.

### File-Type Colors

A file-type family has one color wherever the app draws it: the File types table, the
Overview’s tracks and legend, and the Treemap.

**The registry names only the hue.** A family’s hue is declared in the type registry
([Family Fields](project/architecture/file-rollup-format/file-rollup-format.md#family-fields)).
A hue is tool-neutral and a color is not: lightness and chroma belong to the surface a
consumer paints on, a light background wanting one range and a dark one another, so a
registry that named finished colors would be naming one theme.
Where GitHub’s linguist names a color for the language, the hue is that color’s,
converted to oklch and unchanged, including where two of GitHub’s colors are close
together: moving a familiar hue to win a distance metric costs more than the collision
does. That is what makes the palette recognizable: Ruby is red because Ruby is red
everywhere. A family GitHub names no color for takes a hue whose painted color clears
every other family’s by the perceptual floor.

**Lightness and chroma are a band each theme owns.** Hue alone cannot separate a palette
this size, and GitHub’s own colors are told apart mostly by lightness and chroma, so
`linguist_color` is more than provenance.
Each theme paints inside a `ToneBand`, `LIGHT_THEME` and `DARK_THEME` in
`color_oklch.py`, and each family’s place in it is a lightness rank and a chroma ratio
derived from its upstream color; a family without one sits at the band’s center.
The module’s docstrings hold the derivation, the measured spreads, and what a band gives
up against a constant tone.

**Chroma is a target, not a guarantee.** The color function reduces chroma only as far
as sRGB needs, keeping the hue and the lightness, because a browser handed an
out-of-gamut `oklch()` clips it and moves both (`ToneBand.at`).

#### Declared Deviations

A family departs from where its upstream color puts it only by a declaration beside it
in the registry, never by a silent edit.
A deviating family keeps `linguist` and `linguist_color`, so its provenance stays
auditable, and adds `deviation`: prose saying why it left.
It may also set `lightness_rank`, which replaces its derived rank and may fall outside
`[0, 1]` to leave the band, and `chroma_ratio`, which replaces its derived ratio and
stays inside `[0, 1]`. Either one changes its own axis and leaves the other derived, and
either without `deviation` is refused, because moving a family’s place in the band is
the change that should never read as a typo.

Most deviations nudge a hue out of a collision and keep the color a reader knows: Swift
stays orange and Markdown stays blue.
TypeScript is the exception and leaves GitHub’s color for another: GitHub makes
TypeScript and Python both blue, a shade apart, so TypeScript is a saturated yellow and
Python keeps GitHub’s blue.
It declares a rank above the band, because a yellow at the band’s lightness is mustard,
and the top of the chroma band.
`devtools/check_file_type_colors.py` names TypeScript as the one family whose deviation
may leave its color rather than nudge it, and fails a deviation that moves a hue that
far without being named.
A deviating family keeps the rule a house hue has: its painted color clears every other
family’s by the perceptual floor, in every theme.

#### Finished Colors

The server ships finished colors.
`METABROWSER_SETTINGS.DISTRIBUTION_COLORS` carries each family’s distribution key with
its color on both themes, and `category-palette.js` writes both onto the element as
`--mb-distribution-color-light` and `--mb-distribution-color-dark`.
`.mb-distribution-mark` selects between them by theme and `.mb-distribution-other` takes
the neutral, so a theme change is a selector switch rather than a repaint.
The remaining tokens are `--mb-distribution-other`, `--mb-distribution-track`,
`--mb-distribution-track-height`, `--mb-distribution-segment-gap`, and
`--mb-distribution-ink-share`. Core owns these tokens and utilities; the folder plugin
owns File types and Treemap layout selectors.

Segments that sit beside one another are separated by a hairline of the page ground,
`--mb-distribution-segment-gap` wide, in `--viz-surface`, so two families of similar hue
read as two rather than as one wide band.
It is drawn as an inset shadow rather than a gap or a border, because the widths are
percentages that sum to 100 and anything occupying layout would push the last segment
past the end of the track.
A segment narrower than the hairline therefore becomes ground rather than stealing width
from its neighbor, which is the right trade: a sub-pixel share is unreadable as a color
either way.

`make lint` runs `devtools/check_file_type_colors.py`, which holds the upstream
correspondence, the separation floor, and the tone.
Adding a family GitHub has no color for starts with `--suggest`, which prints the widest
free hue.

### File-Type Category Icons

**A file-type category is named one way wherever it appears: the category heading, gray,
all caps, bold, and tracked, led by the category’s icon in the same gray.** The icon is
the one its representative format draws, typically the category’s most important format:
Documentation leads with Markdown’s icon.
The heading draws it in its own ink, never the format’s color, because it names the
category and not a format.
A specific format, a family or an extension, keeps its own icon and its own color.

- **Type.** The heading is the label register category headings already read in,
  `--label-color`, `--label-font-size`, `--label-font-weight`, `--label-letter-spacing`,
  and `--label-text-transform`; the icon changes none of it.
- **Icon.** `.category-icon` in `styles.css`: `--icon-glyph` square, in `currentColor`,
  with `--category-icon-gap` between it and the name.
  A heading that starts on a row inset starts there with the icon, and the name follows.
  In Details the heading uses the same icon box and name gap as its rows, with family
  rows indented beneath it and extensions one level further in.
- **Where.** Every heading that names a category: a section of Group by’s By file type
  ([Grouping the Files Tree](project/architecture/arch-interface-files.md#grouping-the-files-tree)),
  each family section of the type chooser ([Groups Or Dropdowns](#groups-or-dropdowns)),
  and each group of File Overview’s Details table
  ([Aggregate Distributions](#aggregate-distributions)).

| Category | Representative | Icon | Why |
| --- | --- | --- | --- |
| Documentation | Markdown | `doc` | Markdown is what a repository’s documentation is written in: READMEs and guides. |
| Code | Python | `alignLeft` | Python leads the registry’s Code families, and every Code family takes its shape. |
| Data | JSON | `list` | JSON is a repository’s commonest data: configuration, manifests, and payloads; the tabular formats keep their own grid. |
| Archives | Archives | `copy` | Archives has one family, which holds every archive format. |
| Media | Images | `monitor` | Images are the media a repository holds most: screenshots, diagrams, and icons. |
| Other | None | `file` | Other is mostly files the registry does not recognize, so the plain file shape stands for it; its one family, Log files, would misname the rest. |

The table is `_REPRESENTATIVE_FAMILIES` in `file_type_filters.py`, and
`tests/test_category_icons.py` holds this copy to it.
The registry already draws each group’s families in one shape, the group’s `icon`,
unless a family declares its own, so a category’s icon is that shape:
`file_type_filters.py` refuses a representative that is not one of its group’s families
or that declares an icon of its own, and the choice and the shape cannot disagree.
Which format represents a category is presentation, as the display order is, so it lives
beside the categories and not in the registry, whose groups the File Rollup Format
fingerprints. The browser reads the icon as each group’s `icon` in
`fileTypes.displayGroups`, and a grouped tree’s answer carries it on each type group
(`/api/tree?group_by=type`, null for an age group), pinned by
`tests/golden/cli-api-tree-groups.tryscript.md`, and
`tests/dom/files-group-by-session.js` pins that each section carries it.
`tests/dom/file-overview-session.js` and `tests/dom/filter-controls-behavior.js` pin
that a Details heading and a menu heading lead with it.
In Chrome, `tests/test_files_tab_chrome.py` measures the icon’s size, ink, and place in
a menu’s headings and a section’s, and in a section’s after a refresh rewrites it, and
`tests/test_overview_legend_hover_chrome.py` measures it in Details.

Some places name a category without a heading, and keep their own style:

- The type chooser’s Groups section lists the categories as rows to pick, text-only as
  every aggregate row in it is ([Groups Or Dropdowns](#groups-or-dropdowns)): a row is a
  value, not a heading.
- The File type trigger names a selected category as its value, in the trigger’s words.
- The Overview legend’s Other is the families it does not name, not the Other category,
  and the legend and tracks name families, so they take the families’ colors.

### Aggregate Distributions

An aggregate distribution relates exact categories through one selected metric column in
a semantic table; the shipped
[Folder Overview plan](project/specs/done/plan-2026-08-12-directory-file-type-summary.md)
defines its first instance.
The metric cell presents an absolute value, a track normalized to that metric’s
population total, and a percentage.
A nearby exclusive control switches the entire table atomically between Files and Bytes;
it never leaves parallel metric columns competing with that control.
It is distinct from the broad `ft-*` identity system: several exact extensions may share
one file icon, while semantic families such as JavaScript and YAML need stable
distribution identities of their own.

The component uses the declared categorical palette
([File-Type Colors](#file-type-colors)), a neutral **Other** token, a track token, and a
named track-height token, applied through `category-palette.js`; no consumer copies or
composes a color. Inline percentage widths are allowed because they encode data rather
than theme. When the measure changes, the category set and colors stay; values, widths,
emphasis, and row order change as one update, and Other stays last and neutral.
A family’s color does not depend on which folder is open, so the Treemap agrees with the
table without coordinating.

The semantic table is the source of exact values, and a compact summary above it is what
a folder shows first: in the manner of GitHub’s Languages box, a legend of the largest
families under the population bars, each a square swatch
([Color Swatches](#color-swatches)) in its color as tall as the tracks above it, its
bold name, and its muted share, with one neutral **Other** for the rest.
Which families it names is data, decided on the route by `file_type_legend.py`, whose
docstring has the rule: the largest families, at most `LEGEND_TYPE_LIMIT`, that are at
least `LEGEND_MINIMUM_SHARE_PERCENT` of the population, the share below which the table
folds a row into “N more”, so a family at exactly that share is named and shown.
Counting Other, the legend is ten entries at most.
Nine families and Other are never taken for one another by color: every family has a
color of its own, `MINIMUM_HOUSE_DELTA_E` or more from every other in both themes
(`devtools/check_file_type_colors.py`), Other’s neutral is several times that from every
family (`OTHER_CLEARANCE_FLOORS`, in
`test_other_is_clear_of_every_family_in_both_themes`), and the name beside each swatch
says what the swatch’s color does not.
A caption naming the population labels the legend and the table for assistive technology
only. Legend items wrap whole: in a pane too narrow for a line of them a swatch never
ends a line with its name on the next, no entry is cut or clipped, and they read in
order down the lines (`tests/test_overview_label_column_chrome.py`). In the Overview’s
wide band, where an expanded README’s table of contents becomes a rail, the legend
leaves its place under the bars for that rail’s track beside File Overview, KPress’s
3rem gap past the card and its 15rem width, from the section’s top, one entry to a line
with its share at the line’s end (`.file-overview-body`, `overview.css`). Inside the
track it takes the table of contents’ own inset, so the two read as one column: each
swatch sits on the line of the contents’ entry marks, each name starts where a level-1
entry’s text does at any root font size, and each share ends where the entries do
(`tests/test_overview_readme_toc_chrome.py`; `tests/test_kpress_dependency_contract.py`
pins the KPress values the rail copies).
The switch follows the pane’s width alone, by the same container query, so in narrower
bands File Overview is as it was, and the bars and the map keep the card’s measure in
every band. The table sits behind a **Details** toggle, the same trigger and bold label
as an **N more** row, which starts closed on each mount and keeps its state through
repaints. Each group of rows is headed by its category, led by the category’s icon
([File-Type Category Icons](#file-type-category-icons)). Family labels sit one level
inside the category heading, and extension labels another level inside their family;
iconless labels retain the icon slot so their words follow the same nesting.
The inset tightens in a narrow pane to leave room for wrapping text.
Every row names its category and reports absolute values and percentages; fills are not
tab stops, carry no duplicate tooltips, and are hidden from the accessibility tree, and
no label relies on color or sits on a fill.
Membership comes from the File Rollup Format type definitions that rollups, filters, and
Treemap colors also use, by the format’s
[Logical Extension](project/architecture/file-rollup-format/file-rollup-format.md#logical-extension)
rule, and the row grammar, from family parents to **N more**, is in
`builtin_plugins/folder/file-type-summary-model.js` beside
`VISIBLE_ROWS_PER_SUBSECTION`. Type labels are bold as the row’s scan anchor.

Overview renders the README at the same measure a reader gets opening that file on its
own, with the same Markdown mount and pane gutter, and the panel’s width includes the
document inset so the card border, section rules, and surface panels share an edge;
`test_one_document_surface_has_one_set_of_breakpoints` holds this.
A README with a table of contents takes the whole column, as the opened file does, and
KPress’s rail sits beyond the card.
Below KPress’s wide band, KPress keeps a trailing gutter for the floating toggle, which
takes the card in from the column’s edge where the pane is too narrow for the card’s
full measure, so while that README is shown the section rules and surface panels leave
the same gutter and keep the card’s edge.
`tests/test_overview_readme_toc_chrome.py` measures the prose and rail against the
opened file, and the shared edge in each band.

The **Files Summary** section begins expanded: one control row with the Files / Bytes
measure and the `.filter-check` **Show ignored** checkbox, the same as navigation’s,
then three tally rows, **Files**, **Ignored**, and **Total** set off by a hairline, then
the legend and the Details table, under no heading of their own, since they ask the same
question at a finer resolution, and last a compact treemap of where those files sit
([Folder Treemap](project/architecture/arch-interface-files.md#folder-treemap)). Each
tally shows one absolute value and a track segmented by the top-level families in their
colors, in one order across the three rows; `buildFolderTotalsComposition` in
`folder-totals.js` explains the three rows, the order, and the pending fill.
The bars of the tallies and of Details start at one place, in every row, with Details
closed or open and with Files or Bytes.
What they stand to the right of is a label column of one width,
`--file-type-summary-label-width` in `file_type_summary.css`, sized from common labels
measured in both font sets and recorded beside the token.
Nesting uses the space inside that column, leaving the metric columns aligned.
A pane too narrow for it keeps the column a share of the table, as it always was, which
is never wider than the width would be: no pane has its bars further right than before.
A label wider than the space its inset leaves, a plugin’s family name or a filename,
wraps inside the column and moves no bar.
The Treemap’s tally rows keep their share of the table.
`tests/test_overview_label_column_chrome.py` measures it, at widths either side of the
one where the column becomes one width, in both font sets.
Show ignored begins checked without a saved preference and changes only the population
the distribution counts.
There is one chooser and one checkbox, because both act on the same numbers.
A segment’s hover tooltip, the shared body-portaled one, names the family as Details
does: its category in the table’s label type (`.data-label`), over the family’s name led
by its icon, the glyph a Treemap cell of its files shows (the generic page for files
with no extension, none for Other types), then its file count and byte size.
A tooltip-bearing mark deepens or lifts by `--viz-data-mark-hover-filter`, as a Treemap
cell does, grows by `--viz-hover-grow`, and shimmers
([Hover Styles the Thing Under the Pointer](#hover-styles-the-thing-under-the-pointer)).
The hover marks what its handle names.
A segment names one value, its family’s share of its row, so pointing at it marks that
segment alone: its tooltip describes that value, and lifting the family’s other marks
would say it describes them too.
A family’s legend entry, its swatch and its words, names the family, so pointing at it
marks every mark of the family on screen: its segment in each tally row that has one,
Files, Ignored, and Total, and, while Details is open, its own row’s bar there, not its
extensions’ rows, which are its parts and other values.
Details opened or closed under a pointer still on an entry, as a key can, marks or
unmarks that row as it appears or goes.
Either way the family’s entry is marked too, so the key answers with what it keys: its
swatch lifts and shimmers as the marks do, and its name takes the family’s ink, the
family’s color mixed toward the text ink by `--mb-distribution-ink-share`, which keeps
4.5:1 for every family on both pages where the family’s own color would not
(`test_a_hovered_legend_entrys_ink_reads_for_every_family`). Nothing in the entry moves
or changes size. There is one tooltip, never one per mark, anchored on the handle the
pointer is on, as any tooltip sits by what the reader points at.
On the segment it names the family; on the entry, which shows the name, it gives the
file count and byte size alone, since restating the name adds nothing
([Tooltips Add Information](#tooltips-add-information)), of the family’s segment in the
tally row the legend’s shares are of, Total while Show ignored is on and Files while it
is off. The bars, the legend, and the table share one hover (`distribution-hover.js`):
the bars draw it on themselves and show the tooltip, the legend
(`distribution-legend.js`) on its entries, and the distribution on Details, so none
keeps a copy of another’s behavior.
The Treemap shows the same legend on the same hover
([Folder Treemap](project/architecture/arch-interface-files.md#folder-treemap)). Other
answers no hover and is never marked: it is the families too small to name and the files
no family claims, each its own segment in its own place, so there is no one mark to
point at. The bars draw again whenever the folder’s sums arrive, which a changed file
sends. A segment under the pointer is replaced, and the browser enters its replacement;
an entry outlives the draw and hears nothing, so the bars draw its hover again
themselves. When the index refreshes with the same visible legend and population, the
entry remains under the pointer and keeps its tooltip.
A change to the legend entries or population releases the hover before replacing them.
In a window too short for the tooltip under the legend, the shell flips it above the
entry, onto the bars, where it can cover part of the segments it lifts; File Overview is
the first panel, so that takes a window about 330 px tall or less.
These tooltips add no tab stops, on a segment or an entry; the distribution stays the
accessible source. The Ignored row dims through `--dimmed-content-opacity`, as ignored
navigation and Treemap entries do.
The table keeps screen-reader-only headers and updates the metric header between Files
and Bytes, so assistive technology gets the relationships alignment gives sighted
readers.

Zero totals produce no colored fill, division artifact, or header-only table: a zero
metric uses the neutral track while the other stays meaningful, an empty population
shows the parent surface’s empty state, and a scope of only ignored files leaves the
distribution body empty, since the adjacent Show ignored already offers the action.

## Panels and Tabs

The preview pane has one scroll owner.
Views should not introduce nested full-height scroll containers unless the content
itself requires independent horizontal or virtual scrolling.

### The Tab Bar

A tab is `.tab-btn` in a `.tab-bar`, everywhere: OVERVIEW and TREEMAP, DOCUMENT and
SOURCE, FILES and COMMITS, and CONVERSATION and CHANGES. Markup keeps the label’s
natural case, and the caps are presentational.
Every tab holds the fixed `--section-bar-height` block size across both font sets and
centers its uppercase label symmetrically above the active bottom indicator with
`display: inline-block; align-content: center; text-box: var(--text-box-trim);`.
`.active` paints the selected tab; under `role="tab"`, `aria-selected` says the same to
assistive technology, and both are set together.
Inline numeric counts inside a tab use the shared [Control Tallies](#control-tallies)
primitive (`.control-tally` or `data-count`), so every tab and segmented chooser shares
one `--control-tally-gap` spacing and one muted tally ink.

A tab that is an address is `<a class="tab-btn" href>`, so back, forward, and open in a
new tab keep working.
`a.tab-btn` states what a `<button>` gets from the browser, so the two render as one
tab.

Tab spacing adapts contextually to the width of the pane that holds the bar rather than
forking a separate compact tab component.
`.tree-pane` and `.preview-pane` register as `tab-host` inline-size containers in
`static/styles.css`. `--tab-padding-x` is registered via `@property` as an inherited
length defaulting on `:root` to `--file-tab-padding-x`; inside a narrow `tab-host`, a
container query scales `--tab-padding-x` on direct children of `.tree-pane` and
`.preview-pane` continuously down to `--tab-compact-padding-x` so nested inline-size
containers inherit the resolved host-pane length and narrow sidebars or narrowed main
views keep adjacent tabs tight without jumping or re-wrapping as a divider is dragged.
`.tab-bar.nav-tab-bar` cancels `var(--tab-padding-x)` in its left padding so the first
tab’s label stays on `--pane-header-padding-x` across every width.

Files, Pulls, and Issues each keep their last selection and navigation scroll position.
A reader who switches to one from another tab returns to that tab’s saved destination,
or to its overview page on the first visit and after Home (`0`): `/view/` for Files,
`/pulls` for Pulls, and `/issues` for Issues.
Re-clicking the already-active Pulls or Issues tab returns from any detail page
(`/pull/<n>`, `/stack/<n>`, or `/issue/<n>`) to `/pulls` or `/issues` (matching the
sidebar’s active `Open`, `Closed`, or `All` state), resets a filtered or non-default
overview to the default `/pulls` or `/issues` list (preserving `?density=compact` when
set), and scrolls `#preview-pane` to top without pushing history when already on the
clean default overview.
While active on a detail page, the tab button carries a `data-tip-text` cue
(`"Show all pull requests"` or `"Show all issues"`). Pressing `P` or `I` while that tab
is already active keeps the current page and moves focus to the sidebar’s roving row
(`P` then `↓` or `I` then `↓`), while `U` (`header.parent`) navigates up through the
detail page’s `.view-header-eyebrow` breadcrumb (`[↑] owner/repo / Pull requests /` or
`[↑] owner/repo / Issues /`). A direct URL or a browser history step selects the tab
that owns the destination and reveals the item there, as every route to an item does
([Navigation Reveals the Item](#navigation-reveals-the-item)).

Switching to Commits always selects the newest commit, the top row, and shows its
detail, whether by a click, the tab’s shortcut, or a history step onto the tab’s own
entry; a return after reading an older commit lands on the newest again.
Only an address that names a commit, opened directly or reached by Back or Forward,
selects another. The selection waits for the first page of history, and for any check
under way of whether HEAD moved; when HEAD moved, the history is read again, a page of
the old one still on its way notwithstanding, and its newest commit is selected.
A check that gets no answer keeps the history the panel has.
The pane keeps what it showed until the commit is ready, so the switch paints no prompt
and no blank frame. The commit’s address replaces the tab’s entry, so Back returns to
where the reader was.
The list starts from its top, and the newest row becomes the list’s Tab stop.
A click leaves focus on the tab.
The tab’s shortcut moves focus to the newest row without scrolling the list, so `H` then
`↓` opens the next commit; when the newest row is not in the list yet, the tab holds
focus until the row arrives, unless the reader moves focus first.
An empty history selects nothing, and the pane says “No commits yet.”
Clicking Commits while it is already in front changes nothing.
The history is the revision the Files tab shows, under the same revision row, and a
revision chosen there reloads the page on Commits at its newest commit
([The Ref Selector](#the-ref-selector)). `static/git-panel.js` (`landOnNewestCommit`)
owns the selection; `tests/dom/git-commit-history-session.js` runs it.

### Cross-Tab Visual Stability and Shared List Pages

Switching between Files, Pulls, Issues, and Commits — or between sub-tabs within a view
— never blanks the reading pane, flashes a transient reload, or shifts shared chrome.

- **Staged atomic handoff.** Every main-pane route (files, folders, commits, `/pulls`,
  `/issues`, `/pull/<n>`, and `/issue/<n>`) retains the outgoing view’s DOM inert while
  the incoming view mounts off-screen in `.preview-file-stage` and commits only once its
  `ready` promise resolves (`static/pull-route.js`, `static/issue-route.js`). Outgoing
  list pages stop live work through `cancelPending()` without removing their DOM until
  the replacement swaps in, eliminating blank frames and two-step header or tab-bar
  height jumps.
- **Shared controllers and delayed refresh copy.** Both `/pulls` and `/issues` attach to
  their sidebar panel’s live controller for unfiltered default-sort queries and spin up
  a page-owned filtered controller only when search, facet filters, or non-default sort
  are active, so revisiting either tab paints cached rows, tab tallies, and facets
  synchronously with no redundant fetch.
  Transient `"Refreshing…"` text carries `.mb-delayed-loading` so fast local checks
  never flash.
- **One list-page chrome contract for Pulls and Issues.** Both `/pulls` and `/issues`
  build their page shell (`createListPageShell`), empty states (`renderListPageEmpty` ->
  `.mb-object-empty`, aligned to `--content-padding-x` plus `--reading-inset`), header
  line (`renderListHeaderLine`), sidebar total line (`renderListNavTotalLine`), and
  two-row filter toolbar (`mountListToolbar`: row 1 search and row density, row 2 filter
  menus and chips) through `builtin_plugins/github/github-list-chrome.js`. Unfiltered
  `/pulls` and `/issues` leave `.view-header-line` empty instead of duplicating the
  canonical `Open / Closed / All` counts already displayed in `.view-header-tabs` (while
  sidebar `.nav-metadata` bands continue to carry the repository total line).
  `.view-header-line` speaks only when a filter is active (bold `.summary-number`
  matching count) or a refresh is in progress.

`tests/test_tab_switching_and_list_parity_chrome.py` verifies empty-state geometry,
header/tally symmetry, toolbar height lock, zero blank frames, zero redundant `/issues`
revisit reads, and sub-pixel chrome stability across all tabs in headless Chrome.

The bar is as wide as the pane and sits under the identity it belongs to and over the
content it switches.
A use site does not pad, recolor, or re-letter it.
In the navigation, a pane too narrow for its tabs wraps the bar between them
([Navigation Toolbars Wrap](#navigation-toolbars-wrap)).
`test_every_tab_is_the_tab_primitive` holds the markup, the stylesheets, and the tokens.

### Home

**The folder icon and name at the top of the nav link to Home, and `0` goes there too.**
Either shows the served folder’s home view as a fresh load of `/view/` does, from any
tab and whatever the reader was doing.
A reader who has wandered off into a pull request’s Changes, a file’s Source, or an old
commit gets the page back as it first came up.

Home resets everything a fresh load decides:

- **The main pane.** Files comes to the front, and the served root is drawn at its
  default view, Overview.
  A root already shown at another view, such as Treemap, is drawn again.
- **Every tab’s place.** Files and Pulls forget their last destinations, and every panel
  forgets its scroll. So Pulls next opens its list of open pull requests, a pull request
  opened from it opens on Conversation, and Commits lands on its newest commit, as it
  always does.
- **The Files tab.** Every filter and Group by go back to their defaults, and the filter
  drawer closes with no menu open.
  The tree is drawn again from the server’s answer, with the folders a first paint opens
  and no row selected, at the top of its panel.
- **The Pulls list.** Every stack opens, every pull request’s changed files close, and
  the Tab stop goes back to the first row, so `P` focuses it there.
  The list is drawn from the rows it holds, with no request.

Each panel resets its own part: the tab controller calls every registered panel’s `home`
(`static/main-tabs.js`, `goHome`), so a panel added later says what a fresh load draws
in it rather than relying on Home to know.
Commits has none: a switch to it always lands on its newest commit at its top.

Home keeps what a fresh load would only fetch again, or keeps itself:

- **The caches.** Files, folders’ rows, pull request records, pull requests’ changed
  files, and the history already read stay in memory.
  This is why Home stays in the page rather than reloading it: a reload draws the same
  page from nothing, and the next open would wait on the network.
  A pull request’s changed files the list has read open at once when its row is opened
  again, with the folders in them as the reader left them.
  Home asks the server again only for what it draws: the tree, as a change of filter
  does, and the root’s view, as a return to Files does.
  `tests/test_folder_home_chrome.py` prints each request and its time.
- **Preferences.** The theme, the fonts, the text width, a folder overview’s rollup
  choices, and the diff layout are kept across a reload too.
- **History.** Home is the reader’s own open of `/view/`. It pushes one entry, none when
  Files already shows the root at `/view/`, so Back returns to where the reader was, and
  a pull request’s page writes its place into its entry first.

Home uses the shared frameless chrome trigger hover surface, hairline hover border, and
link-colored focus ring around the icon and name, matching the adjacent Info and
Metabrowser menu buttons without shifting layout.
The [source kind mark](#source-kind-marks) keeps its own tooltip.
The link’s accessible name is “Home:” followed by the visible name, including the ref
and commit for a pin without a mirror.
It stays a link to `/view/`, so a modified or middle click and its context menu do what
they do on any link.
A plain click, or Enter on it, stays in the page.

[Repository Details](#repository-details) opens from the adjacent chevron.

`0` runs the name’s own click path, from anywhere a shell letter works, and never in a
text field ([Keyboard Shortcuts](#keyboard-shortcuts)). `static/main-tabs.js` (`goHome`)
makes every tab forget its place and calls each panel’s `home`; `app.js` (`goHome`,
`resetFilesTab`, `homeTreeExpansion`, `openHomeRoot`) resets the Files tab and draws the
root, and `builtin_plugins/github/pulls-panel.js` (`home`) resets the Pulls list.
`tests/dom/preview-pane-state-session.js` (`goingHome`), pinned by
`cli-ui-file-lifecycle.tryscript.md`, and
`tests/dom/github-pulls-stack-groups-session.js`, pinned by
`cli-ui-github-pulls-stack-groups.tryscript.md`, run that on the production code.
`tests/test_folder_home_chrome.py` checks in headless Chrome that a click, `0`, and
Shift-0 leave exactly what a fresh load of `/view/` shows, from a pull request’s Changes
tab, the Pulls list with its Tab stop moved and a row’s changed files open, a file’s
Source view, Commits, and the root at Treemap.
It also checks that the pane never blanks on the way, that the tooltip survives the
click, and that the name is called “Home: <folder>”.

### The Main Page’s Focus Ring

**With the main page focused from the keyboard, a 2 px `--link` ring frames it, over
anything the page itself draws.** The ring is on the frame (`.preview-frame::after` in
`static/styles.css`), not on the scrolling pane: the pane’s own inset outline painted
under a positioned box with a ground of its own, so a pull request’s tab bar covered its
top edge. It takes no press, sits under KPress’s floating UI, and does not print.
`tests/test_nav_collapse_chrome.py` samples a painted pixel at its top edge over a
positioned band.

### Hiding the Navigation Pane

**A chevron at the start of the main page’s foot hides the navigation pane, and so does
the Backslash key.** The page slides left over the pane to fill the window, and the
chevron turns to point right; a second press slides the page back and shows the pane as
it was. Shift-Backslash, which types `|` on a US keyboard, does the same, as Shift
changes no key ([Keyboard Shortcuts](#keyboard-shortcuts)); the key is read by the
character it types.
On UK and German keyboards, the key in that position types `#`, which
opens Quick Search for pull requests in a GitHub repository.

Below 560 px, the navigation pane closes so the preview has the full width.
The chevron and Backslash still open it.
Widening the window restores the previous split and whether the pane was open.
The change on resize takes effect immediately.

The chevron is the shared disclosure chevron in an icon button
([Every Icon-Only Control Is the Same Control](#every-icon-only-control-is-the-same-control)),
muted at rest with the hover surface, pointing left at the pane it hides.
It fills the main frame’s gutter, before the content’s edge, on the shortcut strip’s row
at the foot: centered on the strip below its rule, the line the strip’s keys are on
across the divider, so it reads as the strip’s last control.
It is a target of Up’s size, and the divider’s resize reach stops above the row, so a
press anywhere in it hides the pane.
Every page has it in the same place, and it stays there while the pane is hidden.
The strip moves up when a row under it shows, the scan’s progress or a mirror’s
freshness, so `alignNavCollapseButton` in `static/app.js`, in the shell’s eager path,
measures the strip’s row from the first paint and gives `--nav-shortcut-row-top` and
`--nav-shortcut-row-height` to the chevron and the divider alone; set on their shared
container, each change restyled the whole open document.
The stylesheet places the chevron from them, the gutter’s `--content-padding-x`, and
Up’s size, `--view-header-up-size`, centering it in narrow and medium gutters and
clamping it near the divider once the gutter widens further.
It has no plate of its own, so the page’s edge and the pane’s shadow show through it;
only the hover surface fills it.
Holding Shift badges it with Backslash, over its inline end, as every icon button’s
badge sits.

The pane does not shrink.
Hidden, it leaves the layout, keeps its width under the frame, and is `inert`, so no Tab
stop or key reaches a control in it: `0`, the main tabs’ letters, and the filters’
numbers do nothing until it is shown, and focus in it moves to the main page.
Backslash stays live on the chevron, and closes a filter menu the pane held open as it
hides it. The frame keeps its full width for the whole slide and reflows once, at the
start of a hide or the end of a show, so a long document is laid out once per toggle;
the slide is a transform on the frame, which already carries one for KPress’s floating
UI. It takes `--motion-reveal`’s time and easing, and a press during a slide turns it
back from where the frame is, for the share of the time that distance is.
Under reduced motion the page moves at once.
The state belongs to the page and is not kept across a reload.

**With the pane hidden, a reading column is centered in the frame.** A column left at
the gutter put all the room the pane gave up at its end, beside the text, and the point
of hiding the pane is a calmer page to read.
A rendered document and a folder’s Overview sit in the middle of the pane, the same room
before them as after.
The document’s table of contents is part of that group.
A page with a top-level table in the Document view places the rail at the trailing edge
to make room for tables beside the reading column.
The header’s Up, icon, and title and the first tab move with the column, so the page
keeps one reading edge, and the eyebrow’s copy button, which is flush right, stays
there. A view whose body is not a column, source, a table, a diff, or a log, keeps the
gutter and the frame’s whole width.
Only in the wide band, a main view wide enough for KPress to dock a document’s table of
contents (`@container kpress-doc` in `markdown.css`): narrower, the card is nearly all
the pane holds, and with the pane shown every column starts at the gutter, as before.
The column glides to its place with the frame’s slide across both `--content-padding-x`
and `--reading-inset` changes, from where it was drawn, rather than jumping when the
layout changes, and moves at once under reduced motion.

A view opts in by stating its column’s width as `--reading-unit` on the main view’s
children; the shell turns it into `--reading-inset` (`static/styles.css`), which the
header’s rows, the tab bar, and the body add to their start.
The Markdown plugin (`markdown.css`) and the folder plugin’s Overview (`overview.css`)
state theirs.

`static/nav-collapse.js` owns it, and `static/shell-keymap.js` binds the key.
`tests/dom/key-reveal-session.js`, pinned by `cli-ui-nav-collapse.tryscript.md`, runs
both on the production code, the column’s glide included;
`tests/test_nav_collapse_chrome.py` measures the chevron’s place and the slide in
headless Chrome with real keys, and `tests/test_reading_column_chrome.py` where a
centered column lands and how it glides.

### Navigation Reveals the Item

Navigating to an item by any route shows it in the navigation pane.
The item’s tab comes to the front: Files for a file or folder, Pulls for a pull request
or one of its changed files, and Commits for a commit.
That tab’s panel then opens the folders or the stack that hold the item, selects its
row, and scrolls the row into view.
The routes are:

- Quick Search;
- a link in a document, a diff, a pull request’s page, or a commit;
- the address bar’s crumbs, and the page loading at an address;
- Back and Forward;
- a key that opens an item, such as `J` and `K` on a row or Control-N along a stack.

`static/main-tabs.js` holds the rule once, as `revealPlan`, and the one path every route
takes, as its controller’s `reveal`. That path brings the address’s tab to the front and
calls the panel’s own `reveal`:

- **Files:** `revealFileRow` in `app.js`.
- **Pulls:** `pulls-nav.js` marks the pull request in the list (`setCurrent` in
  `builtin_plugins/github/pulls-panel.js`), which opens a closed stack that holds it.
  An address the pull request’s page writes reveals its row only when it names another
  pull request (`revealPullAddress` in `app.js`).
- **Commits:** the panel reveals a commit from its own landing (`restoreCommitLanding`
  in `git-panel.js`), since it has to read history first.

Each exception has a reason:

- **Focus stays where the reader is.** No route moves focus.
  The panel selects and scrolls, and focus stays in the document, the diff, or the page
  the reader was reading, so its keys keep working there.
  A route that starts in the navigation, a row’s click or its keys, has focus there
  already and keeps it.
  A tab’s letter, `F`, `P`, or `H`, moves focus to the panel’s row, because that is the
  letter’s own command, not a reveal.
- **A tab’s button keeps the panel’s place.** A click on a tab, or its letter, returns
  to the tab’s last destination with the panel scrolled as the reader left it.
  The reader asked for the tab, not the item.
  Back and Forward reveal the item.
- **A step within the item shown reveals nothing.** This is a fragment, a line anchor,
  another view of the file shown, another tab of the pull request shown, or one of its
  changed files, clicked or walked with `J` and `K`. The list stays on the reader’s row,
  not the pull request’s. Opening the item shown again, as Quick Search does, reveals it
  again, opening a folder or stack the reader closed since, even after a tab’s button
  kept the panel’s place.
  The reveal call says so itself (`again`): no state carries it from one call to the
  next.
- **A long folder draws only the page that holds the item.** A folder draws its first
  200 rows and holds the rest behind a row that shows them 200 at a time.
  When the item is among them, the reveal draws only the 200-row page that holds it.
  The rows before that page stay behind a “Show N more” row above it, and the rows after
  it behind one below it.
  Pressing either row draws its next page where the row was, so the folder still reads
  in order. When the selected row is below the row pressed, as the revealed one is below
  the row above it, the rows below stay in place, so the selected row stays in view.
  Otherwise the page grows down from the row, as at the end of a folder, and focus goes
  to its first row: a reader reading down reads on into it.
  A reveal therefore costs one page however long the folder is.
  Drawing every page up to the item instead took 2.75 s for the last of 10,000 files,
  and the cost grew with the folder (`mountTreePageAt` in `app.js` records both
  measurements).
- **A file a filter hides is named, not drawn.** The Files tree takes the selection from
  whatever row had it, so no other row stays selected, and a note under its totals says
  “src/app.txt is outside this filter.”
  The tree does not grow a row for the file: a pinned row would mean refetching, and
  repainting, the tree as the reader moves.
  The note appears only when the tree can tell.
  That is when a folder above the file has no row, or the open folder that would hold
  the file lacks it. A file in a folder the reader closed gets no note.
  Under Group by, the file is looked for in its own section first, then in each other
  section.
- **A pull request the list does not draw moves the list to a filter that draws it.**
  Open and Closed hold only their state’s pull requests, and every list reads its
  windows from the newest, up to its display limit.
  A navigation to one that Open or Closed leaves out moves the list, as a reveal opens a
  stack the reader closed: to All, which holds every pull request, when All’s drawn rows
  reach it, so that a stack walk across open and merged pull requests stays on one list,
  and otherwise to the filter of its own state, which reaches as far or further.
  A navigation under All to one further down than All draws moves the list to its
  state’s filter the same way.
  Where it is comes from the catalog, by two one-row indexed reads: the pull request
  itself, and the newest, since no more pull requests than the difference of their
  numbers are newer than it (`readSought` in `pulls-panel.js`). The windows a list has
  read cannot say it: they do not tell an older pull request from one the filter leaves
  out, nor a catalog still being read from GitHub from one read to its end.
  While the catalog cannot say yet, the list stays and says nothing, and asks again at
  its next poll. One the catalog, read to its end, lacks is asked for again after a poll
  whose list says the catalog has read more, as it has when a pull request was opened
  since its last read, and placed then; an unchanged catalog is not asked again.
  A catalog that starts again, for a new reader or source, has not said what the old one
  lacked, so the list says nothing of it until the new one can.
  The list a navigation moved to reveals the row at the first read that brings it,
  though its first read failed.
  When the list moves while focus is on one of its rows, the revealed row takes focus,
  unless the reader has moved focus out of the list by the time it arrives.
  A filter the reader picks while a pull request is shown is theirs: the list says
  nothing of a pull request it leaves out, since the filter’s chip says what it holds,
  and a note that a filter leaves a pull request out reads as a row gone missing.
  The list reads on for the pull request, up to its display limit, and reveals it when
  it arrives. Only one the list still cannot show is named under its band: one further
  down than the list draws, “#8 is not among the pull requests loaded.”, or one the
  catalog, read to its end, lacks, “#8 is not in this list.”
  (`outsideText`). A page the reader scrolls in keeps the note until the page that
  brings the row.
- **A commit outside the history read is not chased.** Commits reads history from the
  newest commit, 250 commits a page.
  A commit’s address reveals its row once the pages read hold it, so the first page’s
  commits are always found.
  The list does not page further for an older commit, or for one on no branch the
  history walks. The pane shows that commit with no row selected, because paging the
  history for one row costs a request a page.
- **A file at a pinned revision is the served tree’s.** A page serving a pinned revision
  shows that revision’s tree in Files, and a file reveals there like any other.
  A file a commit’s address names (`/commit/<rev>/<path>`) belongs to the commit.
  It reveals the commit in Commits and leaves the Files tree alone, because that tree
  lists the served source, not that commit’s.

`tests/dom/nav-reveal-session.js`, pinned by `cli-ui-nav-reveal.tryscript.md`, runs the
rule, the tabs, the Files tree’s reveal, and the Pulls list’s on the production code.
`tests/test_nav_reveal_chrome.py` checks in headless Chrome, after each route, that the
row is in the tab in front, selected, and in view, and that focus has not moved to the
navigation.

### Navigation Toolbars Wrap

**A navigation toolbar that its pane is too narrow for wraps between its controls.
Nothing in it is cut, scrolled out of reach, or cut short.** The pane drags down to its
narrowest supported width, and the system font set’s face is wider than the default
one’s, so no toolbar can promise one line.

The rule covers every toolbar in the navigation: the Files filter row, the Commits
toolbar (`Show merges`), the Pulls and Issues filters, and the tab bar over them.
The Files, Commits, Pulls, and Issues rows are one primitive, `.nav-toolbar-row` in
`static/styles.css`, which any plugin whose toolbar stands in the slot gives its row.

- **One line while it fits.** A toolbar whose controls fit one line is that line, and
  the toolbar slot’s height, `--nav-toolbar-height`. A toolbar wraps only when its
  controls do not fit, and never adds space when they do.
- **Where it breaks.** Between controls, in their order, each line as full as it can be,
  so a control moves down only when it must.
  The Files filters start with Group by.
  A mirror or checkout shows the [revision row](#the-ref-selector) above the filters,
  directly below the tabs.
  The trailing group, which takes the line’s end with an auto margin, moves down whole
  and stays right-aligned: Clear and the chevron on Files.
  The Commits tally breaks between its phrases, “12,345 commits”, then “begun 1y ago”,
  and the tab bar between its tabs.
  A segmented group in the cluster layout (below) is the one exception: it is one
  control drawn over several lines, and what follows it starts a line of its own.
- **Line spacing.** A row’s lines are `--nav-toolbar-line-height` tall, a chip’s height,
  and `--nav-toolbar-gap` apart.
  That is also the gap between controls along a line and above the first line and below
  the last, so a wrapped toolbar is a grid of one spacing and reads as one toolbar, and
  it grows by a line and a gap for each line it adds.
  Every control is one line tall: a shorter one is centered in a line’s height, and a
  taller one, such as a `.btn`, is held to it, so no line is cramped and none stands
  taller than the rest.
  An open drawer’s controls wrap on the same gap and are one line tall too, Show
  ignored’s checkbox centered in its line, and a closed drawer adds nothing under the
  lines. The Commits tally is text, so its lines are its line height apart,
  `--nav-metadata-line-height`, as any metadata line’s are; a tab is its own line, so
  the tab bar’s lines are a tab’s height apart.
- **A segmented group.** One that its whole line cannot hold joined takes the cluster
  layout until it can ([Groups Or Dropdowns](#groups-or-dropdowns)); whenever its line
  holds it joined (including Pulls and Issues `Open | Closed | All` choosers at the
  default pane width), it renders as one joined outer pill with hairline interior
  dividers and zero gap between adjacent segments.
  Whether it fits is measured on a copy in the joined layout against the row’s true
  content width (never double-deducting `.nav-toolbar` padding), so the answer at one
  width is the same whichever layout the group shows, and the two cannot alternate near
  the break. A change to its text, or its toolbar shown again on its tab, is fitted
  before it paints, and a change of size in the next frame, which a drag across the
  break shows for one frame.
- **Keys.** Wrapping keeps the controls’ order, so reading the lines top to bottom meets
  them in their Tab order, and their keyboard numbers stay theirs.

The width from which each toolbar is one line, in both font sets, and the widths at
which the Pulls Show group is joined, are measured beside the rules in `styles.css`. At
the narrowest pane, with a filter set, the Files row is three lines: Group by, then Show
ignored, then Clear and the chevron.
`tests/dom/nav-toolbar-wrap.mjs` holds a toolbar to this rule at every width from the
narrowest pane up, in both font sets: `tests/test_files_tab_chrome.py` the Files row in
each Group by and filter state, with its numbers, Tab order, and drawer at the
narrowest; `tests/test_github_pulls_stacks_chrome.py` the Pulls filters with three- and
four-digit tallies, and the Show group’s two layouts, its observers, the tab shown again
after the pane narrowed behind it, and their disposal; and
`tests/test_nav_metadata_chrome.py` the Commits tally and the tab bar.
`tests/dom/filter-controls-behavior.js` holds the fit and its observers’ lifecycle
without a browser.

### Navigation Metadata Line

Under each main tab’s toolbar, a line or two says what the list below holds and how
current it is: the Files totals, “12,797 files” / “413.8 MB” (count left, byte total
flush right) over “248,189 ignored” / “10.1 GB”, and the filter’s remarks under them;
the Commits tally, “10,044 commits begun 1y ago”; and the Pulls count, “381 pull
requests · 12 open”.
Pulls operations use the separate [status area](#operational-status); incomplete results
carry a content advisory beside the list.
All of them are one component, `.nav-metadata` in `static/styles.css`. They were three
recipes, and the reader saw it: 13px text 6px under the Files filters, 13px text centred
in the Commits slot, and 12px muted text with no space above it under the Pulls filters.

- **Type.** `--nav-font-size`, the navigation column’s list size
  ([Type Scale](#type-scale)), in regular weight and `--text` ink, line height
  `--nav-metadata-line-height`, and tabular numerals, so a count that grows while it is
  counted does not jitter.
  A remark on the line above it, such as a filter’s count, adds `.nav-metadata-note`,
  which mutes it and changes nothing else.
  Inside a line, spans carry only what they mean: the gitignored half is muted, an age
  is the [age primitive](#age), a repository name is `.repository-name`, and a count’s
  number is bold, `.summary-number`
  ([Count Summaries Bold Their Numbers](#count-summaries-bold-their-numbers)).
- **Box.** The navigation column’s inset, `--pane-header-padding-x`, and
  `--nav-metadata-padding-y` above and below, with the band’s rule,
  `--nav-metadata-rule-width`, under it.
  The padding is derived from the slot’s height, the line height, and the rule, so one
  line of it is exactly the toolbar slot’s height; any future tab with no toolbar of its
  own can place its `.nav-metadata` line directly in the slot and keep identical
  vertical spacing. Consecutive lines are one band: padding above the first, below the
  last, and one rule.
- **Placement.** Every line stands in the fixed chrome over its panel, never in the
  panel’s scroller, so it stays in view while the tree or the list scrolls, and its rule
  runs the pane’s full width, as the tab bar’s and the toolbar’s do.
  On Files, Commits, Pulls, and Issues, the lines sit in a band of their own directly
  under the toolbar, `.nav-metadata-band`, which the shell draws under each toolbar, the
  tab fills, and which shows only while its toolbar does.
  The scroller reserves its scrollbar’s gutter (`scrollbar-gutter: stable`) and clips
  what it holds at its padding box, so a line inside it ended its rule a gutter short of
  the pane’s edge, by `--scrollbar-width` (`static/styles.css`), at every pane width.
  While the panel says it could not load, the band gives way to that alert, as the lines
  went with it when they were the panel’s; they show again with the next list.
  The cost, accepted: a line that comes or goes while the reader has scrolled, such as a
  recency window’s note that its list may be out of date, moves the scroller’s top and
  the rows with it, by a line’s height.
  In the scroller, scroll anchoring held the rows still.
  Holding them from the band takes a script that watches the band’s height on every
  page, which the move out of the scroller did not add to the shell’s startup scripts.
- **Spacing.** `--nav-metadata-gap` between a line’s items and between the words of an
  item built of spans, about a word space and a half.
- **Pending.** A figure still being counted is the pending tally inside the span its
  figure will fill, so it sits across the middle of the line, where the text will.
  On Commits the server ships it so, and the tally replaces it in place.
- **The Files totals.** The tracked count is the first line and the gitignored count a
  line of its own under it, each placing its count on the left and its byte total flush
  right on the same baseline (without `+` or parentheses), with the byte totals styled
  by the shared `.size` / `.size-large` size hue (`MetabrowserFormatters.sizeClass`,
  dimmed by `--dimmed-content-opacity` on the ignored line to match ignored rows below).
  Each is one line in every pane: in a pane too narrow for it, its size is cut short at
  its end, as “10,000 ignored 1001.4 MB” is at the 180 px minimum, never wrapped, and
  its whole phrase is its tooltip, which the shell shows only while it is cut
  ([Tooltips Add Information](#tooltips-add-information)). So the band’s height is
  decided by whether it has the ignored line, never by the figures’ lengths.
  The shell inlines the root’s totals with its first rows (the root’s own entry carries
  them, so they cost nothing to read), and the band paints at its settled height in the
  first frame: two lines for a folder with something ignored, one for a folder with
  nothing ignored. A shell drawn before the walk finished the root cannot tell whether
  anything is ignored, so its band holds the ignored line with the shell’s pending
  placeholder (`.tally-pending`), shown only after the quiet period
  (`.mb-delayed-loading`), with its figures pending, and the count fills the held line
  in place. Once the root’s entry has totals, the line is drawn from them only, and every
  root upsert brings them current.
  The server’s tally, its pass over every file, fills the line only while the entry has
  none, and never with a provisional answer: mid-walk it can say “nothing ignored yet”
  of a folder whose ignored files the walk has not reached, and a tally answered after
  an upsert is older than it.
  A page keeps the ignored line once it has drawn it: when the totals say nothing is
  ignored, the line says so, “No ignored files”, in the same box, rather than go away
  and move the tree. A reload of that folder draws the one-line band.
  A folder that gains its first ignored file while it is open gains the line; that is
  the folder changing, not a count arriving late.
  The [Files totals layout record](project/qa/qa-2026-11-16-files-totals-layout.md)
  holds the measurements.
- **Height.** Each line reserves its own line box before anything arrives.
  While a line’s text fits the pane, a pending tally, a count still being taken, and a
  settled one are one height, and the Pulls lines are one height from loading through a
  failure. Text wraps only when it is longer than the pane, and then the band grows by
  the lines it needs: a Pulls remedy, which keeps its whole command, as the pull request
  header’s does, and the Commits tally in the toolbar slot, between its phrases, the
  slot growing with it ([Navigation Toolbars Wrap](#navigation-toolbars-wrap)); at the
  default pane width the remedies for an unreachable GitHub, a gh that is not signed in,
  and a missing gh each take a second line.

The built-in Pulls tab uses the class; its stylesheet lays out only the lines’ spans.
No stylesheet but the component’s sets anything on a line element beyond how a long word
in it breaks. `tests/test_nav_metadata_line.py` holds the markup and every shipped
stylesheet to that, however a rule is scoped.
`tests/dom/tree-summary-line-session.js` records what the Files line says in each state,
the held ignored line and “No ignored files” among them, and runs the reducer the shell
draws it from, `createRootTotals` in `static/navigation.js`, through what reaches a
page: a provisional tally, a tally older than an upsert, a Git revision.
`tests/test_files_totals_stable_chrome.py` records, in Chrome, every frame of the
navigation from the document’s start to settled, for a folder with ignored files and one
with none, with the tally answered at once and held, in both themes, in the default pane
and the narrowest, with the shell’s inlined totals taken out, and with a provisional
first tally; and reads each line’s tooltip, which shows only while the line is cut.
`tests/test_nav_metadata_chrome.py` measures, in Chrome, at the default pane width and
at one wide enough for every text: the Files totals settled, pending, counting,
filtered, with the outside-filter note, and with the stale recent-files note; the
Commits tally settled, as the server ships it pending, and failed; and the Pulls lines
loading, updated, unreachable, signed out, and with no gh; and the Pulls lead count cut
short with its state tally visible in a narrow pane.
It also holds every section rule on Files, Commits, and Pulls, the tab bar’s, the
toolbar’s, and the band’s, to the pane’s full width, at the narrowest pane, the default,
and a wide one, with the content under them overflowing its scroller and not.

### Section Headings

The title of a section in a stack is `.section-heading`: the tab bar’s uppercase, bold,
tracked sans grammar at `--body-font-size`, over a neutral rule.
`--section-heading-divider-gap` sets the space between its content and the rule, so the
rule is equally close to a heading with or without a disclosure control.
A section heading sits directly on the page ground (`--bg`) over its bottom rule—never
inside a shaded card background or an extra surrounding border—and a collapsible heading
uses a transparent, borderless `button.section-disclosure-trigger` inside the heading so
no operating-system button box appears around the title.
A use site owns the space around the heading, and the type and the rule stay with the
primitive. Overview’s panels and a pull request’s sections carry it, and
`test_section_headings_and_fold_expanders_are_primitives` holds it.
A heading that counts its section sets the count beside its name
([Heading Tallies](#heading-tallies)), as Review comments does.

Separate unrelated concepts into distinct titled `.section-heading` sections rather than
grouping them inside one box—for example, `Releases` sits in its own collapsible section
with a `.heading-tally` and full list, separate from a two-column `Branches` and `Tags`
ref section. Everywhere branches and tags appear outside the navigation chooser, reuse
`mb.refChip`
([Branch Chips](project/architecture/arch-interface-git-history.md#branch-chips)) and
its uniform ref menu rather than ad-hoc “View branch” or “View tag” buttons.

**Section-level dividers.** Horizontal divider rules belong only at top-level section
headers, never above or below sub-section headings or secondary rails inside a section.
Sub-section headings that introduce a multi-row list and drill-down link still use
`.section-heading` (`<h3>`, `--body-font-size`, `--text`, `border-bottom: 0`) regardless
of column width; muted `--label-font-size` labels are reserved for inline key/value
metadata.

**Heading-plus-action rows.** Pair a `.section-heading` (with optional `.heading-tally`)
and a trailing drill-down link or control inside `.section-heading-row` (or a
`flex-wrap: wrap` heading container).
Both sit on one baseline when the column is wide enough and wrap cleanly onto two lines
when it narrows (such as the 15 rem companion rail or split digest columns); neither
flex child sets unclipped `min-width: 0` over `white-space: nowrap`, so tallies and
trailing links never collide or truncate beside each other
(`test_section_heading_rows_wrap_and_never_collide` and
`tests/test_repo_pulse_chrome.py`).

### Overview Summarizes Peer Tabs

Every summary section on `Overview` (`O`) is a briefer, collapsible projection of a peer
detail tab (`Activity`, `Contributors`, `Commits`, `Pulls`, `Issues`, and `Treemap` /
`Files`), built from the same visual primitives, tokens, and tallies rather than a
separate simplified component.
That keeps key facts concise above the fold while the `README` starts immediately below,
and ensures drilling into any peer tab feels like expanding the same surface.

**Uniform preview cap.** Every preview list on `Overview` (`Top Contributors`,
`Recent Branches`, `Releases`, and `Recent Activity`) shares `OVERVIEW_PREVIEW_LIMIT`
(`src/metabrowser/settings.py` and
`src/metabrowser/builtin_plugins/folder/repo-pulse-panel.js`) so peer summary lists stay
visually balanced above the `README`.

### Activity Events and Overview Highlights

Repository activity rows on the `Activity` (`Y`) tab and `Overview`’s `Recent Activity`
panel share one verb-first vocabulary and progressive-disclosure contract so every
density stays faithful to Git and GitHub without dumping low-level ref plumbing into
tight previews:

- **Single-source verb-first grammar:** Event titles name the subject alone (never
  baking verbs into `title`), while one shared descriptor table (`CANONICAL_EVENT_VERBS`
  / `describeEventVerb` in `src/metabrowser/updates/verbs.py` and
  `src/metabrowser/builtin_plugins/folder/pulse-digest-rows.js`, re-exported by
  `activity-model.js`) maps each canonical `kind` and `detail` refinement to its inline
  verb phrase, compact verb badge, host OKLCH tone token, elevation tier (`1`, `2`, or
  `3`), and semantic glyph (including `gitMerge` with its upper-right completion
  checkmark). Issue and pull-request rows display the shared compact `[💬 N]` comment
  tally (`messageSquare` glyph and tabular numeral, hidden when zero).
- **Pre-collapsed `Associated events (N)` disclosures:** On the `Activity` tab, subsumed
  lower-level events (release tags, merge commits, head-branch creations and deletions,
  and stack member pull requests) sit behind a pre-collapsed `Associated events (N)`
  disclosure button placed outside the row link so keyboard (`ArrowRight`/`ArrowLeft`)
  and pointer toggles never trigger row navigation.
  Inline `associated` rows paint synchronously when complete and fetch
  `/api/updates/item` on demand when truncated; stack rows list member pull requests
  directly and fold transitive commit and ref plumbing beneath a nested disclosure.
- **Tier-1 and Tier-2 Overview highlights:** `Overview`’s `Recent Activity` panel
  filters `/api/updates` through `selectOverviewEvents`
  (`builtin_plugins/folder/repo-pulse-panel.js`) up to `OVERVIEW_PREVIEW_LIMIT` rows,
  prioritizing Tier-1 workflow milestones (stacks landed and opened, releases, pull
  request lifecycle and reviews, issues, and comments) and standalone Tier-2 Git events
  (direct commits, unsubsumed tags, pushes) in newest-first chronological order while
  suppressing Tier-3 ref plumbing (`branch-created`, `branch-deleted`, `force-push`,
  `ref-moved`) whenever higher-level events exist, falling back gracefully on local-only
  repositories. Single-line rows preserve actor avatar `<img>` nodes across repaints and
  align badges, entity refs (`Stack #N`, `#N`, tag chips, short SHAs), ellipsized
  titles, comment tallies, actors, and ages on one optical centerline.

### Spread Complementary Information Across Wide Panes

This layout rule applies across **every tab and view**, not only `Overview`. Mirroring
`File Overview`’s wide-pane horizontal placement of the file-type legend beside its
file-type bars and treemap, any tab or surface that shows complementary panels, legends,
tallies, charts, lists, or detail panes should use `@container` breakpoints judiciously
so relevant information spreads horizontally on wide panes rather than leaving empty
margins or forcing unnecessary vertical scrolling, while stacking cleanly on narrow
panes:

- **Wide panes:** float legends, metadata rails, companion charts, paired lists, and
  master-detail panes side by side whenever horizontal room improves scanning—for
  example, aligned companion right rails on `Overview` (`Repo Summary` About with recent
  releases, `Files Summary` legend, `README` TOC), Markdown documents (`TOC`), and
  GitHub `Pull Request` and `Issue` pages, side-by-side `Top Contributors` and
  `Recent Branches`, single-row KPI strips, side-by-side commit-cadence and weekday
  charts, two-column `Branches` and `Tags`, side-by-side `Contributors` directory and
  hairline-separated profile panel, and wider X-axis tick density on timelines.
- **Narrow panes:** stack those same pairs vertically with zero horizontal clipping and
  no nested scrollboxes.

### Companion Rails

Right-placed companion surfaces belong to one of three explicit layout families:

- **Reading-column companion rails** (Markdown document `TOC`, Folder `Overview`’s About
  rail, File Overview legend, and `README` `TOC`, and GitHub `Pull Request` and `Issue`
  metadata rails) share one geometry and vocabulary contract anchored on
  `static/styles.css`’s `--companion-rail-width`, `--companion-rail-gap`,
  `--companion-rail-span`, `--companion-rail-padding-start`, and
  `--companion-rail-padding-end` tokens at `@container kpress-doc (width >= 70rem)`:
  - **Anchored beside the reading column, never stranded:** the rail sits in an in-flow
    second grid track `--companion-rail-gap` to the right of the reading column (never
    `position: absolute`, never pushed across an empty viewport void), caps the main
    track against `--companion-rail-span` so wide `--doc-max-chars` settings never
    overflow `#preview-pane`, declares `--reading-unit` so the column and rail center
    together when the navigation pane is collapsed, and paints immediately with no
    wide-band fade-in animation.
  - **Shared visual vocabulary with domain-appropriate structure:** each rail keeps the
    structure and weight hierarchy its domain calls for (nested outline links in a
    `TOC`, swatch shares in `File Overview`, release chips and ages in `Overview` About,
    and reviewers, status badges, assignees, milestones, relationships, and participants
    on Pull Requests and Issues), while drawing every heading (`.companion-rail-heading`
    for key/value facets, `.section-heading` without a rule for drill-down lists),
    badge, actor identity, and weight from the shared design tokens, on `--bg` with
    whitespace separation and zero inter-section horizontal rules.
    Empty read-only rail sections are omitted, except one whose content has not been
    read, which says so; `Labels` stay canonically in `.github-pull-header`.
  - **Narrow panes:** below the wide band, a collapsible metadata rail sits at the top
    of the body band (aligned to `--content-padding-x`) as a flat, borderless disclosure
    on `--bg` with `.section-disclosure-trigger` (no shaded box or duplicate native
    marker) and expands into a compact wrapping grid.
- **Wide-dashboard master-detail inspectors** (such as `Contributors`’ profile panel)
  live inside `--content-wide-max-width` with a wider detail track separated by a single
  calm `--viz-border-subtle` hairline.
- **Peer two-column dashboard bands** (such as `Pulse`’s paired charts and `Branches` /
  `Tags` columns) split `--content-wide-max-width` horizontally on wide containers and
  stack vertically when narrow.

### Content-Independent Vertical Spacing

Vertical spacing between a page’s header, tab bar, and body is invariant with content
length. Because `#preview-pane` is a column flex container and `.content-body` sets
`flex: 1`, a full-height `.content-body` host must never turn its outer page stack into
an unanchored CSS Grid whose implicit `auto` rows stretch across spare viewport height
on short pages. Multi-column body/rail grids live on an inner band with
`align-content: start` (`tests/test_companion_rail_chrome.py` and
`test_companion_rails_and_vertical_rhythm_share_one_contract` hold these invariants).

### Scrollbars

Every scrollable surface in the app—the navigation column, preview panes, menus,
popovers, dialogs, tables, diff panes, source and code blocks, and KPress embedded
inserts—shares one unified geometry owned by `static/styles.css` through the
`--scrollbar-width`, `--scrollbar-thumb-rest-width`, `--scrollbar-thumb-border-width`,
`--scrollbar-thumb-radius`, `--scrollbar-thumb`, `--scrollbar-thumb-hover`, and
`--scrollbar-thumb-border` tokens, paired with `static/scrollbar-hover.js` (loaded in
the deferred `shell-tools` bundle with zero eager startup bytes).

- **Transparent fixed track, hover-expanding inset pill thumb.** Every scroller reserves
  the same `--scrollbar-width` transparent native track so hovering or leaving never
  shifts layout (`ΔclientWidth = 0`). At rest, the visible pill thumb reads at
  `--scrollbar-thumb-rest-width` (`3 px`) hugging the outer edge inside a transparent
  `content-box`-clipped border while keeping the full `--scrollbar-width` track as its
  native pointer hit target.
  When the pointer enters any overflowing scroller’s track or its inward approach zone
  (`HOVER_SLOP_PX` in `static/scrollbar-hover.js`), `static/scrollbar-hover.js` animates
  the registered `@property` `--sb-v-open` or `--sb-h-open` (`0 → 1`) via WAAPI
  `Element.animate()`, smoothly expanding the pill inward to
  `--scrollbar-width - 2 * --scrollbar-thumb-border-width` (`8 px`, with exact
  semicircular caps at 1× and 2× DPR) and collapsing smoothly back on mouse-away.
  `.resize-handle` keeps its pointer hit box on the divider and into the main frame’s
  left gutter rather than overlapping `.tree-content`’s thumb.
  A direct-child firewall (`[data-sb-v] > * { --sb-v-open: 0; }`) stops inheritance at
  depth 1 so nested scrollers stay isolated and style recalc stays sub-millisecond on
  large diff trees. Dragging a thumb (only locked on `pointerdown` inside the native
  track itself) keeps the bar expanded until pointer release even if the cursor drifts
  past the viewport edge; `prefers-reduced-motion: reduce` snaps immediately; and
  `:root:not([data-sb-js]) *::-webkit-scrollbar-thumb:hover` provides a pre-load
  fallback before `shell-tools` arrives.
- **Engine gating and KPress parity.** In Chromium and WebKit, any non-`auto`
  `scrollbar-width` disables `::-webkit-scrollbar` and falls back to the engine’s wider
  classic thin bar. `static/styles.css` therefore gates standard `scrollbar-width: thin`
  and `scrollbar-color` inside `@supports not selector(::-webkit-scrollbar)` (for
  Firefox) and resets KPress’s `scrollbar-width: thin` rules on embedded code, table,
  math, diagram, tab, and annotation scrollers back to `auto` inside
  `@supports selector(::-webkit-scrollbar)` so KPress inserts inherit the same slim bar
  everywhere KPress renders.
- **Stable gutters and intentional hides.** Primary panes (`.tree-content`,
  `.preview-pane`, and `.network-status-body`) reserve their gutter with
  `scrollbar-gutter: stable` ([Regions Keep Their Boxes](#regions-keep-their-boxes)) and
  pair it with `overflow-y: scroll` inside `@supports selector(::-webkit-scrollbar)` so
  WebKit and Chromium always reserve the custom `::-webkit-scrollbar` width whether
  overflowing or not while transparent tracks paint nothing when idle; Firefox retains
  `overflow-y: auto; scrollbar-gutter: stable;`. Surfaces whose scrollbars are
  intentionally hidden—the wide-band docked KPress table of contents
  ([Embedded Document Navigation](#embedded-document-navigation)) and the horizontal
  network-status tab strip—pair `scrollbar-width: none` with
  `::-webkit-scrollbar { display: none; }` so both engine paths keep them hidden while
  the narrow overlay table-of-contents drawer retains its slim visible bar.
- **Forced colors.** Under `@media (forced-colors: active)`, `--scrollbar-thumb`,
  `--scrollbar-thumb-hover`, and `--scrollbar-thumb-border` map to system colors
  (`ButtonText`, `Highlight`, and `Canvas`) with explicit `background-color` rules
  (avoiding `color-mix()` over system keywords) so thumbs stay high-contrast without
  expanding past their inset.

`tests/test_scrollbars_chrome.py` verifies the unified scrollbar gutters, hover
expansion and collapse with zero layout shift, nested isolation, reduced motion, hidden
exceptions, KPress overrides, and forced-colors tokens against production stylesheets
and `static/scrollbar-hover.js` in headless Chrome;
`tests/test_scrollbar_hover_session.py` exercises the exact production state machine
browserlessly; `apps/macos/Tests/ShellCoreTests/HeaderLayoutWebKitTests.swift` verifies
stable WebKit gutters and Files nav right-edge alignment across overflow transitions;
and `tests/test_reserved_chrome.py` and `tests/test_kpress_print_contract.py` pin the
stable-gutter and docked-TOC rules.

## Overlays, Menus, and Dialogs

“Overlay” describes shared placement and lifecycle, not accessibility semantics.
Every overlay chooses a content pattern and uses that pattern’s role and keyboard model.
“Popover” is likewise a visual description, not an ARIA role; do not use it to blur the
difference between a tooltip, menu, and dialog.

| Pattern | Purpose and semantics | Focus and dismissal |
| --- | --- | --- |
| Tooltip | Supplementary, non-interactive text with `role="tooltip"`; cannot contain essential guidance or controls; anchored to the element it describes and fixed once shown | Opens for pointer hover; closes on pointer leave, any focus transition, or Escape; keyboard focus never opens it |
| Anchored popup | A menu, listbox, or other pattern anchored to a trigger or pointer; the content role defines its semantics | Uses that pattern’s focus model; closes on Escape and outside interaction |
| Modal dialog | A labelled task or information surface with `role="dialog"` and `aria-modal="true"` | Moves focus inside, contains Tab, makes background content inert, and closes through Escape, an explicit control, or the scrim |

A compact surface can still be a modal dialog.
Help is a dialog because it contains a link and controls and temporarily owns focus; it
is not a tooltip or menu.

### One Tooltip, and It Is Ours

The app has its own tooltip: anchored to the element it describes, styled, themed, and
on the app’s timer. The browser’s native `title` is a second tooltip system, and a
surface carrying both shows the reader two tooltips side by side on different timers, so
the rule is enforced rather than remembered.

**No `title` attribute, no `.title =` assignment, and no `setAttribute("title", …)`,
anywhere the app owns the markup**: browser sources, built-in plugins, and the HTML the
server renders. `devtools/check_tooltips.py` fails the build on one, and runs in
`make lint`. Its exemption list names each exception and why: an iframe’s accessible
name, a rendered document’s own links and embeds, and a link whose card’s code did not
load, which gets back the title its author wrote.

| Need | Use |
| --- | --- |
| A short string | `data-tip-text="…"` |
| Rich content: counts, sizes, several lines | `MetabrowserTooltip.show(html, anchor)`, or `mb.tooltip.show` from a plugin |
| A link in authored text, in-app or to another site | The link card: register the link through the SDK, `metabrowser.previewLink` ([Tooltips on Links](#tooltips-on-links)) |

**A tooltip reads at body size**, `--tooltip-font-size`, and so do its subordinate
lines, which set no size and read at the tooltip’s: a file’s size and age under its name
are secondary metadata, muted, at the size of the text they accompany
([Type Scale](#type-scale)). The tooltip’s size may not be spelled as another token or
as a literal, and its lines may not set one.
Pointing a tooltip at `--ui-small-font-size` (the size of chips and controls) makes its
size a side effect of a decision about chrome, so the next adjustment to small chrome
text moves every tooltip with it.
A tooltip is prose the reader has stopped to read.
`devtools/check_tooltips.py` holds this alongside the rule above.

**A tooltip’s text stays inside it.** A long path or file name has no space to break at,
so every line of the tooltip may break anywhere (`.custom-tooltip` in `styles.css`), and
a name breaks anywhere already (`.tip-name`). `tests/test_treemap_containment_chrome.py`
holds it on a name with no break in it.

KPress’s own tooltip inside an embedded document is not this tooltip and keeps its own
ramp; see the note beside the radius bridge in `styles.css` for why the app flattens
KPress’s radii but not its type scale.

`data-tip-text` is read by a delegated pointer listener on the document, so it works on
markup that does not exist yet, including a plugin’s.

### Tooltips Add Information

**A tooltip says something the reader cannot already see, or it is not there.** A
tooltip that repeats visible text is a second copy of what the reader just read,
appearing under the pointer on its own timer, and it is removed.
A tooltip earns its place by one of these:

| Reason | Examples |
| --- | --- |
| The name of a glyph-only control or mark | Copy, print, the parent folder’s arrow, the theme and font segments, the filter drawer’s chevron |
| What a letter, badge, or color abbreviates | A Git file’s status letter, a compression badge, a front-matter error |
| The exact value behind a rounded or relative one | An age’s exact time on the pull request page; a tree row’s exact date, a folder’s other total, and the exact bytes of a size its chip rounds |
| What a control does that its words do not say | The ref selector’s “Switch branch or tag”, the HTML preview’s “Open as full page” (its own tab, still sandboxed), a View file control’s commit, a fallback layout’s reason |
| The whole of something cut short | A chip’s full name, a crumb’s own name, a diff file bar’s path, the page title past its two lines, a pull request header’s Diff summary with its breakdown cut short |

**The Pulls column has none.** A pull request’s row, a stack’s row, and their parts
carry no tooltip: the state icon’s name, a stack place’s stacks, and a stack row’s
counts are their accessible names, and the age’s exact time and a title cut short are on
the page the row opens.
A pull request’s changed files under its row keep the tooltips the tree gives a file:
its full path when its row shows only its name, “not in this comparison”, the name it
was renamed from, and what a folder’s sums leave out, the counts alone.

**Restating is not adding.** A “Show ignored” check, in the Files filter drawer and a
folder’s rollup, has no tooltip, as its label says it; nor has the treemap’s parent
button, which shows the folder it opens; nor a merge’s arrow, beside the two names it
would restate; and a crumb’s tooltip is its own name, cut short, not the path the trail
already shows. A Files tree row’s tooltip leaves out what the row shows: its name, and
the size or file count its chip holds, where the chip shows it exactly, as it does a
count and a size under 1,024 bytes.
It gives the exact date, a folder’s other total, and the exact bytes of a size the chip
rounds, “1,234 bytes” where the chip reads “1.2 KB”.

The shell holds the repeat case.
A `data-tip-text` that is its element’s own text, in any case and spacing, shows only
while that text is cut short, by an ellipsis or a line clamp, so a surface may give an
ellipsizing element its full text as a tip and the reader sees it only when the ellipsis
hides some of it (`tipAddsInformation` in `static/app.js`). A tip that is the text of a
box inside the element, as a changed file’s row holds its name beside its status letter
and counts, shows only while that box is cut short.
When a ref chip displays a compacted `displayLabel`, its `data-tip-text` stays the full
ref name, which differs from the visible label and therefore always appears on hover—and
`mb.mountRefMenus` in `static/plugin-sdk-views.js` mirrors that `data-tip-text` onto the
sibling `.git-ref-menu-hit` overlay only when its underlying chip is compacted,
ellipsized, or clipped by its row.
`devtools/check_tooltips.py` fails a literal tip that is its element’s literal text.
`tests/dom/github-pulls-stacks-chrome.mjs` checks the shell’s rule in Chrome, through
the document’s own listener and the tooltip it shows, on a changed file’s row among
others, and checks that the Pulls column carries no tip.

### Tooltip Input Modality

**Navigation tooltips are pointer-only.** Keyboard focus already communicates the active
row or control through focus treatment, selection state, its accessible name, and the
content it opens.
A tooltip must not cover that content or repeat it merely because focus
moved.

Pointer hover may open supplementary tooltip detail.
Pointer leave or any focus transition dismisses it, and focus alone never opens or
retains it. This contract applies to delegated `data-tip-text` tooltips and rich
navigation tooltips such as Git commit summaries.
Tooltip content therefore cannot be the only source of an accessible name, instruction,
or state.

A rebuild may focus the replacement of a control that left the document.
When the reader has pressed neither a key nor a pointer button since the old control
lost focus, the replacement keeps the pointer’s tooltip if its anchor still exists.
For example, refreshing the Files filter bar leaves a tree row’s tooltip in place while
the pointer remains over that row (`hideTooltipOnFocus` in `static/app.js`).

This is not a rule about accessible names.
`aria-label` is unaffected and still required wherever it was: a screen reader does not
read `data-tip-text`, so an icon-only control needs both.

### A Tooltip Holds Still

**A tooltip is placed relative to the thing it annotates, not to the pointer, and it
does not move while it is up.**

Position is read from the anchor element once, when the tooltip appears.
Pointer movement never repositions a visible tooltip.
Moving onto a different annotated element dismisses the old tooltip and opens a new one
for the new anchor; moving *within* one element changes nothing at all, including when a
delegated listener fires again for a descendant the pointer crossed.

Two reasons, and the second is the important one.
A tooltip that tracks the cursor jitters, because it re-renders on every mousemove while
the reader is trying to read it.
And a tooltip placed where the pointer happened to be says nothing about *which* thing
it describes: in a stacked bar or a treemap, where the annotated elements are adjacent
and small, that is the only question the tooltip exists to answer.

`mb.tooltip.show(html, anchor)` takes the element, and there is deliberately no
`move()`. The controller centers the tooltip under its anchor, flips above when there is
no room below, and clamps to the viewport.
Calling `show` again with the element whose tooltip is up is how a surface says “still
here”: it cancels a pending hide and leaves the tooltip exactly as and where it is.
Calling it again for an element whose tooltip still waits out its delay gives that
tooltip the newer markup and keeps its time, so what a surface learns during the delay,
such as a link card’s title, appears on schedule with it.
Only the element whose markup is up is still here: a pointer that moves straight from
one element onto the next, within the first one’s fade, gets the next one’s tooltip at
the next one’s place, however often the next is announced again, and never the first
one’s (`tooltipShown` in `static/app.js`). `tests/dom/tooltip-anchor-session.js` holds
this on the shell’s own code, for a link card and for `data-tip-text`, and
`tests/test_link_card_chrome.py` holds it in Chrome on a document’s links.

**A tooltip that is up does not take new markup.** What a surface learns once its
tooltip is up waits for the tooltip’s next appearance.
New markup in place would not move the box, but it would change the box’s size: one that
grows wider from where it was placed is no longer centered on its anchor, and one
flipped above its anchor grows down over it, while placing it again moves it.
Either breaks this rule, and the lines the reader is partway through would shift with
it. A link card’s title that arrives after the card is up is its provider’s to keep, and
the next rest’s card says it from the pointer’s arrival
([Tooltips on Links](#tooltips-on-links)).

### A Surface Puts Away Only Its Own Tooltip

**A surface that repaints or is disposed puts away the tooltip it showed, and no
other.** `mb.tooltip.hide(within)` hides the tooltip when its anchor is `within` or
inside it, whether the tooltip is up or still waiting out its delay.
It also hides a tooltip whose anchor has left the document: that tooltip belongs to no
surface on the page and would never hear the pointer leave, so a view’s `hide(root)` at
disposal still puts its own away after its markup is gone.
A tooltip shown with no anchor is inside no element, so only a bare `hide()` puts it
away. `MetabrowserTooltip.hide(within)` is the shell’s form of the same call.
Without `within`, `hide()` puts away whatever tooltip there is, which is what a pointer
leaving a surface means, but one in the nav’s header: the header is the shell’s chrome,
which no view draws, so a view’s hide never takes the root kind mark’s tooltip
([Home](#home)).

The page has one tooltip, so a surface that calls `hide()` to clear its own puts away
another surface’s too: the folder view’s totals draw again whenever the folder’s sums
arrive, and a bare `hide()` there would take away a hovered Files tree row’s tooltip, or
keep it from appearing, each time the folder view beside it updated.
The folder view’s totals and treemap and the Commits history hide within their own
element when they repaint or are disposed.
File Overview’s totals also show a tooltip anchored outside their element, on the legend
entry the pointer is on, and put that one away by the entry it is anchored on
([Aggregate Distributions](#aggregate-distributions)).
`tests/dom/tooltip-anchor-session.js` holds the rule on the shell’s own code, and
`tests/dom/files-tab-chrome.mjs` checks it in Chrome on a tree row while the totals
redraw and the filter bar rebuilds.
`tests/dom/folder-totals-view-behavior.js`, `tests/dom/folder-plugin-behavior.js`,
`tests/dom/treemap-not-indexed-session.js` and `tests/dom/git-panel-behavior.js` check
that each of those surfaces passes its own element.

### Tooltips on Links

**Every link follows one rule for its tooltip, by where it goes and what its words say,
on every page.** A link’s words in authored text are the author’s, and say nothing of
whether it leaves the app; the app’s own chrome names what it opens.
A page with no GitHub identity, a plain folder’s or a checkout with no github.com
remote, keeps the rule too: its documents’ links to files and folders, and its links to
other sites, have their cards.
A pull request’s, a stack’s, or a commit’s card exists only where a repository identity
makes such a link open here.

| Link | Tooltip |
| --- | --- |
| Opens a page in Metabrowser, in text whose words say nothing about what it opens (rendered Markdown, a pull request’s text, a Guided Review note, a commit’s message, a rendered diff) | The **link card** shows the destination and its title or other metadata where available |
| Leaves for another site, in the same texts | A readable destination URL such as `example.com/guide#installation` |
| The app’s own chrome, whose text names what it opens (a Pulls row’s title, a crumb, a Files row) | None, as [Tooltips Add Information](#tooltips-add-information) says |

An outside link has a card because its words do not say where it goes, and nothing else
there does: the macOS app’s web view has no status bar to show its address, and the
[External GitHub Links](#external-github-links) mark is only a GitHub address’s. The
card shows the actual host, port when present, and a readable path, query, and fragment.
A long URL keeps its host and both ends of the rest of the address.
An address the browser reads as one of the page’s own, such as `http:example.com` on an
`http` page, leaves for no other site and has no such card.

The card is the app’s one tooltip
([One Tooltip, and It Is Ours](#one-tooltip-and-it-is-ours)), so it keeps every rule
above: it appears on pointer rest and never on focus or a touch
([Tooltip Input Modality](#tooltip-input-modality)), and a press or a focus while the
pointer rests on the link ends that rest, so nothing it asked for brings the card back
(`endOnInput` in `static/link-previews.js`); placed on its link and holding still
([A Tooltip Holds Still](#a-tooltip-holds-still)), and the surface that drew the link
puts it away
([A Surface Puts Away Only Its Own Tooltip](#a-surface-puts-away-only-its-own-tooltip)).

**Its lines**, in order, using the tooltip’s own content classes, as a Files row’s
tooltip does:

1. **What it is**, in `.tip-name`: “Pull request #12”, “Stack #3”, “Commit a1b2c3d” (the
   short commit ID,
   [Short Commit IDs](project/architecture/arch-interface-git-history.md#short-commit-ids)),
   the path of a file or folder, a folder’s ending in `/`, the root by the name its
   [view header](#view-headers)’s title gives it, the served folder’s own, with or
   without a repository identity and whatever the repository is called, from the one
   function both read (`servedRootName` in `static/app.js`), or “Pull requests”.
   A link to a tab or a changed file names it after the identity: “Pull request #12 ·
   Changes · docs/guide.md”.
2. **Its title**, when the app knows it: a pull request’s title, a commit’s subject, a
   stack’s top member’s title, or a document’s nonblank `title` in front matter, drawn
   as every title is
   ([Titles](project/architecture/arch-plugin-github-interface.md#titles)).
3. **The author’s title**, when the author gave the link one, in quotation marks, as the
   author’s words and never the app’s.
4. **A detail**, in `.tip-detail`, when its data has one.
   A file link reports the same size and age as the file header, when available.
   An image that did not load adds the address it would have loaded.
5. **A revision or availability detail**, when relevant.
   A branch link can open the served working tree or revision.
   A missing commit can show “Not in this repository”.
   The words are `OPENS` in `static/link-previews.js`. Only a commit is ever called
   missing. A file’s or folder’s card says where it opens whether or not the page lists
   it, since nothing the page holds is every path a link can open: a served folder’s
   Quick File catalog leaves out hidden, gitignored, and symlinked files that the folder
   still opens, and a pin’s lists no folder, though a link with no closing slash can
   name one (`knownPath` in `static/link-preview-providers.js`).

File cards always show the full path relative to the served root, followed by the
front-matter title when one is available.
Other cards leave out a line that repeats the link’s own text, in any case and spacing,
or a line above it. The first line the card keeps leads with the object’s mark.
A card that quotes its author keeps its identity first even then, so the author’s words
never stand where the app says what the link opens.

**An outside link’s card** shows the destination with its host in bold.
It uses the same destination mark that accompanies the link in the text, or the
external-link arrow.
The author’s title follows when supplied.

**The mark** is the [icon catalog](design-system-icons.md#git-and-github-objects)’s for
the object: a pull request’s state glyph only where its data gives the state, and the
neutral pull request mark where only its address is known, the two marks
`decorateExternalLink` gives a pull request’s address, since the address alone never
establishes a state; a stack’s `layers`; a file’s type, from `fileTypeIcon`. A folder
ends in `/` and a commit is its ID, as the catalog draws neither.

**An author’s title is folded in.** A trusted Markdown link can carry its author’s
`title`, an in-app link’s or an outside link’s, and so can an image inside it, as
`[![d](d.png "Its title")](x.md)` writes one.
The surface that registers the link takes every title off the link and what it holds,
and hands the link’s own, or else the image’s, to the card.
For destinations other than files, the card can quote this hint after the identity and
the object’s title. A title is also what assistive technology reads of a link, its name
where nothing else names it and otherwise its description, so the titles leave through
the SDK alone (`takeAuthorTitles` in `static/plugin-sdk-views.js`), which keeps the
card’s for it: as the link’s `aria-label` where it has no words, `aria-label`, or image
`alt` of its own, and otherwise as its `aria-description`, unless that says its name
again, never in place of one the link already has.
When an image’s title supplies its accessible name, that name stays on the image as
`aria-label`. Wherever the link’s card ends, when it is forgotten, its text disposed, a
later registration gives it none, or the card’s code does not load, the SDK gives back
exactly the titles it took and takes off only what it added (`giveAuthorTitlesBack`), so
the link is as its author wrote it.
An image the page does not load is a chip whose own tooltip says its address
([Images the Page Does Not Load](#images-the-page-does-not-load)); inside a link with a
card, the card takes that tooltip off the chip as the link is registered, gives it back
if the link loses its card, and says the address itself.
So the reader never sees two tooltips, and moving from a link’s words onto its image
changes nothing.

**Its timing.** The card is asked for as soon as the pointer arrives and appears on the
tooltip’s own appear delay, `TOOLTIP_APPEAR_DELAY` in `static/app.js`. Once the pointer
has rested for the tree’s own hover delay (`INTENT_MS` in `static/link-previews.js`,
equal to app.js’s `FILE_PREFETCH_HOVER_DELAY_MS`), the card’s data is read and what the
link opens is prefetched.
Providers use local metadata and repository caches for these reads.
File cards start the tooltip’s appear delay at intent so that file metadata can arrive
during the delay. The card still shows the destination if the metadata takes longer.
A title that arrives while the tooltip still waits is shown with it, on the delay the
rest began; one that arrives after the card is up is its provider’s to keep
([A Tooltip Holds Still](#a-tooltip-holds-still)). The card’s registry keeps no answer:
each provider keeps what it reads for as long as that stays true, reads again what
failed or was not yet known, and says what it keeps as the pointer arrives, so a card
never says what the page knew once and no longer does.
At most one read and one prefetch are in flight, and a newer rest waits for them rather
than aborting them, since an aborted request counts against the page’s `fetch_aborts`
budget
([performance budgets](../explorations/performance-loop/performance-budgets.toml)).

**One renderer draws every card.** A surface registers each link it draws through the
SDK, `metabrowser.previewLink`, and puts its links away with `disposePreviews`
([docs/plugin-sdk-reference.md](plugin-sdk-reference.md)), never through the module’s
window global; it never draws a card.
`card` in `static/link-previews.js` draws every one from data, escaping every value, and
each kind’s provider gives that data as plain text, never markup.
The card’s code loads only at a page’s first rest on a link it registered, so a page
whose pointer rests on none fetches none of it, and that first rest still shows its
card, its appear delay counted from the code’s arrival (`previewLink` in
`static/plugin-sdk-views.js`, and `server.py`’s `link-previews` bundle, which has the
measurement). `devtools/check_tooltips.py` fails any other browser source or stylesheet
that writes the card’s classes or its words for where a link opens.
`tests/dom/link-previews-session.js` holds the lines, the timing, and the input modality
on the module’s own code and app.js’s tooltip, and `tests/test_link_previews_js.py`
holds its invariants; `tests/dom/link-card-integration-session.js` runs app.js’s tooltip
and its delegated listeners, the resolver, the registry, and the providers on recorded
answers together, and `tests/test_link_card_integration_session.py` holds the rules
across those boundaries.
`tests/dom/link-preview-loader-session.js` holds what a link registered before the
card’s code loads does, on pages with no GitHub identity among them, and what assistive
technology reads of a titled link while it has its card and after, by the rules Chrome’s
accessibility tree follows for the same markup, and
`tests/test_link_preview_loader_session.py` its invariants.

### Shared Overlay Lifecycle

One overlay controller owns body portals, viewport-relative placement, flip and clamp,
stacking, scrims, open-surface arbitration, focus save and restore, and disposal.
Consumers do not recreate those behaviors.
At most one anchored popup and one modal are open; an anchored popup inside the active
modal may coexist with it, and Escape closes the topmost eligible surface first.

The shortcut registry owns the one document-level application keydown listener.
An overlay component registers its Escape action for the component’s lifetime.
Opening activates the command’s scope, closing removes that exact activation, and
component disposal removes the command registration.
The visible Close control, scrim, and Escape binding invoke that same command; its
descriptor supplies the Close control’s accessible action name and any representable
`aria-keyshortcuts` value.
Widget roots may handle their own roving-focus keys, and a modal root may contain Tab,
but neither installs another document-level shortcut dispatcher.

Opening and closing meet these requirements:

- activating an open menu’s trigger closes it once, with the same result for pointer,
  keyboard, and accessibility actions;
- a press or activation outside both the trigger and panel closes the menu and leaves
  focus on the reader’s destination;
- pointer and keyboard triggers reach the same controller and state;
- triggers expose the appropriate accessible name, `aria-expanded`, `aria-controls`, and
  `aria-haspopup` value;
- the interaction that opens a surface cannot dismiss it in the same event sequence;
- scrolling inside a bounded overlay does not dismiss it;
- closing from within the surface restores focus to the connected trigger or a
  documented connected fallback;
- modal background content cannot receive pointer, keyboard, or assistive-technology
  interaction while the dialog is open; and
- `dispose()` removes portals, scrims, registrations, observers, and listeners and
  restores any focus, trigger, or inert state it changed.

### Every Menu Closes Alike

Every menu closes the same way, wherever it is and whoever draws it: the Files tab’s
Group by and filter dropdowns, every other filter bar’s, the branch chooser, the gear,
the root’s details, a ref’s action menu, View on GitHub’s menu, a pull request’s stack
menu, and a table’s column menus.

- **A press or a tap outside** the menu and its trigger closes it, and the press goes on
  to act on what it landed on, as a press beside the branch chooser always has.
  A press inside the menu leaves it open, and so does a drag that starts inside it, as
  in selecting a field’s text, and lets go outside it.
- **A second press on the trigger** closes it, through the trigger’s own toggle.
- **Escape** closes it and gives focus back to its trigger.
  An Escape that a surface above the menu took first, such as Quick Search’s, closes
  only that surface, and one held with Command, Control, or Option is the browser’s.
- **Focus arriving outside** the menu and its trigger closes it, as does the window
  losing focus, to another application or to a frame in the page, such as an HTML
  preview, whose presses never reach the page.
  Focus that goes nowhere, as when the focused row is removed, leaves it open.
  Focus that a press in the menu or on its trigger moves is that press’s own and closes
  nothing: WebKit, the macOS app’s engine, focuses no button on a press and gives focus
  to the nearest ancestor a press can focus instead, which for a menu in a view is the
  preview pane. A menu opened with focus outside it, as that press leaves it, takes focus
  to its trigger, so a tree redrawn under it that puts focus back on its row does not
  close it. A press is over at its click, at the next press, and at any key.
  One that brings no click, as on a disabled row, is over a task after a mouse’s or a
  pen’s button comes up, and at once where the browser takes it for a scroll or a
  context menu, so focus that arrives outside afterwards closes the menu.
- **Opening one menu closes any other**, so at most one is open.

A press inside a filter bar beside its open dropdown closes the dropdown once the
control it landed on has acted: on the control’s click, or a checkbox’s change, since
the bar is redrawn as the dropdown closes and would otherwise take that control from
under the press. So a press on the drawer’s chevron opens the drawer, a press on Show
ignored turns it off, and a press on another dropdown’s trigger opens that one, each
closing the dropdown that was open.

A filter bar answers for every dropdown inside the element it is bound to
(`filterControls.bind`), so each control is bound by itself, and never a region that
holds another bound control: the outer binding would take that control’s open dropdown
for its own, and opening it there closes it for the control.
A diff binds each file’s Rendered and Source chooser by itself for that reason, since
the diff’s toolbar holds the File type menu.

The behavior is one helper’s, `metabrowser.menus.dismissible` (`static/menus.js`,
reached through `static/filter-controls.js`), and a plugin’s menu uses it too
([Menus](plugin-sdk-reference.md#menus)). A menu says how it closes and which nodes are
its own; the helper listens on the document only while a menu is open.
`tests/test_menu_dismissal.py` fails a `.menu` surface that does not close through it,
`tests/dom/menu-dismissal-session.js` walks each rule without a browser, and
`tests/test_menu_dismissal_chrome.py` presses each menu in Chrome.

### Surface Anatomy and Styling

Floating surfaces use the shared raised surface, border, chrome radius, shadow, z-index,
type-scale, focus, and motion tokens.
Use-site classes may choose placement and content layout but do not restate those visual
properties. Reusable dimensions, spacing, or motion require component tokens rather than
repeated literals.

A modal dialog has one labelled surface with a header, title, visible Close control,
scrolling body, and optional action footer.
The body is the only vertical scroll owner inside the surface.
The surface clamps to the viewport, keeps the Close control visible, and remains usable
at 200% zoom and at the narrowest supported navigation-pane width.
Motion respects `prefers-reduced-motion`; content and focus order do not depend on an
animation completing.

Correct semantics are part of the primitive.
A menu renderer supplies menu roles and roving focus; a dialog renderer supplies its
label relationship and modal state; a tooltip renderer never accepts interactive
children. Visually similar surfaces do not borrow the wrong role merely to share CSS.

### The Ref Selector

A served mirror or a served checkout has a revision row directly below the tab bar,
above the Files filters, including Group by, and above the Commits tally
(`static/source-ref-selector.js`). The row names what the page shows in one form: a ref
alone, and, for a checkout’s files on disk, **Working tree** and the branch they are on.
The source indicator, name, and down chevron form one button that opens the revision
chooser. It stays visually quiet at rest, and hover and keyboard focus surface the whole
target with the icon button’s shared tokens.
The button’s leading inset uses `--compact-chip-padding-inline` in
[`static/styles.css`](../src/metabrowser/static/styles.css); the centered caret box
supplies the trailing inset.
Its tooltip says “Switch branch or tag”; its accessible name adds the visible current
source to that action.
The `W` shortcut opens the same list.
The list spans the pane to give ref names, commit IDs, and ages room.

The chooser begins with a quiet single-line mode heading: **Local mode** for a
checkout’s working tree, **Local mode · read-only revision** for a revision pinned from
a local checkout, **Cloud mirror mode** for a cloud mirror, or **Local mirror mode** for
a local repository mirror.
It does not repeat the trigger’s ref chip or add a duplicate action button at the top of
the panel. The mode line truncates if the pane is narrow so the panel keeps its width.

The chooser has a tab for each list, a filter box, and one row per ref.
A mirror’s tabs are **Branches** and **Tags**, and a checkout’s are **Working tree**,
**Branches**, **Remotes**, and **Tags**.

- **The list opens on the tab that holds what the page shows** (`openKind`): the working
  tree’s on a page of the files on disk, and a branch’s, a remote-tracking branch’s, or
  a tag’s own list on a page of that ref, where its row is marked current.
  A commit with no ref, or a pull request’s head, which no list holds, opens on
  Branches. It opens there each time, whichever tab it was closed on.

- **One choice heads Files and Commits.** The server serves one source at a time, and
  both tabs show it: Files its files, and Commits its history, from the chosen commit,
  or, on a checkout’s working tree, from `HEAD`, its upstream, and the trunk refs
  ([Source Sessions and Pins](project/architecture/arch-source-sessions-and-pins.md)).
  So the row is one element with one chooser, mounted once, which `activateNavPanel` in
  `static/main-tabs.js` shows under both tabs.
  The two tabs cannot name different revisions, and a tab switch neither resets the row
  nor draws it again; it only closes an open list, as each tab’s own menus close.
  Pulls has its own scope, and the row hides there.

- **A switch keeps the reader on their tab.** Chosen under Files, the page reloads on
  the same file or folder in the new revision when it has it, else at the root.
  Chosen under Commits, the page reloads on Commits at the tab’s own landing, the newest
  commit of the new history, as a press on the tab lands (`switchTo`).

- **A ref’s row is its name, its commit, and its age.** The name is its
  [chip](project/architecture/arch-interface-git-history.md#branch-chips), the commit is
  its [short ID](project/architecture/arch-interface-git-history.md#short-commit-ids),
  and the age is `MetabrowserFormatters.age` in the compact style, in its tier’s ink,
  with the commit’s time as its tooltip ([Age](#age)). A tag’s age is its commit’s. The
  ID is the size of the row’s text, as an ID is everywhere.
  The ages end the rows in one column, so the IDs line up.
  A pin that names no ref puts “Commit:” and the same face beside the chevron.

- **A commit reads the same wherever a line names it.** The revision row, the chooser
  rows, and a mirror’s line about the commit its branch moved to show it by the rule in
  [Short Commit IDs](project/architecture/arch-interface-git-history.md#short-commit-ids).

- **The revision row names the ref.** The navigation heading remains a Home link named
  for the repository or checkout folder.
  The chooser’s rows show the short commit IDs.
  A pin with no mirror shows its ref and short commit in the heading.

- **A branch that is a pull request’s head shows the pull request, on a second line.**
  The row’s own line, the chip, its badge, its commit, and its age, is every row’s;
  under it goes the pull request: its
  [state’s icon](project/architecture/arch-plugin-github-interface.md#a-pull-requests-state)
  in the Pulls tab’s shape and hue, its
  [number](project/architecture/arch-plugin-github-interface.md#pull-request-numbers),
  and its [title](project/architecture/arch-plugin-github-interface.md#titles), bold in
  normal text ink and cut at the line’s end, with the whole title and any other pull
  request of the branch in the row’s tooltip.
  A branch with several shows the open ones first and then the newest, and counts the
  rest, “+1”, in the muted ink; the row lists the first `REF_PULLS_PER_ROW` of them and
  says how many there are, so a branch with dozens is no larger a row, and the others
  are named for assistive technology in the row’s description as well as its tooltip.
  Only a pull request from the repository’s own branch is its branch’s: a fork’s branch
  of the same name is another branch.
  A tag, which no pull request has for its head, never has the line, and a pull
  request’s `refs/pull/<n>/head` is not listed as a ref of its own: it is the branch’s
  pull request, and a page served on one says “Pull request: #7” in the revision row.
  The pull requests are what the repository’s provider has cached, so the list never
  waits for GitHub: a list opened before they are cached shows none, asks again every
  `PULLS_POLL_MS` while the server fills them, and its rows gain the line as the pages
  arrive. The filter box then says “Filter branches or pull requests” and finds a branch
  by its pull request’s number, `#` and the start of one, or by every word of its title,
  as well as by its name; “#” alone lists the branches that have one.
  While the server has cached only some of the pull requests, the list says under a
  filter’s finds that a number or a title may match more branches.
  What arrives while the list is open changes what the reader sees as little as it can:
  an ask that finds the listing unchanged draws nothing, so focus, a tooltip, and a
  press in progress stay where they are, and one that finds pull requests for rows the
  list has patches them into those rows.
  The rows above the view grow when they gain a line, so the list is scrolled to keep
  the row at the top of its view where it was, a list at its foot at its foot, and a
  focused row in view (`anchoredScroll`). The icon is the GitHub plugin’s, which the
  list loads on demand and draws the rows with once it has; the slot is the icon’s width
  from the first frame, so nothing moves.

- **The list holds every ref and draws only the rows near its view.** The branch lists
  put `main`, `master`, their remote-tracking counterparts, and known default branches
  above other branches.
  Each group sorts newest first by the age its rows show.
  Tags sort newest first.
  The lists state no count because they hold every ref.
  Each row is placed by its offset over a box as tall as the whole list (`rowOffsets`,
  `ROWS_OVERSCAN` and `drawWindow` in `static/source-ref-selector.js`), and a row has
  one of two heights, with a pull request or without, each measured by a row drawn out
  of sight, so nothing else in a row may make it taller than the rest of its kind: the
  badge fits the row’s line, and the pull request’s line is one line of
  `--nav-metadata-line-height`, however tall the glyphs of its title are: an emoji or a
  Japanese title falls back to a font whose `normal` line is taller, which made the row
  2 to 3 px taller than the list places it.
  A row with no pull request is as tall as every row was before the line existed.
  The row that takes Tab stays drawn however far the list scrolls from it, so focus on
  it is never lost. Branches and Remotes open at the top, with their first row as the
  initial Tab stop. Tags opens scrolled to the served tag when it holds it.
  The `ul` says `role="list"`, which WebKit drops from a list drawn without markers.
  `tests/test_ref_selector_long_list_chrome.py` measures in headless Chrome over
  thousands of branches that the rows are one height and abut, that a scroll and End
  draw the rows they bring into view, that a focused row keeps focus, and that the
  filter narrows the list; `tests/test_ref_selector_pulls_chrome.py` does the same over
  branches that are pull requests’ heads, with the two heights, each row where the rows
  before it put it, the pull request’s icon, title, and number, and the filter’s finds.

A checkout also has the live working tree and can switch between it and pinned
revisions.

- **The working tree is the first tab, and its panel is one entry.** It is the one
  choice that is not a ref, so it has a tab of its own and no filter or list.
  The entry is a `.menu-item` like a ref’s (`.source-ref-selector-working-tree`): where
  a ref’s row has its name it has the branch `HEAD` is on, as that branch’s
  [chip](project/architecture/arch-interface-git-history.md#branch-chips), or the
  [short ID](project/architecture/arch-interface-git-history.md#short-commit-ids) of the
  commit a detached `HEAD` is at, and where a ref’s row has its commit and age it has
  the folder’s path as the page names the folder, with the home directory as `~`, in the
  same muted ink, and the folder’s own name in the row’s ink.
  It has no age, since it is the files on disk now.
  Where the pane is too narrow, the path before the folder’s name gives way first, and
  the branch and the folder’s name stay whole.
  A screen reader hears “Working tree, on main”, and the path as the entry’s
  description. The entry shows no count of uncommitted changes: counting them is a
  `git status`, whose cost grows with the working tree, and it would be out of date at
  the next save.

- **Choosing the working tree switches the page to the files on disk, and changes
  nothing on disk.** Nothing is checked out: the branch is whichever one `HEAD` is on,
  which is why the entry names it.
  The owner asked for the tab to “show the actual branch of the working tree, because we
  should not be changing the working tree but rather just switching to it” (2026-11-25).

- **A press on the Working tree tab switches; an arrow key onto it does not.** A
  pointer’s click on the tab, or Enter or Space with focus on it, from a page that shows
  a ref, asks for the working tree at once, as choosing the tab’s entry does
  (`pressKind`). The tabs are a radio group
  ([Choosing Among Values](#choosing-among-values)), where an arrow key moves the
  selection, so an arrow key onto Working tree shows its entry and leaves the page where
  it is (`setKind`): a reader moving along the tabs to look never loses their page.
  The entry is there for the same reason.
  A tab that switched the page as focus passed over it would be a trap for a keyboard or
  screen-reader user, and one that could only be pressed would leave them nothing to
  read first. With both, the arrow keys read, the entry says what will be shown, and
  Enter on either one switches.
  A press on the tab while the page already shows the working tree has nothing to
  switch, and shows the tab.
  `cli-ui-source-ref-selector-keys.tryscript.md` presses and arrows the mounted tab.

- **The served choice is marked one way.** A ref’s row and the working tree’s entry both
  carry `aria-current` when they are what the server shows, and exactly one of them
  does. It is drawn as a Pulls row and a stack’s member are drawn current: the medium
  weight, `--highlight-bg`, and the 2px `--highlight-bar` inset at its left edge,
  hovered or not. The weight alone left the list on the working tree and the list on a
  revision looking the same (2026-11-25). The highlight takes the place of the hover
  tint a menu row shows focus with, so keyboard focus on the current row draws the one
  [focus ring](#focus-ring) instead.

- **The checked-out branch stays in Branches, as its last commit.** It says “checked
  out” in the `.source-ref-selector-badge` a mirror’s default branch says “default” in.
  Choosing it shows what is committed on it.
  Uncommitted changes appear in Working tree.
  It is current there only once it was chosen.
  Dropping it would leave Branches without the branch a reader is most likely to look
  for, and the filter unable to find it; and its committed state beside the files on
  disk is a view worth having.
  The two no longer read alike, since each is under its own tab and names itself
  differently in the row.

- **The row says “Working tree” exactly when the page shows the files on disk.** A
  checkout has two views, the working tree and a revision, and the checked-out branch
  names both: its live files, and its last commit chosen from the list.
  So the ref alone cannot say which one the page is.
  The owner found choosing **Working tree** changed nothing on screen when the row named
  only the branch, on the working tree and on the branch’s revision alike (2026-11-25).
  - **Working tree · `main`**: the live files.
    The words (`.source-ref-selector-view`), a muted dot (`.source-ref-selector-sep`),
    then the branch `HEAD` is on as its chip, which opens its actions.
    A detached `HEAD` names its commit, in the commit-ID face; a `HEAD` the server
    cannot read leaves the words alone.
  - **`feature`**: one commit chosen from the list, read-only, whichever ref it came
    from, the checked-out branch included.
    The row names it alone, as a mirror’s row does, so there is one form for a ref
    wherever it is served.
    An earlier row said “Revision” before it and ended with a “← Working tree” button.
    The word told a reader nothing the absence of “Working tree” does not, and the
    button was a second way to do what the list does, on some pages only, which made the
    row a different shape on them; the owner asked for both to go (2026-11-25). The main
    heading’s note still says “committed revision of” the folder, and the Info button’s
    menu describes the pinned source beside its local path.

- **The source label’s tooltip gives the location and freshness.** A working tree shows
  the resolved absolute checkout path and how long ago Metabrowser read its `HEAD` from
  disk. A revision read from the checkout shows the same path and says it is read-only.
  A cloud-backed revision identifies the remote repository and shows how long ago
  Metabrowser last synced it successfully, when that time is known.
  Paths use the app’s path typography and wrap within the
  [shared tooltip](#one-tooltip-and-it-is-ours).

- **The working tree’s branch is kept current.** The server names `HEAD` when it draws
  the page. After that the page watches the checkout’s `HEAD` on the event stream it
  already holds, as a
  [file watch](project/architecture/arch-live-delivery.md#file-watches) on
  `HEAD_WATCH_PATH`, and when a terminal or an agent checks out another branch, detaches
  `HEAD`, or commits, it asks where `HEAD` is now and names it in the row, its tooltip,
  and the open tab’s entry, in place (`headChanged`). The Files view follows the files
  on disk, and an open list keeps its scroll and focus.
  An open Branches list moves its “checked out” mark too.
  The ask is the refs route’s `kind=working_tree`, which runs no Git.
  The server’s poll of its watches sets how soon the row follows, and its measurement is
  beside `HEAD_WATCH_PATH` in `file_watches.py`. A page that shows a ref has no event
  stream, so there the entry names `HEAD` as each listing reads it: when the list opens
  and when the tab is shown.

- **Entering origin data fetches it.** Opening a checkout’s Remotes or Tags list, or
  either list of a mirror, asks for a real background fetch through
  `POST /api/source/refresh` with `{"for": "refs"}`, without the page’s freshness-window
  condition or ordinary Refresh’s companion-only optimization.
  This intent fetches branches and tags alone; it does not refresh attended pull-request
  data. The chooser shares one pending request across its origin lists.
  Each later visit explicitly joins work already running, promoting a quiet fetch that
  the reader now depends on.
  Cached rows stay usable while the list follows the operation through its ordinary refs
  reads. The first successful listing consumes the entry’s fetch intent, including a
  filtered listing that superseded the initial read.
  Subsequent filters and polls only read.
  Working tree and a checkout’s own Branches ask nothing of the origin.
  The shared operational-status component shows progress, cancellation or failure and
  recovery. Ordinary success has no explanatory paragraph: only a compact fetched age,
  with the exact timestamp in the shared tooltip.
  That age is the last successful fetch, so a pending or failed attempt never makes old
  refs look fresh.

- **Refresh reads the list again and fetches the origin.** The navigation’s
  [Refresh](#refresh-retry-and-reload-page) reads an open list again in place, with its
  scroll and focus kept (`reread`). A press on Refresh is therefore the one press beside
  the list that does not close it ([Every Menu Closes Alike](#every-menu-closes-alike)):
  closing it would hide what the press asked to read again.
  The row or box that had focus has it back once the list is read.
  On a page that shows a ref it does so after the fetch of the mirror or the origin’s
  store, so the list holds what the fetch brought.
  On the working tree’s page nothing on screen waits for a fetch, so Refresh reads the
  disk and the history first and only then fetches the store of the origin, in the
  background (`fetchOrigin`); an open Remotes or Tags list follows that fetch to its
  end.

- **A page the server has moved on from says so at the foot of the pane,** in the
  freshness row a mirror offers its reload in, with one `.btn`, “Reload page”
  (`.source-ref-selector-stale`). Every tab shows it because every tab’s requests are
  refused then (`SourcePinGuard` in `source_routes.py`): the Files tree’s, the Commits
  history’s, which is the revision’s, and the Pulls tab’s and a comparison’s. It appears
  only after another tab has switched the server.

- **The revision row is one shape, from first paint.** It is its label and the chooser’s
  button on every page, with nothing else in it, so it is one line of one height
  whatever the page shows, and nothing in it moves when the list opens, when the page
  switches, or when `HEAD` moves.
  A switch that fails says why in the open list, where every switch is asked from, not
  in the row. The server draws the row, the working tree’s words included, before the
  chooser module loads.
  The module adopts the chevron button, preserving focus that reaches it early
  ([Regions Keep Their Boxes](#regions-keep-their-boxes)). Changes to filters or tallies
  leave the open chooser’s query, scroll position, and focus in place.
  `tests/test_checkout_ref_selector_chrome.py` records the selector’s height and the
  first tree row’s place in every frame of the working tree’s page and of a revision’s,
  and each has one value; `tests/test_files_totals_stable_chrome.py` holds the same for
  every box of the Files navigation on a folder that holds a `.git`.

What each state shows is pinned by
`tests/golden/cli-ui-source-ref-selector.tryscript.md`, and
`tests/test_checkout_ref_selector_chrome.py` measures in headless Chrome that the panel
stays inside the navigation pane with no row wider than it, that every ref’s ID is in
the commit-ID face with an age, and that the folder’s name is whole.

### Groups in a Menu

**A menu that groups its rows heads each group one way: a `.menu-group` named by its
`.group-heading`.** The pattern lives in the shell’s `styles.css`, so a built-in menu
and a plugin’s use the same markup:

```html
<div class="menu-group" role="group" aria-labelledby="types-section-1">
  <div class="group-heading" id="types-section-1"><svg class="category-icon">…</svg>Code</div>
  <!-- the group's .menu-item rows -->
</div>
```

- **Heading.** A `.group-heading` is the quiet label register, gray, all caps, and
  tracked, and it starts on the menu’s row inset, `--menu-row-inset`: the edge a row’s
  first column starts on, a check or an icon, and the edge the menu’s `.menu-title`, a
  labelled `.menu-row`, and `.menu-version` start on.
  It is not indented to the rows’ labels: a heading on the label column reads as a row
  of its group rather than its name.
  A heading that names a file-type category starts there with the category’s icon, and
  its name follows ([File-Type Category Icons](#file-type-category-icons)).
- **Separator.** A `.menu-group` draws its own divider as its top edge, in the
  `.menu-separator` geometry, unless it is the menu’s first child, where the menu’s edge
  already sets it off, or follows a `.menu-separator`, which already draws the rule.
  So a heading never lacks a divider or gets two.
  Rows that no heading names, such as the type filter’s raw extensions after its groups,
  are set off with a plain `.menu-separator`.
- **Semantics.** The group carries `role="group"` and `aria-labelledby` naming its
  heading, so a screen reader announces the group as the eye reads it.
  The heading is the group’s first child.
- **Title or one group.** A heading names the whole menu when nothing else in the menu
  needs a name: the menu’s own `.menu-title`, as the gear menu’s wordmark is, or a menu
  whose rows are all one group, as a pull request’s stack menu is.
  That one group keeps the `.menu-group` and `.group-heading` look, but the menu is
  named from the heading through `aria-labelledby`, with no `aria-label` of its own and
  no `role="group"` on the wrapper, so the name is read once.
  A menu with two or more groups names each one, as above.

`tests/test_files_tab_chrome.py` and the stack part of
`tests/test_github_pull_header_chrome.py` measure in Chrome that each heading starts on
its rows’ inset, with its icon where it names a category, and names its group or its
menu; `tests/test_browser_filter_ui.py` pins that the row, title, labelled row, foot,
and heading all read the one token.

### URLs in Menus and Narrow Surfaces

**A URL or filesystem path shown inside a dropdown menu, popover, or narrow container
wraps across lines at natural URL delimiters and never scrolls horizontally.**

- **Shared CSS primitive (`.menu` and `.menu-link-url` in `static/styles.css`):** Every
  `.menu` resets `white-space: normal`, so a dropdown anchored inside a
  `white-space: nowrap` header slot (such as a pull request, issue, stack, or commit
  title row) never inherits nowrap into its URL preview.
  `.menu-link-url` owns the single wrapping contract for URL displays across
  `.counterpart-menu`, `.git-ref-menu`, and `#root-details-panel`:
  `white-space: normal`, `min-width: 0`, `max-width: 100%`, `word-break: normal`,
  `overflow-wrap: anywhere`, `hyphens: none`, `overflow-x: hidden`, and vertical-only
  bounding (`overflow-y: auto` with `max-block-size`). Neither the URL box nor its
  enclosing menu surface may set shorthand `overflow: auto` or allow horizontal
  scrolling. In `.git-ref-menu`, stacked kind and name layout belongs exclusively to
  `.git-ref-menu-header` so the sibling URL destination stays in inline flow.
- **Natural delimiter breakpoints (`<wbr>`):** Browser engines treat slash-separated
  URLs as single unbroken tokens under `word-break: normal`, causing `overflow-wrap`
  alone to break mid-segment.
  Client surfaces populate `.menu-link-url` (and slashed ref or path labels such as
  `.git-ref-menu-name` and `.root-details-location`) through
  `MetabrowserFormatters.setBreakableUrlContent` (also exposed as
  `metabrowser.setBreakableUrlContent` and `metabrowser.breakableUrlNodes` in
  `static/formatters.js` and `static/plugin-sdk.js`). Server-rendered shell markup uses
  the matching `format_breakable_url_html` helper in `src/metabrowser/table_breaks.py`.
  Both insert empty `<wbr>` void elements after `/` or backslash (keeping consecutive
  slashes such as `://` intact and avoiding orphan leading or trailing slashes) and
  before `?`, `&`, or `#`. Because `<wbr>` carries no characters, `textContent`,
  `innerText`, and clipboard copy preserve the exact original URL. When a single
  unbroken token (such as a commit SHA) still exceeds the narrow menu width,
  `overflow-wrap: anywhere` wraps it cleanly as a last-resort fallback with zero
  horizontal overflow.

`tests/test_design_vocabulary.py` pins the CSS zero-horizontal-scroll contract across
all stylesheets, `tests/test_table_breaks.py` and `tests/dom/counterpart-session.js`
verify exact `<wbr>` tokenization and `textContent` preservation, and
`tests/test_menu_url_wrapping_chrome.py` verifies live slash wrapping, width bounds, and
zero horizontal scroll in headless Chrome across pull request, commit, file, branch, and
root details menus.

### Heading Tallies

**A heading that counts what it heads sets the count beside its name, after the
separator, on the heading’s line: “Older · 10,004 files”.** The far end of a line is
where a row keeps its total, a folder’s size or a menu row’s count, so a count there
read as a total of the heading’s row rather than the size of its group.

```html
<div class="group-heading tree-section-heading" id="metabrowser-tree-section-age%3Aolder">
  <span class="tree-section-label">Older</span>
  <span class="heading-tally"> <span class="heading-tally-dot" aria-hidden="true">·</span> <span class="heading-tally-figure">10,004</span> files</span>
</div>
```

- **Primitive.** `.heading-tally` in the shell’s `styles.css` follows the heading’s
  name: a space, the dot, a space, the figure, and its unit if it has one, on one line
  of markup, since the tally keeps its white space.
  A [group heading](#groups-in-a-menu) or a [section heading](#section-headings) takes
  it. In a flex heading, as the Files section’s is, the name and the tally are flex
  items, and white space between them in the markup is dropped.
  In an inline heading, as Review comments is, the tally follows the name with no white
  space between them, since any would render and widen the gap before the dot.
- **Register.** The tally is a figure, not part of the name, so the heading’s caps,
  tracking, and weight are for the name alone: the tally is at the heading’s size,
  regular, untracked, in `--muted`, with tabular numerals.
  Its numeral is bold and its words regular, through the shell’s token for a count’s
  numeral, `--count-numeral-weight`. That token is not `--pull-number-weight`
  ([Pull Request Numbers](project/architecture/arch-plugin-github-interface.md#pull-request-numbers)):
  a count is not a pull request’s number.
- **One line.** The tally itself never wraps, and keeps its spaces where a heading lays
  out its name and tally as flex items.
  Cutting the name short is the heading’s own: a flex heading whose name shrinks with an
  ellipsis (`min-width: 0; overflow: hidden; text-overflow: ellipsis`) cuts the name
  where the two do not fit and keeps the tally whole, as a Files section’s
  `.tree-section-label` does, and its tooltip then gives the whole name
  ([Tooltips Add Information](#tooltips-add-information)). An inline heading wraps its
  name instead.
- **Accessible name.** The dot is hidden from assistive technology, so the heading reads
  its name and its count: Chrome names a Files section “OLDER 10,004 files”, in the
  label register’s capitals.
- **Sliced previews qualify their totals.** When a heading introduces a capped preview
  slice rather than the whole population (`Top Contributors`, `Recent Branches`,
  `Releases`), the heading passes a `"Total"` suffix to `headingTallyHtml` (e.g.,
  `Top Contributors · 8 Total`, `Releases · 26 Total`, with the numeral bold in
  `.heading-tally-figure` and `Total` regular in `.heading-tally`) so readers can tell
  the full population from the preview rows below; narrow-rail sub-headings stay concise
  so the heading, tally, and drill-down link fit on one line.
  Full lists on peer detail tabs keep plain counts.
- **A row of a tree is not a heading.** A Pulls stack group’s row says its stack’s size,
  “Stack #286 · 4 pulls”, in this place, beside its name after a dot, but it is a row
  that opens and closes, in the nav’s type and the text’s ink, not a heading over a
  section, and the figure is the stack’s size, not the number of rows under it, which a
  filter changes. So it is a count summary, painted by `metabrowser.countPartsNodes`, its
  number bold in the line’s ink
  ([Count Summaries Bold Their Numbers](#count-summaries-bold-their-numbers)), and not
  `.heading-tally`, which is muted
  ([Stacks](project/architecture/arch-plugin-github-interface.md#stacks)). It showed no
  count at first, and a closed stack said nothing of its size.

The headings that carry a tally, each with the builder that writes its markup:

| Heading | Builder | Its name cut short |
| --- | --- | --- |
| A Files Group by section’s ([Grouping the Files Tree](project/architecture/arch-interface-files.md#grouping-the-files-tree)) | `treeSectionHeadingHtml` in `src/metabrowser/static/app.js` | With an ellipsis and a tooltip, in a flex heading |
| A pull request page’s Review comments | `reviewThreads` in `src/metabrowser/builtin_plugins/github/pull-page.js` | Never: an inline `.section-heading`, whose name wraps |
| An event log view’s section headings, over what failed, what never ended, what the pages reported, and each kind | `tally` in `src/metabrowser/builtin_plugins/event_log/event-log-views.js` | Never: an inline `.section-heading`, whose name wraps |
| Repository Pulse’s Overview, Pulse, Activity, and Contributors digest and section headings | `headingTallyHtml` in `src/metabrowser/builtin_plugins/folder/pulse-digest-rows.js` | Never: compact section and digest subheadings |
| A pull request or issue metadata rail’s Participants heading | `renderMetadataRail` in `src/metabrowser/builtin_plugins/github/metadata-rail.js` | Never: an inline rail heading, whose name wraps |
| An agent session header’s collapsible Children heading | `headerHtml` in `src/metabrowser/builtin_plugins/agents/session.js` | Never: an inline disclosure label, whose count stays beside it |

A filter menu’s group headings, the stack menu’s heading, Overview’s panel headings, and
File Overview’s type groups count nothing.
`test_every_heading_tally_is_the_one_node_sequence` in `tests/test_design_vocabulary.py`
holds this table to every source that builds a `.heading-tally`, and each builder to the
one node sequence: the tally directly after the name, then a space, the hidden dot, a
space, and the figure.
`tests/test_files_tab_chrome.py` measures in Chrome that each File type section’s tally
starts where its name ends, its dot one space’s advance after it, leaves the rest of the
line empty, shares the name’s line at the default pane and at the 180 px minimum, sets
its numeral at `--count-numeral-weight`, and leaves the section and its tree named by
the heading’s words without the dot, and that at 180 px a name cut short shows its whole
in a tooltip and a whole one shows none; `tests/dom/github-pull-timeline-chrome.mjs`
holds the Review comments heading to the same place and register, and
`tests/dom/github-pulls-stacks-chrome.mjs` holds that a stack’s row shows its label, its
size, and its age.

### Menu Height

**A filter dropdown takes its rows’ natural height, up to a fixed number of rows, and
never reaches past the window.** Its `max-height` is the smaller of `MENU_MAX_ROWS`
rendered rows plus its padding and border, and the room from its top edge to the
window’s bottom edge less `MENU_WINDOW_MARGIN`, the tooltip’s viewport margin; both
constants are in `static/filter-controls.js`, with the measurement beside them.
Past that it scrolls inside itself.
The rule is stated from the rendered row, not in pixels, so it follows the row if the
row’s type or padding changes.

The room depends on where the trigger sits and on the window, so the height is measured,
not declared: `filterControls.bind` fits a dropdown when its trigger opens it and again
when the window resizes, and a consumer that renders one open another way calls
`filterControls.fitOpenMenus(root)` after rendering.
Until it is fitted, the panel’s CSS keeps it inside the window.
A panel with no box, its toolbar hidden, is not fitted, and the Files toolbar closes an
open filter menu when it is hidden.

The rule applies to every filter dropdown, not only the type filter.
A dropdown with few rows, such as Modified within or Minimum file size, keeps its
natural height unless the window is shorter than its top, plus that height, plus the
margin; then it scrolls like the others.
Other menus are out of scope and keep the caps their stylesheets set: a pull request’s
stack menu, the branch and tag list, and Quick Search (`--search-palette-max-height`).

`menuMaxHeight` is checked without a browser in `tests/dom/filter-controls-behavior.js`,
and `tests/test_files_tab_chrome.py` measures the type menu at a tall and a short
window, through a resize and a reopen, and the age menu at both.

### Keys in a Menu

**Opening a menu puts focus in it, so its keys work at once.** Every way a filter
dropdown opens comes to one path, `filterControls.focusMenu`: its trigger’s click,
Enter, and Space, `↓` or `↑` on its trigger, and a filter’s number, which opens the
drawer that holds it too.
Focus lands on the checked row, or on the first row when none is checked, so `↑`, `↓`,
`Home`, `End`, Enter, Escape, and the rows’ letters below act on the next key.
`W`’s branch list is the precedent: it opens with focus in its filter box.
The pull request page’s stack menu opens the same way, on its current member, the row it
marks, by a press, Enter, Space, `↓`, or `↑`
([Stacks](project/architecture/arch-plugin-github-interface.md#stacks)); on its button,
as on a filter’s trigger, `Home` and `End` open nothing.

- **Closing.** Escape, a second click on the trigger, and a choice that closes a
  single-select menu give focus back to the trigger
  ([Every Menu Closes Alike](#every-menu-closes-alike)). Focus the reader moved
  elsewhere in the page stays there, and an Escape that a surface above the menu took,
  such as Quick Search’s or Help’s, closes only that surface: the topmost closes first.
- **Staying.** A pick in a multi-select menu leaves it open with focus on the row
  picked, and a rebuild of the bar while a row or a trigger has focus, such as a tally
  refresh, puts focus back on the same control, or on the trigger of a menu the rebuild
  closed: the bar calls `filterControls.keepFocus` around every rebuild.

**An open menu that has focus can also give each of its rows a letter, and the letter
chooses the row.** Group by’s rows are the first to have them: `N` for No grouping, `A`
for By age, and `T` for By file type.

- **Which letter.** A row’s letter is the first letter of the word that names its value:
  No, age, and type. It is declared beside the row’s label, as `key` on an option and
  `anyKey` for the any-row, rather than derived, so renaming a row never moves its key.
  Two rows of one menu never share a letter; when two declare one, the first keeps it.
  A menu that gives one row a letter gives every row one, its any-row included.
- **When it is live.** Only while the menu is open and focus is in it, on its trigger or
  a row. The rows’ commands sit in the menu’s own scope, active while it is open and
  above the shell’s, so there a row’s letter outranks the shell’s, as a text field’s
  typing does: in Group by’s menu `T` chooses By file type, where elsewhere it is Quick
  Search. Quick Search keeps `/` there, a letter the menu does not declare still reaches
  the shell, and every letter is the shell’s again once the menu closes or focus leaves
  it.
- **What it does.** A letter runs the row’s click path,
  `filterControls.activateMenuRow`, never a synthesized click, so it does what a click
  on the row does: a single-select menu closes on the choice, and a multi-select menu
  stays open.
- **How it is shown.** As every other key is: the row carries the letter as its
  `aria-keyshortcuts`; holding Shift badges each row with its keycap and lists the
  letters in the revealed strip, which then shows only the keys that still reach another
  command, Quick Search by `/` alone; and Help lists them in its Menus group, “Available
  while the menu is open and has focus.”, each by the row’s label and the menu it is in.
- **Where.** The shell’s keymap reads the letters from the navigation pane’s filter bar
  (`syncMenuLetters` in `static/shell-keymap.js`), so only its menus take them.

`tests/dom/key-reveal-session.js` runs both on the production registry, keymap, and
filter controls: where focus lands for each way a menu opens and closes, through a pick
and a rebuild, and for the letters the Help group, the badges and the strip, each
letter’s choice, and `T` as Quick Search with the menu closed or focus outside it.
`tests/dom/filter-controls-behavior.js` pins the focus path on a rendered bar, the rows’
markup, and the click path a letter shares, and
`tests/dom/keyboard-shortcuts-behavior.js` the scope’s precedence and what the live
surfaces show. `tests/test_files_tab_chrome.py` reads `document.activeElement` in Chrome
after each number, `↓` and Enter on a trigger, each letter, Escape, and a pick in File
type as the bar rebuilds.

### Quick Search Results

Quick Search is a modal dialog whose results are one option list for files and pull
requests. File rows show the filename and path.
Pull request rows show the title first, with the PR number, bold
([Pull Request Numbers](project/architecture/arch-plugin-github-interface.md#pull-request-numbers)),
and state below it. The accessible option name includes that context.
In a GitHub repository, a leading `#` scopes results to PRs.
The empty prefix lists recent PRs, digits match number prefixes, and words match titles.

Use the same arrow, Enter, and Escape behavior for every result type.
Keep the active option selected by identity as providers return, and open the result
through its normal navigation route.

File results lead, and pull requests follow as their own group.
Files answer from memory and pull requests from the server, later, so the later group is
appended below the painted rows instead of ranked in among them, and a late answer never
moves a file row or the selection.
Files keep the whole result cap, and pull requests have `PULL_RESULT_LIMIT`
(`static/search-controller.js`) rows of their own after them, so a full file group does
not crowd out pull requests and a file search is not cut short for a group that matches
nothing.

## Structured Data and Tables

Use structured rows rather than syntax-colored walls of punctuation when the user is
inspecting object relationships.
Keys, scalar values, array counts, and expansion controls each have consistent roles.

A YAML or JSON mapping key uses the standard text color and regular weight, including
dollar-prefixed keys such as `$schema`. Values, Tree, Source, and syntax-highlighted
diffs share that rule from `static/styles.css`. Markdown front matter and structured
fence Source excerpts use the same syntax highlighting as standalone Source.

## Data Tables

Every table of data the app draws is one component, with one definition of each rule in
`static/styles.css`: the table plugin’s grid (`builtin_plugins/table/`), which every
tabular source draws through, and the folder’s Distribution and totals tables, which
take its numeric and label rules.
The view is drawn after the knowledge-base browser in
[paraverse](https://github.com/jlevy/paraverse) and adapted to these tokens.

When a source exposes several tables, use the shared linked catalog from
`builtin_plugins/table/table-catalog.js`. SQLite and SoftSchema use its headings,
table-name links and right-aligned counts.
In the grid, keyed records expose a linked label, and the record’s source is an ordinary
file link. A collection’s Tables button and a record’s return button use
[Parent Navigation](#parent-navigation).
[Shared structured data views](project/specs/active/plan-2026-11-26-structured-data-views.md)
defines Values, Tree, and Source for nested YAML and JSON across the main app.
In Values, copy controls appear beside scalar fields or values on hover, and complete
containers offer whole-subtree copy.
These rows have a steady background while their controls appear.

| Class | Rule |
| --- | --- |
| `.data-grid` | The table: chrome in `--font-sans` at the body size, a hairline in `--border` under each row, the header in the resting label type and on `--bg`, staying at the top of its scroll box, and `--hover-bg` under the pointer |
| `.data-num` | A number, or a numeric column’s cell or header: right-aligned, in `--tabular-numerals`, never wrapped |
| `.data-literal` | A literal value, a key, timestamp, hex, JSON, or `null`, in `--font-mono` at `--mono-block-font-size` with `--mono-block-font-size-adjust` |
| `.data-label` | The resting label type a header has, for a heading that is not a `.data-grid` header, as a Distribution group’s is |

**Every value is visible, and none is mistaken for another.**

- `null` is drawn as the word, muted and monospaced; the empty string is an empty cell;
  a short row’s missing cell is a muted dash whose tooltip says the row is shorter than
  the header.
- A number keeps its digits: an integer past what a browser number holds arrives as text
  and is drawn as text, and an infinite or undefined real says `Infinity` or `NaN`.
- A value whose stored type differs from its column’s, which SQLite allows, carries a
  small outlined badge naming the stored type, in `--status-warning`, beside the value
  rather than in its place.
- A value the server cut for the page ends in a muted ellipsis, and its tooltip gives
  its length, or its size in bytes where the source read only its first bytes, and says
  the record shows more; the record says how much of it it shows.
- A reference to a row that is not there is drawn as its value, not a chip, with the
  same outlined badge saying `missing`, and its tooltip says no row of the referenced
  table holds it.

**Rows are one height, and cells are cut, never wrapped past it.** A table’s rows are
one line, or two when a value it holds is longer than its column or holds a line break;
a longer value is cut with an ellipsis, and its whole text is the shared tooltip, which
shows only while the value is cut
([Tooltips Add Information](#tooltips-add-information)). Each column is as wide as its
header and its first values in the face they are drawn in, up to `COLUMN_MAX_CH`
characters (`builtin_plugins/table/table-model.js`), and keeps that width as more rows
arrive or a filter narrows them, so columns do not move under the reader.
Numbers are right-aligned only in a column the source says is numeric.

**Columns fit the pane.** With a source’s default columns, those from the right hide
until the rest fit, and a note in the toolbar says how many are hidden and opens the
Columns menu; columns the reader chose never hide, and when they overflow, the table
scrolls sideways with its first column in place.

**Values that mean a choice are links.** A boolean or enum value adds a filter on its
column; a reference is a chip, a rounded box rather than the filter pill, whose card is
the shared tooltip, and which opens the record it names.
Every filter is a removable chip in the filter pill, `--radius-pill`; a header’s menu
sorts its column either way, filters it by an operator and a value, and hides it.
Search is one field, which asks the server once the typing pauses.

**Relationship links retain their context.** A back-reference count opens rows for the
field pair it counted.
Its filter chip links to the original record and uses the card’s name when available.
The record heading uses the source’s label when it provides one.
The key fields or position remain visible in the record.

**One Tab stop.** The grid is a row collection under
[Navigational Row Collections](#navigational-row-collections): one element of the grid
is in the Tab order, a row, a cell’s link, or a header’s button.
Up and Down or `J` and `K` move a row, Left and Right move between the row and its
cells, so a link in a cell is reachable, and Enter on the row opens its record in place
of the grid; Back returns the keyboard to that row.
Up from the first row moves to the header, where Left and Right cross each column’s sort
and menu buttons and Down returns to the rows, so a column adds no Tab stop.
Arrows do not open a row here, because a record replaces the grid the reader is reading.
A header’s menu and the Columns menu are labelled dialogs: Tab moves through them, and
they close when the focus leaves them or on Escape, which returns it to their button.

**Small tables are drawn whole; large ones are windows.** Either is `role="grid"`,
multiselectable, with `scope="col"` headers and `aria-sort`, and `aria-colcount` while
columns are hidden to fit.
A table of at most `WHOLE_TABLE_MAX_ROWS` (`builtin_plugins/table/table-view.js`) draws
every row and keeps the browser’s find, select all, copy, and print.
A larger one adds `aria-rowcount` and `aria-rowindex`, and draws only the rows near the
view at one fixed row height; there, Search stands in for find in page, Shift with Up,
Down, Home, or End selects rows that copy as tab-separated values, since a chord such as
Command-A stays the browser’s, and print draws the rows held, up to `PRINT_MAX_ROWS`,
with a line on the paper saying which rows it printed when it did not print them all
([Rendering Large Content](arch-large-content-rendering.md)).

**The reader’s place is kept.** Back to the table, and a reload, return to the row that
had focus and the scroll it had.
The view writes its place to the history entry only when it matters, before it
navigates, when the page is hidden, and once a pause after the last move or scroll
(`PLACE_SAVE_MS`), because browsers bound history writes and a write a key press would
use up the one a record’s address needs.

**A live table updates automatically without moving what is under the reader.** When its
file changes, the table reads the rows it holds again with the same question, gathering
a burst of changes for `LIVE_COALESCE_MS` (`builtin_plugins/table/table-view.js`). Every
changed or newly arrived row merges directly and flashes once in `--row-flash-bg`, as
[Live Row Arrivals](#live-row-arrivals) do.
When rows insert or leave above the first visible row, `anchoredScrollTop`
(`static/plugin-sdk-views.js`) compensates `scrollTop` so the visible rows stay
stationary while the new rows are already present above; at the top of the table
(`scrollTop === 0`), newly arrived rows appear immediately in view.
The focused row and the selected rows (by key, or by position where rows have none), an
open menu, and what is typed but not sent stay as they were, and a read whose rows are
the same draws nothing.
A **Live** `.btn` between the fit note and Columns, whose label is its state and whose
accessible name is the action, pauses the table and then reads **Paused · 2 changes**;
pressing it again reads once.
An open record has its own, since the toolbar is hidden while it shows, and is drawn
again only when its cells change, keeping the keyboard on its control.
Once shown, the Live control keeps its slot while hidden, so the toolbar keeps its box
([Regions Keep Their Boxes](#regions-keep-their-boxes)). A read is spaced from the last
by `LIVE_COST_SPACING` times what that one took, and none is made while the page is
hidden; it reads once when shown.
A read that fails keeps the rows on screen with a notice saying they are the last read,
a watch the page could not register says the table is not following its file, and a
column the address named that is gone is dropped from the address with a notice.
Paused and a failure until a read succeeds are each announced once in the view’s one
polite live region.

`tests/dom/table-view-session.js` runs the view’s behavior from the command line, and
`tests/test_table_view_chrome.py` checks in Chrome what only layout and the browser’s
history show: one row height, which the view’s estimates match, cutting and its tooltip,
the inks and faces, the header that stays put, the pinned first column, the printed
line, and a run of key presses past Chrome’s bound on history writes followed by a
record, its Back, and a reload.

## Source and Syntax Colors

Metabrowser owns the complete Highlight.js semantic palette in `static/styles.css`.
Highlight.js supplies token classes but no theme stylesheet, so light and dark colors
cannot diverge through stylesheet timing or selector specificity.
Every syntax foreground must meet WCAG AA contrast against the app and code surfaces in
both themes.

## Charts

Chart specifications use CSS-variable sentinels for color.
`static/charts.js` resolves those variables before passing concrete colors to Chart.js,
because canvas cannot resolve CSS custom properties itself.
When the resolved theme changes, active charts rebuild from their unmodified token
specs; SDK-created charts re-resolve token-bearing data and options in place.

Charts must include text labels and usable summaries.
Color alone cannot distinguish series, thresholds, or success and failure.
Destroy SDK-created Chart.js instances when their view is disposed so their theme
subscription is also released.

### Color Swatches

Every data-series, chart, and legend color swatch is a square, keyed to one
corner-radius token (`--swatch-radius`, aliased to `--radius-chrome`) and one default
square dimension (`--swatch-size`) in `static/styles.css`. That single shape covers the
stacked commit legend (`.pulse-commit-swatch` for `Added`, `Removed`, and `Merge` on
Overview and Pulse), the file-type distribution legend
(`.file-type-summary-legend-swatch` on File Overview and Treemap, sized to
`--mb-distribution-track-height` so each swatch matches the bar it keys), the Cloud
Status activity-meter legend (`.chip.event-log-traffic-chip` for `API`, `Git Sync`, and
`Local` and `.network-status-swatch` for `Errors`), and Chart.js canvas legends in
`static/charts.js` (equal `boxWidth` and `boxHeight`, never circular point styles).
Hover shimmers on swatches inherit `border-radius` so the highlight follows the square
edge cleanly.

Circles (`--radius-circle` and SVG `<circle>` vertices) are reserved for semantically
circular UI elements and never key a data-series color:

- **User and actor avatars** (`.actor-avatar`, `.github-assignee-avatar`);
- **Commit and timeline graph vertices** (commit-graph lane circles in
  `static/git-graph.js` and `.github-pull-commit::after` on pull request timelines);
- **Rotating progress and live-activity spinners** (`.spinner`,
  `.index-progress-spinner`, `.file-active .tree-item-activity`);
- **Circular control chrome** (`.table-chip-remove` inside pill-shaped table filter
  chips and `.tree-folder > .tree-toggle`).

`test_color_swatches_are_square_through_one_radius_token` in
`tests/test_design_vocabulary.py` enforces `--swatch-radius` and `forced-colors`
visibility across every host and built-in plugin stylesheet and rejects circular radii
on swatch and legend subjects; `tests/test_chart_theme_behavior_js.py`
(`tests/dom/chart-theme-behavior.js`) pins square Chart.js legend boxes on the runtime
chart configuration.

### Timelines Name Their Unit and Increments

Every timeline or cadence bar chart states its timeframe and per-bar bucket unit
explicitly (`per hour`, `per day`, `per week`, `per month`, or multi-month span) and
renders responsive X-axis increment ticks scaled to container width so each bar’s period
is legible without hovering.
Vertical bars encode their value in height, so hover must never apply `scaleY` or change
bar height; lift the hovered mark’s color with `--viz-data-mark-hover-filter` instead
([Hover Styles the Thing Under the Pointer](#hover-styles-the-thing-under-the-pointer)).

Where a bounded commit timeline shows per-commit stacked bars rather than flat count
bars, encode additions, deletions, and merge commits with one semantic token per meaning
(`--status-success` green for additions, `--status-error` red for deletions, and merged
purple matching `--github-pull-merged` for merge commits), and group commits under quiet
pull-request and pull-request-stack brackets when cached pull-request metadata is
present.

### Hover Styles the Thing Under the Pointer

A hover is a statement about what its handle names, so it is drawn **on what the handle
names** and nowhere else: a mark under the pointer names itself, and a legend entry
names the marks of its family.
Dimming, fading, or desaturating the neighbours to pick them out is not available: it is
a larger visual event than the interaction earns, it makes the reader’s eye track motion
across the whole component rather than the one thing they pointed at, and a dimmed
neighbour reads as *excluded* or *inactive*, which is a claim the hover is not making.

For a segment of a bar, a treemap cell, a chart mark, or any other measure the reader
can point at:

| Do | Do not |
| --- | --- |
| Grow the hovered mark on the axis that carries **no** data, with `--viz-hover-grow` on `--viz-hover-grow-ease` | Grow the axis that encodes the value |
| Lift its own color a step with `--viz-data-mark-hover-filter` | Dim, fade, or desaturate the other marks |
| Ease in and out on the viz layout scale, and shimmer on the `--viz-hover-shimmer-*` tokens | Spring past the target, or pulse as a loading block does |
| Leave every other mark exactly as it was | Outline, ring, or border the mark, or move the layout |

A legend entry is a handle on the marks it keys: pointing at it draws this hover on
every mark of its family on screen, and on the entry, and nowhere else; pointing at a
mark draws it on that mark and on its family’s entry, as File Overview’s legend does
([Aggregate Distributions](#aggregate-distributions)).

**Grow, do not outline.** An outline is drawn *on* the data: it covers the color it is
meant to point at, it competes with whatever separators the component already has
between marks, and on a short mark it is a large fraction of the height.
Growth says the same thing and covers nothing, and the eye is already good at finding
the one thing that moved.

**Grow the axis that carries no data.** This is the part that is easy to get backwards.
On a horizontal bar the *width* is the value, so it is the one dimension that must not
move: growing it states a share the mark does not have, and every mark after it appears
to shift.
Thickness means nothing there, which is exactly what frees it, so a bar segment
grows *taller*, centered on the baseline the eye follows along the row.

It also makes the answer uniform.
Growing a width in proportion would move a wide segment far and a narrow one not at all,
so the marks hardest to point at would answer least; every segment shares one height, so
every segment answers the same.

Because the axis is small, the factor, `--viz-hover-grow`, is large: a few percent of a
thin track would be a fraction of a pixel.
Its bound is the room beside the mark: a legend entry grows its family’s segment in
every tally row at once, so grown neighbours must still clear each other and the legend,
which the measurement beside the token records.

**Grow with a transform, never with layout**, so the row does not reflow under the
pointer.

**Ease in and out, without a spring.** The growth and the lift move together, on the viz
layout scale’s duration and plain ease (`--viz-hover-grow-duration` and
`--viz-hover-grow-ease`), and run back the same way when the pointer leaves.
A spring that overshot its target, which this replaced, read as a snap.

**A hovered mark shimmers.** While it is marked, a sheen over its color breathes in and
settles, once a period, on the `--viz-hover-shimmer-*` tokens and the
`viz-hover-shimmer` keyframes.
It is a sibling of the progress blocks’ pulse (`tally-pending-pulse`), and meant not to
read as one: the progress pulse fades a whole block, steadily and without a pause, which
says “waiting”, while the shimmer lightens a mark that is there by a fraction of what
the lift moved it, rises, settles, and rests, on a longer period
(`--viz-hover-shimmer-period`), so it reads as a glint.
At its peak the mark keeps its family’s color and stays clear of its rest color.
It is a pseudo-element’s opacity, so the compositor runs it with no main-thread work
while the pointer holds; the values and their measurements are beside the tokens in
`static/styles.css`. Marks the hover enters together shimmer in step, and one marked
later, as a Details row opened under a held hover, starts its own cycle.

The shimmer is for the few marks a handle names.
Each shimmering mark is a composited layer and an animation of its own, so the cost
grows with their number, though no main-thread work runs.
Where a handle can mark every mark a view draws, as a legend entry marks every Treemap
cell of its family, those marks take the lift alone, and only the mark under the pointer
shimmers. The cost at the Treemap’s cell limit, with and without the family’s sheen, is
measured beside the rule in the folder plugin’s stylesheet
([Folder Treemap](project/architecture/arch-interface-files.md#folder-treemap)). A new
mark that a handle can name in numbers bounded only by the view states the same, or
measures the shimmer at that bound.

The lift darkens on light and brightens on dark, and it is relative to the mark’s own
color rather than a fixed overlay: file-type families sit at different lightnesses in a
band, and a deviating family outside it, so a fixed delta lands differently on a pale
family than on a dark one.
See [File-Type Colors](#file-type-colors).

Under `prefers-reduced-motion: reduce` the motion goes, the transitions and the shimmer,
and the lift and the growth stay, drawn at once: a darker, thicker mark is a state, not
a movement, and the stronger highlight is what makes the hover read.

**Where growth does not apply.** Two conditions rule it out, and the treemap meets both,
so it takes the lift alone.

- *The mark’s area is its value in two dimensions.* A bar segment’s width encodes its
  share and the growth leaves it as it is, so nothing is misstated.
  A treemap cell’s area is the whole encoding, and a cell held larger states a size it
  does not have.
- *The mark cannot be lifted above its neighbours.* Growth needs the mark on top, and a
  treemap flattens a nested folder and its descendants into siblings, so raising a
  hovered container paints it over every rectangle inside it.
  `test_treemap_hover_never_promotes_a_container_over_nested_cells` holds that.

A new chart mark that meets neither condition grows.
One that meets either keeps the lift and states why here.

## Motion

Motion communicates a state transition: tree insertion, removal, refresh, loading, or
layout change. Keep durations short and use the shared motion tokens.
Avoid looping animation except for active progress indicators,
[refreshing content](#refreshing-content), and the shimmer on a hovered data mark
([Hover Styles the Thing Under the Pointer](#hover-styles-the-thing-under-the-pointer)),
which runs only while the pointer holds the mark.

Respect `prefers-reduced-motion`. Content and status must remain understandable when
transitions are disabled.

### Reveals

Chrome that appears because the reader asked to see it eases in on one token,
`--motion-reveal`, a short decelerating curve, so it settles rather than pops.
The Shift reveal is its user: each key badge fades in and grows from slightly smaller
than its size, and the revealed strip fades in.
A reveal never animates out.
It ends at once, because the reader has let go and is about to act on what was under it,
and a fading badge would cover the label they reach for or point at a state a key has
already changed. The duration is under the hold that starts the Shift reveal
(`REVEAL_HOLD_MS` in `static/key-reveal.js`), so a held Shift reads as one gesture, and
a quick Shift-tap still never starts it.
Under `prefers-reduced-motion: reduce` a reveal appears at once.
WebKit, the macOS app’s engine, runs the reveal unprefixed: `@keyframes`, `animation`,
and the `scale` property need no `-webkit-` form there, unlike `user-select`. A new
reveal uses `--motion-reveal` rather than a duration of its own.

### Automatic Live Updates

**Every live or refreshed view updates automatically in place.** Lists, trees, tables,
and comparison pages never withhold ready data behind timer, interaction, or
above-viewport “Show more” / “new rows” buttons.
Instead, each surface preserves the reader’s place through the shared SDK primitives in
`static/plugin-sdk-views.js`:

- **`resolveLiveComparison(input)`** and **`transitionLiveComparison(state, event)`**
  govern live comparison surfaces (`pull-page.js` and `stack-page.js`).
  `resolveLiveComparison` returns `"offer"` only when `pinned === true`, and
  `transitionLiveComparison` returns one unified state (`drawn`, `pinned`, `followed`,
  `offer`) for the view, history, and controls so only an explicit `"goBack"` creates a
  pin, every visible offer targets the latest comparison and differs from `drawn`, and
  upstream reversion to `drawn` clears both `pinned` and `offer` automatically.
- **`createMountClaim()`** issues a fresh ownership token for each async view
  replacement, retry, or disposal and centrally disposes obsolete handles when a stale
  render settles late (`stack-page.js`).
- **`preserveScrollAnchor(scroller, readAnchor, mutate)`** keeps an anchored element
  stationary in its scroll container when DOM rows grow or shrink above it (used by the
  PR changed-files tree in `pull-files-view.js`).
- **`anchoredScrollTop(input)`** keeps an anchored row stationary in a virtualized
  fixed-row-height list when rows insert or leave above it (used by the Live Data Table
  in `table-view.js`).
- **`window.metabrowser.objects`** (`static/plugin-sdk-views.js`) and the shared list
  host (`static/object-list.js`) update typed objects, atomic facet lanes, collections,
  and projections in place while preserving keyed row DOM identity and scroll position
  across refreshes and late-arriving facets.

Manual confirmation is permitted for exactly three named exceptions:

1. **Explicit user pin or backtrack:** a pinned commit SHA whose branch moved (`Switch`
   in `source-freshness.js`), or an earlier PR/stack comparison the reader explicitly
   went back to (`pinned: true`).
2. **Explicit user pause:** the Live Data Table’s `Live` / `Paused` toggle while paused,
   which cancels queued timers and invalidates in-flight live commits until resumed.
3. **Hard boundary or unrecoverable failure:** `Reload page` when the server switched to
   another revision, or `Retry` when a fetch failed or a continuously churning history
   walk exhausted `MAX_STALE_AUTO_REFRESHES` (`static/git-panel.js`).

Verification is split between static checks and executable behavioral tests:

- `test_live_updates_follow_automatically_by_construction` in
  `tests/test_design_vocabulary.py` checks that retired withheld-update identifiers, CSS
  classes, and copy remain absent and that comparison and list views wire the shared SDK
  primitives.
- Executable DOM and Chrome suites (`tests/dom/browser-primitives-behavior.js`,
  `tests/dom/git-panel-behavior.js`, `tests/dom/github-pull-changes-follow-behavior.js`,
  `tests/dom/github-stack-page-session.js`,
  `tests/dom/github-stack-guide-mount-session.js`,
  `tests/dom/github-pull-files-tree-session.js`, `tests/dom/table-view-session.js`, and
  `tests/dom/github-stack-page-notice-chrome.mjs`) assert the behavioral invariants on
  the production modules: bounded stale-history recovery, mount-claim ownership and
  single disposal, guide step and diff scroll/focus preservation, read-revision ordering
  for file-tree refreshes, provisional stack backtracking with scoped conditional
  validators, reversion cleanup across both PR and stack adapters, and strict pause
  isolation in the live table scheduler.

### Automatic Scroll-Driven Pagination

**Every scrollable list, timeline, feed, and dropdown paginates automatically as the
reader scrolls toward the end.** Never gate additional list pages behind manual “Show
more” or “Load more” buttons.
Surfaces mount the shared SDK primitive
**`window.metabrowser.mountInfiniteScrollSentinel(host, options)`**
(`static/plugin-sdk-views.js`), which owns the observer, lookahead, refill, chrome, and
cleanup in one place:

- **Lookahead observation and refill:** mounts a lightweight sentinel element observed
  by an `IntersectionObserver` rooted at the surface’s scroll container (using
  `DEFAULT_INFINITE_SCROLL_ROOT_MARGIN` in `static/plugin-sdk-views.js` for full panes
  and a shorter `rootMargin` for compact popovers such as the Cloud Status Network
  Events dropdown). When the sentinel enters the lookahead band—or after an append when
  rendered rows still do not overflow the scroll container—the helper fetches the next
  page automatically.
- **Loading and failure chrome:** keeps a single persistent
  `createLoadingProgress("updating", label)` delayed neutral spinner while a page is in
  flight, renders an inline error notice with an explicit `Retry` button when a page
  read fails (pausing automatic fetching until retried), and stays hidden once no more
  pages remain.
- **Disposal:** disconnects observers and removes fallback listeners on `dispose()` or
  when the caller’s `AbortSignal` aborts.

Explicit buttons are permitted for exactly two named exceptions:

1. **Bounded raw-file partial-content chunks:** the shared `.metabrowser-load-more`
   control constructed by `loadMoreButtonHtml` in `static/plugin-sdk-views.js` (and its
   accompanying line-anchor and chunk-error notices), which intentionally caps unbounded
   byte decoding for huge raw files
   ([Continuing Partial Content](#continuing-partial-content)).
2. **Error recovery and collapsed section previews:** an inline `Retry` button after a
   failed page fetch, and a deliberate section-expansion toggle (such as Pulse’s
   collapsed Releases `Show all` preview) that switches into automatic scroll pagination
   once expanded.

Verification combines static enforcement with executable behavioral tests:

- `test_no_manual_pagination_buttons_in_lists` in `tests/test_design_vocabulary.py`
  AST-scans shipped browser scripts (`tests/dom/reader-message-literals.mjs`) to reject
  manual “Show more” or “Load more” copy outside the single documented partial-content
  exception, and verifies that paginated list surfaces wire
  `mountInfiniteScrollSentinel`.
- Executable DOM suites (`tests/dom/browser-primitives-behavior.js`,
  `tests/dom/event-log-view-session.js`, `tests/dom/health-status-session.js`,
  `tests/dom/github-pulls-page-session.js`, `tests/dom/github-issues-page-session.js`,
  `tests/dom/contributors-session.js`, `tests/dom/pulse-session.js`, and
  `tests/dom/activity-session.js`) exercise lookahead triggering, short-viewport refill,
  error `Retry` pause, and disposal.

### Live Row Arrivals

Files and Pulls use the SDK’s `highlightChange(element, {signal})` for live arrivals and
visible data updates.
It owns `.tree-item-flash-in`, restarts its existing animation when another change
arrives, and clears it on animation end, cancellation, or the owner’s abort.
If a hidden ancestor prevents the animation from starting, it consumes the mark at once,
so revealing the item cannot replay the change.
`clearChangeHighlight(element)` ends it when a row leaves the viewport or the surface is
hidden. The shared `--row-flash-bg` tint and the animation’s duration live in
`static/styles.css`, including the near-instant reduced-motion treatment.
The tint changes no box, control, focus, or selection.
Files removals keep their collapse animation in the same tint.
A [data table](#data-tables) paints its cells with this same animation through
`.table-row-flash`.

Each data source identifies meaningful changes.
See
[Pulls Live Changes](project/architecture/arch-plugin-github-interface.md#pulls-live-changes)
for GitHub change detection.

### Regions Keep Their Boxes

Every region’s box is decided by the first paint and does not depend on data that
arrives later, except a navigation toolbar in a pane too narrow for it (below), the
scoped [operational footer](#operational-status), and the View on GitHub slot of a page
with no counterpart (below), because chrome that comes and goes moves the content beside
or below it
([measurements](../explorations/performance-loop/design-rule-measurements.md#regions-that-moved)).
An operational footer can show a longer update or an action that needs attention.
Its header and count metadata stay fixed when it resizes the list viewport.
So a region keeps its slot while its content is absent, and holds the height it will
have: one toolbar slot at the top of the navigation that every main tab fills with its
own toolbar at one height while each is one line (the Files filters, the Commits
`Show merges` bar, the Pulls and Issues filters), the Commits toolbar and metadata band
from the server at a repository’s root, a scrollbar gutter on the tree and the preview
pane, the shortcut strip’s row, a view tab bar in every file, a run badge’s width, the
Pulls tab’s count line and its age column, the Files totals’ ignored line, which a
folder with nothing ignored does not have
([Navigation Metadata Line](#navigation-metadata-line)), and the pull request, issue,
and stack headers’ rows ([Page Headers](#page-headers),
[Layout](project/architecture/arch-plugin-github-interface.md#layout)). In a pane too
narrow for a toolbar’s controls the toolbar wraps instead of cutting them
([Navigation Toolbars Wrap](#navigation-toolbars-wrap)), and the slot is as tall as the
lines of the toolbar in front.
There a tab switch can move the panel under the slot, and the Commits slot gains a line
when its tally lands, if the tally is wider than the pane; the Treemap’s legend row
likewise holds one line and takes as many as its entries wrap to
([Folder Treemap](project/architecture/arch-interface-files.md#folder-treemap)), which
`tests/test_treemap_legend_hover_chrome.py` holds at one line where they fit.
The slot after a page’s title holds the View on GitHub button’s width from first paint;
on a page with no counterpart, such as a file that is not committed, it gives that width
back when the server says so, and what follows the title on its line moves back by it,
once ([View Headers](#view-headers)). Heights are in line units, or struts of the
controls a row holds, never pixels measured in one engine, because WebKit’s font metrics
differ from Chrome’s. Where a region’s size is its data’s and arrives a moment after the
rest, as the File Overview’s first rollup does, the view holds its first paint for that
data, briefly, with the previous view still shown.
The Files tree holds its first paint until the Files toolbar has its controls, so a
toolbar that wraps in a narrow pane is at its height before the tree shows under it.
The toolbar is drawn just before the tree’s first rows, so no row waits for it, and the
hold ends at a bound, so a toolbar that never loads does not hide the tree; the bound
and its measurement are beside the rule in `static/styles.css`. The server draws the tab
an address lands on in front, a commit’s address on Commits, so a landing never shows
one tab’s chrome and then swaps it; a toolbar that cannot load says so in its slot
rather than pulsing.
`tests/test_reserved_chrome.py` pins the rules.

### Loading Chrome

Transient loading chrome has a quiet period through the shared `.mb-delayed-loading`
utility, whose length is `--loading-state-delay` in `styles.css`. The placeholder
reserves its final layout immediately but stays invisible long enough for synchronous
work and fast local requests to replace it before paint.

**Loading chrome does not appear inside the quiet period.** This holds at every grain.
A subtree expanding under the cursor usually beats the eye, so give the request a chance
to finish before drawing any progress.

Selection feedback is distinct from loading chrome.
When file or Git navigation can retain useful preview content, the shell immediately
updates the selected navigation row and route while leaving the retained preview
unchanged at full opacity.
The shell still adds `.preview-navigation-pending` and `aria-busy` under the current
claim, but this is an accessibility and instrumentation state, not a visual treatment.
It adds no sheet, filter, cursor, per-element styling, or animation while work is
pending. The state ends at the selected view’s painted-readiness boundary.
A stale claim cannot clear or retain it.

An asynchronously rendered replacement mounts in a transparent, inert stage while the
prior useful surface stays visible, and replaces it in one step once its renderer is
ready, so no empty container, duplicate surface, or blank frame shows; the
[browser shell](project/architecture/arch-browser-shell.md) holds the staging mechanism.

An empty or error preview has no useful surface to retain.
It keeps the longer shell wait (`LOADING_INDICATOR_DELAY_MS`) before installing a
neutral spinner, which still uses `.mb-delayed-loading`. Ready content always wins
immediately: do not add a minimum spinner duration, progress bar, or transition that
delays usable content merely to complete an animation.
The shell ships the preview pane holding that neutral spinner rather than an empty
state, because every route that serves the shell selects something; the first selection
retains it until its view is ready.
The prompt to select a file appears only when nothing is selected and nothing is
loading, and switching navigation tabs changes neither.

After a successful atomic replacement, `animatePreviewContentArrival` applies one
compositor opacity animation to the incoming foreground content root, from
`PREVIEW_ARRIVAL_START_OPACITY` to full over `PREVIEW_ARRIVAL_DURATION_MS`
(`static/app.js`) with `ease-out`. The preview pane’s theme background never animates,
so the handoff cannot pulse white in light mode or flash pale in dark mode.
The old preview never fades out, the new preview is usable immediately, and the shell
does not traverse or restyle the rendered document.
This small incoming-view treatment softens the paint boundary without reading as a
loading effect. `prefers-reduced-motion` skips it entirely.

The acknowledgement is measured separately from content readiness, as the performance
loop’s
[Attributing Stateful-Navigation Delay](../explorations/performance-loop/README.md#attributing-stateful-navigation-delay)
describes.

High-churn navigational rows update hover, focus, and selection backgrounds without a
transition so the visible answer does not ease in behind the input.
Motion belongs on the single incoming preview, not on each row crossed while scrolling.

### Loading States Are Shapes, Not Sentences

1. **Case 1, quiet update.** Keep the current view steady for quick work and background
   freshness checks that the reader is not waiting on.
   Work that finishes within `--loading-state-delay` shows no loading chrome.
2. **Case 2, missing content.** Reserve the page, section, row, or tally’s space and use
   breathing placeholders while its content arrives.
   Use a broad placeholder when only the region’s shape is known.
   Reuse the neutral pulse of the navigation tally.
3. **Case 3, visible content receiving updates.** Keep usable results in place.
   Use one small, delayed Files-scan spinner in the surface’s status area or in the
   initiating control while data fills in.
   A crawl with a measured count can show that count in its status row.

Choose one case per surface for a given operation.
A stack with some members fetching and others queued uses one mark while its comparison
is usable. A chooser whose list has yet to arrive uses a placeholder in the list’s slot.
Both use `createLoadingProgress` in `static/plugin-sdk-views.js`: `missing` builds the
breathing rows and `updating` uses the Files-scan glyph.
The caller supplies an accessible name, and the component keeps it out of visible copy.
Keep the same node mounted while an operation reports more than one answer so it keeps
its delay. A quick or passive update needs no visual node.

Shell and plugin scripts use the shared helpers to build the loading chrome.
Views own the status slot and the amount of space it reserves.
**Never write progressive status sentences (`"Loading…"`, `"Refreshing…"`,
`"Fetching…"`, `"Checking…"`, `"Reading…"`, `"Listing…"`, `"Searching…"`, `"Opening…"`,
`"Grouping…"`, or bare `"Scanning…"`) into visible DOM copy.**
`test_only_the_sdk_constructs_browser_progress_markup` in
`tests/test_design_vocabulary.py` keeps the shared component’s internal classes out of
view scripts, and `tests/test_loading_states.py` AST-scans shipped browser scripts and
HTML templates to reject visible progressive status text outside non-visual accessible
names (`aria-label`, `sr-only`, `createLoadingProgress`, `mountOperationalStatus`
working labels, tooltips, and input placeholders).

`mountOperationalStatus` uses the same mark for a working model in its scoped host.
Paused and failed operations still show their state and remedy immediately.
Loading chrome shows only while a request or job is in flight, never because data is
absent: a paused, held, failed, or signed-out state shows its sentence or nothing.
A GitHub snapshot’s view reads that from `refreshWork`
([Refresh Holds](project/architecture/arch-plugin-github.md#refresh-holds)). Use
`renderIndexProgress` in that status slot when a scan has a factual count to show.

### Progress Spinners Stay Neutral

The Files scan and shared activity mark use the same gray track and accent tokens.
Reduced motion leaves the activity mark visible and still.

### Refreshing Content

Keep rendered content in place and usable while a refresh checks it.
A passive check can stay quiet.
A longer incremental load uses case 3 in its status slot, clear of the content.

An **existing factual** age or the label of a record being rechecked can briefly
**breathe** as freshness feedback—never replace it with synthetic `"Refreshing…"` text,
and never mount a bare `.mb-refreshing-text` node outside a `.mb-refreshing-group`
container. Its opacity eases down and back once every `--refreshing-text-period`,
starting only after `--loading-state-delay`, so a refresh that lands within the quiet
period shows nothing.
A status text that breathes, such as a page’s factual age line or a retry notice,
carries `aria-busy="true"` while it does; if no factual age exists yet, mount a delayed
`createLoadingProgress("updating", ...)` spinner instead.
The navigation’s Refresh shows its own spinner after a press.
Names and titles that breathe sit in rows that stay usable links and tree items, so
their breathing is paint alone and nothing marks them busy.

- `.mb-refreshing` breathes the element it is on.
- `.mb-refreshing-group` breathes the `.mb-refreshing-text` elements inside it, so a
  list toggles one container and a row drawn into it later joins.
  A view that draws rows into a breathing list brings them to the same beat
  (`alignRefreshing` in the GitHub plugin).
- **Primary ink only.** Primary ink dims to `--refreshing-text-dim-opacity` and keeps
  4.5:1 at its dimmest in both themes.
  Muted ink cannot dim and keep 4.5:1, so a muted line takes `.mb-refreshing-muted` as
  well: it is drawn in `--text` at the opacity that reproduces `--muted`
  (`--refreshing-muted-rest-opacity`, an OKLab difference under a just-noticeable one)
  and lifts toward full ink instead.
  Status inks (change badges, line stats, state icons) never breathe.
- **One container per surface:** the pull request page’s age line, a changed-files
  tree’s folder and file names, the Pulls operational status, and the titles of the rows
  in view whose own data GitHub is being read for.
  A record the background prefetch reads ahead of the reader is a refresh the clock asks
  for, so its row does not breathe.
  A tree’s file that the comparison does not hold is muted, and its name breathes as a
  muted line does.
- **Opacity only**, so the compositor runs it with no main-thread style, layout, or
  paint, and starting it costs one style recalculation per breathing element, which the
  tree’s window bounds.
  The measurements and the contrast figures are beside the tokens in
  `static/styles.css`.
- `prefers-reduced-motion: reduce` stops it: the text stays as it rests, and a status
  text’s `aria-busy` still says a refresh runs.

A Group by choice’s first sections are the one wait that dims what is shown
([Grouping the Files Tree](project/architecture/arch-interface-files.md#grouping-the-files-tree),
Waiting): the tree on screen then is not the content being checked but the arrangement
the reader left, and the reader is waiting for the new one, so past the quiet period it
dims to its own token, `--loading-dim-opacity`, while the scan row says what is coming.
Nothing else takes that token.

What a stale view says follows from the same rule.
Stale data that can be refreshed is being refreshed, so a view shows its plain age
(“Fetched 3 min ago”, “Updated 3 min ago”) and never “may be out of date”.
It names a problem only when no refresh can run: offline, held by GitHub’s rate limit
until a stated time, a failure with Retry or Refresh, or a setup message.
A page left open refreshes again each time its data goes stale, at most once a freshness
window, rather than settling into a stale state.
A pull request page breathes its age line only for a refresh that is news: GitHub
changed the pull request since the record (the envelope’s `changed` or `head_moved`),
the reader asked for it, or nothing is cached yet.
A refresh the clock alone asks for runs without a word, and the page repaints if it
brings anything, since a record nothing says changed almost never has.
The skeleton and spinner forms above remain for content with nothing usable cached.
`test_refreshing_text_breathes_on_the_compositor_and_keeps_its_contrast` holds the
utility, its tokens, and its contrast, and
`test_no_pull_request_surface_says_it_may_be_out_of_date` the copy.

### A Repaint Keeps Its Images

**A repaint never blanks an image whose address did not change.** Where it can, a view
keeps the image’s node: the Pulls tab patches a row in place and builds its metadata
line, avatar and all, again only when the author or the avatar changed, and the pull
request page keeps its conversation’s sections and its header’s parts across tabs and
polls. Where a repaint builds an image again, as the pull request page builds its
header’s actor when the actor or the avatar changes, the image is created with
`loading="eager"`. So is an image that only the visible window creates, such as a Pulls
row’s avatar, which the list mounts again as it scrolls back.
The conversation’s avatars stay `loading="lazy"`, as a long document’s figures do, so
neither is asked for until the reader nears it.

The reason is WebKit, the macOS app’s engine: a lazy image waits for layout before it
asks for its bytes, and WebKit then asks the network again rather than use the copy it
holds, leaving the image blank for several frames; an eager one takes the copy in its
first frame. Chrome reuses the copy either way.
An image whose address does change is a new image, and its slot keeps its size, so its
arrival moves nothing.
A node replaced under a still pointer is also a new target for hover and focus: the
tooltip restarts its delay and a focused control’s focus goes to the body, which is the
other reason the header keeps its parts.
`test_the_header_keeps_its_nodes_and_each_avatar_loads_by_its_placement` checks, in a
browserless DOM, each avatar’s loading by placement and which of the header’s nodes a
repaint keeps or builds: their attributes and node lifecycle, not their paint.

A Markdown document is built again each time its file is entered; switching between its
Document and Source views keeps it.
KPress writes its images lazy, and one far down a long document should wait for the
reader. So an image the page has already loaded, at an address that names its bytes, is
made eager and takes the copy the page holds; an image the page has not loaded stays
lazy.

A served file’s address names its bytes by a version.
Each render answers, beside its HTML, `raw_versions`: for each served file the document
embeds, a token of the file’s resolved path, size, modification and change times, inode,
and device, of the trust profile and its sandbox policy, and of the build, read when the
render is asked for, which is on every entry.
The link enhancer puts the version in the file’s `/raw` address, so a replaced file is a
new address.
`/raw` keeps a raster image’s answer for a long time at the version the file
has now, and revalidates every other, an SVG’s included, since its sandbox differs by
trust profile (`SECURITY.md`); a revalidated image the page holds is still taken from
its copy. So the page reuses what it holds at an address without asking whether the file
changed: an image whose file changed has a new address, which the page does not hold,
and loads lazily there.
That holds for a hidden file, a file behind a link, a file deeper than the shell’s event
stream watches, and a replacement that keeps the file’s size and time, because the
version is read from the file, not heard from the shell.
On a pinned revision a file never changes at its address, and an image from another
origin, a scheme-relative `//host/badge.svg` on another host included, is that host’s to
keep fresh, so both are held too.
A served address without a version, which is any past `_MAX_RAW_VERSIONS` files of a
render (`server.py`), and an absolute or scheme-relative address on the page’s own
origin can change under the page, and are never held.

A held served image is made eager before its address is set, its authored address
removed first: an eager image asks for its address at once, and the authored one,
relative to the document, is not where the image is served.
A held image from another origin keeps the address its author wrote, so it has to be
eager before the page adopts it: a trusted render is parsed in a template, whose
document loads nothing, and the template’s images the page holds are made eager there.
The page remembers `MAX_HELD_IMAGES` images (the Markdown plugin’s `place-rendered.js`)
and past that forgets the one loaded least recently; the costs behind both bounds are
beside their constants.

The rule has its limits.
A version is read when the document is rendered, so a document on screen keeps the image
it has until it is entered again.
Which file an address names is decided in the page (`builtin_plugins/markdown/links.js`)
and predicted by the server (`embedded_resources.py`); an address the prediction misses
is left unversioned, and its image is not held.
An image from another origin is held while the page lives, so a change on that host
shows after a reload.

`test_a_reentered_document_takes_the_images_the_page_holds` checks, in a browserless
DOM, with the production placement and link enhancer running as a mount runs them, which
images are eager, the order in which their attributes change and they are placed, that
an outside image the page holds is eager before it is placed, that a replaced file’s new
version loads lazily, that an unversioned address and one on the page’s own origin are
never held, and the bound and which image goes past it: attributes and the record, not
loading or paint. `tests/golden/cli-ui-markdown-image-reentry.tryscript.md` is its
transcript. `tests/test_raw_versions.py` checks which files a render versions, that a
replaced file gets a new version, and which `/raw` answers are kept and which
revalidated.
[Design Rule Measurements](../explorations/performance-loop/design-rule-measurements.md#a-repaint-keeps-its-images)
has the WebKit and Chrome frame counts behind each part of this rule.

## Text Selection

Text selection is content behavior.
Informational text—including versions, paths, errors, logs, file contents, status
explanations, and labels—must remain selectable for search, copying, and debugging.
Disable selection only on controls whose primary behavior is clicking, dragging,
toggling, or navigation.

- **Browser shell:** HTML text is selectable by default.
  Never put `user-select: none` on a container whose descendants include content.
  Do not set `user-select: none` on a broad container because its children are mostly
  interactive. A control that shows or hides content is a disclosure toggle and takes the
  shared rule in
  [Disclosure Toggles Never Select Text](#disclosure-toggles-never-select-text).
  Pair every `user-select` with `-webkit-user-select`, which is the only one WebKit
  reads.
- **Native macOS app:** SwiftUI `Text` and AppKit `NSTextField` labels default to
  non-selectable, so every informational surface must opt in at the surface level rather
  than relying on ad hoc per-label modifiers.
  Apply `.textSelection(.enabled)` at the root of each SwiftUI informational pane or
  status view, use `NSTextField.selectableLabel` or
  `NSTextField.selectableWrappingLabel` for AppKit informational labels, and use
  `PathText` for single-line middle-truncated paths
  (`apps/macos/Sources/Metabrowser/PathText.swift`). Leave selection disabled only on
  interactive controls whose primary behavior is clicking, dragging, toggling, or list
  selection (buttons, toggles, disclosure toggles, title-bar controls, and list-row
  pickers).

## Interface Copy

Product chrome includes navigation, controls, dialogs, tooltips, status regions, empty
states, errors, and plugin-owned controls around file content.
Its text is part of the component contract and receives the same review as behavior,
layout, typography, and color.

### One Role Per Element

Adjacent text elements must not repeat the same information.

| Element | Purpose | Avoid |
| --- | --- | --- |
| Label | Identify a control, field, or region | Instructions and status |
| Placeholder | Show the input’s accepted content or format | Essential labels and repeated instructions |
| Hint | Explain a non-obvious interaction or shortcut | Restating the label or visible action |
| Status | Report scope, progress, outcome, or recovery | Repeating the placeholder or control label |
| Empty state | Explain what is absent and whether the state is final | Blank panels and false finality during loading |
| Error | State what failed and, when useful, the next action | Stack traces, implementation terms, and generic failure text |
| Tooltip | Add supplementary context | Information available nowhere else |

If removing a sentence loses no information because an adjacent label, control, or
visual state already communicates it, remove the sentence.
Instructional copy that asks the reader to change interface state must carry the
relevant action in the same component; it must not direct the reader to a control
somewhere else. When an adjacent control already makes the action clear and no
explanation is needed, omit the instructional copy.

### State Language

Use a consistent progression:

- Idle text reports scope or availability.
- Active work uses a progressive verb and a Unicode ellipsis, such as “Searching 283
  files…”
- Completion reports a result, count, or explicit empty state.
- A recoverable failure says what could not be completed and gives one relevant next
  step.

Do not announce success when the resulting state is already obvious.
Do not use a print-specific, plugin-specific, or implementation-specific explanation for
an effect that applies to the whole view.

### Style

- Use sentence case and the terms already used by the surrounding interface.
- Prefer one short sentence.
  Add a second only for recovery or material incomplete state.
- Remove filler such as “currently,” “simply,” “just,” and “successfully.”
  Use “only” when it changes the meaning.
- Use exact counts and cutoffs when known.
  Format counts for the user’s locale and use the correct singular or plural form.
- Control labels and placeholders have no terminal punctuation.
  Status, empty, and error sentences use terminal punctuation; active progress ends in
  an ellipsis.
- Describe user-visible effects, not payloads, providers, caches, exceptions, or other
  implementation details.

### Accessibility

Visible labels remain the source of accessible names; a placeholder is not a label.
A live-region message must make sense when announced without nearby visual context and
must not repeat an instruction the user has already heard.
Delay transient progress text when work normally completes before it can be read.
Essential guidance remains persistent and does not exist only in a tooltip, color, or
animation.

### Chrome Copy Review

Every change to product chrome includes a copy review of the changed component and its
adjacent text. Review idle, loading, success, empty, partial, truncated, and failure
states that the component supports.
Confirm that each text element has one role, terminology and state language are
consistent, recovery advice is actionable, and no sentence duplicates visible
information. Exercise narrow layouts and keyboard or assistive-technology announcements
where the copy can wrap, truncate, or update dynamically.
Behavior tests should protect meaningful state distinctions and recovery guidance
without freezing incidental wording throughout the codebase.

## Accessibility Checklist

- Every interactive element is reachable and operable by keyboard.
- Icon-only controls have an accessible name.
- Focus remains visible against both themes.
- Status does not rely on color alone.
- Text meets contrast requirements at its actual size and weight.
- Tooltips supplement, rather than replace, persistent labels for essential controls.
- Shortcut keycaps have canonical visible and spoken names, and actionable shortcut
  controls expose registry-derived `aria-keyshortcuts` when their physical binding is
  representable accurately.
- Modal dialogs label themselves, keep background content inert, contain focus, and
  restore focus on every close path.
- Print views hide host chrome and retain the rendered document or source content.

## Native macOS App

The native AppKit and SwiftUI shell in `apps/macos/` shares the principles above and
adds rules specific to macOS chrome and native views:

- **Selectable informational text:** Every native surface that displays information to
  the user—Settings panes, About, status and error views, Open URL prompts and examples,
  and web-pane headers and error overlays—keeps its text selectable and copyable
  ([Text Selection](#text-selection)).
- **Anchored loading chrome and consistent status typography:** Full-window loading
  states (`StartingView` in `apps/macos/Sources/Metabrowser/StatusView.swift`) anchor
  the spinner, primary status line, and target path at a stable vertical position so
  variable details (queue notices and clone progress) appear and wrap below without
  shifting the header ([Regions Keep Their Boxes](#regions-keep-their-boxes)). Every
  secondary status line beneath the headline uses one shared body font
  (`SettingsTypography.body`) and one muted secondary ink rather than mixing `.callout`
  sizes or alternating primary and secondary text colors.
- **Title-bar drag space and fixed navigation slots:** `NavigationTitleBar` reserves a
  fixed chooser slot bounded by `NavigationTitleBar.maxChooserSlotWidth` so the Back and
  Forward arrows keep the same horizontal position regardless of repository name length.
  Long repository names truncate with a tail ellipsis before the chooser chevron, while
  `TitleBarTitleView` sizes its frame to its visible text and chevron
  (`preferredWidth(maxWidth:)`) so empty space between a short name and Back stays
  outside the non-draggable control and drags or zooms the window like the rest of the
  title bar.
- **Unified hover plates, transitions, focus behavior, and pointing-hand cursors:**
  Every interactive control across the native macOS shell shares one interaction
  contract (`NativeChromeStyle` in `ShellCore` and `ChromeHoverPlate` / `ChromeButton` /
  `ChromePushButton` / `ChromeHoverPlateController` in `ShellViews`). Every clickable
  title-bar control (folder chooser, Back/Forward arrows, copy-link icon, internal URL
  button, and trailing `MB` mark dropdown), `WebPane` header button, and `FindBar` step
  arrow draws the same continuous rounded hover plate (`NativeChromeStyle.cornerRadius`)
  at one aligned control height (`NativeChromeStyle.titleBarControlHeight`) with smooth
  ease-out hover and press transitions (`NativeChromeStyle.hoverTransitionDuration` /
  `pressTransitionDuration`) that collapse to instant changes when macOS Reduce Motion
  is active. Frameless `ChromeButton` controls and title-bar chrome refuse keyboard first
  responder (`refusesFirstResponder = true`, `focusRingType = .none`) so clicking
  title-bar or header controls never draws a narrow icon focus ring or steals keyboard
  focus and `⌘←`/`⌘→` navigation away from the active page or search field.
  Every Settings, Setup, Doctor, Updates, Welcome, Status, and dialog push button routes
  through `NativePushButton` / `ChromePushButton`, and SwiftUI toggles and disclosures
  apply `.nativePointerCursor()`. Enabled interactive controls show
  `NSCursor.pointingHand` via leak-free AppKit `resetCursorRects()` and `.cursorUpdate`
  tracking (invalidated whenever `isEnabled` changes), while disabled controls never
  show a hover plate and keep the standard arrow cursor.
  `NativeChromeInteractionTests` enforces these primitives structurally across
  `apps/macos/Sources/`.
- **External links:** Native SwiftUI links that open a URL in the default browser use
  `ExternalLink` (`apps/macos/Sources/Metabrowser/ExternalLink.swift`, backed by
  AppKit’s `ExternalLinkButton`) rather than a bare SwiftUI `Link`: system link color,
  trailing `arrow.up.right` icon, hover underline, native pointing-hand cursor,
  destination URL tooltip, and link accessibility so every click activates navigation
  cleanly inside selectable panes.
- **About and Settings:** About reports both the native macOS app version and, when a
  verified CLI backend is connected, the `metab` CLI version
  (`AppIdentity.aboutCLIVersionLine`), leaving exact executable paths to Settings.
  About’s connected CLI line and credit lines match AppKit’s standard About version-line
  font (`NSFont.labelFontSize`) and ink (`NSColor.controlTextColor`) so both version
  lines share one type size and color.
  Settings panes and native input panels (`OpenURLWindowController`,
  `CLISetupPromptWindowController`) use one legible proportional size
  (`SettingsTypography.body` / `NSFont.systemFontSize`, distinguishing hierarchy with
  bold headings and primary vs.
  secondary ink rather than smaller proportional prose) paired with a smaller monospaced
  size (`SettingsTypography.monospaced` / `NSFont.smallSystemFontSize`) for copyable
  commands, agent instructions, URL examples, paths, and raw diagnostic reports.
  Settings panes keep one vertical scroller per pane and leave window sizing to AppKit.
- **Error and warning presentation:** Keep native error and warning chrome minimal and
  calm. Put the semantic color on a compact SF Symbol icon (`xmark.octagon.fill` tinted
  red for errors; `exclamationmark.triangle.fill` tinted amber for warnings) and render
  all error and warning prose in primary or secondary label ink (`NSColor.labelColor` /
  `.primary`, `.secondary`). Never paint whole error or warning paragraphs in bright red
  or orange.
- **Direct recovery actions over manual instructions:** Never tell a user in prose how
  to open a menu or find Settings when the app can act automatically or place a direct
  action button beside the message (`SetupRecoveryAction`: **Open CLI Setup…**, **CLI
  Setup…**, **Open Check Setup…**). Every error, alert, or empty state that requires
  configuring or checking `metab` (`OpenURLWindowController`, `PluginsView`,
  `FoldersSettingsView`, `CheckSetupView`, `StatusView`, and runtime/cache/event-log
  alerts) provides a direct button that opens the exact Settings tab needed.

## Review Checklist

When adding a component or plugin view:

1. Identify the existing primitive and tokens it can reuse.
2. Test narrow and wide panes, long paths, empty data, malformed data, and large data.
   If the view can show part of its content, check that continuing is reachable from the
   bottom as well as the top.
3. Review all chrome copy and adjacent text across supported states.
4. Check light theme, dark theme, keyboard focus, reduced motion, and print output.
5. Verify lazy mount and disposal behavior.
6. For shortcut or overlay work, verify the shared descriptor, key formatter, overlay
   lifecycle, spoken labels, and contextual availability instead of testing one surface
   in isolation.
7. Run Biome, TypeScript check-JS, and the relevant browser-side tests.

## Feature Interface References

These references describe how specific features use the shared design rules above.

### Grouping the Files Tree

[Grouping the Files Tree](project/architecture/arch-interface-files.md#grouping-the-files-tree).

### Folder Treemap

[Folder Treemap](project/architecture/arch-interface-files.md#folder-treemap).

### Folder Views Are Tabs

[Folder Views Are Tabs](project/architecture/arch-interface-files.md#folder-views-are-tabs).

### Folder Overview Is a Panel Stack

[Folder Overview Is a Panel Stack](project/architecture/arch-interface-files.md#folder-overview-is-a-panel-stack).

### Folder Rollup Loading

[Folder Rollup Loading](project/architecture/arch-interface-files.md#folder-rollup-loading).

### Git History

[Git History interface reference](project/architecture/arch-interface-git-history.md#git-history).

#### Lane Colors

[Lane Colors interface reference](project/architecture/arch-interface-git-history.md#lane-colors).

#### Commit Nodes

[Commit Nodes interface reference](project/architecture/arch-interface-git-history.md#commit-nodes).

#### History Rows

[History Rows interface reference](project/architecture/arch-interface-git-history.md#history-rows).

#### Git Commit Summary

[Git Commit Summary interface reference](project/architecture/arch-interface-git-history.md#git-commit-summary).

#### Short Commit IDs

[Short Commit IDs interface reference](project/architecture/arch-interface-git-history.md#short-commit-ids).

#### Branch Chips

[Branch Chips interface reference](project/architecture/arch-interface-git-history.md#branch-chips).

##### One Size

[One Size interface reference](project/architecture/arch-interface-git-history.md#one-size).

##### Kinds and Forms

[Kinds and Forms interface reference](project/architecture/arch-interface-git-history.md#kinds-and-forms).

##### Which Kind Each Context Gets

[Which Kind Each Context Gets interface reference](project/architecture/arch-interface-git-history.md#which-kind-each-context-gets).

##### Color

[Color interface reference](project/architecture/arch-interface-git-history.md#color).

##### Action Menu

[Action Menu interface reference](project/architecture/arch-interface-git-history.md#action-menu).

##### Compact Labels in Tight Spaces

[Compact Labels in Tight Spaces interface reference](project/architecture/arch-interface-git-history.md#compact-labels-in-tight-spaces).

#### Merge Direction

[Merge Direction interface reference](project/architecture/arch-interface-git-history.md#merge-direction).

#### File Change Status

[File Change Status interface reference](project/architecture/arch-interface-git-history.md#file-change-status).

### Diffs

[Diffs interface reference](project/architecture/arch-plugin-diff-interface.md#diffs).

#### Inline Change Stats

[Inline Change Stats interface reference](project/architecture/arch-plugin-diff-interface.md#inline-change-stats).

#### Brief Change Line

[Brief Change Line interface reference](project/architecture/arch-plugin-diff-interface.md#brief-change-line).

#### Change Size Line

[Change Size Line interface reference](project/architecture/arch-plugin-diff-interface.md#change-size-line).

#### Diff Summary

[Diff Summary interface reference](project/architecture/arch-plugin-diff-interface.md#diff-summary).

#### Diff File Bar

[Diff File Bar interface reference](project/architecture/arch-plugin-diff-interface.md#diff-file-bar).

#### Diff Change Surfaces

[Diff Change Surfaces interface reference](project/architecture/arch-plugin-diff-interface.md#diff-change-surfaces).

#### Diff Toolbar

[Diff Toolbar interface reference](project/architecture/arch-plugin-diff-interface.md#diff-toolbar).

#### Diff Layout Control

[Diff Layout Control interface reference](project/architecture/arch-plugin-diff-interface.md#diff-layout-control).

#### Diff File Type Control

[Diff File Type Control interface reference](project/architecture/arch-plugin-diff-interface.md#diff-file-type-control).

### The Pull Request Page

[The Pull Request Page interface reference](project/architecture/arch-plugin-github-interface.md#the-pull-request-page).

#### Layout

[Layout interface reference](project/architecture/arch-plugin-github-interface.md#layout).

#### Text

[Text interface reference](project/architecture/arch-plugin-github-interface.md#text).

#### Conversation Timeline

[Conversation Timeline interface reference](project/architecture/arch-plugin-github-interface.md#conversation-timeline).

#### Chrome

[Chrome interface reference](project/architecture/arch-plugin-github-interface.md#chrome).

#### Guided Review

[Guided Review interface reference](project/architecture/arch-plugin-github-interface.md#guided-review).

#### Label Colors

[Label Colors interface reference](project/architecture/arch-plugin-github-interface.md#label-colors).

### The Pulls Tab

[The Pulls Tab interface reference](project/architecture/arch-plugin-github-interface.md#the-pulls-tab).

#### Pull Request Status Vocabulary

[Pull Request Status Vocabulary interface reference](project/architecture/arch-plugin-github-interface.md#pull-request-status-vocabulary).

##### GitHub’s Vocabulary

[GitHub’s Vocabulary interface reference](project/architecture/arch-plugin-github-interface.md#githubs-vocabulary).

##### The Vocabulary

[The Vocabulary interface reference](project/architecture/arch-plugin-github-interface.md#the-vocabulary).

#### A Pull Request’s State

[A Pull Request’s State interface reference](project/architecture/arch-plugin-github-interface.md#a-pull-requests-state).

#### A Pull Request’s Readiness

[A Pull Request’s Readiness interface reference](project/architecture/arch-plugin-github-interface.md#a-pull-requests-readiness).

##### On the Pull Request Page

[On the Pull Request Page interface reference](project/architecture/arch-plugin-github-interface.md#on-the-pull-request-page).

##### In the Pulls Tab and on Stacks

[In the Pulls Tab and on Stacks interface reference](project/architecture/arch-plugin-github-interface.md#in-the-pulls-tab-and-on-stacks).

#### Pull Request Numbers

[Pull Request Numbers interface reference](project/architecture/arch-plugin-github-interface.md#pull-request-numbers).

#### One Order for a Pull Request’s Fields

[One Order for a Pull Request’s Fields interface reference](project/architecture/arch-plugin-github-interface.md#one-order-for-a-pull-requests-fields).

#### Authors Follow Pull Requests

[Authors Follow Pull Requests interface reference](project/architecture/arch-plugin-github-interface.md#authors-follow-pull-requests).

#### Titles

[Titles interface reference](project/architecture/arch-plugin-github-interface.md#titles).

#### Rows

[Rows interface reference](project/architecture/arch-plugin-github-interface.md#rows).

### The Agents Views

[The Agents Views interface reference](project/architecture/arch-plugin-agents.md#the-agents-views).

#### Session Rows

[Session Rows interface reference](project/architecture/arch-plugin-agents.md#session-rows).

#### Session Links

[Session Links interface reference](project/architecture/arch-plugin-agents.md#session-links).

#### The Session List’s Table

[The Session List’s Table interface reference](project/architecture/arch-plugin-agents.md#the-session-lists-table).

### Stacks

[Stacks interface reference](project/architecture/arch-plugin-github-interface.md#stacks).

#### The Stack Page

[The Stack Page interface reference](project/architecture/arch-plugin-github-interface.md#the-stack-page).

##### A New Comparison

[A New Comparison interface reference](project/architecture/arch-plugin-github-interface.md#a-new-comparison).

##### The Stack Page’s Spacing

[The Stack Page’s Spacing interface reference](project/architecture/arch-plugin-github-interface.md#the-stack-pages-spacing).

#### Stack Groups in the Pulls Tab

[Stack Groups in the Pulls Tab interface reference](project/architecture/arch-plugin-github-interface.md#stack-groups-in-the-pulls-tab).

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
