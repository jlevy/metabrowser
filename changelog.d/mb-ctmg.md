- Add `metab --settings` to inspect global settings and deliberately save or reset an
  `inventory_max_files` override.
  Unchanged defaults stay out of user configuration.

- Apply the selected inventory coverage limit to folder inventories, walks, and Git
  revision indexes and report it consistently in their coverage envelopes.
