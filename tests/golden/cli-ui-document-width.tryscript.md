---
cwd: ../..
sandbox: false
env:
  TZ: "UTC"
---
# Golden test: persisted document reading width

This session loads the exact production document-width state machine from a command
line. It pins the 98-character default for a fresh profile, preserves an existing
preference, rejects malformed state, clamps and rounds edits, applies the live CSS
property, and persists the committed value under the host-wide preference key.

```console
$ node tests/dom/document-width-session.js
{
  "authority": {
    "default": 98,
    "injectedDefault": 98,
    "key": "metabrowser.docMaxChars",
    "max": 160,
    "min": 40
  },
  "bounds": {
    "above": 160,
    "below": 40,
    "fractional": 98
  },
  "storedProfiles": {
    "existing": 118,
    "fresh": 98,
    "malformed": 98
  },
  "liveApply": {
    "input": "88",
    "persisted": "88",
    "persistedWrites": [
      {
        "key": "metabrowser.docMaxChars",
        "value": "88"
      }
    ],
    "rootProperty": "88",
    "value": 88
  },
  "committedApply": {
    "input": "98",
    "persisted": "98",
    "persistedWrites": [
      {
        "key": "metabrowser.docMaxChars",
        "value": "88"
      },
      {
        "key": "metabrowser.docMaxChars",
        "value": "98"
      }
    ],
    "rootProperty": "98",
    "value": 98
  }
}
```

<!-- This document follows common-doc-guidelines.md.
See github.com/jlevy/practical-prose and review guidelines before editing.
-->
