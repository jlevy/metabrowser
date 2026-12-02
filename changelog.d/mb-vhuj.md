- Switching to Pulls, or opening a pull request that moves the list, now shows each
  row’s and each stack’s change line with the row, instead of a placeholder for each
  while the lines are read: the tab reads them ahead while it is hidden, and reads a
  newly drawn row’s line at once rather than after the page’s own reads.
- A pull request selected in Quick Search now opens with its guide and changes already
  drawn: the selection warms its page before Enter.
- Quick Search on a pull request far down the Pulls list now also reads ahead the change
  lines of the rows around it, and of their stacks, so the list that moves to the pull
  request on Enter paints them with its rows instead of a placeholder for each.
- The first pull request opened after the server starts no longer shows its guide
  loading: listing a GitHub repository’s pull requests now readies what a pull request’s
  page needs (the code that reads guides and the Markdown renderer) in the background.
- Switching to Pulls now opens its top pull request with its diff summary already drawn:
  the hidden tab warms the pull request it lands on, and one picked in Quick Search,
  from the cache, with no GitHub request.
