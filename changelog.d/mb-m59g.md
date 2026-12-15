- Fix clicking the **Rendered** | **Source** toggle on a diff file bar collapsing or
  expanding the file card instead of only switching views.
  The bar’s disclosure handler now inspects `event.composedPath()` so controls that
  replace their markup on click still opt out of toggling the card.
