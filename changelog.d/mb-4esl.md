- Fixed two reads of one repository’s saved GitHub data disturbing each other when a
  server that had not written that data since it started made them at the same time,
  beside another Metabrowser process that had the same data open.
  One read’s look at the catalog’s files dropped the file locks of the other, so the
  other process could move pages under it: a pull-request list could show the rows of a
  later refresh with the counts of an earlier one until it was next read, and in a
  stress test the reading process crashed when the other process was killed and
  replaced. Such reads now take turns within a process.
  A list of pull requests or issues that cannot be read within a few seconds says it
  could not be loaded and is read again: it is not shown as a repository with nothing
  saved, and GitHub is not asked for it.
  A refresh that waited for saved data in use by an earlier version or by another read
  says to retry in a moment, and does not name the command that clears the cache
  (`mb-4esl`).
