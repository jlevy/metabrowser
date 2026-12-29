# Fontset Rationales

Concise descriptions of Metabrowser’s seven fontsets, in menu order, explaining why each
trio of sans-serif, serif, and monospace faces fits together and which adjustments align
them optically. For individual typeface backgrounds, see
[Typeface Histories](typeface-histories.md); for the shared tuning mechanisms, see
[Font Notes](README.md#shared-harmony-adjustments).

| Fontset | Sans-Serif | Serif | Monospace | Summary |
| --- | --- | --- | --- | --- |
| KPress *(default)* | Source Sans 3 | PT Serif | SF Mono | Humanist-inflected American gothic UI paired with crisp wedge serifs and native macOS code. |
| Public | Public Sans | Gelasio | Google Sans Code | Civic American gothic chrome, French-transitional prose, and closely matched variable code. |
| Hanken | Hanken Grotesk | Charis SIL | Google Sans Code | Compact neo-grotesque chrome paired with Fournier-rooted book serifs and variable code. |
| Hyperlegible | Atkinson Hyperlegible Next | Gelasio | Google Sans Code (`ss01`) | Low-vision-first interface disambiguation paired with warm screen serifs and single-story-`g` code. |
| Noto | Noto Sans | Noto Serif | Google Sans Code (`ss01`) | Pan-Unicode humanist superfamily paired with Google’s matching variable coding monospace. |
| Plex | IBM Plex Sans | IBM Plex Serif | IBM Plex Mono | One purpose-built corporate superfamily engineered from a single skeleton across all three roles. |
| System | OS sans (`SF Pro`) | OS serif (`New York`) | OS mono (`SF Mono`) | Platform-native system typography with zero webfont downloads and automatic optical sizing. |

## 1. KPress *(Default)*

- **Faces:** Source Sans 3 · PT Serif · SF Mono
- **Summary:** Humanist-inflected American gothic UI paired with crisp editorial wedge
  serifs and native macOS code.
- **Rationale:** KPress unites three distinct lineages that agree on rhythm and clarity:
  Paul Hunt’s Source Sans 3 for interface chrome, ParaType’s wedge-serifed PT Serif for
  long-form Markdown prose, and Apple’s SF Mono (falling back cleanly to platform
  monospace off macOS) for code.
  Source Sans 3 and PT Serif share nearly identical cursive italic angles (about 11.5°),
  open lowercase `e` apertures, and balanced mid-range x-heights, while SF Mono’s crisp
  flat-apex capitals and clean oval counters sit naturally inline beside Source Sans 3.
- **Harmony customizations:** Preserves the baseline KPress typography with gentle
  weight tuning—lifting Source Sans 3’s light stop slightly on its variable axis and
  moderating PT Serif’s bold weight—while applying tabular numerals and disabling
  monospace ligatures.

## 2. Public

- **Faces:** Public Sans · Gelasio · Google Sans Code
- **Summary:** Civic American gothic chrome, French-transitional Georgia-metric prose,
  and closely matched variable code.
- **Rationale:** Built for calm, documentary clarity across dense interfaces and prose.
  Public Sans and Gelasio share an unhurried 8° italic slant and generous open counters,
  pairing civic plainness in navigation with French transitional warmth in reading
  views. Google Sans Code mirrors Public Sans’s compact lowercase `e` and flat-apex
  capital `A` almost one-for-one, keeping its native double-story `g` to agree with
  Public Sans.
- **Harmony customizations:**
  - Substitutes `Noto Sans` numerals (`U+0030–0039`, scaled slightly upward via
    `size_adjust`) on Public Sans so tabular numbers stay compact and drop Public Sans’s
    default slashed zero in UI prose.
  - Scales Gelasio upward via `size_adjust` to match Public Sans’s taller x-height and
    cap height, and moderates Gelasio’s bold weight.
  - Scales Google Sans Code slightly downward via `size_adjust` and sets fuller regular
    and bold variable weights so inline code holds even darkness beside Public Sans’s
    heavier stems.
  - Opens prose line height and tightens uppercase label scaling so wrapped inline code
    pills stay clear of adjacent lines and uppercase chrome stays proportional.

## 3. Hanken

- **Faces:** Hanken Grotesk · Charis SIL · Google Sans Code
- **Summary:** Compact neo-grotesque chrome paired with Matthew Carter’s Fournier-rooted
  book serif and variable code.
- **Rationale:** Hanken brings together three restrained, bookish faces that share
  compact proportions and double-story `a` and `g` uprights.
  Hanken Grotesk keeps narrow rails tidy without feeling rigid, Charis SIL brings 280
  years of Fournier-to-Charter editorial polish through its chamfered serifs and
  matching modest x-height, and Google Sans Code echoes Hanken’s diagonal `s` spine and
  rounded `e` eye while carrying true cursive italics across all three roles.
- **Harmony customizations:**
  - Scales Charis SIL slightly upward via `size_adjust` to align its heights with Hanken
    Grotesk.
  - Scales Google Sans Code downward via `size_adjust` (keeping its native double-story
    `g` to match Hanken Grotesk) and lightens its regular and bold variable weights to
    balance Hanken Grotesk’s lighter stems.
  - Lifts Hanken Grotesk’s medium and bold weights on its variable axis for clear UI
    hierarchy, and tunes prose line height and uppercase label scaling.

## 4. Hyperlegible

- **Faces:** Atkinson Hyperlegible Next · Gelasio · Google Sans Code (`ss01`)
- **Summary:** Low-vision-first interface disambiguation paired with warm screen serifs
  and single-story-`g` code.
- **Rationale:** Built for unmistakable character recognition across dense UI and code.
  Atkinson Hyperlegible Next leads the interface with maximally distinct letterforms,
  while Gelasio supplies relaxed long-form prose at a matching x-height so moving
  between navigation and reading stays steady.
  Google Sans Code matches Atkinson’s single-story `g` so inline code echoes the
  surrounding sans anatomy.
- **Harmony customizations:**
  - Substitutes `Noto Sans` numerals (`U+0030–0039`, scaled downward via `size_adjust`
    to match Atkinson’s x-height) on Atkinson Hyperlegible Next, replacing Atkinson’s
    reverse-slashed zero with a quiet plain zero so prose digits do not clash with
    code’s forward-slashed zero.
  - Enables OpenType `ss01` (single-story `g`) on Google Sans Code, scales it downward
    via `size_adjust`, and slightly lightens its variable weights to match Atkinson’s
    height and stem weight.
  - Scales Gelasio slightly downward via `size_adjust` to match Atkinson’s cap height,
    moderates Gelasio’s bold weight, and tunes prose line height and uppercase label
    scaling.

## 5. Noto

- **Faces:** Noto Sans · Noto Serif · Google Sans Code (`ss01`)
- **Summary:** Pan-Unicode humanist superfamily paired with Google’s matching variable
  coding monospace.
- **Rationale:** Noto Sans and Noto Serif were designed together by Steve Matteson for
  multi-script unity, sharing identical tall x-heights, cap heights, 12° cursive
  italics, and open humanist apertures across UI and prose.
  Google Sans Code completes the trio from the same Google Fonts ecosystem: its matching
  cap height and clean proportions keep inline code seated evenly inside Noto
  paragraphs.
- **Harmony customizations:**
  - Needs no `size_adjust` across roles because Noto Sans, Noto Serif, and Google Sans
    Code already share tall native heights.
  - Enables OpenType `ss01` (single-story `g`) on Google Sans Code so its lowercase `g`
    matches Noto Sans.
  - Slightly lightens Noto Serif’s regular and heading weights on its variable axis and
    moderates bold weights across all three roles so dense text stays crisp rather than
    heavy.
  - Opens prose line height, tightens inline-code scaling slightly, and scales uppercase
    labels to balance Noto’s tall x-height.

## 6. Plex

- **Faces:** IBM Plex Sans · IBM Plex Serif · IBM Plex Mono
- **Summary:** One purpose-built corporate superfamily engineered from a single skeleton
  across sans, serif, and code.
- **Rationale:** All three IBM Plex faces were drawn together by Mike Abbink and Bold
  Monday around one shared geometry: identical x-heights and cap heights, squared
  interior corners against smooth outer curves, double-story `a` and `g`, and
  Selectric-inspired cursive italics.
  Even IBM Plex Serif echoes Plex Sans’s flat capital `A` apex and horizontalized `s`
  spine, giving the workspace one consistent, engineered voice across sidebars, prose,
  and code.
- **Harmony customizations:**
  - Needs no `size_adjust` across roles because all three IBM Plex faces share identical
    native heights by design.
  - Moderates bold weights across all three roles (pairing IBM Plex Sans’s variable axis
    with IBM Plex Serif’s and IBM Plex Mono’s static weights) and gently lightens Plex
    Sans’s light and medium stops so Plex’s crisp strokes avoid looking overly dark.
  - Opens prose line height, slightly lifts inline-code scaling, and tunes uppercase
    label scaling.

## 7. System

- **Faces:** OS Native (`SF Pro` · `New York` · `SF Mono` on macOS)
- **Summary:** Platform-native system typography with zero webfont downloads and
  automatic optical sizing.
- **Rationale:** Defers to the operating system’s own interface, reading, and developer
  typefaces so Metabrowser blends straight into the desktop.
  On macOS, Apple’s SF Pro, New York, and SF Mono share an exact cap height, continuous
  Retina optical sizing on proportional text, and tight neo-grotesque alignment between
  SF Pro and SF Mono. Because the fonts are already installed on the host, pages render
  immediately and match surrounding macOS apps.
- **Harmony customizations:** Uses zero-network native system font stacks with tabular
  numerals, disabled monospace ligatures, and gently moderated prose bold weight.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
