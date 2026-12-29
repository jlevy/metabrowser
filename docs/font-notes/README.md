# Font Notes

Reference notes on the typefaces used in Metabrowser’s curated and system fontsets (plus
additional researched candidates), why each fontset trio fits together, and the optical
adjustments applied to harmonize sans-serif, serif, and monospace faces across the
interface.

- [Typeface Histories](typeface-histories.md) covers the origin, license, designer,
  historical lineage, and defining letterforms of eighteen researched typefaces (nine
  sans-serif, six serif, and three monospace—sixteen active across the seven fontsets
  plus Arimo and Radio Canada as researched candidates).
- [Fontset Rationales](fontset-rationales.md) covers all seven fontsets in chooser order
  (`KPress`, `Public`, `Hanken`, `Hyperlegible`, `Noto`, `Plex`, and `System`),
  explaining why each trio pairs cleanly and listing the harmony adjustments applied to
  each set.

## Shared Harmony Adjustments

Cross-foundry pairings rarely match out of the box in apparent height, stem darkness,
numeral width, or vertical spacing.
Across Metabrowser’s curated fontsets, five mechanisms align the three roles around each
fontset’s sans-serif anchor:

- **Optical height scaling (`size_adjust`):** Fixing each fontset’s sans-serif as the
  anchor, serif and monospace roles apply CSS `size_adjust` when needed so uppercase
  (`A`) and lowercase (`s`) heights align smoothly between chrome, prose, and inline
  code. Superfamilies whose faces already share heights (`Noto` and `Plex`) need no
  scaling.
- **Variable weight balancing:** Because sans-serif faces differ in regular stem
  thickness, variable weight axes tune regular, medium, bold, prose, and monospace
  weights per fontset so regular prose and inline code carry even visual color rather
  than relying on raw 400 and 700 stops.
- **Story matching on lowercase `g` (`ss01`):** `Google Sans Code` keeps its native
  double-story `g` in fontsets whose sans-serif uses a double-story `g` (`Public` and
  `Hanken`), and enables OpenType `ss01` (single-story `g`) in fontsets whose sans-serif
  uses a single-story `g` (`Hyperlegible` and `Noto`).
- **Unicode-range numeral overrides (`U+0030–0039`):** Where a sans-serif ships wide
  tabular digits or a slashed or reverse-slashed zero in prose (`Public` and
  `Hyperlegible`), the fontset substitutes `Noto Sans` numerals scaled via `size_adjust`
  to match the sans-serif’s heights, yielding compact, plain tabular digits in UI tables
  while leaving code’s forward-slashed zero distinct.
- **Vertical rhythm, inline code, and tabular defaults:** Per-fontset prose line height,
  inline-code scaling, and uppercase label scaling keep wrapped inline code pills clear
  of neighboring lines and keep small-caps labels proportional.
  Every fontset enables tabular numerals (`tnum`) and disables monospace programming
  ligatures so numeric columns align and code operators read literally.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
