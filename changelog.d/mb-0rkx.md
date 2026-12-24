- Made clickable internal badges (such as the pull-request Checks readiness link) and
  the pull-request stack trigger use rounded corners (`--radius-tag`), while static
  badges, PR labels, `Required`, topics, and chooser tags stay square
  (`--radius-chrome`). Branch/ref chips keep `--radius-tag` as an explicit exception.

- Switched branch and tag chips (`.git-ref`) to use the solid-inverse fill everywhere
  instead of only on trunk, keeping `.git-ref-head` as an additive outer outline ring.

- Split the branch action menu header onto two lines with the muted ref kind above the
  primary-ink branch or tag name.

- Sized pull-request state (`Open`) and readiness (`Checks failing`) badges naturally to
  their label and glyph by removing invisible sizer elements.
