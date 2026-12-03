---
type: is
id: is-01m8wbhff2ajm7k9ngb3fergsa
title: Skip the UI font preload for the saved System font set
kind: bug
status: closed
priority: 2
version: 8
delegate: claude-code@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01m8s3chqd6ywj42jg434p2gnj
hold: null
hold_until: null
review: null
review_changed_at: 2026-12-03T01:46:38.452Z
created_at: 2026-12-02T21:46:01.057Z
updated_at: 2026-12-03T01:46:38.452Z
started_at: 2026-12-02T21:46:17.589Z
closed_at: 2026-12-03T01:46:38.451Z
close_reason: "Reviewed exact #1019 head b1b9ac57 passed full hosted CI 46978497666 attempt 2. Merged at fd1beafda5920f07019eb1f51512888a357b8e9d after main run 47012542385 completed green."
resolution: null
duplicate_of: null
---
The shell always preloads Source Sans 3 even when metabrowser.interfaceFont=system. Honor the saved font set in the generated head so system mode avoids an unused web-font transfer, while preserving Clean mode preload and optional sidebar font registration. Found while auditing KPress publication loading against Metabrowser.

## Notes

Draft PR https://github.com/jlevy/metabrowser/pull/1019 at b1b9ac577872435372e5b310f403253cc9bb06ce. Shared shell omits UI font preload for saved System mode and retains optional sidebar faces for switching to Clean. Real-shell regression covers absent, Clean, System, and invalid preferences. Ruff lint and formatting, Flowmark, and whitespace checks passed locally. Hosted CI run 46978497666 completed successfully on attempt 2 across the Python, Chrome, golden, admitted-Git, lint, and distribution gates. The sole retry was chrome (3.14t, 4/5), which hit existing flake mb-y7lw. Local runtime checks were blocked by the absent required external scratch volume. Current main already removes the docked TOC border, so no extra TOC rule was added. The PR body and pinned guided review reflect final validation.

Subsequent internal-drive verification passed all four runtime shell choices. The installed native preview served Clean with the Source Sans preload and System without it, even with the separately landed .92 inline code scale. Exact old hosted run is green and #1019 is ready for the current main gate.
