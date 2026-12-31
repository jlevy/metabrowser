- Unified pull request and issue presentation across navigation sidebars, `/pulls` and
  `/issues` overview pages, detail headers, Activity feed rows, associated child rows,
  and Overview Recent Activity: `#N` anchors consistently to the upper-right corner on
  line 1 (preceded by readiness on pull requests), Row 2 follows one
  `[Author] [Context] [Age] [💬 N]` order everywhere, `/issues` drops the redundant
  inline `"opened"`/`"closed"` age prefix in favor of tooltips, and pull request change
  totals align lower-right directly below `#N` in both the Pulls sidebar and `/pulls`
  overview (`mb-2zu1`).
