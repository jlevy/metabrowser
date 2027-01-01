---
sandbox: true
path:
  - ../../.venv/bin
env:
  TERM: "dumb"
  TZ: "UTC"
  METABROWSER_PLUGINS_DIRS: ""
  METABROWSER_LOG_LEVEL: "ERROR"
before: >-
  mkdir -p library/_schemas library/people library/empty &&
  printf '%s\n' '{"$schema":"https://json-schema.org/draft/2020-12/schema","title":"Person","description":"A person in the knowledge base.","type":"object","properties":{"name":{"type":"string","description":"The person’s display name."}},"required":["name"]}'
  > library/_schemas/person.schema.json &&
  printf '%s\n' '{"softschema":{"contract":"example:Person/v1","envelope":"person","schema":"../_schemas/person.schema.json"},"person":{"name":"Ada Lovelace"}}'
  > library/people/ada.json
---
# Golden tests for SoftSchema folder tables and describe routes

The served folder retains Overview and binds Table to `V`. The contract table, folder
overview, and standalone record and schema descriptions are read through the shared
table routes and `softschema/{collection,describe}`.

## Test: index a collection, describe folder/record/schema, and keep the opened folder as the table scope

```console
$ metab show people -C library --json > folder.json
? 0
```

```console
$ jq -c '{kind,views:[.views[]|{id,default,key}]}' folder.json
{"kind":"folder","views":[{"id":"overview","default":true,"key":"o"},{"id":"table","default":false,"key":"v"},{"id":"treemap","default":false,"key":"m"}]}
? 0
```

```console
$ metab api '/api/plugin/softschema/collection?path=people&wait=1' -C library --json > summary.json
? 0
```

```console
$ jq -c '{root,state,phase,complete,paths_checked,records_processed,files_total,tables}' summary.json
{"root":"","state":"ready","phase":"ready","complete":true,"paths_checked":5,"records_processed":2,"files_total":2,"tables":[{"id":"example:Person/v1","label":"Person","count":1,"state_counts":{"valid":1},"schema_path":"_schemas/person.schema.json"}]}
? 0
```

```console
$ metab api '/api/plugin/softschema/describe?path=people&wait=1' -C library --json > folder_describe.json
? 0
```

```console
$ jq -c '{scope,root,state,complete,summary,tables:[.tables[]|{id,label,count,schema_path,schema_title,schema_description,state_counts}],problems}' folder_describe.json
{"scope":"folder","root":"","state":"ready","complete":true,"summary":{"total_records":1,"states":{"valid":1},"schemas":1,"problem_count":0},"tables":[{"id":"example:Person/v1","label":"Person","count":1,"schema_path":"_schemas/person.schema.json","schema_title":"Person","schema_description":"A person in the knowledge base.","state_counts":{"valid":1}}],"problems":[]}
? 0
```

```console
$ metab show people/ada.json -C library --json > record_show.json
? 0
```

```console
$ jq -c '{kind,views:[.views[]|{id,default}]}' record_show.json
{"kind":"structured","views":[{"id":"record","default":false},{"id":"table","default":true},{"id":"tree","default":false},{"id":"source","default":false}]}
? 0
```

```console
$ metab api '/api/plugin/softschema/describe?path=people/ada.json' -C library --json > record_describe.json
? 0
```

```console
$ jq -c '{scope,folder_path,contract,table_label,state,schema_path,envelope,has_body}' record_describe.json
{"scope":"record","folder_path":"people","contract":"example:Person/v1","table_label":"Person","state":"valid","schema_path":"_schemas/person.schema.json","envelope":"person","has_body":false}
? 0
```

```console
$ metab show _schemas/person.schema.json -C library --json > schema_show.json
? 0
```

```console
$ jq -c '{kind,views:[.views[]|{id,default}]}' schema_show.json
{"kind":"structured","views":[{"id":"schema","default":false},{"id":"table","default":true},{"id":"tree","default":false},{"id":"source","default":false}]}
? 0
```

```console
$ metab api '/api/plugin/softschema/describe?path=_schemas/person.schema.json' -C library --json
{
  "type": "softschema_describe",
  "scope": "schema",
  "path": "_schemas/person.schema.json",
  "contract": null,
  "schema_id": null,
  "title": "Person",
  "description": "A person in the knowledge base.",
  "softmeta": {},
  "fields": [
    {
      "name": "name",
      "type": "text",
      "json_type": "string",
      "list": false,
      "required": true,
      "nullable": null,
      "title": null,
      "description": "The person’s display name.",
      "enum": null,
      "format": null,
      "pattern": null,
      "item_type": null,
      "item_format": null,
      "item_pattern": null,
      "item_enum": null,
      "definition": null,
      "softmeta": {}
    }
  ],
  "defs": [],
  "required_count": 1,
  "field_count": 1
}
? 0
```

```console
$ metab api '/api/plugin/table/schema?path=people&table=example%3APerson%2Fv1&wait=1' -C library --json > schema.json
? 0
```

```console
$ jq -r '.fields[]|select(.name=="name").description' schema.json
The person’s display name.
? 0
```

```console
$ metab api '/api/plugin/table/rows?path=people&table=example%3APerson%2Fv1&wait=1' -C library --json > rows.json
? 0
```

```console
$ jq -c '{count,name:.rows[0].cells.name}' rows.json
{"count":1,"name":"Ada Lovelace"}
? 0
```

```console
$ key=$(jq -r '.rows[0].key' rows.json) && metab api "/api/plugin/table/record?path=people&table=example%3APerson%2Fv1&wait=1&key=$key" -C library --json > detail.json
? 0
```

```console
$ jq -c '{label,source_path}' detail.json
{"label":"Ada Lovelace","source_path":"people/ada.json"}
? 0
```

## Test: read the same collection from a pinned Git revision

```console
$ unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_COMMON_DIR GIT_OBJECT_DIRECTORY GIT_ALTERNATE_OBJECT_DIRECTORIES GIT_PREFIX GIT_NAMESPACE GIT_CEILING_DIRECTORIES && git -C library init -q -b main && git -C library add . && git -C library -c user.name=Test -c user.email=test@example.invalid commit -q -m collection
? 0
```

```console
$ metab api '/api/plugin/softschema/collection?path=g1-cGVvcGxl&wait=1' -C library --ref main --json > pin.json
? 0
```

```console
$ jq -c '{root,state,phase,complete,records_processed,files_total,tables}' pin.json
{"root":"","state":"ready","phase":"ready","complete":true,"records_processed":2,"files_total":2,"tables":[{"id":"example:Person/v1","label":"Person","count":1,"state_counts":{"valid":1},"schema_path":"g1-X3NjaGVtYXM/g1-cGVyc29uLnNjaGVtYS5qc29u"}]}
? 0
```

```console
$ metab api '/api/plugin/softschema/describe?path=g1-cGVvcGxl&wait=1' -C library --ref main --json > pin_describe.json
? 0
```

```console
$ jq -c '{scope,state,complete,summary}' pin_describe.json
{"scope":"folder","state":"ready","complete":true,"summary":{"total_records":1,"states":{"valid":1},"schemas":1,"problem_count":0}}
? 0
```
