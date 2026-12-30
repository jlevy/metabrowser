- Retained rendered Commits, Diff, GitHub Pull Request, Stack, Issue, and list surfaces
  in `MetabrowserSurfaceStore` with reversible `suspend()`/`resume()`, sibling sub-tab
  slots (six on Pull Request pages with independent `Docs` and `Changes` diffs, three on
  Stack pages), bounded composite-weight `trim()`, and post-paint Commits warm-up so
  revisits and sub-tab switches land without rebuilding mounted DOM.
