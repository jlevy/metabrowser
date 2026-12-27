- A filtered or sorted Pull requests page no longer says “0 matching pull requests”
  while the list is loading or being read again after an upgrade.
  It reads its rows again whenever the list changes, counts what has matched so far as a
  lower bound, `34+ matching pull requests`, and says that none match only once the
  whole list has been read.
  When Metabrowser’s server does not answer for a filter, the page says so, with
  **Retry**, also while the list shows a failure of its own.

- Pulse writes the pull requests and issues opened, merged, or closed in its window as a
  lower bound, `200+ opened`, while only part of the list has been fetched.
  Quick Search then says that none of those fetched match, and not that there are none.
