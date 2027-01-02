---
type: is
id: is-01mb9jvryq92vnj5g6hcb1tkj3
title: Canonicalize website homepage links to / and redirect /index.html to /
kind: task
status: closed
priority: 2
version: 2
spec_path: docs/project/specs/active/plan-2027-01-01-install-upgrade-uninstall-workflows.md
labels: []
dependencies: []
parent_id: is-01mb92vmynhy54jy1xksgp2ca2
review: null
created_at: 2027-01-01T21:35:29.749Z
updated_at: 2027-01-01T23:17:15.128Z
closed_at: 2027-01-01T23:17:15.128Z
close_reason: "Merged Website Stack #1430 (#1426 and #1429) to main (51ccaa3)"
resolution: null
duplicate_of: null
---
Change website/build.py and website/manuals.py so homepage links always resolve to https://metabrowser.dev/ (./ and ../) rather than index.html, and add a Render Static Site 301 redirect route (/index.html -> /) in render.yaml.
