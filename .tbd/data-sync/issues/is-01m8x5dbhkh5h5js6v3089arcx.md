---
type: is
id: is-01m8x5dbhkh5h5js6v3089arcx
title: Qualify native candidate against published CLI 0.16.0 on hosted macOS
kind: task
status: closed
priority: 1
version: 5
spec_path: docs/project/specs/active/plan-2026-11-10-native-macos-app.md
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8mq08gc376p3yqgrgdtpp61
hold: null
hold_until: null
review: null
created_at: 2026-12-03T05:18:08.946Z
updated_at: 2026-12-03T05:40:47.589Z
started_at: 2026-12-03T05:22:34.849Z
closed_at: 2026-12-03T05:40:47.588Z
close_reason: Hosted published-runtime native qualification passed; exact source and artifact evidence retained.
resolution: null
duplicate_of: null
---
Prepare a held isolated diagnostic workflow. After exact native source approval, verify the published PyPI 0.16.0 wheel hash, install with yaml-accelerator under a private runner-owned path, exercise real Doctor/plugin/native consumed contracts and native live/shell tests, and retain source-attested hosted evidence. No signing, notarization, product changes, local heavy builds, or dispatch before final source.

## Notes

Qualification passed on hosted macOS26/Xcode26.6: run47043315514, driver d9a7383d28ba2caf75e1d9d6b0e40997de2a857c, exact native source3eedb367ecd65fbc627ea12c8cc20c9fa8e69093 (floor mb-q4gx). Independently downloaded approved PyPI0.16.0 wheel and verified4187401ec5a87f78d3727206bfedc311e39b09a247420e79fa15facccff99795. Private trusted HOME tool/runtime; test TMPDIR outside HOME. Installed0.16.0, SoftSchema0.11.0, clib0.2.15 and c-first confirmed. All consumed CLI flag probes pass; actual Doctor/plugins project into candidate contract. 881 Swift tests across four stock processes (796+61+23+1), release/script checks and40 Node tests pass, zero skipped. Real production ShellCore validates trusted runtime discovery, readable eight Doctor rows, all18 plugins, built-in plugin-folder target. Candidate source unchanged. Artifact15688858266 SHA25641b0c47554b7e2a0b20a13316ef8923b265953ddc099019b7b73c7d696a21dc6 and all30 internal digest entries verified. Durable evidence in author workspace .bench/native-published-runtime/3eedb367ecd65fbc627ea12c8cc20c9fa8e69093/run-47043315514/validated-result.json plus evidence.zip/logs/text. First failed run47042836658 preserved with validated artifact; solely diagnostic receipt assumption about absent uv local archive hashes, fixed by checking exact already-hash-verified wheel URL. No product changes, app signing or publishing.
