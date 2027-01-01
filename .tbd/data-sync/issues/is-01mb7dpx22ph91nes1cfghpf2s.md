---
type: is
id: is-01mb7dpx22ph91nes1cfghpf2s
title: Bundle LICENSE and NOTICE.md in macOS app and show AGPL-3.0 notice in About panel
kind: task
status: closed
priority: 2
version: 2
labels: []
dependencies: []
review: null
created_at: 2027-01-01T01:26:58.369Z
updated_at: 2027-01-01T02:26:20.415Z
closed_at: 2027-01-01T02:26:20.415Z
close_reason: "Merged in PR #1397: bundled LICENSE and NOTICE.md in Metabrowser.app/Contents/Resources/, added AGPL-3.0 no-warranty line in About Metabrowser, and added Cole Bemis Feather Icons MIT attribution to NOTICE.md and plugin-sdk-views.js."
resolution: null
duplicate_of: null
---
Copy LICENSE and NOTICE.md into Metabrowser.app/Contents/Resources/ in apps/macos/scripts/build-app.sh (AGPL-3.0 §4/§6 compliance for direct .dmg downloads) and display a concise AGPL-3.0-or-later / no-warranty line in About Metabrowser (AppDelegate.swift).
