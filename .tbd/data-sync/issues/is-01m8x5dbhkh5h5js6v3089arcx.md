---
type: is
id: is-01m8x5dbhkh5h5js6v3089arcx
title: Qualify native candidate against published CLI 0.16.0 on hosted macOS
kind: task
status: in_progress
priority: 1
version: 3
spec_path: docs/project/specs/active/plan-2026-11-10-native-macos-app.md
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8mq08gc376p3yqgrgdtpp61
hold: null
hold_until: null
created_at: 2026-12-03T05:18:08.946Z
updated_at: 2026-12-03T05:26:46.118Z
started_at: 2026-12-03T05:22:34.849Z
---
Prepare a held isolated diagnostic workflow. After exact native source approval, verify the published PyPI 0.16.0 wheel hash, install with yaml-accelerator under a private runner-owned path, exercise real Doctor/plugin/native consumed contracts and native live/shell tests, and retain source-attested hosted evidence. No signing, notarization, product changes, local heavy builds, or dispatch before final source.

## Notes

Prepared held diagnostic commit 90c8675ba on codex/native-published-runtime-qualification. Native source pinned to floor/notes commit 3eedb367ecd65fbc627ea12c8cc20c9fa8e69093 (mb-q4gx), explicit QUALIFICATION=HOLD, no push. Only .github workflow/Python/Swift diagnostic inputs. Static evidence: YAML parsed; all stock action pins match candidate macOS workflow; all Bash steps parse; HOLD and malformed source reject, exact authorized source accepts; Ruff check/format, Python AST, Swift frontend parse, git diff check, and normal precommit Ruff/codespell pass. Uses private runner HOME runtime and managed Python; fixed published 0.16.0 wheel SHA256, accelerator c-first, installed receipt, declared CLI flags and Doctor/plugins projection; full native suites/no-skip and production ShellCore reader probe. Actual hosted compile/native qualification remains pending explicit dispatch after the source is remote. Durable held inputs copied to ignored .bench/native-published-runtime/held in the author workspace. No product files, local heavy builds, signing, notarization or general CLI gates.
