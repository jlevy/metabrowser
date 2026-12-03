---
type: is
id: is-01m8tea5pgdemjy8yegfsy7chm
title: "Plan: the demo video as a release artifact and the README's lead"
kind: task
status: closed
priority: 2
version: 21
spec_path: docs/project/specs/active/plan-2026-12-01-readme-demo-video-release-artifact.md
refs:
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1011
    at: 2026-12-03T21:29:03.026Z
  - kind: pr
    url: https://github.com/jlevy/metabrowser/pull/1012
    at: 2026-12-03T21:29:03.027Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/actions/runs/47207283534
    at: 2026-12-03T21:38:34.678Z
  - kind: other
    url: https://github.com/jlevy/metabrowser/commit/69d2381018f81f669f5ec5c80e8721892a96a436
    at: 2026-12-03T21:41:43.172Z
delegate: codex@spud10
labels: []
dependencies: []
parent_id: is-01m8q4gntff7xgxwf2wddarzpg
child_order_hints:
  - is-01m8ykfqvrrbvbbtqvs6emqb0k
  - is-01m8ysxys16pphys00anwtsxzy
  - is-01m8ywz343abem9yryq260cdnr
hold: null
hold_until: null
review: null
created_at: 2026-12-02T03:55:58.543Z
updated_at: 2026-12-03T22:08:56.020Z
started_at: 2026-12-02T03:56:02.316Z
closed_at: 2026-12-03T22:08:56.019Z
close_reason: "Plan and publishing tools merged in stack #1013 (#1011/#1012), merge 69d238101. Pinned make verify and exact post-merge main CI passed. First recording and embed remain tracked in mb-3fy1."
resolution: null
duplicate_of: null
---
Spec under docs/project/specs/active/ for making the gui-demo quick video a release artifact (MP4 declared by digest, attached to a draft release) and embedding it at the top of README.md in place of images/screenshot-files.jpg, modelled on fdu's make release-demo. Deliverable: a draft plan PR; it waits for the implementation before merging.

## Notes

Draft plan PR: https://github.com/jlevy/metabrowser/pull/1011. Phase 1, the publish path, stacked on it (GitHub stack #1013): https://github.com/jlevy/metabrowser/pull/1012. Both carry guided reviews; #1012 carries the stack guide.

Decided 2026-12-02 by the user: the most modern format at the highest sensible frame rate. The README embeds a <picture>: a still PNG first under prefers-reduced-motion (first frame, 0.48 MB), then an animated WebP at the capture's 60 fps, q90 (9.5 MB, attic/gui-demo/quick-macos-frame.60fps-q90.webp), then the 50 fps GIF (15.4 MB) as fallback. The MP4 (11.8 MB) is linked on its own line below, not around the picture. All four go on the CLI's published v0.15.0. The take was filmed after v0.15.0 at 1cdb439fe; it passed verify's nine checks and a by-hand public-hygiene run. Chromium shows WebP/GIF served as octet-stream/attachment; Safari check handed to the user (local test page). PyPI's camo refuses octet-stream images: open question 5. The user asked that these defaults and a verified GitHub embedding guide live in vidtk's self-documenting CLI, with the skill wrapping it; relayed to the vidtk session.

Uploaded 2026-12-02 at the user's own yes in this session ("Yes, upload them"): v0.15.0 holds metabrowser-demo.webp (9524316, sha256:f418282c…), .gif (15352200, 04e1ccc4…), .png (484377, a6cc2c07…), .mp4 (11841050, 41f2409e…), all uploaded; public URLs download byte-identical; check --release passes; Chromium renders the embed from the real URLs; WKWebView decodes all three images. The declaration is kept at attic/metabrowser-demo.v0.15.0.json in this worktree.

Not yet done: the README commit, which goes through vendor/vidtk once claude/vendor-vidtk lands (ownership agreed with the vidtk session); then switch #1012's release targets to vendor/vidtk and delete devtools/demo_video.py.

Agreed 2026-12-02 with the vidtk session (user's correction: vidtk is host-agnostic, Metabrowser owns the gh steps): vidtk provides prepare/embed <base-url>/check [<base-url>]/referenced [--unreferenced]; sets are named metabrowser-demo-<12 hex set id>.{webp,gif,png,mp4,json}, the set id being sha256 over the members' sha256s (webp, gif, still, video); the manifest is a set member, and images/metabrowser-demo.json is that manifest plus base_url and an optional release label. claude/vendor-vidtk owns demo, demo-prepare, demo-check; #1012 owns release-demo, demo-check-release, release-demo-prune (a small Python GitHub module calling vendor/vidtk), release_facts by set pattern, and docs/publishing.md's iterate loop. A real test on a scratch release and the v0.15.0 move to a content-addressed set each need the user's own yes.

2026-12-02, stable-state push (the user, relayed by the parent: "Bring all of this into a stable state so that we can merge the stack"). The user chose in this session "New `demos` release (Recommended)": create a published, mutable `demos` release on jlevy/metabrowser, upload the content-addressed set there, and delete v0.15.0's four fixed-name files once main's README embeds the new set. Design change from the agreement above: the gh steps live in explorations/gui-demo/demo.mjs (--release, --check-release, --prune [--confirm]), which already holds the scenario, the vidtk path, and CHECK_URL, not a Python module; version releases hold no demo, so release_facts and docs/publishing.md go back to main's. Drafted locally, unpushed until #1016 lands: branch claude/mb-44an-demo-publish-next (b8a653fdf) and the plan on claude/mb-44an-readme-demo-plan (2db2dd24f). Blocker for the README embed: vidtk prepare takes only files with vidtk render receipts, so the set needs a fresh `make demo DEMO=quick-macos-frame` (asked the parent who films it).

2026-12-03: #1016 and the whole vidtk stack (#979, #987, #989, #1014) are on main (vendor/vidtk at c217ecae). Merged main into #1011 (1ee3d235c, plan rewrite pushed) and #1012 (7c14e8558: demo.mjs --release/--check-release/--prune, the three Make targets, tests/test_demo_release.py; demo_video.py removed). PR bodies, guides (#1011 5 steps, #1012 6, stack 1013 5) refreshed and ready. Remaining: a take passing all ten verify checks (blocked on mb-9d6b, mb-qmjn; a Codex agent drives vidtk under vt-1zy7), then create `demos`, make demo-prepare, make release-demo, commit the README embed and docs/demos/metabrowser-demo.json, mark both PRs ready; after main embeds the set, delete v0.15.0's four test files.

2026-12-03, later: merged main again (#1011 b857e1f35, #1012 e68fa0021) and fixed the doc links main's renames broke (dev-publishing.md, dev-workflow.md). CI on both then failed lint's npm audit on DOMPurify <3.4.18 (GHSA-qm7q-q8h9-jg8q). That hits main too, and a Codex agent holds the fix as mb-krgo. #1012's unit shard also caught tests/test_demo_release.py's 60 s subprocess bound, which is over MAX_INNER_BOUND_S (50). Fixed at 30 s in 03d1adade. Next: once mb-krgo lands, merge main into both PRs and refresh their guides. #1012's guide is stale at 03d1adade.

Phase 1 merged as formal GitHub stack #1013 (#1011 and #1012), merge 69d2381018f81f669f5ec5c80e8721892a96a436. The publishing and read-back commands retain historical demo assets. The first real recording and README embed remain tracked in mb-3fy1.
