---
cwd: ../..
sandbox: false
env:
  TZ: "UTC"
---
# Golden tests: browser hot-loadable backend plugin activation and federation

Runs the browserless DOM session directly against production
`src/metabrowser/static/backend-overlay.js`, `src/metabrowser/static/plugin-sdk.js`, and
`src/metabrowser/static/view-composition.js`.

```console
$ node tests/dom/backend-overlay-session.js
1. worktree-guard: worktree=allowed revision=denied pin=denied
2. unchanged-url-reenable: activations=2 disposes=1 aborts=1 builtinPreserved=true
3. content-stamped-replacement: v1Disposed=true v2Active=true
4. late-import-refusal: stale=true activated=false
5. throwing-activate-and-cascade: partialRolledBack=true dependentRevoked=true
6. sse-reconcile-ordering: newerWon=true staleReplyIgnored=true
7. view-error-boundaries: throwingRenderContained=true throwingDisposeContained=true
8. federate: partialDegraded=true okCount=1 failCount=2 navAborted=true
? 0
```
