---
cwd: ../..
sandbox: false
env:
  TZ: "UTC"
---
# Tail follows, pauses and releases its watch

The browserless session runs the Tail view against a controlled file watch.
It exercises retry, a paused or hidden view, text selection, scrollback, replacement,
and disposal. When the reader returns to the end, Tail resumes from the last displayed
record.

```console
$ node tests/dom/log-tail-session.js
Tail retried, held its cursor while reading, resumed, and released its watch.
```
