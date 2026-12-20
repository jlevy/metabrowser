---
type: is
id: is-01ma989m68xpfg0dmq2e8w2xfm
title: "Flake: test_event_log.py::test_a_gh_that_never_answers_ends_timeout_with_where_it_stalled races 0.5s timeout under host load"
kind: bug
status: open
priority: 3
version: 1
labels: []
dependencies: []
created_at: 2026-12-20T08:15:07.462Z
updated_at: 2026-12-20T08:15:07.462Z
---
Under high macOS host load (~10+ load avg on 10 cores), spawning _darwin_group_bootstrap.py + /bin/sh + echo takes > 0.5s, causing timeout_s=0.5 to fire before stderr_tail ('connecting to api.github.com') is written (assert '' == 'connecting to api.github.com'). Observed twice during pre-push on 2026-12-20; passes in ~1.0s solo.
