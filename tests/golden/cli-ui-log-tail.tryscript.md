---
cwd: ../..
sandbox: false
env:
  TZ: "UTC"
---
# Tail follows, pauses and releases its watch

The browserless session runs the Tail view against a controlled file watch.
It confirms that pausing leaves the continuation cursor alone, resuming reads from that
cursor, and a replacement clears the old records.
Leaving the view releases the watch and stops an outstanding response from repainting
it.

```console
$ node tests/dom/log-tail-session.js
Tail paused at its cursor, resumed, reset on replacement, and released its watch.
```
