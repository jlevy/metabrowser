- The experimental fdu engine answers Recent from its own index, with no copy of the
  index to build first, so Recent keeps answering while files change, where it used to
  answer the retryable `inventory_version_moved`. Each Recent read walks fdu’s index,
  which costs more per read than the Python engine does; see
  [Native Recent](docs/project/architecture/arch-inventory-engine-fdu.md#native-recent).
