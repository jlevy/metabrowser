---
type: is
id: is-01mba6n80x5tcs5yzds8m8c043
title: "Phase 1.3: Settings codec injection, browser glyphs, and file header uncompressed-size + raw-download UX"
kind: feature
status: closed
priority: 1
version: 4
spec_path: docs/project/specs/active/plan-2027-01-01-transparent-compressed-file-streaming.md
delegate: antigravity-c58f1608@spud10.local
labels: []
dependencies:
  - type: blocks
    target: is-01mba6n8jek4pwrp2rek933q5e
parent_id: is-01mba6mjf16tpv4a5ct4dsctf6
hold: null
hold_until: null
review: null
created_at: 2027-01-02T03:21:27.324Z
updated_at: 2027-01-02T03:32:53.906Z
started_at: 2027-01-02T03:31:18.223Z
closed_at: 2027-01-02T03:32:53.906Z
close_reason: Exported COMPRESSION_CODECS from settings.py into METABROWSER_SETTINGS, removed hardcoded .gz/.zlib suffix lists and glyph ternaries in app.js and plugin-sdk-views.js, added uncompressed-size display and raw download link to view-header.js, and updated types.d.ts.
resolution: null
duplicate_of: null
---
Export compressionCodecs from settings.py into METABROWSER_SETTINGS, remove hardcoded .gz/.zlib suffix lists in file_extensions.py, static/app.js, and static/plugin-sdk-views.js, render distinct single-char tree glyphs (G/Z/L/B/X), and show codec badge, uncompressed size when known, and raw download link in static/view-header.js.
