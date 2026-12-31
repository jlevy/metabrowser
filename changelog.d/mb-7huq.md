- Improved large-page rendering and scrolling across Source, Diff, Table, and Files
  views: moved large Source and Diff syntax highlighting off the main thread while
  eliminating WebKit full-file reflow on Source gutter widening, retained overlapping
  DOM `<tr>` nodes and persistent spacers across incremental windowed Table scroll
  frames with cached sticky `thead` height, and added CSS `contain: layout style` to
  Files tree rows and directory child containers.
