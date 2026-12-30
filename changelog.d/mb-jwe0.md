- Moved the GitHub repository description into `.view-header-description` directly below
  the root standing line (sharing `--view-header-standing-gap` vertical spacing, staying
  visible across root tabs, and preserving zero layout shift on async arrival) and
  removed the duplicate description from `Repo Summary`.

- Fixed selected dropdown menu rows (`.chip-menu-item`) jumping vertically when checked
  by giving `.menu-item` a uniform minimum height (`calc(var(--icon-box) + 12px)`) and
  sizing `.chip-menu-check` to `--icon-box` with `line-height: 1`.

- Right-aligned file and ignored byte totals on two stacked rows in the Files navigation
  summary (`3,532 files` / `104.3 MB` over `61,670 ignored` / `1.4 GB`), dropping the
  leading `+` and parentheses.
