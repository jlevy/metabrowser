---
type: is
id: is-01m8xcf75qanmp22pwgb7en34g
title: Open the standalone file at the reviewed revision from any diff
kind: feature
status: open
priority: 2
version: 1
spec_path: docs/project/specs/active/plan-2026-11-17-view-on-branch.md
labels: []
dependencies: []
parent_id: is-01m7wys8y3epj61gncgjakhsd0
created_at: 2026-12-03T07:21:30.038Z
updated_at: 2026-12-03T07:21:30.038Z
---
Provide an easy-to-find file action from every diff presentation, including rendered Markdown, Docs, Changes, Guided Review, stack comparisons, and commit diffs. Open the complete file in Metabrowser's normal file view with its surrounding navigation. Reuse the existing View on branch action and canonical file routing where they fit.

Resolve the destination from the displayed comparison and selected side. Open the exact reviewed head and new path by default. For a deletion, open the last version present at the base and label that side. Verify moved heads, renames, forked pull requests, and a local checkout on a different revision so the action reliably opens the reviewed bytes. Preserve Back navigation to the originating view.

Trace the current behavior in guided review, direct navigation, and links handed off by another app before attributing any missing action to the client. See mb-ej0w and mb-01s3 for the previous work. This is a separate follow-up to the Full rendering feature mb-oj6w. Neither feature is a release prerequisite.
