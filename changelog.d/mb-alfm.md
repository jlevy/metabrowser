- `POST /api/plugin/github/contributors-refresh` takes `selected` to say a reader chose
  one contributor, as opening a contributor’s profile does.
  A request that names one login and nothing else is no longer taken for that choice:
  without `selected` it is an ordinary batch, which waits for every hold an automatic
  request waits for.
