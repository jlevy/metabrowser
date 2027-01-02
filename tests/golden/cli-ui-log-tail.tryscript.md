---
cwd: ../..
sandbox: false
env:
  TZ: "UTC"
---
# Tail follows, pauses and releases its watch

The browserless session runs the Tail view against a controlled file watch.
It exercises retry, loading earlier lines, a paused or hidden view, text selection,
scrollback, replacement, and disposal.
When the reader returns to the end, Tail resumes from the last displayed record.

```console
$ node tests/dom/log-tail-session.js
Tail retried, loaded earlier lines, held its cursor while reading, resumed, and released its watch.
```
