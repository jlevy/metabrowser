- Avoid importing `softschema` on the server startup path when `inventory_max_files` is
  configured in `config.yml`, decoding standard portable YAML configs through PyYAML’s
  event parser and falling back to `softschema` only for edge cases.
