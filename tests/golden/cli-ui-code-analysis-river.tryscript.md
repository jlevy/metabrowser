---
cwd: ../..
sandbox: false
env:
  TZ: "UTC"
---
# Golden tests: Code Analysis Code River UI session

Runs the production Code River engine and panel across all four layout modes, 1,200-PR
scaling, CSS color sanitization, non-Git Import Depth fallback, live playhead coupling,
and surface retention.

## Test: Code River keeps layout modes, PR scaling, playhead coupling, and lifecycle consistent

```console
$ node tests/dom/code-analysis-river-session.js
{
  "layout_modes": {
    "silhouette_span": 165,
    "stacked_zero_base": 0,
    "normalized_top": 1,
    "wiggle_reduces_energy": true
  },
  "pull_requests": {
    "cap_250_count": 250,
    "pinned_retained": true,
    "high_density_rendered": 1200
  },
  "playhead_coupling": {
    "non_git_playhead_hidden": true,
    "git_playhead_visible": true,
    "midpoint_cutoff_ts": 1705000000,
    "reset_cutoff_null": true
  },
  "lifecycle": {
    "suspended_zero": true,
    "resumed_nonzero": true,
    "disposed_zero": true
  }
}
? 0
```
