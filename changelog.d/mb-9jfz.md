- Added fast, read-only OS mount-locality detection
  (`src/metabrowser/cache/mount_locality.py`) for macOS (`statfs(2)`) and Linux
  (`/proc/self/mountinfo`) and a new `Cache filesystem` check in `metab doctor` (text,
  `--json`, and `--yaml`) plus filesystem summaries in `metab cache list`. When default
  `~/.cache/metabrowser` sits on a network or unverified FUSE mount and
  `METABROWSER_CACHE_DIR` is unset, Metabrowser automatically relocates to verified
  owner-only local storage under `$XDG_RUNTIME_DIR/metabrowser-cache` or
  `/tmp/metabrowser-cache-<uid>` with one warning; explicit non-local cache directories
  refuse live SQLite WAL opens cleanly with concrete `METABROWSER_CACHE_DIR` and
  `XDG_CACHE_HOME` reconfiguration advice (`mb-9jfz`).

- Replaced `flock` on `~/.config/metabrowser/` (`recent-targets.yml` and `config.yml`)
  with shared `DirLock` (`src/metabrowser/dir_lock.py`) and lock-free atomic file
  publication so local browsing and configuration writes work cleanly with zero `flock`
  calls on NFS-backed `$HOME` directories (`mb-9jfz`).

- **App contract:** `metab doctor --json` now includes a `cache_filesystem` check entry
  in `checks` reporting the resolved cache directory, mount point, filesystem type, and
  SQLite WAL safety verdict (`mb-9jfz`).
