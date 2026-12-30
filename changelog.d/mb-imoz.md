- Replace the Commits graph’s shifting-lane arc pair with a monotonic cubic Bezier
  spline so lanes that shift horizontally stay strictly between their entry and exit
  columns with vertical tangents at row boundaries, removing the outward right-then-left
  wiggle
  ([Git History Interface](docs/project/architecture/arch-interface-git-history.md#lane-curves)).
