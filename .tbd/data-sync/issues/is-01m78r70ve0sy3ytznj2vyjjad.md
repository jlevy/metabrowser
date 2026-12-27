---
type: is
id: is-01m78r70ve0sy3ytznj2vyjjad
title: Transition recorder can place the input's own frame before the input
kind: bug
status: closed
priority: 2
version: 4
spec_path: docs/project/specs/active/plan-2026-11-11-ui-apparent-performance.md
labels: []
dependencies:
  - type: blocks
    target: is-01m7exbt3pbayekf7qtjhxmtwq
parent_id: is-01m774q0ep0jq6vhb790rart0v
review: null
created_at: 2026-11-12T20:46:59.437Z
updated_at: 2026-12-27T15:40:35.199Z
closed_at: 2026-12-27T15:40:35.199Z
close_reason: "Recorder rev 6 fixes verified merged on origin/main in #442 and #455 (33e593ffa)."
resolution: null
duplicate_of: null
---
Found while fixing mb-054f (jlevy/metabrowser#381). The recorder places frames in a transition's window by rAF timestamp, but Chrome can timestamp a frame up to a fraction of a millisecond before the input even when it draws that input in that frame. A probe page reproduced it in 1 of 8 runs: the ready frame began 0.2 ms before the press, and a valid transition read framesToReady 0 and could leave a blank frame out. Fixing it changes frame-window membership in accountFrames/regionMovement, which needs a scenario revision bump, so it is a decision for the performance campaign. exp-058's 462 transitions have no framesToReady 0; whether any blank frame was left out cannot be told from its samples. #381 documents the edge in explorations/performance-loop/README.md Limits.
