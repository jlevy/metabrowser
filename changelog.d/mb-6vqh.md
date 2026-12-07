- Cache cleanup accepts ordinary Finder `.DS_Store` files at the cache root and in
  `sources/` and `repos/`, preserving complete inventory and alias checks.
  Their bytes count toward cache totals; links, foreign ownership, and unsafe sharing
  remain refused.
