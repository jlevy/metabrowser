- The pull requests an earlier version saved hold no milestone, assignee, review
  decision, or comment and reaction count.
  After an upgrade, a filter or sort on one of those through
  `GET /api/plugin/github/pulls` or `metab api` is answered as not known
  (`"matched": null`, with the parameters named in `unknown`) until the next refresh has
  read the list again, and no longer as if no pull request had one.
  The rest of the saved list is answered meanwhile.
