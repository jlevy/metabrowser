- A served folder that holds a directory Metabrowser cannot read keeps updating live in
  every directory it can read when the server starts, where the first such directory
  used to end live updates for the whole folder with a traceback in the log.
  `/api/capabilities` and the index envelopes name each directory found unreadable then
  as a `permission` issue, and the log says once which ones are not observed.
  A folder with more directories than Metabrowser lists to watch around one it cannot
  read, or on a network mount, which is polled, still stops live updates, announced.
  A tree moved or created in the folder later that holds an unreadable directory is not
  named, and part of it can go unwatched.

- Live updates also go on after a directory is replaced by a file or a symbolic link of
  the same name, or a path vanishes or stops being searchable while a change to it is
  checked, which ended them or left stale entries before, and a symbolic link made or
  removed while the folder is served now appears or disappears live.
  Removing a link to a directory can still stop live updates inside the directory it led
  to.

- `/api/capabilities` reports `events.stream` as `off`, with a reason, whenever nothing
  watches the served folder, as when live updates have failed or the file budget ended
  them, where it said `polling` though nothing polled.
  See [Realtime Debugging](docs/realtime-debugging.md).
