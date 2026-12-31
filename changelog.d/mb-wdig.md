- Batch-hydrated already-held diff files inside a single animation frame under an 8 ms
  budget (`HYDRATION_FRAME_BUDGET_MS`) with asymmetric upward/downward lookahead
  (`400px` behind, `1200px` ahead) and one scroll-anchor pass per batch; updated split
  intraline highlighting in place when similarity pairing keeps positional alignment;
  switched `.diff-file` from `overflow: hidden` to `overflow: clip` with `z-index: 2` on
  `.diff-file-bar` so sticky file headers remain visible while scrolling, and added
  `contain: layout style` to `.diff-file-body` and `.diff-hunk` (`mb-wdig`).
