- The Contributors tab and Overview ask for contributors’ GitHub accounts as the page a
  reader is looking at while they are the tab in view, and from the background share
  only while kept behind another tab.
  A tab opened after the background share ran out no longer stays without accounts.
  Each return to the tab asks again for what its rows lack, so a commit pushed in the
  meantime gets its account without a reload.

- `POST /api/plugin/github/contributors-refresh` takes `selected` to say a reader chose
  one contributor, as opening a contributor’s profile does.
  A request that names one login and nothing else is no longer taken for that choice:
  without `selected` it is an ordinary batch, which waits for every hold an automatic
  request waits for.
