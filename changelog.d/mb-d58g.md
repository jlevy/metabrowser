- Choose the inventory engine with `--inventory-provider NAME` or `inventory_provider`
  in `config.yml`, as well as `METABROWSER_INVENTORY_PROVIDER`, in that order of
  precedence; this build knows `python` alone, the default.
  A name no engine has now stops the command with one `Error:` line that repeats the
  value and lists the names this build knows, where it printed a traceback; a
  `config.yml` name in other capitals is told that the file’s value is case-sensitive
  and how the name is spelled, and an empty variable counts as unset.
  A `config.yml` that cannot be read does not stop browsing: the default serves, with
  one `Warning:` line that points at `metab --doctor`. `metab --doctor` reports the
  engine in a new `inventory` check, a folder’s server logs it as it starts, and
  `/api/index/meta` and `/api/capabilities` carry `provider_requested` and
  `provider_source` beside `provider`. See
  [the inventory engine](docs/command-line.md#the-inventory-engine).

- **App contract:** The Check Setup report includes an inventory provider check.
