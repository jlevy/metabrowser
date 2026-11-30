---
sandbox: true
path:
  - ../../.venv/bin
env:
  TERM: "dumb"
  TZ: "UTC"
  METABROWSER_PLUGINS_DIRS: ""
  METABROWSER_LOG_LEVEL: "WARNING"
before: >-
  mkdir -p root &&
  printf 'one\n' > root/one.txt
---
# Golden tests: an unknown inventory provider is refused

`METABROWSER_INVENTORY_PROVIDER` chooses the inventory provider.
A name no provider has is refused before the folder is opened, in one `Error:` line that
repeats the value it read and says what to set instead, and the command exits 1 with no
traceback. Nothing falls back to another provider.

## Test: an unknown name

```console
$ METABROWSER_INVENTORY_PROVIDER=nope metab root --api /api/index/progress
Error: METABROWSER_INVENTORY_PROVIDER 'nope' is not an inventory provider this build ships; set it to python, or unset it
? 1
```

## Test: an empty name is a name, and no provider’s

```console
$ METABROWSER_INVENTORY_PROVIDER= metab root --walk --format json
Error: METABROWSER_INVENTORY_PROVIDER '' is not an inventory provider this build ships; set it to python, or unset it
? 1
```
