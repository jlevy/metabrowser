- Add an experimental inventory engine, fdu’s native index, which the new `fdu` extra
  installs (`uv tool install --python 3.14+gil 'metabrowser[fdu]'`) and which serves
  only when chosen: `--inventory-provider fdu`, `METABROWSER_INVENTORY_PROVIDER=fdu`, or
  `inventory_provider: fdu` in `config.yml`. Python stays the default.
  Choosing fdu where it is not installed stops the command with the step that installs
  it, and says so on a free-threaded Python, for which fdu publishes no build; it never
  serves with Python instead.
  A `config.yml` that chooses fdu chooses it for every `metab` that reads that
  configuration directory, the macOS app’s servers included.
  While it is experimental, fdu composes filtered and grouped trees, rollups, navigation
  tallies, and Recent from one copy of its index, which can fail while a file changes
  many times a second, and it has no polling observer.
  See [the experimental fdu engine](docs/installation.md#the-experimental-fdu-engine)
  and [its engine document](docs/project/architecture/arch-inventory-engine-fdu.md).

- **App contract:** The Check Setup report’s inventory check lists the fdu engine, and
  whether it is installed, with its release.
