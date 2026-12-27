- A filtered `/issues` page no longer says “0 matching issues” or that no issue matches
  while the issues of that state are not all saved, as when the closed ones are still
  being fetched. It counts what has matched so far as a lower bound,
  `3+ matching issues`, says that none fetched so far match, or that none are saved yet,
  and says that none match only once every issue GitHub counts is saved.
