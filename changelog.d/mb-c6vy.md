- An issue’s page left open after its refresh failed tries again by itself, once a
  minute until it succeeds.
  A rate limit is waited out, and a failure that trying again would not mend, such as
  being signed out of GitHub CLI, waits for the reader’s Refresh.

- A refresh of an issue that could not be started offers Retry beside its message.
