- When the list of a pull request’s commits cannot be read, or GitHub cannot be asked
  for it, the pull request’s `Commits` tab says so and offers Retry, within a minute
  even if the server never answers.
  The tab goes on checking, at a widening interval, and shows the list once the server
  can answer. A fetch that takes minutes is waited for until it ends.
