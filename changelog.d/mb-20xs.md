- Live updates go on after a directory is replaced by a file or a symbolic link of the
  same name, or after a path vanishes, ends below a file or a link loop, or stops being
  searchable while a change to it is checked; each of these used to end live updates for
  the whole folder, or leave the old directory’s contents in the index.
  A symbolic link made or removed while the folder is served now appears or disappears
  live.

- A served folder holding a directory Metabrowser cannot read still has no live updates,
  but now says so: `/api/capabilities` reports the watcher `failed` with the reason
  `watch-refused` and `events.stream` `off`, and the log names the directory on one line
  instead of with a traceback.
  A tree moved into the folder later that holds an unreadable directory is not reported,
  and part of it can go unwatched; removing a symbolic link to a directory can stop live
  updates inside the directory it led to.
  See [Realtime Debugging](docs/realtime-debugging.md).
