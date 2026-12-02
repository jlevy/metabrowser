---
type: is
id: is-01m8wbhff2ajm7k9ngb3fergsa
title: Skip the UI font preload for the saved System font set
kind: bug
status: in_progress
priority: 2
version: 2
delegate: claude-code@spud10.local
labels: []
dependencies: []
hold: null
hold_until: null
created_at: 2026-12-02T21:46:01.057Z
updated_at: 2026-12-02T21:46:17.590Z
started_at: 2026-12-02T21:46:17.589Z
---
The shell always preloads Source Sans 3 even when metabrowser.interfaceFont=system. Honor the saved font set in the generated head so system mode avoids an unused web-font transfer, while preserving Clean mode preload and optional sidebar font registration. Found while auditing KPress publication loading against Metabrowser.
