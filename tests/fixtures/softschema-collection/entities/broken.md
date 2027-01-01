---
softschema:
  contract: fixture.sample:Entity/v1
  schema: ../_schemas/entity.schema.json
  envelope: entity
entity:
  entity_id: ent-broken
  name: Diagnostic Sample
  role: guest
  tags:
    - unknown-topic
  summary: Deliberately invalid record for testing inline field diagnostics.
---

# Diagnostic Sample

This record carries an invalid enum value on `role` and an unknown tag so diagnostic views can verify inline error presentation alongside rendered prose.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
