- Activity keeps commits with identical or out-of-order timestamps across pages.
  If a clone is shallow or history exceeds the commit or byte limit, the feed keeps
  complete records and reports partial coverage.
  Filtering by author reuses the same Git walk when skipping empty pages.
  Paging through merged pull requests reuses matching work while the sources stay
  current.
