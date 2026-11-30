- Decide gitignored files and folders as Git does when a rule names a folder’s contents.
  With `**/gen/**` or `gen/**`, the `gen` folder no longer reads as ignored, and a file
  re-included with `!gen/keep` appears.
  `*` with `!*/` leaves folders shown, and a deeper `.gitignore`’s rule for a folder,
  such as `!build/`, no longer re-includes the files a shallower one ignores inside it.
