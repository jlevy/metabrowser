---
type: is
id: is-01m8w6kge0hk7dt250k4sgprka
title: Investigate intermittent Chromium Home navigation selection loss
kind: bug
status: open
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2026-08-11-open-repo-from-git-url.md
labels: []
dependencies: []
parent_id: is-01m10vgv018nef5svd0kb54gv9
created_at: 2026-12-02T20:19:44.703Z
updated_at: 2026-12-24T00:08:40.883Z
---
In a full macOS pre-push run at cbce47c0a, the existing test_folder_home_chrome test reached the README Source view with the long tree open and scrolled, but selected was empty before the Home key. It passed on an isolated retry of the same head. Cache work makes no changes to the browser fixture or implementation. Track the intermittent selection before changing the assertion.

## Notes

Root cause diagnosed while verifying mb-4a9v under local CPU load: 'a click from the Pulls list' calls resetFilesTab() -> async loadTree({ asHome: true }); isFresh() resolves immediately while /api/tree is still in flight. When /api/tree takes >= ~25 ms it completes right after README.md is clicked and calls renderFilesFromTree(true), replacing #tab-files.innerHTML without re-applying setSelectedPath(currentPath), leaving selected: [].
