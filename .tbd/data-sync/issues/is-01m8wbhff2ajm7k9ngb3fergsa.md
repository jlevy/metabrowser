---
type: is
id: is-01m8wbhff2ajm7k9ngb3fergsa
title: Skip the UI font preload for the saved System font set
kind: bug
status: in_progress
priority: 2
version: 3
delegate: claude-code@spud10.local
labels: []
dependencies: []
hold: null
hold_until: null
created_at: 2026-12-02T21:46:01.057Z
updated_at: 2026-12-02T21:50:08.582Z
started_at: 2026-12-02T21:46:17.589Z
---
The shell always preloads Source Sans 3 even when metabrowser.interfaceFont=system. Honor the saved font set in the generated head so system mode avoids an unused web-font transfer, while preserving Clean mode preload and optional sidebar font registration. Found while auditing KPress publication loading against Metabrowser.

## Notes

Draft PR https://github.com/jlevy/metabrowser/pull/1019 at b1b9ac577872435372e5b310f403253cc9bb06ce. Shared shell omits UI font preload for saved System mode and retains optional sidebar faces for switching to Clean. Default, Clean, System, and invalid preference cases added to the real-shell regression. Ruff and Flowmark pass. Local runtime checks blocked by absent required external scratch volume; hosted CI is running. Current main already removes the docked TOC border, so no additional TOC rule was added.
