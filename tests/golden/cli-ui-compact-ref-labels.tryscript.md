---
cwd: ../..
sandbox: false
---
# Golden Test: Corpus-Aware Compact Ref Labels

Space-tight navigation surfaces (currently Commits tab navigation rows) compact long Git
ref names with `compactRefLabel` and `compactRefLabels` in `static/plugin-sdk-views.js`
and pass the compacted visible text as `displayLabel` to `refChip` and `refChipHtml`,
while keeping the canonical full name in `data-tip-text`, `data-ref-menu`, interactive
`aria-label`, and non-button `.sr-only` text
([Branch Chips](../../docs/design-system.md#branch-chips);
[Compact Labels in Tight Spaces](../../docs/project/architecture/arch-interface-git-history.md#compact-labels-in-tight-spaces)).

This browserless session runs the production plugin SDK against a recording DOM and
pins:

- Short ref names remain untouched while long shared-prefix and shared-middle refs elide
  common subsequences within the grapheme budget.
- Single-sibling `compactRefLabel` calls include the label itself in the corpus and
  match `compactRefLabels`.
- Colliding refs resolve deterministically via bipartite matching, while peers that
  differ only inside every single-ellipsis cut window preserve their clean primary cut.
- Multi-code-point grapheme clusters (NFD combining marks, flags, ZWJ emoji) are never
  split across the ellipsis boundary.
- `refChip`, `refChipHtml`, and `mountRefMenus` keep full canonical labels in tooltips,
  menus, and assistive text, and fall back to `label` when `displayLabel` is empty.

```console
$ node tests/dom/compact-ref-labels-session.js
{
  "corpus": {
    "main": "main",
    "claude/cosmetic-ui-fixes": "claud…tic-ui-fixes",
    "claude/git-history-compaction": "claude/git…paction",
    "origin/consolidation/phase1-storage-cleanup": "origin…age-cleanup",
    "origin/consolidation/phase1-query-cache": "origin…query-cache",
    "origin/consolidation/phase1-index-builder": "origi…ndex-builder",
    "origin/consolidation/phase2-storage-cleanup": "origin…age-cleanup"
  },
  "singleSiblingMatchesBatch": true,
  "collisions": {
    "prefix-11111-suffix-end": "prefix-11111-…-end",
    "prefix-22222-suffix-end": "prefix-22222-…-end",
    "other-11111-22222-xyz": "other-11…22222-xyz"
  },
  "graphemes": {
    "nfd": "feat/…345678901234",
    "flag": "aaaa🇺🇸…branch-alpha",
    "zwj": "abcd👨‍👩‍👧‍👦e…pqrstuvwxyz"
  },
  "chips": {
    "inline": {
      "visible": "origin…age-cleanup",
      "tip": "origin/consolidation/phase1-storage-cleanup",
      "ariaLabel": "Actions for origin/consolidation/phase1-storage-cleanup",
      "menuLabel": "origin/consolidation/phase1-storage-cleanup"
    },
    "sibling": {
      "visible": "origin…age-cleanup",
      "visibleAriaHidden": "true",
      "srOnly": "origin/consolidation/phase1-storage-cleanup",
      "overlayTipCompacted": "origin/consolidation/phase1-storage-cleanup",
      "overlayAriaLabel": "Actions for origin/consolidation/phase1-storage-cleanup",
      "overlayTipUncompacted": null
    },
    "passiveHtml": "<span class=\"git-ref git-ref-remote\" data-tip-text=\"origin/consolidation/phase1-storage-cleanup\"><span class=\"git-ref-label\" aria-hidden=\"true\">origin…age-cleanup</span><span class=\"sr-only\">origin/consolidation/phase1-storage-cleanup</span></span>",
    "emptyFallbackHtml": "<span class=\"git-ref git-ref-local\" data-tip-text=\"main\"><span class=\"git-ref-label\">main</span></span>"
  }
}
? 0
```

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
