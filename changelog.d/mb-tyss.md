- The experimental fdu engine answers a folder tree filtered by type, recency, or size
  from its own index, with no copy of the index to build first, so it keeps answering
  while files change. A tree filtered only by hiding ignored files, which keeps symlinks,
  is still built from a copy of the index, because fdu’s tree lists no symlinks yet.
  See
  [Native Filtered Tree](docs/project/architecture/arch-inventory-engine-fdu.md#native-filtered-tree).
