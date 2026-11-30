- Add an experimental inventory engine, fdu’s native index, which the new `fdu` extra
  installs (`uv tool install --python 3.14+gil 'metabrowser[fdu]'`) and which serves
  only when chosen: `--inventory-provider fdu`, `METABROWSER_INVENTORY_PROVIDER=fdu`, or
  `inventory_provider: fdu` in `config.yml`. Python stays the default.
  Choosing fdu where it is not installed stops the command with the step that installs
  it, and says so on a free-threaded Python, for which fdu publishes no build; it never
  serves with Python instead.
  A `config.yml` that chooses fdu chooses it for every `metab` that reads that
  configuration directory, the macOS app’s servers included.
  While it is experimental, fdu composes grouped trees, rollups, navigation tallies, and
  trees filtered so as to keep symlinks from one copy of its index, which answers a
  retryable `inventory_version_moved` while a file changes faster than that copy is
  made: on a folder of 50,000 files about half of such reads answered with one change a
  second and none with five, and on 300,000 none with one.
  It has no polling observer.
  See [the experimental fdu engine](docs/installation.md#the-experimental-fdu-engine)
  and [its engine document](docs/project/architecture/arch-inventory-engine-fdu.md).

- **App contract:** The Check Setup report’s inventory check lists the fdu engine, and
  whether it is installed, with its release.
