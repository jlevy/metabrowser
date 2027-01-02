# metabrowser-backend

Optional, zero-dependency Python helper for building
[`mb-backend/v1`](../../docs/project/specs/active/plan-2027-01-01-plugin-backend-protocol.md)
plugin backends for Metabrowser without depending on `metabrowser`.

## Minimal Example

```python
from pathlib import Path
from metabrowser_backend import BackendApp, resolve_path, run_backend_cli

app = BackendApp(backend_id="example-backend", plugins_dir=Path(__file__).parent / "plugins")


@app.hook("example", "summary", methods=("GET",))
def summary(request):
    target = resolve_path(request.root, request.query.get("path", ""))
    return {"path": str(target.name), "bytes": target.stat().st_size}


if __name__ == "__main__":
    run_backend_cli(app)
```

Non-Python implementations ignore this package and validate directly against
`metab backends check`.

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
