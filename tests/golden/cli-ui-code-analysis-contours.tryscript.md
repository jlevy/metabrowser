---
cwd: ../..
sandbox: false
env:
  TZ: "UTC"
---
# Golden tests: Code Analysis Complexity Contours UI session

Runs the production Complexity Contours engine and Spatial Review Lens panel against
recorded graph and history fixtures plus synthetic invariants for measured-SLOC honesty,
three Y-axis modes, official file-type colors, 4-tier hit priority, and backing-store
release on suspend and dispose.

## Test: Complexity Contours keeps KDE layout, Y-axis modes, colors, and lifecycle consistent

```console
$ node tests/dom/code-analysis-contours-session.js
{
  "y_axes": {
    "mass_plotted": 7,
    "mass_omitted_unmeasured": 1,
    "depth_plotted": 9,
    "churn_plotted": 9,
    "non_git_churn_fallback": "mass"
  },
  "annotations": {
    "count": 1,
    "first_kind": "local_cluster",
    "first_is_cycle": true,
    "badge_hit_type": "annotation",
    "note_cards_rendered": 1
  },
  "color_parity": {
    "python_matches_registry": true
  },
  "lifecycle": {
    "suspended_zero": true,
    "resumed_nonzero": true,
    "disposed_zero": true,
    "opened_files": 0,
    "opened_cycles": 0
  }
}
? 0
```
