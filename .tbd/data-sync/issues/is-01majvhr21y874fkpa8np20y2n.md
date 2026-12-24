---
type: is
id: is-01majvhr21y874fkpa8np20y2n
title: "Flake: test_serve_ipv6_host._listed_names reads /api/tree before initial inventory walk finishes"
kind: bug
status: open
priority: 3
version: 1
labels:
  - flake
dependencies: []
created_at: 2026-12-24T01:44:46.400Z
updated_at: 2026-12-24T01:44:46.400Z
---
On main CI run 51482325394 (unit 3.12 1/2, commit 07ba16f6a), tests/test_serve_ipv6_host.py::test_a_server_answers_at_the_url_it_prints_for_its_host[localhost-localhost-also_answers_at5] failed with assert [] == ['only.md'] because _listed_names queries /api/tree immediately after /view/ returns 200 without waiting for /api/index/progress to finish.
