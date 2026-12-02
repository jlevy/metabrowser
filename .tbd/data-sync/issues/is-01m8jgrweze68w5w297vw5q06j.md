---
type: is
id: is-01m8jgrweze68w5w297vw5q06j
title: Prepare the first native app to require the 0.14.0 runtime
kind: task
status: closed
priority: 1
version: 10
spec_path: docs/project/specs/active/plan-2026-11-16-macos-app-publishing.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/958
    at: 2026-11-29T04:04:11.733Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46223657761
    at: 2026-11-29T04:21:22.004Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46223657766
    at: 2026-11-29T04:21:22.005Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/46223183449
    at: 2026-11-29T04:21:22.005Z
delegate: codex@spud10.local
labels: []
dependencies: []
parent_id: is-01m7hhr43k5rc7ytbxg1vx031s
hold: null
hold_until: null
created_at: 2026-11-29T02:05:02.302Z
updated_at: 2026-12-02T00:48:39.696Z
started_at: 2026-11-29T02:05:30.215Z
closed_at: 2026-11-29T04:39:13.827Z
close_reason: Merged reviewed native 0.14.0 runtime baseline. Exact PyPI wheel passed 850 Swift tests, 40 WebKit driver tests and focused contract checks. Developer arm64 bundle and all official PR, post-merge and complete gate runs passed.
resolution: null
duplicate_of: null
---
Raise the native app floor and its actual behavioral fixtures to 0.14.0, update operator guidance, and verify the packaged Python runtime before enabling released setup. The native app has its own release and signing steps.

## Notes

Prepared local commit 54e699663ca74dde5960709ff8dc6e15dcecbec2 on release-prep base 47fbd95262722ac969ddede053fb6264adba3973. App/plist floor 0.14.0; isReleased=false pending exact published wheel. PDF default-app link and verified raw PDF response require 0.14; capability flags remain unchanged. Synthetic manual upgrade fixture now reports 1.0.0. No app release or signing performed.

Local native preflight (task-local TMPDIR, CARGO_TARGET_DIR, UV_CACHE_DIR, npm cache, pytest failed-only retention): make install; uv run --frozen pytest -q tests/test_macos_app_pins.py tests/test_user_guide_values.py tests/test_docs_discipline.py tests/test_app_contract_golden.py (47 passed); METABROWSER_SHELL_TEST_METAB="$HOME/.local/bin/metab" make macos-test (existing trusted 0.14.0.dev1179+f40a784: 777 + 58 + 14 + 1 Swift tests, script tests, 40 WebKit driver JS tests passed). Pointing discovery at the external checkout .venv/bin/metab correctly refuses a group-writable ancestor; no permission change made.

make verify passed lint/type/contract/doc gates; default parallel tests 11,271 passed, 10 skipped, 1 xfailed, one failure in test_run_watcher_emits_fs_change_on_new_file. Standalone native awatch also missed a write after subscription on this external APFS volume. WATCHFILES_FORCE_POLLING=1 uv run --frozen pytest -q tests/test_browser_watch_backends.py::test_run_watcher_emits_fs_change_on_new_file passed. make -k test-serial test-chrome test-goldens audit build: 79 serial passed; 91 Chrome passed, 2 failed; npm/Python audits and distribution plus isolated wheel checks passed. WATCHFILES_FORCE_POLLING=1 uv run --frozen pytest -q tests/test_files_tab_chrome.py::test_the_files_filter_menus_in_chrome passed. uv run --frozen pytest -q tests/test_link_card_chrome.py::test_a_link_card_on_a_served_document_in_chrome reproduced net::ERR_ABORTED for /api/plugin/github/pulls after all card content and interaction timing steps. 166/167 golden transcripts passed by default; LC_ALL=C make test-goldens GOLDENS=tests/golden/cli-api-pdf-preview.tryscript.md passed all 18 commands. Existing issue mb-bvti covers the macOS BSD sed binary locale failure.

Still pending: exact published wheel against native shell and release-mode setup, and separate native release gates.

Published-runtime preflight on 5038f146f906f270720bf8c3e852fe06a29f50d1, PR #958: /Users/levy/.local/bin/metab --version reported exactly metab 0.14.0 from PyPI. With isReleased=true, uv --config-file uv.toml run --frozen pytest -q tests/test_macos_app_pins.py tests/test_app_contract_golden.py tests/test_user_guide_values.py passed all 27. METABROWSER_SHELL_TEST_METAB=/Users/levy/.local/bin/metab make macos-test exited 0: 777 + 58 + 14 + 1 Swift tests (including LiveMetabTests), script and release-logic checks, and 40 WebKit driver tests. Published CLI v0.14.0 at b0c894fe; PyPI run 46219989298 passed. Native signing and distribution remain with the parent release.

Native baseline PR #958 merged at 2cde5c676d3bde493049d46458a67c73cdd86abd. Its tree is byte-identical to independently reviewed source 5038f146f906f270720bf8c3e852fe06a29f50d1. Exact PR CI and macOS workflow passed. Exact main CI 46223657761 and macOS 46223657766 both passed. The local developer bundle built with arm64 and the 0.14.0 minimum, with a verified ad hoc signature. Full repository verification at the exact reviewed source is still in progress in 46223183449. Signed desktop publication remains a separate native release task under mb-1d8p.

The exact source passed full make verify in 46223183449, including goldens, dependency audits, distribution inspection, and isolated installed-wheel smoke. This completes the native runtime baseline.
