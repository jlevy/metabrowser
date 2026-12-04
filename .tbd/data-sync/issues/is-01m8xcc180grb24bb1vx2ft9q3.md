---
type: is
id: is-01m8xcc180grb24bb1vx2ft9q3
title: Render complete Markdown documents in Full view
kind: feature
status: in_progress
priority: 2
version: 9
spec_path: docs/project/specs/active/plan-2026-08-17-general-diff-rendering.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1086
    at: 2026-12-04T19:09:25.487Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1087
    at: 2026-12-04T19:09:25.488Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m7wysdnvzch4gb5zvqwvn04e
child_order_hints:
  - is-01m8xcc1r8myxd17bvxqcmevj8
  - is-01m9168bxyd5qg6vrfg4sznynn
  - is-01m9168cehfngykbymnzhk2c8t
  - is-01m9168cxw7p1e38vt6qjwfvz0
  - is-01m916b4hybj6wyej6m78jkhxb
  - is-01m918pzcm96gtrbr53mqn7d9y
hold: null
hold_until: null
created_at: 2026-12-03T07:19:45.663Z
updated_at: 2026-12-04T19:32:47.635Z
started_at: 2026-12-04T18:49:51.649Z
---
Full shows the complete rendered Markdown document at the selected comparison revision, with the same supported content as the standalone Document view. Apply this contract wherever the Full Markdown view is offered, including Docs and Changes in pull request and stack comparisons.

- Render rich content throughout the document, including unchanged sections. Check Mermaid, math, code highlighting, and any other differences from the shared Document renderer.
- Reuse the ordinary renderer and trust policies. Preserve revision accuracy, heading links, printing, and bounded rendering of long documents.
- Keep Diff and Source available for inspecting edits and source text.
- Update the comparison and renderer documentation and verify Full using a public fixture, the CLI or route golden for revision selection, and browser evidence for rendered content.
