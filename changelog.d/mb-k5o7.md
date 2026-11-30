- A served folder that holds a directory Metabrowser cannot read keeps updating live
  everywhere else, where the first such directory used to end live updates for the whole
  folder with a traceback in the log.
  `/api/capabilities` and the index envelopes name each unreadable directory as a
  `permission` issue, and the log says once which ones are not observed.
  A folder on a network mount, which is polled, still stops at one.

- Live updates also go on after a directory is replaced by a file of the same name, or a
  path vanishes or stops being searchable while a change to it is checked, which ended
  them before, and a symbolic link made or removed while the folder is served now
  appears or disappears live.

- `/api/capabilities` reports `events.stream` as `off`, with a reason, whenever nothing
  watches the served folder, as when live updates have failed or the file budget ended
  them, where it said `polling` though nothing polled.
  See [Realtime Debugging](docs/realtime-debugging.md).
