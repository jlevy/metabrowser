---
type: is
id: is-01mb7dpx22ph91nes1cfghpf2s
title: Bundle LICENSE and NOTICE.md in macOS app and show AGPL-3.0 notice in About panel
kind: task
status: open
priority: 2
version: 1
labels: []
dependencies: []
created_at: 2027-01-01T01:26:58.369Z
updated_at: 2027-01-01T01:26:58.369Z
---
Copy LICENSE and NOTICE.md into Metabrowser.app/Contents/Resources/ in apps/macos/scripts/build-app.sh (AGPL-3.0 §4/§6 compliance for direct .dmg downloads) and display a concise AGPL-3.0-or-later / no-warranty line in About Metabrowser (AppDelegate.swift).
